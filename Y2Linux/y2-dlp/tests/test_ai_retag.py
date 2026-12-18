"""AI re-tagging, one song and batches (y2_dlp/ai_retag.py), with a fake AI client."""

from __future__ import annotations

import json
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from y2_dlp import ai, ai_retag
from y2_dlp.library import Library, Song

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
        bare = ai_retag.validate({"title": "T", "artist": "A", "year": None, "sure": True}, now)
        self.assertEqual(bare, tags)  # missing or null is the same as empty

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


class ScriptedAi:
    """Answers each request with answer(items), items being the songs asked about."""

    def __init__(self, answer: Any) -> None:
        self.answer = answer
        self.asked: list[list[dict[str, Any]]] = []

    def ask_json(self, prompt: str, system: str | None = None) -> Any:
        items = json.loads(prompt.split("\n", 1)[1])
        self.asked.append(items)
        reply = self.answer(items)
        if isinstance(reply, Exception):
            raise reply
        return reply


def good_for(item: dict[str, Any]) -> dict[str, Any]:
    """A fitting answer for a song: its file name is "Artist - Title"."""
    artist, title = item["file"].split(" - ", 1)
    return {"id": item["id"], "title": title, "artist": artist, "sure": True}


class ProposeManyTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.paths = []
        for n in range(45):
            path = os.path.join(tmp.name, f"Artist {n} - Song {n}.m4a")
            Path(path).write_bytes(b"x")
            self.paths.append(path)

    def run_many(self, fake: ScriptedAi, paths: list[str], **kw: Any) -> list[tuple[str, Any]]:
        return list(ai_retag.propose_many(fake, paths, none_opener, **kw))

    @staticmethod
    def name(path: str) -> str:
        return os.path.splitext(os.path.basename(path))[0]

    def test_one_song_alone(self) -> None:
        fake = ScriptedAi(lambda items: [good_for(i) for i in items])
        out = self.run_many(fake, self.paths[:1])
        self.assertEqual(out, [(self.paths[0], {"title": "Song 0", "artist": "Artist 0", "album": "",
                                                "album_artist": "", "year": "", "genre": "", "track_no": ""})])
        self.assertEqual(len(fake.asked), 1)

    def test_batches_of_twenty_in_order(self) -> None:
        fake = ScriptedAi(lambda items: [good_for(i) for i in reversed(items)])  # any order
        out = self.run_many(fake, self.paths, batch=20)
        self.assertEqual([len(a) for a in fake.asked], [20, 20, 5])
        self.assertEqual([p for p, _ in out], self.paths)
        for path, tags in out:
            self.assertEqual(f"{tags['artist']} - {tags['title']}", self.name(path))
        self.assertEqual([i["id"] for i in fake.asked[2]], [1, 2, 3, 4, 5])

    def test_a_mixed_batch(self) -> None:
        """Good, unsure, missing, junk and unfit answers in one batch."""
        def answer(items: list[dict[str, Any]]) -> Any:
            if len(items) == 1:  # asked again on its own: now a good answer
                return [good_for(items[0])]
            return [good_for(items[0]),
                    {**good_for(items[1]), "sure": False},        # unsure: final, not asked again
                    # items[2]: no answer at all
                    {**good_for(items[3]), "year": "87"},         # unfit
                    "junk",                                       # not an object (for no id)
                    {**good_for(items[5]), "id": "6"},            # id as a string is fine
                    {**good_for(items[0]), "id": 1, "title": "Dup"},  # a second answer for 1 is ignored
                    {**good_for(items[5]), "id": 99}]             # an unknown id is ignored
        fake = ScriptedAi(answer)
        out = dict(self.run_many(fake, self.paths[:6], batch=20))
        self.assertEqual(len(out), 6)
        self.assertEqual(out[self.paths[0]]["title"], "Song 0")
        self.assertIsNone(out[self.paths[1]])
        for n in (2, 3, 4, 5):
            self.assertEqual(out[self.paths[n]]["title"], f"Song {n}")
        alone = [a[0]["file"] for a in fake.asked[1:]]
        self.assertEqual(alone, [self.name(self.paths[n]) for n in (2, 3, 4)])

    def test_asked_again_alone_and_still_bad_is_left_as_it_is(self) -> None:
        def answer(items: list[dict[str, Any]]) -> Any:
            if len(items) == 1:
                return ai.BadAnswer("The AI did not answer in JSON") if "Song 1" in items[0]["file"] \
                    else [{**good_for(items[0]), "title": ""}]
            return [good_for(items[0])]
        out = dict(self.run_many(ScriptedAi(answer), self.paths[:3]))
        self.assertIsNotNone(out[self.paths[0]])
        self.assertIsNone(out[self.paths[1]])
        self.assertIsNone(out[self.paths[2]])

    def test_an_unusable_or_slow_batch_is_asked_song_by_song(self) -> None:
        for failure in (ai.BadAnswer("not JSON"), ai.TimedOut("slow")):
            with self.subTest(failure=failure):
                fake = ScriptedAi(lambda items: failure if len(items) > 1 else [good_for(items[0])])
                out = self.run_many(fake, self.paths[:4])
                self.assertTrue(all(tags for _p, tags in out))
                self.assertEqual([len(a) for a in fake.asked], [4, 1, 1, 1, 1])

    def test_a_lone_song_bad_answer_is_none_but_a_timeout_is_raised(self) -> None:
        self.assertEqual(self.run_many(ScriptedAi(lambda _i: ai.BadAnswer("x")), self.paths[:1]),
                         [(self.paths[0], None)])
        with self.assertRaises(ai.TimedOut):
            self.run_many(ScriptedAi(lambda _i: ai.TimedOut("slow")), self.paths[:1])

    def test_a_rate_limit_stops_after_the_songs_already_settled(self) -> None:
        calls = []

        def answer(items: list[dict[str, Any]]) -> Any:
            calls.append(len(items))
            return ai.RateLimited(30) if len(calls) == 2 else [good_for(i) for i in items]

        got = []
        with self.assertRaises(ai.RateLimited):
            for path, _tags in ai_retag.propose_many(ScriptedAi(answer), self.paths, none_opener, batch=20):
                got.append(path)
        self.assertEqual(got, self.paths[:20])  # the caller asks again about the rest
        with self.assertRaises(ai.AiError):  # unreachable: raised, not taken as a bad answer
            self.run_many(ScriptedAi(lambda _i: ai.AiError("Could not reach the AI")), self.paths[:3])

    def test_batch_size_and_no_songs(self) -> None:
        fake = ScriptedAi(lambda items: [good_for(i) for i in items])
        self.assertEqual(len(self.run_many(fake, self.paths[:7], batch=3)), 7)
        self.assertEqual([len(a) for a in fake.asked], [3, 3, 1])
        self.assertEqual(self.run_many(fake, []), [])
        self.assertEqual(ai_retag.BATCH, 5)  # bigger batches near ai.MAX_TIME on the free gateway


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


