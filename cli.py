#!/usr/bin/env python3
"""walkie – Walkie im Terminal steuern (nur Standardbibliothek).

  walkie                          starten (beim ersten Mal: vorher einrichten)

  walkie settings                 Menü für alle Einstellungen (Pfeiltasten + Enter)
  walkie settings --window        dasselbe in einem eigenen Terminalfenster
  walkie list [--json] [GRUPPE]   alle Einstellungen mit aktuellem Wert
  walkie get KEY                  einen Wert lesen
  walkie set KEY WERT             einen Wert setzen (KEY auch kurz: announce, voice …)
  walkie reset KEY                auf Standard zurück
  walkie keys [show]              Tastenbelegung des Kopfhörers
  walkie keys set TASTE GESTE AKTION   z. B. walkie keys set PREVIOUSSONG double repeat
  walkie keys learn               Taste am Kopfhörer drücken -> wird erkannt
  walkie keys reset
  walkie voice list | use NAME    Stimmen (lädt fehlende herunter)
  walkie sprite installed | use ORDNER|NAME   Figur wechseln
  walkie setup [--lang de|en] [--no-start] [--no-assets]   einrichten (fragt sonst nach der Sprache)
  walkie doctor [--allow-missing-agent]     Installation und Agent prüfen
  walkie drafts [clear]           ausstehende oder unbestätigte Diktate lesen (clear: löschen)
  walkie sessions                 welche Claude-Sessions der Walkie gerade kennt
  walkie missed [--speak]         was habe ich verpasst? Überblick über alle Sessions
  walkie agents                   welcher Agent was mit dem Walkie kann
  walkie terminal                 Hauptagent im Terminal öffnen (dasselbe Gespräch wie zuletzt)
  walkie start | stop | restart | status | gui
  walkie agent-guide              Anleitung für KI-Agents (Claude, Codex, Gemini …)

Gespeichert wird in ~/.config/walkie/config.env; der laufende Begleiter
übernimmt Änderungen sofort (außer bei Einstellungen mit „Neustart“).
"""
import json
import re
import shutil
import os
import subprocess
import sys
import time
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import keymap  # noqa: E402
import settings as S  # noqa: E402
from hook import LEARN_FLAG, LEARN_LOG, RUN, bridge_ready, walkie_running  # noqa: E402

INSTALL = RUN / "install"            # vom Begleiter beim Start geschrieben
COLOR = bool(sys.stdout and sys.stdout.isatty()) and not os.environ.get("NO_COLOR")  # pythonw: None


def c(text, code):
    return f"\033[{code}m{text}\033[0m" if COLOR else str(text)


def bold(t):
    return c(t, "1")


def dim(t):
    return c(t, "2")


def accent(t):
    return c(t, "38;5;173")          # Claude-Orange


def die(msg, code=1):
    print(c("✗ ", "31") + msg, file=sys.stderr)
    sys.exit(code)


def ok(msg):
    print(c("✓ ", "32") + msg)


def install_dir():
    """Ordner der echten Installation (für Plugin-Kopien im Claude-Cache)."""
    try:
        d = Path(INSTALL.read_text(encoding="utf-8").strip())
        if (d / "walkie.py").exists():
            return d
    except OSError:
        pass
    return HERE


def resolve(key):
    """'announce' / 'WALKIE_ANNOUNCE' / 'answer-window' -> 'WALKIE_ANNOUNCE…'."""
    k = key.strip().upper().replace("-", "_")
    if not k.startswith("WALKIE_"):
        k = "WALKIE_" + k
    if k in S.BY_KEY:
        return k
    hits = [s.key for s in S.SCHEMA if k in s.key]
    if len(hits) == 1:
        return hits[0]
    die(f"Unbekannte Einstellung „{key}“" + (f" – meinst du {', '.join(hits)}?" if hits else
                                             " – siehe `walkie list`"))


def show(s, value):
    if s.type == "bool":
        return c("an", "32") if value else dim("aus")
    if s.type == "choice":
        return dict(s.choices).get(value, value)
    if s.type == "json":
        return json.dumps(value, ensure_ascii=False)
    if value in ("", None):
        return dim("Standard")
    return str(value)


def restart_note(s):
    if s.restart and walkie_running():
        print(dim("  greift nach Neustart: walkie restart"))


# ------------------------------------------------------------------ Einstellungen
def cmd_list(args):
    as_json = "--json" in args
    rest = [a for a in args if a != "--json"]
    group = rest[0].lower() if rest else None
    items = [s for g in S.GROUPS for s in S.SCHEMA if s.group == g
             and (not group or group in (s.group, S.GROUPS[s.group].lower()))]
    if as_json:
        out = {"config_file": str(S.CONFIG), "running": walkie_running(),
               "settings": [s.to_json(S.get(s.key)) for s in items],
               "key_actions": keymap.ACTIONS, "key_gestures": keymap.GESTURES}
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return
    last = None
    for s in items:
        if s.group != last:
            print("\n" + accent(bold(S.GROUPS[s.group])))
            last = s.group
        mark = dim(" ↻") if s.restart else ""
        short = s.key.removeprefix("WALKIE_").lower()
        print(f"  {s.title:<42} {show(s, S.get(s.key))}{mark}  {dim(short)}")
    print(dim(f"\n↻ = greift nach Neustart · Datei: {S.CONFIG}"))


def cmd_get(args):
    if not args:
        die("walkie get KEY")
    s = S.BY_KEY[resolve(args[0])]
    v = S.get(s.key)
    print(json.dumps(v, ensure_ascii=False) if s.type == "json" else
          ("1" if v is True else "0" if v is False else v))


def cmd_set(args):
    if len(args) < 2:
        die("walkie set KEY WERT")
    s = S.BY_KEY[resolve(args[0])]
    raw = " ".join(args[1:])
    if s.type == "choice":                       # auch Anzeigename/Nummer erlauben
        vals = [v for v, _ in s.choices]
        names = {t.lower(): v for v, t in s.choices}
        if raw not in vals:
            raw = names.get(raw.lower()) or next(
                (v for v, t in s.choices if raw.lower() in t.lower()), raw)
    if s.key == "WALKIE_VOICE":
        ensure_voice(raw)
    try:
        v = S.set(s.key, raw)
    except (ValueError, TypeError) as ex:
        die(str(ex))
    ok(f"{s.title}: {show(s, v)}")
    restart_note(s)


