"""Nichts wächst mit der Laufzeit unbegrenzt: Diktate, Sessions der Brücke, events.jsonl."""
import os as _os, sys as _sys  # noqa: E401 – zuerst: nie in die echten Walkie-Ordner
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import json
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bridge import Bridge  # noqa: E402
from dictations import Dictations  # noqa: E402


class DictationsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_old_and_surplus_rows_are_dropped(self):
        d = Dictations(self.tmp)
        d.add("a", "alt", pending=True)
        with d.connect() as db:
            db.execute("UPDATE prompts SET ts=?", (time.time() - 30 * 24 * 3600,))
        d.add("a", "frisch", pending=True)
        self.assertEqual(d.prune(), 1)
        self.assertEqual(d.first("a")["text"], "frisch")
        for i in range(20):
            d.add("b", f"t{i}")
        d.prune(max_rows=5)
        self.assertEqual([r["text"] for r in d.drafts()], ["t15", "t16", "t17", "t18", "t19"])
        d.close()

    def test_old_file_without_timestamps_is_migrated(self):
        path = Path(self.tmp) / "dictations.sqlite3"
        db = sqlite3.connect(path)
        db.execute("CREATE TABLE prompts (id TEXT PRIMARY KEY, session TEXT, text TEXT, pending INTEGER)")
        db.execute("INSERT INTO prompts VALUES ('x', 's', 'aus alter Zeit', 1)")
        db.commit()
        db.close()
        d = Dictations(self.tmp)
        self.assertEqual(d.first("s")["text"], "aus alter Zeit", "nichts geht verloren")
        self.assertEqual(d.prune(), 0, "Uhr startet erst mit der Umstellung")
        d.close()

    def test_one_connection_from_many_threads(self):
        d = Dictations(self.tmp)
        errors = []

        def work(i):
            try:
                for j in range(20):
                    ident = d.add(f"s{i}", f"{j}", pending=True)
                    d.first(f"s{i}")
                    d.ack(f"s{i}", ident)
            except Exception as ex:  # noqa: BLE001
                errors.append(ex)
        threads = [threading.Thread(target=work, args=(i,)) for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(d.drafts(), [])
        d.close()

    def test_file_removed_underneath_reopens(self):
        d = Dictations(self.tmp)
        d.add("a", "eins", pending=True)
        d.close()
        shutil.rmtree(self.tmp)
        d.add("a", "zwei", pending=True)
        self.assertEqual(d.first("a")["text"], "zwei")
        d.close()


class BridgePruneTest(unittest.TestCase):
    def test_silent_dead_sessions_are_forgotten(self):
        tmp = tempfile.mkdtemp()
        try:
            b = Bridge(tmp)
            b._alive = lambda pid, ttl=5.0: pid == 4242
            old = time.time() - 13 * 3600
            b.sessions = {"weg": {"ts": old}, "lebt": {"ts": old, "pid": 4242},
                          "frisch": {"ts": time.time()}, "neu-geladen": {"ts": 0, "seen_ts": time.time()}}
            self.assertEqual(b.prune(), 1)
            self.assertEqual(sorted(b.sessions), ["frisch", "lebt", "neu-geladen"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class EventRotationTest(unittest.TestCase):
    """walkie.py liest events.jsonl; beim Kürzen darf kein Ereignis verloren gehen."""

    @unittest.skipIf(sys.platform == "win32", "Windows benennt offene Dateien nicht um – dort "
                     "versucht der Walkie es beim nächsten Abruf erneut")
    def test_rotation_loses_nothing(self):
        import walkie
        tmp = Path(tempfile.mkdtemp())
        events = tmp / "events.jsonl"
        seen = []
        w = SimpleNamespace(ev_pos=0, ev_rotated=None, bridge=SimpleNamespace(events=__import__("queue").Queue(), remember=lambda ev: True),
                            handle_event=lambda ev: seen.append(ev["n"]))
        for name in ("handle_lines", "rotate_events", "drain_rotated", "poll_events"):
            setattr(w, name, getattr(walkie.Walkie, name).__get__(w))
        old_events, old_rotate = walkie.EVENTS, walkie.EVENTS_ROTATE
        walkie.EVENTS, walkie.EVENTS_ROTATE = events, 200
        try:
            def append(n):
                with open(events, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"n": n, "pad": "x" * 40}) + "\n")
            for n in range(5):
                append(n)
            late = open(events, "a", encoding="utf-8")       # ein Hook hat die alte Datei offen
            w.poll_events()
            self.assertEqual(seen, [0, 1, 2, 3, 4])
            self.assertFalse(events.exists(), "beiseitegelegt")
            late.write(json.dumps({"n": 5}) + "\n")             # schreibt noch in die alte Datei
            late.close()
            append(6)                                           # neuer Hook: neue Datei
            w.poll_events()
            self.assertEqual(sorted(seen), [0, 1, 2, 3, 4, 5, 6])
            w.ev_rotated = (w.ev_rotated[0], w.ev_rotated[1], time.time() - 10)
            w.poll_events()
            self.assertIsNone(w.ev_rotated)
            self.assertEqual(sorted(seen), [0, 1, 2, 3, 4, 5, 6], "nichts doppelt")
        finally:
            walkie.EVENTS, walkie.EVENTS_ROTATE = old_events, old_rotate
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
