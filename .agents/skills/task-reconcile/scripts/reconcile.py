#!/usr/bin/env python3
"""Validate normalized receipts and count outcomes; never contact a business system."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime
import json
from pathlib import Path
import sys

STATUSES = ("succeeded", "failed", "pending", "unknown", "cancelled", "expired")
SUCCESS_STAGE = {"message_send": "sent", "moments_schedule": "published",
                 "group_invite": "invitation_sent"}


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def timestamp(value):
    if not nonempty(value):
        raise ValueError("timestamp must be a nonempty string with timezone")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("invalid timestamp") from None
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError("timestamp requires timezone")
    return result


def unique_ids(value):
    if not isinstance(value, list) or not value or not all(nonempty(v) for v in value):
        raise ValueError("targets must be a nonempty list of stable IDs")
    if len(value) != len(set(value)):
        raise ValueError("duplicate targets")
    return value


CONTEXT = ("contract_version", "mode", "task_id", "tenant_id", "account_id", "operation", "content_version")


def _batch(receipt):
    if not isinstance(receipt, dict) or receipt.get("contract_version") != "1.0":
        raise ValueError("unsupported receipt contract")
    if receipt.get("mode") not in ("offline", "simulation", "connected_readonly"):
        raise ValueError("invalid receipt mode")
    for field in ("task_id", "tenant_id", "account_id", "content_version"):
        if not nonempty(receipt.get(field)):
            raise ValueError("missing " + field)
    operation = receipt.get("operation")
    if not nonempty(operation) or operation not in SUCCESS_STAGE:
        raise ValueError("unsupported operation")
    expected = unique_ids(receipt.get("expected_targets"))
    target_set = set(expected)
    rows = receipt.get("items")
    if not isinstance(rows, list):
        raise ValueError("items must be a list")
    by_id = {}
    for row in rows:
        if not isinstance(row, dict) or not nonempty(row.get("target_id")):
            raise ValueError("invalid result item")
        target = row["target_id"]
        if target not in target_set or target in by_id:
            raise ValueError("unexpected or duplicate result target: " + target)
        for field in CONTEXT:
            if field in row and row[field] != receipt[field]:
                raise ValueError("result context mismatch: " + field)
        if "event_id" in row and not nonempty(row["event_id"]):
            raise ValueError("event_id must be a stable per-object identifier")
        status, stage = row.get("status"), row.get("stage")
        if status not in STATUSES:
            raise ValueError("invalid status")
        allowed = ({SUCCESS_STAGE[operation]} if status == "succeeded" else
                   {"accepted", "scheduled", "processing"} if status == "pending" else {status})
        if not nonempty(stage) or stage not in allowed:
            raise ValueError("status/stage mismatch")
        normalized = dict(row)
        if status not in ("pending", "unknown"):
            try:
                timestamp(row.get("verified_at"))
                if not nonempty(row.get("evidence_ref")):
                    raise ValueError("missing evidence")
            except ValueError:
                normalized.update(status="unknown", stage="unknown", reason="terminal_evidence_missing")
        by_id[target] = normalized
    return expected, by_id


def _require_context(receipt, record):
    if not isinstance(record, dict):
        raise ValueError("expected an independent submission or receipt record")
    for key in CONTEXT:
        if record.get(key) != receipt[key]:
            raise ValueError("submission/receipt context mismatch: " + key)


def _unknown(target, reason):
    return {"target_id": target, "status": "unknown", "stage": "unknown", "reason": reason}


def _merge(previous, current):
    """Merge observations for one scoped target. Replaying a row is idempotent."""
    if previous is None or previous == current:
        return current
    if any(row.get("reason") == "conflicting_results" for row in (previous, current)):
        return _unknown(current["target_id"], "conflicting_results")
    # A late progress update cannot undo a proven terminal observation.
    progress = {"unknown": 0, "accepted": 1, "scheduled": 2, "processing": 3}
    old, new = (progress.get(row["stage"], 4) for row in (previous, current))
    if old == new == 4 and previous["status"] != current["status"]:
        return _unknown(current["target_id"], "conflicting_results")
    return current if new > old else previous


def reconcile(receipt, source=None, *, increments=()):
    """Use a separate submission snapshot to bind counts. Never approve a retry."""
    declared, by_id = _batch(receipt)
    expected = declared
    if source is not None:
        if source is receipt or not isinstance(source, dict) or {"expected_targets", "items"} & source.keys():
            raise ValueError("use an independent submission snapshot, not a receipt")
        _require_context(receipt, source)
        expected = unique_ids(source.get("targets"))
    events = {}
    event_conflicts = set()

    def record_events(rows):
        for target, row in rows.items():
            if "event_id" not in row:
                continue
            signature = (target, row["status"], row["stage"])
            first = events.setdefault(row["event_id"], signature)
            if signature != first:
                event_conflicts.update((first[0], target))

    record_events(by_id)
    original = set(expected)
    absent, extra = original - set(declared), set(declared) - original
    for delta in increments:
        if source is None:
            raise ValueError("increments require an original submission")
        _require_context(receipt, delta)
        targets, rows = _batch(delta)
        record_events(rows)
        # expected_targets always denotes the whole task, even for sparse increments.
        absent.update(original - set(targets))
        extra.update(set(targets) - original)
        for target, row in rows.items():
            by_id[target] = _merge(by_id.get(target), row)

    for target in event_conflicts:
        by_id[target] = _unknown(target, "conflicting_results")
    items = [by_id.get(t, _unknown(t, "result_missing")) for t in expected]
    conflicts = [i["target_id"] for i in items if i.get("reason") == "conflicting_results"]
    source_status = "missing" if source is None else "conflict" if absent or extra else "matched"
    counted = Counter(row["status"] for row in items)
    return {**{k: receipt[k] for k in CONTEXT},
            "source_status": source_status,
            "missing_targets": sorted(absent), "extra_targets": sorted(extra),
            "conflict_targets": conflicts,
            "all_accounted": (source_status == "matched" and not conflicts
                              and not counted["unknown"] and not counted["pending"]),
            "planned": len(expected), "counts": {s: counted[s] for s in STATUSES},
            "evidence_authenticity": "not_checked_by_script", "items": items}


def _strict_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON fields")
    return obj


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--source", type=Path, help="independent original submission with targets")
    parser.add_argument("--increment", type=Path, action="append", default=[],
                        help="additional receipt with complete expected_targets and sparse items (repeatable)")
    args = parser.parse_args()

    def load(path):
        value = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_strict_object)
        if not isinstance(value, dict):
            raise ValueError("expected a JSON object")
        return value

    try:
        if args.source is None and args.increment:
            raise ValueError("increments require --source")
        if args.source is not None and any(args.source.samefile(f) for f in (args.receipt, *args.increment)):
            raise ValueError("submission and receipt must be different files")
        result = reconcile(load(args.receipt), load(args.source) if args.source else None,
                           increments=(load(path) for path in args.increment))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 2 if result["source_status"] == "conflict" or result["conflict_targets"] else 0
    except (ValueError, OSError) as exc:
        print("Reconciliation stopped: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
