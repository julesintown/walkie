"""selfupdate.py: Installation ohne Git aktualisiert sich von GitHub (ohne Netz getestet)."""
import os as _os, sys as _sys  # noqa: E401 – zuerst: nie in die echten Walkie-Ordner
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import selfupdate  # noqa: E402

OLD, NEW = "a" * 40, "b" * 40


def archive(files, sha=NEW):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in files.items():
            z.writestr(f"walkie-{sha}/{name}", text)
    return buf.getvalue()


class SelfUpdateTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp()) / "app"
        self.root.mkdir()
        for name, text in {"walkie.py": "alt", "weg.py": "alt", "requirements.txt": "PyQt6",
                           "bin/walkie.cmd": "@echo off"}.items():
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_text(text)
        (self.root / "eigene-notiz.txt").write_text("vom Nutzer")
        (self.root / selfupdate.UPDATE_FILE).write_text(json.dumps(
            {"repo": "x/walkie", "branch": "main", "sha": OLD,
             "files": ["walkie.py", "weg.py", "requirements.txt", "bin/walkie.cmd"]}))

    def fake_get(self, files, commits=(NEW, OLD), ci=None):
        """GitHub ohne Netz: commits neuester zuerst, ci {sha: [(status, conclusion), …]}
        (Standard: alles grün)."""
        ci = ci or {}
        self.downloaded = []

        def get(url, timeout, accept=None):
            if "/check-runs" in url:
                sha = url.split("/commits/")[1].split("/")[0]
                runs = ci.get(sha, [("completed", "success")])
                return json.dumps({"check_runs": [{"status": a, "conclusion": b} for a, b in runs]}).encode()
            if "api.github.com" in url:
                self.assertIn("/repos/x/walkie/commits?sha=main", url)
                return json.dumps([{"sha": c} for c in commits]).encode()
            sha = url.rsplit("/", 1)[1]
            self.assertIn(f"codeload.github.com/x/walkie/zip/{sha}", url)
            self.downloaded.append(sha)
            return archive(files, sha)
        return patch.object(selfupdate, "_get", get)

    def test_git_checkout_is_never_touched(self):
        (self.root / selfupdate.UPDATE_FILE).unlink()
        with patch.object(selfupdate, "_get", side_effect=AssertionError("kein Netz")):
            self.assertIsNone(selfupdate.update(self.root, log=lambda m: None))

    def test_update_replaces_files_and_removes_only_old_ones(self):
        new = {"walkie.py": "neu", "requirements.txt": "PyQt6", "bin/walkie.cmd": "@echo off",
               "selfupdate.py": "x"}
        with self.fake_get(new):
            res = selfupdate.update(self.root, log=lambda m: None)
        self.assertEqual(res, {"sha": NEW, "packages": False})
        self.assertEqual((self.root / "walkie.py").read_text(), "neu")
        self.assertFalse((self.root / "weg.py").exists())
        self.assertEqual((self.root / "eigene-notiz.txt").read_text(), "vom Nutzer")
        state = selfupdate.info(self.root)
        self.assertEqual(state["sha"], NEW)
        self.assertIn("selfupdate.py", state["files"])
        self.assertEqual(list(self.root.parent.glob(".walkie-update-*")), [])   # nichts liegen gelassen

    def test_changed_requirements_ask_for_packages(self):
        new = {"walkie.py": "alt", "requirements.txt": "PyQt6\nneu-paket"}
        with self.fake_get(new):
            self.assertTrue(selfupdate.update(self.root, log=lambda m: None)["packages"])

    def test_current_version_downloads_nothing(self):
        state = json.loads((self.root / selfupdate.UPDATE_FILE).read_text())
        state["sha"] = NEW
        (self.root / selfupdate.UPDATE_FILE).write_text(json.dumps(state))
        with self.fake_get({}):
            self.assertIsNone(selfupdate.update(self.root, log=lambda m: None))

    def test_offline_keeps_installation(self):
        logs = []
        with patch.object(selfupdate, "_get", side_effect=OSError("offline")):
            self.assertIsNone(selfupdate.update(self.root, log=logs.append))
        self.assertEqual((self.root / "walkie.py").read_text(), "alt")
        self.assertIn("offline", logs[0])

    def test_broken_archive_keeps_installation(self):
        with self.fake_get({"README.md": "kein walkie.py"}):
            self.assertIsNone(selfupdate.update(self.root, log=lambda m: None))
        self.assertEqual((self.root / "walkie.py").read_text(), "alt")

    def test_only_commits_with_green_ci_are_installed(self):
        newest, middle = "c" * 40, "d" * 40
        new = {"walkie.py": "neu", "requirements.txt": "PyQt6"}
        ci = {newest: [("in_progress", None)], middle: [("completed", "success"), ("completed", "skipped")]}
        with self.fake_get(new, commits=(newest, middle, OLD), ci=ci):
            res = selfupdate.update(self.root, log=lambda m: None)
        self.assertEqual(res["sha"], middle, "läuft noch: den letzten grünen nehmen")
        self.assertEqual(self.downloaded, [middle])

    def test_red_or_missing_ci_installs_nothing(self):
        for runs in ([("completed", "failure")], [], [("completed", "success"), ("completed", "cancelled")]):
            with self.fake_get({"walkie.py": "neu"}, commits=(NEW, OLD), ci={NEW: runs}):
                self.assertIsNone(selfupdate.update(self.root, log=lambda m: None), runs)
            self.assertEqual((self.root / "walkie.py").read_text(), "alt")

    def test_never_goes_back_behind_the_installed_commit(self):
        older = "e" * 40
        with self.fake_get({"walkie.py": "uralt"}, commits=(NEW, OLD, older),
                           ci={NEW: [("completed", "failure")]}):
            self.assertIsNone(selfupdate.update(self.root, log=lambda m: None))

    def test_failed_start_rolls_back_and_skips_that_commit(self):
        new = {"walkie.py": "kaputt", "requirements.txt": "PyQt6", "bin/walkie.cmd": "@echo off",
               "neu.py": "x"}
        with self.fake_get(new):
            selfupdate.update(self.root, log=lambda m: None)
        self.assertEqual((self.root / "walkie.py").read_text(), "kaputt")
        backup = self.root / selfupdate.BACKUP_DIR
        self.assertTrue((backup / "weg.py").is_file(), "Gelöschtes ist gesichert")
        self.assertTrue((backup / "selfupdate.py").is_file() or not (self.root / "selfupdate.py").exists())
        calls = []

        def run(cmd, **kw):
            calls.append(cmd[-1])
            return __import__("subprocess").CompletedProcess(cmd, 0 if cmd[-1] == "stop" else 1, b"", b"")
        with patch.object(selfupdate.subprocess, "run", run), patch.object(selfupdate, "RETRY_WAIT_S", 0):
            self.assertFalse(selfupdate.guard(self.root, python="py", log=lambda m: None))
        self.assertEqual(calls, ["restart", "start", "start", "start", "stop", "start"],
                         "nachsehen, beenden, alten Stand starten")
        self.assertEqual((self.root / "walkie.py").read_text(), "alt")
        self.assertEqual((self.root / "weg.py").read_text(), "alt")
        self.assertFalse((self.root / "neu.py").exists())
        self.assertEqual((self.root / "eigene-notiz.txt").read_text(), "vom Nutzer")
        state = selfupdate.info(self.root)
        self.assertEqual(state["sha"], OLD)
        self.assertIn(NEW, state["skip"])
        with self.fake_get(new):                 # derselbe Commit nie wieder
            self.assertIsNone(selfupdate.update(self.root, log=lambda m: None))

    def test_slow_start_is_not_a_failure(self):
        with self.fake_get({"walkie.py": "neu"}):
            selfupdate.update(self.root, log=lambda m: None)
        codes = iter([1, 1, 0])                  # restart gibt nach 20 s auf, dann „läuft schon“

        def run(cmd, **kw):
            return __import__("subprocess").CompletedProcess(cmd, next(codes), b"", b"")
        with patch.object(selfupdate.subprocess, "run", run), patch.object(selfupdate, "RETRY_WAIT_S", 0):
            self.assertTrue(selfupdate.guard(self.root, python="py", log=lambda m: None))
        self.assertEqual((self.root / "walkie.py").read_text(), "neu")
        self.assertNotIn("skip", selfupdate.info(self.root))

    def test_successful_start_keeps_the_update(self):
        with self.fake_get({"walkie.py": "neu"}):
            selfupdate.update(self.root, log=lambda m: None)
        with patch.object(selfupdate.subprocess, "run",
                          lambda cmd, **kw: __import__("subprocess").CompletedProcess(cmd, 0, b"", b"")):
            self.assertTrue(selfupdate.guard(self.root, python="py", log=lambda m: None))
        self.assertEqual((self.root / "walkie.py").read_text(), "neu")

    def test_paths_leaving_the_folder_are_refused(self):
        with self.assertRaises(ValueError):
            selfupdate.unpack(archive({"walkie.py": "x", "../../böse.py": "x"}))


if __name__ == "__main__":
    unittest.main()
