"""`y2-dlp ai-retag`: a dry run here, or the daemon's job followed to its end."""

from __future__ import annotations

import sys
import time
from typing import Any, Callable, Sequence, TextIO

from . import ai, ai_retag
from .ai_job import song_paths
from .config import Config
from .library import Library
from .workload import WorkloadLease

MAX_FAILURES = 3


def _show(value: str) -> str:
    return repr(value) if value else "(empty)"


def dry_run(
    cfg: Config,
    paths: Sequence[str],
    out: TextIO | None = None,
    client: Any = None,
    covers: Any = None,
    library: Library | None = None,
    propose: Callable[..., Any] = ai_retag.propose_many,
    sleep: Callable[[float], None] = time.sleep,
    lease_fn: Callable[[], Any] = WorkloadLease,
) -> int:
    """Ask the AI about `paths` (songs or folders; none = the whole library)
    and print what would change. Writes nothing. Holds the workload lease
    like the daemon's job: on the Y2 a dark screen otherwise turns Wi-Fi off
    within minutes (found in the step-7 device check)."""
    with lease_fn():
        return _dry_run(cfg, paths, out, client, covers, library, propose, sleep)


def _dry_run(cfg: Config, paths: Sequence[str], out: TextIO | None, client: Any, covers: Any,
             library: Library | None, propose: Callable[..., Any],
             sleep: Callable[[float], None]) -> int:
    out = out or sys.stdout
    library = library or Library()
    todo, ignored = song_paths(list(paths) or library.roots, library.roots)
    if ignored:
        print(f"Ignored {ignored} name(s): not a song or folder of the library", file=out)
    if not todo:
        print("No songs to fix", file=out)
        return 1
    client = client or ai.Client.from_config(cfg)
    covers = covers or ai_retag.Covers(enabled=cfg.online_tags)
    counts = {"change": 0, "same": 0, "unsure": 0, "failed": 0}
    started = time.monotonic()
    remaining, failures = list(todo), 0
    while remaining:
        settled: set[str] = set()
        try:
            for path, tags in propose(client, remaining, library.opener):
                settled.add(path)
                failures = 0
                counts[_one(library, covers, path, tags, out)] += 1
                _flush(out)  # shown song by song even when the output is a file or pipe
        except ai.RateLimited as exc:
            print(f"AI rate limit: waiting {exc.wait:.0f} s", file=out)
            _flush(out)
            sleep(max(1.0, exc.wait))
        except ai.AiError as exc:
            failures += 1
            print(f"AI failed: {exc}", file=out)
            _flush(out)
            if failures >= MAX_FAILURES:
                return 1
            sleep(5.0)
        remaining = [p for p in remaining if p not in settled]
    print(f"\n{len(todo)} songs in {time.monotonic() - started:.0f} s: {counts['change']} would change, "
          f"{counts['same']} already right, {counts['unsure']} unsure, {counts['failed']} unreadable. "
          "Nothing written (dry run).", file=out)
    return 0


def _flush(out: TextIO) -> None:
    try:
        out.flush()
    except (AttributeError, OSError, ValueError):
        pass


def _one(library: Library, covers: Any, path: str, tags: dict[str, str] | None, out: TextIO) -> str:
    print(path, file=out)
    if not tags:
        print("  left as it is: the AI is not sure", file=out)
        return "unsure"
    try:
        now = ai_retag.tags_now(path, library.opener)
        tags, art, note = covers.add(library, path, tags)
    except Exception as exc:  # noqa: BLE001 - one unreadable song does not stop the run
        print(f"  could not read it: {exc}", file=out)
        return "failed"
    new = ai_retag.changes(now, tags)
    for key, value in new.items():
        print(f"  {key}: {_show(now.get(key, ''))} -> {_show(value)}", file=out)
    if art is not None:
        size = ai_retag.image_size(art)
        print(f"  cover: new ({size[0]}x{size[1]})" if size else "  cover: new", file=out)
    if note and note != "online tags are off":
        print(f"  ({note})", file=out)
    if not new and art is None:
        print("  already right", file=out)
        return "same"
    return "change"


def progress_line(job: dict[str, Any]) -> str:
    state = job.get("state", "")
    done, total = job.get("done", 0), job.get("total", 0)
    line = f"{state} {done}/{total}  fixed {job.get('fixed', 0)}  left {job.get('skipped', 0)}"
    if state == "waiting":
        line += f"  (resuming in {job.get('resume_in', 0)} s: {job.get('message', '')})"
    elif job.get("current"):
        line += f"  {job['current']}"
    return line


def end_line(job: dict[str, Any]) -> str:
    state, msg = job.get("state", ""), job.get("message", "")
    fixed, left = job.get("fixed", 0), job.get("skipped", 0)
    if state == "undone":
        return msg or f"Undone: {fixed} put back, {left} left as they were"
    text = f"{state.capitalize()}: {fixed} fixed, {left} left as they were"
    return f"{text} ({msg})" if msg else text


def follow(
    send: Callable[[dict[str, Any]], dict[str, Any]],
    out: TextIO | None = None,
    sleep: Callable[[float], None] = time.sleep,
    interval: float = 2.0,
) -> int:
    """Print the daemon job's progress until it ends."""
    out = out or sys.stdout
    last = ""
    while True:
        resp = send({"cmd": "status"})
        job = (resp.get("status") or {}).get("ai_retag") or {}
        if not job.get("running"):
            print(end_line(job), file=out)
            return 1 if job.get("state") == "error" else 0
        line = progress_line(job)
        if line != last:
            print(line, file=out)
            last = line
        sleep(interval)