def cmd_reset(args):
    if not args:
        die("walkie reset KEY")
    s = S.BY_KEY[resolve(args[0])]
    v = S.reset(s.key)
    ok(f"{s.title}: {show(s, v)} (Standard)")
    restart_note(s)


# ------------------------------------------------------------------ Terminal-Menü (Pfeiltasten)
class Term:
    """Alternativer Bildschirm + cbreak-Modus; Tasten einzeln lesen."""
    KEYS = {"[A": "up", "[B": "down", "[C": "right", "[D": "left", "OA": "up", "OB": "down",
            "OC": "right", "OD": "left", "[H": "home", "[F": "end", "[5~": "pgup", "[6~": "pgdn",
            "[1~": "home", "[4~": "end"}

    def __enter__(self):
        import termios
        import tty
        self.fd = sys.stdin.fileno()
        self.saved = termios.tcgetattr(self.fd)
        sys.stdout.write("\033[?1049h\033[?25l")
        tty.setcbreak(self.fd)
        return self

    def __exit__(self, *_):
        import termios
        termios.tcsetattr(self.fd, termios.TCSADRAIN, self.saved)
        sys.stdout.write("\033[?25h\033[?1049l")
        sys.stdout.flush()

    def key(self):
        import select
        b = os.read(self.fd, 1)
        if b == b"\x1b":
            if not select.select([self.fd], [], [], 0.05)[0]:
                return "esc"
            seq = os.read(self.fd, 1)
            if seq in (b"[", b"O"):            # CSI/SS3 bis zum Endbyte lesen, nicht mehr
                while len(seq) < 8:
                    ch = os.read(self.fd, 1)
                    seq += ch
                    if 0x40 <= ch[0] <= 0x7E:
                        break
            return self.KEYS.get(seq.decode(errors="ignore"), "?")
        if b in (b"\r", b"\n"):
            return "enter"
        if b in (b"\x7f", b"\x08"):
            return "backspace"
        if b[0] >= 0xC0:                       # UTF-8 (ä, ö, ü …) vollständig lesen
            b += os.read(self.fd, 1 if b[0] < 0xE0 else 2 if b[0] < 0xF0 else 3)
        return b.decode(errors="ignore")

    def ask(self, prompt, value=""):
        """Zeile bearbeiten: ←→ Cursor, Enter übernehmen, Esc abbrechen (None)."""
        buf, pos = list(value), len(value)
        sys.stdout.write("\033[?25h")
        try:
            while True:
                line = "".join(buf)
                sys.stdout.write(f"\r\033[K{prompt}{line}" + (f"\033[{len(buf) - pos}D" if pos < len(buf) else ""))
                sys.stdout.flush()
                k = self.key()
                if k == "enter":
                    return line.strip()
                if k == "esc":
                    return None
                if k == "left":
                    pos = max(0, pos - 1)
                elif k == "right":
                    pos = min(len(buf), pos + 1)
                elif k == "home":
                    pos = 0
                elif k == "end":
                    pos = len(buf)
                elif k == "backspace" and pos:
                    del buf[pos - 1]
                    pos -= 1
                elif k == "\x15":                    # Strg+U: Zeile leeren
                    buf, pos = [], 0
                elif len(k) == 1 and k.isprintable():
                    buf.insert(pos, k)
                    pos += 1
        finally:
            sys.stdout.write("\033[?25l")


HINT = "↑↓ wählen · Enter ok · ←→ ändern · Esc/q zurück"


def menu(t, title, rows, sel=0, helps=None, status="", hint=HINT, lr=False):
    """Zeilen mit Pfeiltasten auswählen.

    Rückgabe (Index, "enter"|"left"|"right") oder None (zurück). Mit lr=False
    bedeutet → wie Enter und ← wie zurück."""
    import shutil
    sel = max(0, min(sel, len(rows) - 1))
    top = 0
    while True:
        height = shutil.get_terminal_size((80, 24)).lines
        view = max(3, height - 7 - title.count("\n"))
        top = min(max(top, sel - view + 1), sel)
        out = ["\033[H\033[2J" + accent(bold(title)), ""]
        for i in range(top, min(len(rows), top + view)):
            out.append((accent("❯ ") + c(rows[i], "1")) if i == sel else "  " + rows[i])
        if len(rows) > view:
            out.append(dim(f"  … {sel + 1}/{len(rows)}"))
        out.append("")
        h = (helps or [None] * len(rows))[sel]
        out.append(dim(h) if h else "")
        out.append(status or "")
        out.append(dim(hint))
        sys.stdout.write("\n".join(out))
        sys.stdout.flush()
        k = t.key()
        k = k.lower() if len(k) == 1 else k
        if k in ("up", "k"):
            sel = (sel - 1) % len(rows)
        elif k in ("down", "j"):
            sel = (sel + 1) % len(rows)
        elif k == "home":
            sel = 0
        elif k == "end":
            sel = len(rows) - 1
        elif k == "pgup":
            sel = max(0, sel - view)
        elif k == "pgdn":
            sel = min(len(rows) - 1, sel + view)
        elif k == "enter" or (k == "right" and not lr):
            return sel, "enter"
        elif k in ("left", "right") and lr:
            return sel, k
        elif k in ("esc", "q", "backspace") or (k == "left" and not lr):
            return None
        elif k.isdigit() and 1 <= int(k) <= len(rows):
            sel = int(k) - 1


TERMINALS = [  # (Programm, Argumente vor dem Befehl) – das erste vorhandene gewinnt
    ("kitty", ["--title", "Walkie", "-o", "remember_window_size=no",
               "-o", "initial_window_width=86c", "-o", "initial_window_height=30c"]),
    ("konsole", ["-e"]), ("gnome-terminal", ["--"]), ("xfce4-terminal", ["-x"]),
    ("x-terminal-emulator", ["-e"]), ("xterm", ["-e"]),
]


