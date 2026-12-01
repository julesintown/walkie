<p align="center">
  <img src="docs/media/walkie-head-sticker.png" width="200" alt="Walkie">
</p>

<h1 align="center">Walkie</h1>

<p align="center"><b>Mit Claude Code über Kopfhörer reden.</b></p>

<p align="center">
  <img src="docs/media/pose-idle.png" height="105" alt="Walkie steht">
  <img src="docs/media/pose-walk.png" height="105" alt="Walkie läuft">
  <img src="docs/media/pose-listen.png" height="110" alt="Walkie hört zu">
  <img src="docs/media/pose-sit.png" height="117" alt="Walkie sitzt auf der Fensterkante">
  <img src="docs/media/pose-climb.png" height="144" alt="Walkie klettert">
  <img src="docs/media/pose-sleep.png" height="84" alt="Walkie schläft">
</p>

Du stößt ein Refactoring an, holst dir einen Kaffee, und auf halbem Weg sagt dein Kopfhörer:
*„Braucht dich: Migrationen ausführen?“* Du sagst *„ja“*. Erledigt. Zurück am Schreibtisch sitzt
ein kleiner Begleiter oben auf dem Terminal, das gerade arbeitet – und rüttelt sich vor Eifer.

Walkie ist ein kleiner Begleiter auf deinem Desktop, mit dem du Claude Code **freihändig**
nutzt. Er sagt an, was deine Sessions machen, liest ihre Fragen und Freigaben vor, nimmt deine
Antworten per Stimme entgegen – und macht die Tasten deines Bluetooth-Kopfhörers zu seiner
Fernbedienung.

*[English version](README.md)*

## Was er kann

### 🎧 Der Kopfhörer ist die Fernbedienung
Play/Pause, Vor, Zurück – einmal, doppelt oder lang gedrückt, jeweils mit eigener Aktion: reden,
wiederholen, erlauben, ablehnen, Musik pausieren. Funktioniert mit ganz normalen
Bluetooth-Kopfhörern. Welche Gesten ankommen, hängt vom Modell ab. Das Mikro öffnet sich
per Tastendruck oder nach einer Rückfrage, wenn automatisches Zuhören aktiviert ist.
Mit „Unterbrechen durch Reden“ kann Walkie auch während der Wiedergabe kurz mithören.

### 🗣️ Per Stimme antworten
Freigaben und Rückfragen: *„ja“*, *„nein, nimm lieber yarn“* oder einfach der Name einer Option.
Der normale Dialog im Terminal bleibt offen – wer zuerst antwortet, gewinnt.

Riskantes liest Walkie vor und will ein zweites, klares Ja. Bei **kritischen Befehlen** –
`rm -rf`, Force-Push, Deploys in die Produktion, Datenbank zurücksetzen oder Tabellen leeren,
Infrastruktur löschen, Pakete veröffentlichen – reicht kein „ja“: Walkie nennt einen Code, und du
sagst *„Bestätige 42“*. Per Kopfhörertaste allein wird so etwas nie freigegeben.

### 🧭 Einfach reden – er findet die richtige Session
Play drücken und sagen, was du willst. Der Walkie schickt es an die passende Claude-Code-Session –
nach Projektname, nach Thema oder an die, mit der du gerade gesprochen hast –, öffnet eine neue
Session für ein Projekt, das noch nicht läuft, oder beantwortet kleine Fragen selbst.
*„Zeig mir das“* holt das Fenster der Session nach vorne.

### 🔔 Hören, was los ist
*„Die Tests sind grün. Soll ich committen?“* Walkie kann lange Antworten fürs Vorlesen kürzen.
Arbeitsberichte bleiben knapp, bei Erklärungen und Vorschlägen soll der Inhalt erhalten bleiben.
Den Session-Namen hörst du, wenn mehrere Gespräche auseinanderzuhalten sind.

*„Was habe ich verpasst?“* (oder Zurück-Taste lang halten, oder `walkie missed`) fasst alle
Sessions seit dem letzten Überblick zusammen: wer auf dich wartet, wer noch arbeitet, wer
fertig ist – und mit welchem Ergebnis.

### 🎵 Musik wird leiser, nicht lauter
Solange Walkie zuhört oder spricht, laufen Spotify & Co. leiser weiter (Standard: 30 %) und
danach wieder genau so laut wie vorher. Linux über PipeWire/PulseAudio, Windows über die
Audiositzungen, macOS für Spotify und Musik.

### 📝 Versteht deine Dateinamen
Walkie gibt Whisper die Dateien deiner laufenden Sessions als Kontext (zuletzt geänderte zuerst)
und korrigiert danach vorsichtig: *„Fix den Fehler in auth middleware“* kommt als
`auth_middleware.py` an.

