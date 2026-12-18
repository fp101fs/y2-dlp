"""Fix a song's tags with the AI (y2_dlp/ai.py), on the Y2 itself.

For each song the AI sees what we know: its current tags (and which are
missing), the file name, the folder, its length and, for a download, the
source URL and the start of the source's description (the comment/purl and
description tags). It answers the tags the song should have and whether it
is sure. The answer is checked strictly: plain short strings, a 4-digit
year, sane track numbers. A field the AI leaves empty keeps its current
value; an answer that fails the checks, or that the AI is not sure of, is
None: the song is left as it is.

    from y2_dlp import ai, ai_retag
    tags = ai_retag.propose(ai.Client.from_config(cfg), "/media/sd/Music/x.m4a")
    if tags:
        library.write_tags(path, tags)     # step 3 adds undo

Batches use the same rules: propose_many() asks about up to BATCH songs a
request, matches the answers by id, and asks again about a song on its own
when its answer is missing or fails the checks (not when the AI says it is
unsure). It yields each song as soon as it is settled, so a job can show
progress, stop between songs and, after ai.RateLimited, go on later with the
songs not yet yielded.
"""

from __future__ import annotations

import datetime
import json
import os
import re
from typing import Any, Callable, Iterator, Sequence

from . import ai
from .library import Song, _open, read_song
from .retag import Tags, read_tags, video_title

# Fields the AI answers, as Library.write_tags takes them (track_no "3/12").
FIELDS = ("title", "artist", "album", "album_artist", "year", "genre", "track_no")
MAX_LEN = {"title": 200, "artist": 150, "album": 200, "album_artist": 150, "genre": 60}
MAX_TRACK = 999
MAX_DESCRIPTION = 400
BATCH = 20  # songs per request
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")

SYSTEM = """You fix the tags of songs in a music library, like a careful music librarian.
For each song you get its current tags (some may be missing or wrong, such as a YouTube
video title as the title, or a channel name as the artist), its file name, its folder,
its length and, for a download, where it came from.

For each song answer an object with these keys:
  "id": the song's id, as given
  "title": the song's real title, without extras such as (Official Video), [HD], Lyrics,
    Audio, Visualizer or the artist's name; keep real version notes such as (Live),
    (Acoustic), (Remix) or (feat. X) as the official release writes them
  "artist": the main artist as the official release credits it
  "album": the album or single it was released on, or "" if you do not know
  "album_artist": the album's artist, or "" if you do not know
  "year": the 4-digit year of first release, or "" if you do not know
  "genre": one short genre such as Rock, Hip-Hop or Electronic, or "" if you do not know
  "track_no": the track number on that album, or 0 if you do not know
  "track_count": the number of tracks on that album, or 0 if you do not know
  "sure": true only if you are sure the title and artist are right

Use the correct spelling and capitalization of the official release. Never guess an
album, year or track number: leave them empty or 0. Answer a JSON list with one object
per song, in the order given."""


def _clean(text: Any, limit: int = 300) -> str:
    return _CONTROL.sub(" ", str(text or "")).strip()[:limit]


def describe(path: str, opener: Callable[[str], Any] = _open) -> tuple[Song, dict[str, Any]]:
    """The song as it is now, and what the AI is told about it."""
    try:
        audio = opener(path)
    except Exception:  # noqa: BLE001 - a broken file is still described by its name
        audio = None
    song = read_song(path, lambda _p: audio)
    raw: Tags | None = read_tags(audio) if audio is not None else None
    tags: dict[str, Any] = {}
    if raw is not None:
        tags = {"title": raw.title, "artist": ", ".join(raw.artists), "album": song.album,
                "album_artist": song.album_artist, "year": song.year, "genre": song.genre}
        if song.track_no:
            tags["track_no"] = f"{song.track_no}/{song.track_count}" if song.track_count else str(song.track_no)
    info: dict[str, Any] = {
        "tags": {k: _clean(v) for k, v in tags.items() if _clean(v)} or "none",
        "file": video_title(os.path.splitext(os.path.basename(path))[0]),
        "folder": os.path.basename(os.path.dirname(path)),
    }
    if song.duration:
        info["length"] = f"{int(song.duration // 60)}:{int(song.duration % 60):02d}"
    if raw is not None and raw.url:
        info["source"] = _clean(raw.url)
    if raw is not None and raw.description:
        info["source_description"] = _clean(raw.description, MAX_DESCRIPTION)
    return song, info


def build_prompt(items: list[dict[str, Any]]) -> str:
    """The user message for songs [{"id": ..., ...describe()}]."""
    return "Fix the tags of these songs:\n" + json.dumps(items, ensure_ascii=False, indent=1)


def _text(answer: dict[str, Any], key: str) -> str | None:
    """A plain one-line string ("" if missing); None if it is anything else."""
    value = answer.get(key)
    if value is None:
        return ""
    if not isinstance(value, str) or _CONTROL.search(value):
        return None
    value = " ".join(value.split())
    if len(value) > MAX_LEN[key]:
        return None
    return value


