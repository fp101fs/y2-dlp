"""Tests for the iTunes lookup (y2_dlp/lookup.py) and `y2-dlp retag --online`.

No network: searches answer from canned iTunes results shaped like the real
API's (fields as Apple returns them, December 2026).
"""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from y2_dlp import lookup as L
from y2_dlp.lookup import Cache, Lookup, LookupFailed, RateLimited, make_query

try:
    import mutagen  # noqa: F401

    HAVE_MUTAGEN = True
except ImportError:
    HAVE_MUTAGEN = False

FFMPEG = shutil.which("ffmpeg")
URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
ART = "https://is1-ssl.mzstatic.com/image/thumb/Music/ab/cd/ef/62.jpg/100x100bb.jpg"
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 64


def song(artist, track, album, secs, date="1987-11-12T08:00:00Z", **kw):
    r = {
        "wrapperType": "track",
        "kind": "song",
        "artistName": artist,
        "trackName": track,
        "collectionName": album,
        "trackTimeMillis": int(secs * 1000),
        "releaseDate": date,
        "primaryGenreName": "Pop",
        "trackNumber": 1,
        "trackCount": 10,
        "discNumber": 1,
        "discCount": 1,
        "artworkUrl100": ART,
        "trackId": 1,
    }
    r.update(kw)
    return r


RICK = [
    song("Rick Astley", "Never Gonna Give You Up", "The Best of Me", 213.4, "2019-10-25T07:00:00Z"),
    song("Rick Astley", "Never Gonna Give You Up", "Never Gonna Give You Up - Single", 213.0, "1987-07-27T07:00:00Z"),
    song("Rick Astley", "Never Gonna Give You Up", "Whenever You Need Somebody (2022 Remaster)", 213.2),
    song("Rick Astley", "Never Gonna Give You Up (Cake Mix)", "Whenever You Need Somebody", 349.0),
    song("Karaoke Hits", "Never Gonna Give You Up", "Karaoke Party", 212.0),
    song("Various", "Never Gonna Give You Up", "80s Hits", 213.0, collectionArtistName="Various Artists"),
]


class FakeFetch:
    def __init__(self, results=None, error=None, art=JPEG):
        self.results = results if results is not None else RICK
        self.error = error
        self.art = art
        self.urls = []

    def __call__(self, url: str) -> bytes:
        self.urls.append(url)
        if self.error:
            raise self.error
        if "mzstatic" in url:
            return self.art
        return json.dumps({"resultCount": len(self.results), "results": self.results}).encode()


def lookup(fetch=None, **kw) -> Lookup:
    return Lookup(cache=Cache(None), fetch=fetch or FakeFetch(), sleep=lambda s: None, **kw)


