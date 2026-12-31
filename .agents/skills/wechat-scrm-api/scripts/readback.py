"""Build scoped observations from normalized reads. No transport or writes."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import re

CONTEXT = ("contract_version", "mode", "task_id", "tenant_id", "account_id", "operation", "content_version")
STAGES = {"message_send": "sent", "moments_schedule": "published", "group_invite": "invitation_sent"}


def _identifier(value):
    return isinstance(value, str) and bool(value) and value.strip() == value and value.isprintable()


def _instant(value):
    if not isinstance(value, str):
        raise ValueError("Expected an ISO timestamp with timezone")
    try:
        parsed = datetime.fromisoformat(value.removesuffix("Z") + ("+00:00" if value.endswith("Z") else ""))
        if parsed.utcoffset() is not None:
            return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        pass
    raise ValueError("Invalid timestamp or missing timezone")


def _validate(task):
    if not isinstance(task, dict) or {"items", "expected_targets"} & task.keys():
        raise ValueError("Use an independent task source")
    targets = task.get("targets")
    if (not _identifier(task.get("account_id")) or not isinstance(targets, list) or not targets
            or not all(_identifier(t) for t in targets) or len(targets) != len(set(targets))):
        raise ValueError("Require a scoped account and unique nonempty target IDs")
    if task.get("operation") == "friend_relation":
        return None
    if (not all(_identifier(task.get(k)) for k in CONTEXT) or task["contract_version"] != "1.0"
            or task["mode"] != "connected_readonly" or task["operation"] not in STAGES):
        raise ValueError("Invalid task context")
    if not isinstance(task.get("content"), str) or not task["content"].strip():
        raise ValueError("Original content required")
    start, end = _instant(task.get("start")), _instant(task.get("end"))
    if start > end:
        raise ValueError("Invalid time interval")
    if task["operation"] == "group_invite" and not _identifier(task.get("room_id")):
        raise ValueError("Invitation requires room_id")
    if task["operation"] == "moments_schedule":
        scheduled = _instant(task.get("scheduled_at"))
        if targets != [task["account_id"]] or not start <= scheduled <= end:
            raise ValueError("Publication requires own account and schedule within time interval")
        start = scheduled
    return start, end


def _scoped(row, task):
    return (row.get("account_id") == task["account_id"]
            and all(k not in row or row[k] == task.get(k) for k in CONTEXT))


def _matches(row, task, target, start, end):
    if not _scoped(row, task) or row.get("content") != task["content"]:
        return False
    when = row.get("occurred_at")
    try:
        moment = datetime.fromtimestamp(when, timezone.utc) if type(when) is int else _instant(when)
    except (ValueError, OverflowError, OSError):
        return False
    if not start <= moment <= end:
        return False
    if task["operation"] == "moments_schedule":
        return row.get("own") is True and row.get("target_id", target) == target
    outgoing = row.get("outgoing")
    if row.get("target_id") != target or type(outgoing) not in (int, bool) or outgoing != 1:
        return False
    if task["operation"] == "group_invite":
        return type(row.get("kind")) is int and row["kind"] == 6 and row.get("room_id") == task["room_id"]
    return row.get("kind") != 6


def _unknown(target, reason):
    return {"target_id": target, "status": "unknown", "stage": "unknown", "reason": reason}


def _item(task, target, rows, truncated, start, end, observed):
    if truncated:
        return _unknown(target, "truncated")
    hits = [r for r in rows if _matches(r, task, target, start, end)]
    if len(hits) != 1:
        return _unknown(target, "ambiguous" if hits else "no_match")
    row, op = hits[0], task["operation"]
    post = op == "moments_schedule"
    status = 1 if post else row.get("status")
    if type(status) is not int or status not in (0, 1, 2, 3):
        return _unknown(target, "invalid_status")
    if status == 2:
        return _unknown(target, "withdrawn")
    if status == 0:
        return {"target_id": target, "status": "pending", "stage": "processing"}
    event = row.get("event_id")
    if not isinstance(event, str) or not re.fullmatch(r"[A-Za-z0-9_.@-]+", event):
        return _unknown(target, "missing_event_id")
    endpoint = "friendSns" if post else "getMessage"
    return {"target_id": target, "status": "succeeded" if status == 1 else "failed",
            "stage": STAGES[op] if status == 1 else "failed", "event_id": event,
            "evidence_ref": f"api:{endpoint}:{event}", "verified_at": observed}


def _membership(task, read):
    room = task["room_id"]
    rows, truncated = read("members", room_id=room)
    if any(not _scoped(row, task) or row.get("room_id") != room
           or not _identifier(row.get("target_id")) for row in rows):
        truncated = True
    counts = Counter(row["target_id"] for row in rows) if not truncated else {}
    return [{"target_id": target,
             "status": "unknown" if truncated or counts.get(target, 0) > 1 else
                       "present" if target in counts else "absent"}
            for target in task["targets"]]


def _relations(task, read):
    checks = []
    labels = {0: "normal", 1: "deleted", 2: "deleted_by_peer"}
    for target in task["targets"]:
        rows, truncated = read("relations", target_id=target)
        hits = [r for r in rows if _scoped(r, task) and r.get("target_id") == target]
        code = hits[0].get("status") if len(hits) == 1 and not truncated else None
        checks.append({"target_id": target, "status": labels.get(code, "unknown")
                       if type(code) is int else "unknown"})
    return checks


def build_receipt(task, fetch, now):
    """fetch(slot, params) returns (normalized rows, truncated) from an authorized binding."""
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("Readback time requires timezone")
    window = _validate(task)
    op = task["operation"]
    result = {"warnings": [], "truncated": False}

    def read(slot, **params):
        rows, truncated = fetch(slot, {"account_id": task["account_id"], **params})
        if (not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows)
                or type(truncated) is not bool):
            raise ValueError("Invalid normalized read")
        if truncated:
            result["truncated"] = True
            warning = f"truncated:{slot}"
            if warning not in result["warnings"]:
                result["warnings"].append(warning)
        return rows, truncated

    if op == "friend_relation":
        result.update(operation=op, account_id=task["account_id"], observed_at=now.isoformat(),
                      relation_checks=_relations(task, read))
        return result

    result.update({k: task[k] for k in CONTEXT})
    result["expected_targets"] = list(task["targets"])
    items = result["items"] = []
    start, end = window
    observed = now.astimezone(timezone.utc)
    for target in task["targets"]:
        if op == "moments_schedule" and observed < start:
            items.append({"target_id": target, "status": "pending", "stage": "scheduled"})
            continue
        params = {"start": task["start"], "end": task["end"]}
        if op == "moments_schedule":
            rows, truncated = read("posts", **params)
        else:
            rows, truncated = read("messages", target_id=target, **params)
        item = _item(task, target, rows, truncated, start, min(end, observed), now.isoformat())
        if item.get("reason") == "withdrawn":
            result["warnings"].append(f"withdrawn:item-{len(items) + 1}")
        items.append(item)

    # A single event cannot prove execution for two distinct recipients.
    counts = Counter(i["event_id"] for i in items if "event_id" in i)
    for index, item in enumerate(items):
        if counts[item.get("event_id")] > 1:
            items[index] = _unknown(item["target_id"], "event_conflict")
    if op == "group_invite":
        result["room_id"] = task["room_id"]
        result["membership"] = _membership(task, read)
    return result
