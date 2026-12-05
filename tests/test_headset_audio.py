import os as _os, sys as _sys  # noqa: E401 – zuerst: nie in die echten Walkie-Ordner
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import json
import time
import unittest
from unittest.mock import Mock, patch

import headset_audio as audio


class PlaybackTest(unittest.TestCase):
    def test_connected_headset_never_opens_default_during_profile_switch(self):
        import audio as playback
        target = "bluez_output.AA_BB.1"
        cards = json.dumps([{"name": "bluez_card.AA_BB"}])
        for sinks in ([{"name": "speakers"}, {"name": target}], [{"name": "speakers"}]):
            with patch.object(playback.sys, "platform", "linux"), patch.object(
                    playback.shutil, "which", side_effect=lambda name: name), patch.object(
                    audio, "pactl", side_effect=[cards, json.dumps(sinks), "speakers"]), patch.object(
                    playback, "miniaudio") as mini, patch.object(playback.subprocess, "Popen") as spawn:
                player = playback.Player(22050)
                mini.PlaybackDevice.assert_not_called()
                if len(sinks) == 2:
                    self.assertIn(target, spawn.call_args.args[0])
                else:
                    spawn.assert_not_called()
                    self.assertFalse(player.ok)


class ProfileTest(unittest.TestCase):
    def setUp(self):
        self.card = {"name": "bluez_card.AA_BB", "active_profile": "a2dp-sink-sbc",
                     "profiles": {"headset-head-unit": {"available": "yes"}},
                     "properties": {"device.description": "Headset"}}
        self.other = dict(self.card, name="bluez_card.CC_DD", active_profile="headset-head-unit")
        self.streams = []
        self.sink = "bluez_output.AA:BB.1"
        self.writes = []
        self.manager = audio.HeadsetAudio(Mock(), Mock())
        self.mock = patch.object(audio, "pactl", self.pactl)
        self.mock.start()
        self.addCleanup(self.mock.stop)

    def pactl(self, *args):
        if args == ("get-default-sink",):
            return self.sink
        if args[:3] == ("-f", "json", "list"):
            sinks = ([] if self.card["active_profile"] == "off" or getattr(self, "no_sink", False)
                     else [{"name": "bluez_output.AA:BB.1"}])
            return json.dumps({"cards": [self.other, self.card], "source-outputs": self.streams,
                               "sources": [{"name": "bluez_input.AA:BB.0", "index": 7}],
                               "sinks": sinks}[args[3]])
        self.assertEqual(args[:2], ("set-card-profile", self.card["name"]))
        self.writes.append(args[2])
        self.card["active_profile"] = args[2]

    def test_scoped_profile_and_overlapping_recordings(self):
        for owner in ("dictation", "settings"):
            self.assertEqual(self.manager.prepare(owner, None), "bluez_input.AA:BB.0")
        self.manager.release("dictation")
        self.assertEqual(self.writes, ["headset-head-unit"])
        self.streams = [{"source": 7, "corked": False}]
        self.manager.release("settings")
        self.assertEqual(self.writes, ["headset-head-unit"])
        self.streams.clear()
        self.manager._restore()
        self.assertEqual(self.writes, ["headset-head-unit", "a2dp-sink-sbc"])

    def test_leftover_headset_profile_returns_to_a2dp(self):
        self.card["active_profile"] = "headset-head-unit"
        self.card["profiles"] = {"headset-head-unit": {"available": "yes"},
                                 "a2dp-sink": {"available": "yes"}}
        self.assertEqual(self.manager.prepare("talk", None), "bluez_input.AA:BB.0")
        self.assertEqual(self.writes, [])
        self.manager.release("talk")
        self.assertEqual(self.writes, ["a2dp-sink"])

    def test_usb_default_and_ambiguous_name_leave_cards_alone(self):
        self.sink = "alsa_output.speaker"
        for mic in (None, "USB Mic", "Headset"):
            self.assertEqual(self.manager.prepare(object(), mic), mic)
        self.manager._restore()
        self.assertEqual(self.writes, [])

    def test_user_profile_change_wins(self):
        self.manager.prepare(1, None)
        self.card["active_profile"] = "off"
        self.manager.release(1)
        self.assertEqual(self.writes, ["headset-head-unit"])

    def test_shutdown_waits_for_profile_restore(self):
        self.manager.prepare("dictation", None)
        original = self.manager._restore

        def slow_restore():
            time.sleep(0.3)
            original()

        self.manager._restore = slow_restore
        self.manager.close()
        self.assertEqual(self.writes, ["headset-head-unit", "a2dp-sink-sbc"])
        self.assertIsNone(self.manager.prepare("late", None))