class MatchTests(unittest.TestCase):
    def find(self, title, channel="Some Channel", duration=213.0, results=None):
        return lookup(FakeFetch(results)).find(title, channel, duration)

    def test_artist_song_title_matches_the_original_album(self) -> None:
        found, why = self.find("Rick Astley - Never Gonna Give You Up (Official Music Video)")
        self.assertEqual(why, "")
        self.assertEqual((found.artist, found.track), ("Rick Astley", "Never Gonna Give You Up"))
        # Not the single, not the compilation; "(2022 Remaster)" dropped.
        self.assertEqual(found.album, "Whenever You Need Somebody")
        self.assertEqual((found.year, found.genre, found.track_no, found.track_count), ("1987", "Pop", 1, 10))
        self.assertEqual(found.album_artist, "Rick Astley")
        self.assertTrue(found.artwork_url.endswith("/600x600bb.jpg"))

    def test_shortened_artist_is_completed(self) -> None:
        found, _ = self.find("Rick - Never gonna give you up")
        self.assertEqual(found.artist, "Rick Astley")

    def test_length_must_agree(self) -> None:
        found, why = self.find("Rick Astley - Never Gonna Give You Up", duration=240.0)
        self.assertIsNone(found)
        self.assertIn("none of 6 results matched", why)
        self.assertIsNotNone(self.find("Rick Astley - Never Gonna Give You Up", duration=217.5)[0])

    def test_unknown_length_never_matches(self) -> None:
        self.assertEqual(self.find("Rick Astley - Never Gonna Give You Up", duration=None), (None, "length unknown"))

    def test_other_artist_does_not_match(self) -> None:
        self.assertIsNone(self.find("Rick Ross - Never Gonna Give You Up")[0])

    def test_live_or_remix_is_a_different_recording(self) -> None:
        self.assertIsNone(self.find("Rick Astley - Never Gonna Give You Up (Live)")[0])
        results = [song("Nirvana", "Smells Like Teen Spirit", "Nevermind", 301.0)]
        self.assertIsNone(self.find("Nirvana - Smells Like Teen Spirit (Live at Reading)", duration=301, results=results)[0])

    def test_version_notes_are_ignored_when_comparing(self) -> None:
        results = [song("The Beatles", "Come Together (Remastered 2009)", "Abbey Road (Remastered)", 259.9)]
        found, _ = self.find("The Beatles - Come Together", duration=259, results=results)
        self.assertEqual((found.track, found.album), ("Come Together", "Abbey Road"))
        results = [song("Daft Punk, Pharrell Williams & Nile Rodgers", "Get Lucky (feat. Pharrell Williams)", "RAM", 369.6)]
        found, _ = self.find("Daft Punk - Get Lucky ft. Pharrell", duration=369, results=results)
        self.assertEqual(found.artist, "Daft Punk, Pharrell Williams & Nile Rodgers")

    def test_title_without_dash_needs_the_channel_to_be_the_artist(self) -> None:
        for channel in ("RickAstleyVEVO", "Rick Astley - Topic", "Rick Astley"):
            self.assertIsNotNone(self.find("Never Gonna Give You Up", channel)[0], channel)
        self.assertIsNone(self.find("Never Gonna Give You Up", "My Covers")[0])

    def test_title_without_dash_can_name_artist_and_song(self) -> None:
        self.assertIsNotNone(self.find("Rick Astley Never Gonna Give You Up [HD]", "uploader123")[0])
        self.assertIsNotNone(self.find("Never Gonna Give You Up by Rick Astley", "uploader123")[0])

    def test_full_album_uploads_are_not_looked_up(self) -> None:
        fetch = FakeFetch()
        found, why = lookup(fetch).find("Korn - Life Is Peachy (Full Album) HQ", "Rock Mountain", 2700)
        self.assertEqual((found, why, fetch.urls), (None, "full album upload", []))

    def test_only_compilation_is_still_used(self) -> None:
        results = [song("Rick Astley", "Never Gonna Give You Up", "Greatest Hits", 213.0)]
        self.assertEqual(self.find("Rick Astley - Never Gonna Give You Up", results=results)[0].album, "Greatest Hits")

    def test_query_terms(self) -> None:
        self.assertEqual(make_query("TOOL - Schism (Official Video)", "TOOL").term, "TOOL Schism")
        self.assertEqual(make_query("Me at the zoo [HD]", "jawed").term, "Me at the zoo")


class SearchTests(unittest.TestCase):
    def test_request_and_cache(self) -> None:
        fetch = FakeFetch()
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "sub" / "cache.json")
            first = Lookup(cache=Cache(path), fetch=fetch, sleep=lambda s: None)
            first.find("Rick Astley - Never Gonna Give You Up", "", 213)
            self.assertIn("term=Rick+Astley+Never+Gonna+Give+You+Up", fetch.urls[0])
            self.assertIn("entity=song", fetch.urls[0])
            again = Lookup(cache=Cache(path), fetch=fetch, sleep=lambda s: None)
            self.assertIsNotNone(again.find("Rick Astley - Never Gonna Give You Up", "", 213)[0])
            self.assertEqual((len(fetch.urls), again.searches), (1, 0))
            stale = Lookup(cache=Cache(path, clock=lambda: 9e12), fetch=fetch, sleep=lambda s: None)
            stale.find("Rick Astley - Never Gonna Give You Up", "", 213)
            self.assertEqual(len(fetch.urls), 2)

    def test_searches_are_spaced_out(self) -> None:
        now = [100.0]
        slept = []

        def sleep(s):
            slept.append(round(s, 2))
            now[0] += s

        lk = Lookup(cache=Cache(None), fetch=FakeFetch(), sleep=sleep, clock=lambda: now[0])
        lk.search("a")
        now[0] += 1.0
        lk.search("b")
        lk.search("a")  # cached: no wait
        self.assertEqual(slept, [round(L.MIN_INTERVAL - 1.0, 2)])

    def test_network_errors_raise_lookup_failed(self) -> None:
        with self.assertRaises(RateLimited):
            lookup(FakeFetch(error=RateLimited("HTTP 429"))).search("x")
        with self.assertRaises(LookupFailed):
            lookup(FakeFetch(error=LookupFailed("timed out"))).search("x")

    def test_artwork_must_be_jpeg(self) -> None:
        self.assertEqual(lookup().artwork(ART), JPEG)
        with self.assertRaises(LookupFailed):
            lookup(FakeFetch(art=b"<html>")).artwork(ART)


