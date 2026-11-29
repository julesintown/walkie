"""Denkmodelle des Walkies: auch ohne Claude Code (z. B. nur agy unter Windows)."""
import os as _os, sys as _sys  # noqa: E401 – zuerst: nie in die echten Walkie-Ordner
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

TMP = Path(tempfile.mkdtemp())
os.environ.setdefault("WALKIE_CONFIG", str(TMP / "config.env"))   # nie die echte Konfiguration
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agents  # noqa: E402
import router  # noqa: E402


def which_only(*names):
    return lambda name, path=None: f"/bin/{name}" if name in names else None


class BrainOrder(unittest.TestCase):
    def test_only_antigravity_installed(self):
        with patch.dict(os.environ, WALKIE_AGENT="antigravity", WALKIE_BRAIN="auto"), \
                patch("shutil.which", which_only("agy")):
            self.assertEqual(router.brains(), ["antigravity"])

    def test_primary_agent_first_then_others(self):
        with patch.dict(os.environ, WALKIE_AGENT="gemini", WALKIE_BRAIN="auto"), \
                patch("shutil.which", which_only("claude", "gemini", "codex")):
            self.assertEqual(router.brains(), ["gemini", "claude", "codex"])

    def test_windows_uses_claude_from_wsl_after_windows_claude(self):
        """Windows: das Claude aus WSL denkt mit – gleich nach einem (oft nicht angemeldeten)
        Windows-Claude, vor agy. Andere Systeme starten dafür nichts."""
        calls = []

        def fake_run(argv, **kw):
            calls.append(argv)
            out = "2.1.0\n" if "--version" in argv else "pong\n"
            return subprocess.CompletedProcess(argv, 0, stdout=out, stderr="")

        with patch.dict(os.environ, WALKIE_AGENT="claude", WALKIE_BRAIN="auto"), \
                patch("shutil.which", which_only("claude", "agy", "wsl")), \
                patch.object(router, "_wsl_claude", None), \
                patch.object(router.sys, "platform", "win32"), \
                patch.object(router, "_run", side_effect=fake_run):
            self.assertEqual(router.brains(), ["claude", "claude-wsl", "antigravity"])
            router._brain_down["claude"] = 10 ** 12       # Windows-Claude gerade kaputt
            try:
                self.assertEqual(router.ask_model("ping", {}, None, 20), "pong\n")
            finally:
                router._brain_down.clear()
        self.assertEqual(calls[-1][:6], router.WSL_CLAUDE)
        self.assertIn("-p", calls[-1])

    def test_menu_choice_claude_in_wsl(self):
        with patch.dict(os.environ, WALKIE_AGENT="claude", WALKIE_AGENT_2="antigravity",
                        WALKIE_BRAIN="claude-wsl"), \
                patch("shutil.which", which_only("claude", "agy")), \
                patch.object(router, "wsl_claude_ok", return_value=True):
            # gewählt zuerst, dann der Zweitagent als Ersatz (z. B. bei Nutzungslimit)
            self.assertEqual(router.brains(), ["claude-wsl", "antigravity", "claude"])

    def test_claude_in_wsl_only_on_windows_when_chosen_or_no_windows_claude(self):
        with patch.object(router.sys, "platform", "linux"):
            self.assertFalse(router.claude_in_wsl())
        with patch.object(router.sys, "platform", "win32"), \
                patch.object(router, "wsl_claude_ok", return_value=True):
            with patch.dict(os.environ, WALKIE_BRAIN="auto"), \
                    patch("shutil.which", which_only("claude")):
                self.assertFalse(router.claude_in_wsl())         # Windows-Claude da: bleibt
            with patch.dict(os.environ, WALKIE_BRAIN="claude-wsl"), \
                    patch("shutil.which", which_only("claude")):
                self.assertTrue(router.claude_in_wsl())          # im Menü gewählt
            with patch.dict(os.environ, WALKIE_BRAIN="auto"), patch("shutil.which", which_only()):
                self.assertTrue(router.claude_in_wsl())          # nur in WSL vorhanden

    def test_wsl_folder_wins_over_windows_folder_of_the_same_name(self):
        from pathlib import PurePosixPath, PureWindowsPath
        with patch.object(router, "claude_in_wsl", return_value=True), \
                patch.object(router, "wsl_project_dirs",
                             return_value=[PurePosixPath("/home/j/walkie")]), \
                patch.object(router, "_local_project_dirs",
                             return_value=[PureWindowsPath("C:/Users/j/walkie"),
                                           PureWindowsPath("C:/Users/j/fotos")]):
            dirs = {d.name: str(d) for d in router.project_dirs()}
        self.assertEqual(dirs["walkie"], "/home/j/walkie")
        self.assertIn("fotos", dirs)

    def test_no_wsl_probe_outside_windows(self):
        with patch.object(router, "_wsl_claude", None), \
                patch.object(router.sys, "platform", "linux"), \
                patch.object(router, "_run", side_effect=AssertionError("nichts starten")):
            self.assertFalse(router.wsl_claude_ok())

    def test_chosen_brain_first_others_stay_fallback(self):
        with patch.dict(os.environ, WALKIE_AGENT="claude", WALKIE_BRAIN="codex"), \
                patch("shutil.which", which_only("claude", "codex")):
            self.assertEqual(router.brains(), ["codex", "claude"])

    def test_second_agent_is_first_fallback(self):
        """Nutzungslimit beim Hauptmodell: gleich der Zweitagent, nicht irgendein anderer."""
        with patch.dict(os.environ, WALKIE_AGENT="claude", WALKIE_AGENT_2="antigravity",
                        WALKIE_BRAIN="auto"), \
                patch("shutil.which", which_only("claude", "codex", "agy")):
            self.assertEqual(router.brains(), ["claude", "antigravity", "codex"])

    def test_print_mode_passes_prompt_as_argument_and_silences_hooks(self):
        seen = {}

        def fake_run(argv, **kw):
            seen["argv"], seen["env"] = argv, kw["env"]
            return subprocess.CompletedProcess(argv, 0, stdout="pong\n", stderr="")
        with patch("subprocess.run", fake_run), patch("shutil.which", which_only("agy")):
            self.assertEqual(router._print_mode("antigravity", "ping", {"PATH": "/bin"}, None, 5),
                             "pong")
        self.assertEqual(seen["argv"], ["/bin/agy", "-p", "ping"])
        self.assertEqual(seen["env"]["WALKIE_HOOK_QUIET"], "1")

    def test_old_claude_without_newer_flags(self):
        calls = []

        def fake_run(argv, **kw):
            calls.append(argv)
            if "--tools" in argv:
                return subprocess.CompletedProcess(argv, 1, stdout="",
                                                   stderr="error: unknown option '--tools'")
            return subprocess.CompletedProcess(argv, 0, stdout="pong", stderr="")
        with patch("subprocess.run", fake_run), patch("shutil.which", which_only("claude")):
            out = router._claude(["--model", "haiku", "--tools", "", "--no-session-persistence",
                                  "--strict-mcp-config"],
                                 "ping", {"PATH": "/bin"}, None, 5)
        self.assertEqual(out, "pong")
        self.assertEqual(calls[-1], ["/bin/claude", "-p", "--model", "haiku"])

    def test_no_brain_raises_readable_error(self):
        with patch("shutil.which", which_only()):
            with self.assertRaisesRegex(RuntimeError, "agy"):
                router.ask_model("x", {"PATH": ""}, None, 5)


