"""AI re-tag control-socket commands, the background undo and `y2-dlp ai-retag`."""

from __future__ import annotations

import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

from y2_dlp import ai, ai_cli, ai_job, ai_retag, ipc
from y2_dlp.config import Config
from y2_dlp.library import Library

from test_ai_retag import HAVE_MUTAGEN, silent_mp3

TAGS = {"title": "T", "artist": "A"}


def touch(path: str) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Path(path).write_bytes(b"x")
    return path


class TempRoot(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        env = mock.patch.dict(os.environ, {"Y2_DLP_SDCARD_ROOT": self.root,
                                           "Y2_DLP_ALLOW_ANY_OUTPUT_DIR": "1"})
        env.start()
        self.addCleanup(env.stop)
        self.music = os.path.join(self.root, "Music")


class SongPathsTests(TempRoot):
    def test_songs_and_folders_of_the_library(self) -> None:
        b = touch(os.path.join(self.music, "X", "b.mp3"))
        a = touch(os.path.join(self.music, "X", "a.m4a"))
        c = touch(os.path.join(self.music, "c.opus"))
        touch(os.path.join(self.music, "X", "cover.jpg"))
        outside = tempfile.NamedTemporaryFile(suffix=".mp3")
        self.addCleanup(outside.close)
        songs, ignored = ai_job.song_paths(
            [c, os.path.join(self.music, "X"), c, outside.name,
             os.path.join(self.music, "gone.mp3"), os.path.join(self.music, "X", "cover.jpg"), "", 5],
            [self.root])
        self.assertEqual(songs, [c, a, b])  # a folder's songs in name order, duplicates dropped
        self.assertEqual(ignored, 5)

    def test_one_song_as_a_string(self) -> None:
        a = touch(os.path.join(self.music, "a.mp3"))
        self.assertEqual(ai_job.song_paths(a, [self.root]), ([a], 0))

    def test_default_roots_are_the_library(self) -> None:
        a = touch(os.path.join(self.music, "a.mp3"))
        self.assertEqual(ai_job.song_paths([self.root]), ([a], 0))

    def test_downloads_folder_found_from_music(self) -> None:
        # Found on the Y2: /media/sd/Music gave no songs, since the walk skipped the
        # "y2-dlp" folder right under ITS start. Only the card root's y2-dlp is state.
        song = touch(os.path.join(self.music, "y2-dlp", "Nirvana", "a.m4a"))
        touch(os.path.join(self.root, "y2-dlp", "state.mp3"))
        self.assertEqual(ai_job.song_paths([self.music], [self.root]), ([song], 0))
        self.assertEqual(ai_job.song_paths([self.root], [self.root]), ([song], 0))


class FakeJob:
    def __init__(self, busy: bool = False) -> None:
        self.busy = busy
        self.started: list[list[str]] = []
        self.undos = 0
        self.cancels = 0

    def start(self, paths: list[str]) -> bool:
        if self.busy:
            return False
        self.started.append(list(paths))
        return True

    def cancel(self) -> bool:
        self.cancels += 1
        return self.busy

    def undo(self) -> bool:
        if self.busy:
            return False
        self.undos += 1
        return True

    def snapshot(self) -> dict[str, Any]:
        return {"state": "running" if self.busy or self.started else "idle"}


class FakeManager:
    def __init__(self, job: FakeJob) -> None:
        self.ai_job = job


class IpcCommandTests(TempRoot):
    def cmd(self, job: FakeJob, **req: Any) -> dict[str, Any]:
        return ipc.handle_command(FakeManager(job), req)  # type: ignore[arg-type]

    def test_ai_retag_starts_the_job_on_the_songs(self) -> None:
        a = touch(os.path.join(self.music, "F", "a.mp3"))
        b = touch(os.path.join(self.music, "F", "b.mp3"))
        job = FakeJob()
        resp = self.cmd(job, cmd="ai_retag", paths=[os.path.join(self.music, "F"), "/etc/passwd"])
        self.assertTrue(resp["ok"])
        self.assertEqual((resp["total"], resp["ignored"]), (2, 1))
        self.assertEqual(job.started, [[a, b]])
        self.assertEqual(resp["ai_retag"]["state"], "running")

    def test_one_song(self) -> None:
        a = touch(os.path.join(self.music, "a.mp3"))
        job = FakeJob()
        self.assertTrue(self.cmd(job, cmd="ai_retag", paths=[a])["ok"])
        self.assertEqual(job.started, [[a]])

    def test_ai_retag_refusals(self) -> None:
        a = touch(os.path.join(self.music, "a.mp3"))
        job = FakeJob()
        self.assertEqual(self.cmd(job, cmd="ai_retag", paths=["/nope.mp3"])["error"], "No songs to fix")
        self.assertFalse(self.cmd(job, cmd="ai_retag")["ok"])  # no paths
        self.assertFalse(self.cmd(job, cmd="ai_retag", paths={"a": 1})["ok"])
        self.assertEqual(job.started, [])
        busy = FakeJob(busy=True)
        self.assertEqual(self.cmd(busy, cmd="ai_retag", paths=[a])["error"], ipc.BUSY)

    def test_ai_retag_all_takes_the_whole_library(self) -> None:
        a = touch(os.path.join(self.music, "A", "a.mp3"))
        b = touch(os.path.join(self.root, "Podcasts", "b.m4a"))
        job = FakeJob()
        resp = self.cmd(job, cmd="ai_retag_all")
        self.assertTrue(resp["ok"])
        self.assertEqual(sorted(job.started[0]), sorted([a, b]))

    def test_ai_retag_all_with_no_songs(self) -> None:
        self.assertFalse(self.cmd(FakeJob(), cmd="ai_retag_all")["ok"])

    def test_cancel_and_undo(self) -> None:
        job = FakeJob()
        resp = self.cmd(job, cmd="ai_retag_cancel")
        self.assertEqual((resp["ok"], resp["cancelled"]), (True, False))
        self.assertTrue(self.cmd(job, cmd="ai_undo")["ok"])
        self.assertEqual(job.undos, 1)
        busy = FakeJob(busy=True)
        self.assertTrue(self.cmd(busy, cmd="ai_retag_cancel")["cancelled"])
        self.assertEqual(self.cmd(busy, cmd="ai_undo")["error"], ipc.BUSY)

    def test_real_job_through_the_socket_dispatcher(self) -> None:
        from y2_dlp.queue import DownloadManager

        a = touch(os.path.join(self.music, "a.mp3"))
        cfg = Config(status_path=os.path.join(self.root, "status.json"),
                     ai_undo_path=os.path.join(self.root, "y2-dlp", "ai-undo.jsonl"))
        mgr = DownloadManager(cfg, ip_fn=lambda: "")
        spawned: list[Any] = []
        mgr.ai_job._spawn = spawned.append  # keep it from running
        resp = ipc.handle_command(mgr, {"cmd": "ai_retag", "paths": [a]})
        self.assertEqual((resp["ok"], resp["ai_retag"]["state"], resp["ai_retag"]["total"]),
                         (True, "running", 1))
        self.assertEqual(ipc.handle_command(mgr, {"cmd": "ai_retag_all"})["error"], ipc.BUSY)
        self.assertEqual(ipc.handle_command(mgr, {"cmd": "ai_undo"})["error"], ipc.BUSY)
        self.assertTrue(ipc.handle_command(mgr, {"cmd": "ai_retag_cancel"})["cancelled"])
        status = json.loads(Path(cfg.status_path).read_text())
        self.assertEqual(status["ai_retag"]["state"], "cancelling")
        self.assertEqual(status["ai_retag"]["undo_runs"], 0)


class UndoJobTests(unittest.TestCase):
    def job(self, undo: Any, rescans: list[int], **kw: Any) -> ai_job.AiRetagJob:
        return ai_job.AiRetagJob(
            Config(ai_undo_path="/nowhere/ai-undo.jsonl"), client_fn=lambda c: object(),
            library_fn=lambda window_fn: object(), undo=undo, rescan=lambda: rescans.append(1),
            lease_fn=contextlib.nullcontext, window_fn=mock.Mock, timer_fn=lambda s, f: mock.Mock(),
            **{"spawn": lambda t: t(), **kw})

    def test_undo_runs_in_the_background_with_progress(self) -> None:
        seen: list[tuple[str, int, int]] = []
        job_ref: list[ai_job.AiRetagJob] = []

        def undo(library: Any, path: str, progress: Any) -> dict[str, int]:
            for i in range(3):
                progress(i, 2)
                snap = job_ref[0].snapshot()
                seen.append((snap["state"], snap["done"], snap["total"]))
            return {"restored": 2, "skipped": 1, "left": 0}

        rescans: list[int] = []
        job = self.job(undo, rescans)
        job_ref.append(job)
        self.assertTrue(job.undo())
        self.assertEqual(seen, [("undoing", 0, 2), ("undoing", 1, 2), ("undoing", 2, 2)])
        snap = job.snapshot()
        self.assertEqual((snap["state"], snap["fixed"], snap["skipped"], snap["message"], snap["running"]),
                         ("undone", 2, 1, "", False))
        self.assertEqual(rescans, [1])

    def test_nothing_to_undo(self) -> None:
        rescans: list[int] = []
        job = self.job(lambda lib, path, progress: {"restored": 0, "skipped": 0, "left": 0}, rescans)
        job.undo()
        self.assertEqual((job.snapshot()["state"], job.snapshot()["message"]), ("undone", "Nothing to undo"))
        self.assertEqual(rescans, [])

    def test_read_only_card_and_other_errors(self) -> None:
        def ro(*a: Any, **k: Any) -> dict[str, int]:
            raise PermissionError("SD card is read-only")

        job = self.job(ro, [])
        job.undo()
        self.assertEqual((job.snapshot()["state"], job.snapshot()["message"]), ("error", "SD card is read-only"))

        def boom(*a: Any, **k: Any) -> dict[str, int]:
            raise RuntimeError("bad")

        job = self.job(boom, [])
        job.undo()
        self.assertEqual(job.snapshot()["message"], "Stopped: bad")

    def test_one_at_a_time_and_undo_is_not_cancelled(self) -> None:
        spawned: list[Any] = []
        job = self.job(lambda lib, path, progress: {"restored": 1, "skipped": 0, "left": 0}, [],
                       spawn=spawned.append)
        self.assertTrue(job.undo())
        self.assertTrue(job.running)
        self.assertFalse(job.undo())
        self.assertFalse(job.start(["/a"]))
        self.assertFalse(job.cancel())
        spawned[0]()
        self.assertEqual(job.snapshot()["state"], "undone")
        self.assertTrue(job.undo())  # free again


@unittest.skipUnless(HAVE_MUTAGEN, "needs mutagen")
class RealUndoJobTests(TempRoot):
    def test_fix_then_undo_through_the_job(self) -> None:
        a = os.path.join(self.music, "Chan", "Rick Astley - Never.mp3")
        silent_mp3(a, TIT2="Rick Astley - Never (Official Video)", TPE1="Chan")

        class Ai:
            def ask_json(self, prompt: str, system: str | None = None) -> Any:
                return [{"id": 1, "title": "Never Gonna Give You Up", "artist": "Rick Astley", "sure": True}]

        def window() -> mock.Mock:
            w = mock.Mock()
            w.open.return_value = (True, "")
            return w

        undo_path = os.path.join(self.root, "y2-dlp", "ai-undo.jsonl")
        job = ai_job.AiRetagJob(
            Config(ai_undo_path=undo_path, online_tags=False), client_fn=lambda c: Ai(),
            library_fn=lambda window_fn: Library([self.music], window_fn=window_fn),
            rescan=lambda: None, lease_fn=contextlib.nullcontext, window_fn=window,
            timer_fn=lambda s, f: mock.Mock(), spawn=lambda t: t())
        self.assertEqual(job.snapshot()["undo_runs"], 0)
        job.start([a])
        self.assertEqual(ai_retag.tags_now(a)["artist"], "Rick Astley")
        self.assertEqual(job.snapshot()["undo_runs"], 1)
        job.undo()
        snap = job.snapshot()
        self.assertEqual((snap["state"], snap["fixed"], snap["done"], snap["total"], snap["undo_runs"]),
                         ("undone", 1, 1, 1, 0))
        self.assertEqual(ai_retag.tags_now(a)["artist"], "Chan")
        self.assertEqual(ai_retag.tags_now(a)["title"], "Rick Astley - Never (Official Video)")


class NoCovers:
    def add(self, library: Any, path: str, tags: dict[str, str]) -> tuple[dict[str, str], None, str]:
        return tags, None, "off"


@unittest.skipUnless(HAVE_MUTAGEN, "needs mutagen")
class DryRunTests(TempRoot):
    def test_prints_changes_and_writes_nothing(self) -> None:
        a = os.path.join(self.music, "Chan", "a.mp3")
        silent_mp3(a, TIT2="Rick Astley - Never", TPE1="Chan")
        b = os.path.join(self.music, "Chan", "b.mp3")
        silent_mp3(b, TIT2="Song", TPE1="Band")
        c = os.path.join(self.music, "Chan", "c.mp3")
        silent_mp3(c, TIT2="xq7")
        before = {p: Path(p).read_bytes() for p in (a, b, c)}

        class Ai:
            calls = 0

            def ask_json(self, prompt: str, system: str | None = None) -> Any:
                Ai.calls += 1
                if Ai.calls == 1:
                    raise ai.RateLimited(7)
                return [{"id": 1, "title": "Never Gonna Give You Up", "artist": "Rick Astley", "sure": True},
                        {"id": 2, "title": "Song", "artist": "Band", "sure": True},
                        {"id": 3, "sure": False}]

        out = io.StringIO()
        slept: list[float] = []
        code = ai_cli.dry_run(Config(), [os.path.join(self.music, "Chan")], out=out, client=Ai(),
                              covers=NoCovers(), library=Library([self.music]), sleep=slept.append)
        text = out.getvalue()
        self.assertEqual(code, 0)
        self.assertEqual(slept, [7])
        self.assertIn("AI rate limit: waiting 7 s", text)
        self.assertIn("  title: 'Rick Astley - Never' -> 'Never Gonna Give You Up'", text)
        self.assertIn("  artist: 'Chan' -> 'Rick Astley'", text)
        self.assertIn("already right", text)
        self.assertIn("the AI is not sure", text)
        self.assertIn("1 would change, 1 already right, 1 unsure", text)
        self.assertEqual({p: Path(p).read_bytes() for p in (a, b, c)}, before)

    def test_no_songs(self) -> None:
        out = io.StringIO()
        self.assertEqual(ai_cli.dry_run(Config(), ["/nowhere.mp3"], out=out, client=object(),
                                        covers=NoCovers(), library=Library([self.music])), 1)
        self.assertIn("No songs to fix", out.getvalue())

    def test_the_ai_unreachable_gives_up(self) -> None:
        a = os.path.join(self.music, "a.mp3")
        silent_mp3(a, TIT2="x")

        class Down:
            def ask_json(self, prompt: str, system: str | None = None) -> Any:
                raise ai.AiError("AI unreachable")

        events: list[str] = []

        class Lease:
            def __enter__(self) -> None:
                events.append("held")

            def __exit__(self, *exc: Any) -> None:
                events.append("let go")

        out = io.StringIO()
        code = ai_cli.dry_run(Config(), [a], out=out, client=Down(), covers=NoCovers(),
                              library=Library([self.music]), sleep=lambda s: None, lease_fn=Lease)
        self.assertEqual(code, 1)
        self.assertEqual(out.getvalue().count("AI failed: AI unreachable"), ai_cli.MAX_FAILURES)
        # The dry run keeps the Y2 awake (and its Wi-Fi on) like the daemon's job.
        self.assertEqual(events, ["held", "let go"])


class FollowTests(unittest.TestCase):
    def test_prints_progress_until_the_end(self) -> None:
        states = [
            {"state": "running", "running": True, "done": 0, "total": 2, "fixed": 0, "skipped": 0, "current": ""},
            {"state": "running", "running": True, "done": 0, "total": 2, "fixed": 0, "skipped": 0, "current": ""},
            {"state": "waiting", "running": True, "done": 1, "total": 2, "fixed": 1, "skipped": 0,
             "resume_in": 30, "message": "rate limit"},
            {"state": "done", "running": False, "done": 2, "total": 2, "fixed": 1, "skipped": 1, "message": ""},
        ]
        out = io.StringIO()
        code = ai_cli.follow(lambda p: {"ok": True, "status": {"ai_retag": states.pop(0)}}, out=out,
                             sleep=lambda s: None)
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue().splitlines(), [
            "running 0/2  fixed 0  left 0",
            "waiting 1/2  fixed 1  left 0  (resuming in 30 s: rate limit)",
            "Done: 1 fixed, 1 left as they were",
        ])

    def test_error_and_undo_endings(self) -> None:
        out = io.StringIO()
        err = {"state": "error", "running": False, "fixed": 3, "skipped": 0, "message": "AI unreachable"}
        self.assertEqual(ai_cli.follow(lambda p: {"status": {"ai_retag": err}}, out=out), 1)
        self.assertEqual(out.getvalue().strip(), "Error: 3 fixed, 0 left as they were (AI unreachable)")
        self.assertEqual(ai_cli.end_line({"state": "undone", "fixed": 4, "skipped": 1}),
                         "Undone: 4 put back, 1 left as they were")


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        loader = importlib.machinery.SourceFileLoader("y2_dlp_cli", str(HERE / "y2-dlp"))
        spec = importlib.util.spec_from_loader("y2_dlp_cli", loader)
        assert spec is not None
        self.cli = importlib.util.module_from_spec(spec)
        loader.exec_module(self.cli)
        self.sent: list[dict[str, Any]] = []

        def send(sock: str, payload: dict[str, Any], timeout: float = 30.0) -> dict[str, Any]:
            self.sent.append(payload)
            return {"ok": True, "status": {"ai_retag": {"state": "done", "running": False}}}

        self.cli.send_ipc_request = send

    def run_cli(self, *argv: str) -> int:
        with contextlib.redirect_stdout(io.StringIO()):
            return self.cli.main(list(argv))

    def test_commands_sent_to_the_daemon(self) -> None:
        self.assertEqual(self.run_cli("ai-retag"), 0)
        self.assertEqual(self.run_cli("ai-retag", "rel/a.mp3", "/m/F"), 0)
        self.assertEqual(self.run_cli("ai-retag-cancel"), 0)
        self.assertEqual(self.run_cli("ai-undo"), 0)
        self.assertEqual(self.sent, [
            {"cmd": "ai_retag_all"},
            {"cmd": "ai_retag", "paths": [os.path.abspath("rel/a.mp3"), "/m/F"]},
            {"cmd": "ai_retag_cancel"},
            {"cmd": "ai_undo"},
        ])

    def test_wait_follows_the_job(self) -> None:
        self.assertEqual(self.run_cli("ai-retag", "--wait"), 0)
        self.assertEqual(self.sent, [{"cmd": "ai_retag_all"}, {"cmd": "status"}])

    def test_dry_run_runs_here_not_in_the_daemon(self) -> None:
        with mock.patch.object(ai_cli, "dry_run", return_value=0) as dry:
            self.assertEqual(self.run_cli("ai-retag", "--dry-run", "/m/a.mp3"), 0)
        self.assertEqual(dry.call_args.args[1], ["/m/a.mp3"])
        self.assertEqual(self.sent, [])


class UndoProgressTests(unittest.TestCase):
    def test_no_log_means_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            undo = os.path.join(tmp, "ai-undo.jsonl")
            self.assertEqual(ai_retag.undo_runs(undo), 0)
            calls: list[tuple[int, int]] = []
            self.assertEqual(ai_retag.undo_last(object(), undo, progress=lambda d, t: calls.append((d, t)))
                             ["restored"], 0)  # type: ignore[arg-type]
            self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
