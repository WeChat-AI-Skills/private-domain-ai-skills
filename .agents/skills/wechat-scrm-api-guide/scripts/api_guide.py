#!/usr/bin/env python3
"""Local Markdown API index. Never import code, fetch URLs or issue API requests."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
from pathlib import Path

MAX_DOCUMENT = 8 * 1024 * 1024
MAX_INPUT = 1024 * 1024
HEAD = re.compile(r"^(#{1,2})\s+(?:(\d+)(?:\s*\.\s*\d+)*[、.．)\s]+)?(.+?)\s*$")
FENCE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
ROUTE = re.compile(r"(?:(GET|POST|PUT|PATCH|DELETE)\s+)?(/[A-Za-z0-9._~{}:/-]+)", re.I)
LABELS = {
    "path": {"请求地址", "接口地址", "请求路径", "endpoint", "url", "path", "request url"},
    "request": {"请求参数", "请求字段", "request parameters", "parameters", "request"},
    "response": {"返回参数", "响应参数", "返回字段", "response", "response fields"},
}
TYPE_NAMES = {"integer": "int", "str": "string", "boolean": "bool", "list": "array",
              "float": "number", "dict": "object"}
REQUIRED = {"是": True, "否": False, "yes": True, "no": False, "true": True, "false": False}
ACTION = re.compile(r"发送|群发|推送|回传|通知|新增|添加|创建|更新|修改|删除|写入|撤回|转发|"
                    r"清[零空除]|标记|转移|转让|移入|归档|邀请|踢人|退出|呼叫|拨打|加好友|通过申请|"
                    r"下发|让手机|触发|自动执行|变更|取消|(?:send|create|update|delete|mark|move|clear|post|"
                    r"forward|notify|invite|publish|trigger|enqueue|start|modify|archive|reset|remove)\b", re.I)
READ = re.compile(r"^(?:查[询看]|获取|读取|搜索|检测|统计|列出|根据|[\u4e00-\u9fff]+(?:统计|记录|列表|信息)$|"
                  r"(?:get|list|find|show|search|read|check|count)\b)", re.I)


class Problem(ValueError):
    """Only controlled diagnostics may be printed."""


def pairs(entries):
    value = {}
    for key, item in entries:
        if key in value:
            raise ValueError("duplicate")
        value[key] = item
    return value


def reject(_):
    raise ValueError("non-finite")


def finite_float(value):
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("non-finite")
    return result


def strict_json(raw):
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=reject, parse_float=finite_float)


def visible_lines(text):
    """Keep line numbers. Fence contents never supply headings, prose or fields."""
    open_fence = None
    examples = []
    lines = text.splitlines()
    masked = list(lines)
    for i, line in enumerate(lines):
        marker = FENCE.match(line)
        if open_fence:
            char, width, start, is_json = open_fence
            if marker and marker[1][0] == char and len(marker[1]) >= width and not marker[2].strip():
                if is_json:
                    try:
                        strict_json("\n".join(lines[start:i]))
                        valid = True
                    except (ValueError, RecursionError):
                        valid = False
                    examples.append((start, valid))
                open_fence = None
            masked[i] = ""
        elif marker:
            open_fence = (marker[1][0], len(marker[1]), i + 1, marker[2].strip().lower() == "json")
            masked[i] = ""
    if open_fence:
        raise Problem(f"第 {open_fence[2]} 行代码围栏未闭合。")
    return masked, examples


def cells(line):
    return [v.strip().strip("`").replace(r"\_", "_") for v in line.strip().strip("|").split("|")]


def tables(lines, start):
    found, warnings = [], []
    current = None
    for offset, line in enumerate(lines):
        if "|" not in line:
            current = None
            continue
        row = cells(line)
        if current is None and row[0].casefold() in {"参数名", "字段", "字段名", "name", "field", "parameter"}:
            if len(row) < 3 or row[1].casefold() not in {"类型", "参数类型", "type"} or row[2].casefold() not in {
                    "必须", "必填", "是否必填", "是否必须", "required"}:
                raise Problem(f"第 {start+offset} 行的字段表头不受支持。")
            current = {}
            found.append(current)
            continue
        if re.fullmatch(r":?-+:?", row[0]):
            continue
        if current is None or len(row) < 3 or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]*", row[0]):
            raise Problem(f"第 {start+offset} 行字段表格式异常。")
        name = row[0]
        required = REQUIRED.get(row[2].casefold())
        kinds = [TYPE_NAMES.get(x, x) for x in re.split(r"\s*/\s*", row[1].casefold())]
        if required is None or not all(re.fullmatch(r"[a-z]+", k) for k in kinds):
            raise Problem(f"第 {start+offset} 行类型或必填标记未知。")
        spec = {"types": kinds, "required": required}
        if name in current:
            if current[name] != spec:
                raise Problem(f"第 {start+offset} 行同名字段定义冲突。")
            warnings.append(f"第 {start+offset} 行重复字段已去重。")
        current[name] = spec
    if any(not t for t in found):
        raise Problem(f"第 {start} 行附近有空表。")
    return found, warnings


def extract(text):
    lines, examples = visible_lines(text)
    headings = [(i, h) for i, line in enumerate(lines) if (h := HEAD.match(line))]
    roots = [(i, m) for i, m in headings if m[1] == "#"]
    result = []
    seen = set()
    if len(roots) > 2000 or len(headings) > 16000:
        raise Problem("请按业务域拆分过大的文档。")
    for pos, (start, title) in enumerate(roots):
        end = roots[pos+1][0] if pos+1 < len(roots) else len(lines)
        children = [(i, h) for i, h in headings if start < i < end and len(h[1]) == 2]
        blocks = []
        for j, (i, child) in enumerate(children):
            label = child[3].rstrip("：: ").casefold()
            kind = next((k for k, names in LABELS.items() if label in names), "other")
            stop = children[j+1][0] if j+1 < len(children) else end
            blocks.append((kind, i + 2, lines[i+1:stop]))
        kinds = [x[0] for x in blocks]
        if not set(kinds).intersection(LABELS):
            continue
        if any(kinds.count(k) != 1 for k in LABELS) or not kinds.index("path") < kinds.index("request") < kinds.index("response"):
            raise Problem(f"第 {start+1} 行起的地址、请求或返回小节缺失、重复或顺序异常。")
        _, _, path_lines = blocks[kinds.index("path")]
        paths = [line.strip().lstrip("> ").strip("` ") for line in path_lines if line.strip()]
        route = ROUTE.fullmatch(paths[0]) if len(paths) == 1 else None
        if not route or "//" in route[2] or ".." in route[2].split("/"):
            raise Problem(f"第 {start+1} 行起需要一条无主机、无查询串的相对路径。")
        method, path = (route[1] or "").upper(), route[2]
        if (method, path) in seen:
            raise Problem(f"第 {start+1} 行起的地址重复，需核对版本。")
        seen.add((method, path))
        source_number = title[2] or str(start+1)
        if any(r["id"] == source_number for r in result):
            raise Problem(f"第 {start+1} 行章节编号不唯一。")
        warnings, req, nested, response = [], [], [], []
        for j in range(kinds.index("request"), len(blocks)):
            kind, number, body = blocks[j]
            fields, notes = tables(body, number)
            warnings.extend(notes)
            if kind == "request":
                if not fields and " ".join(body).strip(" >。\t").casefold() not in ("无", "无参数", "none", "n/a"):
                    raise Problem(f"第 {number} 行附近缺少明确的请求字段。")
                req = fields[0] if fields else {}
                nested.extend(fields[1:])
            elif j < kinds.index("response"):
                nested.extend(fields)
            else:
                response.extend(fields)
        if not response:
            raise Problem(f"第 {start+1} 行起缺返回字段表。")
        # Hints only. The operator must independently check the description and side effects.
        overview = " ".join(lines[start+1:children[0][0]])
        descriptions = " ".join(line for kind, _, body in blocks if kind != "path"
                                for line in body if not line.strip().startswith("|")
                                and not re.match(r"^[\w.]+\s*=", line.strip()))
        field_notes = " ".join(line for _, _, body in blocks for line in body if line.strip().startswith("|"))
        possible_effect = re.search(r"触发|自动|回传|下发|查找不到|查询不到|未匹配时|派发|enqueue|triggers?|fallback",
                                    field_notes, re.I)
        name = title[3].strip()
        if len(name) > 120 or any(c in name for c in "<>`[]") or "://" in name:
            raise Problem(f"第 {start+1} 行标题请改为简短的纯文本。")
        intent = re.sub(r"(创建|发送|添加|删除)的|是否已加好友", "", name + " " + overview + " " + descriptions)
        if (method in {"PUT", "PATCH", "DELETE"} or possible_effect
                or ACTION.search(intent) or re.search(r"进行(?:评论|点赞)|标为已读", intent)):
            mode = "action_or_effect"
        elif READ.search(name) or READ.search(overview.strip(" >")):
            mode = "query_candidate"
        else:
            mode = "unknown"
        checks = [(no, ok) for no, ok in examples if start < no <= end]
        result.append(dict(id=source_number, line=start+1, name=name, path=path, method=method or None,
                           mode=mode, request=req, nested_tables=nested, response_tables=response,
                           warnings=warnings, json_blocks=len(checks),
                           invalid_json_lines=[no for no, ok in checks if not ok]))
    if not result:
        raise Problem("未发现兼容的接口章节，按格式说明核对本地 Markdown。")
    return result


def read_document(source):
    if not source.is_file():
        raise Problem("需要本地文档文件。")
    with source.open("rb") as handle:
        raw = handle.read(MAX_DOCUMENT+1)
    if len(raw) > MAX_DOCUMENT:
        raise Problem("本地文档超过 8 MiB。")
    entries = extract(raw.decode("utf-8-sig"))
    return {"format": 1, "sha256": hashlib.sha256(raw).hexdigest(), "endpoints": entries}


def write_private(index):
    """Save only under the local user's private data directory, outside version control."""
    base = Path.home() / ".local/share/wechat-scrm-api-guide"
    actual = base.resolve()
    if base.is_symlink() or any((p / ".git").exists() for p in (actual, *actual.parents)):
        raise Problem("索引目录处在 Git 工作树内或为链接，请使用内存检索。")
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name == "posix" and (base.stat().st_mode & 0o077 or base.stat().st_uid != os.getuid()):
        raise Problem("需要仅当前用户可访问的本地索引目录。")
    dest = base / (index["sha256"] + ".json")
    data = (json.dumps(index, ensure_ascii=False, indent=2) + "\n").encode()
    try:
        fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        if (dest.is_symlink() or not dest.is_file() or dest.stat().st_size != len(data)
                or (os.name == "posix" and dest.stat().st_mode & 0o077) or dest.read_bytes() != data):
            raise Problem("已有索引内容不同或路径异常，已保留原件。") from None
    else:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
    return dest.name


