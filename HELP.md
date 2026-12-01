# Walkie – help

This file is what Walkie knows about itself. When someone asks Walkie how it works ("how do I
end a recording?", "why did it cut me off?", "how do I change the voice?"), Walkie answers from
here, in the language the person speaks. Keep it user-facing, short and true to the code –
`tests/test_help.py` checks that every setting and every button action is mentioned.

## What Walkie is

A small figure on the desktop that lets you work with coding agents (Claude Code, Codex,
Antigravity, Gemini CLI) hands-free through headphones. It reads out what your sessions do,
reads their questions and permission prompts aloud, takes your answers by voice and sends what
you say to the right session. Speech recognition (Whisper) and the voice (Piper) run locally.

## Talking to Walkie

- **Start talking:** press the headphone Play/Pause button, click the figure, double-click the
  figure, or press the hotkey (default Ctrl+Alt+Space). A rising tone means: speak now.
- **End a recording:** press the button again, click the figure, or simply stop talking. After
  your last word Walkie waits for the pause set in *Silence before sending* (default 7 s), then
  sends. A recording ends at the latest after five minutes, with a click 15 seconds before.
- **Headset mode (Bluetooth headset microphone):** while the headset's own mic is open,
  Bluetooth switches to phone mode. In that mode many headsets send a phone command instead of
  Play/Pause, and on Windows that press does not reach Walkie. Then the recording ends through
  the pause. Click the figure or use the hotkey to end it at once. A shorter *Silence before
  sending* (3–5 s) makes this quicker; below about 3 s people who pause to think get cut off.
  Starting to talk immediately is fine – Walkie no longer mistakes your voice for background
  noise while the headset switches modes.
- **"Okay" at the end:** when a recording ends, Walkie confirms with a short spoken "okay" (or a
  falling tone without a loaded voice) while the mic is still open.

## Where your words go

Walkie decides for every sentence:

- **A session:** work for one of your running sessions – by project name, by topic, the session
  whose window is in front, or the one you were just talking to. Short reactions like "ok, let's
  do it" go to whoever spoke last: a session that was just read aloud, or Walkie itself.
- **Walkie itself:** small talk, general questions, research (it can search the web), and
  questions about how Walkie works. Walkie keeps its own conversation, so follow-ups work.
- **A new session:** only when you ask for one ("open a new session for …") or name a project
  folder that has no session yet. "Ask Codex/Antigravity …" goes to a running session of that
  agent, or opens one if none runs.
- **Overview:** "What did I miss?", "is the API session done?" – a summary instead of a task.
- **Show:** "show me that" brings a session's window to the front without sending anything.
- **Direct mode:** "only talk to the shop session from now on" sends everything there until you
  say "everyone again".
- **Ask back:** if two sessions fit equally well, Walkie asks "do you mean A or B?".
- **Unclear:** if the speech makes no sense, nothing is sent and Walkie asks you to repeat.

If a session is busy writing, Walkie says "the session isn't accepting your dictation right
now, I'll try again" and delivers it as soon as the session is free. Nothing is lost; pending
and unconfirmed dictations can be read with `walkie drafts`.

## Questions and permissions

- When a session asks for permission or ends with a question, Walkie reads it aloud. With
  *Listening* set to automatic it listens right away; otherwise press the button to answer.
- Answer with "yes", "no", "no, use yarn instead", or the name or position of an option. The
  dialog in the terminal stays open – whoever answers first wins.
- **Risky commands** (deleting files, `git reset --hard`, `sudo`, editing shell profiles, CI
  workflows, SSH keys or the agent's own permission settings, MCP tools that delete or send) are
  read aloud and need a second, clear yes. A headphone button alone never approves them.
- **Critical commands** (`rm -rf` and other recursive deletes, force pushes, production deploys,
  dropping or resetting databases, deleting infrastructure, publishing packages) need a code:
  Walkie says a number and you answer "confirm 42" (digits or the number in words). A yes alone
  is never enough.
- Allow/deny by button always applies to the request that was read out last. With several open
  requests and none read out yet, Walkie first reads the newest one.

## The figure and its menu

Right-click the figure:

- **Show terminal ▸** – Walkie's own conversation with the primary agent, and every running
  session of every agent with project, topic and state (waiting for you, working, ready). Click
  one to bring exactly that window to the front; afterwards what you say goes to that session.
  Claude sessions running in WSL can only be found by window title on Windows, so raising them
  does not always work.
- **Stop speaking**, **Speak**, **Listen right after questions**, **Read answers aloud**,
  **Walk around**, **Notifications**, **Announcements**, **Voice**, **Sprache / Language**,
  **Test microphone …**, **Settings …**, **Quit**.

The figure walks along window edges, climbs screen edges and hops onto the terminal of a session
that starts working. Drag it anywhere; release it and it falls onto the window below.

## Headphone buttons

Each button (Play/Pause, Next, Previous) can do something different on a single press, a double
press and a long press. Default: Play/Pause = talk; Next = music play/pause; Previous = music
play/pause, double = repeat, long = what did I miss. Actions you can assign:

- `talk` – talk or answer the open question
- `repeat` – repeat the last announcement or question
- `allow` / `deny` – answer the permission that was read out
- `stop_speaking` – hush, stop reading aloud
- `terminal` – show the terminal
- `show` – bring the current session's window to the front
- `missed` – what did I miss?
- `media_toggle`, `media_next`, `media_prev` – control your music
- `none` – do nothing

Change them in *Settings → Headphones* or with `walkie keys set PREVIOUSSONG double repeat`;
`walkie keys learn` detects a button you press. Which gestures arrive depends on the headset. On
Linux, reading the buttons needs a one-time unlock (*Getting started → Unlock buttons* or
`walkie keys unlock`). On Windows and macOS the buttons go to Walkie while it speaks, listens or
asks, or while a terminal is in front, and control your music otherwise.

## Settings

Open them with right-click → *Settings …*, `walkie gui`, `walkie settings` (terminal menu) or
`walkie set KEY VALUE`. What each one does:

**General**
- `WALKIE_UI_LANG` – interface language; menus, announcements, recognition and voice switch together.
- `WALKIE_NAME` – the figure's name.
- `WALKIE_AGENT` – primary agent (Claude Code, Codex, Gemini CLI, Antigravity CLI or a custom command).
- `WALKIE_AGENT_2` – secondary agent, used when you name it ("ask Codex …").
- `WALKIE_AGENT_CMD` – the command for a custom agent (e.g. aider).
- `WALKIE_WORKDIR` – working folder of the agent.
- `WALKIE_SESSION_DIR` – folder for new sessions without a named project.
- `WALKIE_LOGIN_AUTOSTART` – start at login.
- `WALKIE_AUTOSTART` – start with the first Claude session.
- `WALKIE_WANDER` – walk around.
- `WALKIE_CLIMB` – climbing and window edges.
- `WALKIE_NOTIFY` – desktop notifications.
- `WALKIE_PANEL` – Linux with kitty: a terminal panel right above the figure.

**Figure**
- `WALKIE_SPRITE` – a different figure (folder); Shimeji packs import with `walkie sprite import`.
- `WALKIE_SCALE` – size (2–8, tenths allowed, default 4).
- `WALKIE_ACTIVITY` – liveliness: 0 sits still, 5 normal, 10 walks, climbs and does tricks a lot.

**Headphones**
- `WALKIE_HEADSET` – which headset (auto, off or an exact name).
- `WALKIE_HOTKEY` – talk hotkey, works without headset buttons.
- `WALKIE_MAC_KEYS` – on macOS/Windows: buttons go to Walkie only when needed (smart) or always.
- `WALKIE_KEYS` – the button mapping described above.

**Announcements, questions and approvals**
- `WALKIE_ANNOUNCE` – say out loud what happens in your sessions; `WALKIE_ANNOUNCE_ATTENTION`,
  `WALKIE_ANNOUNCE_ERROR`, `WALKIE_ANNOUNCE_DONE` switch the kinds on and off.
- `WALKIE_ANNOUNCE_AFTER` – announce "done" only after this many seconds of work.
- `WALKIE_DUCK` – how loud other audio stays while Walkie listens or speaks (%).
- `WALKIE_SUMMARY` – shorten long answers with AI or read the beginning.
- `WALKIE_TALK` – where a sentence goes when no question is open.
- `WALKIE_RAISE` – bring the asking session's window to the front.
- `WALKIE_VOICE_REPLY` – answer questions at the end of a reply by voice.
- `WALKIE_REPLY_WAIT` – how long a session waits for that spoken answer.
- `WALKIE_VOICE_ANSWER` – approvals and questions by voice.
- `WALKIE_ANSWER_MODE` – listen automatically after a question, or only on button press.
- `WALKIE_ANSWER_WINDOW` – Walkie listens at least this long for an answer (default 6 s); it
  keeps listening while you speak.
- `WALKIE_ANSWER_MAX` – at most this long for permissions and options; replies to a session's
  question may be longer.
- `WALKIE_ASK_WAIT` – after this you can only decide at the computer.

**Voice and speech**
- `WALKIE_MIC` – microphone; empty = system default (with a headset: its mic).
- `WALKIE_STT` – speech recognition for conversations (Claude Code dictation or local Whisper).
- `WALKIE_WHISPER` – Whisper model size (tiny, base, small, medium).
- `WALKIE_WHISPER_UNLOAD` – free Whisper's memory after this many idle minutes.
- `WALKIE_LANG` – the language you speak.
- `WALKIE_VOICE` – reading voice (downloaded when selected).
- `WALKIE_READ_ANSWERS` – read every answer aloud, or only short "done" announcements.
- `WALKIE_MUTED` – no sound at all; talking by button still works.
- `WALKIE_SILENCE` – pause after your last word before sending (free talk and answers).
- `WALKIE_BARGE_IN` – interrupt the read-aloud by speaking ("stop", "wait"); only with a separate mic.
- `WALKIE_QUIET_WHEN_MIC` – stay quiet while another app records (call, dictation).
- `WALKIE_MAC_VOICE_PROCESSING` – macOS: mic with echo cancellation (experimental).
- `WALKIE_PRONOUNCE` – how the voice should say certain words.
- `WALKIE_AGENT_MODEL` – model of the agent in the terminal.
- `WALKIE_SELF_MODEL` – model when Walkie answers itself.
- `WALKIE_BRAIN` – which installed agent does Walkie's thinking (routing, understanding answers,
  summaries); others step in if it fails.
- `WALKIE_SUMMARY_MODEL`, `WALKIE_CODEX_MODEL`, `WALKIE_AGY_MODEL` – the model each agent uses
  for that thinking.

## Terminal commands

```
walkie                    start (first time: set up)
walkie start | stop | restart | status
walkie gui                settings window
walkie settings           settings menu in the terminal
walkie list | get KEY | set KEY VALUE | reset KEY
walkie keys [show] | keys set BUTTON GESTURE ACTION | keys learn | keys reset | keys unlock
walkie voice list | voice use NAME
walkie sprite installed | sprite use FOLDER | sprite import FILE NAME
walkie missed             what did I miss?
walkie sessions           sessions Walkie knows
walkie drafts [clear]     pending or unconfirmed dictations
walkie agents             what Walkie can do with each agent
walkie terminal           open the primary agent in a terminal
walkie doctor             check the installation
walkie setup              set up again
```

## Updates

- Installed with `Walkie.exe` or the PowerShell line: Walkie updates itself on start and every
  six hours, only to versions whose automatic tests passed, and restarts when it is idle. If a
  new version does not start, the previous one comes back.
- Installed from a git checkout: `git pull`, then `walkie restart`.
- The Claude Code plugin updates separately: `/plugin marketplace update walkie`, then
  `/reload-plugins` in a session.

## Common problems

- **It cut me off:** raise *Silence before sending*. In headset mode the pause is the only way the
  recording ends by itself.
- **The second button press does nothing:** you are probably in headset mode (see above). Click
  the figure, use the hotkey or just pause.
- **Nothing arrives from the microphone:** *Settings → Voice & models* lets you test and switch the
  microphone.
- **Buttons don't work on Linux:** run `walkie keys unlock` once and reconnect the headset.
- **A window doesn't come to the front:** GNOME on Wayland doesn't allow it; Claude sessions in WSL
  are found on Windows only by window title.
- **Walkie quit unexpectedly:** the log (`walkie.log` in Walkie's state folder) now says who ended
  it (menu, closed window, `walkie stop`/restart, settings restart).
- **Something else:** `walkie doctor` checks the installation.
