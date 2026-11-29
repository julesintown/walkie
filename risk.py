"""Riskante Befehle erkennen (Idee aus GodTerm und Voice Channel): Wer per Stimme oder Taste
freigibt, hat den Befehl nicht gesehen.

Zwei Stufen:
  risky(tool, detail)    -> Grund oder None. Riskant: der Begleiter liest den Befehl vor und
                            will ein zweites, klares Ja. Per Taste allein gibt es keine Freigabe.
  critical(tool, detail) -> Grund oder None. Kritisch (rm -rf, Force-Push, Produktion,
                            Datenbank, Infrastruktur): zusätzlich ein gesprochener Zahlencode
                            („Bestätige 42“) – ein versehentliches „ja“ reicht nicht.
  new_code() / code_heard(text, code) -> Zahlencode erzeugen / im Gesprochenen finden: als
                            Ziffern („42“, „4 2“) oder als deutsches bzw. englisches Zahlwort
                            („zweiundvierzig“, „forty two“, „vier zwei“).

Geprüft wird je nach Werkzeug: Shell-Befehle (Bash, PowerShell, die Shell-Werkzeuge von Codex
und Gemini) nach ihrem Befehl, Datei-Werkzeuge (Write, Edit …) nach dem Pfad – Shell-Profile,
CI-Workflows, SSH, Systemordner und die Rechte des Agenten sind riskant –, MCP-Werkzeuge nach
ihrem Namen (löschen, senden, veröffentlichen …). Alles andere (Lesen, Suchen, Web) nicht.
"""
import random
import re

# Bis zu dieser Länge kommt ein Befehl ungekürzt bei der Prüfung an (gekürzt wird nur das
# Vorgelesene). Ein Befehl, der so lang ist, dass er abgeschnitten sein kann, gilt als riskant:
# was sich nicht prüfen lässt, braucht ein klares Ja.
COMMAND_MAX = 20000