def check(entry, req, confirmed):
    if entry["mode"] != "query_candidate" or not confirmed:
        raise Problem("仅可对已独立核对无副作用的查询候选做离线预检。")
    if not isinstance(req, dict) or req.keys() - entry["request"].keys():
        raise Problem("请求必须是对象，且不能包含表外字段。")
    tests = {"int": lambda v: type(v) is int, "number": lambda v: type(v) in (int, float),
             "string": lambda v: type(v) is str and v.strip(), "array": lambda v: type(v) is list and v,
             "bool": lambda v: type(v) is bool, "object": lambda v: type(v) is dict}
    for key, spec in entry["request"].items():
        if spec["required"] and key not in req:
            raise Problem(f"缺少必填字段 {key}。")
        if key in req:
            if not all(t in tests for t in spec["types"]):
                raise Problem(f"{key} 类型未经支持，需人工核对。")
            if not any(tests[t](req[key]) for t in spec["types"]):
                raise Problem(f"{key} 类型不符或值为空。")
    for key in ("page", "size", "limit", "page_size", "pageSize"):
        if key in req and type(req[key]) is int and req[key] < 1:
            raise Problem(f"离线预检要求 {key} 为正数，先核对分页与全量读取风险。")
    return {"checked": True, "fields": sorted(req), "scope": "仅离线检查顶层字段，不验证权限、语义或实际执行。"}


