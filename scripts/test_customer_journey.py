"""New project, upgrade, audience and scheduled-edit regressions. No live tools."""
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

import install_skills
import verify_install
import validate_architecture as arch

ROOT = install_skills.ROOT
OPS = ROOT / ".agents/skills/private-domain-ops"
screen = runpy.run_path(str(OPS/"scripts/campaign.py"))["screen"]
edit = runpy.run_path(str(OPS/"scripts/check_edit.py"))["check"]


def snapshot():
    return dict(tenant_id="T1", account_id="W1", campaign_id="A1", source_ref="list-1",
                verified_history=True, as_of="2026-12-15T15:00:00+08:00",
                targets=["C01", "C03", "C04", "C05", "C06", "C07", "C08", "C09"],
                current=[dict(id="C01", do_not_contact=True, service_request=True),
                         dict(id="C04", member=True),
                         dict(id="C03", identity_verified=True, evidence_ref="obs", checked_at="2026-12-15T14:59:00+08:00",
                              recheck_at="2026-12-15T15:30:00+08:00", consented=True, consent_ref="consent",
                              do_not_contact=False, paid=False, in_service=False, member=False,
                              already_invited=False, frequency_limit=False)])


class CustomerJourney(unittest.TestCase):
    def test_L05_historical_vs_live(self):
        data = snapshot()
        self.assertEqual(screen(data)["candidates"], ["C03"])
        for field in ("paid", "do_not_contact", "in_service", "frequency_limit", "already_invited"):
            data = snapshot()
            data["current"][-1][field] = True
            result = screen(data)
            self.assertEqual(result["historical_count"], 8)
            self.assertEqual(result["candidate_count"], 0)
            self.assertEqual(len(result["unknown"]), 5)
            self.assertEqual(result["service_requests"], ["C01"])

    def test_B01_consent_checks(self):
        data = snapshot()
        self.assertFalse(screen(data)["execution_authorized"])
        for patch, key in [({"consented": None}, "needs_consent"), ({"consented": False}, "excluded"),
                           ({"member": True}, "excluded"), ({"identity_verified": False}, "unknown"),
                           ({"recheck_at": data["as_of"]}, "unknown")]:
            data = snapshot()
            data["current"][-1].update(patch)
            self.assertIn("C03", screen(data)[key])
            self.assertFalse(screen(data)["candidates"])
        for patch in ({"tenant_id": "T2"}, {"id": "C99"}, {"id": "C01"}):
            data = snapshot()
            data["current"][-1].update(patch)
            with self.assertRaises(ValueError):
                screen(data)

    def test_R04_zero_one_many_and_exact_readback(self):
        before = dict(tenant_id="T1", account_id="W1", targets=["A"], content_version="v1",
                      created_at="2026-12-14T10:00:00+08:00", scheduled_at="2026-12-15T15:00:00+08:00",
                      status="scheduled", content={"images": ["a"], "text": "x\n\ny"})
        patch = {"images": ["b"]}
        record = dict(original=before, patch=patch, observed_at="2026-12-15T11:00:00+08:00")
        for n, state in [(0, "unresolved"), (1, "preview_only"), (2, "unresolved")]:
            self.assertEqual(edit(dict(record, matches=[before]*n))["status"], state)
        for missing in ("未知", "NULL", "unknown", "***", "＊＊＊", "未***"):
            before.update(platform_ref=missing)
            self.assertEqual(edit(dict(record, matches=[before]))["status"], "preview_only")
        before.update(platform_ref="P1")
        proposed = dict(before, content={**before["content"], **patch}, content_version="v2")
        record.update(matches=[before], new_version="v2", reviewed=True, approved_target=proposed)
        self.assertEqual(edit(record)["status"], "preview_checked")
        self.assertEqual(edit(dict(record, reviewed=False))["status"], "approval_mismatch")
        self.assertEqual(edit(dict(record, matches=[dict(before, content_version="v3")]))["status"], "conflict")
        self.assertEqual(edit(dict(record, observed_at=before["scheduled_at"]))["status"], "stale")
        # Separate local save and reopen. The preflight never performs a platform write.
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp)/"original.json"
            f.write_text(json.dumps(before))
            self.assertEqual(json.loads(f.read_text()), record["original"])
            f.write_text(json.dumps(proposed))
            actual = json.loads(f.read_text())
            record.update(saves=1, readback=actual)
            self.assertEqual(edit(record)["status"], "readback_matched")
            for field, val in [("platform_ref", "P2"), ("account_id", "W2"), ("targets", ["B"]),
                               ("content", {"images": ["b"], "text": "x\ny"})]:
                self.assertEqual(edit(dict(record, readback=dict(actual, **{field:val})))["status"], "readback_mismatch")
            self.assertEqual(edit(dict(record, saves=2))["status"], "readback_mismatch")

    def test_I02_drafts_never_require_backoffice(self):
        data = arch.runtime().load(OPS)
        names = {s["name"] for s in json.loads((ROOT/"manifest.json").read_text())["skills"]}
        for flow in data["workflows"]["workflows"]:
            step = flow["steps"][0]
            self.assertEqual(step["kind"], "draft")
            step["kind"] = "readonly"
            self.assertTrue(any("draft path" in p for p in arch.validate(data, names)))
            step["kind"] = "draft"

    def test_V01_wrong_root_or_old_host_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp).resolve()
            target = project/".agents/skills"
            inst = install_skills.install(ROOT, target)
            rows = [dict(name=n, path=str(target/n/"SKILL.md"), enabled=True) for n in inst["skills"]]
            def report():
                return verify_install.verify(target, project, lambda _: rows)
            self.assertEqual(report()["verified_count"], len(inst["skills"]))
            orig = rows[0]
            other = project/"second"
            stale = other/orig["name"]/"SKILL.md"
            stale.parent.mkdir(parents=True)
            stale.write_text("old")
            rows.append(dict(orig, path=str(stale)))
            self.assertEqual(report()["status"], "blocked")
            rows.pop(0)
            self.assertEqual(report()["verified_count"], len(inst["skills"]) - 1)
            check = subprocess.run([sys.executable, str(ROOT/"scripts/install_skills.py"),
                                    "--target", str(target), "--also-check", str(other), "--update"],
                                   capture_output=True, text=True)
            self.assertEqual(check.returncode, 2)
            self.assertIn(str(stale.parent), check.stderr)
            self.assertEqual(stale.read_text(), "old")
            self.assertEqual(install_skills.hashes(target/orig["name"]), inst["skills"][orig["name"]])
