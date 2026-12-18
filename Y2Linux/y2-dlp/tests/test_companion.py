"""The companion web page: Reborn's control socket client, the library on the
card, playlist import, Find metadata and the web routes."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from typing import Any
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from y2_dlp import companion, reborn_ctl
from y2_dlp.config import Config
from y2_dlp.library import audio_paths, Library, read_song
from y2_dlp.queue import DownloadManager
from y2_dlp.web_ui import Api, WebServer

try:
    import mutagen  # noqa: F401

    HAVE_MUTAGEN = True
except ImportError:
    HAVE_MUTAGEN = False


class FakeReborn:
    """Reborn's control socket: records each request, answers from `reply`."""

    def __init__(self, reply=None) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "control.sock")
        self.requests: list[dict[str, Any]] = []
        self.reply = reply or (lambda req: {"version": 1, "id": req["id"], "ok": True, "result": {"done": True}})
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.bind(self.path)
        self.sock.listen(4)
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self) -> None:
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with conn:
                data = b""
                while not data.endswith(b"\n"):
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    data += chunk
                req = json.loads(data)
                self.requests.append(req)
                conn.sendall((json.dumps(self.reply(req)) + "\n").encode())

    def close(self) -> None:
        self.sock.close()
        self.dir.cleanup()


class RebornClientTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fake = FakeReborn()
        self.addCleanup(self.fake.close)

    def test_playback_actions_are_sent_in_reborns_protocol(self) -> None:
        reborn_ctl.playback("pause", socket_path=self.fake.path)
        reborn_ctl.playback("seek", 61000, socket_path=self.fake.path)
        reborn_ctl.playback("volume", 140, socket_path=self.fake.path)
        reborn_ctl.playback("play_path", "/media/sd/Music/a.m4a", socket_path=self.fake.path)
        reborn_ctl.scan(socket_path=self.fake.path)
        cmds = [r["command"] for r in self.fake.requests]
        self.assertEqual(cmds[0], {"op": "playback", "action": {"action": "pause"}})
        self.assertEqual(cmds[1], {"op": "playback", "action": {"action": "seek", "value": 61000}})
        self.assertEqual(cmds[2]["action"], {"action": "volume", "value": 100}, "volume is 0 to 100")
        self.assertEqual(cmds[3]["action"], {"action": "play_path", "value": "/media/sd/Music/a.m4a"})
        self.assertEqual(cmds[4], {"op": "scan"})
        self.assertTrue(all(r["version"] == 1 and isinstance(r["id"], int) for r in self.fake.requests))
        with self.assertRaises(reborn_ctl.RebornError):
            reborn_ctl.playback("exec", socket_path=self.fake.path)

    def test_now_playing_flattens_reborns_status(self) -> None:
        status = {"playback": {"state": "playing", "position_ms": 1500, "duration_ms": 200000, "volume": 60,
                               "queue_length": 9, "queue_position": 2,
                               "track": {"id": 4, "title": "Song", "artist": "Band", "album": "LP",
                                         "path": "/media/sd/Music/Band/LP/01.m4a", "radio": False}},
                  "library": {"scanning": False}}
        self.fake.reply = lambda req: {"version": 1, "id": req["id"], "ok": True, "result": status}
        now = reborn_ctl.now_playing(self.fake.path)
        self.assertTrue(now["playing"])
        self.assertEqual((now["title"], now["artist"], now["album"]), ("Song", "Band", "LP"))
        self.assertEqual((now["position_ms"], now["duration_ms"], now["volume"]), (1500, 200000, 60))
        self.assertEqual(now["path"], "/media/sd/Music/Band/LP/01.m4a")

    def test_a_refusal_or_no_player_is_an_error(self) -> None:
        self.fake.reply = lambda req: {"version": 1, "id": req["id"], "ok": False, "error": "path not in library"}
        with self.assertRaisesRegex(reborn_ctl.RebornError, "path not in library"):
            reborn_ctl.playback("play_path", "/x.m4a", socket_path=self.fake.path)
        with self.assertRaisesRegex(reborn_ctl.RebornError, "not answering"):
            reborn_ctl.status(os.path.join(self.fake.dir.name, "missing.sock"))


class FakeTags(dict):
    pass


class FakeAudio:
    """Enough of mutagen's MP4 for read_song and the tag writer."""

    def __init__(self, tags: dict[str, Any], length: float = 200.0) -> None:
        self.tags = FakeTags(tags)
        self.info = mock.Mock(length=length)
        self.saved = 0

    def save(self) -> None:
        self.saved += 1


class LibraryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name
        env = mock.patch.dict(os.environ, {"Y2_DLP_SDCARD_ROOT": self.root, "Y2_DLP_ALLOW_ANY_OUTPUT_DIR": "1"})
        env.start()
        self.addCleanup(env.stop)
        self.tags: dict[str, dict[str, Any]] = {}
        for rel, tags in {
            "Music/Band/LP/01 Intro.m4a": {"\xa9nam": ["Intro"], "\xa9ART": ["Band"], "\xa9alb": ["LP"],
                                           "trkn": [(1, 2)], "\xa9day": ["1999-01-01"]},
            "Music/Band/LP/02 Song.m4a": {"\xa9nam": ["Song"], "\xa9ART": ["Band"], "\xa9alb": ["LP"],
                                          "trkn": [(2, 2)], "covr": [b"\xff\xd8cover"]},
            "Music/The Others/single.m4a": {"\xa9nam": ["Alone"], "\xa9ART": ["The Others"]},
            "y2-dlp/archive.m4a": {"\xa9nam": ["Not music"]},
        }.items():
            full = os.path.join(self.root, rel)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            Path(full).write_bytes(b"audio")
            self.tags[full] = tags
        Path(self.root, "Music/Band/LP/cover.jpg").write_bytes(b"\xff\xd8folder")
        self.opened: list[str] = []
        self.audio: dict[str, FakeAudio] = {}

        def opener(path: str) -> FakeAudio:
            self.opened.append(path)
            self.audio.setdefault(path, FakeAudio(dict(self.tags[path])))
            return self.audio[path]

        self.lib = Library([self.root], opener=opener)

    def test_songs_group_by_artist_and_album_in_track_order(self) -> None:
        data = self.lib.grouped()
        self.assertEqual(data["count"], 3, "y2-dlp's own folder holds no music")
        self.assertEqual([a["name"] for a in data["artists"]], ["Band", "The Others"])
        lp = data["artists"][0]["albums"][0]
        self.assertEqual((lp["name"], lp["year"]), ("LP", "1999"))
        self.assertEqual([s["title"] for s in lp["songs"]], ["Intro", "Song"])
        self.assertTrue(lp["art"].endswith("02 Song.m4a"), "the album's cover comes from a song that has one")
        self.assertEqual(data["artists"][1]["albums"][0]["name"], "Singles")
        self.assertEqual(self.lib.grouped("alone")["count"], 1)
        self.assertGreater(data["space"]["total"], 0)

    def test_a_second_walk_reads_only_changed_files(self) -> None:
        self.lib.songs()
        first = len(self.opened)
        self.lib.songs(refresh=True)
        self.assertEqual(len(self.opened), first, "unchanged files are not read again")
        path = os.path.join(self.root, "Music/Band/LP/01 Intro.m4a")
        Path(path).write_bytes(b"longer audio")
        self.lib.songs(refresh=True)
        self.assertEqual(self.opened[first:], [path])

    def test_covers_are_embedded_or_the_folders_picture(self) -> None:
        song = os.path.join(self.root, "Music/Band/LP/02 Song.m4a")
        self.assertEqual(self.lib.art(song), (b"\xff\xd8cover", "image/jpeg"))
        bare = os.path.join(self.root, "Music/Band/LP/01 Intro.m4a")
        self.assertEqual(self.lib.art(bare), (b"\xff\xd8folder", "image/jpeg"))
        self.assertIsNone(self.lib.art(os.path.join(self.root, "Music/The Others/single.m4a")))

    def test_only_songs_in_the_library_are_served_or_changed(self) -> None:
        outside = tempfile.NamedTemporaryFile(suffix=".m4a", delete=False)
        self.addCleanup(os.unlink, outside.name)
        for bad in (outside.name, os.path.join(self.root, "Music/../../etc/passwd"),
                    os.path.join(self.root, "Music/Band/LP/cover.jpg"), ""):
            with self.assertRaises(ValueError, msg=bad):
                self.lib.art(bad)
            with self.assertRaises(ValueError, msg=bad):
                self.lib.delete([bad])

    def test_delete_removes_songs_and_the_folders_they_leave_empty(self) -> None:
        a = os.path.join(self.root, "Music/Band/LP/01 Intro.m4a")
        b = os.path.join(self.root, "Music/Band/LP/02 Song.m4a")
        self.assertEqual(self.lib.delete([a]), 1)
        self.assertTrue(os.path.isdir(os.path.join(self.root, "Music/Band/LP")))
        self.assertEqual(self.lib.delete([b]), 1)
        self.assertFalse(os.path.exists(os.path.join(self.root, "Music/Band")), "LP and its cover.jpg go too")
        self.assertTrue(os.path.isdir(os.path.join(self.root, "Music")))
        self.assertEqual(self.lib.grouped()["count"], 1)

    def test_a_card_that_stays_read_only_changes_nothing(self) -> None:
        window = mock.Mock()
        window.open.return_value = (False, "microSD is read-only")
        self.lib._window_fn = lambda: window
        a = os.path.join(self.root, "Music/Band/LP/01 Intro.m4a")
        with mock.patch.dict(os.environ, {"Y2_DLP_ALLOW_ANY_OUTPUT_DIR": "0"}):
            with self.assertRaisesRegex(PermissionError, "read-only"):
                self.lib.delete([a])
        self.assertTrue(os.path.exists(a))
        window.close.assert_not_called()

    def test_tags_are_written_inside_the_write_window(self) -> None:
        window = mock.Mock()
        window.open.return_value = (True, "")
        self.lib._window_fn = lambda: window
        path = os.path.join(self.root, "Music/The Others/single.m4a")
        with mock.patch("y2_dlp.retag._kind", return_value="mp4"):
            song = self.lib.write_tags(path, {"title": "Together", "album": "Pair", "year": "2004",
                                              "track_no": "3/9", "genre": ""})
        window.open.assert_called_once()
        window.close.assert_called_once()
        tags = self.audio[path].tags
        self.assertEqual(tags["\xa9nam"], ["Together"])
        self.assertEqual(tags["trkn"], [(3, 9)])
        self.assertNotIn("\xa9gen", tags)
        self.assertEqual(self.audio[path].saved, 1)
        self.assertEqual((song.title, song.album, song.track_no), ("Together", "Pair", 3))
        with self.assertRaisesRegex(ValueError, "Year"):
            self.lib.write_tags(path, {"year": "soon"})
        with self.assertRaisesRegex(ValueError, "JPEG"):
            self.lib.write_tags(path, {}, art=b"GIF89a")

    def test_an_unreadable_file_still_lists_by_its_name(self) -> None:
        def broken(path: str) -> Any:
            raise OSError("bad file")

        song = read_song(os.path.join(self.root, "Music/The Others/single.m4a"), broken)
        self.assertEqual((song.title, song.artist), ("single", "The Others"))
        # "Artist - Title" names an untagged file; a plain "Music" folder is no artist.
        song = read_song(os.path.join(self.root, "Music/nin - downward.mp3"), broken)
        self.assertEqual((song.artist, song.title), ("nin", "downward"))
        song = read_song(os.path.join(self.root, "Music/downward.mp3"), broken)
        self.assertEqual((song.artist, song.title), ("Unknown Artist", "downward"))

    def test_downloads_are_music_though_y2_dlps_own_folder_is_not(self) -> None:
        # y2-dlp downloads into Music/y2-dlp; only the card's top-level y2-dlp is its state.
        download = os.path.join(self.root, "Music/y2-dlp/Song [abc].m4a")
        os.makedirs(os.path.dirname(download))
        Path(download).write_bytes(b"audio")
        found = audio_paths([self.root])
        self.assertIn(download, found)
        self.assertNotIn(os.path.join(self.root, "y2-dlp/archive.m4a"), found)


