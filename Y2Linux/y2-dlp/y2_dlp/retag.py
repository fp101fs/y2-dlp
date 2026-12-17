"""`y2-dlp retag`: bring older downloads in line with today's tags.

Before 0.2.2 yt-dlp's --embed-metadata tagged an ordinary YouTube upload with
the uploader's *channel* as artist and the video title as title, and y2-dlp
filed it under `<output_dir>/<channel>/<video title>.<ext>`. 0.2.2 tagged it
with the video title as artist and track. 0.2.3 (y2_dlp/metadata.py) splits a
title written "Artist - Song" into artist and song (plus album for a full
album upload) and keeps the video title for both only when it can't.

A file is a candidate only if:

- it sits directly in a folder of the output directory (`<folder>/<file>`);
- its comment/purl is a YouTube URL (it came from y2-dlp/yt-dlp);
- its title tag is still the video title (the file name, as yt-dlp writes
  it), and its one artist is that title (0.2.2) or the folder name, i.e. the
  channel (before 0.2.2; exFAT folder names ignore case);
- it has no album, album artist or "Provided to YouTube by" description:
  YouTube Music tracks keep their real tags.

A file whose tags already are what the rules make of its file name is done,
so running it again changes nothing. Artist, title, album and album artist
change; cover art and every other tag stay, and files are neither moved nor
renamed.

`--online` (0.2.4) also looks each of these files (to retag or done) up on
iTunes as new downloads are (y2_dlp/lookup.py), using the file's own length
for the match. A match writes artist, title, album, album artist, year,
genre, track and disc number and square cover art; no match leaves the title
rules' tags. A matched song has an album, so later runs leave it alone. A
full-album upload (0.2.5) is looked up as an album: a match writes artist,
album (and the title, the album's name), album artist, year, genre and cover;
once its tags read as the match, later runs leave it alone too.
"""

from __future__ import annotations

import base64
import os
import re
import shutil
import sys
import time
from dataclasses import dataclass, field
from typing import Any, Iterable, TextIO

from .lookup import Found, Lookup, LookupFailed, RateLimited
from .metadata import Split, upload_tags

AUDIO_EXTENSIONS = (".m4a", ".opus", ".ogg", ".mp3")
YOUTUBE_URL = re.compile(r"^https?://([a-z0-9-]+\.)?(youtube\.com|youtu\.be)/", re.IGNORECASE)
YT_MUSIC_DESCRIPTION = "provided to youtube by"

# yt-dlp's sanitize_filename (not --restrict-filenames) for these characters.
_FILENAME_CHARS = {c: chr(ord(c) + 0xFEE0) for c in '"*:<>?|'}
_FILENAME_CHARS.update({"/": "\u29f8", "\\": "\u29f9", "\n": " "})

# Actions, in the order they are listed.
RETAG, DONE, KEEP, SKIP = "retag", "done", "keep", "skip"
ORDER = (RETAG, DONE, KEEP, SKIP)


@dataclass
class Tags:
    """The tags the rules look at, format-neutral."""

    artists: list[str] = field(default_factory=list)
    title: str = ""
    album: str = ""
    album_artist: str = ""
    url: str = ""
    description: str = ""
    year: str = ""


@dataclass
class Plan:
    path: str
    rel: str
    action: str
    reason: str
    old: Split | None = None
    new: Split | None = None
    found: Found | None = None  # iTunes match (--online)
    note: str = ""  # why --online found nothing


def as_folder_name(name: str) -> str:
    """`name` as yt-dlp would write it as a folder name."""
    out = []
    for ch in name:
        if ch in _FILENAME_CHARS:
            out.append(_FILENAME_CHARS[ch])
        elif ord(ch) < 32 or ord(ch) == 127:
            continue
        else:
            out.append(ch)
    return "".join(out).strip()


_FROM_FILENAME = {v: k for k, v in _FILENAME_CHARS.items() if k != "\n"}


def _norm(text: str) -> str:
    return as_folder_name(text).casefold()


