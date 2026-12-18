"""microSD readiness and write windows.

Y2Linux mounts a healthy FAT/exFAT card read-only ("protected") and makes it
writable only while a named holder keeps a write window open
(`y2-platform media write --holder y2-dlp --seconds N`); the platform's 3 s
reconcile tick remounts it read-only once no window is left. A card with
filesystem errors (e.g. after a forced power-off) stays read-only until it is
repaired. While USB is attached the platform's own `usb` holder keeps the card
writable, which hides a missing window during SSH testing.
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Iterator

from .config import DEFAULT_SDCARD_ROOT

PLATFORM_BIN = "/usr/sbin/y2-platform"
HOLDER = "y2-dlp"
# A window is renewed well before it ends; the platform clamps holds to 600 s.
DOWNLOAD_WINDOW_SECONDS = 180
RENEW_EVERY_SECONDS = 60.0
SHORT_WINDOW_SECONDS = 30

READ_ONLY_MESSAGE = "microSD is read-only - check/repair the card"

# `y2-platform media write` refusal codes, in the owner's words.
_WINDOW_ERRORS = {
    "card_has_errors": (
        "microSD has filesystem errors and is read-only - repair it "
        "(Settings > Storage) or check it on a computer"
    ),
    "card_being_checked": "microSD is still being checked - try again in a minute",
    "media_operation_in_progress": "microSD is busy (check or repair running) - try again shortly",
    "not_mounted": "No microSD card mounted",
    "remount_failed": READ_ONLY_MESSAGE,
}

Runner = Callable[[list[str]], "subprocess.CompletedProcess[str]"]


def sd_root() -> str:
    return os.path.normpath(os.environ.get("Y2_DLP_SDCARD_ROOT", DEFAULT_SDCARD_ROOT))


def bypassed() -> bool:
    """Tests and off-device runs write anywhere and manage no windows."""
    return os.environ.get("Y2_DLP_ALLOW_ANY_OUTPUT_DIR") == "1"


def is_mounted(root: str | None = None, mounts_path: str = "/proc/mounts") -> bool:
    root = root or sd_root()
    if not os.path.isdir(root):
        return False
    try:
        mounts = Path(mounts_path).read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return os.path.ismount(root)
    return any(line.split()[1:2] == [root] for line in mounts.splitlines())


def is_writable(root: str | None = None) -> bool:
    """The mount is rw *now* (a read-only mount fails access(W_OK) with EROFS)."""
    root = root or sd_root()
    try:
        if os.statvfs(root).f_flag & os.ST_RDONLY:
            return False
    except OSError:
        return False
    return os.access(root, os.W_OK)


# The platform keeps ONE hold for the "y2-dlp" holder: a release drops it
# for everyone, and a new hold replaces the old one's end. y2-dlp opens
# windows from several threads (a download, an AI re-tag job, a web edit),
# so the windows open in this process share that hold: each one asks for
# at least the longest open one's seconds, and only the last to close
# releases it. The lock also keeps an open from racing that release.
_held: set["WriteWindow"] = set()
_held_lock = threading.Lock()


def _longest(seconds: int) -> int:
    return max([seconds, *(w.seconds for w in _held)])


def _run(argv: list[str]) -> "subprocess.CompletedProcess[str]":
    return subprocess.run(argv, capture_output=True, text=True, timeout=20.0, check=False)


class WriteWindow:
    """Holds y2-dlp's write window on the card, renewing it until closed."""

    def __init__(
        self,
        seconds: int = DOWNLOAD_WINDOW_SECONDS,
        renew_every: float | None = RENEW_EVERY_SECONDS,
        runner: Runner = _run,
        platform_bin: str = PLATFORM_BIN,
    ) -> None:
        self.seconds = seconds
        self.renew_every = renew_every
        self._runner = runner
        self._bin = platform_bin
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._opened = False

    def managed(self) -> bool:
        return not bypassed() and os.access(self._bin, os.X_OK)

    def _call(self, release: bool, seconds: int | None = None) -> tuple[bool, str]:
        seconds = self.seconds if seconds is None else seconds
        argv = [self._bin, "media", "write", "--holder", HOLDER, "--seconds", str(seconds), "--json"]
        if release:
            argv.append("--release")
        try:
            proc = self._runner(argv)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return False, f"y2-platform failed: {exc}"
        try:
            answer = json.loads(proc.stdout or "{}")
        except json.JSONDecodeError:
            answer = {}
        if proc.returncode == 0 and (release or answer.get("writable", True)):
            return True, ""
        reason = str(answer.get("failure") or answer.get("reason") or "")
        if not reason and "invalid choice" in (proc.stderr or ""):
            # An image from before the y2-dlp holder existed.
            return False, "This Y2Linux image can't unlock the microSD for y2-dlp - update the image"
        return False, _WINDOW_ERRORS.get(reason, READ_ONLY_MESSAGE)

    def open(self) -> tuple[bool, str]:
        """Open the window and confirm the card is writable. Returns (ok, error)."""
        if bypassed():
            return True, ""
        if not is_mounted():
            return False, f"microSD not mounted at {sd_root()}"
        if self.managed():
            with _held_lock:
                ok, err = self._call(release=False, seconds=_longest(self.seconds))
                if not ok:
                    # A card the owner made always-writable needs no window.
                    return (True, "") if is_writable() else (False, err)
                self._opened = True
                _held.add(self)
            if self.renew_every:
                self._thread = threading.Thread(target=self._renew, name="y2-dlp-sd-window", daemon=True)
                self._thread.start()
        if not is_writable():
            self.close()
            return False, READ_ONLY_MESSAGE
        return True, ""

    def _renew(self) -> None:
        assert self.renew_every is not None
        while not self._stop.wait(self.renew_every):
            with _held_lock:
                seconds = _longest(self.seconds)
            self._call(release=False, seconds=seconds)

    def close(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        with _held_lock:
            if self._opened:
                self._opened = False
                _held.discard(self)
                if not _held:  # the last one open: give the card back
                    self._call(release=True)


@contextmanager
def short_write(seconds: int = SHORT_WINDOW_SECONDS) -> Iterator[tuple[bool, str]]:
    """A brief window around a small write (config.json, queue.txt, key drop)."""
    window = WriteWindow(seconds=seconds, renew_every=None)
    result = window.open()
    try:
        yield result
    finally:
        window.close()
