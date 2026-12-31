"""Loopback-only readback pacing and recovery tests using independent task sources."""
import json
import os
import signal
import subprocess
import sys
from threading import Event
import time
import unittest

if __package__:
    from . import test_scrm_api_client as harness
else:
    import test_scrm_api_client as harness


class ReadbackInterruptTests(unittest.TestCase):
    # Reuse the server, isolated workspace and CLI leak checks without rerunning ClientTests.
    setUpClass = classmethod(harness.ClientTests.setUpClass.__func__)
    setUp = harness.ClientTests.setUp
    write = harness.ClientTests.write
    cli = harness.ClientTests.cli
    probe = harness.ClientTests.probe
    saved = harness.ClientTests.saved

    def source(self, operation="message_send", count=6):
        self.probe()
        self.targets = [f"example-{index}" for index in range(1, count + 1)]
        task = {"contract_version": "1.0", "mode": "connected_readonly", "task_id": "demo-readback",
                "tenant_id": self.binding["tenant_id"], "account_id": harness.ACCOUNT["account_id"],
                "operation": operation, "targets": self.targets}
        if operation != "friend_relation":
            task.update(content="Synthetic note", content_version="v1",
                        start="2024-02-02T17:00:00Z", end="2024-02-02T18:00:00Z")
        if operation == "group_invite":
            task["room_id"] = "demo-room"
        return self.write("source.json", task)

    def event(self, target, status=1, **extra):
        return harness.page([{"msg_id": "event-" + target, "friend_wx": target, "status": status,
                              "create_time": harness.EPOCH, "content": "Synthetic note",
                              "is_send": 1, "type": 1, **extra}])

    def interrupted_messages(self, disconnect):
        source = self.source()
        original = source.read_bytes()
        marker = "synthetic private diagnostic"

        def reply(path, params):
            target = params["friend_wx"]
            if target == self.targets[3]:
                if disconnect:
                    raise ConnectionAbortedError
                raise harness.BusinessReply(23, marker + " " + self.server.secret)
            if disconnect and target == self.targets[2]:
                return harness.page([])  # A completed query can already have an unknown result.
            return self.event(target, {self.targets[1]: 3, self.targets[2]: 0}.get(target, 1))

        self.server.reply = reply
        out = self.cli("readback", "--input", source, "--min-interval-ms", 0,
                       expected=4 if disconnect else 3)
        queried = self.targets[:3] + [self.targets[3]] * (3 if disconnect else 1)
        self.assertEqual([(path, p["friend_wx"]) for path, p in self.calls],
                         [("/api/getMessage", target) for target in queried])
        self.assertTrue(out["truncated"])
        self.assertEqual(out["completed_count"], 3)
        self.assertNotIn(marker, json.dumps(out))
        receipt = self.saved(out)
        self.assertTrue(receipt["truncated"])
        self.assertEqual(receipt["expected_targets"], self.targets)
        items = receipt["items"]
        self.assertEqual([item["target_id"] for item in items], self.targets)
        self.assertEqual([item["status"] for item in items[:3]],
                         ["succeeded", "failed", "unknown" if disconnect else "pending"])
        self.assertEqual([item["event_id"] for item in items[:2]],
                         ["event-" + target for target in self.targets[:2]])
        self.assertEqual(items[3:], [{"target_id": target, "status": "unknown", "stage": "unknown",
                                      "reason": "truncated"} for target in self.targets[3:]])
        if disconnect:
            self.assertEqual(items[2]["reason"], "no_match")
            self.assertEqual(out["failure_kind"], "unreachable")
        else:
            self.assertEqual(out["code"], 23)
            error_path = (self.folder / out["error_path"]).resolve()
            self.assertTrue(error_path.is_relative_to(self.folder.resolve()))
            self.assertIn(marker, error_path.read_text(encoding="utf-8"))
            self.assertNotIn(marker, json.dumps(receipt))
        self.assertEqual(source.read_bytes(), original)

        proc = subprocess.run([sys.executable, "-B", str(harness.SKILLS / "task-reconcile/scripts/reconcile.py"),
                               out["data_path"], "--source", str(source)],
                              cwd=self.folder, text=True, capture_output=True, timeout=10)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        checked = json.loads(proc.stdout)
        self.assertEqual(checked["source_status"], "matched")
        self.assertFalse(checked["all_accounted"])
        self.assertEqual(checked["planned"], 6)
        self.assertEqual(checked["items"], items)
        self.assertEqual(checked["counts"]["unknown"], 4 if disconnect else 3)

    def test_fourth_target_business_error_preserves_first_three_and_reconciles(self):
        self.interrupted_messages(disconnect=False)

    def test_disconnect_retries_only_interrupted_target_and_preserves_prior_unknown(self):
        self.interrupted_messages(disconnect=True)

    def stop_during_fourth_query(self, sig, expected_exit):
        source = self.source()
        original = source.read_bytes()
        waiting, release = Event(), Event()

        def reply(path, params):
            target = params["friend_wx"]
            if target == self.targets[3]:
                # The first three replies are complete. Keep the fourth request in flight.
                waiting.set()
                release.wait(timeout=12)
                raise ConnectionAbortedError
            return self.event(target)

        self.server.reply = reply
        args = [sys.executable, "-B", str(harness.CLIENT), "readback", "--binding", "binding.json",
                "--input", str(source), "--min-interval-ms", "0"]
        with subprocess.Popen(args, cwd=self.folder, env=self.env, text=True, start_new_session=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
            try:
                self.assertTrue(waiting.wait(timeout=8), "fourth read never reached loopback")
                child.send_signal(sig)
                stdout, stderr = child.communicate(timeout=8)
            finally:
                release.set()
                if child.poll() is None:
                    child.kill()
                    child.communicate(timeout=5)
        self.assertFalse(self.server.secret in stdout + stderr, "credential leaked to CLI output")
        for path in self.folder.rglob("*"):
            if path.is_file():
                self.assertFalse(self.server.secret.encode() in path.read_bytes(), "credential in saved file")
        self.assertEqual(child.returncode, expected_exit)
        self.assertNotIn("Traceback", stderr)
        self.assertEqual([(p, q["friend_wx"]) for p, q in self.calls],
                         [("/api/getMessage", t) for t in self.targets[:4]])
        out = json.loads(stdout)
        self.assertEqual(out["failure_kind"], "interrupted")
        self.assertEqual(out["completed_count"], 3)
        self.assertTrue(out["truncated"])
        receipt = self.saved(out)
        self.assertTrue(receipt["truncated"])
        self.assertEqual(receipt["expected_targets"], self.targets)
        self.assertEqual([item["target_id"] for item in receipt["items"]], self.targets)
        self.assertEqual([(item["status"], item["event_id"]) for item in receipt["items"][:3]],
                         [("succeeded", "event-" + t) for t in self.targets[:3]])
        self.assertEqual(receipt["items"][3:], [
            {"target_id": t, "status": "unknown", "stage": "unknown", "reason": "truncated"}
            for t in self.targets[3:]])
        self.assertEqual(source.read_bytes(), original)

    @unittest.skipUnless(os.name == "posix", "requires POSIX signals")
    def test_sigint_preserves_completed_targets(self):
        self.stop_during_fourth_query(signal.SIGINT, 130)

    @unittest.skipUnless(os.name == "posix", "requires POSIX signals")
    def test_sigterm_preserves_completed_targets(self):
        self.stop_during_fourth_query(signal.SIGTERM, 143)

    def test_friend_relation_interruption_keeps_checked_relationships(self):
        source = self.source("friend_relation", count=3)

        def reply(path, params):
            if params["wx_id"] == self.targets[1]:
                raise harness.BusinessReply(23, "synthetic relation interruption")
            return harness.page([{"wx_id": params["wx_id"], "status": 0}])

        self.server.reply = reply
        out = self.cli("readback", "--input", source, "--min-interval-ms", 0, expected=3)
        self.assertEqual([(path, p["wx_id"]) for path, p in self.calls],
                         [("/api/getFriends", t) for t in self.targets[:2]])
        self.assertEqual(out["completed_count"], 1)
        receipt = self.saved(out)
        self.assertTrue(receipt["truncated"])
        self.assertEqual(receipt["relation_checks"],
                         [{"target_id": t, "status": "normal" if i == 0 else "unknown"}
                          for i, t in enumerate(self.targets)])

    def test_malformed_account_scope_preserves_earlier_checks(self):
        source = self.source("friend_relation", count=3)

        def reply(path, params):
            handle = harness.ACCOUNT["wx_account"] if params["wx_id"] == self.targets[0] else []
            return harness.page([{"wx_id": params["wx_id"], "account_wx": handle, "status": 0}])

        self.server.reply = reply
        out = self.cli("readback", "--input", source, "--min-interval-ms", 0, expected=4)
        self.assertEqual(out["failure_kind"], "unexpected_shape")
        self.assertEqual(out["responses_received"], 2)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(out["completed_count"], 1)
        self.assertEqual([r["status"] for r in self.saved(out)["relation_checks"]],
                         ["normal", "unknown", "unknown"])

    def test_invitation_interruption_stops_before_membership_requests(self):
        source = self.source("group_invite", count=3)

        def reply(path, params):
            if params.get("friend_wx") == self.targets[0]:
                return self.event(self.targets[0], type=6, room_id="demo-room")
            raise harness.BusinessReply(23, "synthetic invitation interruption")

        self.server.reply = reply
        out = self.cli("readback", "--input", source, "--min-interval-ms", 0, expected=3)
        self.assertEqual([(path, p.get("friend_wx")) for path, p in self.calls],
                         [("/api/getMessage", t) for t in self.targets[:2]])
        self.assertEqual(out["completed_count"], 1)
        receipt = self.saved(out)
        self.assertTrue(receipt["truncated"])
        self.assertEqual([item["stage"] for item in receipt["items"]], ["invitation_sent", "unknown", "unknown"])
        self.assertEqual(receipt["membership"], [{"target_id": t, "status": "unknown"} for t in self.targets])

    def test_default_and_configured_request_spacing_at_server(self):
        source = self.source(count=3)
        arrivals = []

        def reply(path, params):
            arrivals.append(time.monotonic_ns())
            return self.event(params["friend_wx"])

        self.server.reply = reply
        for delay, options in [(200, ()), (300, ("--min-interval-ms", 300))]:
            with self.subTest(delay=delay):
                arrivals.clear()
                self.calls.clear()
                out = self.cli("readback", "--input", source, *options)
                self.assertEqual([params["friend_wx"] for _, params in self.calls], self.targets)
                self.assertEqual(len(arrivals), 3)
                for first, second in zip(arrivals, arrivals[1:]):
                    self.assertGreaterEqual(second - first, delay * 1_000_000)
                self.assertFalse(self.saved(out)["truncated"])

    def test_negative_interval_fails_before_query(self):
        source = self.source(count=1)
        self.cli("readback", "--input", source, "--min-interval-ms", -1, expected=2)
        self.assertFalse(self.calls)


if __name__ == "__main__":
    unittest.main()
