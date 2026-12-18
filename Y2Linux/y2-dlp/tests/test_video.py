"""Video mode: the format selector, the queue's mode and the playable check."""

from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from y2_dlp.config import Config
from y2_dlp.ipc import handle_command
from y2_dlp.queue import DownloadManager
from y2_dlp.runner import (
    VIDEO_FORMAT_SELECTOR,
    ProgressUpdate,
    build_download_cmd,
    build_probe_cmd,
    build_video_cmd,
    parse_progress_line,
    probe_video_codec,
    unplayable_reason,
)
from y2_dlp.web_page import INDEX_HTML


def _cfg(root: Path) -> Config:
    return Config(
        output_dir=str(root / "Music" / "y2-dlp"),
        video_dir=str(root / "Videos"),
        archive_path=str(root / "state" / "archive.txt"),
        video_archive_path=str(root / "state" / "archive-video.txt"),
        queue_file=str(root / "state" / "queue.txt"),
        config_path=str(root / "state" / "config.json"),
        status_path=str(root / "run" / "status.json"),
        socket_path=str(root / "run" / "control.sock"),
        yt_dlp_bin=str(root / "no-yt-dlp"),
        ffmpeg_bin=str(root / "no-ffmpeg"),
        ffprobe_bin=str(root / "no-ffprobe"),
        queue_poll_seconds=60.0,
    )


class _Window:
    def open(self):
        return True, ""

    def close(self):
        pass


class _Lease:
    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False


class VideoCommandTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        os.environ["Y2_DLP_ALLOW_ANY_OUTPUT_DIR"] = "1"
        self.addCleanup(os.environ.pop, "Y2_DLP_ALLOW_ANY_OUTPUT_DIR", None)
        self.cfg = _cfg(Path(self.tmp.name))

    def test_the_selector_asks_for_h264_at_most_480p_with_aac_sound(self) -> None:
        self.assertEqual(
            VIDEO_FORMAT_SELECTOR,
            "bv*[vcodec^=avc1][height<=480]+ba[ext=m4a]/b[ext=mp4][height<=480]",
        )
        cmd = build_video_cmd(self.cfg, "https://www.youtube.com/watch?v=v1")
        self.assertEqual(cmd[cmd.index("-f") + 1], VIDEO_FORMAT_SELECTOR)
        self.assertEqual(cmd[cmd.index("--merge-output-format") + 1], "mp4")
        self.assertEqual(cmd[cmd.index("-o") + 1], str(Path(self.tmp.name) / "Videos" / "%(title)s.%(ext)s"))
        self.assertEqual(cmd[cmd.index("--download-archive") + 1], self.cfg.video_archive_path)
        # A join, never a re-encode or an audio extraction.
        for flag in ("-x", "--audio-format", "--recode-video", "--embed-thumbnail"):
            self.assertNotIn(flag, cmd)
        self.assertEqual(cmd[-1], "https://www.youtube.com/watch?v=v1")

    def test_the_audio_command_is_unchanged(self) -> None:
        cmd = build_download_cmd(self.cfg, "https://x/a")
        self.assertIn("-x", cmd)
        self.assertEqual(cmd[cmd.index("--download-archive") + 1], self.cfg.archive_path)
        self.assertNotIn(VIDEO_FORMAT_SELECTOR, cmd)

    def test_the_merger_line_names_the_finished_film(self) -> None:
        upd = parse_progress_line('[Merger] Merging formats into "/media/sd/Videos/A Film.mp4"')
        assert upd is not None
        self.assertEqual((upd.phase, upd.output_path), ("finishing", "/media/sd/Videos/A Film.mp4"))
        self.assertEqual(upd.detail, "Joining picture and sound")

    def test_modes_are_audio_or_video(self) -> None:
        self.assertEqual(self.cfg.validate_mode(""), "audio")
        self.assertEqual(self.cfg.validate_mode(" Video "), "video")
        with self.assertRaises(ValueError):
            self.cfg.validate_mode("hd")

    def test_playable_codecs_match_reborns(self) -> None:
        for codec in ("h264", "mpeg4", "vp8", "vp9"):
            self.assertEqual(unplayable_reason(codec), "")
        self.assertEqual(unplayable_reason("hevc"), "Not playable on the Y2 (HEVC)")
        self.assertEqual(unplayable_reason("av1"), "Not playable on the Y2 (AV1)")
        self.assertEqual(unplayable_reason(""), "Not playable on the Y2 (no picture)")
        self.assertEqual(unplayable_reason(None), "", "no ffprobe: keep the film")

    def test_the_probe_reads_the_first_picture_stream(self) -> None:
        cmd = build_probe_cmd(self.cfg, "/v.mp4")
        self.assertEqual(cmd[0], self.cfg.ffprobe_bin)
        self.assertIn("v:0", cmd)
        self.assertIsNone(probe_video_codec(self.cfg, "/v.mp4"), "missing ffprobe")
        done = mock.Mock(returncode=0, stdout="h264\n")
        with mock.patch("y2_dlp.runner.subprocess.run", return_value=done):
            self.assertEqual(probe_video_codec(self.cfg, "/v.mp4"), "h264")


