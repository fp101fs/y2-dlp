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
        ai_retag.Run(library, cfg.ai_undo_path).write(path, tags)

Batches use the same rules: propose_many() asks about up to BATCH songs a
request, matches the answers by id, and asks again about a song on its own
when its answer is missing or fails the checks (not when the AI says it is
unsure). It yields each song as soon as it is settled, so a job can show
progress, stop between songs and, after ai.RateLimited, go on later with the
songs not yet yielded.

Writing: Run.write() changes only the fields that differ from the song's own
tags (none: the song is skipped) and first appends their old values to the
undo log (one JSON line per song, inside the same SD write window), so a
song is never changed without a way back. undo_last() puts back the songs of
the last run, field by field, unless that field was changed since.

iTunes (optional, Covers): with the AI's artist, title and album, one
iTunes search (lookup.Lookup: cached, rate-limited). A result counts only
when it agrees: the same song name and artist, a length that fits, and the
AI's album when it named one. From it the song takes square cover art (only
when it has no cover or a non-square one, such as a video frame) and the
fields the AI left empty, nothing else. Off when online_tags is off; any
lookup failure just means no cover. The old cover is kept beside the undo
log (ai-undo-art/<run>/), so undo_last() puts it back too.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import shutil
import struct
import time
import uuid
from typing import Any, Callable, Iterator, Sequence

from . import ai
from .library import MAX_ART, PNG_MAGIC, Library, Song, _open, _pair, embedded_art, read_song
from .lookup import Found, Lookup, LookupFailed, Query, RateLimited, album_key, is_music_video, to_found, _rank
from .retag import Tags, read_tags, video_title

# Fields the AI answers, as Library.write_tags takes them (track_no "3/12").
FIELDS = ("title", "artist", "album", "album_artist", "year", "genre", "track_no")
MAX_LEN = {"title": 200, "artist": 150, "album": 200, "album_artist": 150, "genre": 60}
MAX_TRACK = 999
MAX_DESCRIPTION = 400
# Songs per request. The free gateway answers at ~11 s per song however they are
# batched (device check 2026-12-18): 5 songs ~55 s, while 20 took 105 s (near
# ai.MAX_TIME) and came back with only 12 answers. 5 keeps well under the cap.
BATCH = 5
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


def _track(no: int, count: int) -> str:
    return "" if not no else f"{no}/{count}" if count else str(no)


def _tags_now(song: Song, raw: Tags | None) -> dict[str, str]:
    """The song's own tags as write_tags fields; "" for each one the file lacks
    (never the title and artist guessed from the file name)."""
    if raw is None:
        return {k: "" for k in FIELDS}
    return {"title": raw.title, "artist": ", ".join(raw.artists), "album": song.album,
            "album_artist": song.album_artist, "year": raw.year, "genre": song.genre,
            "track_no": _track(song.track_no, song.track_count)}


def describe(path: str, opener: Callable[[str], Any] = _open) -> tuple[Song, dict[str, Any]]:
    """The song as it is now, and what the AI is told about it."""
    try:
        audio = opener(path)
    except Exception:  # noqa: BLE001 - a broken file is still described by its name
        audio = None
    song = read_song(path, lambda _p: audio)
    raw: Tags | None = read_tags(audio) if audio is not None else None
    tags = _tags_now(song, raw)
    if raw is not None:
        tags["year"] = song.year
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


# --- iTunes: cover art and empty fields -------------------------------------------
SQUARE_SLACK = 0.02  # a cover within 2 % of square is a real cover, not a video frame