def _same_folder(artist: str, folder: str) -> bool:
    folder = folder.strip().casefold()
    return folder in (artist.strip().casefold(), _norm(artist))


def video_title(stem: str) -> str:
    """The video title a y2-dlp file name came from (yt-dlp's characters undone)."""
    return "".join(_FROM_FILENAME.get(ch, ch) for ch in stem)


def _current(tags: Tags) -> Split:
    return Split(", ".join(tags.artists), tags.title, tags.album)


def _matches(tags: Tags, want: Split) -> bool:
    return (
        len(tags.artists) == 1
        and _norm(tags.artists[0]) == _norm(want.artist)
        and _norm(tags.title) == _norm(want.track)
        and _norm(tags.album) == _norm(want.album)
        and _norm(tags.album_artist) == (_norm(want.artist) if want.album else "")
    )


def classify(tags: Tags | None, folder: str, stem: str) -> tuple[str, str, Split | None]:
    """(action, reason, new tags) for the file `<folder>/<stem>.<ext>`."""
    if tags is None:
        return SKIP, "no tags", None
    if not folder:
        return SKIP, "not in an artist/channel folder", None
    if not tags.title:
        return SKIP, "no title tag", None
    if not YOUTUBE_URL.match(tags.url):
        return SKIP, "no YouTube URL in comment/purl (not a y2-dlp download)", None
    if _matches(tags, upload_tags(video_title(stem))):
        return DONE, "already tagged by the current rules", None
    if tags.album or tags.album_artist:
        what = f"album {tags.album!r}" if tags.album else f"album artist {tags.album_artist!r}"
        return KEEP, f"has an {what}: YouTube Music track or matched online", None
    if tags.description.lstrip().casefold().startswith(YT_MUSIC_DESCRIPTION):
        return KEEP, "YouTube Music track (auto-generated 'Provided to YouTube by')", None
    if _norm(tags.title) != stem.strip().casefold():
        return KEEP, "title is not the video title (edited by hand?)", None
    if len(tags.artists) != 1:
        return KEEP, f"{len(tags.artists)} artists, expected one", None
    artist = tags.artists[0]
    if artist == tags.title:
        reason = "0.2.2 tags: video title as artist"
    elif _same_folder(artist, folder):
        reason = "before 0.2.2: channel as artist"
    else:
        return KEEP, f"artist {artist!r} is neither the title nor the folder {folder!r}", None
    want = upload_tags(tags.title)
    if _matches(tags, want):
        return DONE, "already tagged by the current rules", None
    return RETAG, reason, want


# --- formats -----------------------------------------------------------------


def _texts(value: Any) -> list[str]:
    if value is None:
        return []
    if hasattr(value, "text"):  # ID3 frame
        value = value.text
    if isinstance(value, (str, bytes)):
        value = [value]
    out = []
    for v in value:
        v = v.decode("utf-8", "replace") if isinstance(v, bytes) else str(v)
        if v.strip():
            out.append(v.strip())
    return out


def _first(value: Any) -> str:
    texts = _texts(value)
    return texts[0] if texts else ""


def _kind(audio: Any) -> str:
    from mutagen.id3 import ID3
    from mutagen.mp4 import MP4Tags

    tags = getattr(audio, "tags", None)
    if isinstance(tags, MP4Tags):
        return "mp4"
    if isinstance(tags, ID3):
        return "id3"
    if tags is not None and hasattr(tags, "keys") and hasattr(tags, "vendor"):
        return "vorbis"
    return ""