def open_menu_window():
    """Pfeiltasten-Menü in einem eigenen Terminalfenster (für /walkie in Claude Code)."""
    import shutil
    cmd = [sys.executable, str(install_dir() / "cli.py"), "settings"]
    for prog, pre in TERMINALS:
        if shutil.which(prog):
            subprocess.Popen([prog, *pre, *cmd], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
            ok("Einstellungsmenü geöffnet (eigenes Terminalfenster)")
            return
    die("Kein Terminal gefunden (kitty, konsole, gnome-terminal …) – walkie settings direkt starten")


def cmd_settings(args):
    """Interaktives Menü: Gruppe -> Einstellung -> Wert (Pfeiltasten + Enter)."""
    if "--window" in args:
        open_menu_window()
        return
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        die("Interaktives Menü braucht ein Terminal – sonst: walkie list / walkie set")
    try:
        import termios  # noqa: F401
    except ImportError:
        die("Pfeiltasten-Menü gibt es nur unter Linux/macOS – sonst: walkie list / walkie set")
    groups = list(S.GROUPS.items())
    rows = [g[1] for g in groups] + ["Tastenbelegung Kopfhörer", "Ende"]
    sel = 0
    try:
        with Term() as t:
            while True:
                r = menu(t, f"{S.get('WALKIE_NAME')} – Einstellungen", rows, sel,
                         hint="↑↓ wählen · Enter öffnen · Esc/q Ende")
                if r is None or r[0] == len(rows) - 1:
                    return
                sel = r[0]
                if sel == len(groups):
                    keys_menu(t)
                else:
                    group_menu(t, groups[sel][0])
    except KeyboardInterrupt:
        pass


def group_menu(t, group):
    items = [s for s in S.SCHEMA if s.group == group and s.type != "json"]
    width = max(len(s.title) for s in items) + 2
    sel, status = 0, ""
    while True:
        rows = [f"{s.title:<{width}} {show(s, S.get(s.key))}" + (dim(" ↻") if s.restart else "")
                for s in items]
        helps = [(s.help or "") + ("  (↻ greift nach Neustart)" if s.restart else "") for s in items]
        r = menu(t, S.GROUPS[group], rows, sel, helps, status, lr=True)
        if r is None:
            return
        sel, how = r
        status = edit(t, items[sel], how)


def _msg(text):
    return c("✓ ", "32") + text


def _restart(s):
    return dim("  · greift nach Neustart: walkie restart") if s.restart and walkie_running() else ""


def edit(t, s, how="enter"):
    """Wert ändern (Enter, ← oder →); liefert eine Statuszeile fürs Menü."""
    cur = S.get(s.key)
    try:
        if s.type == "bool":
            S.set(s.key, not cur)
            return _msg(f"{s.title}: {show(s, not cur)}") + _restart(s)
        if s.type == "choice":
            vals = [v for v, _ in s.choices]
            i = vals.index(cur) if cur in vals else 0
            if how == "enter":
                rows = [txt + (accent("  ●") if v == cur else "") for v, txt in s.choices]
                r = menu(t, s.title, rows, i, [s.help] * len(rows),
                         hint="↑↓ wählen · Enter übernehmen · Esc zurück")
                if r is None:
                    return ""
                v = vals[r[0]]
            else:
                v = vals[(i + (1 if how == "right" else -1)) % len(vals)]
            if s.key == "WALKIE_VOICE":
                sys.stdout.write("\033[H\033[2J")
                ensure_voice(v)
            S.set(s.key, v)
            return _msg(f"{s.title}: {show(s, v)}") + _restart(s)
        if how != "enter":
            if s.type in ("int", "float") and s.min is not None and s.max is not None:
                step = 1 if s.type == "int" else (round((s.max - s.min) / 20, 3) or 0.1)
                base = cur if isinstance(cur, (int, float)) else s.min
                v = min(s.max, max(s.min, base + (step if how == "right" else -step)))
                v = S.set(s.key, round(v, 3) if s.type == "float" else int(v))
                return _msg(f"{s.title}: {show(s, v)}") + _restart(s)
            return dim("Enter zum Bearbeiten")
        rng = f" ({s.min:g}–{s.max:g})" if s.min is not None else ""
        sys.stdout.write("\033[1A\r\033[K" + dim("Enter übernehmen · Esc abbrechen · leer = Standard") + "\n")
        a = t.ask(f"{s.title}{rng}: ", "" if cur is None else str(cur))
        if a is None or a == str(cur):
            return ""
        if a in ("", "-"):
            S.reset(s.key)
            return _msg(f"{s.title}: Standard") + _restart(s)
        return _msg(f"{s.title}: {show(s, S.set(s.key, a))}") + _restart(s)
    except (ValueError, TypeError) as ex:
        return c("✗ " + str(ex), "31")


# ------------------------------------------------------------------ Tasten
def keys_lines():
    m = S.get("WALKIE_KEYS")
    out = []
    for key in list(S.DEFAULT_KEYS) + [k for k in m if k not in S.DEFAULT_KEYS]:
        acts = m.get(key) or {}
        parts = [f"{keymap.GESTURES[g]}: {keymap.ACTIONS.get(acts[g], acts[g])}"
                 for g in keymap.GESTURES if g in acts]
        out.append(f"  {keymap.key_label(key):<12} {dim(key):<24} " + (" · ".join(parts) or dim("—")))
    return out


def keys_show():
    print(accent(bold("Tastenbelegung")) + dim("  (Taste · Geste → Aktion)"))
    print("\n".join(keys_lines()))
    print(dim("\nGesten: " + ", ".join(keymap.GESTURES) +
              "\nAktionen: " + ", ".join(keymap.ACTIONS)))


def keys_set(key, gesture, action):
    key = keymap.normalize(key.upper())
    if gesture not in keymap.GESTURES:
        die(f"Geste: {', '.join(keymap.GESTURES)}")
    if action not in keymap.ACTIONS:
        die(f"Aktion: {', '.join(keymap.ACTIONS)}")
    m = {k: dict(v) for k, v in S.get("WALKIE_KEYS").items()}
    m.setdefault(key, {})
    if action == "none":
        m[key].pop(gesture, None)
    else:
        m[key][gesture] = action
    S.set("WALKIE_KEYS", m)
    return f"{keymap.key_label(key)} {keymap.GESTURES[gesture]} → {keymap.ACTIONS[action]}"


def keys_learn(timeout=30):
    """Wartet auf eine Kopfhörertaste; None, wenn nichts kam."""
    if not walkie_running():
        die("Der Begleiter muss laufen, damit er die Tasten hört: walkie start")
    flag, log = LEARN_FLAG, LEARN_LOG
    log.write_text("", encoding="utf-8")
    flag.touch()
    print("Drück jetzt eine Taste am Kopfhörer – einmal, doppelt oder lang …")
    sys.stdout.flush()
    try:
        end = time.time() + timeout
        while time.time() < end:
            flag.touch()
            lines = log.read_text(encoding="utf-8").splitlines()
            if lines:
                ev = json.loads(lines[-1])
                print(f"Erkannt: {bold(keymap.key_label(ev['key']))} ({ev['key']}) · "
                      f"{bold(keymap.GESTURES[ev['gesture']])} ({ev['gesture']})")
                return ev
            time.sleep(0.2)
        return None
    finally:
        flag.unlink(missing_ok=True)


def keys_menu(t):
    sel, status = 0, ""
    while True:
        title = "Tastenbelegung\n\n" + "\n".join(keys_lines())
        r = menu(t, title, ["Taste anlernen …", "Auf Standard zurücksetzen", "Zurück"], sel,
                 status=status, hint="↑↓ wählen · Enter ok · Esc/q zurück")
        if r is None or r[0] == 2:
            return
        sel = r[0]
        if sel == 1:
            S.reset("WALKIE_KEYS")
            status = _msg("Tastenbelegung zurückgesetzt")
            continue
        if not walkie_running():
            status = c("✗ Der Begleiter muss laufen, damit er die Tasten hört: walkie start", "31")
            continue
        sys.stdout.write("\033[H\033[2J")
        ev = keys_learn()
        if ev is None:
            status = c("✗ Keine Taste erkannt. Ist der Kopfhörer verbunden?", "31")
            continue
        cur = (S.get("WALKIE_KEYS").get(keymap.normalize(ev["key"])) or {}).get(ev["gesture"], "none")
        acts = list(keymap.ACTIONS.items())
        i = next((n for n, (a, _) in enumerate(acts) if a == cur), 0)
        head = f"{keymap.key_label(ev['key'])} · {keymap.GESTURES[ev['gesture']]} – was soll passieren?"
        r = menu(t, head, [txt + (accent("  ●") if a == cur else "") for a, txt in acts], i,
                 hint="↑↓ wählen · Enter übernehmen · Esc abbrechen")
        status = _msg(keys_set(ev["key"], ev["gesture"], acts[r[0]][0])) if r else ""


def cmd_keys(args):
    sub = args[0] if args else "show"
    if sub == "show":
        keys_show()
    elif sub == "set" and len(args) == 4:
        ok(keys_set(*args[1:]))
    elif sub == "learn":
        if keys_learn() is None:
            die("Keine Taste erkannt. Ist der Kopfhörer verbunden?")
    elif sub == "reset":
        S.reset("WALKIE_KEYS")
        ok("Tastenbelegung zurückgesetzt")
    elif sub == "unlock":
        keys_unlock()
    else:
        die("walkie keys [show | set TASTE GESTE AKTION | learn | reset | unlock]")


def keys_unlock():
    """Linux: Kopfhörertasten für den angemeldeten Benutzer lesbar machen (udev-Regel)."""
    if not keymap.keys_need_unlock():
        ok("Kopfhörertasten sind schon freigeschaltet (oder hier nicht nötig)")
        return
    src = install_dir() / "extras" / "udev" / keymap.RULE
    cmd = keymap.unlock_command(src)
    if cmd is None:
        die("pkexec fehlt – einmalig von Hand:\n  " + keymap.unlock_hint(src))
    print(dim("Dein System fragt gleich nach deinem Passwort (einmalig, für die Kopfhörertasten) …"))
    if subprocess.run(cmd).returncode != 0 or keymap.keys_need_unlock():
        die("Nicht freigeschaltet (abgebrochen?). Von Hand:\n  " + keymap.unlock_hint(src))
    ok("Kopfhörertasten freigeschaltet – Kopfhörer einmal neu verbinden, falls sie nicht sofort gehen")


# ------------------------------------------------------------------ Stimmen & Figuren
def ensure_voice(name):
    if name not in S.VOICES:
        return
    model = S.VOICES[name][0]
    if not (install_dir() / "voices" / f"{model}.onnx").exists():
        print(dim(f"Stimme {model} wird geladen (~60 MB) …"))
        import fetch_assets
        fetch_assets.HERE = install_dir()
        fetch_assets.voices([model])


def cmd_voice(args):
    sub = args[0] if args else "list"
    if sub == "list":
        cur = S.get("WALKIE_VOICE")
        for name, (model, _) in S.VOICES.items():
            have = (install_dir() / "voices" / f"{model}.onnx").exists()
            print(("● " if name == cur else "  ") + name + ("" if have else dim("  (wird geladen)")))
    elif sub == "use" and len(args) > 1:
        cmd_set(["WALKIE_VOICE", " ".join(args[1:])])
    else:
        die("walkie voice [list | use NAME]")


def sprites_installed():
    out = []
    for base in ("figures", "sprites"):
        root = install_dir() / base
        if root.exists():
            out += sorted(d for d in root.iterdir() if (d / "AnimData.xml").exists())
    return out


def cmd_sprite(args):
    sub = args[0] if args else "installed"
    if sub == "installed":
        cur = S.sprite_dir().resolve()
        for d in sprites_installed():
            print(("● " if d.resolve() == cur else "  ") + d.name + dim(f"  {d}"))
    elif sub == "use" and len(args) > 1:
        p = Path(args[1]).expanduser()
        for base in ("figures", "sprites"):
            if not (p / "AnimData.xml").exists():
                p = install_dir() / base / args[1]
        if not (p / "AnimData.xml").exists():
            die(f"Kein Sprite-Ordner: {args[1]} (siehe walkie sprite installed)")
        S.set("WALKIE_SPRITE", "" if p.resolve() == S.DEFAULT_FIGURE.resolve()
              else str(p.resolve()))
        ok(f"Figur: {p.name}")
    elif sub == "import" and len(args) > 1:
        cmd_sprite_import(args[1], args[2] if len(args) > 2 else None)
    else:
        die("walkie sprite [installed | use ORDNER|NAME | import SHIMEJI.zip|ORDNER [NAME]]")


def cmd_sprite_import(src, name=None):
    """Shimeji-Paket umbauen nach sprites/NAME und gleich als Figur nehmen."""
    src = Path(src).expanduser()
    if not src.exists():
        die(f"Nicht gefunden: {src}")
    name = re.sub(r"[^\w-]+", "-", name or src.stem).strip("-").lower() or "shimeji"
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtGui import QGuiApplication
    app = QGuiApplication.instance() or QGuiApplication([])  # noqa: F841 – QImage braucht sie
    import shimeji
    try:
        frames = shimeji.read_frames(src)
        made, missing = shimeji.build(frames, install_dir() / "sprites" / name,
                                      name.replace("-", " ").title())
    except (ValueError, OSError, zipfile.BadZipFile) as ex:
        die(f"Kein Shimeji-Paket: {ex}")
    ok(f"{len(frames)} Bilder -> sprites/{name} ({', '.join(made)})")
    if missing:
        print(dim(f"  fehlende Bilder: {', '.join(map(str, missing))}"))
    cmd_sprite(["use", name])


# ------------------------------------------------------------------ Begleiter
def bridge_post(path):
    """POST an den lokalen Dienst der laufenden App (z. B. /quit). True bei Erfolg."""
    import urllib.request

    from hook import server_info
    info = server_info()
    if not info:
        return False
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{info['port']}{path}", data=b"{}",
                                     headers={"x-walkie-token": info["token"]}, method="POST")
        with urllib.request.urlopen(req, timeout=3):
            return True
    except Exception:  # noqa: BLE001
        return False