def image_size(data: bytes) -> tuple[int, int] | None:
    """(width, height) of a JPEG or PNG, None if it can't be read."""
    if data.startswith(PNG_MAGIC) and len(data) >= 24 and data[12:16] == b"IHDR":
        return struct.unpack(">II", data[16:24])
    if not data.startswith(b"\xff\xd8"):
        return None
    i = 2
    while i + 4 <= len(data):
        if data[i] != 0xFF:
            return None
        marker = data[i + 1]
        if marker == 0xFF:  # fill byte
            i += 1
            continue
        if marker in (0x01, *range(0xD0, 0xDA)):  # no length
            i += 2
            continue
        (length,) = struct.unpack(">H", data[i + 2:i + 4])
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            if i + 9 > len(data):
                return None
            h, w = struct.unpack(">HH", data[i + 5:i + 9])
            return (w, h) if w and h else None
        i += 2 + length
    return None


def needs_cover(current: bytes | None) -> bool:
    """No cover, or one that is clearly not square (a 16:9 video frame).
    A cover whose size can't be read is left alone."""
    if not current:
        return True
    size = image_size(current)
    return bool(size) and abs(size[0] - size[1]) > SQUARE_SLACK * max(size)


def itunes_match(results: list[dict[str, Any]], tags: dict[str, str], duration: float | None,
                 music_video: bool = False) -> Found | None:
    """The best result that agrees with the AI's tags: same song name and
    artist (lookup.Query's rules), a length that fits and, when the AI named
    an album, that album. Without an album the original album wins."""
    if not duration or duration <= 0 or not tags.get("title") or not tags.get("artist"):
        return None
    query = Query("", tags["title"], tags["artist"], "", "", music_video)
    album = album_key(tags.get("album") or "")
    if tags.get("album") and not album:
        return None
    ok = [r for r in results if query.accepts(r, duration)
          and (not album or album_key(str(r.get("collectionName") or "")) == album)]
    return to_found(min(ok, key=lambda r: _rank(r, duration))) if ok else None


def fill_empty(tags: dict[str, str], found: Found) -> dict[str, str]:
    """`tags` with only its empty fields taken from the match."""
    out = dict(tags)
    for k, v in (("album", found.album), ("album_artist", found.album_artist),
                 ("year", found.year), ("genre", found.genre)):
        if not out.get(k) and v:
            out[k] = v
    if not out.get("track_no") and found.track_no and found.album:
        out["track_no"] = _track(found.track_no, found.track_count)
    return out


class Covers:
    """The optional iTunes step of a run. After Apple's rate limit it stops
    looking up for the rest of the run (`stopped`)."""

    def __init__(self, lookup: Lookup | None = None, enabled: bool = True) -> None:
        self.enabled = enabled
        self._lookup = lookup
        self.stopped = ""

    @property
    def lookup(self) -> Lookup:
        if self._lookup is None:
            self._lookup = Lookup()
        return self._lookup

    def add(self, library: Library, path: str, tags: dict[str, str]) -> tuple[dict[str, str], bytes | None, str]:
        """(tags with empty fields filled, cover to write or None, note)."""
        if not self.enabled:
            return tags, None, "online tags are off"
        if self.stopped:
            return tags, None, self.stopped
        song = read_song(path, library.opener)
        stem = video_title(os.path.splitext(os.path.basename(path))[0])
        try:
            current = library.art(path)
        except (OSError, ValueError):
            current = None
        term = f"{tags.get('artist', '')} {tags.get('title', '')}".strip()
        if not term:
            return tags, None, "nothing to search for"
        try:
            results = self.lookup.search(term)
        except RateLimited as exc:
            self.stopped = f"iTunes stopped: Apple's rate limit ({exc})"
            return tags, None, self.stopped
        except LookupFailed as exc:
            return tags, None, f"iTunes lookup failed: {exc}"
        found = itunes_match(results, tags, song.duration,
                             is_music_video(stem) or is_music_video(song.title or ""))
        if found is None:
            return tags, None, "no iTunes match"
        out = fill_empty(tags, found)
        art = None
        if found.artwork_url and needs_cover(current[0] if current else None):
            try:
                data = self.lookup.artwork(found.artwork_url)
                art = data if len(data) <= MAX_ART else None
            except RateLimited as exc:
                self.stopped = f"iTunes stopped: Apple's rate limit ({exc})"
            except LookupFailed:
                pass
        return out, art, f"matched on iTunes: {found.summary()}"