### 🦊 Er wohnt auf deinem Desktop
Loslassen, und er fällt aufs Fenster darunter. Er läuft auf Fensterkanten und fährt mit, wenn du
Fenster verschiebst, klettert an den Bildschirmrändern hoch, krabbelt oben entlang – und fängt
eine Session an zu arbeiten, hüpft er auf deren Terminal und arbeitet sichtbar mit. Lieber ein
anderes Aussehen? Jedes Shimeji-Paket lässt sich mit einem Befehl übernehmen.

<p align="center">
  <img src="docs/media/idle.gif" height="110" alt="wartet"> <img src="docs/media/walk.gif" height="110" alt="läuft"> <img src="docs/media/listen.gif" height="110" alt="hört zu"> <img src="docs/media/working.gif" height="110" alt="arbeitet"> <img src="docs/media/sleep.gif" height="110" alt="schläft"> <img src="docs/media/sit.gif" height="110" alt="sitzt auf der Fensterkante">
  <br>
  <sub>Abhängen · laufen · zuhören (die Ohren leuchten) · mitarbeiten · schlafen · auf der Fensterkante sitzen</sub>
</p>

### ⚙️ Einstellungen, die man findet
Beim ersten Start führt ein Assistent durch Sprache, Agent, Mikrofon und Kopfhörer. Danach:
Rechtsklick auf die Figur → *Einstellungen …*. Mit **Sprache / Language** wechselst du zwischen
Deutsch und Englisch. Menüs, Ansagen, Erkennung und Vorlesestimme wechseln gemeinsam.
Das Fenster lässt sich auch mit `walkie gui` öffnen.

Wie etwas funktioniert, kannst du den Walkie selbst fragen (*„Wie beende ich eine Aufnahme?“*) –
er antwortet aus seinem Handbuch, [HELP.md](HELP.md).

### 🔒 Lokal zuerst
Spracherkennung (Whisper) und Stimme (Piper) laufen auf deinem Rechner. Details unten.

## Installation

