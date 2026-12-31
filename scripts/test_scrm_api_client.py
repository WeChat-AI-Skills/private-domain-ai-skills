"""CLI integration tests. All requests terminate at an ephemeral loopback server."""
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import secrets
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
            payload = server.reply(self.path, params)
            body = {"code": 0, "msg": "ok", "data": payload}
        raw = json.dumps(body).encode()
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
        proc = subprocess.run([sys.executable, "-B", *entry, command, "--binding", str(binding),
                               *map(str, args)], cwd=self.folder, env=self.env, text=True,
                              capture_output=True, timeout=12)
        self.assertFalse(self.server.secret in proc.stdout + proc.stderr, "credential leaked to CLI output")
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
                       {"room_id": "unrelated-room", "accounts": ["other-handle"]}])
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
                    self.assertEqual(result["count"], 2)
                    self.assertTrue(result["warnings"])
                    self.assertFalse(any(result["sample"]))
                    self.assertFalse(any(self.saved(result)))
                    self.assertNotIn("synthetic-private-rollup", json.dumps(result))
                else:
                    self.assertEqual(result["count"], len(expected))
                    self.assertEqual(self.saved(result), expected)

    def test_member_read_rejects_unverified_group_before_member_query(self):
        self.probe()
        for accounts in (["other-handle"], [], "demo-handle", [{"wx_account": ACCOUNT["wx_account"]}], None):
            with self.subTest(accounts=accounts):
                self.calls.clear()
                self.server.reply = lambda path, p: page([{"room_id": "room-a", "accounts": accounts}])
                self.read("getGroupFriends", {"room_id": "room-a"}, op="groups_members", expected=4)
                self.assertEqual([path for path, _ in self.calls], ["/api/getGroups"])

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
        self.assertEqual((result["code"], result["msg"]), (23, "synthetic failure"))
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
        self.assertTrue(all(set(r) == {"friend_id", "phone"} for r in rows + output["sample"]))
        default = self.read()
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
            return page([dict(row, is_send=0), row])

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
                return page([{"room_id": "demo-room", "accounts": [ACCOUNT["wx_account"]]}])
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
