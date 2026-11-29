"""Wohin mit einem gesprochenen Satz, wenn keine Frage offen ist?

route(text, sessions) -> ("session", sid) oder ("self", None)
  1. Projektname genannt („sag dem Shop …“, „an api: …“) -> diese Session
  2. keine aktive Session -> selbst antworten
  3. sonst entscheidet ein kleines Modell (Haiku) anhand der Sessions (Projekt, letzte Frage/
     Antwort) – bei Fehler/Zeitüberschreitung: zuletzt aktive Session
ask_self(text) -> Antwort des Walkies selbst (eigene, durchgehende Claude-Unterhaltung).
"""
import json
import os
import re
import subprocess
import sys
import time
from difflib import SequenceMatcher
from pathlib import Path

ROUTE_PROMPT = """You are the dispatcher of a voice assistant for programmers. The user said
something through a headset. Speech recognition may mishear words: interpret generously. The user
may speak any language; write "message" in the user's language.

Running coding-agent sessions (JSON):
{sessions}
("window_in_front": the user is looking at this session's window right now – what they say
usually belongs to it: a task, a follow-up or dictated text for it. Only when they clearly address
you, another session or want something else (overview, new session) does it go elsewhere.
"agent": the coding agent running in that session. The user may name it to pick the session;
speech recognition often twists the names, e.g. "Agi", "AGY", "A G Y" or "Anti Gravity" for
Antigravity, "Codecs" for Codex, "Cloud" for Claude.)
("read_aloud": what the assistant last read aloud to the user from that session, an answer or a
question, "read_aloud_to_user_s_ago" seconds ago. The user often reacts to what they just heard.
"just_opened_empty": the user just had this session opened without a task – their next task
usually belongs to it.)

Your own conversation with the user (you, the assistant, answer small talk and general questions
yourself): {own}
("walkie_terminal" on a session: the terminal window the user opened from you for your main
agent – a normal session like the others.)

Project folders WITHOUT a running session: {folders}
Project folders WITH a running session (a NEW session there only on explicit request, e.g. "a
second session in walkie"): {busy_folders}
Direct mode: {direct}
Agents: primary {primary}; secondary {secondary}
Hint from fast name/folder matching (can be wrong; a name in the sentence does not mean the
sentence is addressed to that session): {hint}

The user said: "{text}"

Targets:
- "<session id>": work for one of the running sessions (code, files, commands, questions about
  what it is working on, answers to its last question).
- "new": ONLY when the user explicitly wants a new, another or separate session or window to be
  opened (any wording, any language, any grammatical person: "open a new session", "I'll open a
  new session and ...", "let's do that in another window"); then set "explicit": true. A new
  topic alone is no reason. Add "agent": "secondary" only when the user explicitly names the
  secondary agent for it; otherwise "agent": "primary". A task the user explicitly gives to the
  secondary agent by name ("ask <secondary agent> to ...") goes to a running session of that
  agent (see "agent") when one fits; only when none runs, it is "new" with "explicit": true and
  "agent": "secondary". With secondary "none", never
  use "secondary". If the
  sentence belongs to one of the project folders without a session (speech recognition twists
  names, e.g. "shop front end" for "shop-frontend"), answer "new" with "folder": "<folder name>".
  An explicitly requested new or second session in a folder WITH a running session is also
  "new" with "explicit": true and that "folder".
- "overview": the user wants to hear how things stand instead of giving work: what happened or
  what they missed, which sessions are done, working or waiting for them, the state or progress
  of one session or of the whole project – in any wording and language, also very short ones.
  "message": what exactly they want to know, in their words (a quick update, one project,
  details, a full status). Status questions about one session (is it done, is it waiting, how
  far is it) are "overview" too: the assistant knows its state and last answer. Only when the
  user wants the session itself to explain, check, change or do something does it go to that
  session.
- "self": small talk, short knowledge or research questions (the assistant can search the web).
  If you can answer it well right away without the web or current data (small talk, a sound or
  microphone check, a general knowledge question), also give the spoken answer in "reply": at
  most 4 short sentences, natural, in the user's language, no markdown. Otherwise "reply": "".
  For questions about how the assistant itself works always "reply": "" – it answers from its
  manual, you do not have it.
  Questions about how to USE the voice assistant itself (how to end a recording,
  what a button does, how to change a setting, why it behaved a certain way) are "self" too: it
  knows its own manual. Only feedback, bug reports and change requests about the assistant go to
  a session – the one working on the assistant's own code (project named like the assistant,
  e.g. "walkie"), otherwise the session "in_conversation" (the user is probably developing or
  testing it there). NOT a task or research request right
  after the user had a session opened empty ("just_opened_empty"): they opened it for exactly
  that work, so it goes to that session.
- "show": the user only wants to SEE a session's window (bring it to the front); nothing is
  sent. "session": its id, or "" for the session of the current conversation.
- "direct": the user wants everything they say from now on to go to one session only.
  "session": its id; "message": a task said in the same breath, otherwise "".
- "direct_end": direct mode is active and the user wants you to decide the target again.
- "ask": several sessions fit similarly well and the conversation does not help either: do NOT
  guess, "options": the 2-3 best session ids, and "labels": for each id a short spoken name of
  2-5 words in the user's language that tells the sessions apart by what they are about (e.g.
  "the gift ideas", "the walkie review"), never the project name alone if they share it.
- "unclear": the speech makes no recognizable sense (speech recognition garbage, only filler
  words, a broken fragment, a lone word or file name). Nothing is sent. A complete, understandable
  sentence is NEVER "unclear", even when it is only a remark, an impression or feedback and asks
  for nothing: route it by the rules below (feedback about the assistant, its speed or its
  understanding goes to the session "in_conversation", otherwise to the session the user
  addressed last).

Rules:
- Short reactions without a topic of their own ("ok, let's do it", "yes", "go ahead", "and
  what else?", "tell me more") continue the conversation the user was in MOST RECENTLY: compare
  "said_s_ago" of your own conversation with "read_aloud_to_user_s_ago" / "addressed_by_user_s_ago"
  of the sessions. If you yourself spoke last (e.g. you suggested something or asked), it is
  "self"; if a session was read aloud last or is "in_conversation", it goes to that session.
- A new everyday topic (weather, news, small talk, a general knowledge question) is "self",
  even right after working with a session. A new piece of WORK (code, a project, files) that fits
  no running session's topic goes to the session the user addressed last – unless they ask for a
  new session; if two or more sessions or a new session seem equally plausible, use "ask".
- Mentioning is not addressing. If a project name only occurs ("before I do X", "afterwards I
  test X", "like in X"), the sentence stays with the session that is "in_conversation". It goes
  to another session only if the user addresses it or gives it a task ("ask X ...", "tell X
  ...", "X should ..."). Sentences about the test itself, about the assistant, or feedback ("I
  heard nothing", "that worked") belong to the current conversation.
- Most important: if the sentence has a topic of its own, it belongs to the session whose
  "topic" (what it was started for) fits. That counts more than anything else; "last_prompt"
  can mislead. Only short follow-ups WITHOUT a topic of their own ("read that to me", "do it
  like that") go to the session that is "in_conversation". Otherwise, when in doubt, to the
  session the user addressed last ("self" only for clearly general questions or small talk,
  never for instructions or answers to a session's question).
- In direct mode everything goes to the direct session, unless the user clearly wants "show",
  "direct_end" or "direct" to another session.

"message": what the user wants from the target, as a clear instruction or question in the
user's words and language, without filler, without meta talk about testing, dictation or the
routing itself (drop e.g. "open a new session for this"), with obvious mishearings fixed
(project names, technical terms). Invent nothing and drop nothing of substance; when unsure,
stay close to the wording. For "new": when the user only asks to open a session and gives no
task for it, "message" is "" (the session then opens empty, waiting for the user).

Answer ONLY with JSON, e.g. {{"target": "<session-id>", "message": "..."}},
{{"target": "new", "explicit": true, "message": "..."}},
{{"target": "new", "folder": "<folder>", "message": "..."}},
{{"target": "self", "message": "...", "reply": "..."}},
{{"target": "overview", "message": "..."}},
{{"target": "show", "session": "<id>"}}, {{"target": "direct", "session": "<id>", "message": ""}},
{{"target": "direct_end"}},
{{"target": "ask", "options": ["<id>", "<id>"], "labels": {{"<id>": "..."}}, "message": "..."}} or
{{"target": "unclear"}}"""

