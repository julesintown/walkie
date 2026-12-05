"""Temporary Linux Bluetooth profiles, scoped to active Walkie recordings."""
import json
import subprocess
import threading
import time


def pactl(*args):
    result = subprocess.run(["pactl", *args], capture_output=True, text=True, timeout=1)
    result.check_returncode()
    return result.stdout.strip()


def address(node):
    prefix, _, rest = node.partition(".")
    if prefix not in ("bluez_input", "bluez_output", "bluez_card", "bluez_sink", "bluez_source"):
        return ""
    return rest.split(".")[0].replace(":", "_").upper()


def select_card(cards, mic, sink):
    candidates = []
    for card in cards:
        addr = address(card["name"])
        if not addr:
            continue
        props = card.get("properties", {})
        labels = [props.get(k) for k in ("device.description", "device.alias", "bluez.alias")]
        if mic:
            if address(mic) != addr and mic.casefold() not in [s.casefold() for s in labels if s]:
                continue
        elif address(sink) != addr:
            continue
        candidates.append(card)
    return candidates[0] if len(candidates) == 1 else None


def capture_profile(profile):
    return profile.replace("_", "-").startswith(("headset-head-unit", "handsfree-head-unit"))


LEAVE_LIMIT = 10      # s: a recording that never calls release() must not block playback
SINK_WAIT = 4         # s: how long the music output may take to come back


