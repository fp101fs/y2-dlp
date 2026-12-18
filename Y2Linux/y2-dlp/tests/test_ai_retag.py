"""AI re-tagging of one song (y2_dlp/ai_retag.py) with a fake AI client."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from y2_dlp import ai, ai_retag
from y2_dlp.library import Song

try:
    import mutagen  # noqa: F401

    HAVE_MUTAGEN = True
except ImportError:
    HAVE_MUTAGEN = False

URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
GOOD = {"id": 1, "title": "Never Gonna Give You Up", "artist": "Rick Astley",
        "album": "Whenever You Need Somebody", "album_artist": "Rick Astley", "year": "1987",
        "genre": "Pop", "track_no": 1, "track_count": 10, "sure": True}


class FakeAi:
    """Stands in for ai.Client: answers `reply` (or raises it) and keeps the prompts."""

    def __init__(self, reply: Any) -> None:
        self.reply = reply
        self.prompts: list[tuple[str, str | None]] = []

    def ask_json(self, prompt: str, system: str | None = None) -> Any:
        self.prompts.append((prompt, system))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def song(**kw: Any) -> Song:
    return Song(**{"path": "/x.m4a", "title": "t", "artist": "a", "album": "", **kw})


def none_opener(_path: str) -> None:
    return None


class ValidateTests(unittest.TestCase):
    def test_a_good_answer_gives_write_tags_fields(self) -> None:
        self.assertEqual(ai_retag.validate(GOOD, song()), {
            "title": "Never Gonna Give You Up", "artist": "Rick Astley",
            "album": "Whenever You Need Somebody", "album_artist": "Rick Astley", "year": "1987",
            "genre": "Pop", "track_no": "1/10"})

    def test_unsure_or_missing_sure_is_none(self) -> None:
        self.assertIsNone(ai_retag.validate({**GOOD, "sure": False}, song()))
        self.assertIsNone(ai_retag.validate({k: v for k, v in GOOD.items() if k != "sure"}, song()))
        self.assertIsNone(ai_retag.validate({**GOOD, "sure": "yes"}, song()))

    def test_title_and_artist_are_required_plain_strings(self) -> None:
        for bad in ({"title": ""}, {"artist": None}, {"artist": ["A", "B"]}, {"title": 5},
                    {"title": "two\nlines"}, {"album": {"name": "x"}}, {"title": "x" * 201},
                    {"genre": "g" * 61}):
            with self.subTest(bad=bad):
                self.assertIsNone(ai_retag.validate({**GOOD, **bad}, song()))

    def test_spaces_are_tidied(self) -> None:
        tags = ai_retag.validate({**GOOD, "title": "  Never  Gonna Give\tYou Up "}, song())
        self.assertIsNone(tags)  # a tab is a control character
        tags = ai_retag.validate({**GOOD, "title": "  Never  Gonna Give You Up "}, song())
        self.assertEqual(tags["title"], "Never Gonna Give You Up")

    def test_year_must_be_four_digits_and_plausible(self) -> None:
        self.assertEqual(ai_retag.validate({**GOOD, "year": 1987}, song())["year"], "1987")
        for bad in ("87", "1987-07-27", "19x7", "1850", "3000", True, [1987]):
            with self.subTest(bad=bad):
                self.assertIsNone(ai_retag.validate({**GOOD, "year": bad}, song()))

    def test_track_numbers(self) -> None:
        self.assertEqual(ai_retag.validate({**GOOD, "track_no": "3", "track_count": 0}, song())["track_no"], "3")
        self.assertEqual(ai_retag.validate({**GOOD, "track_no": 0, "track_count": 12}, song())["track_no"], "")
        for bad in ({"track_no": 11}, {"track_no": -1}, {"track_no": 1.5}, {"track_no": "one"},
                    {"track_no": True}, {"track_count": 5000}):
            with self.subTest(bad=bad):
                self.assertIsNone(ai_retag.validate({**GOOD, **bad}, song()))

    def test_empty_fields_keep_the_current_values(self) -> None:
        now = song(album="Old Album", album_artist="Old", year="1990", genre="Rock", track_no=4, track_count=9)
        tags = ai_retag.validate({"title": "T", "artist": "A", "album": "", "year": "", "sure": True}, now)
        self.assertEqual(tags, {"title": "T", "artist": "A", "album": "Old Album", "album_artist": "Old",
                                "year": "1990", "genre": "Rock", "track_no": "4/9"})

    def test_not_a_dict_is_none(self) -> None:
        for bad in (None, "text", [GOOD], 3):
            self.assertIsNone(ai_retag.validate(bad, song()))


class ProposeTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name, "RickAstleyVEVO")
        folder.mkdir()
        self.path = str(folder / "Rick Astley - Never Gonna Give You Up (Official Video) ｜ 4K.m4a")
        Path(self.path).write_bytes(b"not really audio")

    def test_one_song_from_its_file_name_and_folder(self) -> None:
        fake = FakeAi([GOOD])
        self.assertEqual(ai_retag.propose(fake, self.path, none_opener)["artist"], "Rick Astley")
        prompt, system = fake.prompts[0]
        self.assertIn("Answer a JSON list", system)
        items = json.loads(prompt.split("\n", 1)[1])
        self.assertEqual(items, [{"id": 1, "tags": "none",
                                  "file": "Rick Astley - Never Gonna Give You Up (Official Video) | 4K",
                                  "folder": "RickAstleyVEVO"}])

    def test_a_bare_object_or_a_wrapped_list_is_accepted(self) -> None:
        for reply in ({**GOOD, "id": "1"}, {k: v for k, v in GOOD.items() if k != "id"},
                      {"songs": [GOOD]}):
            with self.subTest(reply=reply):
                self.assertIsNotNone(ai_retag.propose(FakeAi(reply), self.path, none_opener))

    def test_wrong_id_unsure_or_junk_is_none(self) -> None:
        for reply in ([{**GOOD, "id": 2}, {**GOOD, "id": 3}], [{**GOOD, "sure": False}], [], "junk", 42):
            with self.subTest(reply=reply):
                self.assertIsNone(ai_retag.propose(FakeAi(reply), self.path, none_opener))

    def test_ai_errors_reach_the_caller(self) -> None:
        with self.assertRaises(ai.RateLimited):
            ai_retag.propose(FakeAi(ai.RateLimited(30)), self.path, none_opener)
        with self.assertRaises(ai.AiError):
            ai_retag.propose(FakeAi(ai.TimedOut("slow")), self.path, none_opener)

    def test_an_unreadable_file_is_still_described(self) -> None:
        def broken(_p: str) -> Any:
            raise OSError("bad")

        fake = FakeAi([GOOD])
        self.assertIsNotNone(ai_retag.propose(fake, self.path, broken))
        self.assertIn('"tags": "none"', fake.prompts[0][0])


@unittest.skipUnless(HAVE_MUTAGEN, "needs mutagen")
class RealFileTests(unittest.TestCase):
    def test_current_tags_source_and_description_go_into_the_prompt(self) -> None:
        from mutagen.id3 import COMM, ID3, TIT2, TPE1, TRCK, TXXX

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = os.path.join(tmp.name, "Rick Astley - Never Gonna Give You Up.mp3")
        Path(path).write_bytes((b"\xff\xfb\x90\x64" + b"\x00" * 413) * 4)  # silent MPEG frames
        tags = ID3()
        tags.add(TIT2(encoding=3, text=["Rick Astley - Never Gonna Give You Up (Official Video)"]))
        tags.add(TPE1(encoding=3, text=["RickAstleyVEVO"]))
        tags.add(TRCK(encoding=3, text=["2"]))
        tags.add(COMM(encoding=3, lang="eng", desc="", text=[URL]))
        tags.add(TXXX(encoding=3, desc="description", text=["The official video.\x07 " + "x" * 600]))
        tags.save(path)
        fake = FakeAi([{**GOOD, "track_no": 0, "track_count": 0}])
        proposed = ai_retag.propose(fake, path)
        self.assertEqual(proposed["track_no"], "2")  # the AI did not know: the current one stays
        item = json.loads(fake.prompts[0][0].split("\n", 1)[1])[0]
        self.assertEqual(item["tags"], {"title": "Rick Astley - Never Gonna Give You Up (Official Video)",
                                        "artist": "RickAstleyVEVO", "track_no": "2"})
        self.assertEqual(item["source"], URL)
        self.assertTrue(item["source_description"].startswith("The official video.  x"))
        self.assertEqual(len(item["source_description"]), ai_retag.MAX_DESCRIPTION)
        self.assertIn("length", item)


if __name__ == "__main__":
    unittest.main()