SELF_SYSTEM = (
    "Du bist {name}, ein kleiner Begleiter auf dem Desktop, mit dem man per Kopfhörer spricht. "
    "Deine Antworten werden vorgelesen: kurz (höchstens 4 Sätze), natürlich, in der Sprache des Nutzers, ohne "
    "Markdown, ohne Links. Für aktuelle Fragen suchst du im Web und fasst "
    "das Wichtigste zusammen. Nur die Antwort selbst – keine Bemerkungen über Quellen-Formate, "
    "Werkzeuge oder deine Arbeitsweise. "
    "Du führst keine Befehle aus, öffnest keine Programme oder Sessions und änderst keine "
    "Dateien – das erledigt der Walkie selbst; antworte einfach. "
    "Die Spracherkennung kann sich verhört haben – deute unklare Wörter sinnvoll. "
    "Laufende Coding-Sessions des Nutzers: {sessions}"
)


AGENT_NAMES = {"claude": "Claude Code", "codex": "Codex", "antigravity": "Antigravity",
               "gemini": "Gemini CLI"}


def _words(text):
    return re.findall(r"[\wäöüß-]+", text.lower())


def by_name(text, sessions):
    """Session, deren Projektname (oder ein Teil davon) im Satz vorkommt."""
    words = _words(text)
    best, score = None, 0.0
    for sid, s in sessions.items():
        name = (s.get("project") or "").lower()
        if len(name) < 3:
            continue
        parts = [p for p in re.split(r"[-_. ]+", name) if len(p) >= 3] + [name]
        for w in words:
            for p in parts:
                r = SequenceMatcher(None, w, p).ratio()
                if r > score:
                    best, score = sid, r
    return best if score >= 0.85 else None


def label(sid, sessions):
    """Sprechbarer Name einer Session: Projekt, bei Gleichnamigen plus Thema
    („Home, Energieeinstellungen“)."""
    s = sessions.get(sid, {})
    name = s.get("project") or "Claude"
    same = [k for k, v in sessions.items() if (v.get("project") or "Claude") == name]
    topic = (s.get("first_prompt") or s.get("prompt") or "").strip()
    if len(same) > 1 and topic:
        words = re.findall(r"[\wäöüÄÖÜß-]+", topic)[:5]
        return f"{name}, {' '.join(words)}"
    return name


def _standard_dirs(home):
    """Names of the user's standard folders (Desktop, Downloads ...) in any locale: the OS
    defaults plus the localized XDG user dirs (~/.config/user-dirs.dirs)."""
    names = {"Desktop", "Documents", "Downloads", "Music", "Pictures", "Public", "Templates",
             "Videos", "Movies", "Library", "Applications", "OneDrive"}
    try:
        cfg = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "user-dirs.dirs"
        for line in cfg.read_text(encoding="utf-8").splitlines():
            m = re.match(r'\s*XDG_\w+_DIR="?\$HOME/([^"/]+)', line)
            if m:
                names.add(m.group(1))
    except OSError:
        pass
    return names


