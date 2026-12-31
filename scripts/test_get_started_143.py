"""Public entry tests use in-memory archives only. No network or user state."""
import hashlib
import http.client
import io
import json
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import urllib.error
import zipfile

import get_started as boot


def fixture(extra=(), version=boot.VERSION, count=17, *, omit=(), edit=None):
    resources = {"wechat-scrm-api": ["scripts/scrm_api.py", "scripts/api_guide.py", "scripts/transport.py"],
                 "wechat-scrm-onboarding": ["references/scrm-onboarding-manual.md"]}
    names = sorted(boot.SKILLS)[:count]
    names.extend(f"unexpected-{n}" for n in range(len(names), count))
    rows = [dict(name=name, path=".agents/skills/" + name, resources=resources.get(name, []))
            for name in names]
    files = {"scripts/get_started.py": Path(boot.__file__).read_bytes(),
             "scripts/start.py": "# dummy", "scripts/install_skills.py": "# dummy",
             "scripts/verify_install.py": "# dummy"}
    for row in rows:
        for item in ["SKILL.md", *row["resources"]]:
            files[row["path"] + "/" + item] = "synthetic"
    data = {"name": "wechat-ai-skills", "version": version, "skills": rows}
    if edit:
        edit(data, files)
    files["manifest.json"] = json.dumps(data)
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as package:
        for path, body in files.items():
            if path not in omit:
                package.writestr(boot.NAME + "/" + path, body)
        for path in extra:
            package.writestr(path, "")
    blob = stream.getvalue()
    summary = f"{hashlib.sha256(blob).hexdigest()}  {boot.NAME}.zip\n".encode()
    return summary, blob


def verified(project):
    target = project.resolve() / ".agents/skills"
    paths = {name: str(target / name / "SKILL.md") for name in boot.SKILLS}
    return dict(status="verified", next_action="stop", version=boot.VERSION, installed=True,
                verified_count=17, enabled_paths=paths, target=str(target),
                entry=paths["wechat-scrm-onboarding"], manual=str(target / boot.MANUAL))