@unittest.skipUnless(HAVE_MUTAGEN, "mutagen not installed")
class RealTagTests(unittest.TestCase):
    def test_tags_round_trip_through_a_real_mp3(self) -> None:
        from mutagen.id3 import ID3

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = os.path.join(tmp.name, "a.mp3")
        # One silent MPEG-1 Layer III frame is enough for mutagen.
        frame = b"\xff\xfb\x90\x64" + b"\x00" * 413
        Path(path).write_bytes(frame * 4)
        ID3().save(path)
        with mock.patch.dict(os.environ, {"Y2_DLP_ALLOW_ANY_OUTPUT_DIR": "1", "Y2_DLP_SDCARD_ROOT": tmp.name}):
            lib = Library([tmp.name])
            lib.write_tags(path, {"title": "T", "artist": "A", "album": "B", "track_no": "2/5", "year": "2001"},
                           art=b"\xff\xd8\xff\xe0jpeg")
            song = lib.song(path)
        self.assertEqual((song.title, song.artist, song.album, song.track_no, song.track_count, song.year),
                         ("T", "A", "B", 2, 5, "2001"))
        self.assertTrue(song.has_art)
        self.assertEqual(lib.art(path), (b"\xff\xd8\xff\xe0jpeg", "image/jpeg"))


