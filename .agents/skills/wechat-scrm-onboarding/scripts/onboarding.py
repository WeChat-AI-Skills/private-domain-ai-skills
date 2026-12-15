#!/usr/bin/env python3
"""Local-only draft handoff and preview. No host activation, approval or sending."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import unicodedata

CARD_DIR = Path("上岗进度")
SCOPE = ("task_id", "tenant_id", "account_id")
PREVIEW = (*SCOPE, "content_version", "customer_text", "attachments")
VISUAL_CONTEXT = (*SCOPE, "content_version", "customer_text", "subject", "purpose")
IMAGE_FIELDS = {"path", "sha256", "viewed", "observed_subject", "evidence",
                "purpose_match", "visible_text", "text_match"}
INTERNAL = re.compile(
    r"给这次交付打分|评分卡|自评|扣分依据|内部(?:记录|说明|备注|评分|诊断|回执|使用)|"
    r"老板摘要|对账明细|工具日志|诊断信息|任务编号|任务号|顾客编号|客户编号|(?:租户|任务|工作号|账号)id|"
    r"(?<![a-z0-9])jev(?![a-z0-9])|self[_-]?score|(?:task|tenant|account)[_-]?id|(?:agent|模型)评分",
    re.IGNORECASE,
)


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def identifier(value):
    check(isinstance(value, str) and re.fullmatch(r"[\w-]{1,80}", value),
          "invalid project-local identifier")
    return value


def no_duplicate_keys(pairs):
    obj = {}
    for key, value in pairs:
        check(key not in obj, "duplicate JSON key")
        obj[key] = value
    return obj


def local_file(path):
    """Only explicit project-relative regular files, excluding managed skill trees."""
    check(not path.is_absolute() and ".." not in path.parts and
          not any(part.startswith(".") for part in path.parts), "invalid project file path")
    check(not any(p.is_symlink() for p in (path, *path.parents)) and path.is_file(),
          "missing or linked file")
    return path


def read(path):
    data = json.loads(local_file(path).read_text(encoding="utf-8"), object_pairs_hook=no_duplicate_keys)
    check(isinstance(data, dict), "expected a JSON object")
    return data


def create(path, data):
    with open(path, "x", encoding="utf-8", opener=lambda name, flags: os.open(name, flags, 0o600)) as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def project_ref():
    # Fail closed if a copied card shows up in a different project.
    cwd = Path.cwd()
    return hashlib.sha256(f"{cwd}:{cwd.stat().st_dev}:{cwd.stat().st_ino}".encode()).hexdigest()


def check_goal(goal):
    check(isinstance(goal, str) and 0 < len(goal.strip()) <= 400, "missing or overly long draft goal")


def handoff(args):
    check(not CARD_DIR.is_symlink(), "linked progress directory")
    check(not CARD_DIR.exists() or CARD_DIR.is_dir(), "invalid progress directory")
    check((args.tenant is None) == (args.account is None), "provide both tenant and account")
    scope = None
    if args.tenant is not None:
        scope = (identifier(args.tenant), identifier(args.account))
    if args.id is not None:
        identifier(args.id)
    if args.command in ("save", "done"):
        check(args.allow_save, "local save requires permission")
        in_skills = any(x in Path.cwd().parts for x in (".agents", ".codex"))
        in_bundle = Path(".agents/skills/wechat-scrm-onboarding/SKILL.md").exists() and Path("manifest.json").exists()
        check(not in_skills and not in_bundle, "use the customer project, not the skill bundle")
    if args.command == "save":
        check_goal(args.goal)
        CARD_DIR.mkdir(mode=0o700, exist_ok=True)
        record = dict(task_id=args.id, tenant_id=args.tenant, account_id=args.account,
                      project_ref=project_ref(), mode="draft_only", phase="awaiting_reload",
                      goal=args.goal, receipt=".wechat-ai-skills-receipt.json")
        check(not (CARD_DIR / (args.id + ".done")).exists(), "task ID already used")
        create(CARD_DIR / (args.id + ".json"), record)
        return {"status": "saved", "task_id": args.id}

    matches = []
    for path in sorted(CARD_DIR.glob("*.json")):
        if args.id is not None and path.stem != args.id:
            continue
        card = read(path)
        check(card.get("project_ref") == project_ref() and
              card.get("mode") == "draft_only" and card.get("phase") == "awaiting_reload"
              and card.get("task_id") == path.stem, "invalid or foreign progress card")
        for key in SCOPE:
            identifier(card.get(key))
        if scope is not None and scope != (card["tenant_id"], card["account_id"]):
            continue
        marker = path.with_suffix(".done")
        if marker.exists() or marker.is_symlink():
            check(read(marker).get("delivered_sha256") == hashlib.sha256(path.read_bytes()).hexdigest(),
                  "inconsistent delivery marker")
            continue
        check_goal(card.get("goal"))
        matches.append(card)
    if args.command == "done":
        check(len(matches) == 1, "no matching unfinished task")
        path = CARD_DIR / (args.id + ".json")
        create(path.with_suffix(".done"), {"delivered_sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
        return {"status": "draft_delivered", "task_id": args.id}
    if not matches:
        return {"status": "missing"}
    if scope is None:
        return {"status": "confirm_scope"}
    if len(matches) > 1:
        return {"status": "choose", "choices": [{k: c[k] for k in ("task_id", "goal")} for c in matches]}
    return {"status": "draft", **{k: matches[0][k] for k in (*SCOPE, "goal")}}


def compact(text):
    return "".join(ch for ch in unicodedata.normalize("NFKC", text)
                   if not ch.isspace() and unicodedata.category(ch) != "Cf")


def known(value):
    """Reject missing or explicitly inconclusive observations, not a vision model."""
    if not isinstance(value, str):
        return False
    key = "".join(c for c in unicodedata.normalize("NFKC", value).casefold() if c.isalnum())
    if key in {"", "无", "暂无", "na", "none", "null", "tbd", "pending", "unverified", "unsure"}:
        return False
    return not any(word in key for word in ("未知", "不确定", "未确认", "无法确认", "待核", "待定",
                                            "看不清", "未读", "不清楚", "未看", "无法辨认", "未识别",
                                            "unknown", "unclear", "uncertain", "unreadable"))


def check_visual(args, draft, approved):
    """Bind an upstream review to the exact content. Never infer a match from a hash."""
    path = args.visual_review
    check(path is not None, "visual review required for attachments")
    review = read(path)
    check(not path.samefile(args.draft) and not path.samefile(args.approved),
          "separate visual review required")
    check(set(review) == {*VISUAL_CONTEXT, "reviewer", "images"} and known(review["reviewer"]),
          "incomplete visual review")
    check(all(known(draft.get(k)) and draft[k] == approved.get(k) for k in ("subject", "purpose")),
          "missing or unapproved subject or purpose")
    check(all(draft[k] == review[k] for k in VISUAL_CONTEXT), "visual review context changed")
    images = review["images"]
    check(isinstance(images, list) and len(images) == len(draft["attachments"]),
          "review every attachment in order")
    for n, (entry, item) in enumerate(zip(images, draft["attachments"]), 1):
        label = f"image {n}: "
        check(isinstance(entry, dict) and set(entry) == IMAGE_FIELDS, label + "incomplete review")
        check(all(entry[k] == item[k] for k in ("path", "sha256")), label + "file or order changed")
        check(entry["viewed"] is True, label + "image not viewed")
        check(entry["observed_subject"] == draft["subject"], label + "subject mismatch")
        check(entry["purpose_match"] is True, label + "purpose mismatch or uncertain")
        visible = entry["visible_text"]
        check((visible == "无" or known(visible)) and not INTERNAL.search(compact(visible))
              and entry["text_match"] is True,
              label + "visible text conflicts or is unreadable")
        detail = entry["evidence"]
        check(known(detail) and sum(c.isalnum() for c in detail) >= 6
              and item["sha256"] not in detail.casefold() and Path(item["path"]).name not in detail
              and compact(detail) not in {compact(s) for s in
                                         (draft["subject"], draft["purpose"], draft["customer_text"], visible)}
              and not re.fullmatch(r"(?:已|图文|图片|画面|完全|一致|相符|匹配|通过|核对|审核|确认|无误|[。，、！])+",
                                   compact(detail)),
              label + "describe concrete visual details")


def preview(args):
    draft = read(args.draft)
    approved = read(args.approved)
    check(not args.draft.samefile(args.approved) and approved.get("status") == "approved",
          "separate approved snapshot required")
    check(all(k in draft and k in approved and draft[k] == approved[k] for k in PREVIEW),
          "missing field or approved snapshot mismatch")
    for key in SCOPE:
        identifier(draft[key])
    version = draft["content_version"]
    check(isinstance(version, str) and version.strip(), "missing content version")
    text = draft["customer_text"]
    check(isinstance(text, str) and text.strip(), "empty customer text")
    check(not INTERNAL.search(compact(text)) and not any(ord(ch) < 32 and ch not in "\r\n\t" for ch in text),
          "possible internal notes in customer text")
    files = draft["attachments"]
    check(isinstance(files, list), "attachments must be an array")
    documents = [args.draft, args.approved]
    if args.visual_review is not None:
        documents.append(local_file(args.visual_review))
    seen = {(s.st_dev, s.st_ino) for s in map(Path.stat, documents)}
    for item in files:
        check(isinstance(item, dict) and set(item) == {"path", "sha256"} and
              isinstance(item["path"], str), "invalid attachment")
        path = local_file(Path(item["path"]))
        stat = path.stat()
        file_id = (stat.st_dev, stat.st_ino)
        check(file_id not in seen, "duplicate or internal document attachment")
        seen.add(file_id)
        digest = hashlib.sha256()
        with path.open("rb") as f:
            for block in iter(lambda: f.read(65536), b""):
                digest.update(block)
        check(stat.st_size and item["sha256"] == digest.hexdigest(), "empty or changed attachment")
    if files:
        check_visual(args, draft, approved)
    else:
        check(args.visual_review is None, "unexpected visual review without attachments")
    return {"customer_text": text, "attachments": files}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for action in ("save", "resume", "done"):
        cmd = sub.add_parser(action)
        for option in ("--tenant", "--account", "--id"):
            cmd.add_argument(option, required=action != "resume")
        if action != "resume":
            cmd.add_argument("--allow-save", action="store_true")
        if action == "save":
            cmd.add_argument("--goal", required=True)
    payload = sub.add_parser("payload")
    payload.add_argument("draft", type=Path)
    payload.add_argument("approved", type=Path)
    payload.add_argument("--visual-review", type=Path, help="separate per-image review for attached images")
    args = parser.parse_args()
    try:
        result = preview(args) if args.command == "payload" else handoff(args)
        print(json.dumps(result, ensure_ascii=False))
    except (OSError, ValueError, RecursionError) as e:
        print("Stopped:", e if isinstance(e, ValueError) and not isinstance(e, UnicodeError)
              else "cannot safely process project files", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