def claude_in_wsl():
    """Windows: Läuft Claude Code beim Nutzer in WSL? Ja, wenn im Menü „Claude in WSL“ gewählt
    ist oder es unter Windows gar kein `claude` gibt (und in WSL eins). Dann öffnen neue
    Claude-Sessions dort und die Projektordner liegen im WSL-Home. Sonst (und außerhalb von
    Windows) nie."""
    import shutil

    import settings
    if sys.platform != "win32" or not wsl_claude_ok():
        return False
    return (settings.get("WALKIE_BRAIN") == "claude-wsl" or not shutil.which("claude")
            or claude_home() == "wsl")


def claude_home():
    """Wo die Claude-Sessions des Nutzers zuletzt liefen: "wsl", "windows" oder "" (unbekannt).
    Der Walkie merkt es sich an ihren Ordnern (remember_claude_home) – unabhängig davon,
    welches Denkmodell gewählt ist."""
    from hook import RUN
    try:
        return (RUN / "claude-home").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def remember_claude_home(cwd):
    from hook import RUN
    home = "wsl" if str(cwd).startswith("/") else "windows"
    if home != claude_home():
        try:
            RUN.mkdir(parents=True, exist_ok=True)
            (RUN / "claude-home").write_text(home, encoding="utf-8")
        except OSError:
            pass


_wsl_dirs = None


def wsl_project_dirs():
    """Ordner im WSL-Home (als POSIX-Pfade, wie die Sessions dort sie melden). Einmal gelesen."""
    global _wsl_dirs
    if _wsl_dirs is None:
        from pathlib import PurePosixPath
        _wsl_dirs = []
        try:
            r = _run(["wsl.exe", "-e", "sh", "-c",
                      'for d in "$HOME"/*/; do printf "%s\\n" "${d%/}"; done'],
                     capture_output=True, timeout=20, stdin=subprocess.DEVNULL)
            _wsl_dirs = [PurePosixPath(x) for x in (r.stdout or "").splitlines()
                         if x.startswith("/") and not PurePosixPath(x).name.startswith(".")]
        except (OSError, subprocess.SubprocessError):
            pass
    return list(_wsl_dirs)


def project_dirs():
    """Projektordner, die der Nutzer nennen könnte: Ordner im Home (nicht versteckt) und
    alles, worin schon einmal eine Claude-Session lief – unter Windows mit Claude in WSL auch
    die Ordner im WSL-Home."""
    if claude_in_wsl():
        # gleicher Name in WSL und unter Windows (z. B. „walkie“): der WSL-Ordner, dort lebt Claude
        wsl = wsl_project_dirs()
        names = {d.name.lower() for d in wsl}
        return sorted(wsl + [d for d in _local_project_dirs() if d.name.lower() not in names],
                      key=str)
    return _local_project_dirs()


def _local_project_dirs():
    home = Path.home()
    standard = {n.lower() for n in _standard_dirs(home)}
    dirs = {d for d in home.iterdir() if d.is_dir() and not d.name.startswith(".")
            and d.name.lower() not in standard} if home.is_dir() else set()
    projects = home / ".claude" / "projects"
    if projects.is_dir():
        for p in projects.iterdir():                 # "-home-anna-shop" -> Pfad
            guess = Path("/" + p.name.lstrip("-").replace("-", "/"))
            for cand in (guess, home / p.name.split(home.name + "-", 1)[-1]):
                if cand.is_dir() and cand != home:
                    dirs.add(cand)
    return sorted(dirs)


def by_folder(text, dirs=None):
    """Projektordner, der im Satz genannt wird („am Musik-Widget weiterarbeiten“)."""
    words = _words(text)
    grams = words + [" ".join(words[i:i + 2]) for i in range(len(words) - 1)]
    best, score = None, 0.0
    for d in dirs if dirs is not None else project_dirs():
        name = d.name.lower().replace("_", "-")
        if len(name) < 4:
            continue
        spoken = name.replace("-", " ")
        for g in grams:
            r = SequenceMatcher(None, g.replace("-", " "), spoken).ratio()
            if r > score:
                best, score = d, r
    return best if score >= (0.72 if best and "-" in best.name else 0.85) else None


def latest(sessions):
    """Die Session, die der Nutzer zuletzt angesprochen hat (nicht: zuletzt gearbeitet)."""
    if not sessions:
        return None
    return max(sessions, key=lambda k: (sessions[k].get("user_ts", 0), sessions[k].get("ts", 0)))