def silent_mp3(path: str, **frames: str) -> None:
    """A tiny MP3 with the given ID3 text frames (TIT2="...", ...)."""
    from mutagen import id3

    os.makedirs(os.path.dirname(path), exist_ok=True)
    Path(path).write_bytes((b"\xff\xfb\x90\x64" + b"\x00" * 413) * 4)
    tags = id3.ID3()
    for name, text in frames.items():
        tags.add(getattr(id3, name)(encoding=3, text=[text]))
    tags.save(path)


@unittest.skipUnless(HAVE_MUTAGEN, "needs mutagen")
class WriteAndUndoTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        env = mock.patch.dict(os.environ, {"Y2_DLP_SDCARD_ROOT": self.root,
                                           "Y2_DLP_ALLOW_ANY_OUTPUT_DIR": "1"})
        env.start()
        self.addCleanup(env.stop)
        self.windows: list[mock.Mock] = []

        def window() -> mock.Mock:
            w = mock.Mock()
            w.open.return_value = (True, "")
            self.windows.append(w)
            return w

        self.lib = Library([os.path.join(self.root, "Music")], window_fn=window)
        self.undo = os.path.join(self.root, "y2-dlp", "ai-undo.jsonl")
        self.a = os.path.join(self.root, "Music", "RickAstleyVEVO", "Rick Astley - Never (Official Video).mp3")
        silent_mp3(self.a, TIT2="Rick Astley - Never Gonna Give You Up (Official Video)",
                   TPE1="RickAstleyVEVO", TDRC="1987-07-27", TRCK="1")
        self.b = os.path.join(self.root, "Music", "untagged.mp3")
        silent_mp3(self.b)
        self.proposed = {"title": "Never Gonna Give You Up", "artist": "Rick Astley",
                         "album": "Whenever You Need Somebody", "album_artist": "Rick Astley",
                         "year": "1987", "genre": "Pop", "track_no": "1"}

    def log(self) -> list[dict[str, Any]]:
        if not os.path.exists(self.undo):
            return []
        return [json.loads(line) for line in Path(self.undo).read_text().splitlines()]

    def test_only_changed_fields_are_written_after_the_old_ones_are_logged(self) -> None:
        run = ai_retag.Run(self.lib, self.undo, run_id="r1", clock=lambda: 100.0)
        self.assertTrue(run.write(self.a, self.proposed))
        now = ai_retag.tags_now(self.a)
        self.assertEqual(now["title"], "Never Gonna Give You Up")
        self.assertEqual(now["year"], "1987-07-27")  # same year: the full date is kept
        self.assertEqual(now["track_no"], "1")
        [rec] = self.log()
        self.assertEqual(rec["run"], "r1")
        self.assertEqual(rec["at"], 100)
        self.assertEqual(rec["old"], {"title": "Rick Astley - Never Gonna Give You Up (Official Video)",
                                      "artist": "RickAstleyVEVO", "album": "", "album_artist": "",
                                      "genre": ""})
        self.assertEqual(set(rec["new"]), set(rec["old"]))
        self.assertEqual(len(self.windows), 1)  # the log and the song in one window
        self.windows[0].close.assert_called_once()

    def test_a_song_that_would_not_change_is_skipped(self) -> None:
        run = ai_retag.Run(self.lib, self.undo)
        self.assertTrue(run.write(self.a, self.proposed))
        self.assertFalse(run.write(self.a, {**self.proposed, "track_no": "1/0"}))
        self.assertEqual(len(self.log()), 1)
        self.assertEqual(len(self.windows), 1)

    def test_undo_puts_the_last_run_back_and_removes_tags_that_were_not_there(self) -> None:
        before_a, before_b = ai_retag.tags_now(self.a), ai_retag.tags_now(self.b)
        first = ai_retag.Run(self.lib, self.undo, run_id="r1")
        first.write(self.a, self.proposed)
        second = ai_retag.Run(self.lib, self.undo, run_id="r2")
        second.write(self.a, {**self.proposed, "genre": "Dance-Pop"})
        second.write(self.b, {**self.proposed, "track_no": "5/10"})
        self.assertEqual(ai_retag.undo_last(self.lib, self.undo), {"restored": 2, "skipped": 0, "left": 1})
        self.assertEqual(ai_retag.tags_now(self.b), before_b)
        self.assertEqual(ai_retag.tags_now(self.a)["genre"], "Pop")
        self.assertEqual({r["run"] for r in self.log()}, {"r1"})
        self.assertEqual(ai_retag.undo_last(self.lib, self.undo), {"restored": 1, "skipped": 0, "left": 0})
        self.assertEqual(ai_retag.tags_now(self.a), before_a)
        self.assertEqual(self.lib.song(self.b).title, "untagged")  # named by its file again
        self.assertEqual(self.log(), [])
        self.assertEqual(ai_retag.undo_last(self.lib, self.undo), {"restored": 0, "skipped": 0, "left": 0})

    def test_undo_leaves_a_field_changed_since_and_a_song_that_is_gone(self) -> None:
        run = ai_retag.Run(self.lib, self.undo)
        run.write(self.a, self.proposed)
        run.write(self.b, self.proposed)
        self.lib.write_tags(self.a, {"title": "My Own Title"})
        os.remove(self.b)
        self.assertEqual(ai_retag.undo_last(self.lib, self.undo), {"restored": 1, "skipped": 1, "left": 0})
        now = ai_retag.tags_now(self.a)
        self.assertEqual(now["title"], "My Own Title")
        self.assertEqual(now["artist"], "RickAstleyVEVO")

    def test_a_read_only_card_or_a_failed_log_writes_nothing(self) -> None:
        before = ai_retag.tags_now(self.a)
        closed = mock.Mock()
        closed.open.return_value = (False, "microSD is read-only")
        self.lib._window_fn = lambda: closed
        with self.assertRaises(PermissionError):
            ai_retag.Run(self.lib, self.undo).write(self.a, self.proposed)
        self.lib._window_fn = lambda: mock.Mock(open=mock.Mock(return_value=(True, "")))
        os.makedirs(self.undo)  # the log can't be opened as a file
        with self.assertRaises(OSError):
            ai_retag.Run(self.lib, self.undo).write(self.a, self.proposed)
        self.assertEqual(ai_retag.tags_now(self.a), before)

    def test_the_log_keeps_the_last_runs_and_survives_a_torn_line(self) -> None:
        for i in range(ai_retag.KEEP_RUNS + 2):
            ai_retag.Run(self.lib, self.undo, run_id=f"r{i}").write(self.b, {**self.proposed, "genre": f"G{i}"})
        runs = [r["run"] for r in self.log()]
        self.assertEqual(runs, [f"r{i}" for i in range(2, ai_retag.KEEP_RUNS + 2)])
        with open(self.undo, "a") as f:
            f.write('{"run": "torn", "pa')
        self.assertEqual(ai_retag.undo_last(self.lib, self.undo)["restored"], 1)
        self.assertEqual(ai_retag.tags_now(self.b)["genre"], f"G{ai_retag.KEEP_RUNS}")

    def test_a_path_outside_the_library_is_refused(self) -> None:
        outside = os.path.join(self.root, "elsewhere.mp3")
        silent_mp3(outside)
        with self.assertRaises(ValueError):
            ai_retag.Run(self.lib, self.undo).write(outside, self.proposed)
        self.assertEqual(self.log(), [])



