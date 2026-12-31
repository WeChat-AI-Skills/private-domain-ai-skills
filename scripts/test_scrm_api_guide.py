"""Run the installed skill against invented warehouse documentation only."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import install_skills

SKILL = "wechat-scrm-api"


class Guide(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sandbox = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.sandbox.cleanup)
        cls.home = Path(cls.sandbox.name)
        target = cls.home / "installed"
        install_skills.install(install_skills.ROOT, target)
        cls.script = target / SKILL / "scripts/api_guide.py"
        cls.example = (target / SKILL / "references/format.md").read_text(encoding="utf-8").split(
            "````markdown\n")[1].split("````")[0]

    def setUp(self):
        self.case = tempfile.TemporaryDirectory(dir=self.home)
        self.addCleanup(self.case.cleanup)
        self.folder = Path(self.case.name)
        self.doc = self.folder / "source.md"
        self.saved = self.folder / ".local/share/wechat-scrm-api"

    def call(self, *args, src=None, data="", fail=False):
        self.doc.write_text(self.example if src is None else src, encoding="utf-8")
        result = subprocess.run([sys.executable, str(self.script), str(self.doc), *args],
                                input=data, capture_output=True, text=True, cwd=self.folder,
                                env=dict(os.environ, HOME=str(self.folder), USERPROFILE=str(self.folder)))
        self.assertEqual(result.returncode, 2 if fail else 0, result.stderr)
        self.assertNotIn("canary-example", result.stdout + result.stderr)
        return json.loads(result.stderr if fail else result.stdout)

    def test_installed_connection_checklist_and_diagnostics(self):
        refs = self.script.parents[1] / "references"
        guide = (refs / "connect-and-readonly-check.md").read_text(encoding="utf-8")
        for topic in ("Codex 客户侧准备", "联网许可", "shell_environment_policy", "WECHAT_SCRM_API_TOKEN",
                      "runtime/scrm-api/", "--output-dir", "直连", "Python 3.10", "tzdata", "Asia/Taipei",
                      "unfilled", "scope_filtered", ".gitignore", "dns_failed", "allow_http", "Asia/Shanghai"):
            self.assertIn(topic, guide)
        diagnostics = (refs / "read-operations.md").read_text(encoding="utf-8")
        for field in ("network_performed", "responses_received", "http_status", "failure_kind", "local_blocked",
                      "tls_failed", "unreachable", "invalid_response", "unexpected_shape", "error_path",
                      "completed_count", "--min-interval-ms", "SIGINT", "SIGTERM", "99.8", "PRIVATE_RESULT",
                      "dns_failed", "interrupted"):
            self.assertIn(field, diagnostics)

    def test_installed_network_limits(self):
        limits = (self.script.parents[1] / "references/gaps-and-limits.md").read_text(encoding="utf-8")
        checklist = limits.split("## 现场检查前要确认的条件", 1)[1]
        for item in ("直连", "不支持代理", "自定义证书", "客户端证书"):
            self.assertIn(item, checklist)

    def test_package_and_query(self):
        self.assertEqual(self.call("build")["count"], 1)
        self.assertFalse(self.saved.exists())
        self.assertEqual(self.call("find", "库存")[0]["id"], "1")
        self.assertEqual(self.call("find", "warehouse")[0]["line"], 1)
        schema = self.call("show", "1")
        self.assertEqual((schema["method"], schema["path"]), ("POST", "/demo/availability"))
        self.assertEqual(schema["mode"], "query_candidate")
        result = self.call("check", "1", "--reviewed-query", data='{"warehouse":"canary-example"}')
        self.assertTrue(result["checked"])

    def test_local_snapshot_omits_examples_and_notes(self):
        src = self.example.replace("仓库代号", "canary-example").replace("8}", '"canary-example"}')
        snapshot = self.saved / self.call("build", "--save", src=src)["saved_index"]
        self.assertNotIn("canary-example", snapshot.read_text())
        if os.name == "posix":
            self.assertEqual(snapshot.stat().st_mode & 0o077, 0)
        self.call("build", "--save", src=src)
        snapshot.write_text("modified")
        self.call("build", "--save", src=src, fail=True)
        self.assertEqual(snapshot.read_text(), "modified")

    def test_reject_snapshot_inside_repository(self):
        (self.folder / ".git").mkdir()
        self.call("build", "--save", fail=True)
        self.assertFalse(self.saved.exists())

    def test_fences_and_conflicts(self):
        trap = self.example + "\n~~~text\n# other\n## 请求地址\n/demo/ignored\n~~~\n"
        self.assertEqual(self.call("build", src=trap)["count"], 1)
        self.assertEqual(len(self.call("build", src=trap.replace("8}", "8,}"))["invalid_json_lines"]), 1)
        for src in (trap + "```", self.example*2, self.example.replace("POST /", "https://"),
                    self.example.replace("include_empty", "warehouse"), self.example.replace("返回参数", "未知")):
            self.call("build", src=src, fail=True)

    def test_unsafe_or_unclear_operation(self):
        for src in (self.example.replace("返回指定", "读取会触发同步，返回指定"),
                    self.example.replace("仓库代号", "查无结果时自动派发"),
                    self.example.replace("查询可用库存", "库存管理"), self.example.replace("POST", "DELETE")):
            self.call("check", "1", "--reviewed-query", src=src, data='{"warehouse":"demo"}', fail=True)
        self.call("check", "1", data='{"warehouse":"demo"}', fail=True)

    def test_reject_ambiguous_json_and_types(self):
        for value in ('{}', '[]', '{"warehouse":true}', '{"warehouse":"x","include_empty":1}',
                      '{"warehouse":"x","warehouse":"y"}', '{"canary-example":0}', '{"warehouse":" "}',
                      '{"warehouse":NaN}', '{"warehouse":1e999}', 'malformed'):
            self.call("check", "1", "--reviewed-query", data=value, fail=True)
        src = self.example.replace("warehouse | string", "page | int")
        for value in ('{"page":true}', '{"page":0}'):
            self.call("check", "1", "--reviewed-query", src=src, data=value, fail=True)
