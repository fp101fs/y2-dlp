"""Tests for `y2-dlp retag` (y2_dlp/retag.py)."""

from __future__ import annotations

import io
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from y2_dlp.metadata import Split
from y2_dlp.retag import DONE, KEEP, RETAG, SKIP, Tags, as_folder_name, classify, video_title

try:
    import mutagen  # noqa: F401

    HAVE_MUTAGEN = True
except ImportError:
    HAVE_MUTAGEN = False

FFMPEG = shutil.which("ffmpeg")
URL = "https://www.youtube.com/watch?v=X7v2LBrAixc"
TITLE = "Korn - Life Is Peachy (Full Album) HQ"


STEM = TITLE  # the file name is the video title


def upload(**kw) -> Tags:
    base = dict(artists=["Rock Mountain"], title=TITLE, url=URL, description="Tracklist:\n0:00 Twist")
    base.update(kw)
    return Tags(**base)


def act(tags, folder="Rock Mountain", stem=STEM) -> str:
    return classify(tags, folder, stem)[0]


class ClassifyTests(unittest.TestCase):
    def test_pre_022_upload_is_split(self) -> None:
        action, _, want = classify(upload(), "Rock Mountain", STEM)
        self.assertEqual(action, RETAG)
        self.assertEqual(want, Split("Korn", "Life Is Peachy", "Life Is Peachy"))

    def test_022_upload_is_split(self) -> None:
        self.assertEqual(act(upload(artists=[TITLE])), RETAG)

    def test_retagged_file_is_done(self) -> None:
        tags = upload(artists=["Korn"], title="Life Is Peachy", album="Life Is Peachy", album_artist="Korn")
        self.assertEqual(act(tags), DONE)

    def test_title_without_dash_is_done_once_artist_is_the_title(self) -> None:
        self.assertEqual(act(upload(artists=["Me at the zoo"], title="Me at the zoo"), "jawed", "Me at the zoo"), DONE)
        action, _, want = classify(upload(artists=["jawed"], title="Me at the zoo"), "jawed", "Me at the zoo")
        self.assertEqual((action, want), (RETAG, Split("Me at the zoo", "Me at the zoo", "")))

    def test_youtube_music_with_album_is_kept(self) -> None:
        tags = upload(artists=["Korn"], title="Twist", album="Life Is Peachy")
        self.assertEqual(act(tags, "Korn", "Twist"), KEEP)
        self.assertEqual(act(upload(album_artist="Korn")), KEEP)

    def test_youtube_music_topic_track_without_album_is_kept(self) -> None:
        tags = upload(artists=["Korn"], title="Twist",
                      description="Provided to YouTube by Epic\n\nTwist · Korn")
        self.assertEqual(act(tags, "Korn", "Twist"), KEEP)

    def test_hand_edited_files_are_kept(self) -> None:
        self.assertEqual(act(upload(artists=["Someone Else"])), KEEP)
        self.assertEqual(act(upload(title="My own title")), KEEP)
        self.assertEqual(act(upload(artists=["A", "B"]), "A"), KEEP)

    def test_non_youtube_files_and_missing_tags_are_skipped(self) -> None:
        self.assertEqual(act(upload(url="")), SKIP)
        self.assertEqual(act(upload(url="https://example.com/x")), SKIP)
        self.assertEqual(act(upload(title="")), SKIP)
        self.assertEqual(act(None), SKIP)
        self.assertEqual(act(upload(), ""), SKIP)

    def test_youtube_url_forms(self) -> None:
        for url in ("https://youtu.be/abc", "https://music.youtube.com/watch?v=abc", "http://m.youtube.com/watch?v=a"):
            self.assertEqual(act(upload(url=url)), RETAG, url)

    def test_file_names_are_matched_as_yt_dlp_writes_them(self) -> None:
        self.assertEqual(as_folder_name('AC/DC: "Live"?'), "AC\u29f8DC\uff1a \uff02Live\uff02\uff1f")
        self.assertEqual(video_title("Korn \u2013 Korn (1994) \uff5c Full CD"), "Korn \u2013 Korn (1994) | Full CD")
        title = "Korn \u2013 Korn (1994) | Full CD Session"
        tags = upload(artists=["AC/DC | Fans"], title=title)
        self.assertEqual(act(tags, "AC\u29f8DC \uff5c Fans", as_folder_name(title)), RETAG)
        # exFAT folder names ignore case: "Tool" lands in an existing "TOOL/".
        self.assertEqual(act(upload(artists=["Tool"]), "TOOL"), RETAG)