class DownloadFieldsTests(unittest.TestCase):
    INFO = {
        "title": "Rick - Never gonna give you up",
        "uploader": "fan",
        "duration": 213,
        "thumbnails": [{"id": "0", "url": "https://i.ytimg.com/vi/x/maxresdefault.webp"}],
    }

    def test_match_sets_tags_folder_and_cover(self) -> None:
        fields, message = L.online_metadata(dict(self.INFO), lookup())
        self.assertIn("Matched on iTunes: Rick Astley - Never Gonna Give You Up", message)
        self.assertEqual(fields["y2_folder"], "Rick Astley")
        self.assertEqual(fields["album"], "Whenever You Need Somebody")
        self.assertEqual((fields["meta_date"], fields["meta_track"], fields["meta_disc"]), ("1987", "1/10", "1/1"))
        self.assertEqual(fields["genre"], "Pop")
        # The cover is last (yt-dlp tries it first), the video frame stays as fallback.
        self.assertEqual([t["id"] for t in fields["thumbnails"]], ["0", "itunes"])

    def test_no_match_or_error_changes_nothing(self) -> None:
        fields, message = L.online_metadata(dict(self.INFO, duration=400), lookup())
        self.assertEqual(fields, {})
        self.assertIn("no iTunes match", message)
        fields, message = L.online_metadata(dict(self.INFO), lookup(FakeFetch(error=LookupFailed("offline"))))
        self.assertEqual(fields, {})
        self.assertIn("iTunes lookup failed (offline)", message)

    def test_youtube_music_tracks_are_not_looked_up(self) -> None:
        fetch = FakeFetch()
        info = dict(self.INFO, artist="Rick Astley", track="Never Gonna Give You Up")
        self.assertEqual(L.online_metadata(info, lookup(fetch)), ({}, ""))
        self.assertEqual(fetch.urls, [])

    def test_plugin_applies_title_rules_then_lookup(self) -> None:
        import types

        pp_mod = types.ModuleType("yt_dlp.postprocessor.common")

        class PostProcessor:
            def __init__(self, *a, **k):
                self.messages = []

            def to_screen(self, msg):
                self.messages.append(msg)

        pp_mod.PostProcessor = PostProcessor
        stubs = {"yt_dlp": types.ModuleType("yt_dlp"),
                 "yt_dlp.postprocessor": types.ModuleType("yt_dlp.postprocessor"),
                 "yt_dlp.postprocessor.common": pp_mod}
        plugin = Path(__file__).resolve().parents[1] / "yt_dlp_plugins" / "postprocessor" / "y2meta.py"
        with mock.patch.dict(sys.modules, stubs):
            ns: dict = {}
            exec(compile(plugin.read_text(), str(plugin), "exec"), ns)
        pp = ns["Y2MetaPP"]()
        with mock.patch.object(L, "Lookup", lambda: lookup()), mock.patch.dict("os.environ", {L.ONLINE_ENV: "1"}):
            _, info = pp.run(dict(self.INFO))
        self.assertEqual((info["artist"], info["track"], info["y2_folder"]),
                         ("Rick Astley", "Never Gonna Give You Up", "Rick Astley"))
        with mock.patch.dict("os.environ", {L.ONLINE_ENV: "0"}):
            _, info = pp.run(dict(self.INFO))
        self.assertEqual((info["artist"], info["track"], info.get("album")), ("Rick", "Never gonna give you up", None))


class ConfigTests(unittest.TestCase):
    def test_online_tags_setting_round_trips_and_reaches_yt_dlp(self) -> None:
        from y2_dlp.config import Config
        from y2_dlp.runner import _yt_dlp_env

        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "config.json")
            cfg = Config(config_path=path)
            self.assertTrue(cfg.online_tags)
            self.assertEqual(_yt_dlp_env(cfg)[L.ONLINE_ENV], "1")
            cfg.online_tags = False
            cfg.save()
            loaded = Config.load(path)
            self.assertFalse(loaded.online_tags)
            self.assertFalse(loaded.to_public_dict()["online_tags"])
            self.assertEqual(_yt_dlp_env(loaded)[L.ONLINE_ENV], "0")


