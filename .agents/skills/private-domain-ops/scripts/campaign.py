"""Offline invitation screening. Never sends, authorizes, or reads customer systems."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sys


def exact(value):
    if not isinstance(value, str) or not value.strip() or value.strip() != value:
        raise ValueError("Expected a non-empty stable value")
    return value


def at(value):
    t = datetime.fromisoformat(exact(value).replace("Z", "+00:00"))
    if t.utcoffset() is None:
        raise ValueError("Explicit timezone required")
    return t


def screen(data):
    for field in ("tenant_id", "account_id", "campaign_id", "source_ref"):
        exact(data[field])
    if data["verified_history"] is not True or not isinstance(data["targets"], list):
        raise ValueError("Need a verified historical audience")
    ids = [exact(x) for x in data["targets"]]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate historical target")
    now = at(data["as_of"])
    observed = data["current"]
    if not isinstance(observed, list):
        raise ValueError("Expected individual observations")
    rows = {exact(row["id"]): row for row in observed}
    if len(rows) != len(observed) or not set(rows) <= set(ids):
        raise ValueError("Duplicate or unexpected target")
    outcome = dict(excluded={}, unknown={}, needs_consent=[], candidates=[], service_requests=[])
    for target in ids:
        rec = rows.get(target, {})
        if any(rec.get(k, data[k]) != data[k] for k in ("tenant_id", "account_id", "campaign_id")):
            raise ValueError("Observation belongs to a different scope")
        if rec.get("service_request") is True:
            outcome["service_requests"].append(target)
        reasons = [key for key in ("do_not_contact", "paid", "in_service", "member", "already_invited",
                                   "frequency_limit") if rec.get(key) is True]
        if reasons:
            outcome["excluded"][target] = reasons
            continue
        if rec.get("identity_verified") is not True or not rec.get("evidence_ref"):
            outcome["unknown"][target] = "unverified_identity_or_source"
            continue
        exact(rec["evidence_ref"])
        if any(rec.get(k) is not False for k in ("do_not_contact", "paid", "in_service", "member",
                                                 "already_invited", "frequency_limit")):
            outcome["unknown"][target] = "incomplete_checks"
            continue
        if not rec.get("checked_at") or not rec.get("recheck_at") or not (
                at(rec["checked_at"]) <= now < at(rec["recheck_at"])):
            outcome["unknown"][target] = "refresh_required"
            continue
        if rec.get("consented") is False:
            outcome["excluded"][target] = ["declined"]
        elif rec.get("consented") is not True or not rec.get("consent_ref"):
            outcome["needs_consent"].append(target)
        else:
            exact(rec["consent_ref"])
            outcome["candidates"].append(target)
    return {"historical_count": len(ids), "as_of": data["as_of"], **outcome,
            "candidate_count": len(outcome["candidates"]), "execution_authorized": False}


def unique_fields(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return data


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("snapshot", type=Path)
    try:
        data = json.loads(p.parse_args().snapshot.read_text(encoding="utf-8"), object_pairs_hook=unique_fields)
        print(json.dumps(screen(data), ensure_ascii=False, indent=2))
        return 0
    except (OSError, KeyError, TypeError, AttributeError, ValueError) as exc:
        print(json.dumps({"status": "blocked", "candidate_count": None, "reason": str(exc)}))
        return 2


if __name__ == "__main__":
    sys.exit(main())