@unittest.skipUnless(HAVE_MUTAGEN and FFMPEG, "needs mutagen and ffmpeg")
class RetagFileTests(unittest.TestCase):
    """Real files, tagged the way pre-0.2.2 yt-dlp tagged them."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "Music" / "y2-dlp"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _make(self, rel: str, artist: str, title: str, album: str = "", url: str = URL) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        codec = {".m4a": ["-c:a", "aac"], ".opus": ["-c:a", "libopus"], ".mp3": ["-c:a", "libmp3lame"]}[path.suffix]
        meta = ["-metadata", f"artist={artist}", "-metadata", f"title={title}",
                "-metadata", f"comment={url}", "-metadata", "description=Some upload"]
        if path.suffix == ".opus":
            meta += ["-metadata", f"purl={url}"]
        if album:
            meta += ["-metadata", f"album={album}"]
        subprocess.run(
            [FFMPEG, "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", "0.2",
             *codec, *meta, str(path)],
            check=True,
        )
        return path

    def _add_cover(self, path: Path) -> None:
        from mutagen.mp4 import MP4, MP4Cover

        audio = MP4(str(path))
        audio["covr"] = [MP4Cover(b"\x89PNG\r\n\x1a\n" + b"0" * 64, imageformat=MP4Cover.FORMAT_PNG)]
        audio["\xa9gen"] = ["Music"]
        audio.save()

    def _run(self, apply: bool) -> tuple[int, str]:
        from y2_dlp import retag

        out = io.StringIO()
        code = retag.run(str(self.root), apply, out)
        return code, out.getvalue()

    def test_dry_run_then_apply_then_idempotent(self) -> None:
        import mutagen as mg

        m4a = self._make(f"Rock Mountain/{TITLE}.m4a", "Rock Mountain", TITLE)
        self._add_cover(m4a)
        opus = self._make("Master Tape/Korn - Korn (1994).opus", "Master Tape", "Korn - Korn (1994)")
        mp3 = self._make("jawed/Me at the zoo.mp3", "jawed", "Me at the zoo")
        nirvana_title = "Nirvana - Teen Spirit (Official Music Video)"
        v022 = self._make(f"Nirvana/{nirvana_title}.m4a", nirvana_title, nirvana_title)
        music = self._make("Korn/Twist.m4a", "Korn", "Twist", album="Life Is Peachy")
        done = self._make("Test/TEST VIDEO.m4a", "TEST VIDEO", "TEST VIDEO")
        before = {p: p.read_bytes() for p in (m4a, opus, mp3, v022, music, done)}

        with mock.patch.dict("os.environ", {"Y2_DLP_ALLOW_ANY_OUTPUT_DIR": "1"}):
            code, text = self._run(apply=False)
            self.assertEqual(code, 0)
            self.assertIn("4 to retag, 1 already done, 1 kept", text)
            self.assertIn("artist: 'Rock Mountain' -> 'Korn'", text)
            self.assertIn("album:  '' -> 'Life Is Peachy'", text)
            for p, data in before.items():
                self.assertEqual(p.read_bytes(), data, f"dry run wrote {p}")

            code, text = self._run(apply=True)
            self.assertEqual(code, 0, text)
            self.assertIn("Retagged 4 of 4 files.", text)

            code, text = self._run(apply=False)
            self.assertIn("0 to retag, 5 already done, 1 kept", text)
            code, text = self._run(apply=True)
            self.assertIn("Nothing to write.", text)

        a = mg.File(str(m4a))
        self.assertEqual(a["\xa9ART"], ["Korn"])
        self.assertEqual(a["\xa9nam"], ["Life Is Peachy"])
        self.assertEqual(a["\xa9alb"], ["Life Is Peachy"])
        self.assertEqual(a["aART"], ["Korn"])
        self.assertEqual(len(a["covr"]), 1)
        self.assertEqual(a["\xa9gen"], ["Music"])
        self.assertEqual(a["\xa9cmt"], [URL])
        o = mg.File(str(opus))
        self.assertEqual((o["artist"], o["title"]), (["Korn"], ["Korn (1994)"]))
        self.assertNotIn("album", o)
        self.assertEqual(o["purl"], [URL])
        m = mg.File(str(mp3))
        self.assertEqual((m["TPE1"].text, m["TIT2"].text), (["Me at the zoo"], ["Me at the zoo"]))
        n = mg.File(str(v022))
        self.assertEqual((n["\xa9ART"], n["\xa9nam"]), (["Nirvana"], ["Teen Spirit"]))
        self.assertNotIn("\xa9alb", n)
        self.assertEqual(music.read_bytes(), before[music])
        self.assertEqual(done.read_bytes(), before[done])
        self.assertTrue(all(p.exists() for p in before))

    def test_failed_write_leaves_the_original_and_no_temp_file(self) -> None:
        import mutagen as mg

        from y2_dlp import retag

        path = self._make(f"Rock Mountain/{TITLE}.m4a", "Rock Mountain", TITLE)
        before = path.read_bytes()

        def broken_open(p):
            audio = mg.File(p)
            audio.save = lambda *a, **k: (_ for _ in ()).throw(OSError("card yanked"))
            return audio

        error = retag.retag_file(str(path), "Rock Mountain", opener=broken_open)
        self.assertEqual(error, "card yanked")
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(sorted(p.name for p in path.parent.iterdir()), [f"{TITLE}.m4a"])
        # A temp file left by a power loss is not an audio file to retag.
        Path(retag.temp_path(str(path))).write_bytes(before)
        self.assertEqual([p for p, _ in retag.audio_files(str(self.root))], [str(path)])

    def test_files_outside_artist_folders_are_ignored(self) -> None:
        self._make("loose.m4a", "y2-dlp", "loose")
        self._make("A/B/deep.m4a", "B", "deep")
        code, text = self._run(apply=False)
        self.assertIn("(0 audio files)", text)


if __name__ == "__main__":
    unittest.main()
