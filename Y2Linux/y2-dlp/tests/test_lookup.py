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


def album(artist, name, date="1996-10-15T07:00:00Z", track="Twist", **kw):
    """A song search result from the album `name` (album uploads search songs)."""
    return song(artist, track, name, 49.0, date, primaryGenreName="Metal", trackCount=14, **kw)


PEACHY = [
    album("Korn", "Greatest Hits, Vol. 1", "2004-10-05T07:00:00Z", track="Twisted Transistor"),
    album("Korn", "Life Is Peachy (Deluxe Edition)"),
    album("Korn", "Life Is Peachy"),
    album("Korn", "Life Is Peachy", track="Chi"),
    album("Korn Tribute Band", "Life Is Peachy", "1990-01-01T08:00:00Z"),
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

    def test_official_music_video_may_differ_from_the_album_take(self) -> None:
        # Real lengths from iTunes and YouTube: intros, outros and video edits.
        aha = [
            # iTunes dates a best-of's track by its first release: 1984, earlier than the album.
            song("a-ha", "Take On Me", "The Singles 1984-2004 (Remastered)", 224.9, "1984-01-01T08:00:00Z"),
            song("a-ha", "Take On Me", "Hunting High and Low", 228.5, "1985-06-01T07:00:00Z"),
        ]
        found, why = self.find("a-ha - Take On Me (Official Video) [4K]", duration=244.0, results=aha)
        self.assertEqual((found.album, why), ("Hunting High and Low", ""))
        toto = [
            song("Toto", "Africa", "Greatest Hits: 40 Trips Around the Sun", 295.1, "2018-02-09T08:00:00Z"),
            song("Toto", "Africa", "Toto IV", 295.3, "1982-04-08T08:00:00Z"),
        ]
        found, _ = self.find("Toto - Africa (Official HD Video)", duration=271.4, results=toto)
        self.assertEqual(found.album, "Toto IV")  # still the original album
        gnr = [song("Guns N' Roses", "Sweet Child O' Mine", "Appetite for Destruction", 356.1)]
        found, _ = self.find("Guns N' Roses - Sweet Child O' Mine (Official Music Video)", duration=303.0, results=gnr)
        self.assertEqual(found.album, "Appetite for Destruction")

    def test_best_of_named_after_the_band_loses_to_the_studio_album(self) -> None:
        # Real iTunes data: both date the song 1991-09-24; only the length told them apart.
        results = [
            song("Nirvana", "Come As You Are", "Nirvana", 219.1, "1991-09-24T12:00:00Z", trackNumber=6, trackCount=14),
            song("Nirvana", "Come As You Are", "Nevermind", 219.0, "1991-09-24T12:00:00Z", trackNumber=3, trackCount=13),
        ]
        found, _ = self.find("Nirvana - Come As You Are (Official Music Video)", duration=224.2, results=results)
        self.assertEqual((found.album, found.track_no), ("Nevermind", 3))
        # A self-titled debut with nothing else that year still wins.
        debut = [
            song("Korn", "Blind", "Korn", 259.0, "1994-10-11T07:00:00Z"),
            song("Korn", "Blind", "Live & Rare", 260.0, "2006-05-02T07:00:00Z"),
        ]
        self.assertEqual(self.find("Korn - Blind", duration=259.0, results=debut)[0].album, "Korn")

    def test_wider_window_is_only_for_official_videos(self) -> None:
        aha = [song("a-ha", "Take On Me", "Hunting High and Low", 228.5)]
        for title in ("a-ha - Take On Me", "a-ha - Take On Me (Official Audio)",
                      "a-ha - Take On Me (Official Lyric Video)", "a-ha - Take On Me (Visualizer)"):
            with self.subTest(title=title):
                self.assertIsNone(self.find(title, duration=244.0, results=aha)[0])

    def test_wider_window_has_a_limit(self) -> None:
        aha = [song("a-ha", "Take On Me", "Hunting High and Low", 228.5)]
        self.assertIsNotNone(self.find("a-ha - Take On Me (Official Video)", duration=228.5 * 1.19, results=aha)[0])
        self.assertIsNone(self.find("a-ha - Take On Me (Official Video)", duration=228.5 * 1.21, results=aha)[0])
        self.assertIsNone(self.find("a-ha - Take On Me (Official Video)", duration=228.5 * 0.79, results=aha)[0])

    def test_wider_window_skips_live_albums(self) -> None:
        live = [
            song("a-ha", "Take On Me", "MTV Unplugged - Summer Solstice", 253.9),
            song("Toto", "Africa", "Live in Amsterdam", 330.0),
        ]
        self.assertIsNone(self.find("a-ha - Take On Me (Official Video)", duration=244.0, results=live)[0])
        self.assertIsNone(self.find("Toto - Africa (Official Video)", duration=300.0, results=live)[0])
        # Within the ordinary 5 s it is the same recording, live album or not.
        self.assertIsNotNone(self.find("a-ha - Take On Me (Official Video)", duration=252.0, results=live)[0])

    def test_is_music_video(self) -> None:
        for title in ("X - Y (Official Video)", "X - Y (Official Music Video)", "X - Y [Official HD Video]",
                      "X - Y (Official 4K Video)", "X - Y | Music Video", "X - Y (Videoclip)",
                      "X - Y (Video Oficial)", "X - Y (Clip Officiel)"):
            self.assertTrue(L.is_music_video(title), title)
        for title in ("X - Y (Official Audio)", "X - Y (Official Lyric Video)", "X - Y (Visualizer)",
                      "X - Y", "Video Killed the Radio Star"):
            self.assertFalse(L.is_music_video(title), title)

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

    def test_full_album_upload_is_looked_up_as_an_album(self) -> None:
        fetch = FakeFetch(PEACHY)
        found, why = lookup(fetch).find("Korn - Life Is Peachy (Full Album) HQ", "Rock Mountain", 2700)
        self.assertEqual(why, "")
        self.assertIn("term=Korn+Life+Is+Peachy&", fetch.urls[0])
        # The original album: not the compilation, the deluxe edition or the tribute band.
        self.assertEqual((found.artist, found.track, found.album, found.album_artist), ("Korn",) + ("Life Is Peachy",) * 2 + ("Korn",))
        self.assertEqual((found.year, found.genre, found.track_no, found.disc_no), ("1996", "Metal", 0, 0))
        self.assertTrue(found.whole_album)
        self.assertTrue(found.artwork_url.endswith("/600x600bb.jpg"))
        # No length is needed for an album.
        self.assertIsNotNone(lookup(FakeFetch(PEACHY)).find("Korn - Life Is Peachy (Full Album)", "x", None)[0])

    def test_album_names_ignore_edition_notes(self) -> None:
        cases = [
            ("Megadeth - Rust in Peace (1990 Full Album) Remastered & Extended",
             [album("Megadeth", "Rust In Peace (Live)"), album("Megadeth", "Rust In Peace (2004 Remix / Remaster)", "1990-09-24T07:00:00Z")],
             "Rust In Peace", "Megadeth Rust in Peace"),
            ("Megadeth - Peace Sells… but Who’s Buying? (Original Mix) [Full Album]",
             [album("Megadeth", "Peace Sells... But Who's Buying? (25th Anniversary)", "2011-10-18T07:00:00Z"),
              album("Megadeth", "Peace Sells... But Who's Buying?", "1986-09-19T07:00:00Z")],
             "Peace Sells... But Who's Buying?", "Megadeth Peace Sells but Who's Buying"),
            ("Lamb of God - As The Palaces Burn - Full Album (Remastered)",
             [album("Lamb of God", 'Music from the Film "As the Palaces Burn"', "2004-01-01T08:00:00Z"),
              album("Lamb of God", "As The Palaces Burn (10th Anniversary Deluxe Edition)", "2003-05-06T07:00:00Z")],
             "As The Palaces Burn", "Lamb of God As The Palaces Burn"),
        ]
        for title, results, name, term in cases:
            with self.subTest(title=title):
                self.assertEqual(L.make_album_query(title).term, term)
                found, why = lookup(FakeFetch(results)).find(title, "x", 2700)
                self.assertEqual((found.album if found else None, why), (name, ""))

    def test_album_must_be_the_same_artist_and_album(self) -> None:
        others = [album("Korn Tribute Band", "Life Is Peachy"), album("Korn", "Life Is Peachy Live"),
                  album("Korn", "Life Is Peachy - Single"), album("Korn", "Life Is Peachy - EP")]
        found, why = lookup(FakeFetch(others)).find("Korn - Life Is Peachy (Full Album)", "x", 2700)
        self.assertEqual((found, why), (None, "the album is not among 4 results"))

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

    def test_full_album_file_gets_album_tags_once(self) -> None:
        import mutagen as mg

        self.fetch = FakeFetch(PEACHY)
        title = "Korn - Life Is Peachy (Full Album) HQ"
        path = self._make(f"Rock Mountain/{title}.m4a", "Rock Mountain", title)  # before 0.2.2
        code, text = self._run(apply=False)
        self.assertEqual(code, 0, text)
        self.assertIn("before 0.2.2: channel as artist; matched on iTunes", text)
        self.assertIn("album:  '' -> 'Life Is Peachy'", text)
        self.assertIn("year:   1996", text)
        self.assertNotIn("track:", text)

        code, text = self._run(apply=True)
        self.assertEqual(code, 0, text)
        a = mg.File(str(path))
        self.assertEqual((a["\xa9ART"], a["\xa9nam"], a["\xa9alb"], a["aART"], a["\xa9day"], a["\xa9gen"]),
                         (["Korn"], ["Life Is Peachy"], ["Life Is Peachy"], ["Korn"], ["1996"], ["Metal"]))
        self.assertNotIn("trkn", a)
        self.assertEqual(bytes(a["covr"][0]), JPEG)

        # Its tags read as the match now: later runs leave it alone.
        before = path.read_bytes()
        code, text = self._run(apply=True)
        self.assertIn("already matched on iTunes", text)
        self.assertIn("0 to retag", text)
        self.assertEqual(path.read_bytes(), before)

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
