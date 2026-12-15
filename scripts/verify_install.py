#!/usr/bin/env python3
"""Verify installed bytes and the skill entries a local Codex host actually lists."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from threading import Timer

from install_skills import ROOT, RECEIPT, hashes, package


def list_enabled(project):
    """Use the caller's host environment. Never start a model turn."""
    with subprocess.Popen(["codex", "app-server", "--stdio"], cwd=project,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          encoding="utf-8") as proc:
        def request(i, method, params):
            msg = {"method": method, "params": params}
            if i:
                msg["id"] = i
            proc.stdin.write(json.dumps(msg) + "\n")
            proc.stdin.flush()
            if not i:
                return
            for line in proc.stdout:
                reply = json.loads(line)
                if reply.get("id") == i:
                    if "result" not in reply:
                        raise ValueError("Host rejected " + method)
                    return reply["result"]
            raise ValueError("Codex host closed or timed out")

        timer = Timer(30, proc.kill)
        timer.start()
        try:
            request(1, "initialize", {"clientInfo": {"name": "wechat_skill_check", "version": "1.0"}})
            request(None, "initialized", {})
            data = request(2, "skills/list", {"cwds": [str(project)], "forceReload": True})["data"]
            if len(data) != 1 or data[0].get("errors"):
                raise ValueError("Host skill discovery incomplete; inspect loading errors")
            return data[0]["skills"]
        finally:
            timer.cancel()
            proc.stdin.close()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()


def verify(target, project, discover=list_enabled):
    version, sources = package(ROOT)
    receipt = json.loads((target / RECEIPT).read_text(encoding="utf-8"))
    if receipt["package"] != "wechat-ai-skills" or receipt["version"] != version or set(receipt["skills"]) != set(sources):
        raise ValueError("Package, installed version or skill set differs")
    for name, source in sources.items():
        if receipt["skills"][name] != hashes(source) or hashes(target/name) != receipt["skills"][name]:
            raise ValueError(f"Modified or wrong version: {name}")
    manual = target/"wechat-scrm-onboarding/references/scrm-onboarding-manual.md"
    if not manual.read_text(encoding="utf-8").strip():
        raise ValueError("Missing manual")
    rows = discover(project)
    matched, conflicts = {}, {}
    for name in sources:
        paths = [str(Path(row["path"]).resolve()) for row in rows
                 if row.get("enabled") is True and row["name"] == name]
        if paths == [str(target/name/"SKILL.md")]:
            matched[name] = paths[0]
        else:
            conflicts[name] = paths
    return {"version": version, "status": "verified" if not conflicts else "blocked",
            "verified_count": len(matched), "enabled_paths": matched, "missing_or_conflicting": conflicts,
            "manual": str(manual), "model": "not_checked", "live_access": "not_checked"}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--target", type=Path, default=Path.home()/".agents/skills")
    p.add_argument("--project", type=Path, required=True, help="Customer project path, outside the package")
    args = p.parse_args()
    try:
        target = args.target.expanduser().resolve(strict=True)
        project = args.project.expanduser().resolve(strict=True)
        if project.is_relative_to(ROOT) or not project.is_dir():
            raise ValueError("Choose the customer's project, not the package directory")
        result = verify(target, project)
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
        result = {"status": "not_verified", "error": str(exc)}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "verified" else 2


if __name__ == "__main__":
    sys.exit(main())
