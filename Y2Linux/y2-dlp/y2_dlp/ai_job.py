"""The AI re-tag job: one at a time, in the daemon's background.

A job re-tags a list of library songs with ai_retag (propose_many, then the
optional iTunes covers, then Run.write with its undo log) and shows its
progress in status.json under "ai_retag":

    {"state": "running", "done": 40, "total": 312, "fixed": 31, "skipped": 9,
     "current": "/media/sd/Music/x.m4a", "message": "", "run": "...", ...}

States: idle (never ran), running, waiting (the AI's rate limit: the job
sleeps and goes on by itself; `resume_in` says how long), cancelling, and
at the end done, cancelled or error (`message` says why). An undo of the
last run is a job too: undoing, then undone (`fixed` = songs put back,
`skipped` = songs changed since or gone) or error. `undo_runs` says how
many runs can still be undone. A failure to reach
the AI is tried again a few times before the job gives up; a read-only card
stops it at once. "skipped" counts the songs left as they were: the AI was
unsure, nothing would change, or the file could not be read or written.

While it runs the job holds the workload lease (the Y2 stays awake) and
opens the card for writing only around writes: one window, kept while
songs are being written and given back after IDLE_CLOSE quiet seconds (an
AI answer takes up to minutes). When it ends having changed a song, Reborn
is asked to rescan the library.
"""

from __future__ import annotations

import os
import threading
import time
from typing import Any, Callable, Sequence

from . import ai, ai_retag, reborn_ctl
from .config import Config
from .library import AUDIO_EXTS, Library, audio_paths, inside, library_roots
from .sdcard import WriteWindow
from .workload import WorkloadLease

MAX_FAILURES = 3  # tries in a row the AI may fail before the job stops
RETRY_WAIT = 30.0  # seconds between them
MIN_WAIT = 1.0
IDLE_CLOSE = 10.0  # seconds without a write before the card goes back to read-only

RUNNING = ("running", "waiting", "cancelling", "undoing")


def song_paths(paths: Sequence[str] | str, roots: Sequence[str] | None = None) -> tuple[list[str], int]:
    """The library songs `paths` name: a song file stays itself, a folder
    gives every song under it (in name order). Returns (songs, ignored):
    ignored counts names that are not a song or folder of the library."""
    roots = list(roots) if roots is not None else library_roots()
    if isinstance(paths, str):
        paths = [paths]
    out: list[str] = []
    ignored = 0
    for p in paths:
        if not isinstance(p, str) or not p or not inside(p, roots):
            ignored += 1
        elif os.path.isdir(p):
            out.extend(sorted(audio_paths([p], roots)))
        elif os.path.isfile(p) and p.lower().endswith(AUDIO_EXTS):
            out.append(p)
        else:
            ignored += 1
    return list(dict.fromkeys(out)), ignored


class SharedWindow:
    """One write window for a job's many short writes. Library opens and
    closes a window around each write; this keeps the real one open and
    closes it once no write came for `idle` seconds (or at shut())."""

    def __init__(self, window_fn: Callable[[], Any] = WriteWindow, idle: float = IDLE_CLOSE,
                 timer_fn: Callable[[float, Callable[[], None]], Any] = threading.Timer) -> None:
        self._window_fn = window_fn
        self._idle = idle
        self._timer_fn = timer_fn
        self._lock = threading.Lock()
        self._window: Any = None
        self._timer: Any = None
        self.opened = 0  # real windows opened (tests)

    def handle(self) -> "_Handle":
        return _Handle(self)

    def open(self) -> tuple[bool, str]:
        with self._lock:
            self._cancel_timer()
            if self._window is None:
                window = self._window_fn()
                ok, err = window.open()
                if not ok:
                    return ok, err
                self._window = window
                self.opened += 1
            return True, ""

    def release(self) -> None:
        with self._lock:
            if self._window is None:
                return
            self._cancel_timer()
            self._timer = self._timer_fn(self._idle, self.shut)
            if hasattr(self._timer, "daemon"):
                self._timer.daemon = True
            if hasattr(self._timer, "start"):
                self._timer.start()

    def shut(self) -> None:
        with self._lock:
            self._cancel_timer()
            window, self._window = self._window, None
        if window is not None:
            window.close()

    @property
    def is_open(self) -> bool:
        return self._window is not None

    def _cancel_timer(self) -> None:
        if self._timer is not None and hasattr(self._timer, "cancel"):
            self._timer.cancel()
        self._timer = None