ANSWER_PROMPT = """You interpret a spoken answer the user gave to a voice assistant. The user
may speak any language. Speech recognition can mishear words: interpret generously, by meaning.

Situation (JSON): {situation}
The user said: "{text}"

Rules by "kind":
- "permission": a coding agent asks to run a tool. "allow" only for clear consent. "deny" when
  the user refuses, objects, or consents only with a reservation or condition ("yes, but not
  now" is deny); put any instruction or alternative the user gave into "message", in the user's
  words. "unclear" for anything else (hesitation, filler, unrelated speech).
- "question": the user picks from "options". "values": the chosen options, copied exactly from
  "options", recognised by name, misheard name, position ("the second one") or meaning; with
  "multi": false at most one. If the user answers with something that is not an option, use
  "values": [] and put the answer in the user's words into "other". "cancel" when the user wants
  to drop the question altogether. "unclear" for empty or meaningless speech.
- "reply": the agent asked the user an open question. "pass" ONLY when the user explicitly
  declines to answer by voice (wants to skip it, or says they will answer at the computer);
  "reply" otherwise, including any statement about what to do or when ("let's test it first",
  "not yet", "later"): the agent must hear it. "unclear" for empty or meaningless speech.
- "permission" with "confirmation_code": a critical command. "allow" ONLY when the user clearly
  says this exact number as a confirmation (digits, number words in any language, or digit by
  digit), and then also set "code_said": true. Consent without the number, or with another
  number, is "unclear". Refusal is "deny" as usual.
- "permission" and "question": "repeat" only when the user asks to hear the question or its
  options again ("which options?", "say that again"). A question about the content itself is
  not "repeat".
- "reply": a question back or confusion about the content is a "reply" (the agent explains it).

Allowed decisions: "permission" -> allow, deny, unclear, repeat; "question" -> answer, cancel,
unclear, repeat; "reply" -> reply, pass, unclear.

Answer ONLY with JSON:
{{"decision": "...", "values": [], "other": "", "message": "", "code_said": false}}"""


def judge_answer(situation, text, env=None, cwd=None, model="haiku", log=lambda m: None):
    """Ask the model what a spoken answer means. Returns the parsed JSON dict, None on failure."""
    try:
        out = ask_model(ANSWER_PROMPT.format(situation=json.dumps(situation, ensure_ascii=False),
                                             text=text.replace('"', "'")),
                        env, cwd, 20, claude_model=model, log=log)
        got = json.loads(re.search(r"\{.*\}", out, re.S).group(0))
        log(f"answer model: {got}")
        return got
    except Exception as ex:  # noqa: BLE001
        log(f"answer model: {ex}")
        return None


# Denken über eine offene Session (bridge.Bridge): vom Walkie gesetzt. THINK(prompt, model,
# timeout) -> Text; CAN_THINK() -> ruft gerade eine Session mit denkfähigem Plugin ab?
THINK = None
CAN_THINK = None

BRAIN_BINS = {"claude": ("WALKIE_CLAUDE_BIN", "claude"), "codex": ("WALKIE_CODEX_BIN", "codex"),
              "antigravity": ("WALKIE_AGY_BIN", "agy"), "gemini": ("WALKIE_GEMINI_BIN", "gemini")}


def brain_bin(brain):
    var, default = BRAIN_BINS[brain]
    return os.environ.get(var) or default


def brains(env=None):
    """Which CLIs think for the Walkie, in order: with WALKIE_BRAIN=auto the primary agent's
    first, then every other installed one (Claude, Codex, Antigravity, Gemini). Without Claude
    Code, e.g. on a Windows machine with only `agy`, the Walkie still routes and answers."""
    import shutil

    import settings
    pref = settings.get("WALKIE_BRAIN")
    agent = settings.get("WALKIE_AGENT")
    second = settings.get("WALKIE_AGENT_2")
    order = ["claude", "codex", "antigravity", "gemini"]
    first = agent if agent in BRAIN_BINS else None
    if first:
        order.remove(first)
        order.insert(0, first)
    path = (env or os.environ).get("PATH")
    found = [b for b in order if shutil.which(brain_bin(b), path=path)]
    if wsl_claude_ok():
        # Windows: das Claude Code aus WSL, gleich nach einem Windows-Claude (das oft fehlt
        # oder nicht angemeldet ist) und vor den langsameren anderen
        found.insert(found.index("claude") + 1 if "claude" in found else 0, "claude-wsl")
    if THINK and CAN_THINK and CAN_THINK():
        # Eine offene Claude-Session denkt mit: schon angemeldet (auch, wenn nur die
        # Desktop-App installiert ist), ohne Programmstart – vor jedem Kommandozeilenprogramm
        found.insert(0, "session")
    # Im Menü gewählt: zuerst dieses – die anderen bleiben Ersatz, wenn es ausfällt
    if pref in found:
        found.remove(pref)
        found.insert(0, pref)
    # Zweitagent gleich als erster Ersatz (z. B. wenn beim ersten das Nutzungslimit erreicht ist)
    if second in found[1:]:
        found.remove(second)
        found.insert(1, second)
    return found


# Windows: Claude Code aus der WSL-Distribution. Login-Shell, damit ~/.local/bin im PATH ist.
WSL_CLAUDE = ["wsl.exe", "-e", "bash", "-lc", 'exec claude "$@"', "claude"]
_wsl_claude = None


def wsl_claude_ok():
    """Gibt es unter Windows ein Claude Code in WSL? Einmal geprüft (kostet ~1 s). Auf allen
    anderen Systemen und ohne WSL: False, ohne etwas zu starten."""
    global _wsl_claude
    if _wsl_claude is None:
        _wsl_claude = False
        import shutil
        if sys.platform == "win32" and shutil.which("wsl"):
            try:
                r = _run([*WSL_CLAUDE, "--version"], capture_output=True, timeout=30,
                         stdin=subprocess.DEVNULL)
                _wsl_claude = r.returncode == 0 and bool((r.stdout or "").strip())
            except (OSError, subprocess.SubprocessError):
                pass
    return _wsl_claude


BRAIN_PAUSE = 300                 # s: a failed brain (e.g. usage limit) is skipped this long
_brain_down = {}


