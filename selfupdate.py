"""Selbst-Update einer Installation ohne Git (nur Standardbibliothek).

Der Installer (install.ps1) legt den Walkie als ZIP von GitHub an und schreibt dazu die Datei
UPDATE_FILE: Repository, Zweig, Stand (Commit) und die Liste der Dateien. Nur solche
Installationen aktualisieren sich selbst. Ein Git-Checkout (Entwicklung) bleibt unberührt:
Dort gibt es diese Datei nicht.

Ablauf: GitHub nach den neuesten Commits des Zweigs fragen und den neuesten nehmen, dessen
CI vollständig grün ist (ein Push, der Tests bricht oder noch läuft, kommt nie bei den Nutzern
an). Dessen ZIP laden, die Dateien ersetzen und Dateien löschen, die es im neuen Stand nicht
mehr gibt (nur solche aus der alten Liste – nie etwas, das der Nutzer selbst angelegt hat).
Was ersetzt oder gelöscht wird, liegt vorher in BACKUP_DIR. Den Neustart überwacht guard() aus
der alten, bewährten Kopie dieses Moduls: Startet der neue Stand nicht, kommt der alte zurück,
und dieser Commit wird nie wieder eingespielt. Die Python-Umgebung liegt außerhalb
(~/.local/share/walkie/venv) und bleibt; geänderte requirements meldet update() zurück.

  python selfupdate.py           # prüfen und aktualisieren
  python selfupdate.py --check   # nur prüfen
  python selfupdate.py --guard <ordner>   # Neustart nach einem Update überwachen
"""
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
UPDATE_FILE = ".walkie-update.json"
AGENT = "walkie-updater"                 # User-Agent: GitHub verlangt einen, nichts Persönliches
PACKAGE_FILES = ("requirements.txt", "requirements-nodeps.txt")
BACKUP_DIR = ".walkie-previous"          # der Stand vor dem letzten Update (für guard/rollback)
CANDIDATES = 15                          # so viele neue Commits auf grüne CI prüfen
OK_CONCLUSIONS = {"success", "skipped", "neutral"}
RETRIES, RETRY_WAIT_S = 3, 15            # guard: so oft nachsehen, ob ein langsamer Start doch klappt


def info(root=HERE):
    """Inhalt von UPDATE_FILE – None bei einem Git-Checkout oder einer alten Installation."""
    try:
        data = json.loads((Path(root) / UPDATE_FILE).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("repo") and data.get("sha") else None


def _get(url, timeout, accept=None):
    headers = {"User-Agent": AGENT}
    if accept:
        headers["Accept"] = accept
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers),
                                timeout=timeout) as r:
        return r.read()


def latest(repo, branch, timeout=5):
    """Commit-SHA des neuesten Stands auf GitHub."""
    sha = _get(f"https://api.github.com/repos/{repo}/commits/{branch}", timeout,
               accept="application/vnd.github.sha").decode().strip()
    if len(sha) != 40 or any(ch not in "0123456789abcdef" for ch in sha):
        raise ValueError(f"unerwartete Antwort von GitHub: {sha[:60]!r}")
    return sha


def _sha_ok(sha):
    return isinstance(sha, str) and len(sha) == 40 and all(ch in "0123456789abcdef" for ch in sha)


def recent(repo, branch, timeout=5, n=CANDIDATES):
    """Die neuesten Commit-SHAs des Zweigs, neuester zuerst."""
    data = json.loads(_get(f"https://api.github.com/repos/{repo}/commits?sha={branch}&per_page={n}",
                           timeout, accept="application/vnd.github+json"))
    shas = [c.get("sha") for c in data if isinstance(c, dict)] if isinstance(data, list) else []
    if not shas or not all(_sha_ok(x) for x in shas):
        raise ValueError("unerwartete Antwort von GitHub")
    return shas


def ci_green(repo, sha, timeout=5):
    """Ist die CI für diesen Commit fertig und grün? Ohne einen einzigen Lauf: nein."""
    data = json.loads(_get(f"https://api.github.com/repos/{repo}/commits/{sha}/check-runs?per_page=100",
                           timeout, accept="application/vnd.github+json"))
    runs = data.get("check_runs") if isinstance(data, dict) else None
    if not runs:
        return False
    return all(r.get("status") == "completed" and r.get("conclusion") in OK_CONCLUSIONS
               for r in runs)


