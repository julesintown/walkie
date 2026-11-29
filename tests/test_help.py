"""HELP.md – Walkies Handbuch – bleibt beim Code: jede Einstellung, jede Tastenaktion und jeder
Befehl steht darin. Und es geht einmal pro eigenem Gespräch an das Modell, nicht bei jeder Frage."""
import os as _os, sys as _sys  # noqa: E401 – zuerst: nie in die echten Walkie-Ordner
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import router  # noqa: E402

HELP = (ROOT / "HELP.md").read_text(encoding="utf-8")


class HelpCoversTheCode(unittest.TestCase):
    def test_every_setting_is_explained(self):
        import settings
        missing = [s.key for s in settings.SCHEMA if f"`{s.key}`" not in HELP]
        self.assertEqual(missing, [], "in HELP.md unter „Settings“ ergänzen")

    def test_every_button_action_is_explained(self):
        import keymap
        missing = [a for a in keymap.ACTIONS if f"`{a}`" not in HELP]
        self.assertEqual(missing, [], "in HELP.md unter „Headphone buttons“ ergänzen")

    def test_every_command_is_listed(self):
        import cli
        import re
        block = HELP.split("## Terminal commands")[1].split("\n## ")[0]
        missing = [c for c in cli.COMMANDS if c != "agent-guide"
                   and not re.search(rf"(walkie|\|)\s+{re.escape(c)}\b", block)]
        self.assertEqual(missing, [], "in HELP.md unter „Terminal commands“ ergänzen")


class HelpGoesToTheModelOncePerConversation(unittest.TestCase):
    def setUp(self):
        self.run = Path(tempfile.mkdtemp())
        router._brain_down.clear()

    def test_manual_only_when_a_conversation_starts(self):
        prompts = []

        def fake_run(argv, **kw):
            prompts.append(argv[2])
            return subprocess.CompletedProcess(argv, 0, stderr="", stdout=json.dumps(
                {"conversation_id": "c1", "status": "SUCCESS", "response": "Press the button."}))
        with patch.object(router, "brains", lambda env=None: ["antigravity"]), \
                patch("subprocess.run", fake_run), \
                patch("shutil.which", lambda name, path=None: f"/bin/{name}"):
            router.ask_self("How do I end a recording?", self.run, "Walkie", {}, env={"PATH": "/bin"})
            router.ask_self("And in headset mode?", self.run, "Walkie", {}, env={"PATH": "/bin"})
        self.assertIn("<manual>", prompts[0])
        self.assertIn("Silence before sending", prompts[0])
        self.assertNotIn("<manual>", prompts[1], "fortgesetzt: steht schon im Verlauf")

    def test_router_does_not_answer_usage_questions_itself(self):
        self.assertIn("how to USE the voice assistant", router.ROUTE_PROMPT)
        self.assertIn('always "reply": ""', router.ROUTE_PROMPT)


if __name__ == "__main__":
    unittest.main()