def ask_model(prompt, env, cwd, timeout, claude_model=None, log=lambda m: None):
    """One prompt, one text answer, no tools – from the first brain that answers. A brain that
    just failed is tried last for BRAIN_PAUSE seconds, so every call does not wait for it."""
    import settings
    errors = []
    order = brains(env)
    order.sort(key=lambda b: _brain_down.get(b, 0) > time.time())    # stable: healthy first
    for brain in order:
        started = time.monotonic()
        try:
            if brain == "session":
                out = THINK(prompt, claude_model or settings.get("WALKIE_SUMMARY_MODEL"), timeout)
            elif brain == "codex":
                out = _codex(prompt, env, cwd, timeout, settings.get("WALKIE_CODEX_MODEL"))
            elif brain in ("antigravity", "gemini"):
                out = _print_mode(brain, prompt, env, cwd, timeout)
            else:
                out = _claude(["--model", claude_model or settings.get("WALKIE_SUMMARY_MODEL"),
                               "--tools", "", "--no-session-persistence",
                               # ohne Werkzeuge braucht es keine MCP-Server: ~1 s schnellerer Start
                               "--strict-mcp-config"], prompt, env, cwd,
                              timeout, launcher=WSL_CLAUDE if brain == "claude-wsl" else None)
            _brain_down.pop(brain, None)
            log(f"{brain}: {time.monotonic() - started:.1f} s")
            return out
        except Exception as ex:  # noqa: BLE001 – next brain
            log(f"{brain}: {ex}")
            errors.append(f"{brain}: {ex}")
            _brain_down[brain] = time.time() + BRAIN_PAUSE
    raise RuntimeError("; ".join(errors) or "no model: install claude, codex, agy or gemini")


def _codex_bin():
    return brain_bin("codex")


def _run(argv, **kw):
    """subprocess.run with the program resolved through PATH/PATHEXT: npm installs `claude`,
    `codex` and `gemini` as .cmd shims on Windows, which CreateProcess does not find by name."""
    import shutil
    exe = shutil.which(argv[0], path=(kw.get("env") or os.environ).get("PATH")) or argv[0]
    env = dict(kw.pop("env", None) or os.environ)
    env["WALKIE_HOOK_QUIET"] = "1"       # the agent's global Walkie hooks stay silent
    import paths
    kw.update(paths.no_window())          # Windows: no empty console window per call
    return subprocess.run([exe, *argv[1:]], env=env, encoding="utf-8", errors="replace", **kw)


def _agy_model(brain):
    """Antigravity: im Menü gewähltes Modell fürs Denken (leer = agys Standard)."""
    import settings
    model = settings.get("WALKIE_AGY_MODEL").strip() if brain == "antigravity" else ""
    return ["--model", model] if model else []


def _print_mode(brain, prompt, env, cwd, timeout):
    """Antigravity (`agy -p`) and Gemini CLI (`gemini -p`): one prompt, plain text answer."""
    r = _run([brain_bin(brain), "-p", prompt, *_agy_model(brain)], capture_output=True,
             timeout=timeout,
             env=env, cwd=cwd, stdin=subprocess.DEVNULL)
    out = (r.stdout or "").strip()
    if r.returncode != 0 or not out:
        lines = [ln for ln in (r.stderr or r.stdout or "").splitlines() if ln.strip()]
        raise RuntimeError((lines[-1] if lines else f"exit {r.returncode}")[:200])
    return out


def _codex(prompt, env, cwd, timeout, model):
    """codex exec, read-only, without hooks or saved session; the answer comes from -o."""
    import tempfile
    fd, out = tempfile.mkstemp(suffix=".txt", prefix="walkie-codex-")
    os.close(fd)
    try:
        r = _run([_codex_bin(), "exec", "-m", model, "-s", "read-only",
                  "--skip-git-repo-check", "--ephemeral", "--color", "never",
                  "-c", "notify=[]", "-c", 'model_reasoning_effort="low"',
                  "-o", out, "-"],
                 input=prompt, capture_output=True, timeout=timeout, env=env, cwd=cwd)
        answer = Path(out).read_text(encoding="utf-8").strip()
        if r.returncode != 0 or not answer:
            lines = [ln for ln in (r.stderr or r.stdout).splitlines() if ln.strip()]
            raise RuntimeError((lines[-1] if lines else f"exit {r.returncode}")[:200])
        return answer
    finally:
        Path(out).unlink(missing_ok=True)


NEWER_FLAGS = {"--tools": 1, "--no-session-persistence": 0, "--strict-mcp-config": 0,
               "--disable-slash-commands": 0}   # Flag -> Anzahl Werte
# The Walkie's own model calls need no MCP servers, skills or slash commands. Connecting the
# user's MCP servers alone costs 1.5-4 s per call (measured with claude 2.1).
LEAN = ["--strict-mcp-config", "--disable-slash-commands"]


def _without_newer_flags(args):
    out, skip = [], 0
    for a in args:
        if skip:
            skip -= 1
            continue
        if a in NEWER_FLAGS:
            skip = NEWER_FLAGS[a]
            continue
        out.append(a)
    return out


def _claude(args, prompt, env, cwd, timeout, launcher=None):
    args = [*args, *LEAN]
    cmd = launcher or [brain_bin("claude")]
    r = _run([*cmd, "-p", *args], input=prompt, capture_output=True,
             timeout=timeout, env=env, cwd=cwd)
    err = (r.stderr or r.stdout or "").strip()
    if r.returncode != 0 and "unknown option" in err and _without_newer_flags(args) != args:
        # ältere Claude-Code-Versionen (z. B. 1.0.x unter Windows) kennen nicht alle Flags
        r = _run([*cmd, "-p", *_without_newer_flags(args)], input=prompt,
                 capture_output=True, timeout=timeout, env=env, cwd=cwd)
        err = (r.stderr or r.stdout or "").strip()
    if r.returncode != 0:
        raise RuntimeError(err[:200])
    return r.stdout


