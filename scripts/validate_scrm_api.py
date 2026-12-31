#!/usr/bin/env python3
"""Offline checks for the read-only adapter, distribution boundary and contract interoperability."""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / ".agents/skills/wechat-scrm-api"
sys.path.insert(0, str(SKILL / "scripts"))
import scrm_api as api


def check(condition, what):
    if not condition:
        raise ValueError(what)


def scan(path, allowed):
    text = path.read_text(encoding="utf-8")
    for rule in (r"(?<!\d)1[3-9]\d{9}(?!\d)", r"wxid_", r"(?<![\da-f])[\da-f]{24}(?![\da-f])",
                 r"-----BEGIN [A-Z ]*PRIVATE KEY", r"(?i)\b(?:bearer|basic) [a-z0-9_.-]{15,}"):
        check(not re.search(rule, text, re.I), "Unexpected data pattern in " + path.name)
    for host in re.findall(r"(?i)https?://([^/`?#\s\"'<>]+)", text):
        check(host == "scrm.example.invalid", "Unexpected host in " + path.name)
    for name in re.findall(r"/api/([a-zA-Z0-9_-]+)", text):
        check(name in allowed, "Unlisted route in " + path.name)


def verify_records(registry, binding):
    scrm = api.scrm
    folder = scrm.BASE / "references/examples"
    call = api.local_json(folder / "synthetic-call.json")
    result = api.local_json(folder / "synthetic-result.json")
    inp = {"getAccounts": {"page": 1}}
    subject = call["subject"]
    subject.update(binding["adapter"], **{k: binding[k] for k in
                   ("binding_id", "binding_revision", "account_id", "tenant_id", "environment")})
    subject.update(operation="accounts_list", capability_id="accounts.list", capability_version="1.0",
                   input_digest=scrm.input_digest(inp), binding_digest=scrm.input_digest(binding))
    call.update(input=inp, idempotency_key=None)
    result.update(subject=subject, status="succeeded", stage="queried", next_action="none",
                  platform_ref="synthetic-account-observation", error=None, observation=None)
    scrm.check_call(call, binding, registry)
    scrm.check_result(result, call, binding, registry)


def main():
    routes, registry = api.specifications()
    adapter, = registry["adapters"]
    check(adapter["live_status"] == "not_verified" and adapter["transport"] == "api"
          and adapter["adapter_id"] == "supplied-scrm-api", "Adapter mismatch")
    for key, spec in registry["operations"].items():
        check(spec["capability_id"] == key.replace("_", ".") and spec["effect"] == "read", "Operation mismatch")
    for name in ("binding.example", "synthetic-binding"):
        binding = api.local_json(SKILL / "references/examples" / (name + ".json"))
        api.scrm.check_binding(binding, registry)
        check(binding["entry_url"] == "https://scrm.example.invalid/" and not binding["allow_http"]
              and set(binding["operations"]) == set(registry["operations"]), "Unexpected example binding")
        if name == "binding.example":
            check(all(x["availability"] == "unknown" for x in binding["operations"].values()), "Template claims access")
        else:
            verify_records(registry, binding)
    for root in (SKILL, ROOT / "examples/v1.5.0-scrm-api"):
        for path in root.rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts:
                check(not path.is_symlink(), "Unexpected symlink")
                scan(path, routes)
    print("SCRM API: 7 read operations, 18 pinned routes, synthetic contracts and distribution scan passed.")


if __name__ == "__main__":
    main()