def read_tags(audio: Any) -> Tags | None:
    """Tags from a mutagen file (MP4, Ogg Opus/Vorbis, MP3)."""
    if audio is None or getattr(audio, "tags", None) is None:
        return None
    t = audio.tags
    kind = _kind(audio)
    if kind == "mp4":
        return Tags(
            artists=_texts(t.get("\xa9ART")),
            title=_first(t.get("\xa9nam")),
            album=_first(t.get("\xa9alb")),
            album_artist=_first(t.get("aART")),
            url=_first(t.get("\xa9cmt")),
            description=_first(t.get("ldes")) or _first(t.get("desc")),
            year=_first(t.get("\xa9day")),
        )
    if kind == "vorbis":
        return Tags(
            artists=_texts(t.get("artist")),
            title=_first(t.get("title")),
            album=_first(t.get("album")),
            album_artist=_first(t.get("albumartist")) or _first(t.get("album_artist")),
            url=_first(t.get("purl")) or _first(t.get("comment")),
            description=_first(t.get("description")) or _first(t.get("synopsis")),
            year=_first(t.get("date")),
        )
    if kind == "id3":
        url = _first(t.get("TXXX:purl"))
        if not url:
            for frame in t.getall("COMM"):
                url = _first(frame)
                if url:
                    break
        return Tags(
            artists=_texts(t.get("TPE1")),
            title=_first(t.get("TIT2")),
            album=_first(t.get("TALB")),
            album_artist=_first(t.get("TPE2")),
            url=url,
            description=_first(t.get("TXXX:description")) or _first(t.get("TXXX:synopsis")),
            year=_first(t.get("TDRC")),
        )
    return None


def set_tags(audio: Any, want: Split, album_artist: str | None = None) -> None:
    """Write artist, title, album and album artist (default: the artist when
    there is an album); everything else (cover art too) stays. An empty album
    removes album and album artist."""
    t = audio.tags
    kind = _kind(audio)
    if album_artist is None or not want.album:
        album_artist = want.artist if want.album else ""
    if kind == "mp4":
        keys = {"\xa9ART": want.artist, "\xa9nam": want.track, "\xa9alb": want.album, "aART": album_artist}
    elif kind == "vorbis":
        if "artists" in t:
            del t["artists"]
        if "album_artist" in t:
            del t["album_artist"]
        keys = {"artist": want.artist, "title": want.track, "album": want.album, "albumartist": album_artist}
    elif kind == "id3":
        from mutagen.id3 import TALB, TIT2, TPE1, TPE2

        frames = {"TPE1": TPE1, "TIT2": TIT2, "TALB": TALB, "TPE2": TPE2}
        values = {"TPE1": want.artist, "TIT2": want.track, "TALB": want.album, "TPE2": album_artist}
        for key, value in values.items():
            t.delall(key)
            if value:
                t.add(frames[key](encoding=3, text=[value]))
        return
    else:
        raise ValueError("unsupported tag format")
    for key, value in keys.items():
        if value:
            t[key] = [value]
        elif key in t:
            del t[key]


def _number(n: int, total: int) -> str:
    return f"{n}/{total}" if total else str(n)


def set_extras(audio: Any, found: Found, art: bytes | None) -> None:
    """Year, genre, track and disc number and (if given) the JPEG cover, which
    replaces the old one. Values iTunes did not give are left as they are."""
    t = audio.tags
    kind = _kind(audio)
    if kind == "mp4":
        from mutagen.mp4 import MP4Cover

        if found.year:
            t["\xa9day"] = [found.year]
        if found.genre:
            t["\xa9gen"] = [found.genre]
        if found.track_no:
            t["trkn"] = [(found.track_no, found.track_count)]
        if found.disc_no:
            t["disk"] = [(found.disc_no, found.disc_count)]
        if art:
            t["covr"] = [MP4Cover(art, imageformat=MP4Cover.FORMAT_JPEG)]
    elif kind == "vorbis":
        values = {
            "date": found.year,
            "genre": found.genre,
            "tracknumber": str(found.track_no) if found.track_no else "",
            "tracktotal": str(found.track_count) if found.track_no and found.track_count else "",
            "discnumber": str(found.disc_no) if found.disc_no else "",
            "disctotal": str(found.disc_count) if found.disc_no and found.disc_count else "",
        }
        for key, value in values.items():
            if value:
                t[key] = [value]
        if art:
            from mutagen.flac import Picture

            pic = Picture()
            pic.type = 3  # front cover
            pic.mime = "image/jpeg"
            pic.data = art
            for key in ("coverart", "coverartmime"):
                if key in t:
                    del t[key]
            t["metadata_block_picture"] = [base64.b64encode(pic.write()).decode("ascii")]
    elif kind == "id3":
        from mutagen.id3 import APIC, TCON, TDRC, TPOS, TRCK

        frames = {
            "TDRC": (TDRC, found.year),
            "TCON": (TCON, found.genre),
            "TRCK": (TRCK, _number(found.track_no, found.track_count) if found.track_no else ""),
            "TPOS": (TPOS, _number(found.disc_no, found.disc_count) if found.disc_no else ""),
        }
        for key, (frame, value) in frames.items():
            if value:
                t.delall(key)
                t.add(frame(encoding=3, text=[value]))
        if art:
            t.delall("APIC")
            t.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=art))
    else:
        raise ValueError("unsupported tag format")