def cmd_sessions(_args):
    """Welche Claude-Sessions kennt der laufende Walkie gerade?"""
    import urllib.request

    from hook import server_info
    info = server_info()
    if not info or not walkie_running():
        die("Der Walkie läuft nicht: walkie start")
    req = urllib.request.Request(f"http://127.0.0.1:{info['port']}/sessions",
                                 headers={"x-walkie-token": info["token"]})
    with urllib.request.urlopen(req, timeout=3) as r:
        sessions = json.loads(r.read())["sessions"]
    if not sessions:
        print("Keine Session angemeldet. Läuft Claude Code mit dem Plugin? (/reload-plugins)")
    for sid, s in sorted(sessions.items(), key=lambda kv: -kv[1].get("ts", 0)):
        age = int(time.time() - s.get("ts", 0))
        print(f"  {bold(s.get('project') or '?'):<20} {dim(sid[:8])}  vor {age}s  "
              f"{dim((s.get('prompt') or '')[:60])}")


def cmd_terminal(_args):
    """Den Hauptagent im Standard-Terminal öffnen – oder nach vorne holen (dasselbe Gespräch)."""
    if not bridge_ready():
        cmd_start([])
    if not bridge_post("/terminal"):
        die("Der Walkie antwortet nicht: walkie doctor")
    ok("Terminal geöffnet")


