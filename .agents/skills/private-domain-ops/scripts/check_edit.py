"""Offline preflight and readback for an in-place scheduled content edit."""
import argparse
import json
from pathlib import Path
import sys
import unicodedata
from datetime import datetime


def valid_id(value):
    if not isinstance(value, str) or not value.strip() or value.strip() != value:
        return False
    norm = unicodedata.normalize("NFKC", value).casefold()
    return norm not in {"null", "none", "unknown", "n/a", "未知", "无", "-", "--"} and not any(c in norm for c in "*•●×")


def check(data):
    before, patch, records = data["original"], data["patch"], data["matches"]
    if not isinstance(patch, dict) or not patch or not set(patch) <= {"text", "images", "link", "mini_program"}:
        raise ValueError("Only explicit content fields may change")
    if not isinstance(records, list):
        raise ValueError("Expected a list of matches")
    if len(records) != 1:
        return {"status": "unresolved", "match_count": len(records)}
    if before != records[0]:
        return {"status": "conflict"}
    task = before.get("platform_ref")
    if not valid_id(task):
        return {"status": "preview_only", "reason": "original_id_missing"}
    for key in ("tenant_id", "account_id", "created_at", "scheduled_at", "content_version"):
        if not valid_id(before[key]):
            raise ValueError("Incomplete original scope")
    if not isinstance(before["targets"], list) or not before["targets"] or not all(map(valid_id, before["targets"])):
        raise ValueError("Missing audience")
    if before["status"] != "scheduled" or not isinstance(before["content"], dict):
        return {"status": "not_editable"}
    def timestamp(value):
        t = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if t.utcoffset() is None:
            raise ValueError("Use an explicit timezone")
        return t
    if not timestamp(before["created_at"]) <= timestamp(data["observed_at"]) < timestamp(before["scheduled_at"]):
        return {"status": "stale"}
    version = data["new_version"]
    if not valid_id(version) or version == before["content_version"]:
        raise ValueError("Expected a new content version")
    expected = {**before, "content_version": version, "content": {**before["content"], **patch}}
    if expected["content"] == before["content"]:
        return {"status": "unchanged"}
    if not data.get("reviewed") is True or data.get("approved_target") != expected:
        return {"status": "approval_mismatch"}
    if "readback" not in data:
        return {"status": "preview_checked", "still_required": "live_status_and_authorization"}
    if type(data.get("saves")) is not int or data["saves"] != 1 or data["readback"] != expected:
        return {"status": "readback_mismatch"}
    return {"status": "readback_matched", "platform_ref": task}


def unique_fields(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return data


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("record", type=Path)
    try:
        result = check(json.loads(p.parse_args().record.read_text(encoding="utf-8"), object_pairs_hook=unique_fields))
    except (OSError, KeyError, ValueError, AttributeError, TypeError) as exc:
        result = {"status": "invalid", "reason": str(exc)}
    print(json.dumps({**result, "authorizes_write": False}, ensure_ascii=False))
    return 0 if result["status"] in ("preview_checked", "readback_matched") else 2


if __name__ == "__main__":
    sys.exit(main())