class SelfMemory(unittest.TestCase):
    """Der Walkie selbst merkt sich das Gespräch – mit jedem der großen Denkmodelle."""

    def setUp(self):
        self.run = Path(tempfile.mkdtemp())
        router._brain_down.clear()

    def ask(self, brain, fake_run, text="Wie heiße ich?"):
        with patch.object(router, "brains", lambda env=None: [brain]), \
                patch("subprocess.run", fake_run), \
                patch("shutil.which", lambda name, path=None: f"/bin/{name}"):
            return router.ask_self(text, self.run, "Walkie", {}, env={"PATH": "/bin"})

    def test_antigravity_continues_its_conversation(self):
        calls = []

        def fake_run(argv, **kw):
            calls.append(argv)
            return subprocess.CompletedProcess(argv, 0, stderr="", stdout=json.dumps(
                {"conversation_id": "c1", "status": "SUCCESS", "response": "Robert\n"}))
        self.assertEqual(self.ask("antigravity", fake_run, "Ich bin Robert"), "Robert")
        self.assertEqual(self.ask("antigravity", fake_run), "Robert")
        self.assertNotIn("--conversation", calls[0])
        self.assertIn("Walkie", calls[0][2], "Anweisungen in der ersten Nachricht")
        self.assertEqual(calls[1][-2:], ["--conversation", "c1"])
        self.assertNotIn("Du bist Walkie", calls[1][2], "nicht bei jeder Frage wiederholen")

    def test_switching_brains_keeps_the_conversation(self):
        seen = []

        def agy(argv, **kw):
            return subprocess.CompletedProcess(argv, 0, stderr="", stdout=json.dumps(
                {"conversation_id": "c1", "status": "SUCCESS", "response": "Hier ein Witz über Faultiere."}))

        def codex(argv, **kw):
            seen.append(" ".join(map(str, argv)) + str(kw.get("input") or ""))
            out = "\n".join(json.dumps(e) for e in (
                {"type": "thread.started", "thread_id": "t1"},
                {"type": "item.completed", "item": {"type": "agent_message", "text": "Über Faultiere."}}))
            return subprocess.CompletedProcess(argv, 0, stdout=out, stderr="")
        self.ask("antigravity", agy, "Erzähl einen Witz")
        self.assertEqual(self.ask("codex", codex, "Worüber war dein Witz?"), "Über Faultiere.")
        self.assertIn("Witz über Faultiere", seen[0], "das andere Modell kennt das Gespräch")
        self.ask("codex", codex, "Und noch einer?")
        self.assertNotIn("anderen Modell", seen[1], "nur einmal nachreichen")

    def test_codex_resumes_its_thread(self):
        calls = []

        def fake_run(argv, **kw):
            calls.append(argv)
            out = "\n".join(json.dumps(e) for e in (
                {"type": "thread.started", "thread_id": "t1"},
                {"type": "item.completed", "item": {"type": "agent_message", "text": "Robert"}}))
            return subprocess.CompletedProcess(argv, 0, stdout=out, stderr="")
        self.assertEqual(self.ask("codex", fake_run), "Robert")
        self.assertEqual(self.ask("codex", fake_run), "Robert")
        self.assertNotIn("resume", calls[0])
        self.assertNotIn("--ephemeral", calls[0])
        self.assertEqual(calls[1][1:3], ["exec", "resume"])
        self.assertEqual(calls[1][-2:], ["t1", "-"])

    def test_antigravity_model_from_settings(self):
        calls = []

        def fake_run(argv, **kw):
            calls.append(argv)
            return subprocess.CompletedProcess(argv, 0, stderr="", stdout=json.dumps(
                {"conversation_id": "c1", "status": "SUCCESS", "response": "ok"}))
        with patch.dict(os.environ, WALKIE_AGY_MODEL="gemini-flash"):
            self.ask("antigravity", fake_run)
        self.assertEqual(calls[0][-2:], ["--model", "gemini-flash"])
        calls.clear()
        with patch.dict(os.environ, WALKIE_AGY_MODEL=""):
            self.ask("antigravity", fake_run)
        self.assertNotIn("--model", calls[0])

    def test_lost_conversation_starts_a_new_one(self):
        calls = []

        def fake_run(argv, **kw):
            calls.append(argv)
            if "--conversation" in argv:
                return subprocess.CompletedProcess(argv, 1, stdout="", stderr="not found")
            return subprocess.CompletedProcess(argv, 0, stderr="", stdout=json.dumps(
                {"conversation_id": "neu", "status": "SUCCESS", "response": "Hallo"}))
        router._self_save(self.run, {"antigravity": {"id": "alt", "turns": 3,
                                                     "ts": __import__("time").time()}})
        self.assertEqual(self.ask("antigravity", fake_run), "Hallo")
        self.assertEqual(len(calls), 2)
        self.assertEqual(router._self_store(self.run)["antigravity"],
                         {**router._self_store(self.run)["antigravity"], "id": "neu", "turns": 1})

    def test_long_conversation_is_started_fresh(self):
        calls = []

        def fake_run(argv, **kw):
            calls.append(argv)
            return subprocess.CompletedProcess(argv, 0, stderr="", stdout=json.dumps(
                {"conversation_id": "neu", "status": "SUCCESS", "response": "ok"}))
        router._self_save(self.run, {"antigravity": {
            "id": "alt", "turns": router.SELF_MAX_TURNS, "ts": __import__("time").time()}})
        self.ask("antigravity", fake_run)
        self.assertNotIn("--conversation", calls[0])

    def test_old_claude_session_file_is_kept(self):
        (self.run / "self-session").write_text("s-alt", encoding="utf-8")
        self.assertEqual(router._self_store(self.run)["claude"]["id"], "s-alt")