def jpeg(w: int, h: int, fill: bytes = b"") -> bytes:
    """Just enough of a JPEG for its size to be read (SOF0 after an APP0)."""
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00" + b"\x00" * 9
    sof = b"\xff\xc0" + struct.pack(">HBHH", 11, 8, h, w) + b"\x01\x01\x11\x00"
    return b"\xff\xd8" + app0 + sof + fill + b"\xff\xd9"


def png(w: int, h: int) -> bytes:
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", w, h) + b"\x08\x02\x00\x00\x00"


def result(**kw: Any) -> dict[str, Any]:
    r = {"wrapperType": "track", "kind": "song", "artistName": "Rick Astley",
         "trackName": "Never Gonna Give You Up", "collectionName": "Whenever You Need Somebody",
         "trackTimeMillis": 213000, "releaseDate": "1987-11-12T08:00:00Z", "primaryGenreName": "Pop",
         "trackNumber": 1, "trackCount": 10,
         "artworkUrl100": "https://is1-ssl.mzstatic.com/image/thumb/x/100x100bb.jpg", "trackId": 1}
    r.update(kw)
    return r


AI_TAGS = {"title": "Never Gonna Give You Up", "artist": "Rick Astley",
           "album": "Whenever You Need Somebody", "album_artist": "", "year": "", "genre": "", "track_no": ""}


