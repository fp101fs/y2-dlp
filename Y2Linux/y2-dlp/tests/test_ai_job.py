"""The AI re-tag background job (y2_dlp/ai_job.py), with a fake clock and a fake AI."""

from __future__ import annotations

import contextlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from y2_dlp import ai, ai_job, ai_retag
from y2_dlp.config import Config
from y2_dlp.library import Library

from test_ai_retag import HAVE_MUTAGEN, silent_mp3

TAGS = {"title": "T", "artist": "A", "album": "", "album_artist": "", "year": "", "genre": "",
        "track_no": ""}


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class FakeRun:
    """Stands in for ai_retag.Run: write() answers from `results` by path."""

    results: dict[str, Any] = {}
    written: list[str] = []

    def __init__(self, library: Any, undo_path: str, **_kw: Any) -> None:
        self.id = "run-1"

    def write(self, path: str, tags: dict[str, str], art: bytes | None = None) -> bool:
        FakeRun.written.append(path)
        result = FakeRun.results.get(path, True)
        if isinstance(result, Exception):
            raise result
        return result


class NoCovers:
    def add(self, library: Any, path: str, tags: dict[str, str]) -> tuple[dict[str, str], None, str]:
        return tags, None, "off"


class FakeLibrary:
    opener = staticmethod(lambda _p: None)


class Script:
    """A fake propose_many: each call plays the next step, a list of
    (path, tags) to yield and maybe an exception to raise after them."""

    def __init__(self, *steps: tuple[list[tuple[str, Any]], Exception | None]) -> None:
        self.steps = list(steps)
        self.asked: list[list[str]] = []

    def __call__(self, client: Any, paths: list[str], opener: Any) -> Any:
        self.asked.append(list(paths))
        yields, exc = self.steps.pop(0)
        for item in yields:
            yield item
        if exc is not None:
            raise exc


