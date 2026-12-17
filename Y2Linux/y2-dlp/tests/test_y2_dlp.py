"""Unit tests for y2-dlp daemon, progress parser, search JSON parser, IPC, and LAN UI."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from y2_dlp.config import Config
from y2_dlp.ipc import IpcServer, send_ipc_request
from y2_dlp.queue import DownloadManager
from y2_dlp.runner import (
    ProgressUpdate,
    SearchResult,
    build_download_cmd,
    build_search_cmd,
    parse_progress_line,
    parse_search_json_lines,
    run_search,
)
from y2_dlp.web_ui import WebServer


class RunnerParserTests(unittest.TestCase):
    def test_parse_progress_lines(self) -> None:
        u1 = parse_progress_line("[download]  42.3% of   4.50MiB at  1.23MiB/s ETA 00:02")
        self.assertIsNotNone(u1)
        assert u1 is not None
        self.assertEqual(u1.state, "downloading")
        self.assertAlmostEqual(u1.percent or 0.0, 42.3)
        self.assertEqual(u1.speed, "1.23MiB/s")
        self.assertEqual(u1.eta, "00:02")

        u2 = parse_progress_line(
            "[ExtractAudio] Destination: /media/sd/Music/y2-dlp/Artist/Song.m4a"
        )
        self.assertIsNotNone(u2)
        assert u2 is not None
        self.assertEqual(u2.state, "converting")
        self.assertEqual(u2.output_path, "/media/sd/Music/y2-dlp/Artist/Song.m4a")

        u3 = parse_progress_line(
            "[download] dQw4w9WgXcQ: has already been recorded in the archive"
        )
        self.assertIsNotNone(u3)
        assert u3 is not None
        self.assertEqual(u3.state, "done")
        self.assertTrue(u3.already_archived)

    def test_native_audio_selector_avoids_reencode(self) -> None:
        for fmt, want in (
            ("m4a", "bestaudio[ext=m4a]/bestaudio"),
            ("opus", "bestaudio[acodec=opus]/bestaudio"),
            ("mp3", "bestaudio"),
        ):
            cfg = Config(audio_format=fmt, output_dir="/media/sd/Music/y2-dlp")
            cmd = build_download_cmd(cfg, "https://www.youtube.com/watch?v=abc123")
            self.assertEqual(cmd[cmd.index("-f") + 1], want)

    def test_parse_real_phase_lines(self) -> None:
        # Captured from yt-dlp 2026.12.12 on the Y2 (see runner.py).
        cases = [
            ("[youtube] Extracting URL: https://www.youtube.com/watch?v=LrM_Y39Gmhk",
             "downloading", "extracting", "Fetching video info"),
            ("[youtube] LrM_Y39Gmhk: Downloading player 1ba5f3ca-tcl",
             "downloading", "extracting", "Fetching video info"),
            ("[youtube] [jsc:quickjs] Solving JS challenges using quickjs",
             "downloading", "solving", "Solving YouTube challenge"),
            ("[info] LrM_Y39Gmhk: Downloading 1 format(s): 140",
             "downloading", "extracting", "Fetching video info"),
            ("[download]  48.3% of    2.07MiB at    3.45MiB/s ETA 00:00",
             "downloading", "downloading", ""),
            ("[download] 100% of    2.01MiB in 00:00:00 at 3.01MiB/s",
             "downloading", "downloading", ""),
            ('[FixupM4a] Correcting container of "/media/sd/Music/y2-dlp/A/S.m4a"',
             "converting", "finishing", "Fixing container"),
            ("[ExtractAudio] Destination: /media/sd/Music/y2-dlp/A/S.m4a",
             "converting", "converting", "Re-encoding audio"),
            ("[ExtractAudio] Not converting audio /media/sd/Music/y2-dlp/A/S.m4a; "
             "file is already in target format m4a",
             "converting", "finishing", "Finishing"),
            ('[Metadata] Adding metadata to "/media/sd/Music/y2-dlp/A/S.m4a"',
             "converting", "finishing", "Adding metadata"),
            ('[ThumbnailsConvertor] Converting thumbnail "/x/S.webp" to png',
             "converting", "finishing", "Converting cover art"),
            ('[EmbedThumbnail] mutagen: Adding thumbnail to "/x/S.m4a"',
             "converting", "finishing", "Embedding cover art"),
        ]
        for line, state, phase, detail in cases:
            with self.subTest(line=line):
                upd = parse_progress_line(line)
                assert upd is not None
                self.assertEqual((upd.state, upd.phase, upd.detail), (state, phase, detail))
        self.assertAlmostEqual(
            parse_progress_line("[download] 100% of    2.01MiB in 00:00:00 at 3.01MiB/s").percent or 0,
            100.0,
        )
        self.assertIsNone(parse_progress_line("[debug] Loaded 1748 extractors"))
        self.assertIsNone(parse_progress_line("WARNING: something"))

    def test_parse_search_json_lines(self) -> None:
        sample = "\n".join(
            [
                json.dumps(
                    {
                        "id": "abc123",
                        "title": "Lofi Chill Beats",
                        "channel": "Chill Radio",
                        "duration": 185,
                        "url": "abc123",
                    }
                ),
                json.dumps(
                    {
                        "id": "xyz999",
                        "title": "Long Mix",
                        "uploader": "DJ Test",
                        "duration": 3665,
                        "webpage_url": "https://www.youtube.com/watch?v=xyz999",
                    }
                ),
                "not json at all",
            ]
        )
        results = parse_search_json_lines(sample)
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0].title, "Lofi Chill Beats")
        self.assertEqual(results[0].channel, "Chill Radio")
        self.assertEqual(results[0].duration_str, "3:05")
        self.assertEqual(results[0].url, "https://www.youtube.com/watch?v=abc123")
        self.assertEqual(results[1].duration_str, "1:01:05")

    def test_emmc_write_guard(self) -> None:
        old = os.environ.pop("Y2_DLP_ALLOW_ANY_OUTPUT_DIR", None)
        try:
            cfg = Config()
            with self.assertRaises(ValueError):
                cfg.validate_output_dir("/data/music")
            with self.assertRaises(ValueError):
                cfg.validate_output_dir("/tmp/music")
            self.assertEqual(
                cfg.validate_output_dir("/media/sd/Music/y2-dlp"),
                "/media/sd/Music/y2-dlp",
            )
        finally:
            if old is not None:
                os.environ["Y2_DLP_ALLOW_ANY_OUTPUT_DIR"] = old

    def test_build_download_cmd_defaults(self) -> None:
        cfg = Config(audio_format="opus", output_dir="/media/sd/Music/y2-dlp")
        cmd = build_download_cmd(cfg, "https://www.youtube.com/watch?v=abc123")
        self.assertEqual(cmd[cmd.index("-f") + 1], "bestaudio[acodec=opus]/bestaudio")
        self.assertIn("--audio-format", cmd)
        self.assertIn("opus", cmd)
        self.assertIn("--embed-metadata", cmd)
        self.assertIn("--no-playlist", cmd)
        self.assertIn("--download-archive", cmd)
        self.assertEqual(cmd[-1], "https://www.youtube.com/watch?v=abc123")

    def _fake_yt_dlp(self, root: Path, help_text: str) -> Config:
        ytdlp = root / "yt-dlp"
        ytdlp.write_text(f"#!/bin/sh\necho '{help_text}'\n")
        ytdlp.chmod(0o755)
        qjs = root / "qjs"
        qjs.write_text("#!/bin/sh\n")
        qjs.chmod(0o755)
        return Config(yt_dlp_bin=str(ytdlp), quickjs_bin=str(qjs))

    def test_js_runtimes_omitted_for_old_yt_dlp(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = self._fake_yt_dlp(Path(tmp), "  --no-js  Disable js")
            self.assertNotIn("--js-runtimes", build_download_cmd(cfg, "https://x"))

    def test_js_runtimes_passed_for_new_yt_dlp(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = self._fake_yt_dlp(Path(tmp), "  --js-runtimes RUNTIME[:PATH]")
            cmd = build_download_cmd(cfg, "https://x")
            idx = cmd.index("--js-runtimes")
            self.assertEqual(cmd[idx + 1], f"quickjs:{cfg.quickjs_bin}")

    def test_search_never_probes_js_runtimes(self) -> None:
        # A flat search needs no JS; the `--help` probe made a cold first
        # search exceed Reborn's IPC timeout on the Y2.
        with tempfile.TemporaryDirectory() as tmp:
            cfg = self._fake_yt_dlp(Path(tmp), "  --js-runtimes RUNTIME[:PATH]")
            with mock.patch("y2_dlp.runner.subprocess.run") as run:
                cmd = build_search_cmd(cfg, "lofi")
            run.assert_not_called()
            self.assertNotIn("--js-runtimes", cmd)

    def test_search_timeout_is_friendly(self) -> None:
        cfg = Config(yt_dlp_bin="/bin/false")
        with mock.patch(
            "y2_dlp.runner.subprocess.run",
            side_effect=subprocess.TimeoutExpired(["yt-dlp"], 60.0),
        ):
            with self.assertRaisesRegex(RuntimeError, "^Search timed out, try again$"):
                run_search(cfg, "lofi")


class ThumbnailDetectionTests(unittest.TestCase):
    def _cfg(self, root: Path, filters: str) -> Config:
        ffmpeg = root / "ffmpeg"
        ffmpeg.write_text(f"#!/bin/sh\nprintf '%s\\n' '{filters}'\n")
        ffmpeg.chmod(0o755)
        return Config(output_dir="/media/sd/Music/y2-dlp", ffmpeg_bin=str(ffmpeg))

    def test_thumbnail_skipped_without_scale_filter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = self._cfg(Path(tmp), " .. format            V->V       Convert")
            self.assertNotIn("--embed-thumbnail", build_download_cmd(cfg, "https://x"))

    def test_thumbnail_embedded_with_scale_filter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = self._cfg(Path(tmp), " .. scale             V->V       Scale")
            self.assertIn("--embed-thumbnail", build_download_cmd(cfg, "https://x"))


class KeydropTests(unittest.TestCase):
    def test_imports_valid_keys_once_and_removes_drop(self) -> None:
        from y2_dlp.keydrop import import_keydrop

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            drop = root / "authorized_keys.drop"
            dest = root / "ssh" / "authorized_keys"
            drop.write_text("ssh-ed25519 AAAAC3Nza test@mac\nnot a key\n")
            self.assertEqual(import_keydrop(str(drop), str(dest), sd_root=None), 1)
            self.assertFalse(drop.exists())
            self.assertEqual(dest.read_text(), "ssh-ed25519 AAAAC3Nza test@mac\n")
            self.assertEqual(dest.stat().st_mode & 0o777, 0o600)
            drop.write_text("ssh-ed25519 AAAAC3Nza test@mac\n")
            self.assertEqual(import_keydrop(str(drop), str(dest), sd_root=None), 0)
            self.assertEqual(dest.read_text().count("ssh-ed25519"), 1)


class DaemonIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        os.environ["Y2_DLP_ALLOW_ANY_OUTPUT_DIR"] = "1"
        self.cfg = Config(
            output_dir=str(self.root / "Music" / "y2-dlp"),
            archive_path=str(self.root / "state" / "archive.txt"),
            queue_file=str(self.root / "state" / "queue.txt"),
            config_path=str(self.root / "state" / "config.json"),
            status_path=str(self.root / "run" / "status.json"),
            socket_path=str(self.root / "run" / "control.sock"),
            listen_host="127.0.0.1",
            listen_port=0,
            queue_poll_seconds=0.2,
        )
        self.fail_once = True

        def fake_download(cfg, url, on_progress, on_spawn):
            on_progress(ProgressUpdate(state="downloading", percent=50.0, speed="2.0MiB/s", eta="00:01"))
            if "fail" in url and self.fail_once:
                self.fail_once = False
                return 1, "ERROR: simulated network error"
            on_progress(
                ProgressUpdate(
                    state="converting",
                    percent=100.0,
                    output_path=str(Path(cfg.output_dir) / "Artist" / "Track.m4a"),
                )
            )
            return 0, ""

        def fake_search(_cfg, query):
            return [
                SearchResult(
                    id="id1",
                    title=f"Result for {query}",
                    channel="Test Channel",
                    duration_sec=210,
                    duration_str="3:30",
                    url="https://www.youtube.com/watch?v=id1",
                )
            ]

        self.manager = DownloadManager(
            self.cfg,
            download_fn=fake_download,
            search_fn=fake_search,
            update_fn=lambda _c: (True, "yt-dlp is up to date"),
            ip_fn=lambda: "192.168.1.42",
        )
        self.ipc = IpcServer(self.cfg.socket_path, self.manager)
        self.web = WebServer("127.0.0.1", 0, self.manager)
        self.manager.start()
        self.ipc.start()
        self.web.start()

    def tearDown(self) -> None:
        self.web.stop()
        self.ipc.stop()
        self.manager.stop()
        self.tmp.cleanup()
        os.environ.pop("Y2_DLP_ALLOW_ANY_OUTPUT_DIR", None)

    def _wait_for(self, predicate, timeout: float = 3.0) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if predicate():
                return
            time.sleep(0.05)
        self.fail("Timed out waiting for condition")

    def test_ipc_enqueue_retry_search_and_status_file(self) -> None:
        # Search over Unix IPC
        search_resp = send_ipc_request(
            self.cfg.socket_path, {"cmd": "search", "query": "ambient"}
        )
        self.assertTrue(search_resp["ok"])
        self.assertEqual(search_resp["results"][0]["title"], "Result for ambient")

        # Enqueue an item that fails first, then retry it
        add_resp = send_ipc_request(
            self.cfg.socket_path,
            {"cmd": "enqueue", "url": "https://www.youtube.com/watch?v=fail123"},
        )
        self.assertTrue(add_resp["ok"])
        item_id = add_resp["item"]["id"]

        self._wait_for(
            lambda: any(
                it["id"] == item_id and it["state"] == "error"
                for it in self.manager.snapshot()["items"]
            )
        )

        retry_resp = send_ipc_request(
            self.cfg.socket_path, {"cmd": "retry", "id": item_id}
        )
        self.assertTrue(retry_resp["ok"])
        self._wait_for(
            lambda: any(
                it["id"] == item_id and it["state"] == "done"
                for it in self.manager.snapshot()["items"]
            )
        )

        # Verify status.json on disk matches
        status_json = json.loads(Path(self.cfg.status_path).read_text(encoding="utf-8"))
        self.assertEqual(status_json["wifi_ip"], "192.168.1.42")
        self.assertEqual(status_json["items"][0]["state"], "done")

    def test_queue_file_watcher_and_http_ui(self) -> None:
        qfile = Path(self.cfg.queue_file)
        qfile.parent.mkdir(parents=True, exist_ok=True)
        qfile.write_text(
            "# comment\nhttps://www.youtube.com/watch?v=fromfile\n", encoding="utf-8"
        )
        self._wait_for(
            lambda: any(
                it["url"] == "https://www.youtube.com/watch?v=fromfile" and it["state"] == "done"
                for it in self.manager.snapshot()["items"]
            )
        )
        # Processed URL should have been removed while keeping comments
        self.assertEqual(qfile.read_text(encoding="utf-8").strip(), "# comment")

        # Verify HTTP companion UI serves HTML and JSON status
        base = f"http://127.0.0.1:{self.web.bound_port}"
        with urllib.request.urlopen(f"{base}/") as resp:
            html = resp.read().decode("utf-8")
            self.assertIn("<title>y2-dlp", html)
        with urllib.request.urlopen(f"{base}/api/status") as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["status"]["wifi_ip"], "192.168.1.42")


if __name__ == "__main__":
    unittest.main()


class PhaseTrackingTests(unittest.TestCase):
    def test_active_item_reports_real_phase_and_clears_it_when_done(self) -> None:
        import threading

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        os.environ["Y2_DLP_ALLOW_ANY_OUTPUT_DIR"] = "1"
        self.addCleanup(os.environ.pop, "Y2_DLP_ALLOW_ANY_OUTPUT_DIR", None)
        cfg = Config(
            output_dir=str(root / "Music"),
            archive_path=str(root / "archive.txt"),
            queue_file=str(root / "queue.txt"),
            config_path=str(root / "config.json"),
            status_path=str(root / "status.json"),
            socket_path=str(root / "control.sock"),
            queue_poll_seconds=0.2,
        )
        solving = threading.Event()
        release = threading.Event()

        def fake_download(_cfg, _url, on_progress, _on_spawn):
            on_progress(parse_progress_line("[youtube] [jsc:quickjs] Solving JS challenges using quickjs"))
            solving.set()
            release.wait(5.0)
            on_progress(parse_progress_line("[download]  48.3% of    2.07MiB at    3.45MiB/s ETA 00:00"))
            return 0, ""

        mgr = DownloadManager(cfg, download_fn=fake_download, ip_fn=lambda: "")
        mgr.start()
        self.addCleanup(mgr.stop)
        mgr.enqueue("https://www.youtube.com/watch?v=abc")
        self.assertTrue(solving.wait(3.0))
        active = mgr.snapshot()["active"]
        self.assertEqual(active["state"], "downloading")
        self.assertEqual(active["phase"], "solving")
        self.assertEqual(active["detail"], "Solving YouTube challenge")
        self.assertGreaterEqual(active["phase_elapsed"], 0)
        release.set()
        deadline = time.time() + 3.0
        while time.time() < deadline and mgr.snapshot()["items"][0]["state"] != "done":
            time.sleep(0.05)
        item = mgr.snapshot()["items"][0]
        self.assertEqual((item["state"], item["phase"], item["phase_elapsed"]), ("done", "", 0))


class SdCardWriteWindowTests(unittest.TestCase):
    """The card is read-only between writes (Y2Linux protected mount)."""

    def setUp(self) -> None:
        from y2_dlp import sdcard

        self.sdcard = sdcard
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.sd = root / "sd"
        self.sd.mkdir()
        self.platform = root / "y2-platform"
        self.platform.write_text("#!/bin/sh\n")
        self.platform.chmod(0o755)
        os.environ.pop("Y2_DLP_ALLOW_ANY_OUTPUT_DIR", None)
        os.environ["Y2_DLP_SDCARD_ROOT"] = str(self.sd)
        self.addCleanup(os.environ.pop, "Y2_DLP_SDCARD_ROOT", None)
        self.calls: list[list[str]] = []
        self.writable = False
        patches = [
            mock.patch.object(sdcard, "is_mounted", lambda *a, **k: True),
            mock.patch.object(sdcard, "is_writable", lambda *a, **k: self.writable),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def _runner(self, answer: dict, code: int = 0, opens: bool = True):
        def run(argv):
            self.calls.append(argv)
            if opens and "--release" not in argv:
                self.writable = True
            if "--release" in argv:
                self.writable = False
            return subprocess.CompletedProcess(argv, code, json.dumps(answer), "")

        return run

    def _window(self, run, **kw):
        return self.sdcard.WriteWindow(runner=run, platform_bin=str(self.platform), **kw)

    def test_opens_and_releases_y2_dlp_window(self) -> None:
        w = self._window(self._runner({"state": "Ready", "writable": True}), renew_every=None)
        self.assertEqual(w.open(), (True, ""))
        self.assertEqual(
            self.calls[0][:6],
            [str(self.platform), "media", "write", "--holder", "y2-dlp", "--seconds"],
        )
        w.close()
        self.assertIn("--release", self.calls[-1])
        self.assertFalse(self.writable)

    def test_damaged_card_gets_a_clear_error(self) -> None:
        answer = {"state": "Degraded", "writable": False, "failure": "card_has_errors"}
        w = self._window(self._runner(answer, code=1, opens=False))
        ok, err = w.open()
        self.assertFalse(ok)
        self.assertIn("filesystem errors", err)
        self.assertIn("repair", err)

    def test_still_read_only_after_window_is_refused(self) -> None:
        w = self._window(self._runner({"state": "Ready", "writable": True}, opens=False), renew_every=None)
        self.assertEqual(w.open(), (False, self.sdcard.READ_ONLY_MESSAGE))
        self.assertIn("--release", self.calls[-1])

    def test_old_image_without_holder_still_works_while_writable(self) -> None:
        # e.g. USB attached: the platform's `usb` window keeps the card rw.
        self.writable = True

        def run(argv):
            return subprocess.CompletedProcess(argv, 2, "", "error: argument --holder: invalid choice: 'y2-dlp'")

        self.assertEqual(self._window(run).open(), (True, ""))

    def test_old_image_without_holder_on_read_only_card(self) -> None:
        def run(argv):
            return subprocess.CompletedProcess(argv, 2, "", "error: argument --holder: invalid choice: 'y2-dlp'")

        ok, err = self._window(run).open()
        self.assertFalse(ok)
        self.assertIn("update the image", err)

    def test_window_is_renewed_while_downloading(self) -> None:
        w = self._window(self._runner({"state": "Ready", "writable": True}), renew_every=0.05)
        self.assertTrue(w.open()[0])
        time.sleep(0.3)
        w.close()
        opens = [c for c in self.calls if "--release" not in c]
        self.assertGreaterEqual(len(opens), 3)
        self.assertIn("--release", self.calls[-1])

    def test_read_only_card_fails_before_preparing(self) -> None:
        started = threading.Event()

        def fake_download(*_a):
            started.set()
            return 0, ""

        answer = {"state": "Degraded", "writable": False, "failure": "card_has_errors"}
        run = self._runner(answer, code=1, opens=False)
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Config(
                output_dir=str(self.sd / "Music"),
                status_path=str(Path(tmp) / "status.json"),
                socket_path=str(Path(tmp) / "control.sock"),
                queue_file=str(Path(tmp) / "queue.txt"),
                queue_poll_seconds=0.2,
            )
            mgr = DownloadManager(
                cfg, download_fn=fake_download, ip_fn=lambda: "", window_fn=lambda: self._window(run)
            )
            mgr.start()
            self.addCleanup(mgr.stop)
            mgr.enqueue("https://www.youtube.com/watch?v=abc")
            deadline = time.time() + 3.0
            while time.time() < deadline and mgr.snapshot()["items"][0]["state"] != "error":
                time.sleep(0.05)
        item = mgr.snapshot()["items"][0]
        self.assertEqual(item["state"], "error")
        self.assertIn("read-only", item["error"])
        self.assertFalse(started.is_set())

    def test_require_sd_mounted_rejects_read_only_mount(self) -> None:
        cfg = Config(output_dir=str(self.sd / "Music"))
        ro = os.statvfs_result((4096,) * 8 + (os.ST_RDONLY, 255))
        with mock.patch("y2_dlp.config.os.path.ismount", return_value=True), mock.patch(
            "y2_dlp.config.os.statvfs", return_value=ro
        ):
            with self.assertRaisesRegex(ValueError, "microSD is read-only"):
                cfg.require_sd_mounted()