def _found_split(found: Found) -> Split:
    return Split(found.artist, found.track, found.album)


def _written(tags: Tags | None, found: Found) -> bool:
    """`tags` read back after writing `found`."""
    return (
        tags is not None
        and tags.artists == [found.artist]
        and tags.title == found.track
        and tags.album == found.album
        and tags.album_artist == (found.album_artist if found.album else "")
    )


def _open(path: str) -> Any:
    import mutagen

    return mutagen.File(path)


# --- planning and applying -----------------------------------------------------


def audio_files(root: str) -> list[tuple[str, str]]:
    """(path, folder name) of the audio files directly inside root's folders."""
    found = []
    try:
        folders = [e for e in os.scandir(root) if e.is_dir(follow_symlinks=False)]
    except OSError:
        return []
    for folder in sorted(folders, key=lambda e: e.name.casefold()):
        if folder.name.startswith("."):
            continue
        try:
            entries = sorted(os.scandir(folder.path), key=lambda e: e.name.casefold())
        except OSError:
            continue
        for entry in entries:
            if (
                entry.is_file(follow_symlinks=False)
                and not entry.name.startswith(".")
                and entry.name.lower().endswith(AUDIO_EXTENSIONS)
            ):
                found.append((entry.path, folder.name))
    return found


def _stem(path: str) -> str:
    return os.path.splitext(os.path.basename(path))[0]


class Online:
    """iTunes lookups for retag: on Apple's rate limit wait a minute and try
    again; after RATE_LIMIT_STRIKES in a row stop looking up."""

    RATE_LIMIT_WAIT = 60.0
    RATE_LIMIT_STRIKES = 2

    def __init__(self, lookup: Lookup | None = None, sleep=time.sleep) -> None:
        self.lookup = lookup or Lookup()
        self.sleep = sleep
        self.stopped = ""

    def find(self, video: str, channel: str, duration: float | None) -> tuple[Found | None, str]:
        strikes = 0
        while not self.stopped:
            try:
                return self.lookup.find(video, channel, duration)
            except RateLimited as exc:
                strikes += 1
                if strikes >= self.RATE_LIMIT_STRIKES:
                    self.stopped = f"stopped: Apple's rate limit ({exc})"
                    break
                self.sleep(self.RATE_LIMIT_WAIT)
            except LookupFailed as exc:
                return None, f"lookup failed: {exc}"
        return None, self.stopped


def _duration(audio: Any) -> float | None:
    length = getattr(getattr(audio, "info", None), "length", None)
    return float(length) if isinstance(length, (int, float)) and length > 0 else None


def _plan_online(p: Plan, audio: Any, tags: Tags, folder: str, stem: str, online: Online) -> None:
    """Turn a file the title rules handle (retag or done) into an iTunes match."""
    if p.action not in (RETAG, DONE):
        return
    found, why = online.find(video_title(stem), folder, _duration(audio))
    if found is None:
        p.note = f"no iTunes match: {why}"
        return
    if p.action == DONE and _written(tags, found) and tags.year == found.year:
        p.reason = "already matched on iTunes"
        return
    p.reason = "matched on iTunes" if p.action == DONE else f"{p.reason}; matched on iTunes"
    p.action, p.found, p.new = RETAG, found, _found_split(found)