CRITICAL = [
    # rm mit getrennten Schaltern (rm -r -f, rm -f -r)
    (r"\brm\b[^;&|\n]*\s-[a-zA-Z]*[rR][^;&|\n]*\s-[a-zA-Z]*f|"
     r"\brm\b[^;&|\n]*\s-[a-zA-Z]*f[^;&|\n]*\s-[a-zA-Z]*[rR]", "löscht Dateien rekursiv und ohne Rückfrage"),
    (r"\bfind\b[^;&|\n]*\s(-delete\b|-exec(dir)?\s+rm\b)", "löscht Dateien rekursiv und ohne Rückfrage"),
    (r"\bshutil\.rmtree\b|\brimraf\b|\bfs\.(rm|rmSync)\s*\([^)]*recursive",
     "löscht Dateien rekursiv und ohne Rückfrage"),
    # PowerShell (Remove-Item und seine Aliase, auch abgekürzt: -r -fo) und cmd (rd /s /q)
    (r"\b(remove-item|ri|rm|del|erase|rmdir|rd)\b[^;|\n]*\s-r(e(c(u(r(se?)?)?)?)?)?\b[^;|\n]*\s-fo(r(ce?)?)?\b|"
     r"\b(remove-item|ri|rm|del|erase|rmdir|rd)\b[^;|\n]*\s-fo(r(ce?)?)?\b[^;|\n]*\s-r(e(c(u(r(se?)?)?)?)?)?\b",
     "löscht Dateien rekursiv und ohne Rückfrage"),
    (r"\b(rmdir|rd|del|erase)\b[^;&|\n]*\s/s\b[^;&|\n]*\s/q\b|\b(rmdir|rd|del|erase)\b[^;&|\n]*\s/q\b[^;&|\n]*\s/s\b",
     "löscht Dateien rekursiv und ohne Rückfrage"),
    (r"\b(format-volume|clear-disk|initialize-disk)\b|\bformat\s+[a-z]:", "schreibt direkt auf ein Laufwerk"),
    (r"\brm\s+(-[a-zA-Z]*([rR][a-zA-Z]*f|f[a-zA-Z]*[rR])[a-zA-Z]*\b|(-[a-zA-Z]*[rR]\S*\s+)?"
     r"--recursive\s+--force|--force\s+--recursive)", "löscht Dateien rekursiv und ohne Rückfrage"),
    (r"\bgit\s+push\b.*(\s--force(?![\w-])|\s-f\b|\s\+\S)", "überschreibt den Verlauf auf dem Server"),
    (r"\b(mkfs|fdisk|parted)\b|\bdd\s+.*\bof=/dev/", "schreibt direkt auf ein Laufwerk"),
    (r"\b(drop\s+(table|database|schema)|truncate\s+(table\s+)?\w)", "löscht Daten in der Datenbank"),
    (r"\bdelete\s+from\s+[\w.\"`]+\s*(;|$|['\"])", "löscht alle Zeilen einer Tabelle"),
    (r"\balter\s+table\b.*\bdrop\b", "entfernt Spalten oder Tabellenteile"),
    (r"\b(prisma\s+migrate\s+reset|rails\s+db:(drop|reset)|rake\s+db:(drop|reset)|"
     r"manage\.py\s+flush|alembic\s+downgrade|dropdb)\b", "setzt die Datenbank zurück"),
    (r"\b(kubectl\s+delete|terraform\s+(destroy|apply\b.*-auto-approve)|pulumi\s+destroy|"
     r"helm\s+(uninstall|delete))\b", "löscht oder ändert Infrastruktur"),
    (r"(\b(deploy|release|promote|rollout)\b.*\b(prod|production|live)\b|"
     r"\b(prod|production)\b.*\b(deploy|release|migrate|apply)\b|"
     r"\bvercel\b.*--prod\b|\bnetlify\s+deploy\b.*--prod\b|\bfirebase\s+deploy\b|"
     r"\bfly(ctl)?\s+deploy\b|\bheroku\s+(releases:rollback|pg:reset)\b|"
     r"\bgcloud\s+.*\bdeploy\b|\beb\s+deploy\b|\bserverless\s+deploy\b.*\bprod)",
     "geht in die Produktion"),
    (r"\b(npm|pnpm|yarn)\s+publish\b|\btwine\s+upload\b|\bcargo\s+publish\b|\bgem\s+push\b",
     "veröffentlicht ein Paket"),
]

RULES = CRITICAL + [
    (r"\brm\s+(-[a-zA-Z]*[rRf][a-zA-Z]*\b|--recursive|--force)", "löscht Dateien"),
    (r"\bgit\s+push\b.*--force-with-lease", "überschreibt den Verlauf auf dem Server"),
    (r"\bgit\s+reset\s+--hard\b", "verwirft Änderungen"),
    (r"\bgit\s+clean\s+-[a-zA-Z]*f", "löscht nicht versionierte Dateien"),
    (r"\bgit\s+(checkout|restore)\s+(--\s+)?\.(\s|$)", "verwirft Änderungen"),
    (r"\bgit\s+branch\s+-D\b", "löscht einen Branch"),
    (r"\bsudo\b", "läuft mit Adminrechten"),
    (r"\b(curl|wget)\b[^|]*\|\s*(sudo\s+)?(sh|bash|zsh|python3?)\b", "führt ein Skript aus dem Netz aus"),
    (r"\b(update\s+[\w.\"`]+\s+set|delete\s+from)\b", "ändert Daten in der Datenbank"),
    (r"\b(migrate|migration)\b.*\b(deploy|up|apply|run)\b|\bdb:migrate\b",
     "ändert das Datenbankschema"),
    (r"\bdocker\s+system\s+prune\b|\bdocker\s+volume\s+(rm|prune)\b", "löscht Docker-Daten"),
    (r"\bchmod\s+-R\b|\bchown\s+-R\b", "ändert Rechte rekursiv"),
    (r">\s*/dev/sd|>\s*/etc/", "überschreibt Systemdateien"),
    (r"\bremove-item\b", "löscht Dateien"),
    (r"\b(irm|iwr|invoke-restmethod|invoke-webrequest)\b[^;\n]*\|\s*(iex|invoke-expression)\b",
     "führt ein Skript aus dem Netz aus"),
]

