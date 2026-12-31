#!/usr/bin/env python3
"""Project-only first install and onboarding from an already checked release.

Run only on an installation request. No updates, global installs, automatic
privilege changes, model turns or business actions. The caller owns the ZIP
verification and decides whether to request a single host approval.
"""
from __future__ import annotations

import argparse
import errno
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

import install_skills
import verify_install

ROOT = install_skills.ROOT
SKILLS = Path(".agents/skills")
ENTRY = Path("wechat-scrm-onboarding/SKILL.md")
MANUAL = ENTRY.parent / "references/scrm-onboarding-manual.md"
EXIT = {"verified": 0, "blocked": 2, "permission_required": 3, "host_unverified": 4}
HOST_ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError)
START_ERRORS = HOST_ERRORS + (RuntimeError,)


def project_path(path: Path) -> Path:
    if not path.is_absolute() or ".." in path.parts or not str(path).isprintable():
        raise ValueError("Use an absolute customer project path without traversal")
    # macOS exposes its temporary directories via these system aliases.
    if sys.platform == "darwin" and path.parts[1:2] in (("tmp",), ("var",)):
        alias = Path(*path.parts[:2])
        if alias.resolve() == Path("/private") / alias.name:
            path = Path("/private") / path.relative_to("/")
    project = path.resolve(strict=True)
    if (project != path or not project.is_dir() or project == project.parent
            or project == Path.home().resolve() or {".agents", ".codex"}.intersection(project.parts)
            or project.is_relative_to(ROOT) or ROOT.is_relative_to(project / ".agents")):
        raise ValueError("Choose a normal customer project outside the skill bundle and user home root")
    return project


def check_target(project: Path) -> Path:
    target = project / SKILLS
    for directory in (project, target.parent, target):
        if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
            raise ValueError(f"Expected an ordinary project directory: {directory}")
    if not project.is_dir() or target.resolve() != target:
        raise ValueError("Project or target path changed")
    receipt = target / install_skills.RECEIPT
    if receipt.is_symlink() or (receipt.exists() and not receipt.is_file()):
        raise ValueError("Invalid or linked installation receipt")
    lock = target / install_skills.LOCK
    if lock.is_symlink() or lock.exists() or any(target.glob(".wechat-ai-skills-stage-*")):
        raise ValueError("Review an active or interrupted installation first")
    return target


def retry(project: Path, intent: str) -> str:
    argv = [sys.executable, "-E", "-s", "-B", "-X", "utf8", str(ROOT / "scripts/start.py"),
            "--project", str(project), "--intent", intent]
    return subprocess.list2cmdline(argv) if os.name == "nt" else shlex.join(argv)


def start(project: Path, intent: str = "install") -> dict:
    result = dict(version=None, intent=intent, project=str(project), target=None,
                  installed=False, portable=False, verified_count=0, enabled_paths={},
                  manual=None, model="not_checked", live_access="not_checked")

    def fallback(status, message, **details):
        # No alternate copy is made. A draft may use the checked package in place.
        if intent == "start":
            result.update(portable=True, manual=str(ROOT / SKILLS / MANUAL),
                          entry=str(ROOT / SKILLS / ENTRY))
            message += " 可直接从已核验的包只读上岗，限本地草稿。"
        return dict(result, status=status, message=message, **details)

    try:
        if intent not in ("start", "install"):
            raise ValueError("Unknown intent")
        project = project_path(project)
        target = check_target(project)
        result.update(project=str(project), target=str(target))
        plan = install_skills.install(ROOT, target, dry_run=True)
        result.update(version=plan["version"], unchanged=plan["unchanged"])
        if (len(plan["skills"]) != 17 or "wechat-scrm-api" not in plan["skills"]
                or not (ROOT / SKILLS / MANUAL).read_text(encoding="utf-8").strip()):
            raise ValueError("Missing skills or empty manual")
        if plan["unchanged"]:
            result["installed"] = True
        else:
            # Reject a second copy shadowing already enabled skills before writing.
            try:
                rows = verify_install.list_enabled(project)
                collisions = set()
                for row in rows:
                    if row.get("enabled") is not True or row["name"] not in plan["skills"]:
                        continue
                    path = row.get("path")
                    if not isinstance(path, str) or not path.strip() or not path.isprintable():
                        path = "[path unavailable]"
                    collisions.add(f"{row['name']} -> {path}")
            except HOST_ERRORS:
                return fallback("host_unverified", "宿主预检不可用，未安装。请检查 Codex 命令和项目加载环境。",
                                next_action="check_host")
            if collisions:
                raise ValueError("Enabled skills already exist. Verify original paths:\n"
                                 + "\n".join(sorted(collisions)))
            check_target(project)
            try:
                install_skills.install(ROOT, target)
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EPERM, errno.EROFS):
                    raise
                return fallback("permission_required", "当前项目写入受限，未核实安装。可为这条命令申请一次项目写入授权。"
                                "拒绝后不再尝试，不改装其他目录。", next_action="request_project_write",
                                approval_command=retry(project, intent))
            check_target(project)
            if not install_skills.install(ROOT, target, dry_run=True)["unchanged"]:
                raise ValueError("Installed files do not match the release")
            result["installed"] = True

        try:
            rows = verify_install.list_enabled(project)
        except HOST_ERRORS:
            return fallback("host_unverified", "技能文件已核对，宿主加载未核实。请在同一项目重载 Codex 后复核。",
                            next_action="reload_host")
        check_target(project)
        check = verify_install.verify(target, project, lambda _: rows)
        result.update(check)
        result["entry"] = str(target / ENTRY)
        if check["status"] != "verified":
            if any(check["missing_or_conflicting"].values()):
                raise ValueError("Unexpected enabled paths. Review missing_or_conflicting before continuing")
            return fallback("host_unverified", "技能文件已核对，宿主未启用全部技能。请重载同一项目再复核。",
                            next_action="reload_host")
        if intent == "install":
            return dict(result, next_action="stop",
                        message=f"{check['verified_count']} 项技能与上岗说明书已核对。只安装，到此停止。")
        return dict(result, next_action="onboard", message="读取上岗入口和说明书。已有目标直接做草稿，"
                    "未指定任务时只给第 00 节五项菜单。不登录后台、不发布。")
    except START_ERRORS as exc:
        return dict(result, status="blocked", next_action="review", message="请先核对阻断原因，不要覆盖或自动升级。",
                    error=str(exc))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--intent", choices=("install", "start"), default="install")
    args = parser.parse_args()
    result = start(args.project, args.intent)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return EXIT[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