def plan_file(path: str, folder: str, root: str, opener=_open, online: Online | None = None) -> Plan:
    rel = os.path.relpath(path, root)
    try:
        audio = opener(path)
        tags = read_tags(audio)
    except Exception as exc:  # mutagen raises many types for broken files
        return Plan(path, rel, SKIP, f"unreadable: {exc}")
    action, reason, want = classify(tags, folder, _stem(path))
    p = Plan(path, rel, action, reason, _current(tags) if tags else None, want)
    if online is not None and tags is not None:
        _plan_online(p, audio, tags, folder, _stem(path), online)
    return p


def plan(root: str, opener=_open, online: Online | None = None, progress=None) -> list[Plan]:
    files = audio_files(root)
    plans = []
    for i, (p, folder) in enumerate(files, 1):
        plans.append(plan_file(p, folder, root, opener, online))
        if progress is not None:
            progress(i, len(files))
    return plans


def temp_path(path: str) -> str:
    """Hidden, non-audio name next to `path` (Reborn and `retag` skip it)."""
    head, name = os.path.split(path)
    return os.path.join(head, f".{name}.y2-retag.tmp")


def _fsync(path: str) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def retag_file(
    path: str, folder: str, opener=_open, found: Found | None = None, art: bytes | None = None
) -> str:
    """Retag one file safely; '' on success (or nothing to do), else the error.

    yt-dlp's m4a files put `moov` first with 8 bytes of padding, so a longer
    artist makes mutagen shift the whole audio stream: done in place, a power
    loss would leave a broken file. The new tags are written to a copy beside
    it, read back, synced, and only then renamed over the original (same
    name, same folder). An interruption leaves the original as it was.
    """
    tmp = temp_path(path)
    try:
        shutil.copyfile(path, tmp)
        audio = opener(tmp)
        tags = read_tags(audio)
        action, reason, want = classify(tags, folder, _stem(path))
        if found is not None:
            if action not in (RETAG, DONE) or bool((want or _current(tags)).album) != found.whole_album:
                return f"changed since the dry run: {reason}"
            set_tags(audio, _found_split(found), album_artist=found.album_artist)
            set_extras(audio, found, art)
            audio.save()
            if not _written(read_tags(opener(tmp)), found):
                return "tags did not read back as written"
        else:
            if action != RETAG:
                return "" if action == DONE else f"changed since the dry run: {reason}"
            assert want is not None
            set_tags(audio, want)
            audio.save()
            check = read_tags(opener(tmp))
            if check is None or not _matches(check, want):
                return "tags did not read back as written"
        _fsync(tmp)
        os.replace(tmp, path)
        return ""
    except Exception as exc:  # mutagen and the card raise many types
        return str(exc) or type(exc).__name__
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def apply_plan(
    plans: Iterable[Plan], root: str, opener=_open, lookup: Lookup | None = None
) -> list[tuple[Plan, str]]:
    """Retag every RETAG plan. Each file is read and classified again right
    before it is written. Returns (plan, error) for each failure."""
    failures = []
    for p in plans:
        if p.action != RETAG:
            continue
        art = None
        if p.found is not None and p.found.artwork_url:
            try:
                art = (lookup or Lookup()).artwork(p.found.artwork_url)
            except LookupFailed as exc:
                failures.append((p, f"cover art download failed: {exc}"))
                continue
        folder = os.path.basename(os.path.dirname(p.path))
        error = retag_file(p.path, folder, opener, p.found, art)
        if error:
            failures.append((p, error))
    return failures