class PublicEntry(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name)

    def test_guide_pins_script_and_package(self):
        src = Path(boot.__file__).resolve()
        root = src.parents[1]
        meta = json.loads((root/"manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(boot.VERSION, "1.5.2")
        self.assertEqual(boot.NAME, "private-domain-ai-skills-v1.5.2")
        self.assertEqual(boot.URL, "https://github.com/WeChat-AI-Skills/private-domain-ai-skills/releases/download/v1.5.2/")
        self.assertEqual((meta["version"], len(meta["skills"])), (boot.VERSION, 17))
        self.assertEqual({row["name"] for row in meta["skills"]}, boot.SKILLS)
        self.assertIn("wechat-scrm-api", boot.SKILLS)
        text = (root/"docs/agent-start.md").read_text(encoding="utf-8")
        self.assertIn(hashlib.sha256(src.read_bytes()).hexdigest(), text)
        guide = (root / "docs/quickstart.md").read_text(encoding="utf-8")
        self.assertIn(f"从 v1.5.1 升级至 v{boot.VERSION}", guide)
        self.assertIn(f"/releases/tag/v{boot.VERSION}", guide)
        self.assertIn(f'git clone --branch v{boot.VERSION} --single-branch', guide)
        self.assertIn(f'name = "{boot.NAME}.zip"', guide)
        self.assertIn("https://raw.githubusercontent.com/WeChat-AI-Skills/private-domain-ai-skills/v"
                      + boot.VERSION + "/scripts/get_started.py", text)

    def test_offline_archive_from_current_manifest(self):
        root = Path(boot.__file__).resolve().parents[1]
        files = ["manifest.json", "scripts/get_started.py", "scripts/start.py",
                 "scripts/install_skills.py", "scripts/verify_install.py"]
        for skill in json.loads((root / "manifest.json").read_text(encoding="utf-8"))["skills"]:
            files.extend(skill["path"] + "/" + item for item in ["SKILL.md", *skill["resources"]])
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            for path in files:
                archive.write(root / path, boot.NAME + "/" + path)
        blob = stream.getvalue()
        sums = f"{hashlib.sha256(blob).hexdigest()}  {boot.NAME}.zip\n".encode()
        extracted = boot.unpack(self.path, blob, sums)
        self.assertEqual(extracted, self.path / boot.NAME)
        for path in files:
            self.assertEqual((extracted / path).read_bytes(), (root / path).read_bytes(), path)

    def test_fixed_asset_hosts_only(self):
        boot.official(boot.URL + "SHA256SUMS.txt")
        for bad in ["http://github.com/x", "https://example.org", "https://github.com.example.org/a"]:
            with self.assertRaises(ValueError):
                boot.official(bad)

    def test_release_urls_and_start_intent_with_offline_transport(self):
        sums, archive = fixture()
        root = "https://github.com/WeChat-AI-Skills/private-domain-ai-skills/releases/download/v1.5.2/"
        payloads = {root + "SHA256SUMS.txt": sums, root + "private-domain-ai-skills-v1.5.2.zip": archive}
        requests = []

        def offline(url, timeout):
            requests.append(url)
            response = io.BytesIO(payloads[url])
            response.url = url
            return response

        receipt = dict(verified(self.path), next_action="onboard")
        response = subprocess.CompletedProcess([], 0, json.dumps(receipt))
        with patch.object(boot.urllib.request, "build_opener", return_value=SimpleNamespace(open=offline)), \
                patch.object(boot.subprocess, "run", return_value=response) as run:
            result, code = boot.bootstrap(self.path, "start")
        self.assertEqual(requests, list(payloads))
        self.assertEqual((code, result["next_action"]), (0, "onboard"))
        self.assertEqual(run.call_args.args[0][-4:], ["--project", str(self.path), "--intent", "start"])
        self.assertNotIn("--update", run.call_args.args[0])

    def test_tampered_checksum_or_wrong_filename(self):
        sums, blob = fixture()
        for data, expected in [(blob + b"x", sums), (blob, sums.replace(b".zip", b"-other.zip")),
                               (blob, sums + sums)]:
            with self.assertRaises(ValueError):
                boot.unpack(self.path, data, expected)
        self.assertEqual(list(self.path.iterdir()), [])

    def test_wrong_release_or_ambiguous_path(self):
        for pair in [fixture(version="0.1"), fixture(version="1.4.3"), fixture(version="1.5.1"),
                     fixture(count=16), fixture(count=18),
                     fixture(["other/file"]),
                     fixture([boot.NAME + "/A", boot.NAME + "/a"]),
                     fixture([boot.NAME + "/../outside"]), fixture([boot.NAME + "/a\\b"])]:
            with tempfile.TemporaryDirectory() as home, self.assertRaises(ValueError):
                boot.unpack(Path(home), pair[1], pair[0])

    def test_mismatched_inventory_never_starts_installer(self):
        def duplicate_skill(data, files):
            data["skills"][0] = data["skills"][1]

        def remove_script(path):
            def remove(data, files):
                row = next(row for row in data["skills"] if row["name"] == "wechat-scrm-api")
                row["resources"].remove(path)
                del files[row["path"] + "/" + path]
            return remove

        for sums, blob in [
                fixture(omit=["scripts/start.py"]),
                fixture(omit=[".agents/skills/wechat-scrm-api/scripts/api_guide.py"]),
                fixture(omit=[".agents/skills/wechat-scrm-api/SKILL.md"]),
                fixture(omit=[".agents/skills/" + boot.MANUAL]),
                fixture([boot.NAME + "/.agents/skills/wechat-scrm-api/extra.json"]),
                fixture(edit=remove_script("scripts/scrm_api.py")),
                fixture(edit=remove_script("scripts/transport.py")),
                fixture(edit=lambda data, files: files.update({"scripts/get_started.py": "# other"})),
                fixture(edit=lambda data, files: data["skills"][0].update(path="elsewhere")),
                fixture(edit=duplicate_skill),
        ]:
            with patch.object(boot, "fetch", side_effect=(sums, blob)), patch.object(boot.subprocess, "run") as run:
                data, code = boot.bootstrap(self.path, "install")
            self.assertEqual((code, data["stage"]), (2, "verify_and_extract"))
            run.assert_not_called()

    def test_failure_reports_stage_without_url(self):
        for error in [http.client.IncompleteRead(b""), urllib.error.URLError("private detail")]:
            with patch.object(boot, "fetch", side_effect=error), patch.object(boot.subprocess, "run") as run:
                data, code = boot.bootstrap(self.path, "start")
            self.assertEqual((code, data["stage"]), (2, "checksum_download"))
            self.assertNotIn("private detail", json.dumps(data))
            run.assert_not_called()

    def test_project_forwarded_and_staging_removed(self):
        response = subprocess.CompletedProcess([], 0, json.dumps(verified(self.path)))
        sums, blob = fixture()
        with patch.object(boot, "fetch", side_effect=(sums, blob)) as get, \
                patch.object(boot.subprocess, "run", return_value=response) as run:
            result, code = boot.bootstrap(self.path, "install")
        self.assertEqual([c.args for c in get.call_args_list],
                         [("SHA256SUMS.txt", 1024), (boot.NAME + ".zip", boot.MAX_BYTES)])
        self.assertEqual(code, 0)
        self.assertEqual(result["next_action"], "stop")
        self.assertEqual(result["distribution"], {"version": "1.5.2", "sha256": hashlib.sha256(blob).hexdigest(),
                                                  "url": boot.URL + boot.NAME + ".zip"})
        self.assertEqual(run.call_args.args[0][-4:], ["--project", str(self.path), "--intent", "install"])
        self.assertFalse(run.call_args.kwargs["cwd"].exists())

    def test_success_requires_this_project_and_complete_release(self):
        correct = verified(self.path)
        wrong = dict(correct["enabled_paths"], **{"wechat-scrm-api": "another-project/SKILL.md"})
        for override in (dict(version="1.4.3"), dict(installed=False), dict(verified_count=16),
                         dict(enabled_paths=wrong), dict(next_action="onboard"), dict(target="another-project")):
            response = subprocess.CompletedProcess([], 0, json.dumps({**correct, **override}))
            with patch.object(boot, "fetch", side_effect=fixture()), \
                    patch.object(boot.subprocess, "run", return_value=response):
                result, code = boot.bootstrap(self.path, "install")
            self.assertEqual((code, result["stage"]), (2, "install_and_verify"))
