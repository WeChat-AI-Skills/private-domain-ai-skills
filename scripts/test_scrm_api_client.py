"""CLI integration tests. All requests terminate at an ephemeral loopback server."""
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
from threading import Thread
import unittest

SKILLS = Path(__file__).resolve().parents[1] / ".agents/skills"
API = SKILLS / "wechat-scrm-api"
CLIENT = API / "scripts/scrm_api.py"
TOKEN_ENV = "WECHAT_SCRM_API_TOKEN"
ACCOUNT = {"account_id": "account-demo", "wx_account": "demo-handle", "wx_id": "demo-stable",
           "nickname": "demo", "status": 0, "online": 1, "device_id": 42}
WHEN = "2024-02-02T17:23:45+00:00"
EPOCH = int(datetime.fromisoformat(WHEN).timestamp())


def page(records, current=1, total=1):
    return {"count": len(records) * total, "current_page": current, "page_total": total, "list": records}


class BusinessReply(Exception):
    """Synthetic per-request failure in an otherwise successful batch."""


class Loopback(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.server.calls.append((self.path, {}))
        self.send_error(404)

    def do_POST(self):
        params = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        server = self.server
        server.calls.append((self.path, params))
        if self.headers.get(server.header) != server.secret or self.headers.get_content_type() != "application/json":
            self.send_error(403)
            return
        if server.behavior == "timeout":
            # Hold the response open until the client times out and closes its socket.
            self.request.settimeout(2)
            try:
                if self.rfile.read(1) == b"":
                    server.timed_out += 1
            except TimeoutError:
                pass
            self.close_connection = True
            return
        if server.behavior == "disconnect":
            self.close_connection = True
            return
        if server.behavior == "redirect":
            self.send_response(307)
            self.send_header("Location", f"http://localhost:{server.server_port}/moved")
            self.end_headers()
            return
        if isinstance(server.behavior, int):
            self.send_error(server.behavior)
            return
        if server.error:
            body = server.error
        else:
            try:
                payload = server.reply(self.path, params)
            except BusinessReply as exc:
                body = {"code": exc.args[0], "msg": exc.args[1]}
            except ConnectionAbortedError:
                self.close_connection = True
                return
            else:
                body = {"code": 0, "msg": "ok", "data": payload}
        raw = b"<html>synthetic-login</html>" if server.behavior == "html" else json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class ClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), Loopback)
        cls.addClassCleanup(cls.server.server_close)
        worker = Thread(target=cls.server.serve_forever, args=(0.02,), daemon=True)
        worker.start()
        cls.addClassCleanup(worker.join)
        cls.addClassCleanup(cls.server.shutdown)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.server.calls = []
        self.calls = self.server.calls
        self.server.reply = lambda path, p: page([ACCOUNT])
        self.server.behavior = self.server.error = None
        self.server.header = "token"
        self.server.timed_out = 0
        self.setup_code = ""
        self.post_check = ""
        self.server.secret = secrets.token_urlsafe(24)
        self.env = {**os.environ, TOKEN_ENV: self.server.secret}
        self.env.pop(TOKEN_ENV + "_HEADER", None)
        self.binding = json.loads((API / "references/examples/synthetic-binding.json").read_text(encoding="utf-8"))
        self.binding.update(entry_url=f"http://127.0.0.1:{self.server.server_port}/", allow_http=True)

    def write(self, name, data):
        path = self.folder / name
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def cli(self, command, *args, expected=0):
        binding = self.write("binding.json", self.binding)
        entry = [str(CLIENT)]
        if self.server.behavior == "timeout":
            entry = ["-c", "import sys; sys.path.insert(0, sys.argv.pop(1)); import scrm_api; "
                     "scrm_api.TIMEOUT=0.1; raise SystemExit(scrm_api.main())", str(CLIENT.parent)]
        if self.setup_code:
            entry = ["-c", "import sys; sys.path.insert(0, sys.argv.pop(1)); import scrm_api; "
                     + self.setup_code + "; rc = scrm_api.main(); " + self.post_check
                     + "raise SystemExit(rc)", str(CLIENT.parent)]
        proc = subprocess.run([sys.executable, "-B", *entry, command, "--binding", str(binding),
                               *map(str, args)], cwd=self.folder, env=self.env, text=True,
                              capture_output=True, timeout=12)
        self.assertFalse(self.server.secret in proc.stdout + proc.stderr, "credential leaked to CLI output")
        if self.server.error and self.server.error.get("msg"):
            self.assertNotIn(self.server.error["msg"], proc.stdout + proc.stderr)
        for path in self.folder.rglob("*"):
            if path.is_file():
                self.assertFalse(self.server.secret.encode() in path.read_bytes(), "credential in saved file")
        self.assertEqual(proc.returncode, expected, proc.stdout + proc.stderr)
        result = json.loads(proc.stdout)
        self.assertIsInstance(result, dict)
        self.assertEqual(result["command"], command)
        self.assertFalse(result["execution_performed"])
        self.assertEqual(result["live_status"], "not_verified")
        return result

    def probe(self):
        out = self.cli("probe")
        self.assertEqual(self.calls, [("/api/getAccounts", {"page": 1})])
        self.assertTrue(out["network_performed"])
        self.assertTrue((self.folder / out["data_path"]).is_file())
        self.calls.clear()
        self.server.reply = lambda path, p: page([])
        return out

    def read(self, name="getFriends", params=None, *args, op="customers_search", expected=0):
        data = self.write("query.json", {"endpoint": name, "params": params or {}})
        return self.cli("read", "--input", data, "--operation", op, *args, expected=expected)

    def saved(self, result):
        path = (self.folder / result["data_path"]).resolve()
        self.assertTrue(path.is_relative_to(self.folder.resolve()))
        return json.loads(path.read_text(encoding="utf-8"))

    def test_read_all_registered_routes(self):
        """One successful CLI read per endpoint with a separate expected result."""
        self.probe()
        own = ACCOUNT["wx_account"]
        contact = {"wx_id": "example-contact", "nickname": "Same name", "account_wx": own}
        other = dict(contact, wx_id="unrelated-contact", account_wx="other-handle")
        device = {"id": ACCOUNT["device_id"], "device_name": "synthetic handpiece", "status": 0}
        label = {"account_wx": own, "label_name": "example-label", "friend_count": 1}
        tag = {"_id": "topic-a", "name": "Example category", "level": 1, "children": []}
        message = {"msg_id": "message-a", "friend_wx": contact["wx_id"], "type": 1,
                   "is_send": 0, "status": 1, "content": "Synthetic inbound text", "create_time": EPOCH}
        conversation = {"conversation_id": "thread-a", "wx_id": contact["wx_id"], "unread_num": 2}
        post = {"snsId": "post-a", "wx_id": ACCOUNT["wx_id"], "create_time": EPOCH,
                "content": "Synthetic post"}
        likes = {"sns_id": "local-post-a", "like_num": 1, "comment_num": 0}
        group = {"group_id": "group-a", "room_id": "room-a", "accounts": [own]}
        groups = page([dict(group, accounts=[own, "other-handle"]),
                       {"group_id": "group-b", "room_id": "unrelated-room", "accounts": ["other-handle"]}])
        member = {"wx_id": contact["wx_id"], "nickname": "Member"}
        stats = {"chat_friend_num": 5, "chat_friend_reply_num": 3}
        summary = {"talk_num": 1, "like_num": 1}
        interactions = {"account_wx": own, "friend_wx": contact["wx_id"], "dianzanNum": 2, "pinglunNum": 3}
        interval = {"start": WHEN, "end": WHEN}
        hidden = {"unmapped_report_field": "synthetic-private-rollup"}
        # operation, business inputs, simulated data, allowed records
        cases = {
            "getAccounts": ("accounts_list", {}, page([ACCOUNT, dict(ACCOUNT, account_id="other")]), [ACCOUNT]),
            "getDevices": ("accounts_list", {}, page([dict(device, device_imei="blocked-serial"),
                                                      dict(device, id=43)]), [device]),
            "getFriends": ("customers_search", {"wx_id": contact["wx_id"]}, page([contact]), [contact]),
            "searchFriendByName": ("customers_search", {"nickname": contact["nickname"]},
                                   [other, contact, {"nickname": contact["nickname"]}], [contact]),
            "checkFriend": ("customers_search", {"friend_wx": contact["wx_id"]},
                            {"is_friend": True}, [{"is_friend": True}]),
            "getLabels": ("tags_list", {}, [label, dict(label, account_wx="other-handle")], [label]),
            "getProductTag": ("tags_list", {}, [tag], [tag]),
            "getMessage": ("messages_history", {"friend_wx": contact["wx_id"]}, page([message]), [message]),
            "getMsgByDate": ("messages_history", {"date": WHEN}, page([message]), [message]),
            "getConversations": ("messages_history", {"wx_id": [contact["wx_id"]]},
                                 page([conversation]), [conversation]),
            "friendSns": ("moments_history", {"is_myself": 1}, page([post]), [post]),
            "snsLog": ("moments_history", {"start_time": WHEN, "end_time": WHEN}, page([likes]), [likes]),
            "getGroups": ("groups_members", {}, groups, [group]),
            "getGroupFriends": ("groups_members", {"room_id": group["room_id"]}, page([member]), [member]),
            "messageStatistics": ("metrics_query", {"start_date": WHEN, "end_date": WHEN}, stats, [stats]),
            "simpleStatistics": ("metrics_query", interval, summary, [summary]),
            "getNewFriendCount": ("metrics_query", interval, [hidden, hidden], None),
            "getSnsCommentLikeCount": ("metrics_query", {"friend_wx": [contact["wx_id"]]},
                                       [interactions, dict(interactions, account_wx="other-handle")], [interactions]),
        }
        registry = json.loads((API / "references/endpoints.json").read_text(encoding="utf-8"))["endpoints"]
        self.assertEqual(len(cases), 18)
        self.assertEqual(set(cases), set(registry))
        guarded = {"getProductTag", "getMsgByDate", "getNewFriendCount"}
        for name, (operation, params, data, expected) in cases.items():
            with self.subTest(endpoint=name):
                self.calls.clear()
                self.server.reply = lambda path, p: groups if path == "/api/getGroups" else data
                approval = ()
                if name in guarded:
                    self.read(name, params, op=operation, expected=2)
                    self.assertFalse(self.calls)
                    approval = ("--approval-ref", "demo-scope-approval")
                result = self.read(name, params, *approval, op=operation)
                self.assertTrue(result["network_performed"])
                self.assertEqual(result["operation"], operation)
                self.assertEqual(result["sample"], [])
                paths = ["/api/getGroups"] if name == "getGroupFriends" else []
                paths.append("/api/" + name)
                self.assertEqual([path for path, _ in self.calls], paths)
                payload = self.calls[-1][1]
                if "account_wx" in registry[name]["request"]:
                    self.assertEqual(payload["account_wx"], own)
                if name == "getGroupFriends":
                    self.assertEqual(self.calls[0][1]["account_wx"], own)
                    self.assertEqual(payload["room_id"], group["room_id"])
                    self.assertNotIn("group_id", payload)
                if name == "getMsgByDate":
                    self.assertEqual(payload["date"], "2024-02-03")
                if name == "getNewFriendCount":
                    self.assertEqual(result["count"], 0)
                    self.assertEqual(result["field_status"], "unmapped")
                    self.assertEqual(result["response_shape"], {"kind": "array", "size": 2})
                    self.assertTrue(result["warnings"])
                    self.assertEqual(self.saved(result), [])
                    self.assertNotIn("synthetic-private-rollup", json.dumps(result))
                else:
                    self.assertEqual(result["count"], len(expected))
                    self.assertEqual(self.saved(result), expected)

    def test_summary_keeps_provisional_counter_spelling(self):
        self.probe()
        for value in (0, 3):
            with self.subTest(value=value):
                summary = {"new_friend_mum": value, "talk_num": 2, "un_talk_num": 1,
                           "like_num": 4, "comment_num": 0}
                self.server.reply = lambda path, p: summary
                result = self.read("simpleStatistics", {"start": WHEN, "end": WHEN}, op="metrics_query")
                self.assertEqual(result["field_status"], "provisional")
                self.assertTrue(result["warnings"])
                self.assertEqual(result["count"], 1)
                self.assertEqual(self.saved(result), [summary])
                self.assertEqual(result["sample"], [])
        self.server.reply = lambda path, p: {"new_friend_mum": 0}
        partial = self.read("simpleStatistics", {"start": WHEN, "end": WHEN}, op="metrics_query")
        self.assertEqual(partial["field_status"], "incomplete")
        self.assertIn("talk_num", partial["missing_fields"])
        self.assertEqual(self.saved(partial), [{"new_friend_mum": 0}])

    def test_invalid_metric_or_relation_values_fail_without_saving(self):
        self.probe()
        interval = {"start": WHEN, "end": WHEN}
        cases = [
            ("simpleStatistics", interval, {"new_friend_mum": 0, "new_friend_num": 3}),
            ("simpleStatistics", interval, {"new_friend_mum": -1}),
            ("simpleStatistics", interval, {"new_friend_num": "2"}),
            ("simpleStatistics", interval, {"talk_num": True}),
            ("simpleStatistics", interval, {"like_num": 1.5}),
            ("messageStatistics", {"start_date": WHEN, "end_date": WHEN}, {"chat_friend_num": -1}),
            ("getSnsCommentLikeCount", {"friend_wx": ["example-contact"]},
             [{"account_wx": ACCOUNT["wx_account"], "friend_wx": "example-contact", "dianzanNum": "3"}]),
            ("checkFriend", {"friend_wx": "example-contact"}, {"is_friend": "false"}),
        ]
        for name, params, reply in cases:
            with self.subTest(name=name, reply=reply):
                self.calls.clear()
                self.server.reply = lambda path, p: reply
                op = "customers_search" if name == "checkFriend" else "metrics_query"
                out = self.read(name, params, op=op, expected=4)
                self.assertEqual([path for path, _ in self.calls], ["/api/" + name])
                self.assertIsNone(out["data_path"])
                self.assertEqual(out["sample"], [])

    def test_unknown_projection_is_not_a_successful_empty_row(self):
        self.probe()
        unknown = {"future_column": "unexpected-private-value"}
        for rows in ([unknown], [{"friend_id": "visible"}, unknown]):
            with self.subTest(rows=rows):
                self.server.reply = lambda path, p: page(rows)
                out = self.read(expected=4)
                self.assertIsNone(out["data_path"])
                self.assertEqual(out["sample"], [])
                self.assertNotIn("unexpected-private-value", json.dumps(out))

    def test_unmapped_report_keeps_only_shape(self):
        self.probe()
        raw = {"private_total": 17, "private_detail": "synthetic-private-detail"}
        for kind, reply in (("object", raw), ("array", [raw]), ("array", []), ("object", {})):
            with self.subTest(kind=kind, size=len(reply)):
                self.server.reply = lambda path, p: reply
                out = self.read("getNewFriendCount", {"start": WHEN, "end": WHEN},
                                "--approval-ref", "demo-scope-approval", op="metrics_query")
                self.assertEqual(out["field_status"], "unmapped")
                self.assertEqual(out["response_shape"], {"kind": kind, "size": len(reply)})
                self.assertEqual((out["count"], out["sample"], self.saved(out)), (0, [], []))
                for text in ("private_total", "private_detail", "synthetic-private-detail"):
                    self.assertNotIn(text, json.dumps(out))

    def test_product_tag_children_use_the_projection_at_each_level(self):
        self.probe()
        leaf = {"_id": "topic-c", "name": "Leaf", "level": 3, "pid": "topic-b", "children": []}
        branch = {"_id": "topic-b", "name": "Branch", "level": 2, "pid": "topic-a", "children": [leaf]}
        root = {"_id": "topic-a", "name": "Root", "level": 1, "children": [branch]}
        unsafe = dict(branch, other="private-branch", children=[dict(leaf, extra="private-leaf")])
        self.server.reply = lambda path, p: [dict(root, children=[unsafe])]
        out = self.read("getProductTag", {}, "--approval-ref", "demo-scope-approval", op="tags_list")
        self.assertEqual(self.saved(out), [root])
        self.assertEqual(out["sample"], [])

    def test_member_read_rejects_unverified_group_before_member_query(self):
        self.probe()
        for accounts in (["other-handle"], [], "demo-handle", [{"wx_account": ACCOUNT["wx_account"]}], None):
            with self.subTest(accounts=accounts):
                self.calls.clear()
                self.server.reply = lambda path, p: page([{"group_id": "group-a", "room_id": "room-a",
                                                           "accounts": accounts}])
                self.read("getGroupFriends", {"room_id": "room-a"}, op="groups_members", expected=4)
                self.assertEqual([path for path, _ in self.calls], ["/api/getGroups"])

    def invitation_source(self):
        return self.write("invitation-source.json", {
            "operation": "group_invite", "contract_version": "1.0", "mode": "connected_readonly",
            "task_id": "invite-demo", "account_id": ACCOUNT["account_id"], "tenant_id": self.binding["tenant_id"],
            "targets": ["subject"], "room_id": "demo-room", "content": "card", "content_version": "v1",
            "start": "2024-02-02T17:00:00Z", "end": "2024-02-02T18:00:00Z",
        })

    def invitation_responses(self, groups, members):
        card = {"is_send": 1, "type": 6, "status": 1, "friend_wx": "subject", "content": "card",
                "room_id": "demo-room", "msg_id": "invitation-observation", "create_time": EPOCH}

        def reply(path, params):
            if path == "/api/getMessage":
                return page([card])
            if path == "/api/getGroups":
                return groups
            return members(params["page"])
        self.server.reply = reply

    def test_incomplete_or_conflicting_group_precheck_preserves_invitation_only(self):
        self.probe()
        source = self.invitation_source()
        group = {"group_id": "demo-group", "room_id": "demo-room", "accounts": [ACCOUNT["wx_account"]]}
        cases = {
            "cut before last page": page([group], total=2),
            "one room has two groups": page([group, dict(group, group_id="another-group")]),
            "one group has two rooms": page([group, dict(group, room_id="another-room")]),
            "no platform key": page([{"room_id": "demo-room", "accounts": [ACCOUNT["wx_account"]]}]),
        }
        for name, groups in cases.items():
            with self.subTest(name=name):
                self.invitation_responses(groups, lambda n: page([{"wx_id": "subject"}]))
                self.calls.clear()
                out = self.read("getGroupFriends", {"room_id": "demo-room"}, "--max-pages", 1,
                                op="groups_members", expected=4)
                self.assertIsNone(out["data_path"])
                self.assertEqual([path for path, _ in self.calls], ["/api/getGroups"])
                self.calls.clear()
                checked = self.cli("readback", "--input", source, "--max-pages", 1)
                self.assertEqual([path for path, _ in self.calls], ["/api/getMessage", "/api/getGroups"])
                receipt = self.saved(checked)
                self.assertTrue(checked["truncated"])
                self.assertEqual(receipt["membership"], [{"target_id": "subject", "status": "unknown"}])
                item = receipt["items"][0]
                self.assertEqual((item["status"], item["stage"]), ("succeeded", "invitation_sent"))
                self.assertEqual(item["event_id"], "invitation-observation")

    def test_other_accounts_groups_do_not_invalidate_a_verified_group(self):
        self.probe()
        groups = page([
            {"group_id": "other-group", "room_id": "other-room", "accounts": ["other-handle"]},
            {"group_id": "demo-group", "room_id": "demo-room", "accounts": [ACCOUNT["wx_account"]],
             "friend_num": 1},
        ])
        self.invitation_responses(groups, lambda n: page([{"wx_id": "subject"}]))
        out = self.read("getGroupFriends", {"room_id": "demo-room"}, op="groups_members")
        self.assertEqual(self.saved(out), [{"wx_id": "subject"}])
        self.assertFalse(out["truncated"])
        self.calls.clear()
        receipt = self.saved(self.cli("readback", "--input", self.invitation_source()))
        self.assertFalse(receipt["truncated"])
        self.assertEqual(receipt["membership"], [{"target_id": "subject", "status": "present"}])
        self.assertEqual(receipt["items"][0]["stage"], "invitation_sent")
        self.assertEqual([path for path, _ in self.calls],
                         ["/api/getMessage", "/api/getGroups", "/api/getGroupFriends"])

    def test_overlapping_member_pages_cannot_prove_absence(self):
        self.probe()
        groups = page([{"group_id": "demo-group", "room_id": "demo-room",
                        "accounts": [ACCOUNT["wx_account"]], "friend_num": 2}])
        self.invitation_responses(groups, lambda n: page([{"wx_id": "another-member"}], n, 2))
        receipt = self.saved(self.cli("readback", "--input", self.invitation_source()))
        self.assertEqual([p["page"] for path, p in self.calls if path == "/api/getGroupFriends"], [1, 2])
        self.assertTrue(receipt["truncated"])
        self.assertEqual(receipt["membership"], [{"target_id": "subject", "status": "unknown"}])
        self.assertEqual(receipt["items"][0]["stage"], "invitation_sent")

    def test_repeated_friend_across_pages_is_reported_and_counted_once(self):
        self.probe()
        first = {"friend_id": "stable-example", "nickname": "first"}
        self.server.reply = lambda path, p: page([first if p["page"] == 1 else
                                                   dict(first, nickname="second")], p["page"], 2)
        result = self.read()
        self.assertEqual([p["page"] for _, p in self.calls], [1, 2])
        self.assertTrue(result["truncated"])
        self.assertTrue(result["warnings"])
        self.assertEqual(result["count"], 1)
        self.assertEqual(self.saved(result), [first])

    def test_diagnostic_http_and_transport(self):
        for behavior, kind, status, replies, requests in [
                (403, "http_status", 403, 1, 1), (401, "http_status", 401, 1, 1),
                (404, "http_status", 404, 1, 1), ("redirect", "http_status", 307, 1, 1),
                (503, "http_status", 503, 3, 3), ("timeout", "unreachable", None, 0, 3),
                ("disconnect", "unreachable", None, 0, 3), ("html", "invalid_response", None, 1, 1)]:
            with self.subTest(behavior=behavior):
                self.calls.clear()
                self.server.behavior = behavior
                out = self.cli("probe", expected=4)
                self.assertEqual((out["failure_kind"], out["responses_received"], len(self.calls)),
                                 (kind, replies, requests))
                if status:
                    self.assertEqual(out["http_status"], status)
                else:
                    self.assertNotIn("http_status", out)
                self.assertNotIn("synthetic-login", str(out))
                self.assertNotIn("Location", str(out))
                self.assertNotIn("error_path", out)

    def test_diagnostic_permission_and_tls(self):
        for reason, expected, count in (("PermissionError('private reason')", "local_blocked", 1),
                                        ("OSError(errno.EACCES, 'private reason')", "local_blocked", 1),
                                        ("OSError(errno.EPERM, 'private reason')", "local_blocked", 1),
                                        ("ssl.SSLError('private reason')", "tls_failed", 3),
                                        ("ConnectionRefusedError('private reason')", "unreachable", 3)):
            with self.subTest(expected=expected, reason=reason):
                self.setup_code = ("import errno, ssl, http.client; from unittest.mock import Mock; "
                                   f"connect = Mock(side_effect={reason}); http.client.HTTPConnection.connect = connect")
                self.post_check = f"assert connect.call_count == {count}; "
                out = self.cli("probe", expected=4)
                self.assertEqual(out["failure_kind"], expected)
                self.assertTrue(out["network_performed"])
                self.assertEqual(out["responses_received"], 0)
                self.assertNotIn("http_status", out)
                self.assertNotIn("private reason", str(out))
                self.assertFalse(self.calls)

    def test_dns_failure_and_sandbox_connect_timeout_are_distinct(self):
        for flag, reason, expected, count in (
                ("1", "socket.gaierror", "local_blocked", 1),
                ("1", "TimeoutError", "local_blocked", 1),
                ("0", "socket.gaierror", "dns_failed", 1),
                ("", "TimeoutError", "unreachable", 3)):
            with self.subTest(reason=reason, flag=flag):
                self.env["CODEX_SANDBOX_NETWORK_DISABLED"] = flag
                self.setup_code = ("import socket, http.client; from unittest.mock import Mock; "
                                   f"connect = Mock(side_effect={reason}('internal-detail')); "
                                   "http.client.HTTPConnection.connect = connect")
                self.post_check = f"assert connect.call_count == {count}; "
                out = self.cli("probe", expected=4)
                self.assertEqual(out["failure_kind"], expected)
                self.assertEqual(out["responses_received"], 0)
                self.assertNotIn("internal-detail", str(out))
                if expected == "dns_failed":
                    self.assertIn("联网许可", out["error"])
                    self.assertIn("DNS", out["error"])

    def test_reply_timeout_does_not_claim_no_request_was_sent(self):
        self.env["CODEX_SANDBOX_NETWORK_DISABLED"] = "1"
        self.setup_code = ("import http.client; from unittest.mock import Mock; "
                           "http.client.HTTPConnection = Mock(); "
                           "reply = http.client.HTTPConnection.return_value.getresponse; "
                           "reply.side_effect = TimeoutError('internal-detail')")
        self.post_check = "assert reply.call_count == 3; "
        self.assertEqual(self.cli("probe", expected=4)["failure_kind"], "unreachable")

    @unittest.skipUnless(shutil.which("git"), "requires a local Git executable")
    def test_private_default_ignored_in_git_including_error(self):
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=self.folder, text=True)
        git("init", "-q")
        probe = self.probe()
        read = self.read()
        self.server.error = {"code": 23, "msg": "private-note"}
        error = self.read(expected=3)
        dest = self.folder / "runtime/scrm-api"
        self.assertEqual((dest / ".gitignore").read_bytes(), b"*\n")
        self.assertFalse((self.folder / ".gitignore").exists())
        for file in (probe["data_path"], read["data_path"], error["error_path"]):
            self.assertTrue(Path(file).is_file())
            self.assertEqual(Path(file).parent, dest.resolve())
            if os.name == "posix":
                self.assertEqual(Path(file).stat().st_mode & 0o777, 0o600)
        self.assertEqual(git("status", "--porcelain", "--untracked-files=all", "--", "runtime"), "")
        git("add", "--all")
        self.assertNotIn("runtime/", git("ls-files"))
        self.assertIn("query.json", git("ls-files"))

    def test_default_rules_do_not_overwrite_local_or_custom_rules(self):
        dest = self.folder / "runtime/scrm-api"
        dest.mkdir(parents=True)
        ignore = dest / ".gitignore"
        ignore.write_bytes(b"*\n!*.json\n")
        out = self.cli("probe", expected=4)
        self.assertIn(".gitignore", out["error"])
        self.assertEqual(ignore.read_bytes(), b"*\n!*.json\n")
        self.assertFalse(list(dest.glob("*.json")))
        custom = self.folder / "private"
        alt = self.cli("probe", "--output-dir", custom)
        self.assertTrue(Path(alt["data_path"]).is_file())
        self.assertFalse((custom / ".gitignore").exists())

    def test_error_invalid_utf8_does_not_leave_empty_file(self):
        self.server.error = {"code": 23, "msg": "synthetic\ud800"}
        out = self.cli("probe", expected=3)
        self.assertTrue(out["warnings"])
        self.assertNotIn("error_path", out)
        self.assertFalse(list(self.folder.rglob("error-*.json")))

    def test_diagnostic_response_shape_and_size(self):
        for response in ({"code": "0"}, {"code": 0}, {"code": 0, "data": []},
                         {"code": 0, "data": dict(page([]), current_page="1")}):
            with self.subTest(response=response):
                self.server.error = response
                out = self.cli("probe", expected=4)
                self.assertEqual(out["failure_kind"], "unexpected_shape")
                self.assertEqual(out["responses_received"], 1)
                self.assertNotIn("http_status", out)
        self.setup_code = "scrm_api.MAX_BYTES = 65536"
        self.server.error = None
        self.server.reply = lambda p, q: page([dict(ACCOUNT, nickname="x" * 70000)])
        self.assertEqual(self.cli("probe", expected=4)["failure_kind"], "invalid_response")

    def test_scope_filters_expected_accounts_only(self):
        self.server.reply = lambda p, q: page([ACCOUNT, dict(ACCOUNT, account_id="other")])
        out = self.probe()
        self.assertEqual(out["warnings"], [])
        self.assertEqual(out["scope_filtered"], 1)
        self.assertFalse(out["truncated"])
        self.assertEqual(out["responses_received"], 1)
        self.server.reply = lambda p, q: page([{"friend_wx": "different"}])
        out = self.read("getMessage", {"friend_wx": "one"}, op="messages_history")
        self.assertTrue(out["truncated"])
        self.assertIn("部分记录与请求范围不符，已过滤。", out["warnings"])

    def test_incomplete_setup_never_emits_binding_values(self):
        self.binding["binding_id"] = "synthetic-local-marker"
        out = self.cli("probe", "--page", "0", expected=2)
        self.assertNotIn("synthetic-local-marker", str(out))
        self.assertEqual(out["responses_received"], 0)
        self.assertFalse(self.calls)

    def test_scope_filter_requires_explicit_other_owner(self):
        self.probe()
        own = ACCOUNT["wx_account"]
        for endpoint, op, params, answer in [
                ("getDevices", "accounts_list", {}, page([{"id": 42}, {"id": 43}])),
                ("searchFriendByName", "customers_search", {"nickname": "demo"},
                 [{"account_wx": own, "wx_id": "one"}, {"account_wx": "other", "wx_id": "two"}]),
                ("getGroups", "groups_members", {},
                 page([{"group_id": "g", "room_id": "r", "accounts": [own]},
                       {"group_id": "g2", "room_id": "r2", "accounts": ["other"]}]))]:
            with self.subTest(endpoint=endpoint):
                self.server.reply = lambda p, q: answer
                out = self.read(endpoint, params, op=op)
                self.assertEqual(out["scope_filtered"], 1)
                self.assertFalse(out["truncated"])
                self.assertFalse(out["warnings"])
                self.assertEqual(len(self.saved(out)), 1)
        self.server.reply = lambda p, q: page([ACCOUNT, dict(ACCOUNT, account_id="other", tenant_id="different")])
        out = self.read("getAccounts", op="accounts_list")
        self.assertTrue(out["truncated"])
        self.assertIn("部分记录与请求范围不符，已过滤。", out["warnings"])
        self.server.reply = lambda p, q: page([{"group_id": "g", "room_id": "r", "accounts": [own, {}]}])
        out = self.read("getGroups", op="groups_members")
        self.assertTrue(out["truncated"])
        self.assertEqual(self.saved(out), [])

    def test_doctor_rejects_unfilled_template_and_bad_credential(self):
        self.binding = json.loads((API / "references/examples/binding.example.json").read_text())
        out = self.cli("doctor", expected=2)
        self.assertEqual(out["status"], "incomplete")
        self.assertEqual(set(out["unfilled"]), {"entry_url", "tenant_id", "account_id", "host.name", "host.version"})
        self.binding.update(tenant_id="synthetic-tenant", account_id="synthetic-account",
                            entry_url="https://synthetic.invalid./")
        self.binding["host"].update(name="Synthetic host", version="demo")
        self.assertEqual(self.cli("doctor", expected=2)["unfilled"], ["entry_url"])
        self.binding["entry_url"] = "https://127.0.0.1/"
        self.assertEqual(self.cli("doctor")["status"], "valid")
        for bad in ("", "   ", " with-space", "trailing ", "non-ascii-试", "bad\nvalue"):
            self.env[TOKEN_ENV] = bad
            out = self.cli("doctor", expected=2)
            self.assertEqual(out["status"], "incomplete")
            self.assertIn(TOKEN_ENV, out["unfilled"])
            self.assertEqual(out["responses_received"], 0)
        self.assertFalse(self.calls)

    def test_blank_binding_fields_are_named_before_contract_check(self):
        self.binding["environment"] = "customer"
        self.binding["host"]["version"] = ""
        self.binding["tenant_id"] = " "
        del self.binding["account_id"]
        self.binding["entry_url"] = ""
        out = self.cli("doctor", expected=2)
        self.assertEqual(out["status"], "incomplete")
        self.assertEqual(set(out["unfilled"]), {"entry_url", "tenant_id", "account_id", "host.version"})
        self.assertFalse(self.calls)

    def test_setup_diagnostics_name_fields_without_echoing_input(self):
        self.binding["environment"] = "customer"
        self.setup_code = ("from unittest.mock import Mock; "
                           "scrm_api.Transport.request = Mock(side_effect=AssertionError)")
        base = dict(self.binding, entry_url="http://hidden-demo.example.test/")
        for changes, field, hint in (
                ({"allow_http": False}, "allow_http", "HTTPS"),
                ({"allow_http": "true"}, "allow_http", "HTTPS"),
                ({"entry_url": base["entry_url"] + "?hidden-query=1"}, "entry_url", "查询"),
                ({"entry_url": base["entry_url"] + "#hidden-fragment"}, "entry_url", "片段"),
                ({"entry_url": base["entry_url"] + "?"}, "entry_url", "查询"),
                ({"entry_url": base["entry_url"] + "#"}, "entry_url", "片段"),
                ({"entry_url": "https://hidden-user@example.test/"}, "entry_url", "凭据"),
                ({"entry_url": "https://hidden-demo.example.test:65536/"}, "entry_url", "端口"),
                ({"entry_url": "https://hidden-demo.example.test/../path"}, "entry_url", "路径"),
                ({"entry_url": "https://hidden-demo.example.test/", "allow_http": None}, "allow_http", "布尔"),
                ({"time_zone": "hidden-region/hidden-city"}, "time_zone", "IANA"),
                ({"time_zone": "../hidden-region"}, "time_zone", "IANA"),
                ({"time_zone": None}, "time_zone", "IANA")):
            with self.subTest(field=field, hint=hint):
                self.binding = {**base, **changes}
                out = self.cli("doctor", expected=2)
                self.assertIn(field, out["error"])
                self.assertIn(hint, out["error"])
                self.assertEqual(out["status"], "incomplete")
                self.assertIn(field, out["unfilled"])
                self.assertNotIn("hidden-", str(out))
                self.assertTrue(out["offline_only"])
                self.assertEqual(out["responses_received"], 0)
        self.binding = dict(base)
        del self.binding["allow_http"]
        self.assertIn("allow_http", self.cli("probe", expected=2)["error"])
        self.assertFalse(self.calls)

    def test_remote_http_warning_for_customer_doctor_and_all_network_commands(self):
        self.binding.update(environment="customer", entry_url="http://localhost.hidden-demo.example.test/")

        def simulated_response(rows):
            raw = json.dumps({"code": 0, "data": page(rows)}).encode()
            return ("import http.client; from unittest.mock import Mock; "
                    "http.client.HTTPConnection = Mock(); "
                    "reply = http.client.HTTPConnection.return_value.getresponse.return_value; "
                    f"reply.status = 200; reply.read.return_value = {raw!r}")

        self.setup_code = simulated_response([ACCOUNT])
        doctor = self.cli("doctor")
        self.assertTrue(doctor["offline_only"])
        probe = self.cli("probe")
        self.setup_code = simulated_response([])
        read = self.read()
        receipt = self.cli("readback", "--input", self.invitation_source(), "--min-interval-ms", 0)
        for out in (doctor, probe, read, receipt):
            with self.subTest(command=out["command"]):
                warnings = [w for w in out["warnings"] if "明文" in w]
                self.assertEqual(len(warnings), 1)
                self.assertIn("HTTPS", warnings[0])
                self.assertIn("凭据", warnings[0])
                self.assertNotIn("hidden-demo", str(out))
                if out is not doctor:
                    self.assertGreater(out["responses_received"], 0)
        self.assertFalse(self.calls)

    def test_https_loopback_and_synthetic_doctor_skip_remote_http_warning(self):
        self.setup_code = ("from unittest.mock import Mock; "
                           "scrm_api.Transport.request = Mock(side_effect=AssertionError)")
        for url in ("https://example.test/", "http://localhost/", "http://LOCALHOST./",
                    "http://127.0.0.1/", "http://127.0.0.2/", "http://[::1]/"):
            with self.subTest(url=url):
                self.binding.update(environment="customer", entry_url=url)
                self.assertFalse(self.cli("doctor")["warnings"])
        self.binding.update(environment="synthetic", entry_url="http://example.test/")
        self.assertFalse(self.cli("doctor")["warnings"])
        self.cli("probe", expected=2)
        self.assertFalse(self.calls)

    def test_received_count_includes_pages_before_failure(self):
        self.server.reply = lambda p, q: page([ACCOUNT], 1, 2) if q["page"] == 1 else []
        out = self.cli("probe", expected=4)
        self.assertEqual(out["responses_received"], 2)
        self.assertEqual(out["pages_read"], 1)
        self.assertEqual(out["failure_kind"], "unexpected_shape")
        self.assertIsNone(out["data_path"])

    def test_permission_after_connect_is_not_proof_of_local_block(self):
        self.setup_code = ("import http.client; from unittest.mock import Mock; "
                           "http.client.HTTPConnection.connect = Mock(); "
                           "http.client.HTTPConnection.request = Mock(); "
                           "http.client.HTTPConnection.getresponse = Mock(side_effect=PermissionError('private'))")
        out = self.cli("probe", expected=4)
        self.assertEqual(out["failure_kind"], "unreachable")
        self.assertEqual(out["responses_received"], 0)
        self.assertNotIn("private", out["error"])

    def test_private_business_error_redacts_before_truncation(self):
        for msg in ("synthetic explanation", "x" * 500 + self.server.secret, "echo " + self.server.secret):
            self.server.error = {"code": 23, "msg": msg}
            out = self.cli("probe", expected=3)
            self.assertEqual(out["responses_received"], 1)
            self.assertNotIn("http_status", out)
            self.assertNotIn("synthetic explanation", str(out))
            path = Path(out["error_path"]).resolve()
            self.assertTrue(path.is_relative_to(self.folder.resolve()))
            if os.name == "posix":
                self.assertEqual(path.stat().st_mode & 0o077, 0)
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(saved["code"], 23)
            self.assertEqual(saved["endpoint"], "getAccounts")
            self.assertEqual(saved["msg"], msg.replace(self.server.secret, "[redacted]")[:512])
            self.assertTrue(saved["observed_at"])

    def test_error_note_storage_failure_keeps_private_business_status(self):
        self.server.error = {"code": 23, "msg": "synthetic private error"}
        self.setup_code = ("from unittest.mock import Mock; "
                           "scrm_api.store = Mock(side_effect=PermissionError('private file error'))")
        out = self.cli("probe", expected=3)
        self.assertEqual(out["code"], 23)
        self.assertTrue(out["warnings"])
        self.assertNotIn("error_path", out)
        self.assertNotIn("private file error", str(out))

    def test_t01_doctor_is_offline_and_requires_credential_reference(self):
        self.assertFalse(self.cli("doctor")["network_performed"])
        del self.env[TOKEN_ENV]
        self.cli("doctor", expected=2)
        self.assertFalse(self.calls)

    def test_t02_http_requires_explicit_opt_in(self):
        self.binding["allow_http"] = False
        self.cli("probe", expected=2)
        self.assertFalse(self.calls)

    def test_t03_credential_echo_in_data_and_errors(self):
        self.server.header = self.env[TOKEN_ENV + "_HEADER"] = "X-Synthetic-Token"
        self.probe()
        self.server.reply = lambda path, p: page([{"account_id": ACCOUNT["account_id"],
            "nickname": "echo " + self.server.secret, "remark": self.server.secret}])
        self.assertEqual(self.read()["count"], 1)
        self.server.error = {"code": 7, "msg": "echo " + self.server.secret}
        self.assertEqual(self.read(expected=3)["code"], 7)

    def test_t04_reject_unlisted_or_wrong_operation_before_request(self):
        self.probe()
        self.read(op="unsupported_operation", expected=2)
        self.read("unlistedEndpoint", expected=2)
        self.read("getMessage", {"friend_wx": "contact-demo"}, expected=2)
        self.assertFalse(self.calls)

    def test_t05_default_limit_last_page_and_all(self):
        self.probe()
        for total, expected_pages in ((2, 2), (5, 3)):
            with self.subTest(total=total):
                self.server.reply = lambda path, p: page([{"friend_id": f"demo-{p['page']}",
                    "account_id": ACCOUNT["account_id"]}], p["page"], total)
                self.calls.clear()
                output = self.read()
                self.assertEqual([p["page"] for _, p in self.calls], list(range(1, expected_pages + 1)))
                self.assertEqual(output["truncated"], total > expected_pages)
                self.assertEqual(output["page_total"], total)
                self.assertEqual(output["pages_read"], expected_pages)
                self.assertEqual(len(self.saved(output)), expected_pages)
        self.calls.clear()
        self.read("getFriends", {}, "--all", "--approval-ref", "synthetic-grant", expected=2)
        self.assertFalse(self.calls)

    def test_t06_business_error_and_http_client_error_no_retry(self):
        self.server.error = {"code": 23, "msg": "synthetic failure"}
        result = self.cli("probe", expected=3)
        self.assertEqual(result["code"], 23)
        self.assertEqual(result["sample"], [])
        self.assertEqual(len(self.calls), 1)
        self.calls.clear()
        self.server.behavior = 403
        self.cli("probe", expected=4)
        self.assertEqual(len(self.calls), 1)

    def test_t07_network_interruption_and_server_error_capped(self):
        for behavior in ("disconnect", 503, "timeout"):
            with self.subTest(behavior=behavior):
                self.calls.clear()
                self.server.behavior = behavior
                self.cli("probe", expected=4)
                self.assertEqual(self.calls, [("/api/getAccounts", {"page": 1})] * 3)
                if behavior == "timeout":
                    self.assertEqual(self.server.timed_out, 3)

    def test_t08_never_follow_cross_host_redirect(self):
        self.server.behavior = "redirect"
        self.cli("probe", expected=4)
        self.assertEqual(self.calls, [("/api/getAccounts", {"page": 1})])

    def test_t09_no_output_in_skill_tree(self):
        prohibited = self.folder / ".agents/skills/example/runtime"
        self.cli("probe", "--output-dir", prohibited, expected=2)
        self.assertFalse(prohibited.exists())
        self.assertFalse(self.calls)

    def test_t10_field_projection_masking_and_sample_cap(self):
        self.probe()
        mobile = "139" + "0000" + "0123"
        def reply(path, p):
            return page([{"account_id": ACCOUNT["account_id"], "friend_id": f"synthetic-{n}",
                          "phone": mobile, "remark": "unrequested", "avatar": "blocked-avatar",
                          "device_imei": "blocked-serial"} for n in range(7)])
        self.server.reply = reply
        output = self.read("getFriends", {}, "--fields", "friend_id,phone")
        self.assertEqual(output["count"], 7)
        self.assertEqual(len(output["sample"]), 5)
        self.assertEqual(output["sample"][0]["phone"], "139****0123")
        rows = self.saved(output)
        self.assertEqual(len(rows), 7)
        self.assertTrue(all(set(r) == {"friend_id", "phone"} for r in rows))
        self.assertEqual(output["sample"], [{"phone": "139****0123"}] * 5)
        self.assertNotIn("synthetic-0", json.dumps(output))
        default = self.read()
        self.assertEqual(default["sample"], [])
        self.assertNotIn("synthetic-0", json.dumps(default))
        for needle in ("blocked-avatar", "blocked-serial", mobile):
            self.assertNotIn(needle, json.dumps([default, self.saved(default)]))

    def test_t11_one_instant_converted_to_three_formats(self):
        self.probe()
        self.read("getFriends", {"time": WHEN})
        self.assertEqual(self.calls[-1][1]["time"], EPOCH)
        self.read("getMessage", {"friend_wx": "contact-demo", "start_time": WHEN}, op="messages_history")
        self.assertEqual(self.calls[-1][1]["start_time"], "2024-02-03 01:23:45")
        self.assertNotIn("size", self.calls[-1][1])
        self.server.reply = lambda path, p: {"talk_num": 2}
        out = self.read("simpleStatistics", {"start": WHEN, "end": WHEN}, op="metrics_query")
        self.assertEqual(self.calls[-1][1]["start"], "2024-02-03")
        self.assertEqual(out["time_zone_assumed"], self.binding["time_zone"])

    def test_t12_unbound_account_denied_before_request(self):
        self.probe()
        self.read("getFriends", {"account_wx": "other-account"}, expected=2)
        self.read("getLabels", {"account_wx": [ACCOUNT["wx_account"], "other-account"]},
                  op="tags_list", expected=2)
        self.assertFalse(self.calls)

    def test_t13_probe_read_receipt_and_independent_reconciliation(self):
        self.probe()
        targets = ["example-a", "example-b", "example-c", "example-d", "example-e"]
        task = {"contract_version": "1.0", "mode": "connected_readonly", "task_id": "demo-task",
                "tenant_id": self.binding["tenant_id"], "account_id": ACCOUNT["account_id"],
                "operation": "message_send", "content_version": "v1", "targets": targets,
                "content": "Synthetic note", "start": "2024-02-02T17:00:00Z", "end": "2024-02-02T18:00:00Z"}
        source = self.write("independent-source.json", task)
        self.server.reply = lambda path, p: page([{"wx_id": target, "account_id": ACCOUNT["account_id"],
                                                   "status": 0} for target in targets])
        self.assertEqual([r["wx_id"] for r in self.saved(self.read())], targets)
        self.calls.clear()

        def events(path, params):
            target = params["friend_wx"]
            index = targets.index(target)
            if index == 4:
                return page([])
            row = {"msg_id": "event-" + target, "friend_wx": target, "status": [1, 3, 0, 2][index],
                   "create_time": EPOCH, "content": task["content"], "is_send": 1, "type": 1}
            return page([dict(row, is_send=0, msg_id="incoming-" + target), row])

        self.server.reply = events
        out = self.cli("readback", "--input", source)
        self.assertEqual([p["friend_wx"] for _, p in self.calls], targets)
        self.assertTrue(all(path == "/api/getMessage" and p["account_wx"] == ACCOUNT["wx_account"]
                            for path, p in self.calls))
        receipt = self.saved(out)
        self.assertEqual(receipt["expected_targets"], targets)
        self.assertEqual([r["status"] for r in receipt["items"]],
                         ["succeeded", "failed", "pending", "unknown", "unknown"])
        self.assertTrue(any("withdrawn" in warning for warning in receipt["warnings"]))
        self.assertEqual(json.loads(source.read_text(encoding="utf-8")), task)
        proc = subprocess.run([sys.executable, "-B", str(SKILLS / "task-reconcile/scripts/reconcile.py"),
                               out["data_path"], "--source", str(source)],
                              cwd=self.folder, text=True, capture_output=True, timeout=10)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads(proc.stdout)
        self.assertEqual(result["source_status"], "matched")
        self.assertFalse(result["all_accounted"])
        self.assertEqual(result["planned"], len(targets))
        self.assertEqual(result["items"], receipt["items"])


    def test_reject_wrong_person_and_incomplete_history(self):
        self.probe()
        task = {"operation": "message_send", "contract_version": "1.0", "mode": "connected_readonly",
                "task_id": "demo", "account_id": ACCOUNT["account_id"], "tenant_id": self.binding["tenant_id"],
                "targets": ["subject"], "start": "2024-02-02T17:00:00Z", "end": "2024-02-02T18:00:00Z",
                "content": "Sample", "content_version": "v1"}
        source = self.write("source.json", task)
        event = {"friend_wx": "subject", "is_send": 1, "type": 1, "content": "Sample", "msg_id": "event",
                 "status": 1, "create_time": EPOCH}
        self.server.reply = lambda path, p: page([dict(event, friend_wx="another-person")])
        output = self.read("getMessage", {"friend_wx": "subject"}, op="messages_history")
        self.assertTrue(output["truncated"])
        self.assertEqual((self.saved(output), output["sample"]), ([], []))
        for broken in (dict(page([event]), count=2), page([dict(event, is_send=True)]),
                       page([dict(event, type="6")]), page([event, dict(event, tenant_id="other")])):
            self.server.reply = lambda path, p: broken
            check = self.saved(self.cli("readback", "--input", source))
            self.assertEqual(check["items"][0]["status"], "unknown")
        self.calls.clear()
        bad = self.write("bad.json", dict(task, tenant_id="other"))
        self.cli("readback", "--input", bad, expected=2)
        self.assertFalse(self.calls)

    def test_self_publication_requires_stable_id(self):
        self.probe()
        task = {"operation": "moments_schedule", "contract_version": "1.0", "mode": "connected_readonly",
                "task_id": "demo", "account_id": ACCOUNT["account_id"], "tenant_id": self.binding["tenant_id"],
                "targets": [ACCOUNT["account_id"]], "start": "2024-02-02T17:00:00Z", "end": "2024-02-02T18:00:00Z",
                "content": "Sample", "content_version": "v1", "scheduled_at": "2024-02-02T17:00:00Z"}
        source = self.write("source.json", task)
        row = {"wx_id": ACCOUNT["wx_id"], "content": "Sample", "sns_id": "internal", "create_time": EPOCH}
        for data, stage in ((row, "unknown"), (dict(row, snsId="public-event"), "published"),
                            (dict(row, wx_id="other", snsId="unrelated"), "unknown")):
            self.server.reply = lambda path, p: page([data])
            result = self.saved(self.cli("readback", "--input", source))
            self.assertEqual(result["items"][0]["stage"], stage)
            self.assertEqual(self.calls[-1][1]["is_myself"], 1)
        self.calls.clear()
        future = self.write("future.json", {k: v.replace("2024-", "2099-") if isinstance(v, str) else v
                                            for k, v in task.items()})
        pending = self.cli("readback", "--input", future)
        self.assertFalse(pending["network_performed"])
        self.assertEqual(self.saved(pending)["items"][0]["stage"], "scheduled")
        self.assertFalse(self.calls)

    def test_member_page_and_readback_require_scoped_ownership(self):
        self.probe()
        def membership(path, params):
            if path == "/api/getGroups":
                return page([{"group_id": "demo-group", "room_id": "demo-room",
                              "accounts": [ACCOUNT["wx_account"]]}])
            if path == "/api/getMessage":
                return page([{"is_send": 1, "type": 6, "content": "card", "status": 1, "friend_wx": "subject",
                              "msg_id": "invitation-observation", "create_time": EPOCH}])
            return page([{"wx_id": "subject", "account_id": "unrelated-account"}], params["page"], params["page"])
        self.server.reply = membership
        data = self.read("getGroupFriends", {"room_id": "demo-room"}, "--page", 2, op="groups_members")
        self.assertEqual([payload["page"] for _, payload in self.calls], [1, 2])
        self.assertTrue(data["truncated"])
        task = {"operation": "group_invite", "contract_version": "1.0", "mode": "connected_readonly",
                "task_id": "demo", "account_id": ACCOUNT["account_id"], "tenant_id": self.binding["tenant_id"],
                "targets": ["subject"], "room_id": "demo-room", "content": "card", "content_version": "v1",
                "start": "2024-02-02T17:00:00Z", "end": "2024-02-02T18:00:00Z"}
        receipt = self.saved(self.cli("readback", "--input", self.write("source.json", task)))
        self.assertEqual(receipt["membership"][0]["status"], "unknown")
        self.assertEqual(receipt["items"][0]["status"], "unknown")

    def test_binding_revision_and_volume_guard(self):
        self.probe()
        self.read("getFriends", {}, "--size", 200, expected=2)
        self.read("getFriends", {}, "--max-pages", 2, "--all", expected=2)
        self.read("getFriends", {"page": 1}, expected=2)
        self.read("getMessage", {}, op="messages_history", expected=2)
        self.read("friendSns", {"is_myself": 1, "friend_wx": "someone"}, op="moments_history", expected=2)
        self.binding["binding_revision"] += 1
        self.read(expected=2)
        self.assertFalse(self.calls)

if __name__ == "__main__":
    unittest.main()
