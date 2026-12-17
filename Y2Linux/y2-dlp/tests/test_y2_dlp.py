"""Unit tests for y2-dlp daemon, progress parser, search JSON parser, IPC, and LAN UI."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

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
        self.assertIn("-f", cmd)
        self.assertIn("bestaudio", cmd)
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
            self.assertNotIn("--js-runtimes", build_search_cmd(cfg, "lofi"))

    def test_js_runtimes_passed_for_new_yt_dlp(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = self._fake_yt_dlp(Path(tmp), "  --js-runtimes RUNTIME[:PATH]")
            cmd = build_search_cmd(cfg, "lofi")
            idx = cmd.index("--js-runtimes")
            self.assertEqual(cmd[idx + 1], f"quickjs:{cfg.quickjs_bin}")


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