class JobTests(unittest.TestCase):
    def setUp(self) -> None:
        FakeRun.results = {}
        FakeRun.written = []
        patch = mock.patch.object(ai_retag, "Run", FakeRun)
        patch.start()
        self.addCleanup(patch.stop)
        self.clock = Clock()
        self.slept: list[float] = []
        self.rescans = 0
        self.changes = 0
        self.leases = 0
        self.snapshots: list[dict[str, Any]] = []

    def job(self, script: Script, sleep: Any = None, rescan: Any = None, **kw: Any) -> ai_job.AiRetagJob:
        def default_sleep(seconds: float) -> None:
            self.snapshots.append(job.snapshot())
            self.slept.append(seconds)
            self.clock.now += seconds

        def count_rescan() -> None:
            self.rescans += 1

        @contextlib.contextmanager
        def lease() -> Any:
            self.leases += 1
            yield

        def changed() -> None:
            self.changes += 1

        job = ai_job.AiRetagJob(
            Config(ai_undo_path="/nowhere/ai-undo.jsonl"), on_change=changed,
            client_fn=lambda cfg: object(), library_fn=lambda window_fn: FakeLibrary(),
            covers_fn=lambda cfg: NoCovers(), propose=script, rescan=rescan or count_rescan,
            lease_fn=lease, window_fn=mock.Mock, clock=self.clock, sleep=sleep or default_sleep,
            **{"spawn": lambda target: target(), **kw})
        return job

    def test_progress_counts_and_rescan_at_the_end(self) -> None:
        FakeRun.results = {"/c": False}  # nothing would change
        script = Script(([("/a", TAGS), ("/b", None), ("/c", TAGS)], None))
        job = self.job(script)
        self.assertTrue(job.start(["/a", "/b", "/a", "/c", ""]))
        snap = job.snapshot()
        self.assertEqual(script.asked, [["/a", "/b", "/c"]])  # duplicates and blanks dropped
        self.assertEqual({k: snap[k] for k in ("state", "done", "total", "fixed", "skipped", "current")},
                         {"state": "done", "done": 3, "total": 3, "fixed": 1, "skipped": 2, "current": ""})
        self.assertFalse(snap["running"])
        self.assertEqual(snap["run"], "run-1")
        self.assertEqual(FakeRun.written, ["/a", "/c"])  # an unsure song is never written
        self.assertEqual(self.rescans, 1)
        self.assertEqual(self.leases, 1)
        self.assertGreaterEqual(self.changes, 5)  # start, each song, the end

    def test_one_song_works_too(self) -> None:
        job = self.job(Script(([("/a", TAGS)], None)))
        job.start(["/a"])
        self.assertEqual((job.snapshot()["fixed"], job.snapshot()["total"]), (1, 1))

    def test_nothing_fixed_means_no_rescan(self) -> None:
        job = self.job(Script(([("/a", None)], None)))
        job.start(["/a"])
        self.assertEqual(job.snapshot()["skipped"], 1)
        self.assertEqual(self.rescans, 0)

    def test_a_player_that_does_not_answer_the_rescan_is_fine(self) -> None:
        def broken() -> None:
            raise OSError("no socket")

        job = self.job(Script(([("/a", TAGS)], None)), rescan=broken)
        job.start(["/a"])
        self.assertEqual(job.snapshot()["state"], "done")

    def test_no_songs_is_an_error(self) -> None:
        job = self.job(Script())
        with self.assertRaises(ValueError):
            job.start([])
        self.assertEqual(job.snapshot()["state"], "idle")

    def test_one_job_at_a_time(self) -> None:
        pending: list[Any] = []
        job = self.job(Script(([("/a", TAGS)], None)), spawn=pending.append)
        self.assertTrue(job.start(["/a"]))
        self.assertTrue(job.running)
        self.assertFalse(job.start(["/b"]))
        pending.pop()()
        self.assertFalse(job.running)
        self.assertEqual(job.snapshot()["state"], "done")

    def test_rate_limit_pauses_then_goes_on_with_the_rest(self) -> None:
        script = Script(([("/a", TAGS)], ai.RateLimited(42.0)), ([("/c", TAGS), ("/b", None)], None))
        job = self.job(script)
        job.start(["/a", "/b", "/c"])
        self.assertEqual(self.slept, [42.0])
        waiting = self.snapshots[0]
        self.assertEqual((waiting["state"], waiting["resume_in"], waiting["done"]), ("waiting", 42, 1))
        self.assertIn("rate limited", waiting["message"])
        self.assertTrue(waiting["running"])
        self.assertEqual(script.asked[1], ["/b", "/c"])  # only the songs not yet settled
        snap = job.snapshot()
        self.assertEqual((snap["state"], snap["done"], snap["fixed"], snap["message"]), ("done", 3, 2, ""))

    def test_a_tiny_rate_limit_wait_still_pauses(self) -> None:
        job = self.job(Script(([], ai.RateLimited(0.0)), ([("/a", TAGS)], None)))
        job.start(["/a"])
        self.assertEqual(self.slept, [ai_job.MIN_WAIT])

    def test_the_ai_failing_is_tried_again_then_stops(self) -> None:
        down = ai.AiError("Could not reach the AI (no route); is Wi-Fi on?")
        script = Script(([("/a", TAGS)], down), ([], down), ([], down))
        job = self.job(script)
        job.start(["/a", "/b"])
        self.assertEqual(self.slept, [ai_job.RETRY_WAIT] * (ai_job.MAX_FAILURES - 1))
        snap = job.snapshot()
        self.assertEqual((snap["state"], snap["done"], snap["fixed"]), ("error", 1, 1))
        self.assertIn("Wi-Fi", snap["message"])
        self.assertEqual(self.rescans, 1)  # what was fixed still shows up

    def test_progress_resets_the_failure_count(self) -> None:
        down = ai.TimedOut("slow")
        script = Script(([], down), ([], down), ([("/a", TAGS)], down), ([], down), ([("/b", TAGS)], None))
        job = self.job(script)
        job.start(["/a", "/b"])
        snap = job.snapshot()
        self.assertEqual((snap["state"], snap["fixed"]), ("done", 2))

    def test_cancel_stops_after_the_song_in_hand(self) -> None:
        job: ai_job.AiRetagJob

        def propose(client: Any, paths: list[str], opener: Any) -> Any:
            yield paths[0], TAGS
            self.assertTrue(job.cancel())
            self.assertEqual(job.snapshot()["state"], "cancelling")
            yield paths[1], TAGS
            yield paths[2], TAGS

        job = self.job(propose)  # type: ignore[arg-type]
        job.start(["/a", "/b", "/c"])
        snap = job.snapshot()
        self.assertEqual((snap["state"], snap["done"], snap["fixed"]), ("cancelled", 2, 2))
        self.assertEqual(self.rescans, 1)
        self.assertFalse(job.cancel())  # nothing running

    def test_cancel_while_waiting_ends_the_job(self) -> None:
        job: ai_job.AiRetagJob

        def sleep(_seconds: float) -> None:
            job.cancel()

        script = Script(([], ai.RateLimited(600.0)))
        job = self.job(script, sleep=sleep)
        job.start(["/a"])
        self.assertEqual(job.snapshot()["state"], "cancelled")
        self.assertEqual(len(script.asked), 1)
        self.assertEqual(self.rescans, 0)

    def test_a_read_only_card_stops_the_job(self) -> None:
        FakeRun.results = {"/b": PermissionError("microSD is read-only - check/repair the card")}
        job = self.job(Script(([("/a", TAGS), ("/b", TAGS), ("/c", TAGS)], None)))
        job.start(["/a", "/b", "/c"])
        snap = job.snapshot()
        self.assertEqual((snap["state"], snap["done"], snap["fixed"]), ("error", 1, 1))
        self.assertIn("read-only", snap["message"])

    def test_a_broken_song_is_left_as_it_was(self) -> None:
        FakeRun.results = {"/a": ValueError("That file is gone")}
        job = self.job(Script(([("/a", TAGS), ("/b", TAGS)], None)))
        job.start(["/a", "/b"])
        snap = job.snapshot()
        self.assertEqual((snap["state"], snap["fixed"], snap["skipped"]), ("done", 1, 1))

    def test_an_unexpected_error_ends_the_job_not_the_daemon(self) -> None:
        job = self.job(Script(([], RuntimeError("boom"))))
        job.start(["/a"])
        snap = job.snapshot()
        self.assertEqual(snap["state"], "error")
        self.assertIn("boom", snap["message"])
        self.assertGreater(snap["finished_at"], 0)


class SharedWindowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.windows: list[mock.Mock] = []
        self.timers: list[tuple[float, Any, mock.Mock]] = []

    def window(self) -> mock.Mock:
        w = mock.Mock()
        w.open.return_value = (True, "")
        self.windows.append(w)
        return w

    def timer(self, seconds: float, fn: Any) -> mock.Mock:
        t = mock.Mock()
        self.timers.append((seconds, fn, t))
        return t

    def test_one_window_for_many_writes_closed_when_idle(self) -> None:
        shared = ai_job.SharedWindow(self.window, idle=10.0, timer_fn=self.timer)
        for _ in range(3):
            h = shared.handle()
            self.assertEqual(h.open(), (True, ""))
            h.close()
        self.assertEqual(len(self.windows), 1)
        self.assertTrue(shared.is_open)
        self.windows[0].close.assert_not_called()
        self.assertEqual([t[2].cancel.called for t in self.timers], [True, True, False])
        seconds, fire, _t = self.timers[-1]
        self.assertEqual(seconds, 10.0)
        fire()  # 10 quiet seconds
        self.windows[0].close.assert_called_once()
        self.assertFalse(shared.is_open)
        shared.handle().open()
        self.assertEqual(len(self.windows), 2)
        shared.shut()
        self.windows[1].close.assert_called_once()

    def test_a_refused_window_is_reported_and_not_kept(self) -> None:
        def refused() -> mock.Mock:
            w = mock.Mock()
            w.open.return_value = (False, "microSD is read-only - check/repair the card")
            return w

        shared = ai_job.SharedWindow(refused, timer_fn=self.timer)
        self.assertFalse(shared.handle().open()[0])
        self.assertFalse(shared.is_open)
        shared.handle().close()
        self.assertEqual(self.timers, [])