def target(cur, timeout=5):
    """Der Stand, auf den aktualisiert wird: der neueste Commit nach dem aktuellen, dessen CI
    grün ist und der nicht schon einmal beim Start gescheitert ist. None: nichts Neues."""
    repo, branch = cur["repo"], cur.get("branch") or "main"
    bad = set(cur.get("skip") or [])
    for sha in recent(repo, branch, timeout):
        if sha == cur["sha"]:
            return None                    # bis zum installierten Stand nichts Grünes
        if sha in bad:
            continue
        if ci_green(repo, sha, timeout):
            return sha
    return None


def check(root=HERE, timeout=5):
    """-> neuer Commit-SHA oder None (aktuell, keine ZIP-Installation)."""
    cur = info(root)
    if not cur:
        return None
    return target(cur, timeout)


def _digest(path):
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def unpack(data):
    """ZIP von GitHub (oberster Ordner <repo>-<sha>/) -> {relativer Pfad: Bytes}."""
    files = {}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for item in z.infolist():
            if item.is_dir():
                continue
            parts = item.filename.split("/", 1)
            if len(parts) < 2 or not parts[1]:
                continue
            rel = parts[1]
            if rel.startswith("/") or ".." in rel.split("/"):
                raise ValueError(f"ungültiger Pfad im Archiv: {rel}")
            files[rel] = z.read(item)
    if "walkie.py" not in files:
        raise ValueError("Archiv enthält keinen Walkie")
    return files


def apply(root, files, repo, branch, sha):
    """Dateien in root ersetzen, verschwundene entfernen, UPDATE_FILE schreiben.
    -> True, wenn sich Paketlisten geändert haben (Pakete nachinstallieren)."""
    root = Path(root)
    old = info(root) or {}
    before = {name: _digest(root / name) for name in PACKAGE_FILES}
    # erst alles in einen Ordner daneben schreiben, dann Datei für Datei tauschen: bricht der
    # Download ab, bleibt die alte Installation ganz
    stage = Path(tempfile.mkdtemp(prefix=".walkie-update-", dir=root.parent))
    backup(root, files, old)
    try:
        for rel, data in files.items():
            dest = stage / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        for rel in files:
            target = root / rel
            if target.exists() and target.read_bytes() == files[rel]:
                continue                       # unverändert: nicht anfassen (laufende .cmd)
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(stage / rel, target)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    for rel in set(old.get("files") or []) - set(files):
        try:
            (root / rel).unlink()
        except OSError:
            pass
    state = {"repo": repo, "branch": branch, "sha": sha, "files": sorted(files)}
    if old.get("skip"):
        state["skip"] = old["skip"]
    _write_state(root, state)
    return any(_digest(root / name) != before[name] for name in PACKAGE_FILES)


def _write_state(root, state):
    tmp = Path(root) / (UPDATE_FILE + ".tmp")
    tmp.write_text(json.dumps(state, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, Path(root) / UPDATE_FILE)


def backup(root, files, old):
    """Alles sichern, was das Update ersetzt oder löscht, dazu den alten Stand (UPDATE_FILE)
    und dieses Modul selbst – damit guard() aus der bewährten Fassung läuft."""
    root = Path(root)
    dest = root / BACKUP_DIR
    shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True)
    keep = {rel for rel in files if (root / rel).exists() and (root / rel).read_bytes() != files[rel]}
    keep |= set(old.get("files") or []) - set(files)
    keep |= {UPDATE_FILE, "selfupdate.py"}
    for rel in keep:
        src = root / rel
        if src.is_file():
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest / rel)
    (dest / ".new-files.json").write_text(json.dumps(
        sorted(rel for rel in files if not (root / rel).exists())), encoding="utf-8")