def cmd_agents(_args):
    """Welcher Agent kann was mit dem Walkie (adapters.py)?"""
    import adapters
    print(adapters.matrix())
    print(dim(f"\nHauptagent: {S.get('WALKIE_AGENT')} · Zweitagent: {S.get('WALKIE_AGENT_2')}"))


def cmd_missed(args):
    """Was habe ich verpasst? Überblick über alle Sessions (--speak: auch vorlesen)."""
    import urllib.request

    from hook import server_info
    info = server_info()
    if not info or not walkie_running():
        die("Der Walkie läuft nicht: walkie start")
    q = "?speak=1" if "--speak" in args else ""
    req = urllib.request.Request(f"http://127.0.0.1:{info['port']}/digest{q}",
                                 headers={"x-walkie-token": info["token"]})
    with urllib.request.urlopen(req, timeout=90) as r:      # das Modell formuliert
        print(json.loads(r.read())["text"])


def choose_language(args):
    """Sprache einmal festlegen, bevor die Stimme geladen wird: --lang de|en, sonst im Terminal
    fragen (Vorschlag: Systemsprache, unter WSL die von Windows). Ohne Terminal und ohne
    --lang bleibt es bei „automatisch“."""
    from i18n import LANGS, system_lang
    code = None
    if "--lang" in args:
        i = args.index("--lang")
        code = args[i + 1].lower() if i + 1 < len(args) else ""
        if code not in LANGS:
            die(f"--lang: {', '.join(LANGS)}")
    elif S.raw_values().get("WALKIE_UI_LANG") in LANGS:
        return                                  # schon gewählt (erneutes Setup)
    elif sys.stdin is not None and sys.stdin.isatty():
        guess = system_lang()
        names = {"de": "Deutsch", "en": "English"}
        print(bold("Sprache / Language") + "  " + "  ".join(
            f"[{i + 1}] {names[c]}" for i, c in enumerate(LANGS)) + dim(f"  (Enter = {names[guess]})"))
        try:
            answer = input("> ").strip().lower()
        except EOFError:
            answer = ""
        code = guess
        for i, c in enumerate(LANGS):
            if answer in (str(i + 1), c, names[c].lower()):
                code = c
    if code:
        S.set("WALKIE_UI_LANG", code)          # Stimme und Erkennung folgen (settings.set)
        ok(f"{'Sprache' if code == 'de' else 'Language'}: {code} · {S.get('WALKIE_VOICE')}")