@unittest.skipUnless(HAVE_MUTAGEN and FFMPEG, "needs mutagen and ffmpeg")
class RetagOnlineTests(unittest.TestCase):
    """`y2-dlp retag --online` on real files (0.2 s long, so results are too)."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "Music" / "y2-dlp"
        self.fetch = FakeFetch([song("Rick Astley", "Never Gonna Give You Up", "Whenever You Need Somebody", 0.2)])

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _make(self, rel: str, artist: str, title: str, album: str = "") -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        codec = {".m4a": ["-c:a", "aac"], ".opus": ["-c:a", "libopus"], ".mp3": ["-c:a", "libmp3lame"]}[path.suffix]
        meta = ["-metadata", f"artist={artist}", "-metadata", f"title={title}", "-metadata", f"comment={URL}"]
        if path.suffix == ".opus":
            meta += ["-metadata", f"purl={URL}"]
        if album:
            meta += ["-metadata", f"album={album}"]
        subprocess.run(
            [FFMPEG, "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", "0.2",
             *codec, *meta, str(path)],
            check=True,
        )
        return path

    def _run(self, apply: bool) -> tuple[int, str]:
        from y2_dlp import retag

        out = io.StringIO()
        with mock.patch.object(retag, "Lookup", lambda: lookup(self.fetch)), \
                mock.patch.dict("os.environ", {"Y2_DLP_ALLOW_ANY_OUTPUT_DIR": "1"}):
            code = retag.run(str(self.root), apply, out, online=True)
        return code, out.getvalue()

    def test_matched_files_get_full_tags_and_cover_in_every_format(self) -> None:
        import mutagen as mg

        title = "Rick - Never gonna give you up"
        m4a = self._make(f"fan/{title}.m4a", "fan", title)  # before 0.2.2: channel as artist
        opus = self._make(f"Rick/{title}.opus", "Rick", "Never gonna give you up")  # 0.2.3, done offline
        mp3 = self._make("RickAstleyVEVO/Never Gonna Give You Up.mp3", "RickAstleyVEVO", "Never Gonna Give You Up")
        other = self._make("jawed/Me at the zoo.m4a", "Me at the zoo", "Me at the zoo")  # 0.2.2, done
        mp3_before = mp3.read_bytes()

        code, text = self._run(apply=False)
        self.assertEqual(code, 0, text)
        self.assertIn("3 to retag (3 matched on iTunes), 1 already done", text)
        self.assertIn("artist: 'fan' -> 'Rick Astley'", text)
        self.assertIn("year:   1987", text)
        self.assertIn("cover:  square album art", text)
        self.assertIn("no iTunes match: none of 1 results matched", text)
        self.assertEqual(mp3.read_bytes(), mp3_before)

        code, text = self._run(apply=True)
        self.assertEqual(code, 0, text)
        self.assertIn("Retagged 3 of 3 files.", text)

        a = mg.File(str(m4a))
        self.assertEqual((a["\xa9ART"], a["\xa9nam"], a["\xa9alb"], a["aART"]),
                         (["Rick Astley"], ["Never Gonna Give You Up"], ["Whenever You Need Somebody"], ["Rick Astley"]))
        self.assertEqual((a["\xa9day"], a["\xa9gen"], a["trkn"], a["disk"]), (["1987"], ["Pop"], [(1, 10)], [(1, 1)]))
        self.assertEqual(bytes(a["covr"][0]), JPEG)
        self.assertEqual(a["\xa9cmt"], [URL])
        o = mg.File(str(opus))
        self.assertEqual((o["artist"], o["album"], o["date"], o["tracknumber"]),
                         (["Rick Astley"], ["Whenever You Need Somebody"], ["1987"], ["1"]))
        self.assertIn("metadata_block_picture", o)
        m = mg.File(str(mp3))
        self.assertEqual((m["TPE1"].text, m["TALB"].text, m["TRCK"].text), (["Rick Astley"], ["Whenever You Need Somebody"], ["1/10"]))
        self.assertEqual(m.tags.getall("APIC")[0].data, JPEG)
        self.assertEqual(mg.File(str(other))["\xa9ART"], ["Me at the zoo"])

        # Matched files have an album now: later runs leave them alone.
        code, text = self._run(apply=False)
        self.assertIn("0 to retag (0 matched on iTunes), 1 already done, 3 kept", text)

    def test_cover_download_failure_leaves_the_file(self) -> None:
        title = "Rick - Never gonna give you up"
        path = self._make(f"fan/{title}.m4a", "fan", title)
        before = path.read_bytes()
        self.fetch.art = b"<html>not found</html>"
        code, text = self._run(apply=True)
        self.assertEqual(code, 1)
        self.assertIn("cover art download failed", text)
        self.assertEqual(path.read_bytes(), before)

    def test_rate_limit_waits_then_stops(self) -> None:
        from y2_dlp.retag import Online

        waits = []
        online = Online(lookup(FakeFetch(error=RateLimited("HTTP 429"))), sleep=waits.append)
        found, why = online.find("Rick - Never gonna give you up", "fan", 213)
        self.assertIsNone(found)
        self.assertIn("rate limit", why)
        self.assertEqual(waits, [Online.RATE_LIMIT_WAIT])
        self.assertEqual(online.find("Rick - Never gonna give you up", "fan", 213)[1], why)


if __name__ == "__main__":
    unittest.main()