FOLLOW_UP_S = 180          # so lange gilt „wir reden gerade mit Session X“


def route(text, sessions, env=None, cwd=None, model="haiku", log=lambda m: None, last=None):
    """-> ("session", sid) · ("new", None|ordner) · ("self", None) · ("ask", [sid, …])
    · ("unclear", None). Wie understand(), nur ohne aufgeräumten Auftrag."""
    kind, target, _msg = understand(text, sessions, env, cwd, model, log, last)
    if kind == "ask" and isinstance(target, dict):
        target = target["options"]
    return kind, target


def understand(text, sessions, env=None, cwd=None, model="haiku", log=lambda m: None, last=None,
               direct=None, agents=("Claude Code", None), history=False, own=None):
    """Understand speech instead of forwarding it blindly: -> (kind, target, task).
    kind: session · new · self · overview · show · direct · direct_end · ask · unclear. One model call
    decides by the rules in ROUTE_PROMPT, in any language. Names and folders are only hints; if
    the model fails, the fast name/folder matching decides. last = (sid, ts) of the session the
    user addressed last; direct = session id of an active direct mode; agents = (primary label,
    secondary label or None). kind "new_secondary": a new session for the secondary agent.
    own = (what the assistant itself last said, ts) – its own conversation, so a short "ok, let's
    do it" right after it spoke stays with it instead of going to a session."""
    # Auch ohne laufende Session das Modell fragen: „öffne eine neue Session …“ oder ein
    # Projektordner muss erkannt werden, sonst antwortet der Walkie selbst darauf
    direct = direct if direct in sessions else None
    by_n = by_name(text, sessions)
    folder = by_folder(text)
    running = [k for k, v in sessions.items() if folder is not None and v.get("cwd") == str(folder)]
    thread = last[0] if last and last[0] in sessions and time.time() - last[1] < FOLLOW_UP_S \
        else None

    def fast():                                       # without model: names and folders only
        if not sessions and folder is None:
            return "self", None
        if direct:
            return "session", direct
        if by_n:
            return "session", by_n
        if folder is not None:
            return ("session", running[0]) if running else ("new", str(folder))
        return "session", thread or latest(sessions)

    hint = (f"session {by_n}" if by_n else
            f"project folder {folder.name}" + (f" (session {running[0]})" if running else
                                               " (no session)")
            if folder is not None else "none")
    brief = {k: {"agent": AGENT_NAMES.get(v.get("agent") or "claude", v.get("agent")),
                 "project": v.get("project"), "window_title": v.get("title") or "",
                 "topic": (v.get("first_prompt") or "")[:160],
                 "last_prompt": (v.get("prompt") or "")[:160],
                 "last_answer": (v.get("text") or "")[-200:],
                 "addressed_by_user_s_ago": int(time.time() - v.get("user_ts", v.get("ts", 0))),
                 "read_aloud_to_user_s_ago": (int(time.time() - v["read_aloud_ts"])
                                              if v.get("read_aloud_ts") else None),
                 "read_aloud": (v.get("read_aloud") or "")[-300:],
                 "in_conversation": k == thread,
                 **({"window_in_front": True} if v.get("in_front") else {}),
                 **({"walkie_terminal": True} if v.get("walkie_terminal") else {}),
                 **({"just_opened_empty": True} if v.get("just_opened") else {})}
             for k, v in sessions.items()}
    try:
        busy = {v.get("cwd") for v in sessions.values()}
        dirs = {d.name: str(d) for d in project_dirs()}
        free = {n: d for n, d in dirs.items() if d not in busy}
        taken = {n: d for n, d in dirs.items() if d in busy}
        out = ask_model(ROUTE_PROMPT.format(sessions=json.dumps(brief, ensure_ascii=False),
                                          folders=", ".join(free) or "none",
                                          busy_folders=", ".join(taken) or "none",
                                          direct=f"active, session {direct}" if direct else "off",
                                          primary=agents[0], secondary=agents[1] or "none",
                                          text=text.replace('"', "'"), hint=hint,
                                          own=_own_brief(own)),
                        env, cwd, 20, claude_model=model, log=log)
        got = json.loads(re.search(r"\{.*\}", out, re.S).group(0))
        target = got.get("target")
        msg = str(got.get("message") or "").strip() or text
        log(f"router: {target} – auftrag: {msg[:120]!r}")
        if target == "unclear":
            return "unclear", None, text
        if target == "show":
            sid = got.get("session")
            return "show", sid if sid in sessions else None, ""
        if target == "direct":
            sid = got.get("session")
            if sid in sessions:
                return "direct", sid, str(got.get("message") or "").strip()
            target = "ask"                            # unknown session: ask instead of guessing
        if target == "direct_end":
            return ("direct_end", None, "") if direct else ("session", thread or latest(sessions), msg)
        if target == "new":
            name = str(got.get("folder") or "")
            # Ordner mit laufender Session: eine zweite dort nur auf ausdrücklichen Wunsch
            fold = free.get(name) or (taken.get(name) if got.get("explicit") is True else None)
            new = "new_secondary" if got.get("agent") == "secondary" and agents[1] else "new"
            if "message" in got and not str(got.get("message") or "").strip():
                msg = ""                            # nur „öffne eine Session“: leer öffnen
            # a new session only on explicit request or for a named folder – never because the
            # model could not place a (often misheard) sentence
            if fold and (got.get("explicit") is True or by_folder(text, [Path(fold)]) is not None):
                return new, fold, msg
            if got.get("explicit") is True:
                return new, None, msg
            log(f"router: „new“ ohne Wunsch/Ordner verworfen ({got.get('folder')!r})")
            return "session", direct or thread or latest(sessions), msg
        if target == "self":                        # target: a ready spoken answer, if any
            return "self", str(got.get("reply") or "").strip() or None, msg
        if target == "overview":
            return "overview", None, msg
        if target == "ask":
            opts = [o for o in got.get("options") or [] if o in sessions][:3]
            if len(opts) >= 2:
                names = got.get("labels") if isinstance(got.get("labels"), dict) else {}
                return "ask", {"options": opts, "labels": {o: str(names.get(o) or "").strip()
                                                           for o in opts}}, msg
            if opts:
                return "session", opts[0], msg
            return "session", direct or thread or latest(sessions), msg
        if target in sessions:
            return "session", target, msg
        log(f"router: unbekanntes Ziel {target!r}")
    except Exception as ex:  # noqa: BLE001
        log(f"router: {ex}")
    kind, target = fast()
    return kind, target, text