@unittest.skipUnless(HAVE_MUTAGEN, "needs mutagen")
class RealLibraryJobTests(unittest.TestCase):
    """End to end: real MP3s, the real propose_many and Run, a fake AI."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        env = mock.patch.dict(os.environ, {"Y2_DLP_SDCARD_ROOT": self.root,
                                           "Y2_DLP_ALLOW_ANY_OUTPUT_DIR": "1"})
        env.start()
        self.addCleanup(env.stop)
        self.music = os.path.join(self.root, "Music")
        self.a = os.path.join(self.music, "RickAstleyVEVO", "Rick Astley - Never (Official Video).mp3")
        silent_mp3(self.a, TIT2="Rick Astley - Never Gonna Give You Up (Official Video)", TPE1="RickAstleyVEVO")
        self.b = os.path.join(self.music, "junk.mp3")
        silent_mp3(self.b, TIT2="xq7 untitled demo")
        self.undo = os.path.join(self.root, "y2-dlp", "ai-undo.jsonl")
        self.windows: list[mock.Mock] = []

    def window(self) -> mock.Mock:
        w = mock.Mock()
        w.open.return_value = (True, "")
        self.windows.append(w)
        return w

    def test_a_job_fixes_songs_and_can_be_undone(self) -> None:
        class Ai:
            def ask_json(self, prompt: str, system: str | None = None) -> Any:
                return [{"id": 1, "title": "Never Gonna Give You Up", "artist": "Rick Astley",
                         "album": "Whenever You Need Somebody", "year": 1987, "genre": "Pop",
                         "track_no": 1, "track_count": 10, "sure": True},
                        {"id": 2, "title": "", "artist": "", "sure": False}]

        rescans: list[int] = []
        cfg = Config(ai_undo_path=self.undo, online_tags=False)
        job = ai_job.AiRetagJob(
            cfg, client_fn=lambda c: Ai(),
            library_fn=lambda window_fn: Library([self.music], window_fn=window_fn),
            rescan=lambda: rescans.append(1), lease_fn=contextlib.nullcontext,
            window_fn=self.window, timer_fn=lambda s, f: mock.Mock(), spawn=lambda t: t())
        job.start([self.a, self.b])
        snap = job.snapshot()
        self.assertEqual((snap["state"], snap["fixed"], snap["skipped"]), ("done", 1, 1))
        self.assertEqual(ai_retag.tags_now(self.a)["title"], "Never Gonna Give You Up")
        self.assertEqual(ai_retag.tags_now(self.a)["track_no"], "1/10")
        self.assertEqual(ai_retag.tags_now(self.b)["title"], "xq7 untitled demo")
        self.assertEqual(len(self.windows), 1)  # one card window for the job
        self.windows[0].close.assert_called_once()  # given back at the end
        self.assertEqual(rescans, [1])
        [rec] = [json.loads(x) for x in Path(self.undo).read_text().splitlines()]
        self.assertEqual(rec["run"], snap["run"])
        lib = Library([self.music], window_fn=self.window)
        self.assertEqual(ai_retag.undo_last(lib, self.undo)["restored"], 1)
        self.assertEqual(ai_retag.tags_now(self.a)["title"],
                         "Rick Astley - Never Gonna Give You Up (Official Video)")


class ManagerStatusTests(unittest.TestCase):
    def test_status_json_carries_the_job(self) -> None:
        from y2_dlp.queue import DownloadManager

        with tempfile.TemporaryDirectory() as tmp:
            cfg = Config(status_path=os.path.join(tmp, "status.json"))
            mgr = DownloadManager(cfg, ip_fn=lambda: "")
            mgr.write_status()
            status = json.loads(Path(cfg.status_path).read_text())
        self.assertEqual(status["ai_retag"]["state"], "idle")
        self.assertFalse(status["ai_retag"]["running"])
        self.assertEqual(status["ai_retag"]["total"], 0)


if __name__ == "__main__":
    unittest.main()