def _number(answer: dict[str, Any], key: str) -> int | None:
    value = answer.get(key)
    if value in (None, ""):
        return 0
    if isinstance(value, bool):
        return None
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value.strip())
    if not isinstance(value, int) or not 0 <= value <= MAX_TRACK:
        return None
    return value


def validate(answer: Any, song: Song) -> dict[str, str] | None:
    """write_tags fields from one answer object, or None if it is unfit or unsure."""
    if not isinstance(answer, dict) or answer.get("sure") is not True:
        return None
    texts = {k: _text(answer, k) for k in MAX_LEN}
    if any(v is None for v in texts.values()) or not texts["title"] or not texts["artist"]:
        return None
    year = answer.get("year", "")
    year = "" if year is None else year
    year = str(year).strip() if isinstance(year, (str, int)) and not isinstance(year, bool) else None
    if year is None or (year and not (re.fullmatch(r"\d{4}", year)
                                      and 1900 <= int(year) <= datetime.date.today().year + 1)):
        return None
    track_no, track_count = _number(answer, "track_no"), _number(answer, "track_count")
    if track_no is None or track_count is None or (track_count and track_no > track_count):
        return None
    if track_count and not track_no:
        track_count = 0
    current = {"album": song.album, "album_artist": song.album_artist, "year": song.year,
               "genre": song.genre}
    out = {k: texts[k] or current.get(k, "") for k in MAX_LEN}  # empty keeps what is there
    out["year"] = year or song.year
    if track_no:
        out["track_no"] = f"{track_no}/{track_count}" if track_count else str(track_no)
    elif song.track_no:
        out["track_no"] = f"{song.track_no}/{song.track_count}" if song.track_count else str(song.track_no)
    else:
        out["track_no"] = ""
    return {k: out[k] for k in FIELDS}


def _answers(reply: Any) -> list[Any]:
    if isinstance(reply, dict):
        for key in ("songs", "results", "answers"):
            if isinstance(reply.get(key), list):
                return reply[key]
        return [reply]
    return reply if isinstance(reply, list) else []


def _match(reply: Any, count: int) -> dict[int, Any]:
    """Answers by song id (1..count), the first for each id. A lone song's
    lone answer is its answer even without (or with a wrong form of) its id."""
    answers = _answers(reply)
    found: dict[int, Any] = {}
    for a in answers:
        if isinstance(a, dict):
            key = str(a.get("id")).strip()
            if key.isdigit() and 1 <= int(key) <= count:
                found.setdefault(int(key), a)
    if count == 1 and not found and len(answers) == 1:
        found[1] = answers[0]
    return found


def _ask(client: ai.Client, described: list[tuple[Song, dict[str, Any]]]) -> dict[int, Any]:
    items = [{"id": i, **info} for i, (_song, info) in enumerate(described, 1)]
    return _match(client.ask_json(build_prompt(items), system=SYSTEM), len(items))


def propose(client: ai.Client, path: str, opener: Callable[[str], Any] = _open) -> dict[str, str] | None:
    """The tags the AI proposes for one song, or None (unsure or an unfit answer).
    AI failures (ai.AiError, ai.RateLimited) are raised for the caller."""
    song, info = describe(path, opener)
    answer = _ask(client, [(song, info)]).get(1)
    return validate(answer, song) if answer is not None else None


def propose_many(client: ai.Client, paths: Sequence[str], opener: Callable[[str], Any] = _open,
                 batch: int = BATCH) -> Iterator[tuple[str, dict[str, str] | None]]:
    """(path, proposed tags or None) for every path, in batches of `batch`.

    A song whose answer is missing or unfit is asked about again on its own;
    so are all the songs of a batch whose reply is not usable (ai.BadAnswer)
    or too slow (ai.TimedOut). On its own, a BadAnswer leaves that song as it
    is (None); any other ai.AiError, ai.RateLimited included, is raised and
    the songs not yet yielded are left for the caller to ask about again."""
    batch = max(1, batch)
    for start in range(0, len(paths), batch):
        chunk = paths[start:start + batch]
        described = [describe(p, opener) for p in chunk]
        try:
            answers = _ask(client, described)
        except (ai.BadAnswer, ai.TimedOut) as exc:
            if len(chunk) > 1:
                answers = {}  # each is asked about again on its own
            elif isinstance(exc, ai.BadAnswer):
                yield chunk[0], None
                continue
            else:
                raise
        again = []
        for i, (path, (song, info)) in enumerate(zip(chunk, described), 1):
            answer = answers.get(i)
            tags = validate(answer, song) if answer is not None else None
            unsure = isinstance(answer, dict) and answer.get("sure") is False
            if tags is not None or unsure or len(chunk) == 1:
                yield path, tags
            else:
                again.append((path, song, info))
        for path, song, info in again:
            try:
                answer = _ask(client, [(song, info)]).get(1)
            except ai.BadAnswer:
                answer = None
            yield path, validate(answer, song) if answer is not None else None
