"""Offline checks for the bundled V2.1 manual and safe upgrades."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import install_skills as installer
from validate_skills import LINK_RE

ROOT = installer.ROOT
SKILL = "wechat-scrm-onboarding"
MANUAL = "references/scrm-onboarding-manual.md"
# Original docs/scrm-onboarding-manual.md at commit 53d4726.
SHA256 = "537cc7dd23953432935caf2be2bfe13351ca031482cf42bc78f39350dfec06c4"


class OnboardingManualTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.target = self.base / "host" / "skills"

    def assert_manual_link(self, entry, manual):
        paths = [(entry.parent / link.split("#")[0]).resolve()
                 for link in LINK_RE.findall(entry.read_text(encoding="utf-8"))
                 if not link.startswith(("https:", "http:", "#", "/"))]
        self.assertIn(manual.resolve(strict=True), paths)

    def test_single_original_body_and_old_docs_link(self):
        manual = ROOT / ".agents/skills" / SKILL / MANUAL
        body = manual.read_bytes()
        self.assertEqual(hashlib.sha256(body).hexdigest(), SHA256)
        self.assert_manual_link(ROOT / "docs" / manual.name, manual)
        copies = [p for p in ROOT.rglob("*.md") if ".git" not in p.parts and body in p.read_bytes()]
        self.assertEqual(copies, [manual])

    def test_fresh_install_has_registered_manual_and_local_entry(self):
        manifest = json.loads((ROOT / "manifest.json").read_text())
        owners = [s["name"] for s in manifest["skills"] if MANUAL in s["resources"]]
        self.assertEqual(owners, [SKILL])
        installer.install(ROOT, self.target)
        receipt = json.loads((self.target / installer.RECEIPT).read_text())
        self.assertEqual(receipt["skills"][SKILL][MANUAL], SHA256)
        manual = self.target / SKILL / MANUAL
        self.assert_manual_link(self.target / SKILL / "SKILL.md", manual)
        self.assertEqual(hashlib.sha256(manual.read_bytes()).hexdigest(), SHA256)

    def install_prior_fixture(self):
        # Synthetic pre-manual installation, independent of Git and previous releases.
        prior = self.base / "prior"
        entries = []
        for name in ("private-domain-ops", SKILL):
            path = ".agents/skills/" + name
            (prior / path).mkdir(parents=True)
            (prior / path / "SKILL.md").write_text("previous entry\n")
            entries.append({"name": name, "path": path})
        (prior / "manifest.json").write_text(json.dumps({"version": "synthetic", "skills": entries}))
        installer.install(prior, self.target)

    def test_update_adds_manual_without_writing_on_preview(self):
        self.install_prior_fixture()
        before = installer.hashes(self.target)
        installer.install(ROOT, self.target, update=True, dry_run=True)
        self.assertEqual(installer.hashes(self.target), before)
        installer.install(ROOT, self.target, update=True)
        manual = self.target / SKILL / MANUAL
        self.assert_manual_link(self.target / SKILL / "SKILL.md", manual)
        self.assertEqual(hashlib.sha256(manual.read_bytes()).hexdigest(), SHA256)
        self.assertTrue(installer.install(ROOT, self.target)["unchanged"])

    def test_local_changes_block_entire_update_and_identify_files_without_contents(self):
        self.install_prior_fixture()
        (self.target / "private-domain-ops/SKILL.md").unlink()
        (self.target / SKILL / "SKILL.md").write_text("customer entry")
        manual = self.target / SKILL / MANUAL
        manual.parent.mkdir()
        manual.write_text("customer notes")
        before = installer.hashes(self.target)
        for preview in (True, False):
            with self.subTest(dry_run=preview):
                with self.assertRaisesRegex(ValueError, "modifications") as error:
                    installer.install(ROOT, self.target, update=True, dry_run=preview)
                self.assertEqual(installer.hashes(self.target), before)
                message = str(error.exception)
                self.assertIn("deleted: private-domain-ops/SKILL.md", message)
                self.assertIn(f"modified: {SKILL}/SKILL.md", message)
                self.assertIn(f"added: {SKILL}/{MANUAL}", message)
                self.assertNotIn("customer entry", message)
                self.assertNotIn("customer notes", message)


if __name__ == "__main__":
    unittest.main()
