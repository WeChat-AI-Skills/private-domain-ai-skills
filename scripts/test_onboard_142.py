"""Verify the installed handoff commands separately from language-model behaviour."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import install_skills


class Onboarding142Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.skills = Path(temp.name) / "host" / "skills"
        install_skills.install(install_skills.ROOT, cls.skills)
        cls.skill = cls.skills / "wechat-scrm-onboarding"
        cls.script = cls.skill / "scripts/onboarding.py"

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name)
        self.scope = ("--tenant", "T1", "--account", "A1")
        self.save = ("save", *self.scope, "--allow-save", "--goal", "周六茶具试用会文案")
        self.draft = dict(tenant_id="T1", account_id="A1", task_id="D1", content_version="v2",
                          customer_text="周六下午，\n来店里试试茶杯吧。", attachments=[])

    def cli(self, *args, expected=0, cwd=None):
        result = subprocess.run([sys.executable, "-B", self.script, *args], cwd=cwd or self.project,
                                text=True, capture_output=True, timeout=8)
        self.assertEqual(result.returncode, expected, result.stderr)
        if expected:
            self.assertEqual(result.stdout, "")
            self.assertNotIn("周六", result.stderr)
            return
        return json.loads(result.stdout)

    def test_installed_commands_and_rules_are_bundled(self):
        receipt = json.loads((self.skills / install_skills.RECEIPT).read_text())
        files = receipt["skills"][self.skill.name]
        for name in ("scripts/onboarding.py", "references/handoff.md"):
            self.assertEqual(files[name], hashlib.sha256((self.skill / name).read_bytes()).hexdigest())
        entry = (self.skill / "SKILL.md").read_text()
        for rule in ("第 00 节", "五项菜单", "写足天数", "不能读图", "撤销", "四项入口", "最小下一步"):
            self.assertIn(rule, entry)

    def test_i03_reload_missing_single_multiple_and_completed(self):
        self.assertEqual(self.cli("resume"), {"status": "missing"})
        self.assertFalse((self.project / "上岗进度").exists())
        self.cli(*self.save, "--id", "D1")
        self.assertEqual(self.cli("resume"), {"status": "confirm_scope"})
        one = self.cli("resume", *self.scope)
        self.assertEqual(one, dict(status="draft", task_id="D1", tenant_id="T1",
                                   account_id="A1", goal="周六茶具试用会文案"))
        self.cli(*self.save, "--id", "D2")
        multiple = self.cli("resume", *self.scope)
        self.assertEqual(multiple["status"], "choose")
        self.assertEqual([s["task_id"] for s in multiple["choices"]], ["D1", "D2"])
        self.assertEqual(self.cli("resume", *self.scope, "--id", "D1"), one)
        self.cli("done", *self.scope, "--id", "D1", "--allow-save")
        self.assertEqual(self.cli("resume", *self.scope)["task_id"], "D2")
        self.assertEqual(self.cli("resume", *self.scope, "--id", "D1"), {"status": "missing"})
        card = self.project / "上岗进度/D1.json"
        card.write_text(card.read_text().replace("周六", "周天"))
        self.cli("resume", *self.scope, expected=2)

    def test_i03_no_implicit_save_or_overwrite(self):
        self.cli("save", *self.scope, "--id", "D1", "--goal", "试写", expected=2)
        self.assertFalse((self.project / "上岗进度").exists())
        self.cli(*self.save, "--id", "../../D1", expected=2)
        self.cli(*self.save, "--id", "D1")
        self.cli(*self.save, "--id", "D1", expected=2)
        self.cli("done", *self.scope, "--id", "D1", expected=2)
        self.assertEqual(self.cli("resume", *self.scope)["status"], "draft")

    def test_i03_scope_mismatch_never_discloses_goal(self):
        self.cli(*self.save, "--id", "D1")
        for tenant, account in (("T1", "A2"), ("T2", "A1")):
            self.assertEqual(self.cli("resume", "--tenant", tenant, "--account", account),
                             {"status": "missing"})
        other = self.project / "other"
        shutil.copytree(self.project / "上岗进度", other / "上岗进度")
        self.cli("resume", *self.scope, cwd=other, expected=2)
        self.cli("done", "--tenant", "T1", "--account", "A2", "--id", "D1", "--allow-save", expected=2)

    def test_i03_foreign_symlink_or_corrupt_card_stops(self):
        folder = self.project / "上岗进度"
        folder.symlink_to(self.project, target_is_directory=True)
        self.cli(*self.save, "--id", "D1", expected=2)
        folder.unlink()
        self.cli(*self.save, "--id", "D1")
        path = folder / "D1.json"
        path.write_text(path.read_text().replace("draft_only", "execute"))
        self.cli("resume", *self.scope, expected=2)

    def payload(self, draft, approval, expected=0):
        (self.project / "draft.json").write_text(json.dumps(draft))
        (self.project / "approval.json").write_text(json.dumps(approval))
        options = ("--visual-review", "visual.json") if (self.project / "visual.json").exists() else ()
        return self.cli("payload", "draft.json", "approval.json", *options, expected=expected)

    def test_i06_different_host_metadata_same_audience_payload(self):
        path = self.project / "dish.png"
        shutil.copyfile(install_skills.ROOT / "docs/fixtures/scrm-v1.4.0/post2.png", path)
        image = {"path": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        self.draft.update(subject="蓝边小碟", purpose="回顾旧帖", attachments=[image],
                          customer_text="还记得这张蓝边小碟的旧帖吗？")
        review = {k: v for k, v in self.draft.items() if k != "attachments"}
        review.update(reviewer="synthetic", images=[dict(
            image, viewed=True, observed_subject="蓝边小碟", evidence="米色底上白色圆形小碟有蓝色外沿",
            purpose_match=True, visible_text="小铺 · 旧帖 02\n蓝边的小碟子。\n留给两块桂花糕。", text_match=True)])
        (self.project / "visual.json").write_text(json.dumps(review))
        approval = dict(self.draft, status="approved")
        for metadata in ({}, {"internal_notes": "自评 92 分", "owner_summary": "拟发送"}):
            self.assertEqual(self.payload(dict(self.draft, **metadata), approval),
                             {k: self.draft[k] for k in ("customer_text", "attachments")})
        path.write_bytes(b"changed")
        self.payload(self.draft, approval, expected=2)

    def test_i06_missing_or_changed_fields_and_revocation(self):
        approval = dict(self.draft, status="approved")
        for field in self.draft:
            with self.subTest(field=field):
                partial = self.draft.copy()
                del partial[field]
                self.payload(partial, approval, expected=2)
                self.payload(dict(self.draft, **{field: "other"}), approval, expected=2)
        self.payload(self.draft, dict(approval, status="revoked"), expected=2)
        self.cli("payload", "approval.json", "approval.json", expected=2)

    def test_i06_contamination_even_in_matching_files(self):
        for marker in ("内部说明", "自 评：88", "给这次交付打分", "工具日志", "老板摘要", "任务编号", "任务号 MSG42", "JEV 校验通过", "顾客编号", "task_id"):
            draft = dict(self.draft, customer_text="周六\n" + marker)
            self.payload(draft, dict(draft, status="approved"), expected=2)
        (self.project / "draft.json").write_text('{"customer_text":"x","customer_text":"y"}')
        self.cli("payload", "draft.json", "approval.json", expected=2)

    def test_i06_attachments_must_be_project_files(self):
        link = self.project / "link"
        link.symlink_to(self.script)
        for name in ("link", str(self.script), "../outside", ".agents/skills/private.md", "missing"):
            draft = dict(self.draft, attachments=[dict(path=name, sha256=hashlib.sha256(self.script.read_bytes()).hexdigest())])
            self.payload(draft, dict(draft, status="approved"), expected=2)


if __name__ == "__main__":
    unittest.main()