class CoverMatchTests(unittest.TestCase):
    def test_image_sizes_and_which_covers_get_replaced(self) -> None:
        self.assertEqual(ai_retag.image_size(jpeg(1280, 720)), (1280, 720))
        self.assertEqual(ai_retag.image_size(jpeg(600, 600)), (600, 600))
        self.assertEqual(ai_retag.image_size(png(480, 360)), (480, 360))
        self.assertIsNone(ai_retag.image_size(b"GIF89a"))
        self.assertIsNone(ai_retag.image_size(b"\xff\xd8\x00\x00"))
        self.assertTrue(ai_retag.needs_cover(None))
        self.assertTrue(ai_retag.needs_cover(jpeg(1280, 720)))  # a video frame
        self.assertTrue(ai_retag.needs_cover(png(480, 360)))
        self.assertFalse(ai_retag.needs_cover(jpeg(600, 600)))  # a real cover stays
        self.assertFalse(ai_retag.needs_cover(jpeg(600, 594)))
        self.assertFalse(ai_retag.needs_cover(b"\xff\xd8junk"))  # can't tell: left alone

    def test_a_match_must_agree_with_the_ai(self) -> None:
        found = ai_retag.itunes_match([result()], AI_TAGS, 212.0)
        self.assertEqual((found.album, found.year, found.genre, found.track_no), ("Whenever You Need Somebody", "1987", "Pop", 1))
        self.assertTrue(found.artwork_url.endswith("/600x600bb.jpg"))
        for bad in (result(artistName="Rick Ross"), result(trackName="Together Forever"),
                    result(trackTimeMillis=300000), result(collectionName="Greatest Hits"),
                    result(kind="music-video")):
            self.assertIsNone(ai_retag.itunes_match([bad], AI_TAGS, 212.0), bad)
        self.assertIsNone(ai_retag.itunes_match([result()], AI_TAGS, None))
        self.assertIsNone(ai_retag.itunes_match([result()], {**AI_TAGS, "artist": ""}, 212.0))
        # An official video may be longer than the album take.
        self.assertIsNone(ai_retag.itunes_match([result()], AI_TAGS, 240.0))
        self.assertIsNotNone(ai_retag.itunes_match([result()], AI_TAGS, 240.0, music_video=True))
        # Same album with an edition note still agrees.
        self.assertIsNotNone(ai_retag.itunes_match([result(collectionName="Whenever You Need Somebody (2022 Remaster)")],
                                                   AI_TAGS, 212.0))

    def test_without_an_album_the_original_album_wins(self) -> None:
        results = [result(collectionName="Greatest Hits", releaseDate="2002-01-01T00:00:00Z", trackNumber=3),
                   result(collectionName="Never Gonna Give You Up - Single", releaseDate="1987-07-27T00:00:00Z"),
                   result()]
        found = ai_retag.itunes_match(results, {**AI_TAGS, "album": ""}, 213.0)
        self.assertEqual(found.album, "Whenever You Need Somebody")

    def test_only_empty_fields_are_filled(self) -> None:
        found = ai_retag.itunes_match([result()], AI_TAGS, 213.0)
        out = ai_retag.fill_empty({**AI_TAGS, "genre": "Dance-Pop"}, found)
        self.assertEqual(out, {**AI_TAGS, "album_artist": "Rick Astley", "year": "1987", "genre": "Dance-Pop",
                               "track_no": "1/10"})
        kept = ai_retag.fill_empty({**AI_TAGS, "year": "1988", "track_no": "4"}, found)
        self.assertEqual((kept["year"], kept["track_no"]), ("1988", "4"))