class ClaudeHome(unittest.TestCase):
    """Windows: Claude-Sessions in WSL bleiben in WSL, auch wenn ein anderes Denkmodell gewählt
    ist und ein (nicht angemeldetes) Windows-Claude installiert ist."""

    def test_sessions_seen_in_wsl_keep_claude_in_wsl(self):
        import hook
        with patch.object(hook, "RUN", Path(tempfile.mkdtemp())), \
                patch.dict(os.environ, WALKIE_BRAIN="antigravity"), \
                patch.object(router.sys, "platform", "win32"), \
                patch.object(router, "wsl_claude_ok", lambda: True), \
                patch("shutil.which", which_only("claude", "agy")):
            self.assertFalse(router.claude_in_wsl())
            router.remember_claude_home("/home/jules/walkie")
            self.assertTrue(router.claude_in_wsl())
            router.remember_claude_home(r"C:\Users\jules\shop")
            self.assertFalse(router.claude_in_wsl())


class AgentCommands(unittest.TestCase):
    def test_antigravity_can_open_a_session_with_a_task(self):
        argv = agents.Antigravity("", "whisper").new_session("fix the tests")
        self.assertEqual(argv[1:], ["--prompt-interactive", "fix the tests"])

    def test_windows_hook_command_uses_double_quotes(self):
        with patch.object(agents.sys, "platform", "win32"):
            cmd = agents.shell_join([r"C:\Program Files\Python\python.exe", r"C:\walkie\hook.py"])
        self.assertEqual(cmd, r'"C:\Program Files\Python\python.exe" C:\walkie\hook.py')
        self.assertNotIn("'", cmd)


if __name__ == "__main__":
    unittest.main()