def cmd_setup(args):
    """Alles in einem Schritt: Python-Umgebung, Pakete, Stimme, Whisper-Modell, starten.
    Läuft auf Linux, macOS und Windows; braucht keine Adminrechte."""
    import paths
    root = install_dir()
    paths.HERE = root
    import uvboot
    if sys.version_info < (3, 10):
        # zu altes Python (z. B. macOS 3.9): uv holt ein passendes, nur für den Walkie
        uv = uvboot.ensure_uv()
        if uv and not os.environ.get("WALKIE_UV_REEXEC"):
            os.environ["WALKIE_UV_REEXEC"] = "1"
            r = subprocess.run([uv, "run", "--no-project", "--python", "3.12",
                                str(Path(__file__).resolve()), "setup", *args])
            sys.exit(r.returncode)
        die(f"Python 3.10 oder neuer nötig (gefunden: {sys.version.split()[0]}).\n"
            "  Windows: winget install Python.Python.3.12\n"
            "  macOS:   brew install python@3.12  (oder python.org)\n"
            "  Linux:   über die Paketverwaltung, z. B. sudo apt install python3 python3-venv")
    choose_language(args)
    venv = Path(os.environ.get("WALKIE_VENV") or paths.VENV)
    py = paths.venv_python(venv)
    step = lambda n, t: print(f"\n{accent(bold(f'[{n}/5]'))} {bold(t)}", flush=True)  # noqa: E731

    step(1, f"Python-Umgebung ({venv})")
    # uv: schneller, braucht kein python3-venv (Debian/Ubuntu) und keine Adminrechte.
    # Ohne uv (offline, GitHub gesperrt): der klassische Weg mit venv + pip.
    uv = uvboot.ensure_uv()
    if not py.exists():
        if uv:
            r = subprocess.run([uv, "venv", "--seed", "--python", sys.executable, str(venv)])
        else:
            r = subprocess.run([sys.executable, "-m", "venv", str(venv)])
        if r.returncode != 0 or not py.exists():
            die("Python-Umgebung lässt sich nicht anlegen. Linux: sudo apt install python3-venv")
    ok("bereit")

    step(2, "Pakete installieren (PyQt6, Whisper, Piper, miniaudio …) – "
            "rund 200 MB Download, dauert 1–3 Minuten")
    if uv:
        install = [uv, "pip", "install", "--python", str(py)]
    else:
        pip = [str(py), "-m", "pip", "--disable-pip-version-check"]
        subprocess.run([*pip, "install", "-q", "--upgrade", "pip"])
        # kein zweiter Satz aller Pakete im pip-Cache
        install = [*pip, "install", "--no-cache-dir", "--progress-bar", "on"]
    if subprocess.run([*install, "-r", str(root / "requirements.txt")]).returncode != 0 or \
            subprocess.run([*install, "--no-deps", "-r",
                            str(root / "requirements-nodeps.txt")]).returncode != 0:
        die("Pakete konnten nicht installiert werden (siehe oben). Internet da?")
    ok("installiert")
    if sys.platform.startswith("linux"):
        system_libraries(py, root)

    step(3, "Stimme laden")
    if "--no-assets" in args:
        print("  Übersprungen (--no-assets)")
    else:
        voice = S.get("WALKIE_VOICE")
        model = S.VOICES.get(voice, S.VOICES[S.DEFAULT_VOICE])[0]
        if subprocess.run([str(py), str(root / "fetch_assets.py"), "voices", model]).returncode:
            print(c("  ⚠ Stimme konnte nicht geladen werden. Vorlesen braucht diesen Download.", "33"))

    step(4, f"Spracherkennung laden (Whisper „{S.get('WALKIE_WHISPER')}“)")
    if "--no-assets" in args:
        print("  Übersprungen (--no-assets)")
    else:
        code = ("import sys; sys.path.insert(0, sys.argv[2]); "
                "from transcription import whisper_model; whisper_model(sys.argv[1]); print('ok')")
        if subprocess.run([str(py), "-c", code, S.get("WALKIE_WHISPER"), str(root)]).returncode:
            print(c("  ⚠ Whisper konnte nicht geladen werden. Die lokale Spracherkennung "
                    "braucht dieses Modell.", "33"))

    if sys.platform == "darwin":                  # optional: Mikro mit Echounterdrückung
        import audio
        if audio.build_mac_voicemic(root, log=print):
            ok("Mac-Mikrofon mit Echounterdrückung bereit (Einstellungen → experimentell)")

    install_launcher(root)
    install_app(root)
    step(5, "Prüfen und starten")
    if subprocess.run([str(py), str(root / "doctor.py"), "--allow-missing-agent"]).returncode:
        die("Einrichtung fehlgeschlagen. Die mit ✗ markierten Probleme oben beheben.")
    if "--no-start" not in args:
        # `walkie setup` heißt: einrichten – der Assistent öffnet sich nach dem Start wieder,
        # auch wenn er schon einmal abgeschlossen wurde (sonst sähe man nach setup nichts)
        if not os.environ.get("WALKIE_NO_WELCOME"):
            (RUN / "welcomed").unlink(missing_ok=True)
        if walkie_running():
            cmd_restart([])
        else:
            cmd_start([])
        print("\n" + bold("Walkie gestartet.") + " Der Walkie führt dich jetzt durch Mikro und Kopfhörer.\n"
              "Reden: Kopfhörer-Play, Klick auf die Figur oder Strg+Alt+Leertaste.")