def _own_brief(own):
    """Was der Router über das eigene Gespräch des Walkies erfährt."""
    if not own or not own[0] or not own[1]:
        return "none so far"
    return json.dumps({"you_said_last": str(own[0])[-300:],
                       "said_s_ago": int(time.time() - own[1])}, ensure_ascii=False)


def with_wording(message, spoken):
    """Aufgeräumten Auftrag senden; weicht er deutlich ab, den Wortlaut zur Kontrolle anhängen."""
    a, b = " ".join(_words(message)), " ".join(_words(spoken))
    if not b or a == b or SequenceMatcher(None, a, b).ratio() > 0.9:
        return message
    return f"{message}\n\n(Spoken, per speech recognition: \"{spoken.strip()}\")"


SELF_MAX_TURNS = 40        # danach eine frische Unterhaltung: der Kontext wächst nicht endlos
SELF_MAX_AGE = 12 * 3600   # s ohne Wortwechsel: dann auch neu anfangen
SELF_RECENT = 8            # so viele Wortwechsel überstehen einen Wechsel des Denkmodells


def _self_store(run_dir):
    """Gesprächs-ID der eigenen Unterhaltung je Denkmodell: {brain: {id, turns, ts}}.
    Die alte Datei self-session (nur eine Claude-ID) wird übernommen."""
    base = Path(run_dir)
    try:
        data = json.loads((base / "self-sessions.json").read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    try:
        sid = (base / "self-session").read_text(encoding="utf-8").strip()
    except OSError:
        sid = ""
    return {"claude": {"id": sid, "turns": 0, "ts": time.time()}} if sid else {}


def _self_save(run_dir, data):
    base = Path(run_dir)
    base.mkdir(parents=True, exist_ok=True)
    tmp = base / "self-sessions.json.tmp"
    tmp.write_text(json.dumps(data), encoding="utf-8")
    tmp.replace(base / "self-sessions.json")


def _self_claude(brain, system, text, sid, env, cwd, model):
    """Claude: --resume hält den Verlauf, darf im Web recherchieren, sonst nichts."""
    args = ["--model", model, "--output-format", "json",
            "--allowedTools", "WebSearch", "WebFetch",
            "--append-system-prompt", system, *(["--resume", sid] if sid else [])]
    data = json.loads(_claude(args, text, env, cwd, timeout=180,
                              launcher=WSL_CLAUDE if brain == "claude-wsl" else None))
    if data.get("is_error"):
        raise RuntimeError(str(data.get("result") or "error")[:200])
    return (data.get("result") or "").strip(), data.get("session_id") or sid


def _self_codex(system, text, sid, env, cwd, model):
    """Codex: `codex exec` bzw. `codex exec resume <id>`, nur lesend, ohne Walkie-notify;
    Antwort und Thread-ID aus den JSONL-Ereignissen."""
    opts = ["--skip-git-repo-check", "--json", *(["-m", model] if model else []),
            "-c", 'sandbox_mode="read-only"', "-c", "notify=[]",
            "-c", 'model_reasoning_effort="low"', "-c", 'web_search="live"',
            "-c", f"developer_instructions={json.dumps(system)}"]
    argv = [_codex_bin(), "exec", *(["resume", *opts, sid] if sid else opts), "-"]
    r = _run(argv, input=text, capture_output=True, timeout=180, env=env, cwd=cwd)
    thread, answer = sid, ""
    for line in (r.stdout or "").splitlines():
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if ev.get("type") == "thread.started":
            thread = ev.get("thread_id") or thread
        item = ev.get("item") or {}
        if ev.get("type") == "item.completed" and item.get("type") == "agent_message":
            answer = item.get("text") or answer
    if r.returncode != 0 or not answer.strip():
        lines = [ln for ln in (r.stderr or r.stdout or "").splitlines() if ln.strip()]
        raise RuntimeError((lines[-1] if lines else f"exit {r.returncode}")[:200])
    return answer.strip(), thread


def _self_agy(system, text, sid, env, cwd):
    """Antigravity: `agy -p … --output-format json [--conversation <id>]`. Die Anweisungen
    stehen in der ersten Nachricht und bleiben in der Unterhaltung."""
    prompt = text if sid else f"{system}\n\n{text}"
    argv = [brain_bin("antigravity"), "-p", prompt, "--output-format", "json",
            *_agy_model("antigravity"),
            *(["--conversation", sid] if sid else [])]
    r = _run(argv, capture_output=True, timeout=180, env=env, cwd=cwd, stdin=subprocess.DEVNULL)
    try:
        data = json.loads(re.search(r"\{.*\}", r.stdout or "", re.S).group(0))
    except (AttributeError, ValueError):
        data = {}
    answer = (data.get("response") or "").strip()
    if r.returncode != 0 or not answer or data.get("status", "SUCCESS") != "SUCCESS":
        lines = [ln for ln in (r.stderr or r.stdout or "").splitlines() if ln.strip()]
        raise RuntimeError((lines[-1] if lines else f"exit {r.returncode}")[:200])
    return answer, data.get("conversation_id") or sid


HELP_FILE = Path(__file__).resolve().parent / "HELP.md"


def help_text():
    """Walkies Handbuch (HELP.md, englisch) – damit er Fragen zu sich selbst beantworten kann."""
    try:
        return HELP_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _with_help(text):
    """Das Handbuch einmal am Anfang eines eigenen Gesprächs mitgeben: Es bleibt im Verlauf,
    fortgesetzte Fragen brauchen es nicht noch einmal (kein Mitschicken bei jeder Frage)."""
    manual = help_text()
    if not manual:
        return text
    return ("(Your own manual – use it when the user asks how you, the Walkie, work; answer in "
            f"the user's language, briefly:\n<manual>\n{manual}\n</manual>)\n\n{text}")


def ask_self(text, run_dir, name, sessions, env=None, cwd=None, model="haiku",
             log=lambda m: None):
    """Antwort des Walkies selbst – mit Gedächtnis: Claude, Codex und Antigravity setzen je eine
    eigene Unterhaltung fort (Gesprächs-ID in self-sessions.json). Nach SELF_MAX_TURNS
    Wortwechseln oder SELF_MAX_AGE Pause beginnt eine neue, damit der Kontext begrenzt bleibt.
    Andere Denkmodelle (Gemini, offene Session) antworten ohne Verlauf."""
    import settings
    sessions_line = ", ".join(s.get("project") or k[:8] for k, s in sessions.items()) or "keine"
    system = SELF_SYSTEM.format(name=name, sessions=sessions_line)
    store = _self_store(run_dir)
    recent = [e for e in store.get("_recent") or []
              if isinstance(e, dict) and time.time() - e.get("ts", 0) < SELF_MAX_AGE]

    def remember(brain_key, answer):
        store["_recent"] = (recent + [{"user": text[-600:], "answer": str(answer)[-600:],
                                       "brain": brain_key, "ts": time.time()}])[-SELF_RECENT:]
        try:
            _self_save(run_dir, store)
        except OSError as ex:
            log(f"self: {ex}")

    def carried(brain_key, since):
        """Was der Nutzer inzwischen mit einem anderen Denkmodell besprochen hat – vorne
        mitgeben, damit ein Modellwechsel (Ausfall, andere Einstellung) das Gespräch nicht
        abreißt („Worüber war dein Witz?“)."""
        missed = [e for e in recent if e.get("brain") != brain_key and e.get("ts", 0) > since]
        if not missed:
            return ""
        lines = "\n".join(f"Nutzer: {e['user']}\nDu: {e['answer']}" for e in missed)
        return f"(Bisher in diesem Gespräch, mit einem anderen Modell:\n{lines})\n\n"
    order = brains(env)
    order.sort(key=lambda b: _brain_down.get(b, 0) > time.time())
    for brain in order:
        key = "claude" if brain == "claude-wsl" else brain
        if key not in ("claude", "codex", "antigravity"):
            continue
        saved = store.get(key) or {}
        fresh = (saved.get("turns", 0) >= SELF_MAX_TURNS
                 or time.time() - saved.get("ts", 0) > SELF_MAX_AGE)
        sid = "" if fresh else saved.get("id", "")
        for attempt in ([sid, ""] if sid else [""]):    # alte Unterhaltung weg -> neu anfangen
            started = time.monotonic()
            # beim Fortsetzen ändert sich die Liste der Sessions: kurz mitgeben
            said = f"(Laufende Sessions: {sessions_line})\n{text}" \
                if attempt and key != "claude" else text
            said = carried(key, saved.get("ts", 0) if attempt else 0) + said
            if not attempt:                            # neues Gespräch: Handbuch einmal vorne
                said = _with_help(said)
            try:
                if key == "claude":
                    answer, new = _self_claude(brain, system, said, attempt, env, cwd, model)
                elif key == "codex":
                    answer, new = _self_codex(system, said, attempt, env, cwd,
                                              settings.get("WALKIE_CODEX_MODEL"))
                else:
                    answer, new = _self_agy(system, said, attempt, env, cwd)
            except Exception as ex:  # noqa: BLE001
                log(f"self: {brain}{' (fortgesetzt)' if attempt else ''}: {ex}")
                continue
            log(f"self: {brain} {time.monotonic() - started:.1f} s"
                f"{' (fortgesetzt)' if attempt else ' (neu)'}")
            _brain_down.pop(brain, None)
            if new:
                store[key] = {"id": new, "ts": time.time(),
                              "turns": (saved.get("turns", 0) if attempt else 0) + 1}
                try:
                    _self_save(run_dir, store)
                except OSError as ex:
                    log(f"self: {ex}")
            if answer:
                remember(key, answer)
                return answer
        _brain_down[brain] = time.time() + BRAIN_PAUSE
    try:                                                  # z. B. nur Gemini: Verlauf vorne mit
        answer = ask_model(f"{system}\n\n{_with_help(carried('other', 0) + text)}", env, cwd, 120,
                           log=log)
        if answer:
            remember("other", answer)
        return answer
    except Exception as ex:  # noqa: BLE001
        log(f"self: {ex}")
        return ""


def home_dir():
    return os.environ.get("WALKIE_WORKDIR") or str(Path.home())