# Datei-Werkzeuge: riskant nach dem Pfad (nicht nach dem Inhalt)
PATHS = [
    (r"(^|[\\/])\.(bashrc|bash_profile|bash_login|zshrc|zprofile|zshenv|zlogin|profile|cshrc|"
     r"config[\\/]fish[\\/]config\.fish)$|(^|[\\/])(microsoft\.)?powershell_profile\.ps1$|"
     r"(^|[\\/])profile\.ps1$", "ändert die Shell-Konfiguration"),
    (r"(^|[\\/])\.github[\\/]workflows[\\/]|(^|[\\/])\.gitlab-ci\.yml$", "ändert die CI"),
    (r"(^|[\\/])\.ssh[\\/]|(^|[\\/])\.gnupg[\\/]", "ändert Schlüssel oder ihre Einstellungen"),
    (r"^/etc/|^/usr/|^/boot/|^[a-z]:[\\/]windows[\\/]", "überschreibt Systemdateien"),
    (r"(^|[\\/])\.git[\\/](hooks[\\/]|config$)", "ändert die Git-Einrichtung"),
    (r"(^|[\\/])\.(claude|codex|gemini)[\\/](settings(\.local)?\.json|config\.toml)$",
     "ändert die Rechte des Agenten"),
]

# MCP-Werkzeuge: riskant nach dem Verb im Namen (ganzes Wort: list_releases, get_push_status,
# select_dropdown sind harmlos)
MCP = [
    ({"delete", "remove", "destroy", "drop", "purge", "wipe", "erase", "trash", "archive"},
     "löscht etwas über ein MCP-Werkzeug"),
    ({"send", "post", "publish", "deploy", "merge", "push", "release", "transfer", "pay", "invite",
      "share"}, "wirkt über ein MCP-Werkzeug nach außen"),
]

SHELL_TOOLS = {"bash", "powershell", "shell", "local_shell", "exec_command", "shell_command",
               "run_shell_command", "run_command", "run_terminal_cmd", "terminal"}
FILE_TOOLS = {"write", "edit", "multiedit", "notebookedit", "write_file", "edit_file", "replace",
              "apply_patch", "create_file", "str_replace_editor"}
_RULES = [(re.compile(p, re.I), why) for p, why in RULES]
_CRITICAL = [(re.compile(p, re.I), why) for p, why in CRITICAL]
_PATHS = [(re.compile(p, re.I), why) for p, why in PATHS]


def kind(tool):
    """"shell" | "file" | "mcp" | None – wonach ein Werkzeug geprüft wird."""
    name = str(tool or "").strip()
    low = name.lower()
    if low in SHELL_TOOLS:
        return "shell"
    if low in FILE_TOOLS:
        return "file"
    if low.startswith("mcp__") or low.startswith("mcp_"):
        return "mcp"
    return None


def _check(rules, tool, detail):
    if kind(tool) != "shell" or not detail:
        return None
    if rules is _RULES and len(detail) >= COMMAND_MAX:
        return "ist zu lang, um ihn zu prüfen"
    for rx, why in rules:
        if rx.search(detail):
            return why
    return None


def _words_of(name):
    """delete_task, deleteTask, delete-task -> ["delete", "task"]"""
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    return [w for w in re.split(r"[_\-.\s]+", name.lower()) if w]