class FakeLookup:
    def __init__(self, results: list[dict[str, Any]], art: bytes = b"", fail: Exception | None = None) -> None:
        self.results, self.art, self.fail = results, art, fail
        self.terms: list[str] = []
        self.urls: list[str] = []

    def search(self, term: str) -> list[dict[str, Any]]:
        self.terms.append(term)
        if self.fail is not None:
            raise self.fail
        return self.results

    def artwork(self, url: str) -> bytes:
        self.urls.append(url)
        return self.art


@unittest.skipUnless(HAVE_MUTAGEN, "needs mutagen")
class CoversTests(unittest.TestCase):
    def setUp(self) -> None:
        WriteAndUndoTests.setUp(self)  # type: ignore[arg-type]
        self.secs = Library.song(self.lib, self.a).duration
        self.cover = jpeg(600, 600, b"cover")
        self.frame = png(1280, 720)

    log = WriteAndUndoTests.log

    def fake(self, **kw: Any) -> FakeLookup:
        return FakeLookup([result(trackTimeMillis=int(self.secs * 1000))], self.cover, **kw)

    def test_off_when_online_tags_are_off(self) -> None:
        lk = self.fake()
        tags, art, note = ai_retag.Covers(lk, enabled=False).add(self.lib, self.a, AI_TAGS)
        self.assertEqual((tags, art), (AI_TAGS, None))
        self.assertEqual(lk.terms, [])
        self.assertIn("off", note)

    def test_a_match_brings_the_cover_and_empty_fields(self) -> None:
        lk = self.fake()
        tags, art, note = ai_retag.Covers(lk).add(self.lib, self.a, AI_TAGS)
        self.assertEqual(lk.terms, ["Rick Astley Never Gonna Give You Up"])
        self.assertEqual(art, self.cover)
        self.assertEqual((tags["year"], tags["genre"], tags["track_no"], tags["album"]),
                         ("1987", "Pop", "1/10", "Whenever You Need Somebody"))
        self.assertIn("matched on iTunes", note)

    def test_a_square_cover_is_kept_and_no_match_changes_nothing(self) -> None:
        self.lib.write_tags(self.a, {}, art=self.cover)
        tags, art, _ = ai_retag.Covers(self.fake()).add(self.lib, self.a, AI_TAGS)
        self.assertIsNone(art)
        self.assertEqual(tags["year"], "1987")  # empty fields still filled
        other = {**AI_TAGS, "album": "Hold Me in Your Arms"}
        lk = self.fake()
        self.assertEqual(ai_retag.Covers(lk).add(self.lib, self.a, other)[:2], (other, None))
        self.assertEqual(lk.urls, [])

    def test_lookup_failures_change_nothing_and_a_rate_limit_stops_the_run(self) -> None:
        from y2_dlp.lookup import LookupFailed, RateLimited

        tags, art, note = ai_retag.Covers(self.fake(fail=LookupFailed("offline"))).add(self.lib, self.a, AI_TAGS)
        self.assertEqual((tags, art), (AI_TAGS, None))
        self.assertIn("offline", note)
        lk = self.fake(fail=RateLimited("HTTP 429"))
        covers = ai_retag.Covers(lk)
        covers.add(self.lib, self.a, AI_TAGS)
        self.assertEqual(covers.add(self.lib, self.b, AI_TAGS)[:2], (AI_TAGS, None))
        self.assertEqual(len(lk.terms), 1)
        self.assertIn("rate limit", covers.stopped)

    def test_a_cover_is_written_and_undone_back_to_the_video_frame(self) -> None:
        from y2_dlp.library import embedded_art, _open

        self.lib.write_tags(self.a, {}, art=self.frame)
        run = ai_retag.Run(self.lib, self.undo, run_id="r1")
        self.assertTrue(run.write(self.a, ai_retag.tags_now(self.a), art=self.cover))  # cover only
        self.assertEqual(embedded_art(_open(self.a))[0], self.cover)
        [rec] = self.log()
        self.assertEqual(rec["new"], {})
        self.assertTrue(rec["old_art"].endswith(".png"))
        kept = os.path.join(ai_retag.art_dir(self.undo), "r1", rec["old_art"])
        self.assertEqual(Path(kept).read_bytes(), self.frame)
        self.assertFalse(run.write(self.a, ai_retag.tags_now(self.a), art=self.cover))  # same cover
        self.assertEqual(ai_retag.undo_last(self.lib, self.undo)["restored"], 1)
        self.assertEqual(embedded_art(_open(self.a)), (self.frame, "image/png"))
        self.assertFalse(os.path.exists(os.path.join(ai_retag.art_dir(self.undo), "r1")))

    def test_undo_removes_a_cover_the_song_did_not_have_unless_changed_since(self) -> None:
        from y2_dlp.library import embedded_art, _open

        ai_retag.Run(self.lib, self.undo, run_id="r1").write(self.b, AI_TAGS, art=self.cover)
        self.assertEqual(self.log()[0]["old_art"], "")
        ai_retag.undo_last(self.lib, self.undo)
        self.assertIsNone(embedded_art(_open(self.b)))
        self.assertEqual(ai_retag.tags_now(self.b)["title"], "")
        ai_retag.Run(self.lib, self.undo, run_id="r2").write(self.a, AI_TAGS, art=self.cover)
        mine = jpeg(500, 500, b"mine")
        self.lib.write_tags(self.a, {}, art=mine)  # the user picked another cover since
        ai_retag.undo_last(self.lib, self.undo)
        self.assertEqual(embedded_art(_open(self.a))[0], mine)

    def test_old_runs_take_their_kept_covers_with_them(self) -> None:
        for i in range(ai_retag.KEEP_RUNS + 1):
            self.lib.write_tags(self.a, {}, art=png(1280, 720 + i))
            ai_retag.Run(self.lib, self.undo, run_id=f"r{i}").write(self.a, AI_TAGS, art=self.cover)
        self.assertEqual(sorted(os.listdir(ai_retag.art_dir(self.undo))),
                         [f"r{i}" for i in range(1, ai_retag.KEEP_RUNS + 1)])


if __name__ == "__main__":
    unittest.main()
