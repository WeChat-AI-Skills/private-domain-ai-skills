"""Synthetic loopback regressions for private identifiers and public previews."""
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

if __package__:
    from . import test_scrm_api_client as harness
else:
    import test_scrm_api_client as harness


# The same digits are an identifier in one field and sensitive text in another.
HANDLE = "138" + "0000" + "1234"
MASKED = "138****1234"
SUFFIXED = "synthetic-" + HANDLE


class IdentifierTests(unittest.TestCase):
    setUpClass = classmethod(harness.ClientTests.setUpClass.__func__)
    setUp = harness.ClientTests.setUp
    write = harness.ClientTests.write
    probe = harness.ClientTests.probe
    read = harness.ClientTests.read
    saved = harness.ClientTests.saved

    def cli(self, *args, **kwargs):
        run = subprocess.run

        def check_streams(*pos, **kw):
            proc = run(*pos, **kw)
            self.assertFalse(HANDLE in proc.stdout + proc.stderr, "identifier leaked to CLI output")
            return proc

        with patch.object(harness.subprocess, "run", check_streams):
            return harness.ClientTests.cli(self, *args, **kwargs)

    def test_probe_supplies_unmodified_account_to_get_labels(self):
        account = dict(harness.ACCOUNT, wx_account=HANDLE)
        self.server.reply = lambda path, params: harness.page([account])
        card = self.saved(self.probe())
        label = {"account_wx": HANDLE, "label_name": "demo", "friend_count": 1}
        self.server.reply = lambda path, params: [label]
        labels = self.saved(self.read("getLabels", {}, op="tags_list"))
        self.assertEqual(self.calls, [("/api/getLabels", {"account_wx": HANDLE})])
        self.assertEqual(card["account"]["wx_account"], HANDLE)
        self.assertEqual(labels, [label])

    def test_friend_identifiers_survive_without_exposing_contact_text(self):
        self.probe()
        friend = {"wx_id": SUFFIXED, "wx_account": HANDLE, "friend_id": "friend-" + HANDLE,
                  "phone": int(HANDLE), "nickname": "name " + HANDLE, "remark": "note " + HANDLE}
        self.server.reply = lambda path, params: harness.page([friend])
        out = self.read("getFriends", {}, "--fields", ",".join(friend))
        self.assertEqual(out["sample"], [{"phone": MASKED}])
        self.assertEqual(self.saved(out), [dict(friend, phone=MASKED, nickname="name " + MASKED,
                                                remark="note " + MASKED)])

    def test_message_identifiers_survive_without_exposing_content(self):
        self.probe()
        msg = {"msg_id": SUFFIXED, "friend_wx": HANDLE, "type": 1, "is_send": 0, "status": 1,
               "content": "text " + HANDLE, "create_time": harness.EPOCH}
        # A label inside arbitrary message content is not a trusted identifier field.
        nested = dict(msg, msg_id="nested", content={"wx_id": HANDLE})
        self.server.reply = lambda path, params: harness.page([msg, nested])
        out = self.read("getMessage", {"friend_wx": HANDLE}, "--fields", ",".join(msg),
                        op="messages_history")
        self.assertEqual(self.calls[0][1]["friend_wx"], HANDLE)
        self.assertEqual(self.saved(out), [dict(msg, content="text " + MASKED),
                                           dict(nested, content={"wx_id": MASKED})])

    def test_error_note_masks_digits_and_credentials(self):
        self.probe()
        self.server.error = {"code": 23, "msg": "contact " + HANDLE + " " + self.server.secret}
        out = self.read(expected=3)
        path = Path(out["error_path"]).resolve()
        self.assertTrue(path.is_relative_to(self.folder.resolve()))
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["msg"],
                         "contact " + MASKED + " [redacted]")

    def test_independent_source_matches_three_target_receipt(self):
        self.probe()
        targets = ["synthetic-ordinary", HANDLE, SUFFIXED]
        task = {"contract_version": "1.0", "mode": "connected_readonly", "task_id": "demo-readback",
                "tenant_id": self.binding["tenant_id"], "account_id": harness.ACCOUNT["account_id"],
                "operation": "message_send", "targets": targets, "content": "Synthetic note",
                "content_version": "v1", "start": "2024-02-02T17:00:00Z", "end": "2024-02-02T18:00:00Z"}
        source = self.write("independent-source.json", task)

        def events(path, params):
            target = params["friend_wx"]
            return harness.page([{"msg_id": "event-" + target, "friend_wx": target, "status": 1,
                                  "create_time": harness.EPOCH, "content": task["content"], "is_send": 1, "type": 1}])

        self.server.reply = events
        out = self.cli("readback", "--input", source, "--min-interval-ms", 0)
        self.assertEqual([params["friend_wx"] for _, params in self.calls], targets)
        self.assertEqual(json.loads(source.read_text(encoding="utf-8")), task)
        receipt = self.saved(out)
        proc = subprocess.run([sys.executable, "-B", str(harness.SKILLS / "task-reconcile/scripts/reconcile.py"),
                               out["data_path"], "--source", str(source)],
                              cwd=self.folder, text=True, capture_output=True, timeout=10)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads(proc.stdout)
        self.assertEqual(result["source_status"], "matched")
        self.assertTrue(result["all_accounted"])
        self.assertEqual(result["items"], receipt["items"])
        self.assertEqual(receipt["expected_targets"], targets)
        self.assertEqual([item["target_id"] for item in receipt["items"]], targets)
        for item, target in zip(receipt["items"], targets):
            self.assertEqual(item["event_id"], "event-" + target)
            self.assertEqual(item["evidence_ref"], "api:getMessage:event-" + target)
            self.assertEqual(item["status"], "succeeded")

    def test_sensitive_output_directory_rejected_before_connect(self):
        out = self.cli("probe", "--output-dir", self.folder / SUFFIXED, expected=2)
        self.assertIn("输出目录", out["error"])
        self.assertIsNone(out["data_path"])
        self.assertFalse(self.calls)

    def test_tag_tree_id_exceptions_do_not_apply_to_message_text(self):
        self.probe()
        child = {"_id": SUFFIXED, "pid": HANDLE, "name": HANDLE}
        tag = {"_id": HANDLE, "name": HANDLE, "children": [child]}
        self.server.reply = lambda path, params: [tag]
        result = self.saved(self.read("getProductTag", {}, "--approval-ref", "demo", op="tags_list"))
        self.assertEqual(result, [dict(tag, name=MASKED, children=[dict(child, name=MASKED)])])
        text = {"children": [child], "numeric": float(HANDLE)}
        self.server.reply = lambda path, params: harness.page([{"msg_id": HANDLE, "friend_wx": HANDLE,
                                                               "content": text}])
        item, = self.saved(self.read("getMessage", {"friend_wx": HANDLE}, op="messages_history"))
        self.assertEqual(item["msg_id"], HANDLE)
        self.assertEqual(item["content"], {"children": [{"_id": "synthetic-" + MASKED, "pid": MASKED,
                                                        "name": MASKED}], "numeric": MASKED})

    def test_old_masked_probe_requires_refresh_before_network(self):
        out = self.probe()
        card = self.saved(out)
        card["account"]["wx_account"] = "old-" + MASKED
        Path(out["data_path"]).write_text(json.dumps(card), encoding="utf-8")
        self.assertIn("probe", self.read(expected=2)["error"])
        self.assertFalse(self.calls)

    def test_credential_in_identifier_triggers_safe_failure(self):
        account = dict(harness.ACCOUNT, wx_account="private-" + self.server.secret)
        self.server.reply = lambda path, params: harness.page([account])
        out = self.cli("probe", expected=4)
        self.assertIsNone(out["data_path"])
        self.assertFalse(list(self.folder.rglob("probe-*.json")))

    def test_post_group_member_and_relation_ids_stay_private_and_exact(self):
        self.probe()
        post = {"sns_id": HANDLE, "snsId": SUFFIXED, "wx_id": harness.ACCOUNT["wx_id"],
                "content": "text " + HANDLE}
        self.server.reply = lambda path, params: harness.page([post])
        self.assertEqual(self.saved(self.read("friendSns", {"is_myself": 1}, op="moments_history")),
                         [dict(post, content="text " + MASKED)])
        group = {"group_id": SUFFIXED, "room_id": HANDLE, "accounts": [harness.ACCOUNT["wx_account"]],
                 "roomowner": HANDLE, "roomowner_name": HANDLE}
        self.server.reply = lambda path, params: harness.page([group])
        self.assertEqual(self.saved(self.read("getGroups", {}, op="groups_members")),
                         [dict(group, roomowner_name=MASKED)])
        task = {"operation": "friend_relation", "tenant_id": self.binding["tenant_id"],
                "account_id": harness.ACCOUNT["account_id"], "targets": [HANDLE]}
        self.server.reply = lambda path, params: harness.page([{"wx_id": HANDLE, "status": 0}])
        receipt = self.saved(self.cli("readback", "--input", self.write("relations.json", task)))
        self.assertEqual(receipt["relation_checks"], [{"target_id": HANDLE, "status": "normal"}])

    def test_digest_digits_survive_in_probe_path_and_card(self):
        # Supply a deterministic format fixture for this binding only. Keep the ephemeral port.
        digits = "139" + "0000" + "6789"
        digest = "sha256:" + "a" * 20 + digits + "b" * 33
        self.setup_code = ("original = scrm_api.scrm.input_digest; "
                           f"scrm_api.scrm.input_digest = lambda value: {digest!r} "
                           f"if value == {self.binding!r} else original(value)")
        out = self.probe()
        self.assertIn("probe-" + digest.split(":")[1] + "-", Path(out["data_path"]).name)
        self.assertEqual(self.saved(out)["binding_digest"], digest)
        self.assertEqual(self.saved(self.read()), [])
        self.assertEqual(self.calls[0][0], "/api/getFriends")


if __name__ == "__main__":
    unittest.main()
