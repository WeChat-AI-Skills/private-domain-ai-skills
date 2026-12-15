"""Recovery regressions. Synthetic objects and local SQLite only."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SKILLS = Path(__file__).resolve().parents[1] / ".agents/skills"
RECEIPT = SKILLS / "task-reconcile/scripts"
OP = SKILLS / "wechat-scrm-operator"
sys.path[:0] = [str(RECEIPT), str(OP / "scripts")]
from mock_scrm import MockSCRM, command_hash, fixture
from reconcile import reconcile
import scrm


def sent(target):
    return dict(target_id=target, status="succeeded", stage="sent", evidence_ref="proof-" + target,
                verified_at="2026-12-15T17:00:00+08:00")


class ReconcileSourceTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path = Path(work.name)
        self.db = MockSCRM(self.path / "synthetic.sqlite")
        command, grant = fixture()
        self.c = dict(command, task_id="MSG42", targets=["A", "B", "C", "D"])
        self.grant = dict(grant, authorized_command_hash=command_hash(self.c))
        self.key = tuple(self.c[k] for k in ("tenant_id", "account_id", "operation", "idempotency_key"))
        self.r = {k: self.c[k] for k in ("contract_version", "mode", "operation", "task_id",
                                         "tenant_id", "account_id", "content_version")}
        self.r.update(expected_targets=self.c["targets"], items=[
            sent("A"), dict(sent("B"), status="failed", stage="failed"),
            dict(target_id="C", status="pending", stage="processing")])

    def test_source_five_variants(self):
        for ids, missing, extra, unknown in [("ABCD", [], [], 1), ("ABC", ["D"], [], 1),
                                              ("ABCX", ["D"], ["X"], 1), ("A", ["B", "C", "D"], [], 3),
                                              ("DCBA", [], [], 1)]:
            with self.subTest(ids=ids):
                rows = [r for r in self.r["items"] if r["target_id"] in ids]
                if extra:
                    rows.append(sent("X"))
                res = reconcile(dict(self.r, expected_targets=list(ids), items=rows), self.c)
                self.assertEqual(res["source_status"], "conflict" if missing else "matched")
                self.assertEqual((res["missing_targets"], res["extra_targets"]), (missing, extra))
                self.assertEqual(res["planned"], 4)
                self.assertEqual((res["counts"]["succeeded"], res["counts"]["unknown"]), (1, unknown))
                self.assertFalse(res["all_accounted"])
                self.assertEqual([i["target_id"] for i in res["items"]], list("ABCD"))

    def test_original_scope_is_mandatory_for_full_reconciliation(self):
        r = dict(self.r, items=[sent(t) for t in self.c["targets"]])
        self.assertTrue(reconcile(r, self.c)["all_accounted"])
        self.assertFalse(reconcile(r)["all_accounted"])
        self.assertEqual(reconcile(r)["source_status"], "missing")
        for key in ("tenant_id", "account_id", "task_id", "mode", "contract_version", "operation", "content_version"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                reconcile(r, dict(self.c, **{key: "other"}))
        for bad in (self.r, {}, dict(self.c, targets=[])):
            with self.assertRaises(ValueError):
                reconcile(r, bad)

    def test_receipt_cannot_be_its_own_submission(self):
        r = dict(self.r, targets=["A"], expected_targets=["A"], items=[sent("A")])
        for source in (r, deepcopy(r)):
            with self.assertRaises(ValueError):
                reconcile(r, source)
        f = self.path / "both.json"
        f.write_text(json.dumps(r))
        p = subprocess.run([sys.executable, str(RECEIPT/"reconcile.py"), str(f), "--source", str(f)],
                           text=True, capture_output=True)
        self.assertEqual(p.returncode, 2)
        self.assertIn("different files", p.stderr)

    def test_cli_source_and_increment(self):
        def fixture_path(name, value):
            path = self.path / name
            path.write_text(json.dumps(value))
            return str(path)
        cmd = [sys.executable, str(RECEIPT / "reconcile.py"), "--source", fixture_path("src", self.c)]
        legacy = subprocess.check_output(cmd[:2] + [fixture_path("legacy", self.r)])
        self.assertEqual(json.loads(legacy)["source_status"], "missing")
        cli = subprocess.run(cmd + [fixture_path("shrink", dict(self.r, expected_targets=["A"], items=[sent("A")]))],
                             capture_output=True, text=True)
        self.assertEqual(cli.returncode, 2)
        self.assertEqual(json.loads(cli.stdout)["planned"], 4)
        inc = dict(self.r, items=[sent("C"), sent("D")])
        result = subprocess.check_output(cmd + [fixture_path("base", self.r), "--increment", fixture_path("inc", inc)])
        self.assertTrue(json.loads(result)["all_accounted"])

    def test_timeout_reopen_increment_duplicate_conflict(self):
        with self.assertRaises(TimeoutError):
            self.db.submit(self.c, self.grant, timeout_after_accept=True)
        self.db = MockSCRM(self.path / "synthetic.sqlite")
        self.assertEqual(self.db.query(*self.key)["task_id"], "MSG42")
        self.db.set_synthetic_results(*self.key, self.r["items"])
        for batch in ([sent("D")], [sent("D")], [sent("C")], [self.r["items"][2]]):
            self.db.set_synthetic_results(*self.key, batch)
        result = reconcile(self.db.query(*self.key), self.c)
        self.assertTrue(result["all_accounted"])
        self.assertEqual(result["counts"]["succeeded"], 3)
        self.db.set_synthetic_results(*self.key, [dict(sent("A"), evidence_ref="proof-conflict",
                                                      stage="failed", status="failed")])
        self.db.set_synthetic_results(*self.key, [sent("A")])
        result = reconcile(self.db.query(*self.key), self.c)
        self.assertEqual(result["conflict_targets"], ["A"])
        self.assertEqual(result["counts"]["unknown"], 1)
        self.assertFalse(result["all_accounted"])
        self.assertEqual(self.db.submission_count(), 1)
        self.assertIn("proof-conflict", json.dumps(self.db.history(*self.key)))
        self.assertIn("proof-A", json.dumps(self.db.history(*self.key)))

    def test_snapshot_gap_and_missing_proof(self):
        self.db.submit(self.c, self.grant)
        self.db.set_synthetic_results(*self.key, [dict(sent("A"), evidence_ref=None), sent("B")])
        r = self.db.query(*self.key)
        self.assertEqual(r["items"][0]["status"], "unknown")
        self.assertEqual(reconcile(r, self.c)["counts"]["unknown"], 3)
        self.db.set_synthetic_results(*self.key, [sent("A")], snapshot=True)
        r = reconcile(self.db.query(*self.key), self.c)
        self.assertFalse(r["all_accounted"])
        self.assertEqual(r["counts"]["unknown"], 3)
        self.assertIn("proof-B", json.dumps(self.db.history(*self.key)))

    def test_per_object_event_cannot_be_reused(self):
        head = dict(self.r, items=[dict(sent("A"), event_id="evt")])
        delta = dict(self.r, items=[dict(sent("D"), event_id="evt")])
        out = reconcile(head, self.c, increments=[head, delta])
        self.assertEqual(out["conflict_targets"], ["A", "D"])
        self.assertEqual(out["counts"]["unknown"], 4)

    def test_conflicts_survive_intervening_snapshot(self):
        self.db.submit(self.c, self.grant)
        self.db.set_synthetic_results(*self.key, [sent("B")])
        self.db.set_synthetic_results(*self.key, [sent("C")], snapshot=True)
        self.db.set_synthetic_results(*self.key, [dict(sent("B"), status="failed", stage="failed")])
        self.assertEqual(reconcile(self.db.query(*self.key), self.c)["conflict_targets"], ["B"])

    def test_same_event_contradiction_and_increment_scope(self):
        bad = dict(self.r, items=[dict(sent("A"), status="failed", stage="failed")])
        report = reconcile(self.r, self.c, increments=[self.r, bad])
        self.assertEqual(report["conflict_targets"], ["A"])
        self.assertEqual(report["counts"]["unknown"], 2)
        with self.assertRaises(ValueError):
            reconcile(self.r, self.c, increments=[dict(bad, task_id="wrong")])


class QueryRecoveryTests(unittest.TestCase):
    def setUp(self):
        def read(part):
            return scrm.read_json(OP / ("references/examples/synthetic-" + part + ".json"))
        self.binding, self.call, self.result = map(read, ("binding", "call", "result"))
        self.q, self.reply = map(read, ("query-call", "query-result"))

    def check(self, reply):
        return scrm.check_result(reply, self.q, self.binding, origin_call=self.call, origin_result=self.result)

    def test_all_query_branches_bind_original_id(self):
        for status in ("succeeded", "failed", "unknown"):
            r = deepcopy(self.reply)
            if status != "succeeded":
                r.update(status=status, stage=status, error="lookup failed", observation=None,
                         next_action="query_original", evidence_refs=[])
                missing = self.check(dict(r, platform_ref=None))
                self.assertEqual(missing["business_status"], "unknown")
                self.assertTrue(missing["review_required"])
            with self.subTest(status=status), self.assertRaisesRegex(ValueError, "platform reference"):
                self.check(dict(r, platform_ref="other"))

    def test_query_status_separate_from_business(self):
        for status, stage, action in (("accepted", "scheduled", "none"), ("succeeded", "published", "none"),
                                      ("failed", "failed", "do_not_retry"), ("unknown", "unknown", "query_original")):
            r = deepcopy(self.reply)
            r.update(next_action=action, observed_at="2026-11-13T10:03:00Z")
            r["observation"].update(status=status, stage=stage)
            report = self.check(r)
            self.assertEqual((report["record_status"], report["record_stage"]), ("succeeded", "queried"))
            self.assertEqual((report["business_status"], report["business_stage"]), (status, stage))
            self.assertEqual(report["next_action"], action)

    def test_early_publication_direct_and_reopened(self):
        early = dict(self.result, status="succeeded", stage="published", next_action="none")
        report = scrm.check_result(early, self.call, self.binding)
        self.assertEqual(report["early_by_seconds"], 59 * 60)
        self.assertTrue(report["review_required"])
        self.reply["observation"].update(status="succeeded", stage="published")
        self.assertIn("before_scheduled_time", self.check(self.reply)["warnings"])
        self.assertFalse(self.check(dict(self.reply, observed_at="2026-11-13T10:00:00Z"))["review_required"])


if __name__ == "__main__":
    unittest.main()
