"""Fenster einer Claude-Session nach vorne holen („Zeig mir das“).

Ausgangspunkt ist die PID des Claude-Code-Prozesses (meldet der Plugin-Mod). Gesucht wird das
Fenster, dessen Prozess ein Vorfahre davon ist (das Terminal, in dem die Session läuft).

  KDE (Wayland/X11): KWin-Skript über D-Bus
  andere X11-Desktops: wmctrl bzw. xdotool, falls installiert
  macOS: die Terminal-App aktivieren (genaues Fenster: nicht ohne Weiteres möglich)
  Windows: EnumWindows + SetForegroundWindow

raise_pid(pid) -> True, wenn ein Weg da war (ob das Fenster wirklich vorne ist, meldet kein
System zuverlässig zurück). GNOME unter Wayland erlaubt es Programmen nicht – dann False.
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def ancestors(pid, limit=12):
    """PID und ihre Elternprozesse (Linux/macOS über ps, Windows über WMI/ctypes)."""
    out = []
    while pid and pid > 1 and len(out) < limit:
        out.append(pid)
        pid = _parent(pid)
    return out


def _parent(pid):
    try:
        if sys.platform.startswith("linux"):
            for line in Path(f"/proc/{pid}/status").read_text().splitlines():
                if line.startswith("PPid:"):
                    return int(line.split()[1])
        elif sys.platform == "win32":
            return _win_parent(pid)
        else:
            r = subprocess.run(["ps", "-o", "ppid=", "-p", str(pid)], capture_output=True,
                               text=True, timeout=3)
            return int(r.stdout.strip() or 0)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return 0


def raise_pid(pid, log=lambda m: None):
    if not pid:
        return False
    chain = ancestors(int(pid))
    try:
        if sys.platform == "win32":
            return _raise_windows(chain)
        if sys.platform == "darwin":
            return _raise_mac(chain)
        if _kwin_available():
            return _raise_kwin(chain)
        if os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
            return _raise_x11(chain)
    except Exception as ex:  # noqa: BLE001
        log(f"fenster: {ex}")
    return False


# ------------------------------------------------------------------ KDE
def _qdbus():
    return shutil.which("qdbus6") or shutil.which("qdbus")


def _kwin_available():
    q = _qdbus()
    if not q:
        return False
    r = subprocess.run([q, "org.kde.KWin", "/Scripting"], capture_output=True, text=True, timeout=3)
    return r.returncode == 0 and "loadScript" in r.stdout


def _raise_kwin(chain):
    q = _qdbus()
    script = (
        "const pids = [%s];\n"
        "const wins = workspace.windowList ? workspace.windowList() : workspace.clientList();\n"
        "for (const p of pids) {\n"
        "  const w = wins.find(x => x.pid === p);\n"
        "  if (w) { if (w.minimized) w.minimized = false; workspace.activeWindow = w; break; }\n"
        "}\n" % ", ".join(str(p) for p in chain))
    fd, path = tempfile.mkstemp(suffix=".js", prefix="walkie-raise-")
    with os.fdopen(fd, "w") as f:
        f.write(script)
    name = f"walkie-raise-{os.getpid()}"
    try:
        subprocess.run([q, "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", name],
                       capture_output=True, timeout=3)
        subprocess.run([q, "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.loadScript",
                        path, name], capture_output=True, timeout=3, check=True)
        subprocess.run([q, "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.start"],
                       capture_output=True, timeout=3)
        subprocess.run([q, "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", name],
                       capture_output=True, timeout=3)
        return True
    finally:
        os.unlink(path)


# ------------------------------------------------------------------ X11
def _raise_x11(chain):
    if shutil.which("wmctrl"):
        r = subprocess.run(["wmctrl", "-lp"], capture_output=True, text=True, timeout=3)
        for line in r.stdout.splitlines():
            parts = line.split(None, 4)
            if len(parts) >= 3 and parts[2].isdigit() and int(parts[2]) in chain:
                subprocess.run(["wmctrl", "-ia", parts[0]], timeout=3)
                return True
    if shutil.which("xdotool"):
        for p in chain:
            r = subprocess.run(["xdotool", "search", "--pid", str(p)], capture_output=True,
                               text=True, timeout=3)
            ids = r.stdout.split()
            if ids:
                subprocess.run(["xdotool", "windowactivate", ids[-1]], timeout=3)
                return True
    return False


# ------------------------------------------------------------------ macOS
def _raise_mac(chain):
    """Erst nativ (NSRunningApplication: keine Rückfrage), sonst über System Events
    (fragt beim ersten Mal nach der Erlaubnis, System Events zu steuern)."""
    try:
        from AppKit import NSApplicationActivateIgnoringOtherApps, NSRunningApplication
        for p in chain:
            app = NSRunningApplication.runningApplicationWithProcessIdentifier_(p)
            if app is not None and app.activationPolicy() == 0:   # 0 = normale App mit Fenster
                if app.activateWithOptions_(NSApplicationActivateIgnoringOtherApps):
                    return True
    except Exception:  # noqa: BLE001 – ohne pyobjc: der alte Weg
        pass
    for p in chain:
        r = subprocess.run(["osascript", "-e",
                            'tell application "System Events" to set frontmost of (first process '
                            f'whose unix id is {p}) to true'], capture_output=True, timeout=5)
        if r.returncode == 0:
            return True
    return False


# ------------------------------------------------------------------ Windows
def _win_parent(pid):
    import ctypes
    from ctypes import wintypes

    class PROCESSENTRY32(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_void_p),
                    ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                    ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_char * 260)]
    k = ctypes.windll.kernel32
    snap = k.CreateToolhelp32Snapshot(0x2, 0)
    e = PROCESSENTRY32()
    e.dwSize = ctypes.sizeof(e)
    try:
        ok = k.Process32First(snap, ctypes.byref(e))
        while ok:
            if e.th32ProcessID == pid:
                return e.th32ParentProcessID
            ok = k.Process32Next(snap, ctypes.byref(e))
    finally:
        k.CloseHandle(snap)
    return 0


def _raise_windows(chain):
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value in chain:
                found.append((chain.index(pid.value), hwnd))
        return True
    user32.EnumWindows(each, 0)
    if not found:
        return False
    hwnd = sorted(found)[0][1]
    user32.ShowWindow(hwnd, 9)                  # SW_RESTORE
    user32.SetForegroundWindow(hwnd)
    return True


TERMINAL_HOSTS = {"windowsterminal", "openconsole", "conhost", "wezterm-gui", "alacritty",
                  "mintty", "tabby", "hyper", "kitty", "warp", "cmd", "powershell", "pwsh", "wsl",
                  "wslhost", "ubuntu", "debian", "conemu64", "conemu"}


def raise_title(names, log=lambda m: None):
    """Windows: das vorderste sichtbare Fenster (auch minimiert), dessen Titel einen der names
    enthält, nach vorne holen. Für Sessions, deren PID kein Windows-Prozess ist (Claude in WSL)
    oder deren Prozess kein eigenes Fenster hat. -> True, wenn eines gefunden wurde."""
    if sys.platform != "win32":
        return False
    wanted = [n.lower() for n in names if n and len(n) >= 3]
    if not wanted:
        return False
    try:
        table = process_names()
    except Exception:  # noqa: BLE001
        return False
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    own = os.getpid()
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or user32.GetWindowLongW(hwnd, -20) & 0x80:
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n == 0:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        title = buf.value.lower()
        exe = table.get(pid.value, (0, ""))[1].removesuffix(".exe")
        # nur Terminalfenster: sonst käme ein Editor oder Browser mit dem Projektnamen im Titel
        if pid.value != own and exe in TERMINAL_HOSTS and any(w in title for w in wanted):
            found.append(hwnd)                  # EnumWindows: vorderstes zuerst
        return True
    user32.EnumWindows(each, 0)
    if not found:
        return False
    log(f"fenster über titel: {wanted}")
    user32.ShowWindow(found[0], 9)              # SW_RESTORE
    user32.SetForegroundWindow(found[0])
    return True


# ------------------------------------------------------------------ Konsole (Windows)
# Agents ohne Walkie-Plugin (Antigravity, Codex, Gemini) holen kein Postfach ab. Unter Windows
# schreibt der Walkie einen Satz direkt in den Eingabepuffer ihrer Konsole – wie getippt, aber
# ohne das Fenster nach vorne holen zu müssen und ohne Tastendrücke auf dem Desktop.
# Weil AttachConsole für den ganzen Prozess gilt, macht das ein kurzer Hilfsprozess:
#   python windows.py type <pid>   (Text auf stdin, UTF-8)


def process_names(chain=None):
    """{pid: (eltern-pid, exe-name klein)} aller Prozesse (Windows, ein Schnappschuss)."""
    import ctypes
    from ctypes import wintypes

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_void_p),
                    ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                    ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]
    k = ctypes.windll.kernel32
    snap = k.CreateToolhelp32Snapshot(0x2, 0)
    e = PROCESSENTRY32W()
    e.dwSize = ctypes.sizeof(e)
    out = {}
    try:
        ok = k.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            out[e.th32ProcessID] = (e.th32ParentProcessID, e.szExeFile.lower())
            ok = k.Process32NextW(snap, ctypes.byref(e))
    finally:
        k.CloseHandle(snap)
    return out


def agent_pid(names, start=None):
    """PID des nächsten Vorfahren, dessen Programmname (ohne .exe) in names steht – z. B. der
    agy-Prozess, der gerade einen Hook ausführt. 0, wenn keiner passt."""
    names = {n.lower() for n in names}
    pid = start or os.getpid()
    if sys.platform == "win32":
        try:
            table = process_names()
        except Exception:  # noqa: BLE001
            return 0
        for _ in range(12):
            parent, exe = table.get(pid, (0, ""))
            if exe.removesuffix(".exe") in names:
                return pid
            if not parent or parent == pid:
                return 0
            pid = parent
        return 0
    for _ in range(12):
        try:
            comm = Path(f"/proc/{pid}/comm").read_text().strip().lower()
        except OSError:
            return 0
        if comm in names:
            return pid
        pid = _parent(pid)
        if pid <= 1:
            return 0
    return 0


def pid_alive(pid):
    if not pid:
        return False
    if sys.platform == "win32":
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, int(pid))       # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        try:
            code = ctypes.c_ulong()
            return bool(k.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259
        finally:
            k.CloseHandle(h)
    try:
        os.kill(int(pid), 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


def type_into_console(pid, text, timeout=10):
    """Satz in die Konsole des Prozesses pid schreiben und abschicken (Windows). True, wenn
    der Eingabepuffer ihn angenommen hat."""
    if sys.platform != "win32" or not pid:
        return False
    try:
        r = subprocess.run([sys.executable, os.path.abspath(__file__), "type", str(int(pid))],
                           input=text.encode("utf-8"), capture_output=True, timeout=timeout,
                           creationflags=0x08000000)                 # CREATE_NO_WINDOW
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _type_here(pid, text):
    """Im Hilfsprozess: an die Konsole von pid hängen und Tasten-Ereignisse hineinschreiben."""
    import ctypes
    from ctypes import wintypes

    class KEY_EVENT_RECORD(ctypes.Structure):
        _fields_ = [("bKeyDown", wintypes.BOOL), ("wRepeatCount", wintypes.WORD),
                    ("wVirtualKeyCode", wintypes.WORD), ("wVirtualScanCode", wintypes.WORD),
                    ("UnicodeChar", wintypes.WORD), ("dwControlKeyState", wintypes.DWORD)]

    class INPUT_RECORD(ctypes.Structure):
        class _U(ctypes.Union):
            _fields_ = [("KeyEvent", KEY_EVENT_RECORD), ("_pad", ctypes.c_byte * 16)]
        _fields_ = [("EventType", wintypes.WORD), ("Event", _U)]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    k.FreeConsole()
    if not k.AttachConsole(int(pid)):
        return 2
    h = k.CreateFileW("CONIN$", 0xC0000000, 0x3, None, 3, 0, None)   # lesen+schreiben, teilen
    if not h or h == wintypes.HANDLE(-1).value:
        return 3

    def write(units, vk=0):
        records = []
        for u in units:
            for down in (True, False):
                r = INPUT_RECORD()
                r.EventType = 1                                      # KEY_EVENT
                r.Event.KeyEvent.bKeyDown = down
                r.Event.KeyEvent.wRepeatCount = 1
                r.Event.KeyEvent.wVirtualKeyCode = vk
                r.Event.KeyEvent.UnicodeChar = u
                records.append(r)
        arr = (INPUT_RECORD * len(records))(*records)
        written = wintypes.DWORD()
        return k.WriteConsoleInputW(h, arr, len(records), ctypes.byref(written)) \
            and written.value == len(records)

    import struct
    import time
    raw = " ".join(text.split()).encode("utf-16-le")                 # eine Zeile
    ok = write(struct.unpack(f"<{len(raw) // 2}H", raw))
    time.sleep(0.3)               # getrennt vom Text: sonst gilt Enter als Teil eines Einfügens
    ok = ok and write([13], vk=0x0D)
    k.CloseHandle(h)
    k.FreeConsole()
    return 0 if ok else 4


def foreground_pid():
    """Windows: PID des Programms, dem das Fenster im Vordergrund gehört (sonst 0)."""
    if sys.platform != "win32":
        return 0
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
        return int(pid.value)
    except Exception:  # noqa: BLE001
        return 0


def in_front(front, pids):
    """Welche der Session-PIDs gehören zum Vordergrundprogramm front (es ist ihr Vorfahre,
    z. B. das Terminal, in dem sie läuft)? Ein Prozess-Schnappschuss für alle."""
    if not front or not pids or sys.platform != "win32":
        return set()
    try:
        table = process_names()
    except Exception:  # noqa: BLE001
        return set()
    out = set()
    for pid in pids:
        cur = pid
        for _ in range(12):
            if cur == front:
                out.add(pid)
                break
            parent = table.get(cur, (0, ""))[0]
            if not parent or parent == cur:
                break
            cur = parent
    return out


if __name__ == "__main__" and sys.argv[1:2] == ["type"]:
    sys.exit(_type_here(int(sys.argv[2]), sys.stdin.buffer.read().decode("utf-8")))
