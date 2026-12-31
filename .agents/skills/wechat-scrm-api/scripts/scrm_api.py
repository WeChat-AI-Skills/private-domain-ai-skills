#!/usr/bin/env python3
"""Read-only SCRM client. Only the bundled, reviewed request shapes can reach the network."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import http.client
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

sys.dont_write_bytecode = True
BASE = Path(__file__).resolve().parents[1]
REF = BASE / "references"
sys.path.insert(0, str(BASE / "scripts"))
sys.path.insert(0, str(BASE.parent / "wechat-scrm-operator/scripts"))
import api_guide
import readback
from page_checks import PageChecks
from result_checks import UnexpectedResult, project
import scrm

PIN = "sha256:3a738463fdf8c9e0e23e7cd1258df637263f58e11f693a9724d17d6460432050"
TOKEN = "WECHAT_SCRM_API_TOKEN"
MAX_BYTES = 8 * 1024 * 1024
TIMEOUT = 15
SENSITIVE = {"avatar", "device_imei", "token", "password", "cookie", "authorization"}
MOBILE = re.compile(r"(?<!\d)(?:\+?86[- ]?)?(1[3-9]\d)[- ]?\d{4}[- ]?(\d{4})(?!\d)")


class Invalid(ValueError):
    """Only static, controlled text is safe for CLI diagnostics."""


class RemoteError(Exception):
    def __init__(self, code, msg):
        self.code = code
        self.msg = msg


class IncompleteGroupScope(Invalid):
    """The target room could not be independently verified."""


class NetworkError(Exception):
    pass


def require(ok, message):
    if not ok:
        raise Invalid(message)


def local_json(path):
    if not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise Invalid("需要有限大小的本地 JSON 文件。")
    return api_guide.strict_json(path.read_text(encoding="utf-8"))


def specifications():
    table = local_json(REF / "endpoints.json")
    profile = local_json(REF / "api-profile.json")
    registry = scrm.load_registry(BASE)
    routes = table["endpoints"]
    require(all(x["live_status"] == "not_verified" for x in (table, profile, registry))
            and scrm.input_digest(routes) == PIN and len(routes) == 18, "接口规格变更，请重新核对安装包。")
    ops = registry["operations"]
    expected = {v["operation"] for v in routes.values()}
    require(set(ops) == set(profile["operations"]) == expected and len(ops) == 7
            and len(registry["adapters"]) == 1 and set(registry["adapters"][0]["operation_ids"]) == expected,
            "操作登记不完整。")
    for op, record in ops.items():
        names = {n for n, d in routes.items() if d["operation"] == op}
        definitions = profile["operations"][op]["endpoints"]
        schemas = record["input_schema"]["properties"]
        require(set(schemas) == names == set(definitions) and record["effect"] == "read",
                "接口与操作登记不一致。")
        for name in names:
            endpoint = routes[name]
            required = {k for k, x in endpoint["request"].items() if x["required"]}
            require(endpoint["path"] == "/api/" + name and endpoint["method"] == "POST"
                    and endpoint["effect"] == "read" and set(schemas[name]["properties"]) == set(endpoint["request"])
                    and set(schemas[name]["required"]) == required == set(definitions[name]["required"])
                    and endpoint["time_fields"] == definitions[name]["time_fields"], "字段登记不一致。")
    return routes, registry


def sanitize(value, secret):
    if isinstance(value, str):
        return MOBILE.sub(r"\1****\2", value.replace(secret, "[redacted]"))
    if isinstance(value, list):
        return [sanitize(v, secret) for v in value]
    if isinstance(value, dict):
        return {sanitize(k, secret): sanitize(str(v) if k.casefold() == "phone" and type(v) is int else v, secret)
                for k, v in value.items()
                if k.casefold() not in SENSITIVE}
    return value


def output_folder(dest):
    dest = dest.expanduser().resolve()
    require(not dest.is_relative_to(BASE.parent) and not any(
        p.name == "skills" and p.parent.name in {".agents", ".codex"} for p in (dest, *dest.parents)),
        "请选择技能目录之外的私有工作区。")
    require(not any((p / ".git").exists() and (p / "manifest.json").is_file()
                    and (p / ".agents/skills/wechat-scrm-api").is_dir() for p in (dest, *dest.parents)),
            "结果不得放在分发仓库中。")
    if dest.exists():
        require(dest.is_dir(), "输出位置应为目录。")
    return dest


def store(dest, prefix, obj, secret):
    data = json.dumps(sanitize(obj, secret), ensure_ascii=False, indent=2, allow_nan=False)
    require(secret not in data, "结果包含不应保存的字段。")
    dest.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=dest, prefix=prefix+"-",
                                     suffix=".json", delete=False) as stream:
        stream.write(data + "\n")
        return stream.name


def request(url, path, params, token, header):
    """Direct connection, no proxies, URL joins or redirects. No retries on application errors."""
    body = json.dumps(params, ensure_ascii=False, allow_nan=False).encode()
    conn_type = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
    for attempt in range(3):
        conn = conn_type(url.hostname, url.port, timeout=TIMEOUT)
        try:
            conn.request("POST", url.path.rstrip("/") + path, body,
                         {"Content-Type": "application/json", header: token})
            response = conn.getresponse()
            if 500 <= response.status < 600:
                raise OSError("server")
            if not 200 <= response.status < 300:
                raise NetworkError
            raw = response.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise NetworkError
            try:
                result = api_guide.strict_json(raw)
            except (ValueError, RecursionError):
                raise NetworkError from None
            if not isinstance(result, dict) or type(result.get("code")) is not int:
                raise NetworkError
            if result["code"] != 0:
                msg = result.get("msg")
                raise RemoteError(result["code"], msg[:512] if isinstance(msg, str) else "")
            if "data" not in result:
                raise NetworkError
            return result["data"]
        except (OSError, http.client.HTTPException):
            if attempt == 2:
                raise NetworkError from None
            time.sleep(0.2 * (attempt + 1))
        finally:
            conn.close()


def unpage(data, page):
    if (not isinstance(data, dict) or type(data.get("current_page")) is not int
            or data["current_page"] != page or type(data.get("page_total")) is not int
            or data["page_total"] < 0 or type(data.get("list")) is not list
            or (data["page_total"] < page and data["list"])):
        raise NetworkError
    return data["list"], data["page_total"]


def convert(params, spec, zone):
    values = {}
    for key, fmt in spec["time_fields"].items():
        if key in params:
            moment = scrm.timestamp(params[key]).astimezone(zone)
            values[key] = moment
            params[key] = (int(moment.timestamp()) if fmt == "epoch" else
                           moment.strftime("%Y-%m-%d" if fmt == "date" else "%Y-%m-%d %H:%M:%S"))
    for start, end in (("start", "end"), ("start_date", "end_date"), ("start_time", "end_time")):
        if start in values and end in values:
            require(values[start].timestamp() <= values[end].timestamp(), "起止时间顺序错误。")


def valid_string(x):
    return isinstance(x, str) and bool(x.strip()) and x == x.strip() and x.isprintable()


class Session:
    def __init__(self, args, out):
        self.args, self.out = args, out
        self.routes, self.registry = specifications()
        b = self.binding = local_json(args.binding)
        scrm.check_binding(b, self.registry)
        require(b["adapter"]["adapter_id"] == "supplied-scrm-api" and b["adapter"]["transport"] == "api"
                and b["adapter"]["provider_id"] == "customer-scrm" and b["host"]["session_ref"] == "env:" + TOKEN
                and set(b["operations"]) == set(self.registry["operations"]), "需要完整的 API 绑定和环境变量引用。")
        self.zone = ZoneInfo(b["time_zone"])
        self.url = urlsplit(b["entry_url"])
        require(re.fullmatch(r"(?:/[A-Za-z0-9_~-]+)*/?", self.url.path)
                and "?" not in b["entry_url"] and "#" not in b["entry_url"], "入口路径无效。")
        self.header = os.getenv(TOKEN + "_HEADER", "token")
        require(re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", self.header)
                and self.header.lower() not in {"host", "content-type", "content-length", "connection", "upgrade",
                                               "transfer-encoding", "cookie", "proxy-authorization", "expect"},
                "认证头名称无效。")
        require(TOKEN in os.environ, "缺少凭据环境变量。")
        out.update(binding_id=b["binding_id"], binding_revision=b["binding_revision"],
                   time_zone_assumed=b["time_zone"])
        self.account = b["account_id"]
        if args.command == "doctor":
            return
        self.token = os.environ[TOKEN]
        require(valid_string(self.token) and self.token.isascii(), "凭据格式无效。")
        require(b["environment"] != "synthetic" or self.url.hostname in ("127.0.0.1", "::1"),
                "合成绑定只允许本机回环。")
        require(not self.url.hostname.endswith(".invalid"), "示例地址不可联网。")
        self.dest = output_folder(args.output_dir)
        self.approval = bool(args.approval_ref and args.approval_ref.strip())
        self.limit = args.max_pages if args.max_pages is not None else 3
        require(self.limit > 0 and args.page >= 1 and args.size > 0, "页码和数量必须为正数。")
        require(not args.all or (args.max_pages is not None and self.approval), "全量读取需要页数上限和签核引用。")
        require(args.command == "read" or args.page == 1, "工作号核对和回读从第一页开始。")
        self.mapping = {}
        self.room_cache = set()
        self.room_counts = {}
        self.rows_seen = 0

    def scope(self, operation):
        require(self.binding["operations"][operation]["availability"] != "unsupported", "绑定未开放该操作。")

    def load_probe(self, path):
        proof = local_json(path)
        require(proof["binding_digest"] == scrm.input_digest(self.binding)
                and proof["account"]["account_id"] == self.account, "工作号记录与绑定不一致，需重新 probe。")
        self.mapping = proof["account"]

    def prepare(self, name, params):
        spec = self.routes[name]
        op = spec["operation"]
        self.scope(op)
        args = self.args
        require(isinstance(params, dict) and not ({"page", "size"} & params.keys()), "分页请使用命令行选项。")
        params = dict(params)
        if "account_wx" in spec["request"]:
            wx = self.mapping.get("wx_account")
            require(valid_string(wx) and "," not in wx, "工作号微信号为空或不明确，先核实。")
            supplied = params.setdefault("account_wx", wx)
            require(supplied == wx or supplied == [wx], "请求超出绑定工作号。")
        if spec["paginated"]:
            params["page"] = args.page
            if "size" in spec["request"]:
                params["size"] = args.size
            require(self.approval or self.limit * params.get("size", 50) <= 500,
                    "预计超过 500 条，需提供覆盖该范围的签核引用。")
        if name in ("getProductTag", "getNewFriendCount", "getMsgByDate"):
            require(self.approval, "企业级或整日查询需要额外的范围签核引用。")
        if name == "getMessage":
            require(valid_string(params.get("friend_wx")), "请限定一位好友。")
        if name == "friendSns":
            require(params.get("is_myself", 0) in (0, 1)
                    and (("friend_wx" in params) != (params.get("is_myself") == 1)),
                    "请选择本人动态或指定一位好友。")
        if name == "getDevices":
            require(type(self.mapping.get("device_id")) is int or valid_string(self.mapping.get("device_id")), "需要先核实绑定工作号的设备。")
        if name == "getFriends":
            require(params.get("status", 0) in (0, 1, 2), "好友状态值无效。")
        if "time_sort" in params:
            require(params["time_sort"] in ("asc", "desc"), "排序方向无效。")
        schema = self.registry["operations"][op]["input_schema"]
        scrm.check_shape({name: params}, schema)
        convert(params, spec, self.zone)
        api_guide.check({**spec, "mode": "query_candidate"}, params, True)
        for key in ("friend_wx", "wx_id", "room_id"):
            if key in params:
                values = params[key] if isinstance(params[key], list) else [params[key]]
                require(all(valid_string(v) and "," not in v for v in values), "对象标识不明确。")
        return params

    def include(self, name, row, params):
        if "tenant_id" in row and row["tenant_id"] != self.binding["tenant_id"]:
            return False
        if name in ("getFriends", "getConversations") and "wx_id" in params:
            ids = params["wx_id"] if isinstance(params["wx_id"], list) else [params["wx_id"]]
            if row.get("wx_id") not in ids:
                return False
        if name in ("getMessage", "getSnsCommentLikeCount") and "friend_wx" in params:
            ids = params["friend_wx"] if isinstance(params["friend_wx"], list) else [params["friend_wx"]]
            if row.get("friend_wx") not in ids:
                return False
        if name == "getFriends" and "friend_wx" in params:
            if params["friend_wx"] not in (row.get("wx_account"), row.get("wx_id")):
                return False
        if name == "friendSns":
            expected = self.mapping.get("wx_id") if params.get("is_myself") == 1 else params["friend_wx"]
            if not valid_string(expected) or row.get("wx_id") != expected:
                return False
            if "snsId" in params and row.get("snsId") != params["snsId"]:
                return False
        if name == "getGroupFriends" and row.get("room_id", params["room_id"]) != params["room_id"]:
            return False
        if "account_id" in row and row["account_id"] != self.account:
            return False
        if name == "getAccounts":
            return row.get("account_id") == self.account
        if name == "getDevices":
            return type(row.get("id")) in (str, int) and str(row["id"]) == str(self.mapping["device_id"])
        own = {v for v in (self.mapping.get("wx_account"), self.mapping.get("wx_id")) if valid_string(v)}
        if name in ("searchFriendByName", "getLabels", "getSnsCommentLikeCount") or "account_wx" in row:
            if row.get("account_wx") not in own:
                return False
        if name == "getGroups":
            values = row.get("accounts")
            if not isinstance(values, list) or not any(v in own for v in values if isinstance(v, str)):
                return False
            row["accounts"] = [v for v in values if isinstance(v, str) and v in own]
        return True

    def fetch(self, name, params, *, first_page=None):
        spec = self.routes[name]
        payload = self.prepare(name, params)
        if name == "getGroupFriends" and payload["room_id"] not in self.room_cache:
            groups, incomplete = self.fetch("getGroups", {}, first_page=1)
            match = [g for g in groups if g.get("room_id") == payload["room_id"]]
            if incomplete or len(match) != 1 or not valid_string(match[0].get("group_id")):
                self.out["truncated"] = True
                raise IncompleteGroupScope("群归属或群标识未唯一核实，请核对分页、群映射和工作号。")
            self.room_cache.add(payload["room_id"])
            self.room_counts[payload["room_id"]] = match[0].get("friend_num")
        checks = PageChecks(name, self.mapping.get("wx_id"))
        records = []
        total, last, expected_count, seen = None, None, None, 0
        first_page = first_page or self.args.page
        if spec["path"] not in self.out["endpoints"]:
            self.out["endpoints"].append(spec["path"])
        partial = spec["paginated"] and first_page > 1
        for index in range(self.limit):
            if spec["paginated"]:
                payload["page"] = first_page + index
            self.out["network_performed"] = True
            data = request(self.url, spec["path"], payload, self.token, self.header)
            if spec["paginated"]:
                last = payload["page"]
                batch, pages = unpage(data, last)
                if total is not None and pages != total:
                    partial = True
                total = pages
                count = data.get("count")
                if type(count) is not int or count < 0 or (expected_count is not None and count != expected_count):
                    partial = True
                expected_count = count
            else:
                if name == "getNewFriendCount" and isinstance(data, (dict, list)):
                    self.out["response_shape"] = {
                        "kind": "object" if isinstance(data, dict) else "array", "size": len(data)
                    }
                batch = [data] if isinstance(data, dict) else data
            if not isinstance(batch, list) or not all(isinstance(row, dict) for row in batch):
                raise NetworkError
            self.out["pages_read"] += 1
            self.rows_seen += len(batch)
            if self.rows_seen > 500 and not self.approval:
                raise Invalid("实际读取超过 500 条，已停止且不保存本次结果，请核对签核范围。")
            seen += len(batch)
            for row in batch:
                if self.include(name, row, payload):
                    if checks.accept(row):
                        records.append(row)
                        continue
                    partial = True
                    warning = "标识重复、映射冲突或工作号不一致，相关记录已过滤。"
                else:
                    self.out["scope_filtered"] = self.out.get("scope_filtered", 0) + 1
                    # Account/device/name queries may include unrelated accounts. A group
                    # explicitly attributed to other accounts is also outside this binding.
                    other_group = (name == "getGroups" and isinstance(row.get("accounts"), list)
                                   and bool(row["accounts"]) and all(valid_string(x) for x in row["accounts"])
                                   and not set(row["accounts"]).intersection(
                                       (self.mapping.get("wx_account"), self.mapping.get("wx_id"))))
                    if not other_group and name not in ("getAccounts", "getDevices", "searchFriendByName"):
                        partial = True
                    warning = "部分记录与请求范围不符，已过滤。"
                if warning not in self.out["warnings"]:
                    self.out["warnings"].append(warning)
            if last is None or last >= total:
                break
        partial |= last is not None and (last < total or seen != expected_count)
        if name == "getGroups" and checks.ambiguous_rooms:
            records = [g for g in records if g.get("room_id") not in checks.ambiguous_rooms]
        if name == "getGroupFriends" and "nickname" not in payload:
            expected = self.room_counts.get(payload["room_id"])
            if type(expected) is int and expected_count != expected:
                self.out["warnings"].append("成员总数与群资料不一致，仅作局部观察。")
                partial = True
        self.out["truncated"] |= partial
        self.out["page_total"] = total
        return records, partial


    def probe_prefix(self):
        return "probe-" + scrm.input_digest(self.binding).split(":")[1]

    def probe(self):
        self.out["operation"] = "accounts_list"
        rows, truncated = self.fetch("getAccounts", {})
        self.out["count"] = len(rows)
        require(len(rows) == 1 and not truncated, "工作号未唯一命中或分页不完整，先核实工作号并调整读取范围。")
        row = rows[0]
        keys = self.routes["getAccounts"]["fields"]
        account = {k: row[k] for k in keys if k in row}
        for key in ("status", "online"):
            require(type(account.get(key)) is int and account[key] in (0, 1), "工作号状态待核实。")
        card = {"binding_digest": scrm.input_digest(self.binding), "observed_at": self.out["observed_at"],
                "account": account, "enabled": account["status"] == 0, "online": account["online"] == 1}
        self.out["environment_card"] = {k: card[k] for k in ("enabled", "online")}
        self.out["data_path"] = store(self.dest, self.probe_prefix(), card, self.token)
        if not card["enabled"] or not card["online"]:
            self.out["warnings"].append("工作号停用或离线，需核实状态后重新探测。")

    def prior(self):
        path = self.args.probe_file
        if path is None:
            matches = [p for p in self.dest.glob(self.probe_prefix() + "-*.json")
                       if not p.is_symlink() and p.is_file()]
            require(matches, "请先在同一工作区核对工作号，或指定匹配的探测文件。")
            path = max(matches, key=lambda p: p.stat().st_mtime_ns)
        self.load_probe(path)
        require(self.mapping.get("status") == 0 and self.mapping.get("online") == 1,
                "请确认工作号已启用且在线，重新核对。")

    def read(self, data):
        require(type(data) is dict and data.keys() == {"endpoint", "params"}, "需要接口名和查询参数对象。")
        name = data["endpoint"]
        require(isinstance(name, str) and name in self.routes and self.routes[name]["operation"] == self.args.operation,
                "该操作与接口组合未开放。")
        self.out["operation"] = self.args.operation
        spec = self.routes[name]
        fields = spec["fields"]
        if self.args.fields is not None:
            selected = [s.strip() for s in self.args.fields.split(",")]
            require(all(s in fields for s in selected), "只允许请求规格中列出的返回字段。")
            fields = selected
        if name == "getMsgByDate":
            require("date" in data["params"], "整日读取请指定日期。")
        records, _ = self.fetch(name, data["params"])
        result = project(name, records, fields, self.out)
        self.out["count"] = len(result)
        self.out["data_path"] = store(self.dest, self.args.operation, result, self.token)
        self.out["sample"] = []
        if self.args.fields:
            # Never echo names, identifiers, message text or unexpected free text in the terminal.
            for row in result[:5]:
                preview = {k: v for k, v in row.items()
                           if (k in {"online", "status", "is_friend", "friend_count", "unread_num"}
                               and type(v) in (bool, int))
                           or (k == "phone" and MOBILE.fullmatch(str(v)))}
                if preview:
                    self.out["sample"].append(sanitize(preview, self.token))

    def normalized(self, slot, params):
        account = self.account
        if slot == "messages":
            rows, partial = self.fetch("getMessage", {"friend_wx": params["target_id"],
                                                      "start_time": params["start"], "end_time": params["end"]})
            for r in rows:
                if type(r.get("type")) is not int or type(r.get("is_send")) is not int:
                    partial = True
                r.update(account_id=account, target_id=r.get("friend_wx"), event_id=r.get("msg_id"),
                         occurred_at=r.get("create_time"), outgoing=r.get("is_send"), kind=r.get("type"))
        elif slot == "posts":
            require(valid_string(self.mapping.get("wx_id")), "缺本人稳定标识，无法核对动态。")
            rows, partial = self.fetch("friendSns", {"is_myself": 1})
            for r in rows:
                r.update(account_id=account, own=r.get("wx_id") == self.mapping["wx_id"],
                         event_id=r.get("snsId"), occurred_at=r.get("create_time"))
        elif slot == "members":
            try:
                rows, partial = self.fetch("getGroupFriends", {"room_id": params["room_id"]})
            except IncompleteGroupScope:
                return [], True
            for r in rows:
                r.setdefault("room_id", params["room_id"])
                r.update(account_id=account, target_id=r.get("wx_id"))
        elif slot == "relations":
            rows, partial = self.fetch("getFriends", {"wx_id": params["target_id"]})
            for r in rows:
                r.update(account_id=account, target_id=r.get("wx_id"))
        else:
            raise Invalid("不支持的回读类型。")
        return rows, partial

    def receipt(self, task):
        require(task["account_id"] == self.account and task.get("tenant_id") == self.binding["tenant_id"],
                "原单企业或工作号不匹配。")
        if task["operation"] == "group_invite":
            self.scope("groups_members")
        require(self.approval or len(task["targets"]) <= 500, "大范围回读需要签核引用。")
        result = readback.build_receipt(task, self.normalized, datetime.now(timezone.utc))
        self.out["truncated"] |= result["truncated"]
        self.out.update(operation=task["operation"], count=len(task["targets"]),
                        warnings=self.out["warnings"] + result["warnings"],
                        data_path=store(self.dest, "readback", result, self.token))


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Invalid("命令或选项无效，请使用 --help 核对。")


def arguments(argv):
    cli = Parser(description=__doc__, allow_abbrev=False)
    sub = cli.add_subparsers(dest="command", required=True)
    for command in ("doctor", "probe", "read", "readback"):
        p = sub.add_parser(command, allow_abbrev=False)
        p.add_argument("--binding", type=Path, required=True)
        if command != "doctor":
            p.add_argument("--output-dir", type=Path, default=Path("runtime/scrm-api"))
            p.add_argument("--page", type=int, default=1)
            p.add_argument("--size", type=int, default=50)
            p.add_argument("--max-pages", type=int)
            p.add_argument("--all", action="store_true")
            p.add_argument("--approval-ref")
        if command in {"read", "readback"}:
            p.add_argument("--input", type=Path, required=True)
            p.add_argument("--probe-file", type=Path)
        if command == "read":
            p.add_argument("--operation", required=True)
            p.add_argument("--fields")
    return cli.parse_args(argv)


def main(argv=None):
    out = dict(schema_version="scrm-api-output/1.0", command=None, operation=None, endpoints=[],
               observed_at=datetime.now(timezone.utc).isoformat(), network_performed=False, execution_performed=False,
               live_status="not_verified", authorization="not_verified", count=0, pages_read=0, page_total=None,
               truncated=False, data_path=None, sample=[], warnings=[])
    rc = 0
    session = None
    try:
        args = arguments(argv)
        out["command"] = args.command
        session = Session(args, out)
        if args.command == "doctor":
            out.update(status="valid", operations=len(session.registry["operations"]), endpoint_count=len(session.routes))
        elif args.command == "probe":
            session.probe()
        else:
            data = local_json(args.input)
            session.prior()
            if args.command == "read":
                session.read(data)
            else:
                session.receipt(data)
    except (Invalid, UnexpectedResult) as exc:
        rc = 2 if not out["network_performed"] else 4
        out["error"] = str(exc)
    except RemoteError as exc:
        rc = 3
        out.update(code=exc.code, msg="平台返回业务错误，请按业务码和请求时间排查。")
    except NetworkError:
        rc = 4
        out["error"] = "连接、响应结构或工作号范围核对失败，请查阅客户环境记录。"
    except (ValueError, OSError, KeyError, TypeError, AttributeError, IndexError, OverflowError, RuntimeError):
        rc = 4 if out["network_performed"] else 2
        out["error"] = "本地输入、时区、绑定、返回格式或工作区异常，请核实。"
    out["offline_only"] = not out["network_performed"]
    if session and hasattr(session, "token"):
        out = sanitize(out, session.token)
    print(json.dumps(out, ensure_ascii=False, allow_nan=False))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