# --- writing and undo ------------------------------------------------------------
KEEP_RUNS = 5  # runs kept in the undo log


def changes(now: dict[str, str], tags: dict[str, str]) -> dict[str, str]:
    """The fields of `tags` that differ from `now` (a year by its 4 digits,
    a track number by its numbers)."""
    out = {}
    for k in FIELDS:
        if k not in tags:
            continue
        new, old = str(tags[k] or ""), str(now.get(k) or "")
        if k == "year":
            same = new[:4] == old[:4]
        elif k == "track_no":
            same = _pair(new) == _pair(old)
        else:
            same = new == old
        if not same:
            out[k] = new
    return out


def tags_now(path: str, opener: Callable[[str], Any] = _open) -> dict[str, str]:
    """The song's own tags, as write_tags fields ("" for each one it lacks)."""
    audio = opener(path)
    return _tags_now(read_song(path, lambda _p: audio), read_tags(audio) if audio is not None else None)


def _read_log(undo_path: str) -> list[dict[str, Any]]:
    try:
        with open(undo_path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        return []
    out = []
    for line in lines:
        try:
            rec = json.loads(line)
        except ValueError:
            continue  # a torn last line after a power cut
        if isinstance(rec, dict) and isinstance(rec.get("old"), dict) and rec.get("path") and rec.get("run"):
            out.append(rec)
    return out


def _write_log(undo_path: str, records: list[dict[str, Any]]) -> None:
    os.makedirs(os.path.dirname(undo_path) or ".", exist_ok=True)
    tmp = undo_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in records)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, undo_path)