def system_libraries(py, root):
    """Qt-/Audio-Systembibliotheken, die pip nicht mitbringt (z. B. libxcb-icccm4 unter WSL):
    ohne Passwort (root, CI) direkt installieren, im Terminal mit sudo nachfragen, sonst den
    Befehl nennen. Ohne sie startet die Figur nicht."""
    def check():
        r = subprocess.run([str(py), str(root / "sysdeps.py"), "--json"],
                           capture_output=True, text=True)
        try:
            return json.loads(r.stdout)
        except ValueError:
            return {"missing": [], "command": None}
    info = check()
    if not info["missing"]:
        return
    print(f"  Es fehlen Systembibliotheken: {', '.join(info['missing'])}")
    cmd = info.get("command")
    if not cmd:
        print(c("  ⚠ Bitte über die Paketverwaltung nachinstallieren.", "33"))
        return
    shown = "sudo " + " ".join(cmd)
    if os.geteuid() == 0:
        subprocess.run(cmd)
    elif shutil.which("sudo") and subprocess.run(["sudo", "-n", "true"],
                                                 capture_output=True).returncode == 0:
        subprocess.run(["sudo", "-n", *cmd])
    elif shutil.which("sudo") and sys.stdin.isatty():
        print(f"  Installiere sie jetzt (einmalig, fragt nach deinem Passwort):\n  {shown}")
        subprocess.run(["sudo", *cmd])
    else:
        print(c(f"  ⚠ Bitte einmal im Terminal ausführen:\n    {shown}", "33"))
        return
    if check()["missing"]:
        print(c(f"  ⚠ Noch nicht vollständig. Bitte selbst ausführen:\n    {shown}", "33"))
    else:
        ok("Systembibliotheken installiert")


def launcher_path():
    """Wo der Befehl `walkie` hinkommt: ~/.local/bin (Linux/macOS) bzw. der WindowsApps-Ordner,
    der unter Windows ab Werk im Suchpfad liegt."""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA")
        return Path(base) / "Microsoft" / "WindowsApps" / "walkie.cmd" if base else None
    return Path.home() / ".local" / "bin" / "walkie"


def install_launcher(root=None, quiet=False):
    """Den Befehl `walkie` einrichten (auch nach einer Installation übers Claude-Plugin, die
    keinen anlegt). Zeigt er schon auf diese Installation, passiert nichts."""
    root = Path(root or install_dir())
    dest = launcher_path()
    if dest is None:
        return None
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            text = f'@echo off\r\n"{root / "bin" / "walkie.cmd"}" %*\r\n'
            if not dest.exists() or dest.read_text(encoding="utf-8", errors="replace") != text:
                dest.write_text(text, encoding="utf-8", newline="")
        else:
            target = root / "bin" / "walkie"
            if dest.is_symlink() or dest.exists():
                if dest.resolve() == target.resolve():
                    return dest
                if not dest.is_symlink():
                    return None                   # fremde Datei: nicht anfassen
                dest.unlink()
            dest.symlink_to(target)
    except OSError as ex:
        if not quiet:
            print(dim(f"  Befehl `walkie` nicht eingerichtet: {ex}"))
        return None
    if not quiet:
        ok(f"Befehl `walkie` eingerichtet ({dest})")
        on_path = str(dest.parent) in os.environ.get("PATH", "").split(os.pathsep)
        if not on_path and sys.platform != "win32":
            print(dim(f"  {dest.parent} liegt nicht im Suchpfad. Einmal ergänzen, z. B.:\n"
                      f"    echo 'export PATH=\"$HOME/.local/bin:$PATH\"' >> ~/.bashrc"))
    return dest


def install_app(root=None, quiet=False):
    """App-Eintrag mit Icon (Startmenü/Desktop, ~/Applications/Walkie.app, App-Menü), siehe
    appentry.py. quiet: nur anlegen, falls er fehlt – beim Start, für ältere Installationen."""
    import appentry
    try:
        dest = appentry.install(root or install_dir(), refresh=not quiet, desktop=not quiet)
    except OSError as ex:
        if not quiet:
            print(dim(f"  App-Symbol nicht eingerichtet: {ex}"))
        return None
    if dest and not quiet:
        ok(f"App-Symbol eingerichtet ({dest})")
    return dest


def installed():
    """Ist die Python-Umgebung mit den Paketen des Walkies eingerichtet?"""
    import paths
    py = paths.python()
    if py == sys.executable and not any(paths.venv_python(v).exists() for v in paths.venvs()):
        return False
    r = subprocess.run([py, "-c", "import PyQt6.QtWidgets, miniaudio, numpy"],
                       capture_output=True)
    return r.returncode == 0


def cmd_default(_args):
    """`walkie` ohne alles: einrichten, falls nötig – sonst starten."""
    if bridge_ready():
        bridge_post("/show")                  # läuft schon: Figur nach vorne holen
        ok("Walkie läuft – die Figur ist wieder sichtbar. Einstellungen: walkie gui · Hilfe: walkie help")
        install_launcher(quiet=True)
        install_app(quiet=True)
        return
    if not installed():
        print(bold("Walkie ist noch nicht eingerichtet – das passiert jetzt einmalig."))
        cmd_setup([])
        return
    install_launcher(quiet=True)
    cmd_start([])