class VideoQueueTests(unittest.TestCase):
    """A fake run of the queue: films take the video path and are checked."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        os.environ["Y2_DLP_ALLOW_ANY_OUTPUT_DIR"] = "1"
        self.addCleanup(os.environ.pop, "Y2_DLP_ALLOW_ANY_OUTPUT_DIR", None)
        self.root = Path(self.tmp.name)
        self.cfg = _cfg(self.root)
        self.calls: list[tuple[str, str]] = []
        self.codec = "h264"

        def audio(cfg, url, on_progress, _spawn):
            self.calls.append(("audio", url))
            on_progress(ProgressUpdate(state="converting", percent=100.0, output_path=str(self.root / "s.m4a")))
            return 0, ""

        def video(cfg, url, on_progress, _spawn):
            self.calls.append(("video", url))
            film = Path(cfg.video_dir) / (url.rsplit("=", 1)[-1] + ".mp4")
            film.parent.mkdir(parents=True, exist_ok=True)
            film.write_bytes(b"film")
            on_progress(parse_progress_line("[download]  50.0% of 9.00MiB at 1.00MiB/s ETA 00:04"))
            on_progress(parse_progress_line(f'[Merger] Merging formats into "{film}"'))
            return 0, ""

        self.mgr = DownloadManager(
            self.cfg,
            download_fn=audio,
            video_download_fn=video,
            probe_fn=lambda _cfg, _path: self.codec,
            ip_fn=lambda: "",
            window_fn=_Window,
            lease_fn=_Lease,
        )
        self.mgr.start()
        self.addCleanup(self.mgr.stop)

    def _finished(self, n: int) -> list[dict]:
        deadline = time.time() + 5.0
        while time.time() < deadline:
            items = self.mgr.snapshot()["items"]
            if len(items) >= n and all(i["state"] in ("done", "error") for i in items):
                return items
            time.sleep(0.05)
        self.fail("queue did not finish")

    def test_a_film_downloads_into_videos_and_a_song_still_takes_the_audio_path(self) -> None:
        self.mgr.enqueue("https://y/watch?v=song")
        self.mgr.enqueue("https://y/watch?v=film", "A Film", mode="video")
        items = self._finished(2)
        self.assertEqual(self.calls, [("audio", "https://y/watch?v=song"), ("video", "https://y/watch?v=film")])
        song, film = items
        self.assertEqual((song["mode"], song["state"]), ("audio", "done"))
        self.assertEqual((film["mode"], film["state"], film["title"]), ("video", "done", "A Film"))
        self.assertEqual(film["output_path"], str(self.root / "Videos" / "film.mp4"))
        self.assertTrue((self.root / "Videos" / "film.mp4").is_file())

    def test_an_unplayable_film_is_reported_and_removed(self) -> None:
        self.codec = "hevc"
        self.mgr.enqueue("https://y/watch?v=hevc", mode="video")
        (item,) = self._finished(1)
        self.assertEqual((item["state"], item["error"]), ("error", "Not playable on the Y2 (HEVC)"))
        self.assertEqual(item["output_path"], "")
        self.assertFalse((self.root / "Videos" / "hevc.mp4").exists(), "not left half-done")

    def test_the_same_link_may_wait_once_as_audio_and_once_as_video(self) -> None:
        self.mgr.toggle_pause()
        a = self.mgr.enqueue("https://y/watch?v=x")
        self.assertIs(self.mgr.enqueue("https://y/watch?v=x"), a)
        v = self.mgr.enqueue("https://y/watch?v=x", mode="video")
        self.assertIsNot(v, a)
        with self.assertRaises(ValueError):
            self.mgr.enqueue("https://y/watch?v=x", mode="hd")

    def test_ipc_enqueue_takes_a_mode(self) -> None:
        self.mgr.toggle_pause()
        r = handle_command(self.mgr, {"cmd": "enqueue", "url": "https://y/watch?v=m", "mode": "video"})
        self.assertEqual((r["ok"], r["item"]["mode"]), (True, "video"))
        r = handle_command(self.mgr, {"cmd": "enqueue", "url": "https://y/watch?v=n"})
        self.assertEqual(r["item"]["mode"], "audio")
        self.assertFalse(handle_command(self.mgr, {"cmd": "enqueue", "url": "https://y/v", "mode": "x"})["ok"])


class VideoPageTests(unittest.TestCase):
    def test_the_page_has_an_audio_video_toggle_that_the_qr_can_preselect(self) -> None:
        for needle in ('id="modeAudio"', 'id="modeVideo"', '.get("mode") === "video"',
                       '{url, mode}', '{url, title, channel, mode}', '{items, mode}'):
            self.assertIn(needle, INDEX_HTML)


if __name__ == "__main__":
    unittest.main()