class ResumeTest(ProfileTest):
    """Spotify pausiert sich, wenn der Profilwechsel seinen Ausgang wegnimmt."""
    def setUp(self):
        super().setUp()
        self.media = Mock()
        self.media.playing.return_value = {"spotify"}
        self.manager = audio.HeadsetAudio(Mock(), Mock(), self.media)

    def wait_resume(self):
        deadline = time.time() + 2
        while not self.media.resume.called and time.time() < deadline:
            time.sleep(0.02)

    def test_players_resume_after_returning_to_a2dp(self):
        self.manager.prepare("talk", None)
        self.media.resume.assert_not_called()
        self.manager.release("talk")
        self.wait_resume()
        self.media.resume.assert_called_once_with({"spotify"})

    def test_no_resume_when_nothing_was_playing_or_user_changed_profile(self):
        self.media.playing.return_value = set()
        self.manager.prepare("talk", None)
        self.manager.release("talk")
        self.media.playing.return_value = {"spotify"}
        self.manager.prepare("again", None)
        self.card["active_profile"] = "off"
        self.manager.release("again")
        time.sleep(0.3)
        self.media.resume.assert_not_called()

    def test_next_recording_keeps_the_players_for_later(self):
        started = []

        class Later:                                  # Fortsetzen erst, wenn der Test es sagt
            def __init__(self, target, **kw):
                self.target = target

            def start(self):
                started.append(self.target)
        self.manager.prepare("talk", None)
        self.media.playing.return_value = set()      # pausiert durch den Wechsel
        with patch.object(audio.threading, "Thread", Later):
            self.manager.release("talk")
            self.manager.prepare("next", None)        # nächste Aufnahme kommt dem Fortsetzen zuvor
            started.pop()()
            self.media.resume.assert_not_called()
            self.manager.release("next")
            started.pop()()
        self.media.resume.assert_called_once_with({"spotify"})

    def test_missing_music_output_never_resumes_on_the_speakers(self):
        self.manager.prepare("talk", None)
        self.no_sink = True
        with patch.object(audio, "SINK_WAIT", 0.2):
            self.manager.release("talk")
        time.sleep(0.2)
        self.media.resume.assert_not_called()

    def test_media_errors_never_block_the_microphone(self):
        self.media.playing.side_effect = RuntimeError("busctl hängt")
        self.assertEqual(self.manager.prepare("talk", None), "bluez_input.AA:BB.0")


class SettleTest(ProfileTest):
    """Walkies Stimme wartet nach der Aufnahme, bis das Headset wieder im Musikprofil ist."""
    def test_voice_waits_for_the_profile_restore(self):
        self.assertTrue(self.manager.wait_settled(0))  # nichts offen: sofort
        self.manager.prepare("talk", None)
        self.assertTrue(self.manager.wait_settled(0))  # Aufnahme läuft noch: nicht warten
        self.manager.leave("talk")
        self.assertFalse(self.manager.wait_settled(0.1))
        timer = __import__("threading").Timer(0.2, self.manager.release, ["talk"])
        timer.start()
        self.assertTrue(self.manager.wait_settled(2))
        self.assertEqual(self.writes, ["headset-head-unit", "a2dp-sink-sbc"])

    def test_forgotten_release_stops_blocking(self):
        self.manager.prepare("talk", None)
        self.manager.leave("talk")
        with patch.object(audio, "LEAVE_LIMIT", 0.1):
            self.assertTrue(self.manager.wait_settled(1))