def wait_for_exit(pid, timeout=20):
    """Bis der Prozess pid beendet ist (Neustart nach einem Hänger, siehe walkie.py)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and pid_alive(pid):
        time.sleep(0.2)


def pid_alive(pid):
    if sys.platform == "win32":
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)            # QUERY_LIMITED_INFORMATION
        if not h:
            return False
        try:
            code = ctypes.c_ulong()
            return bool(k.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259
        finally:
            k.CloseHandle(h)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def kill_pid(pid):
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True)
    else:
        import signal
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass


def lock_pid():
    """PID der laufenden Instanz: aus server.json (die Brücke schreibt sie), sonst aus dem Lock
    (unter Windows ist dessen erstes Byte gesperrt und oft nicht lesbar)."""
    from hook import LOCK, server_info
    pid = (server_info() or {}).get("pid")
    if isinstance(pid, int) and pid > 0:
        return pid
    try:
        return int(Path(LOCK).read_text(encoding="ascii").strip() or 0) or None
    except (OSError, ValueError):
        return None


def cmd_start(_args):
    waiting = os.environ.pop("WALKIE_WAIT_PID", "")
    if waiting.isdigit():
        wait_for_exit(int(waiting))
    install_app(quiet=True)
    if bridge_ready():
        ok("läuft schon")
        return
    import paths
    paths.HERE = install_dir()
    process = None if walkie_running() else paths.launch("walkie.py")
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if bridge_ready():
            ok("gestartet")
            return
        if process and process.poll() not in (None, 0):
            break
        time.sleep(0.2)
    if sys.platform.startswith("linux"):
        r = subprocess.run([paths.python(), str(install_dir() / "sysdeps.py")],
                           capture_output=True, text=True)
        if r.returncode:
            die("Start fehlgeschlagen. " + r.stdout.strip())
    die(f"Start fehlgeschlagen – walkie doctor oder {RUN / 'walkie.log'} prüfen")


def note_in_log(msg):
    """Eine Zeile ins Log des Walkies – damit dort steht, wer ihn beendet hat."""
    try:
        with open(RUN / "walkie.log", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")
    except OSError:
        pass


def cmd_stop(_args):
    if not walkie_running():
        ok("läuft nicht")
        return
    note_in_log(f"beenden angefordert: walkie {' '.join(sys.argv[1:2]) or 'stop'} "
                f"(eltern-pid {os.getppid()})")
    requested = False
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if not requested:
            requested = bridge_post("/quit")    # beim Start kann server.json noch fehlen
        if not walkie_running():
            ok("beendet")
            return
        time.sleep(0.2)
    pid = lock_pid()
    if pid and pid != os.getpid() and pid_alive(pid):
        kill_pid(pid)                         # hängt (Figur eingefroren): hart beenden
        wait_for_exit(pid, 10)
        if not walkie_running():
            ok("beendet (hing – hart beendet)")
            return
    die(f"reagiert nicht – siehe {RUN / 'walkie.log'}")


def cmd_restart(args):
    cmd_stop(args)
    cmd_start(args)


def cmd_status(_args):
    print(f"Begleiter: {c('läuft', '32') if walkie_running() else dim('läuft nicht')}")
    print(f"Installation: {install_dir()}")
    print(f"Einstellungen: {S.CONFIG}")


def cmd_doctor(args):
    import paths
    paths.HERE = install_dir()
    sys.exit(subprocess.call([paths.python(), str(install_dir() / "doctor.py"), *args]))


def cmd_gui(args):
    import paths
    paths.HERE = install_dir()
    paths.launch("settings_gui.py", *(["--setup"] if "--setup" in args else []))
    ok("Einstellungsfenster geöffnet")


AGENT_GUIDE = """\
# Walkie per Terminal einstellen (für KI-Agents)

Der Walkie ist eine Figur auf dem Desktop, die Coding-Sessions ansagt, Freigaben
und Rückfragen per Stimme entgegennimmt und per Bluetooth-Kopfhörer bedient wird.
Alle Einstellungen gehen über das Kommando `walkie` (bzw. `python3 <repo>/cli.py`).

1. Zustand lesen:   walkie list --json
   -> "settings": [{key, title, help, type, value, default, choices, min, max, restart}]
   -> "key_actions"/"key_gestures": erlaubte Werte für die Tastenbelegung
2. Wert setzen:     walkie set KEY WERT        (KEY ohne WALKIE_ geht auch, z. B. announce)
   bool: 1/0, an/aus · choice: einer der "choices" · int/float: innerhalb min..max
3. Tasten:          walkie keys set TASTE GESTE AKTION
   TASTE z. B. PLAYPAUSE, NEXTSONG, PREVIOUSSONG · GESTE press|double|long
   Unbekannte Taste? `walkie keys learn` (blockiert bis zu 30 s, Nutzer drückt die Taste).
4. "restart": true -> danach `walkie restart` anbieten. Alles andere greift sofort.
5. Stimme:          walkie voice list / walkie voice use NAME (lädt fehlende Stimme)
   Figur:           walkie sprite installed / walkie sprite use NAME

Regeln: Frag nach, wenn der Wunsch mehrdeutig ist, biete die "choices" als Auswahl an,
ändere nur, was der Nutzer will, und bestätige danach kurz mit dem neuen Wert.
"""


def cmd_agent_guide(_args):
    print(AGENT_GUIDE)


def cmd_drafts(args):
    from dictations import Dictations
    store = Dictations(RUN)
    if args[:1] == ["clear"]:
        rows = store.clear()
        for row in rows:
            wav = row["text"].removeprefix("WAV: ")
            if wav != row["text"] and Path(wav).parent == Path(RUN):
                Path(wav).unlink(missing_ok=True)
        print(f"{len(rows)} Diktat(e) gelöscht.")
        return
    for row in store.drafts():
        print(f"[{row['session']}] {row['text']}")


COMMANDS = {
    "drafts": cmd_drafts,
    "settings": cmd_settings, "list": cmd_list, "get": cmd_get, "set": cmd_set,
    "reset": cmd_reset, "keys": cmd_keys, "voice": cmd_voice, "sprite": cmd_sprite,
    "sessions": cmd_sessions, "missed": cmd_missed, "agents": cmd_agents, "terminal": cmd_terminal, "setup": cmd_setup, "start": cmd_start, "stop": cmd_stop, "restart": cmd_restart, "status": cmd_status,
    "doctor": cmd_doctor, "gui": cmd_gui, "agent-guide": cmd_agent_guide,
}


def main(argv=None):
    import crashguard
    crashguard.safe_console()             # Windows-Konsole (cp1252): ✓ und „“ ohne Absturz
    argv = sys.argv[1:] if argv is None else argv
    # Plugin-Kopie im Claude-Cache -> an die echte Installation weiterreichen
    real = install_dir()
    if real != HERE and (real / "cli.py").exists() and not os.environ.get("WALKIE_CLI_FORWARDED"):
        os.environ["WALKIE_CLI_FORWARDED"] = "1"
        os.execv(sys.executable, [sys.executable, str(real / "cli.py"), *argv])
    if not argv:
        cmd_default([])                   # einfach `walkie`: einrichten oder starten
        return
    if argv[0] in ("-h", "--help", "help"):
        print(__doc__.strip())
        return
    fn = COMMANDS.get(argv[0])
    if fn is None:
        die(f"Unbekannter Befehl „{argv[0]}“ – walkie help")
    fn(argv[1:])


if __name__ == "__main__":
    main()