def main():
    p = argparse.ArgumentParser(description="SCRM 授权文档离线索引。无需密钥，不联网。")
    p.add_argument("source", type=Path, help="本地 UTF-8 Markdown")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build").add_argument("--save", action="store_true", help="保存私有索引，默认仅内存")
    sub.add_parser("find").add_argument("term", nargs="?", default="")
    sub.add_parser("show").add_argument("id")
    chk = sub.add_parser("check")
    chk.add_argument("id")
    chk.add_argument("--reviewed-query", action="store_true")
    args = p.parse_args()
    try:
        index = read_document(args.source)
        entries = index["endpoints"]
        if args.cmd == "build":
            output = {"count": len(entries), "json_blocks": sum(e["json_blocks"] for e in entries),
                      "invalid_json_lines": [i for e in entries for i in e["invalid_json_lines"]],
                      "warnings": [w for e in entries for w in e["warnings"]]}
            if args.save:
                output["saved_index"] = write_private(index)
        elif args.cmd == "find":
            term = args.term.casefold()
            output = [{k: e[k] for k in ("id", "line", "name", "mode")} for e in entries
                      if term in " ".join((e["name"], e["path"], *e["request"])).casefold()]
        else:
            entry = next((e for e in entries if e["id"] == args.id), None)
            if not entry:
                raise Problem("未匹配编号，请先 find。")
            if args.cmd == "show":
                output = entry
            else:
                raw = sys.stdin.buffer.read(MAX_INPUT+1)
                if len(raw) > MAX_INPUT:
                    raise Problem("合成请求超过 1 MiB。")
                output = check(entry, strict_json(raw.decode("utf-8")), args.reviewed_query)
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return 0
    except Problem as error:
        detail = str(error)
    except (OSError, ValueError, RecursionError):
        detail = "无法读取或解析，请核对本地文件权限、编码及 JSON 格式，避免重复键。"
    print(json.dumps({"error": detail}, ensure_ascii=False), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