def _write_found(found: Found, out: TextIO) -> None:
    extras = [
        ("year", found.year),
        ("genre", found.genre),
        ("track", _number(found.track_no, found.track_count) if found.track_no else ""),
        ("cover", "square album art" if found.artwork_url else ""),
    ]
    for name, value in extras:
        if value:
            out.write(f"         {name + ':':<8}{value}\n")


def format_plans(plans: list[Plan], out: TextIO) -> None:
    for action in ORDER:
        for p in (p for p in plans if p.action == action):
            out.write(f"{action:<6} {p.rel}\n")
            if action == RETAG and p.old and p.new:
                out.write(f"         {p.reason}\n")
                for name, old, new in zip(("artist", "title", "album"), p.old, p.new):
                    if old != new:
                        out.write(f"         {name + ':':<8}{old!r} -> {new!r}\n")
                if p.found is not None:
                    _write_found(p.found, out)
            else:
                out.write(f"         {p.reason}\n")
            if p.note:
                out.write(f"         {p.note}\n")
    counts = {a: sum(1 for p in plans if p.action == a) for a in ORDER}
    matched = sum(1 for p in plans if p.found is not None)
    online = f" ({matched} matched on iTunes)" if any(p.found or p.note for p in plans) else ""
    out.write(
        f"\n{counts[RETAG]} to retag{online}, {counts[DONE]} already done, "
        f"{counts[KEEP]} kept as they are, {counts[SKIP]} skipped "
        f"({len(plans)} audio files)\n"
    )


def _import_mutagen() -> str:
    """'' when mutagen imports (the image ships it; SSH installs add pylib)."""
    try:
        import mutagen  # noqa: F401
    except ImportError:
        from .runner import DATA_PYLIB

        if os.path.isdir(DATA_PYLIB) and DATA_PYLIB not in sys.path:
            sys.path.append(DATA_PYLIB)
        try:
            import mutagen  # noqa: F401,F811
        except ImportError:
            return "mutagen is not installed"
    return ""


def _progress(out: TextIO):
    def report(done: int, total: int) -> None:
        if done == total or done % 25 == 0:
            out.write(f"  looked up {done}/{total}\n")
            out.flush()

    return report


def run(root: str, apply: bool, out: TextIO = sys.stdout, online: bool = False) -> int:
    err = _import_mutagen()
    if err:
        out.write(f"y2-dlp retag: {err}\n")
        return 1
    if not os.path.isdir(root):
        out.write(f"y2-dlp retag: {root} not found\n")
        return 1

    from .workload import WorkloadLease

    lookup = Lookup() if online else None
    if lookup is not None:
        # Minutes of network on a big card: keep the player awake meanwhile.
        out.write(
            "Looking files up on iTunes: about 3 s per new search (Apple allows ~20 a minute), "
            "cached searches are instant.\n"
        )
        out.flush()
        with WorkloadLease():
            plans = plan(root, online=Online(lookup), progress=_progress(out))
        out.write("\n")
    else:
        plans = plan(root)
    out.write(f"{'Retagging' if apply else 'Dry run for'} {root}\n\n")
    format_plans(plans, out)
    todo = [p for p in plans if p.action == RETAG]
    if not apply:
        if todo:
            again = "y2-dlp retag --online --apply" if online else "y2-dlp retag --apply"
            out.write(f"Nothing written. Run `{again}` to write these tags.\n")
        return 0
    if not todo:
        out.write("Nothing to write.\n")
        return 0

    from .sdcard import WriteWindow

    window = WriteWindow()
    ok, why = window.open()
    if not ok:
        out.write(f"y2-dlp retag: {why}\n")
        return 1
    try:
        with WorkloadLease():
            failures = apply_plan(todo, root, lookup=lookup)
            os.sync()
    finally:
        window.close()
    for p, why in failures:
        out.write(f"FAILED {p.rel}: {why}\n")
    out.write(f"Retagged {len(todo) - len(failures)} of {len(todo)} files.\n")
    if len(todo) > len(failures):
        out.write("In Reborn, run Scan for Music to show the new tags.\n")
    return 1 if failures else 0
