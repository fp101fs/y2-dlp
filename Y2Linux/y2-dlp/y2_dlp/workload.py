"""Y2Linux workload lease: keeps the player awake (and its cores online) while y2-dlp works.

With the screen dark on battery, Reborn asks the platform for deep suspend after
60 s and the kernel parks CPU cores. Nothing told the platform a download was
running, so the Y2 suspended mid-download: the web UI stopped answering and the
download stalled until the next wake (seen on 0.2.1: /api/status silent from
the screen blank until a button press, ~160 s).

This takes the same lease as `y2-platform`'s own network transfers
(platform/crates/y2-platform/src/commands/workload.rs):

- a shared flock on /run/y2/activity.lock: the sleep helper takes it
  exclusively before it quiesces anything, so sleep is refused
  (`activity_operation`) while we hold it;
- a `NetworkTransfer 3000` hint on /dev/y2-workload, renewed every second:
  restores parked cores, sets a 598 MHz floor and tells Reborn the network is
  in use (no Wi-Fi idle power-down, no automatic sleep attempts).

Both are best-effort: a missing device or lock never fails the work.
"""

from __future__ import annotations

import fcntl
import os
import threading
from typing import Any

ACTIVITY_LOCK = "/run/y2/activity.lock"
WORKLOAD_DEVICE = "/dev/y2-workload"
LEASE_CLASS = "NetworkTransfer"
LEASE_MS = 3000
RENEW_SECONDS = 1.0


class WorkloadLease:
    """Context manager; reentrant use is not supported (take one per task)."""

    def __init__(
        self,
        lock_path: str = ACTIVITY_LOCK,
        device_path: str = WORKLOAD_DEVICE,
        renew_seconds: float = RENEW_SECONDS,
    ) -> None:
        self.lock_path = lock_path
        self.device_path = device_path
        self.renew_seconds = renew_seconds
        self._lock_fd: int | None = None
        self._hint_fd: int | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def holds_activity(self) -> bool:
        return self._lock_fd is not None

    @property
    def holds_hint(self) -> bool:
        return self._hint_fd is not None

    def acquire(self) -> "WorkloadLease":
        self._take_activity()
        self._take_hint()
        return self

    def release(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        for attr in ("_hint_fd", "_lock_fd"):
            fd = getattr(self, attr)
            if fd is not None:
                try:
                    os.close(fd)  # closing drops the kernel lease and the flock
                except OSError:
                    pass
                setattr(self, attr, None)

    def __enter__(self) -> "WorkloadLease":
        return self.acquire()

    def __exit__(self, *_exc: Any) -> None:
        self.release()

    def _take_activity(self) -> None:
        # Only on a Y2Linux player: never create the platform's /run/y2.
        if not os.path.isdir(os.path.dirname(self.lock_path)):
            return
        try:
            fd = os.open(
                self.lock_path,
                os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC,
                0o600,
            )
        except OSError:
            return
        try:
            # Non-blocking: while a sleep is being entered or restored the
            # helper holds it exclusively; the download goes on without it.
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            return
        self._lock_fd = fd

    def _take_hint(self) -> None:
        try:
            fd = os.open(self.device_path, os.O_WRONLY | os.O_CLOEXEC)
        except OSError:
            return
        self._hint_fd = fd
        if not self._write_hint():
            os.close(fd)
            self._hint_fd = None
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._renew_loop, name="y2-dlp-workload", daemon=True
        )
        self._thread.start()

    def _write_hint(self) -> bool:
        payload = f"{LEASE_CLASS} {LEASE_MS}\n".encode()
        fd = self._hint_fd
        if fd is None:
            return False
        try:
            # One write per request: the device parses each write whole.
            return os.write(fd, payload) == len(payload)
        except OSError:
            return False

    def _renew_loop(self) -> None:
        while not self._stop.wait(self.renew_seconds):
            if not self._write_hint():
                return