def _mcp_risk(tool):
    if "__" in tool:                       # mcp__server__delete_task: das Verb steht vorne
        words = _words_of(tool.split("__")[-1])[:1]
    else:                                  # Gemini: mcp_server_tool – Server und Werkzeug vermengt
        words = _words_of(tool)[1:]
    for verbs, why in MCP:
        if any(w in verbs for w in words):
            return why
    return None


def risky(tool, detail):
    k = kind(tool)
    if k == "file":
        path = str(detail or "").strip()
        for rx, why in _PATHS:
            if path and rx.search(path):
                return why
        return None
    if k == "mcp":
        return _mcp_risk(str(tool))
    return _check(_RULES, tool, detail)


def critical(tool, detail):
    return _check(_CRITICAL, tool, detail)


def new_code(rng=random):
    """Zweistellig, ohne leicht verwechselbare Zahlen (13/30, 14/40 … klingen ähnlich)."""
    choices = [n for n in range(21, 99) if n % 10 and n % 11]
    return rng.choice(choices)


_DE_ONES = {"null": 0, "eins": 1, "ein": 1, "eine": 1, "zwei": 2, "zwo": 2, "drei": 3,
            "vier": 4, "fünf": 5, "fuenf": 5, "sechs": 6, "sieben": 7, "acht": 8, "neun": 9}
_DE_TENS = {"zwanzig": 20, "dreißig": 30, "dreissig": 30, "vierzig": 40, "fünfzig": 50,
            "fuenfzig": 50, "sechzig": 60, "siebzig": 70, "achtzig": 80, "neunzig": 90}
_EN_ONES = {"zero": 0, "oh": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
            "six": 6, "seven": 7, "eight": 8, "nine": 9}
_EN_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fourty": 40, "fifty": 50, "sixty": 60,
            "seventy": 70, "eighty": 80, "ninety": 90}
_ONES = {**_DE_ONES, **_EN_ONES}
_TENS = {**_DE_TENS, **_EN_TENS}
_DIGITS = set(_ONES) - {"ein", "eine", "oh"}


def _numbers(text):
    """Alle Zahlen im Gesprochenen: Ziffern, Ziffer für Ziffer („4 2“, „4-2“, „vier zwei“) und
    deutsche/englische Zahlwörter („zweiundvierzig“, „forty-two“, „forty two“)."""
    low = (text or "").lower()
    found = [int(n) for n in re.findall(r"\d+", low)]
    # Ziffer für Ziffer: einzelne Ziffern, nur durch Leerzeichen/Bindestrich/Komma getrennt
    for m in re.finditer(r"(?<!\d)\d(?:[\s,.-]+\d)+(?!\d)", low):
        found.append(int("".join(re.findall(r"\d", m.group(0)))))
    words = re.findall(r"[a-zäöüß]+", low)
    for w in words:                                 # zweiundvierzig, einundzwanzig
        m = re.fullmatch(r"(\w+?)und(\w+)", w)
        if m and m.group(1) in _DE_ONES and m.group(2) in _DE_TENS:
            found.append(_DE_ONES[m.group(1)] + _DE_TENS[m.group(2)])
        elif w in _TENS:
            found.append(_TENS[w])
        elif w in _ONES:
            found.append(_ONES[w])
    for a, b in zip(words, words[1:]):
        if a in _TENS and b in _ONES and _ONES[b]:  # forty two
            found.append(_TENS[a] + _ONES[b])
        if a in _DIGITS and b in _DIGITS:           # vier zwei / four two (ohne „ein“, „oh“)
            found.append(_ONES[a] * 10 + _ONES[b])
    return found


def code_heard(text, code):
    """Steht der Code im Gesprochenen – als Ziffern, Ziffer für Ziffer oder als deutsches bzw.
    englisches Zahlwort? Nur das gibt einen kritischen Befehl frei; das Modell darf ablehnen
    oder nachfragen, aber nie selbst einen Code „gehört“ haben (sonst könnte ein Befehlstext,
    der in seinem Prompt landet, die Freigabe erschleichen)."""
    return int(code) in _numbers(text)
