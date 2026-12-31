"""Customer entry tests. No network, real host profile, model or SCRM."""
import errno
import json
from pathlib import Path
import shlex
import sys
import tempfile
import unittest
from unittest.mock import patch

import install_skills
import start


class StartTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name).resolve() / "Ada's 客户项目"
        self.project.mkdir()
        self.target = self.project / start.SKILLS
        self.version, self.skills = install_skills.package(start.ROOT)
        self.rows = [dict(name=name, enabled=True, path=str(self.target / name / "SKILL.md"))
                     for name in self.skills]
        host = patch.object(start.verify_install, "list_enabled", side_effect=self.discovery)
        self.host = host.start()
        self.addCleanup(host.stop)

    def discovery(self, project):
        self.assertEqual(project, self.project)
        return self.rows if (self.target / install_skills.RECEIPT).exists() else []

    def test_first_start_and_install_only_repeat_without_writes(self):
        first = start.start(self.project, "start")
        self.assertEqual(first["status"], "verified")
        self.assertTrue(first["installed"])
        self.assertFalse(first["unchanged"])
        self.assertEqual(first["next_action"], "onboard")
        self.assertEqual(first["version"], self.version)
        self.assertEqual(first["verified_count"], 17)
        self.assertIn("wechat-scrm-api", first["enabled_paths"])
        self.assertEqual(first["enabled_paths"], {r["name"]: r["path"] for r in self.rows})
        self.assertEqual(Path(first["manual"]).read_bytes(), (start.ROOT / start.SKILLS / start.MANUAL).read_bytes())
        self.assertEqual({f.name for f in self.project.iterdir()}, {".agents"})
        with patch.object(Path, "mkdir", side_effect=AssertionError("unexpected write")), \
                patch.object(Path, "write_text", side_effect=AssertionError("unexpected write")):
            repeat = start.start(self.project)
        self.assertEqual(repeat["status"], "verified")
        self.assertTrue(repeat["unchanged"])
        self.assertEqual(repeat["next_action"], "stop")
        self.assertIn(f"{len(self.skills)} 项技能", repeat["message"])
        self.assertEqual(repeat["model"], "not_checked")
        self.assertEqual(repeat["live_access"], "not_checked")

    def test_write_denied_never_escalates_or_installs_elsewhere(self):
        for code in (errno.EACCES, errno.EPERM, errno.EROFS):
            for intent in ("start", "install"):
                with self.subTest(code=code, intent=intent), \
                        patch.object(Path, "mkdir", side_effect=OSError(code, "write denied")) as attempt:
                    info = start.start(self.project, intent)
                    self.assertEqual(info["status"], "permission_required")
                    self.assertFalse(info["installed"])
                    self.assertEqual(info["verified_count"], 0)
                    self.assertEqual(attempt.call_count, 1)
                    self.assertEqual(list(self.project.iterdir()), [])
                    self.assertEqual(info["portable"], intent == "start")
                    if intent == "start":
                        self.assertEqual(Path(info["entry"]), start.ROOT / start.SKILLS / start.ENTRY)
                        self.assertEqual(Path(info["manual"]), start.ROOT / start.SKILLS / start.MANUAL)
                    else:
                        self.assertIsNone(info["manual"])
                    if sys.platform != "win32":
                        self.assertEqual(shlex.split(info["approval_command"]), [
                            sys.executable, "-E", "-s", "-B", "-X", "utf8", str(start.ROOT / "scripts/start.py"),
                            "--project", str(self.project), "--intent", intent])
        self.assertEqual(start.start(self.project)["status"], "verified")

    def test_host_missing_or_stale_does_not_claim_ready(self):
        self.host.side_effect = FileNotFoundError("codex")
        info = start.start(self.project, "start")
        self.assertEqual(info["status"], "host_unverified")
        self.assertFalse(info["installed"])
        self.assertTrue(info["portable"])
        self.assertFalse(self.target.exists())
        self.host.side_effect = [[], []]
        stale = start.start(self.project, "start")
        self.assertEqual(stale["next_action"], "reload_host")
        self.assertEqual(stale["verified_count"], 0)
        self.assertTrue(stale["installed"])
        self.assertTrue(stale["portable"])
        self.host.side_effect = self.discovery
        self.assertTrue(start.start(self.project)["unchanged"])

    def test_conflicting_host_path_before_or_after_install(self):
        other = dict(self.rows[0], path=str(self.project / "foreign/SKILL.md"))
        self.host.side_effect = [[other]]
        preflight = start.start(self.project)
        self.assertEqual(preflight["status"], "blocked")
        self.assertIn(other["name"], preflight["error"])
        self.assertIn(other["path"], preflight["error"])
        self.assertFalse(self.target.exists())
        self.host.side_effect = [[], self.rows + [other]]
        result = start.start(self.project)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["verified_count"], len(self.skills) - 1)
        self.assertIn(other["name"], result["missing_or_conflicting"])
        self.assertNotIn("approval_command", result)

    def test_conflicts_list_each_enabled_path_without_overwriting(self):
        rows = []
        for origin, index in (("global", 0), ("second copy", 0), ("global", 1)):
            path = self.project.parent / origin / self.rows[index]["name"] / "SKILL.md"
            path.parent.mkdir(parents=True)
            path.write_text("unchanged")
            rows.append(dict(self.rows[index], path=str(path)))
        disabled = dict(self.rows[2], enabled=False)
        unrelated = dict(self.rows[3], name="unrelated")
        self.host.side_effect = [[*rows, rows[0], disabled, unrelated]]
        info = start.start(self.project, "start")
        self.assertEqual(info["status"], "blocked")
        self.assertFalse(info["installed"])
        self.assertEqual(list(self.project.iterdir()), [])
        for row in rows:
            self.assertIn(row["name"], info["error"])
            self.assertEqual(info["error"].count(row["path"]), 1)
            self.assertEqual(Path(row["path"]).read_text(), "unchanged")
        for row in (disabled, unrelated):
            self.assertNotIn(row["path"], info["error"])

    def test_conflicts_stay_blocked_when_host_path_is_missing_or_invalid(self):
        for value in ({}, {"path": None}, {"path": " "}, {"path": {"bad": 1}},
                      {"path": "bad\npath"}):
            with self.subTest(value=value):
                row = dict(name=self.rows[0]["name"], enabled=True, **value)
                self.host.side_effect = [[row]]
                info = start.start(self.project)
                self.assertEqual(info["status"], "blocked")
                self.assertIn(row["name"], info["error"])
                self.assertIn("path unavailable", info["error"])
                self.assertFalse(info["installed"])
                self.assertEqual(list(self.project.iterdir()), [])

    def test_version_and_local_edits_never_auto_update(self):
        self.assertEqual(start.start(self.project)["status"], "verified")
        receipt = self.target / install_skills.RECEIPT
        old = json.loads(receipt.read_text())
        old.update(version="1.0.0")
        receipt.write_text(json.dumps(old))
        result = start.start(self.project, "start")
        self.assertEqual(result["status"], "blocked")
        self.assertIn("version", result["error"])
        self.assertEqual(json.loads(receipt.read_text()), old)
        (self.target / start.ENTRY).write_text("local change")
        modified = start.start(self.project)
        self.assertEqual(modified["status"], "blocked")
        self.assertIn(str(start.ENTRY), modified["error"])
        self.assertNotIn("local change", str(modified))
        self.assertEqual((self.target / start.ENTRY).read_text(), "local change")

    def test_invalid_project_lock_and_symlinks_are_preserved(self):
        for bad in (start.ROOT, start.ROOT / "scripts", Path("."), self.project / "..",
                    Path.home(), self.project / "missing"):
            with self.subTest(bad=str(bad)):
                self.assertEqual(start.start(bad)["status"], "blocked")
        other = self.project.parent / "other"
        other.mkdir()
        for link in (self.project.parent / "alias", self.target.parent, self.target):
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(other, target_is_directory=True)
            path = link if link.name == "alias" else self.project
            self.assertEqual(start.start(path)["status"], "blocked")
            self.assertTrue(link.is_symlink())
            self.assertEqual(list(other.iterdir()), [])
            link.unlink()
        self.target.mkdir()
        lock = self.target / install_skills.LOCK
        lock.mkdir()
        self.assertEqual(start.start(self.project)["status"], "blocked")
        self.assertTrue(lock.is_dir())
        self.host.assert_not_called()


if __name__ == "__main__":
    unittest.main()
