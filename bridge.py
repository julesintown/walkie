"""Lokaler HTTP-Dienst der Walkie-App – Gegenstelle des Plugin-Mods (hooks/session.tsx).

Nur 127.0.0.1, zufälliger Port, geheimes Token; beides steht in RUN/server.json, das der Mod
liest. Plattformneutral (nur Standardbibliothek), keine Dateien als Nachrichtenkanal.

  POST /event            Ereignis einer Session -> Warteschlange (GUI-Thread holt ab)
  GET  /inbox?session=X  gesprochene Sätze für Session X (werden dabei entnommen)
  POST /ask              Freigabe/Rückfrage: wartet bis zur Antwort (oder Zeitlimit)
  POST /think            Antwort einer Session auf eine Denkaufgabe des Walkies (think())
  GET  /health
"""
from dictations import Dictations

import json
import os
import sys

import queue
import risk
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from socketserver import TCPServer
from urllib.parse import parse_qs, urlparse


from i18n import lang, t


class LoopbackHTTPServer(ThreadingHTTPServer):
    def server_bind(self):
        # HTTPServer löst den Namen per Reverse-DNS auf. Auf macOS kann das selbst
        # für 127.0.0.1 den GUI-Start blockieren. Adresse und Port sind hier lokal.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address


class Bridge:
    def __init__(self, run_dir, ask_wait=lambda: 120):
        self.run = run_dir
        self.token = secrets.token_hex(16)
        self.events = queue.Queue()          # dicts, vom GUI-Thread abgeholt
        self.dictations = Dictations(run_dir)
        self.waiting = {}                     # req -> [threading.Event, answer]
        self.thinks = {}                      # id -> Denkaufgabe für eine Session (think())
        self.sessions = {}                    # session -> {project, cwd, prompt, text, ts}
        self.ask_wait = ask_wait
        self.lock = threading.Lock()
        self.httpd = None
        self.on_quit = None
        self.on_digest = None             # -> Text „Was habe ich verpasst?“ (GET /digest)
        self.on_show = None               # Figur zeigen (POST /show)
        self.on_terminal = None           # Terminalfenster des Agents (POST /terminal)
        self.saved = 0.0
        self._load()                   # vom Begleiter gesetzt: sauber beenden

    # ---------------- Start/Stopp ----------------
    def start(self):
        bridge = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):       # keine Konsolenausgabe
                pass

            def _reply(self, code, data=None):
                body = json.dumps(data if data is not None else {}).encode()
                self.send_response(code)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _auth(self):
                if self.headers.get("x-walkie-token") != bridge.token:
                    self._reply(403, {"error": "token"})
                    return False
                return True

            def _body(self):
                n = int(self.headers.get("content-length") or 0)
                try:
                    return json.loads(self.rfile.read(n) or b"{}")
                except ValueError:
                    return {}

            def do_GET(self):  # noqa: N802
                url = urlparse(self.path)
                if url.path == "/health":
                    return self._reply(200, {"ok": True})
                if not self._auth():
                    return
                if url.path == "/digest" and bridge.on_digest:
                    speak = parse_qs(url.query).get("speak") == ["1"]
                    return self._reply(200, {"text": bridge.on_digest(speak)})
                if url.path == "/sessions":
                    return self._reply(200, {"sessions": bridge.active_sessions()})
                if url.path == "/inbox":
                    q = parse_qs(url.query)
                    sid = (q.get("session") or [""])[0]
                    thinks = q.get("think") == ["1"]
                    bridge.touch(sid, (q.get("project") or [""])[0], (q.get("cwd") or [""])[0],
                                 thinks)
                    if q.get("ack") == ["1"]:
                        return self._reply(200, {"message": bridge.dictations.first(sid),
                                                 "reply_language": lang(),
                                                 "think": bridge.claim_think() if thinks else None})
                    return self._reply(200, {"texts": bridge.take_inbox(sid)})
                self._reply(404)

            def do_POST(self):  # noqa: N802
                if not self._auth():
                    return
                path = urlparse(self.path).path
                data = self._body()
                if path == "/ack":
                    bridge.dictations.ack(data["session"], data["id"])
                    return self._reply(200, {"ok": True})
                if path == "/event":
                    bridge.on_event(data)
                    return self._reply(200, {"ok": True})
                if path == "/ask":
                    return self._reply(200, bridge.ask(data))
                if path == "/think":
                    bridge.think_result(data)
                    return self._reply(200, {"ok": True})
                if path == "/terminal" and bridge.on_terminal:
                    bridge.on_terminal()
                    return self._reply(200, {"ok": True})
                if path == "/show" and bridge.on_show:
                    bridge.on_show()
                    return self._reply(200, {"ok": True})
                if path == "/quit" and bridge.on_quit:
                    self._reply(200, {"ok": True})
                    return bridge.on_quit()
                self._reply(404)

        os.makedirs(self.run, exist_ok=True)
        path = os.path.join(self.run, "server.json")
        tmp = path + ".tmp"
        httpd = LoopbackHTTPServer(("127.0.0.1", 0), Handler)
        port = httpd.server_address[1]
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"port": port, "token": self.token, "pid": os.getpid()}, f)
            threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05},
                             daemon=True).start()
            self.httpd = httpd
            os.replace(tmp, path)
        except (OSError, RuntimeError):
            if self.httpd:
                httpd.shutdown()
            httpd.server_close()
            self.httpd = None
            try:
                os.remove(tmp)
            except FileNotFoundError:
                pass
            raise
        return port

    def stop(self):
        self.dictations.close()
        try:
            os.remove(os.path.join(self.run, "server.json"))
        except OSError:
            pass
        for ev, _ in list(self.waiting.values()):
            ev.set()                          # wartende Freigaben freigeben (-> normaler Dialog)
        for job in list(self.thinks.values()):
            job["ev"].set()                   # wartende Denkaufgaben: ohne Antwort zurück
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
            self.httpd = None

    # ---------------- Ereignisse ----------------
    def on_event(self, data):
        if self.remember(data):
            self.events.put(data)

    def remember(self, data):
        """Session-Buchhaltung für ein Ereignis (Projekt, Ordner, PID, Agent, Thema) – auch für
        Ereignisse, die nicht über HTTP kommen (Antigravity, Codex, Gemini schreiben über
        hook.py nach events.jsonl). Nur was hier steht, sehen Router, „Zeig mir das“ und das
        Menü „Terminal anzeigen“. -> False für Ereignisse ohne Session."""
        if not isinstance(data, dict) or not data.get("session"):
            return False
        sid = str(data["session"])
        with self.lock:
            s = self.sessions.setdefault(sid, {})
            now = time.time()
            s.update(project=data.get("project") or s.get("project") or "", ts=now)
            if data.get("cwd"):
                s["cwd"] = data["cwd"]
            if data.get("pid"):
                s["pid"] = int(data["pid"])               # zum Fenster-nach-vorne-Holen
            if data.get("agent"):
                s["agent"] = data["agent"]
            if data.get("event") == "prompt":           # der Nutzer hat sie angesprochen
                s["user_ts"] = now
            if data.get("prompt"):
                s["prompt"] = data["prompt"]
                s.setdefault("first_prompt", data["prompt"])    # Thema der Session
            if data.get("event") == "stop":
                s["text"] = (data.get("text") or "")[-600:]
            if data.get("event") == "end":
                self.sessions.pop(sid, None)
            self._save()
        return True

    # ---------------- Gedächtnis über Neustarts ----------------
    def _store(self):
        return os.path.join(self.run, "sessions.json")

    def _load(self):
        """Thema/letzte Frage bekannter Sessions nach einem Neustart wiederherstellen
        (sie gelten erst als aktiv, wenn sie sich wieder melden)."""
        try:
            with open(self._store(), encoding="utf-8") as f:
                data = json.load(f)
            for sid, s in data.items():
                last = max(s.get("ts", 0), s.get("seen_ts", 0))
                if time.time() - last < self.FORGET_AFTER_S:
                    s["seen_ts"] = last          # zuletzt gemeldet (fürs Aufräumen)
                    s["ts"] = 0                  # noch nicht wieder gemeldet
                    if s.get("agent") not in (None, "claude"):
                        s.pop("pid", None)       # PID könnte inzwischen ein anderer Prozess sein
                    self.sessions[sid] = s
        except (OSError, ValueError, AttributeError):
            pass

    def _save(self):
        if time.time() - self.saved < 2:
            return
        self.saved = time.time()
        try:
            os.makedirs(self.run, exist_ok=True)
            tmp = self._store() + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.sessions, f)
            os.replace(tmp, self._store())
        except OSError:
            pass

    FORGET_AFTER_S = 12 * 3600         # so lange bleibt eine stille Session in Erinnerung

    def prune(self, now=None):
        """Sessions vergessen, die sich seit FORGET_AFTER_S nicht gemeldet haben und deren
        Prozess nicht mehr läuft (geschlossen, ohne dass ein „end“ ankam). -> Anzahl."""
        now = time.time() if now is None else now
        with self.lock:
            items = list(self.sessions.items())
        gone = [sid for sid, s in items
                if now - max(s.get("ts", 0), s.get("seen_ts", 0), s.get("user_ts", 0)) > self.FORGET_AFTER_S
                and not self._alive(s.get("pid"))]
        with self.lock:
            for sid in gone:
                self.sessions.pop(sid, None)
            cache = self.__dict__.get("_alive_cache") or {}
            for pid in [p for p, (ts, _) in cache.items() if now - ts > 60]:
                cache.pop(pid, None)
        if gone:
            self.saved = 0
            with self.lock:
                self._save()
        return len(gone)

    def active_sessions(self, max_age=90):
        """Sessions, die sich in den letzten max_age Sekunden gemeldet haben (jede Session
        fragt alle 0,5 s ihr Postfach ab – geschlossene fallen so von selbst heraus).
        Agents ohne Plugin (Antigravity, Codex) melden sich nur bei Ereignissen: sie gelten
        als aktiv, solange ihr Prozess läuft."""
        now = time.time()
        with self.lock:
            items = [(k, dict(v)) for k, v in self.sessions.items()]
        return {k: v for k, v in items if now - v.get("ts", 0) < max_age
                or (max_age <= 12 * 3600 and v.get("agent") not in (None, "claude")
                    and self._alive(v.get("pid")))}

    def _alive(self, pid, ttl=5.0):
        """Läuft der Prozess pid noch? Kurz zwischengespeichert (wird oft gefragt)."""
        if not pid:
            return False
        cache = self.__dict__.setdefault("_alive_cache", {})
        hit = cache.get(pid)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
        import windows
        alive = windows.pid_alive(pid)
        cache[pid] = (time.time(), alive)
        return alive

    def touch(self, sid, project="", cwd="", thinks=False):
        """Lebenszeichen einer Session (Postfach-Abruf) – meldet sie auch nach einem Neustart
        des Walkies sofort wieder an. thinks: ihr Plugin übernimmt Denkaufgaben (think())."""
        if not sid:
            return
        with self.lock:
            s = self.sessions.setdefault(sid, {})
            s["ts"] = time.time()
            s["inbox_ts"] = s["ts"]             # holt ihr Postfach ab (Claude-Plugin)
            if thinks:
                s["think_ts"] = s["ts"]
            if project:
                s["project"] = project
            if cwd:
                if s.get("cwd") != cwd and sys.platform == "win32":
                    import router                   # Claude-Plugin: läuft Claude in WSL?
                    router.remember_claude_home(cwd)
                s["cwd"] = cwd

    # ---------------- Postfach ----------------
    def polls_inbox(self, sid, max_age=90):
        """Holt Session sid ihr Postfach ab? (Nur das Claude-Plugin tut das.)"""
        with self.lock:
            return time.time() - (self.sessions.get(sid) or {}).get("inbox_ts", 0) < max_age

    def send(self, sid, text):
        """Gesprochenen Satz an Session sid schicken (der Mod holt ihn binnen ~0,5 s ab)."""
        return self.dictations.add(sid, text, pending=True)

    def take_inbox(self, sid):
        return self.dictations.take_legacy(sid)

    # ---------------- Denken über eine Session ----------------
    # Ohne eigenes, angemeldetes `claude` (nur die Claude-Desktop-App installiert: deren
    # claude.exe ist außerhalb der App nicht angemeldet) denkt der Walkie über eine offene
    # Session. Ihr Plugin holt die Aufgabe mit dem Postfach-Abruf ab, fragt das Modell mit der
    # Anmeldung der Session ($.model.complete) und schickt die Antwort an POST /think.
    THINK_CLAIM_S = 8                  # so lange gehört eine abgeholte Aufgabe dieser Session

    def can_think(self, max_age=5):
        """Ruft gerade eine Session mit denkfähigem Plugin ihr Postfach ab?"""
        now = time.time()
        with self.lock:
            return any(now - s.get("think_ts", 0) < max_age for s in self.sessions.values())

    def think(self, prompt, model, timeout):
        """Eine Aufgabe, eine Textantwort – blockiert bis zur Antwort. RuntimeError, wenn keine
        Session antwortet oder das Modell nicht antworten konnte."""
        jid = f"t{time.time_ns()}"
        ev = threading.Event()
        with self.lock:
            self.thinks[jid] = {"ev": ev, "claimed": 0.0, "result": None,
                                "job": {"id": jid, "prompt": prompt, "model": model,
                                        "timeoutMs": int(timeout * 1000)}}
        ev.wait(timeout=timeout + 2)
        with self.lock:
            job = self.thinks.pop(jid, {})
        res = job.get("result")
        if not isinstance(res, dict):
            raise RuntimeError("keine Session hat geantwortet")
        if res.get("error") or not str(res.get("text") or "").strip():
            raise RuntimeError(str(res.get("error") or "leere Antwort")[:200])
        return str(res["text"])

    def claim_think(self):
        """Nächste offene Aufgabe für die abrufende Session (oder None). Antwortet die Session
        nicht binnen THINK_CLAIM_S, darf eine andere sie übernehmen."""
        now = time.time()
        with self.lock:
            for job in self.thinks.values():
                if job["result"] is None and now - job["claimed"] > self.THINK_CLAIM_S:
                    job["claimed"] = now
                    return job["job"]
        return None

    def think_result(self, data):
        with self.lock:
            job = self.thinks.get(str(data.get("id") or ""))
            if not job or job["result"] is not None:
                return
            job["result"] = {"text": data.get("text"), "error": data.get("error")}
            job["ev"].set()

    # ---------------- Freigaben ----------------
    def ask(self, data):
        """Wird im HTTP-Thread aufgerufen und blockiert bis zur Antwort oder zum Zeitlimit."""
        req = f"{os.getpid()}-{time.time_ns()}"
        ev = threading.Event()
        with self.lock:
            self.waiting[req] = [ev, None]
        tool = str(data.get("tool") or "")
        self.events.put({
            "event": "attention", "ts": time.time(), "agent": "claude", "own": False,
            "session": str(data.get("session") or ""), "project": data.get("project") or "",
            "reason": t("Rückfrage für dich") if tool == "AskUserQuestion" else t("Freigabe nötig: {tool}", tool=tool),
            "detail": data.get("detail") or "", "req": req, "tool": tool,
            "command": str(data.get("command") or "")[:risk.COMMAND_MAX],
            "questions": data.get("questions") or [],
            "first": bool(data.get("first")),
        })
        wait = float(self.ask_wait())
        if data.get("first"):                  # Stimme zuerst, Dialog wartet: kurz halten
            wait = min(wait, 60.0)
        ev.wait(timeout=wait)
        with self.lock:
            _, answer = self.waiting.pop(req, (None, None))
        if not isinstance(answer, dict) or answer.get("behavior") not in ("allow", "deny"):
            return {"behavior": "pass"}
        return answer

    def resolve(self, req, answer):
        """Antwort auf eine wartende Anfrage. False, wenn niemand (mehr) wartet."""
        with self.lock:
            slot = self.waiting.get(req)
            if not slot or slot[1] is not None:   # niemand wartet oder schon beantwortet: erste gilt
                return False
            slot[1] = answer
            slot[0].set()
            return True
