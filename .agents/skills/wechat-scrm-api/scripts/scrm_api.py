#!/usr/bin/env python3
"""Read-only SCRM client. Only the bundled, reviewed request shapes can reach the network."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import signal
import sys
import tempfile
import threading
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
from transport import NetworkError, RemoteError, Transport

PIN = "sha256:3a738463fdf8c9e0e23e7cd1258df637263f58e11f693a9724d17d6460432050"
TOKEN = "WECHAT_SCRM_API_TOKEN"
MAX_BYTES = 8 * 1024 * 1024
TIMEOUT = 15
SENSITIVE = {"avatar", "device_imei", "token", "password", "cookie", "authorization"}
MOBILE = re.compile(r"(?<!\d)(?:\+?86[- ]?)?(1[3-9]\d)[- ]?\d{4}[- ]?(\d{4})(?!\d)")

DEFAULT_OUTPUT = Path("runtime/scrm-api")
ACCOUNT_IDS = {"account_id", "wx_id", "wx_account", "device_id"}
ROW_IDS = ACCOUNT_IDS | {"id", "friend_id", "account_wx", "account_wxid", "friend_wx", "msg_id",
                         "conversation_id", "relation_id", "sns_id", "snsId", "group_id", "room_id",
                         "roomowner", "_id", "pid"}
RECEIPT_IDS = {
    ("task_id",), ("tenant_id",), ("account_id",), ("room_id",), ("content_version",),
    ("expected_targets", "*"), ("items", "*", "target_id"), ("items", "*", "event_id"),
    ("items", "*", "evidence_ref"), ("membership", "*", "target_id"), ("relation_checks", "*", "target_id"),
}


class ReadInterrupted(Exception):
    def __init__(self, signum):
        self.signum = signum


class Invalid(ValueError):
    """Only static, controlled text is safe for CLI diagnostics."""


class IncompleteGroupScope(Invalid):
    """The target room could not be independently verified."""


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


def identifier(kind, path):
    # Only fields in projected records qualify. Nested message bodies are always text.
    if kind == "probe":
        return path == ("binding_digest",) or (path[:-1] == ("account",) and path[-1] in ACCOUNT_IDS)
    if kind == "rows":
        if len(path) == 2 and path[0] == "*":
            return path[1] in ROW_IDS
        if path == ("*", "accounts", "*"):
            return True
        # Only the projected product tag tree permits nested tag identifiers.
        return (len(path) >= 4 and path[-1] in {"_id", "pid"}
                and path[:-1] == ("*",) + ("children", "*") * ((len(path) - 2) // 2))
    if kind == "receipt":
        return path in RECEIPT_IDS
    return False


def sanitize(value, secret, *, kind="masked", path=()):
    if isinstance(value, str):
        if identifier(kind, path):
            require(secret not in value, "标识包含凭据，无法安全保存，请核对字段。")
            return value
        text = value.replace(secret, "[redacted]")
        if kind == "cli" and path in {("data_path",), ("error_path",)}:
            return text
        return MOBILE.sub(r"\1****\2", text)
    if isinstance(value, list):
        return [sanitize(v, secret, kind=kind, path=path + ("*",)) for v in value]
    if isinstance(value, dict):
        return {sanitize(k, secret): sanitize(v, secret, kind=kind, path=path + (k,))
                for k, v in value.items() if k.casefold() not in SENSITIVE}
    if type(value) in (int, float):
        number = str(int(value)) if type(value) is int or value.is_integer() else str(value)
        if secret in number:
            require(not identifier(kind, path), "标识包含凭据，无法安全保存，请核对字段。")
            return "[redacted]"
        if not identifier(kind, path) and MOBILE.fullmatch(number):
            return MOBILE.sub(r"\1****\2", number)
        if path and path[-1].casefold() == "phone":
            return number
    return value


def output_folder(dest):
    default = dest.expanduser().absolute() == DEFAULT_OUTPUT.absolute()
    dest = dest.expanduser().resolve()
    require(not default or dest == DEFAULT_OUTPUT.absolute(), "默认输出目录不能指向其他位置，请指定私有目录。")
    require(not dest.is_relative_to(BASE.parent) and not any(
        p.name == "skills" and p.parent.name in {".agents", ".codex"} for p in (dest, *dest.parents)),
        "请选择技能目录之外的私有工作区。")
    require(not any((p / ".git").exists() and (p / "manifest.json").is_file()
                    and (p / ".agents/skills/wechat-scrm-api").is_dir() for p in (dest, *dest.parents)),
            "结果不得放在分发仓库中。")
    if dest.exists():
        require(dest.is_dir(), "输出位置应为目录。")
    return dest


def protect_default(dest):
    if dest != DEFAULT_OUTPUT.absolute():
        return
    ignore = dest / ".gitignore"
    try:
        with ignore.open("x", encoding="utf-8") as stream:
            stream.write("*\n")
    except FileExistsError:
        # Never overwrite local rules or trust a symlink to a different project.
        require(not ignore.is_symlink() and ignore.is_file() and ignore.stat().st_size <= 1024
                and ignore.read_bytes().rstrip(b"\r\n") == b"*",
                "默认输出目录的 .gitignore 规则有冲突，请核对或另选私有输出目录。")


def store(dest, prefix, obj, secret, *, kind="masked"):
    data = json.dumps(sanitize(obj, secret, kind=kind), ensure_ascii=False, indent=2, allow_nan=False)
    require(secret not in data, "结果包含不应保存的字段。")
    payload = (data + "\n").encode("utf-8")
    dest.mkdir(mode=0o700, parents=True, exist_ok=True)
    protect_default(dest)
    stream = tempfile.NamedTemporaryFile(dir=dest, prefix=prefix+"-", suffix=".json", delete=False)
    try:
        with stream:
            stream.write(payload)
    except OSError:
        Path(stream.name).unlink(missing_ok=True)
        raise
    return stream.name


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


def check_setup(binding, out):
    """Give actionable, field-only errors before the full shared contract validation."""
    missing = []
    entry = binding.get("entry_url") if isinstance(binding, dict) else None
    try:
        url = urlsplit(entry) if valid_string(entry) else None
    except ValueError:
        url = None
    if isinstance(binding, dict) and binding.get("environment") == "customer":
        template = local_json(REF / "examples/binding.example.json")
        hostname = url.hostname if url else None
        if not hostname or hostname.rstrip(".").endswith(".invalid"):
            missing.append("entry_url")
        host = binding.get("host")
        for scope, example, prefix, fields in (
                (binding, template, "", ("tenant_id", "account_id")),
                (host if isinstance(host, dict) else {}, template["host"], "host.", ("name", "version"))):
            for key in fields:
                if not valid_string(scope.get(key)) or scope[key] == example[key]:
                    missing.append(prefix + key)
    token = os.getenv(TOKEN)
    if not valid_string(token) or not token.isascii():
        missing.append(TOKEN)
    if missing:
        out.update(status="incomplete", unfilled=missing)
        if TOKEN in missing:
            raise Invalid("缺少凭据环境变量。" if token is None else "凭据为空或格式无效，请核对受控环境。")
        if missing == ["entry_url"]:
            raise Invalid("entry_url 缺少有效主机名或仍为模板地址，请填写实际 HTTPS 入口。")
        raise Invalid("绑定仍含模板占位值或无效字段，请先按接入说明填写。")

    def reject(field, hint):
        out.update(status="incomplete", unfilled=[field])
        raise Invalid(hint)

    if url is None:
        reject("entry_url", "entry_url 需要填写有效的 HTTPS 入口地址。")
    if "?" in entry or "#" in entry:
        reject("entry_url", "entry_url 不得包含查询参数或片段，请移除问号、井号及其后内容。")
    allow_http = binding.get("allow_http")
    if url.scheme == "http" and allow_http is not True:
        reject("allow_http", "entry_url 使用 HTTP 且 allow_http 未明确放行，请优先改用 HTTPS。")
    if type(allow_http) is not bool:
        reject("allow_http", "allow_http 必须为布尔值，使用 HTTPS 时请设为 false。")
    try:
        scrm.check_entry_url(entry, allow_http)
    except ValueError:
        reject("entry_url", "entry_url 格式无效，请核对协议、主机、端口并移除登录凭据。")
    if not re.fullmatch(r"(?:/[A-Za-z0-9_~-]+)*/?", url.path):
        reject("entry_url", "entry_url 路径无效，请核对入口路径。")
    return token


class Session:
    def __init__(self, args, out):
        self.args, self.out = args, out
        self.routes, self.registry = specifications()
        b = self.binding = local_json(args.binding)
        self.token = check_setup(b, out)
        try:
            self.zone = ZoneInfo(b["time_zone"])
        except (KeyError, TypeError, ValueError, OSError):
            out.update(status="incomplete", unfilled=["time_zone"])
            raise Invalid("time_zone 无效或本机缺少时区数据，请核对 IANA 时区名称及本机时区库。") from None
        scrm.check_binding(b, self.registry)
        require(b["adapter"]["adapter_id"] == "supplied-scrm-api" and b["adapter"]["transport"] == "api"
                and b["adapter"]["provider_id"] == "customer-scrm" and b["host"]["session_ref"] == "env:" + TOKEN
                and set(b["operations"]) == set(self.registry["operations"]), "需要完整的 API 绑定和环境变量引用。")
        self.url = urlsplit(b["entry_url"])
        self.header = os.getenv(TOKEN + "_HEADER", "token")
        require(re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", self.header)
                and self.header.lower() not in {"host", "content-type", "content-length", "connection", "upgrade",
                                               "transfer-encoding", "cookie", "proxy-authorization", "expect"},
                "认证头名称无效。")
        self.account = b["account_id"]
        if b["environment"] == "customer" and self.url.scheme == "http" and b["allow_http"] is True:
            from ipaddress import ip_address

            hostname = self.url.hostname.rstrip(".")
            try:
                local = ip_address(hostname).is_loopback
            except ValueError:
                local = hostname == "localhost"
            if not local:
                out["warnings"].append("非本机 HTTP 连接会明文传输凭据和业务数据，请改用 HTTPS。")
        if args.command == "doctor":
            return
        require(b["environment"] != "synthetic" or self.url.hostname in ("127.0.0.1", "::1"),
                "合成绑定只允许本机回环。")
        require(not self.url.hostname.endswith(".invalid"), "示例地址不可联网。")
        interval = getattr(args, "min_interval_ms", 0)
        require(interval >= 0, "请求间隔不能为负数。")
        self.transport = Transport(out, TIMEOUT, MAX_BYTES, interval)
        self.dest = output_folder(args.output_dir)
        require(not MOBILE.search(str(self.dest)) and self.token not in str(self.dest),
                "输出目录包含敏感信息，请另选不含手机号和凭据的私有目录。")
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
        require(not any(re.search(r"1[3-9]\d\*{4}\d{4}", str(self.mapping.get(key, "")))
                        for key in ACCOUNT_IDS), "旧探测文件的工作号标识已被遮盖，请重新 probe。")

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
            if isinstance(row.get("account_wx"), (dict, list)):
                raise NetworkError("unexpected_shape")
            if row.get("account_wx") not in own:
                return False
        if name == "getGroups":
            values = row.get("accounts")
            if not isinstance(values, list) or not all(valid_string(v) for v in values):
                return False
            if not any(v in own for v in values):
                return False
            row["accounts"] = [v for v in values if v in own]
        return True

    def expected_filter(self, name, row):
        """Silence only normal exclusions, never missing ownership or conflicting tenants."""
        if row.get("tenant_id", self.binding["tenant_id"]) != self.binding["tenant_id"]:
            return False
        if name == "getAccounts":
            return valid_string(row.get("account_id")) and row["account_id"] != self.account
        if name == "getDevices":
            device = row.get("id")
            return (type(device) is int or valid_string(device)) and str(device) != str(self.mapping["device_id"])
        own = (self.mapping.get("wx_account"), self.mapping.get("wx_id"))
        if name == "searchFriendByName":
            return valid_string(row.get("account_wx")) and row["account_wx"] not in own
        if name == "getGroups":
            accounts = row.get("accounts")
            return (isinstance(accounts, list) and bool(accounts)
                    and all(valid_string(x) and x not in own for x in accounts))
        return False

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
            data = self.transport.request(self.url, spec["path"], payload, self.token, self.header)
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
                    if self.expected_filter(name, row):
                        continue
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
        self.out["data_path"] = store(self.dest, self.probe_prefix(), card, self.token, kind="probe")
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
        self.out["data_path"] = store(self.dest, self.args.operation, result, self.token, kind="rows")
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
        failure, completed = None, 0
        cancelled, reading = None, False

        def interrupt(signum, frame):
            nonlocal cancelled
            if cancelled is None:
                cancelled = ReadInterrupted(signum)
                # Wake a blocked read or sleep, but never interrupt receipt assembly or storage.
                if reading:
                    raise cancelled

        def read_until_error(slot, params):
            nonlocal failure, completed, reading
            if failure is not None or cancelled is not None:
                return [], True
            try:
                try:
                    reading = True
                    if cancelled is not None:
                        return [], True
                    rows, partial = self.normalized(slot, params)
                finally:
                    reading = False
            except (NetworkError, RemoteError, ReadInterrupted) as exc:
                # Recovery only covers a failed read. Never bypass input or scope guards.
                failure = exc
                return [], True
            if slot != "members":
                completed += 1
            return rows, partial

        handlers = {}
        try:
            if threading.current_thread() is threading.main_thread():
                for sig in (signal.SIGINT, signal.SIGTERM):
                    handlers[sig] = signal.signal(sig, interrupt)
            result = readback.build_receipt(task, read_until_error, datetime.now(timezone.utc))
            self.out["truncated"] |= result["truncated"]
            self.out.update(operation=task["operation"], count=len(task["targets"]),
                            warnings=self.out["warnings"] + result["warnings"],
                            data_path=store(self.dest, "readback", result, self.token, kind="receipt"))
        finally:
            for sig, handler in handlers.items():
                signal.signal(sig, handler)
        if failure is not None or cancelled is not None:
            self.out["completed_count"] = completed
            raise failure or cancelled

    def record_error(self, failure):
        # Redact before cutting so the boundary can never retain a credential prefix.
        message = sanitize(failure.msg, self.token)[:512]
        record = {"endpoint": failure.endpoint, "code": failure.code, "msg": message,
                  "observed_at": datetime.now(timezone.utc).isoformat()}
        try:
            self.out["error_path"] = store(self.dest, "error", record, self.token)
        except (OSError, ValueError):
            self.out["warnings"].append("业务错误详情未能安全保存，请检查私有工作区。")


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
            p.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
            p.add_argument("--page", type=int, default=1)
            p.add_argument("--size", type=int, default=50)
            p.add_argument("--max-pages", type=int)
            p.add_argument("--all", action="store_true")
            p.add_argument("--approval-ref")
        if command in {"read", "readback"}:
            p.add_argument("--input", type=Path, required=True)
            p.add_argument("--probe-file", type=Path)
        if command == "readback":
            p.add_argument("--min-interval-ms", type=int, default=200,
                           help="回读相邻请求间的最短等待毫秒数，默认 200。")
        if command == "read":
            p.add_argument("--operation", required=True)
            p.add_argument("--fields")
    return cli.parse_args(argv)


def main(argv=None):
    out = dict(schema_version="scrm-api-output/1.0", command=None, operation=None, endpoints=[],
               observed_at=datetime.now(timezone.utc).isoformat(), network_performed=False, execution_performed=False,
               live_status="not_verified", authorization="not_verified", count=0, pages_read=0, page_total=None,
               truncated=False, data_path=None, sample=[], warnings=[], responses_received=0)
    rc = 0
    session = None
    try:
        args = arguments(argv)
        out["command"] = args.command
        session = Session(args, out)
        b = session.binding
        out.update(binding_id=b["binding_id"], binding_revision=b["binding_revision"],
                   time_zone_assumed=b["time_zone"])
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
        if isinstance(exc, UnexpectedResult):
            out["failure_kind"] = "unexpected_shape"
    except ReadInterrupted as exc:
        rc = 128 + exc.signum
        out.update(failure_kind="interrupted", error="回读已中断，请核对已保存的回执和未完成的对象。")
    except RemoteError as exc:
        rc = 3
        out.update(code=exc.code, msg="平台返回业务错误，请按业务码和请求时间排查。")
        session.record_error(exc)
    except NetworkError as exc:
        rc = 4
        out.update(failure_kind=exc.kind, error=str(exc))
        if exc.status is not None:
            out["http_status"] = exc.status
    except (ValueError, OSError, KeyError, TypeError, AttributeError, IndexError, OverflowError, RuntimeError):
        rc = 4 if out["network_performed"] else 2
        out["error"] = "本地输入、时区、绑定、返回格式或工作区异常，请核实。"
    out["offline_only"] = not out["network_performed"]
    if session is not None:
        out = sanitize(out, session.token, kind="cli")
    print(json.dumps(out, ensure_ascii=False, allow_nan=False))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