class HeadsetAudio:
    def __init__(self, buttons, log, media=None):
        """media: optional object with playing() -> set of players and resume(players).
        Some players (e.g. Spotify) pause themselves when the profile switch removes their
        output; they are resumed once the headset's music output is back."""
        self.buttons = buttons
        self.log = log
        self.media = media
        self.lock = threading.Lock()
        self.users = {}
        self.changed = {}
        self.resume = {}           # card -> players that were playing before our switch
        self.leaving = {}          # owner -> time: recording ended, profile not restored yet
        self.settled = threading.Condition(self.lock)
        self.closed = threading.Event()

    def prepare(self, owner, mic, headset="auto"):
        if self.closed.is_set():
            return mic
        with self.lock:
            if self.closed.is_set():
                return mic
            try:
                cards = json.loads(pactl("-f", "json", "list", "cards"))
                selected = mic
                if not selected and headset.lower() not in ("auto", "off", ""):
                    selected = headset.removesuffix(" (AVRCP)")
                card = select_card(cards, selected, "" if selected else pactl("get-default-sink"))
                if not card:
                    return mic
                name = card["name"]
                addr = address(name)
                profiles = card.get("profiles", {})
                profile = card["active_profile"]
                if capture_profile(profile) and name not in self.changed:
                    # Already in the headset profile (e.g. left over from a restart or crash):
                    # still return to A2DP afterwards, unless another app keeps recording.
                    a2dp = next((p for p in ("a2dp-sink", *sorted(profiles)) if p in profiles
                                 and p.startswith("a2dp") and profiles[p].get("available") != "no"),
                                None)
                    if a2dp:
                        self.changed[name] = (a2dp, profile)
                if not capture_profile(profile):
                    target = next((p for p in sorted(profiles) if capture_profile(p)
                                   and profiles[p].get("available") != "no"), None)
                    if not target:
                        return mic
                    playing = self._playing()
                    pactl("set-card-profile", name, target)
                    self.changed[name] = (profile, target)
                    self.resume[name] = self.resume.get(name, set()) | playing
                self.users[owner] = name
                deadline = time.monotonic() + 3
                while not self.closed.is_set() and time.monotonic() < deadline:
                    for src in json.loads(pactl("-f", "json", "list", "sources")):
                        if address(src["name"]) == addr and not src["name"].endswith(".monitor"):
                            self.buttons.start()
                            return src["name"]
                    self.closed.wait(0.1)
            except (OSError, ValueError, subprocess.SubprocessError) as ex:
                self.log(f"Headset: {ex}")
            return mic

    def leave(self, owner):
        """The recording has ended; release(owner) follows once its tail is through.
        Until then wait_settled() holds back playback that would otherwise open the
        headset-profile output and hang when it disappears."""
        with self.lock:
            if owner in self.users:
                self.leaving[owner] = time.monotonic()

    def wait_settled(self, timeout=8):
        """Wait until ended recordings have returned the headset to its music profile.
        -> False if it took longer than timeout."""
        def done():
            now = time.monotonic()
            return self.closed.is_set() or all(now - t > LEAVE_LIMIT for t in self.leaving.values())
        deadline = time.monotonic() + timeout
        with self.settled:
            while not done():
                left = deadline - time.monotonic()
                if left <= 0:
                    return False
                self.settled.wait(min(left, 0.5))   # also notices LEAVE_LIMIT running out
            return True

    def release(self, owner):
        with self.lock:
            self.users.pop(owner, None)
            try:
                self._restore()
            finally:
                self.leaving.pop(owner, None)
                self.settled.notify_all()

    def _restore(self):
        if not self.users:
            self.buttons.stop()
        for name, (original, target) in list(self.changed.items()):
            if name in self.users.values():
                continue
            try:
                cards = json.loads(pactl("-f", "json", "list", "cards"))
                if any(c["name"] == name and c["active_profile"] == target for c in cards):
                    sources = json.loads(pactl("-f", "json", "list", "sources"))
                    ids = {s["index"] for s in sources if address(s["name"]) == address(name)}
                    streams = json.loads(pactl("-f", "json", "list", "source-outputs"))
                    if any(s["source"] in ids and not s.get("corked") for s in streams):
                        continue
                    pactl("set-card-profile", name, original)
                    if self._wait_sink(name):
                        self._resume_later(name)
                del self.changed[name]
                self.resume.pop(name, None)
            except (OSError, ValueError, subprocess.SubprocessError) as ex:
                self.log(f"Headset-Profil: {ex}")

    def _playing(self):
        if self.media is None:
            return set()
        try:
            return set(self.media.playing())
        except Exception as ex:  # noqa: BLE001 - music must never block the microphone
            self.log(f"Headset-Musik: {ex!r}")
            return set()

    def _wait_sink(self, name):
        """After switching back: wait for the headset's music output, so that playback
        (Walkie's voice, resumed music) never starts on the laptop speakers or in between."""
        addr = address(name)
        deadline = time.monotonic() + SINK_WAIT
        while True:
            try:
                sinks = json.loads(pactl("-f", "json", "list", "sinks"))
                if any(address(s["name"]) == addr for s in sinks):
                    return True
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
            if time.monotonic() > deadline or self.closed.is_set():
                self.log("Headset: Musikausgang kam nicht zurück")
                return False
            time.sleep(0.05)

    def _resume_later(self, name):
        """Resume the players that paused when their output went away (in the background:
        a hanging player must not hold up the next recording)."""
        players = self.resume.pop(name, None)
        if not players or self.media is None:
            return

        def run():
            with self.lock:
                if name in self.changed:   # the next recording already switched again
                    self.resume[name] = self.resume.get(name, set()) | players
                    return
            try:
                self.media.resume(players)
            except Exception as ex:  # noqa: BLE001
                self.log(f"Headset-Musik: {ex!r}")

        threading.Thread(target=run, name="headset-resume", daemon=True).start()

    def retry(self):
        while not self.closed.wait(5):
            with self.lock:
                if self.changed:
                    self._restore()

    def close(self):
        self.closed.set()

        def finish():
            with self.lock:
                self.users.clear()
                self._restore()

        worker = threading.Thread(target=finish, daemon=True)
        worker.start()
        # The caller exits the process after cleanup. Allow time for the
        # bounded pactl calls and the button listener to release their devices.
        worker.join(timeout=10)
        if worker.is_alive():
            self.log("Zeitlimit bei der Freigabe des Headset-Profils erreicht")