class ImportAndLookupTests(unittest.TestCase):
    def test_a_playlist_lists_its_songs_marking_those_downloaded(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        cfg = Config(archive_path=os.path.join(tmp.name, "archive.txt"), yt_dlp_bin="yt-dlp")
        Path(cfg.archive_path).write_text("youtube bbb\n")
        lines = "\n".join(json.dumps({"id": i, "title": f"Song {i}", "channel": "Band", "duration": 200,
                                      "url": f"https://www.youtube.com/watch?v={i}"}) for i in ("aaa", "bbb"))
        seen: list[list[str]] = []

        def run(cmd, **kw):
            seen.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, stdout=lines, stderr="")

        entries = companion.expand(cfg, "https://www.youtube.com/playlist?list=PL1", run=run)
        self.assertEqual([(e["title"], e["downloaded"]) for e in entries], [("Song aaa", False), ("Song bbb", True)])
        self.assertIn("--flat-playlist", seen[0])
        self.assertNotIn("--no-playlist", seen[0])
        with self.assertRaises(ValueError):
            companion.expand(cfg, "file:///etc/passwd", run=run)
        fail = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, stdout="", stderr="ERROR: private playlist")
        with self.assertRaisesRegex(RuntimeError, "private playlist"):
            companion.expand(cfg, "https://www.youtube.com/playlist?list=PL2", run=fail)

    def test_find_metadata_offers_itunes_songs(self) -> None:
        lookup = mock.Mock()
        lookup.search.return_value = [
            {"artistName": "Band", "trackName": "Song", "collectionName": "Other", "releaseDate": "2001-01-01",
             "primaryGenreName": "Rock", "trackNumber": 2, "trackCount": 9,
             "artworkUrl100": "https://is1-ssl.mzstatic.com/x/100x100bb.jpg"},
            {"artistName": "Band", "trackName": "Song", "collectionName": "LP", "releaseDate": "1999-01-01"},
            {"artistName": "Band", "trackName": "Song", "collectionName": "LP", "releaseDate": "1999-01-01"},
        ]
        found = companion.candidates("Band", "Song", album="LP", lookup=lookup)
        lookup.search.assert_called_once_with("Band Song")
        self.assertEqual(len(found), 2, "duplicates folded")
        self.assertEqual(found[0]["album"], "LP", "the song's own album first")
        self.assertEqual(found[1]["track_no"], "2/9")
        self.assertEqual(found[1]["year"], "2001")
        with self.assertRaises(ValueError):
            companion.candidates("", " ", lookup=lookup)

    def test_covers_come_only_from_apples_artwork_servers(self) -> None:
        lookup = mock.Mock()
        lookup.artwork.return_value = b"\xff\xd8x"
        self.assertEqual(companion.fetch_cover("https://is1-ssl.mzstatic.com/a.jpg", lookup), b"\xff\xd8x")
        for url in ("http://is1-ssl.mzstatic.com/a.jpg", "https://evil.example/a.jpg",
                    "https://mzstatic.com.evil.example/a.jpg", "file:///etc/passwd"):
            with self.assertRaises(ValueError, msg=url):
                companion.fetch_cover(url, lookup)


class RouteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        cfg = Config(output_dir=self.tmp.name, archive_path=os.path.join(self.tmp.name, "a.txt"),
                     status_path=os.path.join(self.tmp.name, "status.json"))
        self.manager = mock.Mock(spec=DownloadManager)
        self.manager.cfg = cfg
        self.library = mock.Mock()
        self.reborn = mock.Mock()
        self.reborn.now_playing.return_value = {"title": "Song", "playing": True}
        self.helpers = mock.Mock()
        self.api = Api(self.manager, library=self.library, reborn=self.reborn, helpers=self.helpers,
                       lease_fn=mock.MagicMock)
        self.server = WebServer("127.0.0.1", 0, self.manager, api=self.api)
        self.server.start()
        self.addCleanup(self.server.stop)
        self.base = f"http://127.0.0.1:{self.server.bound_port}"

    def get(self, path: str) -> Any:
        with urllib.request.urlopen(self.base + path, timeout=5) as r:
            return json.loads(r.read())

    def post(self, path: str, body: dict[str, Any]) -> Any:
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.loads(r.read())

    def test_the_page_has_its_three_tabs(self) -> None:
        with urllib.request.urlopen(self.base + "/", timeout=5) as r:
            page = r.read().decode()
        for tab in ('data-tab="download"', 'data-tab="library"', 'data-tab="now"', 'id="editor"'):
            self.assertIn(tab, page)

    def test_now_playing_and_the_transport(self) -> None:
        self.assertEqual(self.get("/api/now"), {"ok": True, "now": {"title": "Song", "playing": True}})
        self.assertTrue(self.post("/api/playback", {"action": "seek", "value": 5000})["ok"])
        self.reborn.playback.assert_called_with("seek", 5000)
        r = self.post("/api/playback", {"action": "stop_everything"})
        self.assertFalse(r["ok"])
        self.reborn.now_playing.side_effect = reborn_ctl.RebornError("The player is not answering")
        self.assertEqual(self.get("/api/now"), {"ok": False, "error": "The player is not answering"})

    def test_play_checks_the_file_is_in_the_library(self) -> None:
        self.assertTrue(self.post("/api/play", {"path": "/media/sd/Music/a.m4a"})["ok"])
        self.library.song.assert_called_with("/media/sd/Music/a.m4a")
        self.reborn.playback.assert_called_with("play_path", "/media/sd/Music/a.m4a")
        self.library.song.side_effect = ValueError("Not a song in the library")
        self.assertEqual(self.post("/api/play", {"path": "/etc/passwd"})["error"], "Not a song in the library")

    def test_library_listing_search_and_rescan(self) -> None:
        self.library.grouped.return_value = {"artists": [], "count": 0, "space": {}}
        self.assertEqual(self.get("/api/library?q=band&refresh=1")["count"], 0)
        self.library.grouped.assert_called_with("band")
        self.library.invalidate.assert_called()
        self.assertTrue(self.post("/api/rescan", {})["ok"])
        self.reborn.scan.assert_called_once()

    def test_delete_then_rescan_even_when_the_player_is_away(self) -> None:
        self.library.delete.return_value = 2
        self.reborn.scan.side_effect = reborn_ctl.RebornError("away")
        self.assertEqual(self.post("/api/delete", {"paths": ["/a.m4a", "/b.m4a"]}), {"ok": True, "deleted": 2})
        self.assertFalse(self.post("/api/delete", {"paths": "everything"})["ok"])
        self.assertFalse(self.post("/api/delete", {"paths": []})["ok"])

    def test_tag_editor_routes(self) -> None:
        song = mock.Mock()
        song.public.return_value = {"title": "T"}
        self.library.song.return_value = song
        self.library.write_tags.return_value = song
        self.assertEqual(self.get("/api/tags?path=%2Fa.m4a")["tags"], {"title": "T"})
        self.library.song.assert_called_with("/a.m4a")
        r = self.post("/api/tags", {"path": "/a.m4a", "title": "New", "art_base64": "/9j/AA=="})
        self.assertTrue(r["ok"])
        args = self.library.write_tags.call_args[0]
        self.assertEqual((args[0], args[1], args[2]), ("/a.m4a", {"title": "New"}, b"\xff\xd8\xff\x00"))
        self.helpers.fetch_cover.return_value = b"\xff\xd8c"
        self.post("/api/tags", {"path": "/a.m4a", "art_url": "https://is1.mzstatic.com/c.jpg"})
        self.assertEqual(self.library.write_tags.call_args[0][2], b"\xff\xd8c")
        self.assertFalse(self.post("/api/tags", {"path": "/a.m4a", "art_base64": "not base64!"})["ok"])
        self.helpers.candidates.return_value = [{"title": "T"}]
        self.assertEqual(self.post("/api/lookup", {"artist": "A", "title": "T"})["candidates"], [{"title": "T"}])

    def test_import_reads_a_playlist_and_queues_the_ticked_songs(self) -> None:
        self.helpers.expand.return_value = [{"title": "S", "downloaded": False}]
        self.assertEqual(self.post("/api/expand", {"url": "https://x/p"})["entries"][0]["title"], "S")
        r = self.post("/api/enqueue_many", {"items": [{"url": "https://x/1", "title": "One"}, {"title": "no url"},
                                                      {"url": "https://x/2"}]})
        self.assertEqual(r, {"ok": True, "added": 2})
        self.manager.enqueue.assert_any_call("https://x/1", "One", "", mode="audio")
        self.post("/api/enqueue_many", {"items": [{"url": "https://x/3"}], "mode": "video"})
        self.manager.enqueue.assert_any_call("https://x/3", "", "", mode="video")

    def test_covers_are_served_as_pictures(self) -> None:
        self.library.art.return_value = (b"\xff\xd8pic", "image/jpeg")
        with urllib.request.urlopen(self.base + "/api/art?path=%2Fa.m4a", timeout=5) as r:
            self.assertEqual((r.read(), r.headers["Content-Type"]), (b"\xff\xd8pic", "image/jpeg"))
        self.library.art.return_value = None
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(self.base + "/api/art?path=%2Fb.m4a", timeout=5)
        self.assertEqual(e.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
