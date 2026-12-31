"""Public entry tests use in-memory archives only. No network or user state."""
import hashlib
import http.client
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import urllib.error
import zipfile

import get_started as boot


def fixture(extra=(), version=boot.VERSION, count=16):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as package:
        data = {"name": "wechat-ai-skills", "version": version, "skills": [{}] * count}
        package.writestr(boot.NAME + "/manifest.json", json.dumps(data))
        package.writestr(boot.NAME + "/scripts/start.py", "# dummy")
        for path in extra:
            package.writestr(path, "")
    blob = stream.getvalue()
    summary = f"{hashlib.sha256(blob).hexdigest()}  {boot.NAME}.zip\n".encode()
    return summary, blob


class PublicEntry(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name)

    def test_guide_pins_script_and_package(self):
        src = Path(boot.__file__).resolve()
        root = src.parents[1]
        # The public bootstrap stays on the published bundle until a new release exists.
        meta = json.loads((root/"manifest.json").read_text(encoding="utf-8"))
        if meta["version"].endswith("-dev"):
            self.assertEqual(boot.VERSION, "1.4.3")
            self.assertEqual((meta["version"], len(meta["skills"])), ("1.5.0-dev", 17))
        else:
            self.assertEqual(meta["version"], boot.VERSION)
        text = (root/"docs/agent-start.md").read_text(encoding="utf-8")
        self.assertIn(hashlib.sha256(src.read_bytes()).hexdigest(), text)
        self.assertIn("/v" + boot.VERSION + "/scripts/get_started.py", text)

    def test_fixed_asset_hosts_only(self):
        boot.official(boot.URL + "SHA256SUMS.txt")
        for bad in ["http://github.com/x", "https://example.org", "https://github.com.example.org/a"]:
            with self.assertRaises(ValueError):
                boot.official(bad)

    def test_tampered_checksum_or_wrong_filename(self):
        sums, blob = fixture()
        for data, expected in [(blob + b"x", sums), (blob, sums.replace(b".zip", b"-other.zip")),
                               (blob, sums + sums)]:
            with self.assertRaises(ValueError):
                boot.unpack(self.path, data, expected)
        self.assertEqual(list(self.path.iterdir()), [])

    def test_wrong_release_or_ambiguous_path(self):
        for pair in [fixture(version="0.1"), fixture(count=17), fixture(["other/file"]),
                     fixture([boot.NAME + "/A", boot.NAME + "/a"]),
                     fixture([boot.NAME + "/../outside"]), fixture([boot.NAME + "/a\\b"])]:
            with tempfile.TemporaryDirectory() as home, self.assertRaises(ValueError):
                boot.unpack(Path(home), pair[1], pair[0])

    def test_failure_reports_stage_without_url(self):
        for error in [http.client.IncompleteRead(b""), urllib.error.URLError("private detail")]:
            with patch.object(boot, "fetch", side_effect=error), patch.object(boot.subprocess, "run") as run:
                data, code = boot.bootstrap(self.path, "start")
            self.assertEqual((code, data["stage"]), (2, "checksum_download"))
            self.assertNotIn("private detail", json.dumps(data))
            run.assert_not_called()

    def test_project_forwarded_and_staging_removed(self):
        response = subprocess.CompletedProcess([], 0, '{"status":"verified","next_action":"stop"}')
        with patch.object(boot, "fetch", side_effect=fixture()), patch.object(boot.subprocess, "run",
                                                                           return_value=response) as run:
            result, code = boot.bootstrap(self.path, "install")
        self.assertEqual(code, 0)
        self.assertEqual(result["next_action"], "stop")
        self.assertEqual(run.call_args.args[0][-4:], ["--project", str(self.path), "--intent", "install"])
        self.assertFalse(run.call_args.kwargs["cwd"].exists())