class _Handle:
    """What Library's window_fn returns: open/close map to the shared window."""

    def __init__(self, shared: SharedWindow) -> None:
        self._shared = shared

    def open(self) -> tuple[bool, str]:
        return self._shared.open()

    def close(self) -> None:
        self._shared.release()


class AiRetagJob:
    def __init__(
        self,
        cfg: Config,
        on_change: Callable[[], None] = lambda: None,
        client_fn: Callable[[Config], Any] = ai.Client.from_config,
        library_fn: Callable[[Callable[[], Any]], Library] = lambda window_fn: Library(window_fn=window_fn),
        covers_fn: Callable[[Config], Any] = lambda cfg: ai_retag.Covers(enabled=cfg.online_tags),
        propose: Callable[..., Any] = ai_retag.propose_many,
        undo: Callable[..., dict[str, int]] = ai_retag.undo_last,
        rescan: Callable[[], Any] = reborn_ctl.scan,
        lease_fn: Callable[[], Any] = WorkloadLease,
        window_fn: Callable[[], Any] = WriteWindow,
        timer_fn: Callable[[float, Callable[[], None]], Any] = threading.Timer,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] | None = None,
        spawn: Callable[[Callable[[], None]], None] | None = None,
    ) -> None:
        self.cfg = cfg
        self._on_change = on_change
        self._client_fn = client_fn
        self._library_fn = library_fn
        self._covers_fn = covers_fn
        self._propose = propose
        self._undo = undo
        self._rescan = rescan
        self._lease_fn = lease_fn
        self._window_fn = window_fn
        self._timer_fn = timer_fn
        self._clock = clock
        self._cancel = threading.Event()
        self._sleep = sleep or (lambda s: self._cancel.wait(s))
        self._spawn = spawn or (lambda target: threading.Thread(
            target=target, name="y2-dlp-ai-retag", daemon=True).start())
        self._lock = threading.Lock()
        self._state: dict[str, Any] = self._fresh("idle", 0)
        self._resume_at = 0.0
        self._undo_runs: int | None = None  # read from the log when first asked

    @staticmethod
    def _fresh(state: str, total: int) -> dict[str, Any]:
        return {"state": state, "done": 0, "total": total, "fixed": 0, "skipped": 0,
                "current": "", "message": "", "run": "", "started_at": 0.0, "finished_at": 0.0}

    # -- control ---------------------------------------------------------
    @property
    def running(self) -> bool:
        with self._lock:
            return self._state["state"] in RUNNING

    def start(self, paths: Sequence[str]) -> bool:
        """Start a job over `paths` (duplicates dropped, order kept). False if
        one is already running. ValueError if there is nothing to do."""
        todo = list(dict.fromkeys(p for p in paths if isinstance(p, str) and p))
        if not todo:
            raise ValueError("No songs to fix")
        with self._lock:
            if self._state["state"] in RUNNING:
                return False
            self._cancel.clear()
            self._state = self._fresh("running", len(todo))
            self._state["started_at"] = time.time()
        self._changed()
        self._spawn(lambda: self.run(todo))
        return True

    def undo(self) -> bool:
        """Put back the tags of the last run, in the background. False if a
        job (or undo) is running."""
        with self._lock:
            if self._state["state"] in RUNNING:
                return False
            self._cancel.clear()
            self._state = self._fresh("undoing", 0)
            self._state["started_at"] = time.time()
        self._changed()
        self._spawn(self.run_undo)
        return True

    def cancel(self) -> bool:
        """Stop the running job after the song (or AI answer) in hand. An
        undo is not stopped."""
        with self._lock:
            if self._state["state"] not in RUNNING or self._state["state"] == "undoing":
                return False
            self._state["state"] = "cancelling"
            self._cancel.set()
        self._changed()
        return True

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            out = dict(self._state)
            out["running"] = out["state"] in RUNNING
            out["resume_in"] = (max(0, round(self._resume_at - self._clock()))
                                if out["state"] == "waiting" else 0)
            if self._undo_runs is None:
                self._undo_runs = self._count_runs()
            out["undo_runs"] = self._undo_runs
        return out

    def _count_runs(self) -> int:
        try:
            return ai_retag.undo_runs(self.cfg.ai_undo_path)
        except Exception:  # noqa: BLE001 - unreadable log: nothing to undo
            return 0

    # -- the job -----------------------------------------------------------
    def run(self, paths: list[str]) -> None:
        """The job itself (start() runs it in a thread)."""
        shared = SharedWindow(self._window_fn, timer_fn=self._timer_fn)
        end, message = "done", ""
        try:
            with self._lease_fn():
                end, message = self._work(paths, shared)
        except Exception as exc:  # noqa: BLE001 - a job never takes the daemon down
            end, message = "error", f"Stopped: {exc}"
        finally:
            shared.shut()
        self._finish(end, message)

    def run_undo(self) -> None:
        """Undo the last run (undo() runs it in a thread)."""
        shared = SharedWindow(self._window_fn, timer_fn=self._timer_fn)
        end, message = "undone", ""
        try:
            with self._lease_fn():
                library = self._library_fn(shared.handle)
                result = self._undo(library, self.cfg.ai_undo_path, progress=self._undo_progress)
            with self._lock:
                self._state.update(fixed=result["restored"], skipped=result["skipped"])
            if not result["restored"] and not result["skipped"]:
                message = "Nothing to undo"
        except PermissionError as exc:
            end, message = "error", str(exc)
        except Exception as exc:  # noqa: BLE001
            end, message = "error", f"Stopped: {exc}"
        finally:
            shared.shut()
        self._finish(end, message)

    def _undo_progress(self, done: int, total: int) -> None:
        with self._lock:
            self._state.update(done=done, total=total)
        self._changed()

    def _finish(self, end: str, message: str) -> None:
        runs = self._count_runs()
        with self._lock:
            fixed = self._state["fixed"]
            self._state.update(state=end, message=message, current="", finished_at=time.time())
            self._resume_at = 0.0
            self._undo_runs = runs
        if fixed:
            try:
                self._rescan()
            except Exception:  # noqa: BLE001 - the tags are written; Reborn rescans on its own later
                pass
        self._changed()

    def _work(self, paths: list[str], shared: SharedWindow) -> tuple[str, str]:
        library = self._library_fn(shared.handle)
        client = self._client_fn(self.cfg)
        covers = self._covers_fn(self.cfg)
        run = ai_retag.Run(library, self.cfg.ai_undo_path)
        with self._lock:
            self._state["run"] = run.id
        remaining = list(paths)
        failures = 0
        while remaining:
            if self._cancel.is_set():
                return "cancelled", ""
            settled: set[str] = set()
            try:
                for path, tags in self._propose(client, remaining, library.opener):
                    settled.add(path)
                    failures = 0
                    fixed = self._song(library, covers, run, path, tags)
                    with self._lock:
                        self._state["done"] += 1
                        self._state["fixed" if fixed else "skipped"] += 1
                        self._state["current"] = path
                    self._changed()
                    if self._cancel.is_set():
                        return "cancelled", ""
                remaining = [p for p in remaining if p not in settled]
            except ai.RateLimited as exc:
                remaining = [p for p in remaining if p not in settled]
                self._wait(max(MIN_WAIT, exc.wait), str(exc))
            except PermissionError as exc:  # the card is read-only
                return "error", str(exc)
            except ai.AiError as exc:
                remaining = [p for p in remaining if p not in settled]
                failures += 1
                if failures >= MAX_FAILURES:
                    return "error", str(exc)
                self._wait(RETRY_WAIT, str(exc))
        return ("cancelled", "") if self._cancel.is_set() else ("done", "")

    def _song(self, library: Library, covers: Any, run: ai_retag.Run, path: str,
              tags: dict[str, str] | None) -> bool:
        """Write one song's tags (and cover). True if it changed."""
        if not tags:
            return False
        try:
            tags, art, _note = covers.add(library, path, tags)
            return run.write(path, tags, art)
        except PermissionError:
            raise
        except Exception:  # noqa: BLE001 - gone, unreadable or not a song: left as it was
            return False

    def _wait(self, seconds: float, why: str) -> None:
        with self._lock:
            if self._state["state"] == "cancelling":
                return
            self._state["state"] = "waiting"
            self._state["message"] = why
            self._resume_at = self._clock() + seconds
        self._changed()
        self._sleep(seconds)
        with self._lock:
            if self._state["state"] == "waiting":
                self._state["state"] = "running"
                self._state["message"] = ""
            self._resume_at = 0.0
        self._changed()

    def _changed(self) -> None:
        try:
            self._on_change()
        except Exception:  # noqa: BLE001 - status.json is best-effort
            pass
