"""Synthetic readback tests. The fetch callback never contacts a service."""
from datetime import datetime
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SKILLS = Path(__file__).resolve().parents[1] / ".agents/skills"
ADAPTER = SKILLS / "wechat-scrm-api"
sys.path.insert(0, str(ADAPTER / "scripts"))
from readback import build_receipt

NOW = datetime.fromisoformat("2027-01-06T10:00:00+08:00")
SOURCE = {
    "contract_version": "1.0", "mode": "connected_readonly", "task_id": "synthetic-task",
    "account_id": "account-demo", "tenant_id": "tenant-demo", "content_version": "example-v1",
    "operation": "message_send", "targets": ["example-a"], "content": "Synthetic text",
    "start": "2027-01-06T09:00:00+08:00", "end": "2027-01-06T10:00:00+08:00"
}
MSG = {"account_id": SOURCE["account_id"], "target_id": "example-a", "status": 1,
       "content": SOURCE["content"], "occurred_at": "2027-01-06T01:30:00Z",
       "event_id": "example-event-a", "outgoing": 1, "kind": 1}


def single(rows, *, source=SOURCE, cut=False, now=NOW):
    return build_receipt(source, lambda slot, params: (rows, cut), now)["items"][0]


class ReadbackTests(unittest.TestCase):
    def reconcile(self, source, receipt):
        with tempfile.TemporaryDirectory() as directory:
            task, result = (Path(directory) / name for name in ("source.json", "receipt.json"))
            task.write_text(json.dumps(source), encoding="utf-8")
            result.write_text(json.dumps(receipt), encoding="utf-8")
            check = subprocess.run([sys.executable, "-B", str(SKILLS / "task-reconcile/scripts/reconcile.py"),
                                    str(result), "--source", str(task)], text=True, capture_output=True)
            self.assertEqual(check.returncode, 0, check.stderr)
            output = json.loads(check.stdout)
            self.assertEqual(output["source_status"], "matched")
            self.assertEqual(output["planned"], len(source["targets"]))
            self.assertEqual(sum(output["counts"].values()), len(source["targets"]))
            self.assertEqual(output["items"], receipt["items"])
            return output

    def test_t13_all_outcomes_and_fixture_match_independent_source(self):
        source = dict(SOURCE, targets=[f"example-{suffix}" for suffix in "abcde"])

        def fetch(slot, params):
            self.assertEqual(slot, "messages")
            target = params["target_id"]
            self.assertEqual(params, {"target_id": target, "account_id": SOURCE["account_id"],
                                      "start": SOURCE["start"], "end": SOURCE["end"]})
            suffix = target[-1]
            if suffix == "e":
                return [], False
            code = {"a": 1, "b": 3, "c": 0, "d": 2}[suffix]
            return [dict(MSG, target_id=target, event_id="example-event-" + suffix, status=code)], False

        receipt = build_receipt(source, fetch, NOW)
        fixture = ADAPTER / "references/examples/synthetic-readback-receipt.json"
        self.assertEqual(receipt, json.loads(fixture.read_text(encoding="utf-8")))
        output = self.reconcile(source, receipt)
        self.assertEqual(output["counts"], {"succeeded": 1, "failed": 1, "pending": 1,
                                            "unknown": 2, "cancelled": 0, "expired": 0})
        self.assertFalse(output["all_accounted"])
        self.assertNotIn(SOURCE["content"], json.dumps(receipt))

    def test_four_targets_with_three_observed(self):
        source = dict(SOURCE, targets=["one", "two", "three", "missing"])

        def fetch(slot, params):
            t = params["target_id"]
            return ([] if t == "missing" else [dict(MSG, event_id=t, target_id=t)]), False

        result = self.reconcile(source, build_receipt(source, fetch, NOW))
        self.assertEqual(result["counts"]["succeeded"], 3)
        self.assertEqual(result["counts"]["unknown"], 1)
        self.assertEqual(result["items"][-1]["target_id"], "missing")

    def test_out_of_scope_or_unprovable_rows_cannot_succeed(self):
        for patch in ({"account_id": "other"}, {"target_id": "other"}, {"tenant_id": "other"},
                      {"content": MSG["content"] + " "}, {"task_id": "other"}, {"content_version": "v2"},
                      {"occurred_at": "2027-01-06T00:59:59Z"}, {"occurred_at": "2027-01-06T02:00:01Z"},
                      {"occurred_at": "2027-01-06T09:15:00"}, {"occurred_at": None},
                      {"outgoing": False}, {"outgoing": "1"}, {"status": True}, {"status": "1"},
                      {"event_id": ""}, {"event_id": None}, {"event_id": "bad event"}, {"kind": 6}):
            with self.subTest(patch=patch):
                self.assertEqual(single([dict(MSG, **patch)])["status"], "unknown")
        self.assertEqual(single([MSG, dict(MSG, outgoing=0)])["status"], "succeeded")
        self.assertEqual(single([dict(MSG, occurred_at=int(NOW.timestamp()))])["stage"], "sent")
        self.assertEqual(single([MSG], now=datetime.fromisoformat(SOURCE["start"]))["status"], "unknown")

    def test_text_requires_explicit_integer_type_and_outbound_direction(self):
        self.assertEqual(single([MSG])["stage"], "sent")
        for invalid in (-1, 0, 2, 6, 99, None, True, 1.0, "1"):
            with self.subTest(kind=invalid):
                self.assertEqual(single([dict(MSG, kind=invalid)])["status"], "unknown")
        for field in ("kind", "outgoing"):
            self.assertEqual(single([{k: v for k, v in MSG.items() if k != field}])["status"], "unknown")
        self.assertEqual(single([dict(MSG, outgoing=True)])["status"], "unknown")
        self.assertEqual(single([dict(MSG, kind=99)], source=dict(SOURCE, kind=1))["status"], "unknown")
        with self.assertRaises(ValueError):
            build_receipt(dict(SOURCE, kind=2), lambda *_: self.fail("wrong kind queried"), NOW)

    def test_incomplete_competitor_does_not_leave_an_apparently_unique_match(self):
        for field in ("account_id", "target_id", "kind", "outgoing", "content", "occurred_at"):
            with self.subTest(field=field):
                twin = dict(MSG, event_id="other-event")
                del twin[field]
                item = single([MSG, twin])
                self.assertEqual(item["status"], "unknown")
                self.assertNotIn("evidence_ref", item)
        for invalid in ({"occurred_at": "invalid"}, {"tenant_id": None}, {"outgoing": -1}, {"kind": -1}):
            with self.subTest(invalid=invalid):
                self.assertEqual(single([MSG, dict(MSG, **invalid)])["status"], "unknown")
        for other in (dict(MSG, outgoing=0), dict(MSG, target_id="other"),
                      dict(MSG, content="Other text"), dict(MSG, kind=6),
                      dict(MSG, occurred_at="2027-01-06T02:00:01Z")):
            # A provably unrelated event may be excluded even if another field is absent.
            other.pop("event_id")
            self.assertEqual(single([MSG, other])["stage"], "sent")

    def test_incomplete_post_and_invite_candidates_block_success(self):
        post_task = dict(SOURCE, operation="moments_schedule", targets=[SOURCE["account_id"]],
                         scheduled_at=SOURCE["start"])
        post = {"own": True, "account_id": SOURCE["account_id"], "occurred_at": MSG["occurred_at"],
                "content": SOURCE["content"], "event_id": "post-a"}
        for field in ("own", "occurred_at", "content"):
            other = dict(post, event_id="post-b")
            del other[field]
            self.assertEqual(single([post, other], source=post_task)["status"], "unknown")
        source = dict(SOURCE, operation="group_invite", room_id="room-a")
        card = dict(MSG, kind=6, room_id="room-a")
        other = dict(MSG, kind=6, event_id="card-b")
        self.assertEqual(single([card, other], source=source)["status"], "unknown")
        self.assertEqual(single([card, dict(other, room_id="room-b")], source=source)["stage"],
                         "invitation_sent")

    def test_no_latest_wins_and_no_success_on_incomplete_pages(self):
        self.assertEqual(single([MSG, dict(MSG, status=3)])["reason"], "ambiguous")
        self.assertEqual(single([MSG], cut=True)["reason"], "truncated")
        source = dict(SOURCE, targets=["one", "two"])
        receipt = build_receipt(source, lambda _, p: ([dict(MSG, target_id=p["target_id"])], False), NOW)
        self.assertEqual([r["reason"] for r in receipt["items"]], ["event_conflict"] * 2)
        self.assertEqual(self.reconcile(source, receipt)["counts"]["unknown"], 2)

    def test_schedule_and_publication_require_own_unique_post(self):
        source = dict(SOURCE, operation="moments_schedule", targets=[SOURCE["account_id"]],
                      scheduled_at="2027-01-06T09:25:00+08:00")
        future = build_receipt(source, lambda *_: self.fail("future post queried"),
                               datetime.fromisoformat(SOURCE["start"]))
        self.assertEqual(self.reconcile(source, future)["items"][0]["stage"], "scheduled")
        post = {"own": True, "account_id": SOURCE["account_id"], "occurred_at": MSG["occurred_at"],
                "content": SOURCE["content"], "event_id": "synthetic-post"}

        def fetch(slot, params):
            self.assertEqual(slot, "posts")
            self.assertNotIn("target_id", params)
            return [post], False

        result = self.reconcile(source, build_receipt(source, fetch, NOW))["items"][0]
        self.assertEqual(result["stage"], "published")
        self.assertEqual(result["evidence_ref"], "api:friendSns:synthetic-post")
        for rows in ([], [post, post], [dict(post, own=False)], [dict(post, account_id="other")],
                     [dict(post, occurred_at=source["start"])], [dict(post, content="other")]):
            self.assertEqual(single(rows, source=source)["status"], "unknown")
        self.assertEqual(single([post], source=source, cut=True)["status"], "unknown")

    def test_invitation_and_current_membership_are_independent(self):
        source = dict(SOURCE, operation="group_invite", room_id="synthetic-room",
                      targets=["card-only", "member-only", "no-room", "wrong-room"])
        card = dict(MSG, kind=6, room_id=source["room_id"])
        member = {"account_id": source["account_id"], "room_id": source["room_id"], "target_id": "member-only"}
        member_calls = []

        def fetch(slot, params):
            if slot == "members":
                member_calls.append(params)
                return [member], False
            self.assertEqual(slot, "messages")
            target = params["target_id"]
            row = dict(card, target_id=target, event_id=target)
            if target == "member-only":
                row["kind"] = 1
            if target == "no-room":
                row.pop("room_id")
            if target == "wrong-room":
                row["room_id"] = "other"
            return [row], False

        receipt = build_receipt(source, fetch, NOW)
        self.assertEqual(member_calls, [{"account_id": source["account_id"], "room_id": source["room_id"]}])
        self.assertEqual([r["status"] for r in receipt["membership"]], ["absent", "present", "absent", "absent"])
        self.assertEqual([r["stage"] for r in receipt["items"]], ["invitation_sent"] + ["unknown"] * 3)
        self.assertEqual(self.reconcile(source, receipt)["counts"]["succeeded"], 1)
        partial = build_receipt(source, lambda slot, _: ([member], True) if slot == "members" else ([], False), NOW)
        self.assertTrue(partial["truncated"])
        self.assertTrue(all(r["status"] == "unknown" for r in partial["membership"]))

    def test_duplicate_or_invalid_members_invalidate_absence_claims_only_on_membership(self):
        source = dict(SOURCE, operation="group_invite", room_id="room-a", targets=["recipient", "absent"])
        member = {"account_id": source["account_id"], "room_id": source["room_id"], "target_id": "recipient"}
        card = dict(MSG, kind=6, room_id="room-a", target_id="recipient")
        other = dict(member, target_id="other")
        for rows in ([member, member], [member, other, other], [member, dict(other, room_id="other-room")],
                     [member, dict(other, target_id=None)], [member, dict(other, target_id=[])], [member, {}]):
            with self.subTest(rows=rows):
                def fetch(slot, params):
                    if slot == "members":
                        return rows, False
                    return ([card] if params["target_id"] == "recipient" else []), False

                receipt = build_receipt(source, fetch, NOW)
                self.assertTrue(receipt["truncated"])
                self.assertTrue(receipt["warnings"])
                self.assertEqual([row["status"] for row in receipt["membership"]], ["unknown", "unknown"])
                self.assertEqual([item["stage"] for item in receipt["items"]], ["invitation_sent", "unknown"])

    def test_partial_or_conflicting_relation_is_not_confirmed(self):
        task = {**SOURCE, "operation": "friend_relation"}
        row = {"account_id": SOURCE["account_id"], "target_id": SOURCE["targets"][0], "status": 0}
        for extra in (dict(row), dict(row, status=2), dict(row, target_id=None), {}):
            with self.subTest(extra=extra):
                output = build_receipt(task, lambda *_: ([row, extra], False), NOW)
                self.assertEqual(output["relation_checks"][0]["status"], "unknown")
                self.assertNotIn("items", output)

    def test_relation_checks_have_no_execution_receipt(self):
        task = {"account_id": SOURCE["account_id"], "operation": "friend_relation", "tenant_id": SOURCE["tenant_id"],
                "targets": ["first", "second", "third", "missing", "partial"]}

        def fetch(slot, params):
            self.assertEqual(slot, "relations")
            index = task["targets"].index(params["target_id"])
            return ([] if index == 3 else [dict(params, status=index % 3)]), index == 4

        result = build_receipt(task, fetch, NOW)
        self.assertNotIn("items", result)
        self.assertNotIn("contract_version", result)
        self.assertEqual([r["status"] for r in result["relation_checks"]],
                         ["normal", "deleted", "deleted_by_peer", "unknown", "unknown"])

    def test_reject_invalid_tasks_before_fetch(self):
        for patch in ({"mode": "simulation"}, {"contract_version": "2"}, {"tenant_id": " "},
                      {"targets": []}, {"targets": ["x", "x"]}, {"targets": ["x", None]},
                      {"end": "2027-01-06T11:00:00"}, {"start": "2027-01-06T10:01:00+08:00"},
                      {"operation": "unknown"}, {"operation": "group_invite"}, {"expected_targets": []},
                      {"operation": "moments_schedule", "scheduled_at": SOURCE["start"]}, {"content": ""}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                build_receipt(dict(SOURCE, **patch), lambda *_: self.fail("unexpected query"), NOW)
        with self.assertRaises(ValueError):
            build_receipt(SOURCE, lambda *_: self.fail("unexpected query"), NOW.replace(tzinfo=None))


if __name__ == "__main__":
    unittest.main()