Du brauchst [Claude Code](https://claude.com/claude-code). Walkie verbindet sich selbst damit.

### Windows

**[⬇ Walkie.exe herunterladen](https://github.com/julesintown/walkie/releases/download/launcher/Walkie.exe)** und doppelklicken.

Bei der unsignierten exe kann Windows warnen: *Weitere Informationen → Trotzdem ausführen*.

### macOS und Linux

Diese Zeile in ein Terminal einfügen:

```sh
curl -fsSL https://raw.githubusercontent.com/julesintown/walkie/main/install.sh | sh
```

### Was dann passiert

Die Einrichtung dauert 1–3 Minuten und braucht keine Adminrechte. Sie bringt ein eigenes
Python, eine Stimme und die Spracherkennung mit, verbindet den Walkie mit Claude Code (auch mit
dem Code-Tab der Claude-Desktop-App) und legt ihn mit Icon ins Startmenü, in Launchpad bzw. ins
Anwendungsmenü. Danach öffnet sich **„Erste Schritte“**: Mikro testen, Kopfhörer prüfen, Taste
anlernen.

Offene Sessions übernehmen mit ihrer Anmeldung auch das Denken des Walkies: Ein eigenes `claude`
oder eine zweite Anmeldung braucht es nicht. Der Walkie aktualisiert sich beim Start und alle
paar Stunden selbst von GitHub. Später startest du ihn über das App-Icon oder mit `walkie start`.

<details>
<summary><b>Weitere Wege zur Installation</b></summary>

**Windows per PowerShell** (wie die exe, installiert nach `%LOCALAPPDATA%\walkie\app`):

```powershell
irm https://raw.githubusercontent.com/julesintown/walkie/main/install.ps1 | iex
```

**Aus Claude Code heraus**, Befehle nacheinander eingeben:

```
/plugin marketplace add julesintown/walkie
/plugin install walkie@walkie
/walkie:start
```

**Aus einem Git-Klon** (Linux/macOS; aktualisiert mit `git pull`):

```sh
git clone https://github.com/julesintown/walkie.git
cd walkie
./install.sh
```

Unter Windows im geklonten Ordner `bin\walkie.cmd setup` ausführen. Danach startest du ihn
jederzeit einfach mit `walkie` (beim ersten Mal richtet das Walkie auch ein). Die Einrichtung
lädt bei Bedarf Python über [uv](https://github.com/astral-sh/uv). Im Repo funktioniert unter
Linux/macOS auch `./bin/walkie start`, unter Windows `bin\walkie.cmd start`.

**Ohne Fenster und Modelldownloads:** `walkie setup --no-start --no-assets` installiert und
prüft die Python-Pakete. Beim Start kann Walkie fehlende Stimmen und Whisper-Modelle nachladen.
Mit `HF_HUB_OFFLINE=1` verwendet Walkie nur lokale Sprachmodelle. Ein erneutes `walkie setup`
mit Internetzugang lädt sie nach. Fehlende Modelle oder eine fehlende Agent-CLI meldet Setup als
Warnung. Fehler bei den Pflichtprüfungen führen zum Abbruch. Dieselben Prüfungen lassen sich mit
`walkie doctor --allow-missing-agent` wiederholen. `walkie doctor` ohne Option verlangt
zusätzlich die ausgewählte Agent-CLI.

</details>

<details>
<summary><b>Kopfhörertasten unter Linux</b></summary>

Falls Walkie die Medientasten noch nicht lesen kann, öffne *Erste Schritte → Tasten
freischalten* oder führe `walkie keys unlock` im Terminal aus. Dein System fragt einmalig nach
Administratorrechten, um die udev-Regel zu installieren. Verbinde den Kopfhörer danach bei
Bedarf neu. Walkie selbst läuft als normaler Benutzer.

</details>

<details>
<summary><b>Codex und andere Agents</b></summary>

Walkie wird in erster Linie für Claude Code entwickelt und dort getestet. Das optionale
**Codex-CLI-Plugin** liefert Session-Ereignisse:

```sh
codex plugin marketplace add julesintown/walkie
codex plugin add walkie@walkie
```

Für Sprachgespräche mit Codex in den Walkie-Einstellungen *Hauptagent → Codex* wählen und
Walkie neu starten. Falls die CLI nach der Freigabe für Plugin-Hooks fragt, diese bestätigen.

</details>

<details>
<summary><b>Details zum Diktieren</b></summary>

Beim freien Diktieren bestätigt ein Klick den Tastendruck. Sprich nach dem ansteigenden Ton.
Ein gesprochenes „Okay“ bestätigt das Aufnahmeende bei erkanntem Sprachpegel. Ohne geladene
Stimme übernimmt ein fallender Ton. Mit `WALKIE_TALK=auto` nutzt Claude das Session-Routing.
Codex, Gemini, Antigravity und eigene Befehle erhalten den lokal transkribierten Text im
Walkie-Terminal (benötigt kitty mit Panel-Unterstützung).

Mit `walkie drafts` liest du ausstehende und unbestätigte Diktate. Das aktuelle Claude-Plugin
bestätigt die Annahme jedes Satzes. Bei älteren Plugins bleibt eine lokale Kopie erhalten.
Bei einer unbestätigten Übergabe im nativen Claude-Diktat zeigt der Befehl den Pfad zur Aufnahme.

</details>

## Plattformen

| | Stand |
|---|---|
| **Linux – KDE Plasma** (Wayland/X11, PipeWire) | entwickelt und täglich im Einsatz |
| **Linux – GNOME und andere** | sollte laufen; Fensterkanten nur unter X11, kein „Zeig mir das“ unter GNOME-Wayland |
| **Windows 10/11** | Testsuite, Start/Stopp, Musik leiser und Denkmodelle (`claude`, `agy`) unter Windows 11 geprüft; Kopfhörertasten über Medientasten |
| **WSL2 (WSLg)** | läuft; fehlende Qt-Systembibliotheken (z. B. `libxcb-icccm4`, `libxcb-keysyms1`) installiert `walkie setup` mit |
| **macOS** | experimentell – noch nicht auf echter Hardware getestet; braucht Freigaben für Mikrofon und Bedienungshilfen |

Linux: Die Kopfhörertasten zu lesen braucht einmalig eine Freigabe – ein Klick auf *Tasten
freischalten* in „Erste Schritte“ (das System fragt nach deinem Passwort; oder `walkie keys
unlock`). Sie macht nur das Tasten-Gerät des Kopfhörers für dich lesbar
(`extras/udev/70-walkie-avrcp.rules`). Bis dahin: Klick auf die Figur oder der Hotkey. Unter Wayland greift der globale Hotkey nur, solange ein X11-Fenster den Fokus hat –
dort sind die Kopfhörertasten der bessere Weg.

**Agents:** `walkie agents` zeigt, was Walkie mit Claude Code, Codex, Antigravity, Gemini CLI
oder einem eigenen Befehl kann. Ohne Claude Code denkt Walkie mit dem, was installiert ist
(`codex`, `agy -p`, `gemini -p`) – so funktioniert der Sprachchat z. B. auch mit nur Antigravity.
Mit Claude, Codex und Antigravity behält Walkies eigenes Gespräch sein Gedächtnis (eine fortgesetzte
Unterhaltung je Modell, nach 40 Wortwechseln oder 12 Stunden Pause beginnt eine neue).
Antigravity-Sessions, die mit einer Frage enden, lassen sich wie Claude-Sessions per Stimme beantworten.

**Walkie auf Windows, Claude Code in WSL** (z. B. im Windows Terminal): Läuft in WSL kein
eigener Walkie, meldet sich das Plugin beim Walkie auf Windows. Dafür muss WSL den Windows-Rechner
unter `127.0.0.1` erreichen: `networkingMode=mirrored` unter `[wsl2]` in
`C:\Users\<du>\.wslconfig`, danach `wsl --shutdown`. Das Fenster einer WSL-Session findet Walkie
über den Fenstertitel. Ein anderer Statusordner auf Windows lässt sich mit `WALKIE_WINDOWS_RUN`
angeben.

**Download-Größe:** rund 200 MB Pakete (Qt, ONNX, Whisper-Laufzeit), dazu eine Stimme (~60 MB)
und das Whisper-Modell „base“ (~140 MB). Weitere Stimmen lädt Walkie erst, wenn du sie wählst.

## So funktioniert es

```
Claude-Code-Session ── Plugin-Modul (hooks/session.tsx) ──► lokaler Dienst der Walkie-App
   Status, Fragen, Freigaben; Gesprochenes kommt als nächster Prompt zurück   (127.0.0.1 + Token)
Walkie-App (Python/Qt): Figur · Mikro & Lautsprecher (miniaudio) · Whisper · Piper · Tasten · Router
```

Das Plugin braucht in Claude Code kein Python. Läuft die Walkie-App nicht, tut das Plugin
nichts – keine Fehler, keine Wartezeit.

## Datenschutz – was lokal bleibt, was nicht

- **Auf deinem Rechner** laufen Piper und die lokale Whisper-Erkennung. Einstellungen und ausstehende Diktate werden lokal gespeichert. Der Zugriff auf Session-Daten der lokalen Brücke erfordert ein Token.
- **An den gewählten Agenten** geht der Text, den du an eine Session sendest. Für Routing und Zusammenfassungen kann Walkie zusätzlich Gesprächsausschnitte über die konfigurierte Modell-CLI verarbeiten. Das native Claude-Diktat nutzt die Sprachfunktion von Claude Code.

- **Downloads bei der Einrichtung:** Python-Pakete (PyPI), die Stimme (Hugging Face / rhasspy),
  das Whisper-Modell (Hugging Face).

## Einstellungen

`/walkie` (in Claude Code), Rechtsklick auf die Figur → *Einstellungen …* oder im Terminal:

```
walkie settings             Menü (Pfeiltasten)
walkie set announce aus     einzelne Werte
walkie keys learn           Kopfhörertaste anlernen
walkie list --json          alles, für Skripte und KI-Agents (walkie agent-guide)
walkie start | stop | restart | status | doctor
```

## Figuren

Walkie (Standard, ein Shimeji mit Kletter-, Decken- und Kantenposen), dazu Fuchs, Frosch und
Schleim – freie Pixel-Art (CC0), mit `tools/make_figures.py` umgebaut. Quellen in `figures/CREDITS.md`. Eigene Figuren: jeder Ordner mit `AnimData.xml` und
`<Animation>-Anim.png` (8 Richtungen) über *Einstellungen → Figur → Eigener Ordner*.

**Shimeji-Pakete** (`shime1.png` … `shime46.png`, Shimeji-ee-Belegung) lassen sich direkt
übernehmen – mit eigenen Posen fürs Klettern, für die Decke und fürs Sitzen auf der Kante:

    walkie sprite import ~/Downloads/irgendein-shimeji.zip mein-shimeji

Figuren ohne Kletterbilder klettern gedreht. Fensterkanten gibt es unter KDE (Wayland oder X11),
macOS (Fensterliste des Systems, ohne zusätzliche Freigabe), Windows, WSL (WSLg und xrdp) und auf
allen X11-Desktops;
anderswo nutzt die Figur Boden, Bildschirmränder und Decke.

## Entwicklung

```
python -m unittest discover -s tests      # App, Brücke, Router, Einstellungen, Dauertest (200 Runden)
claude plugin validate . && claude plugin test .   # das Plugin-Modul
```

Die CI führt die Python-Tests mit 3.10 und 3.13 aus und prüft Einrichtung, Start, Zugriff auf die
Brücke und Stopp auf Ubuntu, macOS und Windows. Ubuntu lädt anschließend beide Sprachmodelle
offline aus der Installation. Der Plugin-Job validiert mit Claude Code 2.1.330 die Manifeste
und führt die TypeScript-Hook-Tests aus.

Lizenz: [MIT](LICENSE). Figuren: CC0 (siehe `figures/CREDITS.md`). Stimmen: [Piper](https://github.com/rhasspy/piper); Spracherkennung: [faster-whisper](https://github.com/SYSTRAN/faster-whisper).
