"""Test installed visual-review bindings. Semantic observations here are fixtures."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import install_skills


class VisualReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        skills = Path(temp.name) / "skills"
        install_skills.install(install_skills.ROOT, skills)
        onboarding = skills / "wechat-scrm-onboarding"
        cls.script = onboarding / "scripts/onboarding.py"
        cls.guide = onboarding / "references/visual-review.md"

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name)
        context = dict(tenant_id="T1", account_id="W1", task_id="D1", content_version="v2",
                       subject="小铺旧帖", purpose="回顾旧帖", customer_text="小铺旧帖两则。\n白碗和蓝边碟。")
        self.draft = dict(context, attachments=[], memo="内部说明")
        self.review = dict(context, reviewer="fixture", images=[])
        for i, (label, detail) in enumerate([
            ("白碗。\n盛一勺红豆汤，刚好。", "米色底上白色圆形，外沿无色"),
            ("蓝边的小碟子。\n留给两块桂花糕。", "米色底上白色圆形，有一圈蓝边")
        ], 1):
            path = self.project / f"photo{i}.png"
            shutil.copyfile(install_skills.ROOT / f"docs/fixtures/scrm-v1.4.0/post{i}.png", path)
            item = dict(path=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
            self.draft["attachments"].append(item)
            self.review["images"].append(dict(
                item, viewed=True, observed_subject=context["subject"], evidence=detail,
                purpose_match=True, visible_text=f"小铺 · 旧帖 0{i}\n{label}", text_match=True))
        self.approved = dict(context, attachments=deepcopy(self.draft["attachments"]), status="approved")

    def run_case(self, *, ok=False, review_path="visual.json"):
        for name, record in (("draft", self.draft), ("approved", self.approved), ("visual", self.review)):
            (self.project / (name + ".json")).write_text(json.dumps(record))
        args = ["--visual-review", review_path] if review_path else []
        result = subprocess.run([sys.executable, "-B", self.script, "payload", "draft.json", "approved.json", *args],
                                cwd=self.project, capture_output=True, text=True, timeout=8)
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), {k: self.draft[k] for k in ("customer_text", "attachments")})
        else:
            self.assertEqual(result.returncode, 2, result.stdout)
            self.assertEqual(result.stdout, "")
            self.assertNotIn("Traceback", result.stderr)
            self.assertNotIn("小铺", result.stderr)
        return result.stderr

    def test_I06_reviewed_preview_without_reviewer_or_notes_in_output(self):
        self.assertIn("--visual-review", self.guide.read_text())
        self.run_case(ok=True)

    def test_I06_missing_or_non_independent_review(self):
        (self.project / "alias").symlink_to("visual.json")
        for path in (None, "draft.json", "approved.json", "missing", "alias"):
            with self.subTest(path=path):
                self.run_case(review_path=path)
        self.review.update(reviewer="待核")
        self.run_case()
        self.review.update(reviewer="fixture", status="revoked")
        self.run_case()

    def test_I06_original_bowl_tea_mismatch_even_when_all_hashes_match(self):
        for row in (self.draft, self.approved, self.review):
            row.update(subject="茶具", purpose="到店看茶具", customer_text="周六来店里看看茶具吧。")
            (row["images"] if row is self.review else row["attachments"]).pop()
        self.review["images"][0].update(observed_subject="白碗", text_match=False, purpose_match=False)
        self.assertIn("subject mismatch", self.run_case())

    def test_I06_cannot_reuse_review_after_context_change(self):
        for name in ("tenant_id", "account_id", "task_id", "content_version", "customer_text", "subject", "purpose"):
            with self.subTest(field=name):
                previous = self.review[name]
                self.review[name] = previous + "X"
                self.run_case()
                self.review[name] = previous
        for name in ("subject", "purpose"):
            previous = self.approved.pop(name)
            self.run_case()
            self.approved[name] = previous

    def test_I06_unread_ambiguous_conflicting_or_generic(self):
        image = self.review["images"][1]
        for k, value in [
            ("viewed", False), ("viewed", 1), ("purpose_match", "true"), ("purpose_match", False),
            ("text_match", False), ("visible_text", "看不清"), ("visible_text", "内部 备忘：自 评"),
            ("observed_subject", "不确定"), ("evidence", "   "), ("evidence", "图文完全匹配"),
            ("evidence", image["path"]), ("evidence", image["sha256"]), ("evidence", self.draft["customer_text"])
        ]:
            with self.subTest(field=k, value=value):
                self.review["images"][1] = dict(image, **{k: value})
                self.assertIn("image 2:", self.run_case())
        self.review["images"][1] = dict(image, visible_text="周六 18:00 停售", text_match=False)
        self.assertIn("visible text conflicts", self.run_case())

    def test_I06_image_quantity_order_path_and_digest(self):
        first, second = self.review["images"]
        for items in ([first], [second, first], [first, first], [first, second, first],
                      [first, dict(second, path="other.png")], [dict(first, sha256="0"*64), second]):
            self.review["images"] = items
            self.run_case()
        self.review["images"] = [first, second]
        (self.project / second["path"]).write_bytes(b"changed")
        self.assertIn("changed attachment", self.run_case())


if __name__ == "__main__":
    unittest.main()
