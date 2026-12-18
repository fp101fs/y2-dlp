"""A song's Edit Metadata / Delete Track, finished on the phone from the Y2's
QR code: one-time tokens, the IPC that issues them, the phone routes and the
sidecar files a delete takes with it."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from y2_dlp import ipc, reborn_ctl
from y2_dlp.config import Config
from y2_dlp.library import Library, sidecar_paths
from y2_dlp.queue import DownloadManager
from y2_dlp.tokens import TOKEN_TTL, TokenError, TokenStore
from y2_dlp.web_ui import Api

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_companion import FakeAudio, FakeReborn  # noqa: E402


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class Window:
    def open(self) -> tuple[bool, str]:
        return True, ""

    def close(self) -> None:
        pass


class TokenTests(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = Clock()
        self.store = TokenStore(clock=self.clock)

    def test_a_token_names_one_file_and_one_action(self) -> None:
        t = self.store.issue("/media/sd/Music/a.m4a", "edit")
        self.assertGreaterEqual(len(t.token), 8)
        self.assertEqual(self.store.get(t.token).path, "/media/sd/Music/a.m4a")
        self.assertEqual(self.store.get(t.token, "edit").action, "edit")
        with self.assertRaises(TokenError):
            self.store.get(t.token, "delete")
        with self.assertRaises(TokenError):
            self.store.use(t.token, "delete")
        self.assertNotEqual(self.store.issue("/a.m4a", "edit").token, t.token)
        with self.assertRaises(ValueError):
            self.store.issue("/a.m4a", "format_card")
        with self.assertRaises(ValueError):
            self.store.issue("", "edit")

    def test_a_token_runs_out_after_ten_minutes(self) -> None:
        t = self.store.issue("/a.m4a", "delete")
        self.clock.now += TOKEN_TTL - 1
        self.store.get(t.token)
        self.clock.now += 1
        with self.assertRaises(TokenError):
            self.store.get(t.token)
        with self.assertRaises(TokenError):
            self.store.use(t.token, "delete")

    def test_a_token_works_once(self) -> None:
        t = self.store.issue("/a.m4a", "edit")
        self.store.get(t.token)
        self.store.get(t.token)  # opening the page twice is fine
        self.store.use(t.token, "edit")
        with self.assertRaises(TokenError):
            self.store.use(t.token, "edit")
        with self.assertRaises(TokenError):
            self.store.get(t.token)
        with self.assertRaises(TokenError):
            self.store.get("made-up")


class Card(unittest.TestCase):
    """A card with one album: a song with lyrics and its own cover beside it."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name
        env = mock.patch.dict(os.environ, {"Y2_DLP_SDCARD_ROOT": self.root, "Y2_DLP_LIBRARY_ROOTS": self.root})
        env.start()
        self.addCleanup(env.stop)
        album = Path(self.root, "Music/Band/LP")
        album.mkdir(parents=True)
        self.song = str(album / "01 Song.m4a")
        self.other = str(album / "02 Other.m4a")
        for p in (self.song, self.other):
            Path(p).write_bytes(b"audio")
        (album / "01 Song.lrc").write_text("[00:01]la")
        (album / "01 Song.jpg").write_bytes(b"\xff\xd8")
        (album / "02 Other.lrc").write_text("[00:01]la")
        (album / "cover.jpg").write_bytes(b"\xff\xd8")
        self.audio: dict[str, FakeAudio] = {}

        def opener(path: str) -> FakeAudio:
            return self.audio.setdefault(path, FakeAudio({"\xa9nam": ["Song"], "\xa9ART": ["Band"],
                                                          "\xa9alb": ["LP"], "trkn": [(1, 2)]}))

        self.lib = Library([self.root], opener=opener, window_fn=Window)
        kind = mock.patch("y2_dlp.retag._kind", return_value="mp4")  # FakeAudio is an MP4
        kind.start()
        self.addCleanup(kind.stop)


class SidecarTests(Card):
    def test_sidecars_are_the_songs_own_files(self) -> None:
        self.assertEqual(sorted(os.path.basename(p) for p in sidecar_paths(self.song)),
                         ["01 Song.jpg", "01 Song.lrc"])

    def test_delete_with_sidecars_keeps_the_album_cover_and_the_other_song(self) -> None:
        self.assertEqual(self.lib.delete([self.song], sidecars=True), 1)
        left = sorted(os.listdir(os.path.dirname(self.song)))
        self.assertEqual(left, ["02 Other.lrc", "02 Other.m4a", "cover.jpg"])

    def test_the_library_tab_delete_is_unchanged(self) -> None:
        self.lib.delete([self.song])
        self.assertIn("01 Song.lrc", os.listdir(os.path.dirname(self.song)))