def rollback(root, log=print):
    """Den Stand vor dem letzten Update wiederherstellen; den gescheiterten Commit merken, damit
    er nie wieder eingespielt wird. -> True, wenn es etwas zurückzuholen gab."""
    root = Path(root)
    src = root / BACKUP_DIR
    failed = (info(root) or {}).get("sha")
    if not (src / UPDATE_FILE).is_file():
        return False
    try:
        added = json.loads((src / ".new-files.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        added = []
    for rel in added:                          # im neuen Stand dazugekommen
        try:
            (root / rel).unlink()
        except OSError:
            pass
    for path in src.rglob("*"):
        rel = path.relative_to(src).as_posix()
        if path.is_file() and rel != ".new-files.json":
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, root / rel)
    state = info(root) or {}
    if failed and failed != state.get("sha"):
        state["skip"] = sorted(set(state.get("skip") or []) | {failed})[-20:]
        _write_state(root, state)
    shutil.rmtree(src, ignore_errors=True)
    log(f"update: {str(failed)[:7]} startete nicht – zurück auf {str(state.get('sha'))[:7]}")
    return True


def _no_window():
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}


def guard(root, python=None, log=print, timeout=180):
    """Neustart nach einem Update überwachen. Läuft aus BACKUP_DIR, also aus der alten, bewährten
    Fassung. Scheitert `cli.py restart` mit dem neuen Stand, alten Stand zurück und starten."""
    root = Path(root)
    py = python or sys.executable
    try:
        r = subprocess.run([py, str(root / "cli.py"), "restart"], capture_output=True,
                           timeout=timeout, cwd=str(root), **_no_window())
        if r.returncode == 0:
            return True
        log(f"update: Neustart meldet {r.returncode}: "
            f"{(r.stdout or b'').decode(errors='replace')[-300:]}")
    except (OSError, subprocess.TimeoutExpired) as ex:
        log(f"update: Neustart meldet: {ex}")
    # `cli.py start` gibt nach 20 s auf, auch wenn der Walkie noch hochfährt (erster Start nach
    # neuen Paketen, kalter Start unter Windows): erst nachsehen, ob er doch läuft
    for _ in range(RETRIES):
        time.sleep(RETRY_WAIT_S)
        try:
            r = subprocess.run([py, str(root / "cli.py"), "start"], capture_output=True,
                               timeout=timeout, cwd=str(root), **_no_window())
            if r.returncode == 0:               # „läuft schon“ oder jetzt gestartet
                log("update: läuft (startete nur langsam)")
                return True
        except (OSError, subprocess.TimeoutExpired) as ex:
            log(f"update: Start meldet: {ex}")
    # wirklich gescheitert: was noch halb läuft, beenden, dann den alten Stand zurück
    try:
        subprocess.run([py, str(root / "cli.py"), "stop"], capture_output=True, timeout=60,
                       cwd=str(root), **_no_window())
    except (OSError, subprocess.TimeoutExpired):
        pass
    if rollback(root, log=log):
        subprocess.run([py, str(root / "cli.py"), "start"], capture_output=True, timeout=timeout,
                       cwd=str(root), **_no_window())
    return False


def update(root=HERE, log=print, timeout=5):
    """Prüfen und bei neuem Stand aktualisieren. -> None (nichts zu tun) oder
    {"sha": …, "packages": bool}. Fehler (offline, GitHub nicht erreichbar) -> None."""
    cur = info(root)
    if not cur:
        return None
    branch = cur.get("branch") or "main"
    try:
        sha = target(cur, timeout)
        if not sha:
            return None
        files = unpack(_get(f"https://codeload.github.com/{cur['repo']}/zip/{sha}", 120))
        packages = apply(root, files, cur["repo"], branch, sha)
    except Exception as ex:  # noqa: BLE001 – Update ist nie wichtiger als der Start
        log(f"update: {ex}")
        return None
    log(f"update: {cur['sha'][:7]} -> {sha[:7]}" + (" (neue Pakete)" if packages else ""))
    return {"sha": sha, "packages": packages}


if __name__ == "__main__":
    if "--guard" in sys.argv:
        folder = Path(sys.argv[sys.argv.index("--guard") + 1])
        logfile = os.environ.get("WALKIE_UPDATE_LOG")

        def _log(msg):
            if logfile:
                try:
                    with open(logfile, "a", encoding="utf-8") as f:
                        f.write(msg + "\n")
                except OSError:
                    pass
        sys.exit(0 if guard(folder, log=_log) else 1)
    if "--check" in sys.argv:
        cur = info()
        print("keine ZIP-Installation (Git-Checkout?)" if not cur else
              f"neuer Stand: {check()}" if check() else f"aktuell ({cur['sha'][:7]})")
    else:
        print(update() or "nichts zu tun")
