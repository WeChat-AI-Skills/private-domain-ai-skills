#!/usr/bin/env python3
"""Fetch the fixed public distribution after an explicit project install request.

This standalone entry uses only Python's standard library. Compare this file
with the digest in the tagged installation guide before running it.
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import zipfile

VERSION = "1.5.2"
NAME = f"private-domain-ai-skills-v{VERSION}"
URL = f"https://github.com/WeChat-AI-Skills/private-domain-ai-skills/releases/download/v{VERSION}/"
HOSTS = {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}
MAX_BYTES = 32 * 1024 * 1024
SKILLS = frozenset({
    "audit-youzan-cart-nonbuyers", "campaign-invite", "customer-intake", "customer-profile",
    "followup-plan", "moments-calendar", "private-domain-ops", "sales-review", "task-reconcile",
    "wechat-activity-customer-handoff", "wechat-scrm-api", "wechat-scrm-friend-cleanup",
    "wechat-scrm-friend-message", "wechat-scrm-group-invite", "wechat-scrm-moments",
    "wechat-scrm-onboarding", "wechat-scrm-operator",
})
MANUAL = "wechat-scrm-onboarding/references/scrm-onboarding-manual.md"


def official(url):
    u = urllib.parse.urlsplit(url)
    if u.scheme != "https" or u.netloc.lower() not in HOSTS:
        raise ValueError("Unexpected download destination")


class AssetRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        official(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(filename, limit):
    # No local login, credential helper, cookies or customer paths in requests.
    with urllib.request.build_opener(AssetRedirect()).open(URL + filename, timeout=45) as response:
        official(response.url)
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Release file exceeds size limit")
    return data


def check_package(pkg):
    """Verify the fixed release inventory before invoking the extracted installer."""
    meta = json.loads((pkg / "manifest.json").read_text(encoding="utf-8"))
    rows = meta.get("skills") if isinstance(meta, dict) else None
    if (not isinstance(rows, list) or len(rows) != len(SKILLS) or meta.get("version") != VERSION
            or meta.get("name") != "wechat-ai-skills"):
        raise ValueError("Unexpected package manifest")
    if any(not (pkg / "scripts" / script).is_file()
           for script in ("start.py", "install_skills.py", "verify_install.py")):
        raise ValueError("Incomplete installation tools")
    if (pkg / "scripts/get_started.py").read_bytes() != Path(__file__).read_bytes():
        raise ValueError("The bundled downloader differs from the pinned entry")
    expected = set()
    remaining = set(SKILLS)
    for row in rows:
        name = row.get("name") if isinstance(row, dict) else None
        if not isinstance(name, str) or name not in remaining or row.get("path") != f".agents/skills/{name}":
            raise ValueError("Missing, duplicate or unexpected skill")
        remaining.remove(name)
        resources = row.get("resources")
        if not isinstance(resources, list):
            raise ValueError("Missing resource manifest")
        for item in ["SKILL.md", *resources]:
            if not isinstance(item, str) or not item or f"{name}/{item}" in expected:
                raise ValueError("Unexpected or duplicate skill resource")
            expected.add(f"{name}/{item}")
    root = pkg / ".agents/skills"
    actual = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    required = {MANUAL, "wechat-scrm-api/scripts/api_guide.py", "wechat-scrm-api/scripts/scrm_api.py",
                "wechat-scrm-api/scripts/transport.py"}
    if actual != expected or not required <= actual:
        raise ValueError("Incomplete or unregistered skill resources")


def unpack(folder, archive, sums):
    expected = re.fullmatch(rb"([0-9a-f]{64})  " + re.escape((NAME + ".zip").encode()) + rb"\r?\n?", sums)
    if not expected or hashlib.sha256(archive).hexdigest() != expected[1].decode():
        raise ValueError("Unexpected SHA256SUMS.txt or ZIP digest")
    path = folder / (NAME + ".zip")
    with path.open("xb") as f:
        f.write(archive)
    with zipfile.ZipFile(path) as z:
        files = z.infolist()
        if len(files) > 2500 or sum(f.file_size for f in files) > MAX_BYTES * 4:
            raise ValueError("Unexpected unpacked size")
        seen = set()
        for f in files:
            raw = f.filename.rstrip("/")
            key = unicodedata.normalize("NFC", raw).casefold()
            segments = raw.split("/")
            kind = stat.S_IFMT(f.external_attr >> 16)
            if (segments[0] != NAME or any(s in ("", ".", "..") or s.endswith((" ", ".")) for s in segments)
                    or "\\" in raw or ":" in raw or not raw.isprintable() or key in seen
                    or kind not in (0, stat.S_IFREG, stat.S_IFDIR)):
                raise ValueError("Unexpected ZIP member")
            seen.add(key)
        if z.testzip() is not None:
            raise ValueError("Damaged ZIP")
        z.extractall(folder)
    pkg = folder / NAME
    check_package(pkg)
    return pkg


def check_verified(result, project, intent):
    target = project.resolve() / ".agents/skills"
    paths = {name: str(target / name / "SKILL.md") for name in SKILLS}
    if (result.get("version") != VERSION or result.get("installed") is not True
            or result.get("verified_count") != len(SKILLS) or result.get("enabled_paths") != paths
            or result.get("target") != str(target) or result.get("manual") != str(target / MANUAL)
            or result.get("entry") != paths["wechat-scrm-onboarding"]
            or result.get("next_action") != ("stop" if intent == "install" else "onboard")):
        raise ValueError("Installation result does not match the requested release or project")


def bootstrap(project, intent):
    if sys.version_info < (3, 10):
        raise ValueError("Use an existing Python 3.10+ interpreter")
    if not project.is_absolute() or not project.is_dir():
        raise ValueError("Choose the existing customer project")
    tmp = Path(tempfile.mkdtemp(prefix="wechat-skills-")).resolve()
    keep = False
    stage = "checksum_download"
    try:
        sums = fetch("SHA256SUMS.txt", 1024)
        stage = "zip_download"
        archive = fetch(NAME + ".zip", MAX_BYTES)
        stage = "verify_and_extract"
        pkg = unpack(tmp, archive, sums)
        stage = "install_and_verify"
        process = subprocess.run([sys.executable, "-E", "-s", "-B", "-X", "utf8", str(pkg / "scripts/start.py"),
                                  "--project", str(project), "--intent", intent],
                                 cwd=pkg, capture_output=True, encoding="utf-8", timeout=120)
        result = json.loads(process.stdout)
        if (result.get("status"), process.returncode) not in (
                ("verified", 0), ("blocked", 2), ("permission_required", 3), ("host_unverified", 4)):
            raise ValueError("No verifiable installation result")
        if result["status"] == "verified":
            check_verified(result, project, intent)
        result["distribution"] = {"version": VERSION, "sha256": hashlib.sha256(archive).hexdigest(),
                                  "url": URL + NAME + ".zip"}
        keep = bool(result.get("portable") or result.get("approval_command"))
        if keep:
            result["temporary_package"] = str(pkg)
        return result, process.returncode
    except (OSError, http.client.HTTPException, ValueError, TypeError, AttributeError, RuntimeError, subprocess.SubprocessError,
            zipfile.BadZipFile, EOFError) as exc:
        reason = type(exc).__name__
        if isinstance(exc, urllib.error.HTTPError):
            reason = "HTTP_" + str(exc.code)
        elif isinstance(exc, urllib.error.URLError):
            reason = type(exc.reason).__name__
        return dict(status="blocked", version=VERSION, next_action="review", stage=stage, reason=reason,
                    message="未完成核验。请检查所示步骤，不要覆盖已有文件或跳过校验。"), 2
    finally:
        if not keep:
            shutil.rmtree(tmp, ignore_errors=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--project", required=True, type=Path)
    p.add_argument("--intent", choices=("install", "start"), default="install")
    args = p.parse_args()
    try:
        result, code = bootstrap(args.project, args.intent)
    except (OSError, http.client.HTTPException, ValueError, TypeError, AttributeError, RuntimeError, subprocess.SubprocessError,
            zipfile.BadZipFile, EOFError) as exc:
        result = dict(status="blocked", version=VERSION, next_action="review",
                      message="下载、校验或安装步骤未完成。先核对现有状态，不要覆盖或绕过授权。",
                      reason=type(exc).__name__)
        code = 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