class IssueTests(Card):
    def setUp(self) -> None:
        super().setUp()
        self.manager = mock.Mock(spec=DownloadManager)
        self.manager.cfg = Config(listen_port=8080)
        self.manager.tokens = TokenStore()
        self.manager.wifi_ip.return_value = "192.168.1.20"

    def test_reborn_gets_a_phone_address_for_a_song(self) -> None:
        r = ipc.handle_command(self.manager, {"cmd": "issue_token", "path": self.song, "action": "delete"})
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["url"], f"http://192.168.1.20:8080/?delete={r['token']}")
        self.assertEqual(self.manager.tokens.get(r["token"], "delete").path, self.song)

    def test_only_a_song_in_the_library_and_only_on_wifi(self) -> None:
        r = ipc.handle_command(self.manager, {"cmd": "issue_token", "path": "/etc/passwd", "action": "delete"})
        self.assertEqual(r, {"ok": False, "error": "Not a song in the library"})
        r = ipc.handle_command(self.manager, {"cmd": "issue_token", "path": self.song, "action": "wipe"})
        self.assertFalse(r["ok"])
        self.manager.wifi_ip.return_value = ""
        r = ipc.handle_command(self.manager, {"cmd": "issue_token", "path": self.song, "action": "edit"})
        self.assertEqual(r["error"], "Connect Wi-Fi to finish this on your phone")


class PhoneRouteTests(Card):
    def setUp(self) -> None:
        super().setUp()
        self.manager = mock.Mock(spec=DownloadManager)
        self.manager.cfg = Config()
        self.manager.tokens = TokenStore()
        self.reborn = mock.Mock()
        self.api = Api(self.manager, library=self.lib, reborn=self.reborn, helpers=mock.Mock(),
                       lease_fn=mock.MagicMock)

    def post(self, route: str, body: dict[str, Any]) -> dict[str, Any]:
        out = self.api.post(route, body)
        assert out is not None
        return out

    def test_edit_round_trip(self) -> None:
        token = self.manager.tokens.issue(self.song, "edit").token
        page = self.api.get("/api/phone", {"t": [token]})
        assert page is not None
        self.assertEqual((page["action"], page["tags"]["title"], page["tags"]["track_no"]), ("edit", "Song", 1))
        r = self.post("/api/phone/edit", {"token": token, "title": "New Name", "artist": "Band",
                                          "album": "LP", "year": "2001", "genre": "Rock", "track_no": "3/9",
                                          "path": "/etc/passwd"})
        self.assertTrue(r["ok"], r)
        self.assertEqual((r["tags"]["title"], r["tags"]["year"], r["tags"]["track_no"]), ("New Name", "2001", 3))
        self.assertEqual(self.audio[self.song].saved, 1, "the token's file, never a path the page sends")
        self.reborn.scan.assert_called_once()
        self.reborn.phone_done.assert_called_once_with(token)
        again = self.post("/api/phone/edit", {"token": token, "title": "Twice"})
        self.assertFalse(again["ok"], "a token works once")
        self.assertEqual(self.audio[self.song].saved, 1)

    def test_delete_needs_all_three_confirms(self) -> None:
        token = self.manager.tokens.issue(self.song, "delete").token
        every = {"token": token, "summary": True, "typed": "DELETE", "final": True}
        for missing, value in (("summary", False), ("typed", "delete"), ("typed", ""), ("final", None)):
            r = self.post("/api/phone/delete", {**every, missing: value})
            self.assertFalse(r["ok"], missing)
            self.assertTrue(os.path.exists(self.song))
        self.reborn.phone_done.assert_not_called()
        self.assertTrue(self.post("/api/phone/delete", every)["ok"])
        self.assertFalse(os.path.exists(self.song))
        self.assertFalse(os.path.exists(self.song[:-4] + ".lrc"))
        self.reborn.phone_done.assert_called_once_with(token)
        self.assertFalse(self.post("/api/phone/delete", every)["ok"], "a token works once")

    def test_an_edit_token_cannot_delete(self) -> None:
        token = self.manager.tokens.issue(self.song, "edit").token
        r = self.post("/api/phone/delete", {"token": token, "summary": True, "typed": "DELETE", "final": True})
        self.assertFalse(r["ok"])
        self.assertTrue(os.path.exists(self.song))

    def test_the_player_being_away_does_not_fail_the_change(self) -> None:
        self.reborn.phone_done.side_effect = reborn_ctl.RebornError("away")
        self.reborn.scan.side_effect = reborn_ctl.RebornError("away")
        token = self.manager.tokens.issue(self.song, "edit").token
        self.assertTrue(self.post("/api/phone/edit", {"token": token, "title": "X"})["ok"])

    def test_the_page_has_the_phone_sheet(self) -> None:
        from y2_dlp.web_page import INDEX_HTML
        for part in ('id="phone"', "/api/phone/delete", "Delete Forever", '"DELETE"'):
            self.assertIn(part, INDEX_HTML)


class RebornClientTests(unittest.TestCase):
    def test_phone_done_names_the_token(self) -> None:
        fake = FakeReborn()
        self.addCleanup(fake.close)
        reborn_ctl.phone_done("abc123", socket_path=fake.path)
        self.assertEqual(fake.requests[-1]["command"], {"op": "phone_done", "token": "abc123"})


if __name__ == "__main__":
    unittest.main()