class Run:
    """One re-tagging run: what it changes can be undone together."""

    def __init__(self, library: Library, undo_path: str, run_id: str | None = None,
                 clock: Callable[[], float] = time.time) -> None:
        self.library = library
        self.undo_path = undo_path
        self.id = run_id or f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
        self._clock = clock
        self._started = False

    def write(self, path: str, tags: dict[str, str], art: bytes | None = None) -> bool:
        """Write the AI's tags (and a cover) into the song. False: nothing
        would change."""
        self.library.check(path)
        audio = self.library.opener(path)
        now = _tags_now(read_song(path, lambda _p: audio), read_tags(audio) if audio is not None else None)
        new = changes(now, tags)
        old_art = embedded_art(audio) if audio is not None else None
        if art is not None and old_art is not None and _hash(old_art[0]) == _hash(art):
            art = None
        if not new and art is None:
            return False
        record: dict[str, Any] = {"run": self.id, "at": int(self._clock()), "path": path,
                                  "old": {k: now.get(k, "") for k in new}, "new": new}
        keep_art: bytes | None = None
        if art is not None:
            record["new_art"] = _hash(art)
            record["old_art"] = ""
            if old_art is not None:
                keep_art = old_art[0]
                ext = "png" if keep_art.startswith(PNG_MAGIC) else "jpg"
                record["old_art"] = f"{_hash(keep_art)}.{ext}"

        def before() -> None:
            if keep_art is not None:
                self._save_art(record["old_art"], keep_art)
            self._log(record)

        self.library.write_tags(path, new, art=art, before=before,
                                also=[self.undo_path, art_dir(self.undo_path)])
        return True

    def _save_art(self, name: str, data: bytes) -> None:
        folder = os.path.join(art_dir(self.undo_path), self.id)
        os.makedirs(folder, exist_ok=True)
        dest = os.path.join(folder, name)
        if os.path.exists(dest):
            return
        with open(dest + ".tmp", "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(dest + ".tmp", dest)

    def _log(self, record: dict[str, Any]) -> None:
        if not self._started:
            # A new run: keep the last KEEP_RUNS - 1 runs before it.
            records = _read_log(self.undo_path)
            runs = list(dict.fromkeys(r["run"] for r in records))
            keep = set(runs[-(KEEP_RUNS - 1):]) if KEEP_RUNS > 1 else set()
            if len(runs) > len(keep) or len(records) != _count_lines(self.undo_path):
                _write_log(self.undo_path, [r for r in records if r["run"] in keep])
            _drop_art(self.undo_path, keep | {self.id})
            self._started = True
        os.makedirs(os.path.dirname(self.undo_path) or ".", exist_ok=True)
        with open(self.undo_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())


def _hash(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()[:16]


def art_dir(undo_path: str) -> str:
    """Where a run keeps the covers it replaced: ai-undo-art/<run>/<hash>.jpg."""
    return os.path.join(os.path.dirname(undo_path) or ".", "ai-undo-art")


def _drop_art(undo_path: str, keep: set[str]) -> None:
    """Remove the kept covers of runs that are no longer in the log."""
    root = art_dir(undo_path)
    try:
        names = os.listdir(root)
    except OSError:
        return
    for name in names:
        if name not in keep:
            shutil.rmtree(os.path.join(root, name), ignore_errors=True)


def _old_art(undo_path: str, run: str, name: Any) -> bytes | None:
    """The kept cover `name` of `run`; None if it is missing (or a bad name)."""
    if not isinstance(name, str) or not re.fullmatch(r"[0-9a-f]{16}\.(jpg|png)", name) \
            or os.path.basename(run) != run:
        return None
    try:
        with open(os.path.join(art_dir(undo_path), run, name), "rb") as f:
            return f.read()
    except OSError:
        return None


def _count_lines(path: str) -> int:
    try:
        with open(path, "rb") as f:
            return sum(1 for _ in f)
    except FileNotFoundError:
        return 0


def undo_runs(undo_path: str) -> int:
    """How many runs the log can still undo."""
    return len({r["run"] for r in _read_log(undo_path)})


def undo_last(library: Library, undo_path: str,
              progress: Callable[[int, int], None] | None = None) -> dict[str, int]:
    """Put back the tags the last run changed, newest song first. A field
    changed again since (it no longer holds what the run wrote) is left as
    it is; so is a song that is gone. The run then leaves the log.
    Returns {"restored": songs, "skipped": songs, "left": runs still undoable}."""
    records = _read_log(undo_path)
    if not records:
        return {"restored": 0, "skipped": 0, "left": 0}
    last = records[-1]["run"]
    mine = [r for r in records if r["run"] == last]
    restored = skipped = 0
    for done, rec in enumerate(reversed(mine)):
        if progress is not None:
            progress(done, len(mine))
        path = rec["path"]
        try:
            library.check(path)
            audio = library.opener(path)
            now = _tags_now(read_song(path, lambda _p: audio), read_tags(audio) if audio is not None else None)
            art_now = embedded_art(audio) if audio is not None else None
        except Exception:  # noqa: BLE001 - gone or unreadable: nothing to put back
            skipped += 1
            continue
        new = rec.get("new") if isinstance(rec.get("new"), dict) else {}
        back = {k: str(v or "") for k, v in rec["old"].items()
                if k in FIELDS and not changes(now, {k: str(new.get(k, ""))})}
        back = changes(now, back) if back else {}
        art, drop = None, False
        if rec.get("new_art") and art_now is not None and _hash(art_now[0]) == rec["new_art"]:
            if rec.get("old_art"):
                art = _old_art(undo_path, last, rec["old_art"])
            else:
                drop = True
        if not back and art is None and not drop:
            skipped += 1
            continue
        library.write_tags(path, back, art=art, drop_art=drop)
        restored += 1
    if progress is not None:
        progress(len(mine), len(mine))
    rest = [r for r in records if r["run"] != last]

    def forget() -> None:
        _write_log(undo_path, rest)
        _drop_art(undo_path, {r["run"] for r in rest})

    library.write(forget, [undo_path, art_dir(undo_path)])
    return {"restored": restored, "skipped": skipped, "left": len({r["run"] for r in rest})}
