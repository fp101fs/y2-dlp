"""The music on the card, for the companion web page's Library tab.

Walks the library folders (the microSD by default), reads each song's tags
with mutagen and keeps them by file (path, size, modification time), so a
walk after the first only reads what changed. Groups artist -> album -> song,
serves a song's embedded cover (or the folder's cover.jpg), deletes songs and
writes tags. Every change to the card happens inside y2-dlp's SD write window
(sdcard.WriteWindow); the caller asks Reborn to rescan afterwards.
"""

from __future__ import annotations

import base64
import os
import threading
import time
from dataclasses import asdict, dataclass
from typing import Any, Callable, Iterable

from .sdcard import READ_ONLY_MESSAGE, WriteWindow, sd_root

AUDIO_EXTS = (".m4a", ".mp3", ".opus", ".ogg", ".oga", ".flac", ".wav", ".aac", ".m4b", ".wma", ".aiff", ".aif")
COVER_NAMES = ("cover.jpg", "cover.png", "folder.jpg", "folder.png", "front.jpg", "album.jpg")
# Folders on the card that hold no music.
SKIP_DIRS = {"Themes", "Skins", "lost+found", "System Volume Information", "LOST.DIR"}
# Skipped only at a root: /media/sd/y2-dlp holds y2-dlp's own state, while downloads land
# in /media/sd/Music/y2-dlp and are music like any other.
ROOT_SKIP_DIRS = {"y2-dlp"}
GENERIC_FOLDERS = {"music", "songs", "downloads", "y2-dlp", "sd", "internal", "audio"}
WALK_TTL = 20.0
MAX_ART = 4 * 1024 * 1024
# A song's own files beside it (same name): lyrics and a per-song cover.
SIDECAR_EXTS = (".lrc", ".jpg", ".jpeg", ".png", ".webp")


def library_roots() -> list[str]:
    env = os.environ.get("Y2_DLP_LIBRARY_ROOTS")
    if env:
        return [os.path.normpath(p) for p in env.split(os.pathsep) if p.strip()]
    roots = [os.path.normpath(os.environ.get("Y2_DLP_SDCARD_ROOT", "/media/sd"))]
    # Reborn also plays music kept in the Y2's own storage.
    if os.path.isdir("/media/internal"):
        roots.append("/media/internal")
    return roots


@dataclass
class Song:
    path: str
    title: str
    artist: str
    album: str
    album_artist: str = ""
    year: str = ""
    genre: str = ""
    track_no: int = 0
    track_count: int = 0
    duration: float = 0.0
    size: int = 0
    has_art: bool = False
    format: str = ""

    def public(self) -> dict[str, Any]:
        return asdict(self)


def _first(value: Any) -> str:
    if value is None:
        return ""
    if hasattr(value, "text"):
        value = value.text
    if isinstance(value, (list, tuple)):
        value = value[0] if value else ""
    if isinstance(value, bytes):
        value = value.decode("utf-8", "replace")
    return str(value).strip()


def _pair(value: Any) -> tuple[int, int]:
    """Track numbers: (3, 12) from MP4 tuples, "3/12" or "3"."""
    if isinstance(value, list) and value:
        value = value[0]
    if isinstance(value, tuple):
        return int(value[0] or 0), int(value[1] or 0) if len(value) > 1 else 0
    text = _first(value)
    if not text:
        return 0, 0
    head, _, tail = text.partition("/")
    try:
        return int(head or 0), int(tail or 0)
    except ValueError:
        return 0, 0


def _open(path: str) -> Any:
    import mutagen

    return mutagen.File(path)


def read_song(path: str, opener: Callable[[str], Any] = _open) -> Song:
    """A song's tags; a file mutagen cannot read is named by its file."""
    stem = os.path.splitext(os.path.basename(path))[0]
    folder = os.path.basename(os.path.dirname(path))
    artist, title = guess_artist_title(stem, folder)
    song = Song(path=path, title=title, artist=artist, album="",
                format=os.path.splitext(path)[1].lstrip(".").lower())
    try:
        song.size = os.path.getsize(path)
        audio = opener(path)
    except Exception:  # noqa: BLE001 - a broken file still lists
        return song
    if audio is None:
        return song
    info = getattr(audio, "info", None)
    song.duration = float(getattr(info, "length", 0.0) or 0.0)
    t = getattr(audio, "tags", None)
    if t is None:
        return song
    keys = set(t.keys()) if hasattr(t, "keys") else set()
    if "\xa9nam" in keys or "\xa9ART" in keys or "covr" in keys:  # MP4
        get = lambda k: _first(t.get(k))  # noqa: E731
        song.title = get("\xa9nam") or song.title
        song.artist = get("\xa9ART") or song.artist
        song.album = get("\xa9alb")
        song.album_artist = get("aART")
        song.year = get("\xa9day")[:4]
        song.genre = get("\xa9gen")
        song.track_no, song.track_count = _pair(t.get("trkn"))
        song.has_art = bool(t.get("covr"))
    elif any(k.startswith(("TIT2", "TPE1", "TALB", "APIC")) for k in keys):  # ID3
        get = lambda k: _first(t.get(k))  # noqa: E731
        song.title = get("TIT2") or song.title
        song.artist = get("TPE1") or song.artist
        song.album = get("TALB")
        song.album_artist = get("TPE2")
        song.year = get("TDRC")[:4]
        song.genre = get("TCON")
        song.track_no, song.track_count = _pair(t.get("TRCK"))
        song.has_art = any(k.startswith("APIC") for k in keys)
    else:  # Vorbis comments (Opus, Ogg, FLAC)
        low = {k.lower(): k for k in keys}
        get = lambda k: _first(t.get(low[k])) if k in low else ""  # noqa: E731
        song.title = get("title") or song.title
        song.artist = get("artist") or song.artist
        song.album = get("album")
        song.album_artist = get("albumartist") or get("album_artist")
        song.year = get("date")[:4]
        song.genre = get("genre")
        song.track_no, total = _pair(get("tracknumber"))
        song.track_count = total or _pair(get("tracktotal"))[0]
        song.has_art = "metadata_block_picture" in low or bool(getattr(audio, "pictures", None))
    return song


def guess_artist_title(stem: str, folder: str) -> tuple[str, str]:
    """Names for an untagged file: "Artist - Title" from the file name, else the folder."""
    if " - " in stem:
        artist, title = (part.strip() for part in stem.split(" - ", 1))
        if artist and title:
            return artist, title
    if folder and folder.lower() not in GENERIC_FOLDERS:
        return folder, stem
    return "Unknown Artist", stem


def _skip(name: str) -> bool:
    return name.startswith(".") or name in SKIP_DIRS


def audio_paths(roots: Iterable[str], library: Iterable[str] | None = None) -> list[str]:
    """Songs under `roots`. ROOT_SKIP_DIRS are skipped only right under a
    library root: `library` (default: the walked roots themselves), so a
    walk of /media/sd/Music still finds /media/sd/Music/y2-dlp."""
    out = []
    roots = list(roots)
    tops = {os.path.normpath(r) for r in (roots if library is None else library)}
    for root in roots:
        for here, dirs, files in os.walk(root):
            at_top = os.path.normpath(here) in tops
            dirs[:] = sorted(
                d for d in dirs if not _skip(d) and not (at_top and d in ROOT_SKIP_DIRS)
            )
            for name in files:
                if not name.startswith(".") and name.lower().endswith(AUDIO_EXTS):
                    out.append(os.path.join(here, name))
    return out


def sidecar_paths(path: str) -> list[str]:
    """Files beside a song that belong to it alone: `<name>.lrc`, `<name>.jpg` and so on."""
    folder, name = os.path.split(path)
    stem = os.path.splitext(name)[0]
    try:
        names = os.listdir(folder or ".")
    except OSError:
        return []
    return [os.path.join(folder, n) for n in names
            if os.path.splitext(n)[0] == stem and os.path.splitext(n)[1].lower() in SIDECAR_EXTS]


def inside(path: str, roots: Iterable[str]) -> bool:
    real = os.path.realpath(path)
    return any(real == os.path.realpath(r) or real.startswith(os.path.realpath(r) + os.sep) for r in roots)


class Library:
    """The songs on the card, re-read when they change."""

    def __init__(
        self,
        roots: list[str] | None = None,
        opener: Callable[[str], Any] = _open,
        clock: Callable[[], float] = time.monotonic,
        window_fn: Callable[[], Any] = WriteWindow,
    ) -> None:
        self.roots = roots or library_roots()
        self._opener = opener
        self._clock = clock
        self._window_fn = window_fn
        self._lock = threading.Lock()
        self._songs: dict[str, tuple[tuple[int, float], Song]] = {}
        self._walked_at: float | None = None

    # -- reading ---------------------------------------------------------
    def songs(self, refresh: bool = False) -> list[Song]:
        with self._lock:
            now = self._clock()
            if refresh or self._walked_at is None or now - self._walked_at > WALK_TTL:
                self._walk()
                self._walked_at = now
            return [s for _, s in self._songs.values()]

    def _walk(self) -> None:
        seen: dict[str, tuple[tuple[int, float], Song]] = {}
        for path in audio_paths(r for r in self.roots if os.path.isdir(r)):
            try:
                st = os.stat(path)
            except OSError:
                continue
            key = (st.st_size, st.st_mtime)
            old = self._songs.get(path)
            seen[path] = old if old and old[0] == key else (key, read_song(path, self._opener))
        self._songs = seen

    def invalidate(self) -> None:
        with self._lock:
            self._walked_at = None

    def grouped(self, query: str = "") -> dict[str, Any]:
        """Artists (A-Z) with their albums and songs; `query` keeps the songs
        whose title, artist or album holds it."""
        q = query.strip().casefold()
        artists: dict[str, dict[str, list[Song]]] = {}
        for s in self.songs():
            if q and q not in f"{s.title}\n{s.artist}\n{s.album}\n{s.album_artist}".casefold():
                continue
            name = s.album_artist or s.artist or "Unknown Artist"
            artists.setdefault(name, {}).setdefault(s.album or "", []).append(s)
        out = []
        total = 0
        for name in sorted(artists, key=lambda n: (n.casefold().removeprefix("the "), n)):
            albums = []
            for album in sorted(artists[name], key=lambda a: (a == "", a.casefold())):
                songs = sorted(artists[name][album], key=lambda s: (s.track_no or 999, s.title.casefold()))
                total += len(songs)
                albums.append({
                    "name": album or "Singles",
                    "year": next((s.year for s in songs if s.year), ""),
                    "art": next((s.path for s in songs if s.has_art), songs[0].path),
                    "songs": [s.public() for s in songs],
                })
            out.append({"name": name, "albums": albums})
        return {"artists": out, "count": total, "space": self.space()}

    def song(self, path: str) -> Song:
        self._check(path)
        return read_song(path, self._opener)

    def space(self) -> dict[str, int]:
        for root in self.roots:
            try:
                st = os.statvfs(root)
            except OSError:
                continue
            total = st.f_blocks * st.f_frsize
            free = st.f_bavail * st.f_frsize
            return {"total": total, "free": free, "used": total - free}
        return {"total": 0, "free": 0, "used": 0}

    def check(self, path: str) -> None:
        """Raise ValueError unless `path` is a song file in the library."""
        self._check(path)

    def _check(self, path: str) -> None:
        if not path or not path.lower().endswith(AUDIO_EXTS) or not inside(path, self.roots):
            raise ValueError("Not a song in the library")
        if not os.path.isfile(path):
            raise ValueError("That file is gone")

    # -- covers ------------------------------------------------------------
    def art(self, path: str) -> tuple[bytes, str] | None:
        """The song's cover: embedded, else a cover picture in its folder."""
        self._check(path)
        try:
            audio = self._opener(path)
        except Exception:  # noqa: BLE001
            audio = None
        found = embedded_art(audio) if audio is not None else None
        if found:
            return found
        folder = os.path.dirname(path)
        try:
            names = {n.lower(): n for n in os.listdir(folder)}
        except OSError:
            return None
        for want in COVER_NAMES:
            if want in names:
                full = os.path.join(folder, names[want])
                if os.path.getsize(full) <= MAX_ART:
                    with open(full, "rb") as f:
                        return f.read(), "image/png" if want.endswith(".png") else "image/jpeg"
        return None

    # -- changes -------------------------------------------------------------
    def _write(self, change: Callable[[], Any], paths: list[str]) -> Any:
        """Make a change; the card is opened for writing when it touches the card."""
        window = self._window_fn() if any(inside(p, [sd_root()]) for p in paths) else None
        if window is not None:
            ok, err = window.open()
            if not ok:
                raise PermissionError(err or READ_ONLY_MESSAGE)
        try:
            return change()
        finally:
            if window is not None:
                window.close()
            self.invalidate()

    def delete(self, paths: list[str], sidecars: bool = False) -> int:
        """Delete songs (and folders left empty by it). Returns how many.
        With `sidecars`, also the song's own lyrics and cover beside it."""
        for p in paths:
            self._check(p)

        def change() -> int:
            n = 0
            for p in paths:
                os.remove(p)
                n += 1
                if sidecars:
                    for extra in sidecar_paths(p):
                        try:
                            os.remove(extra)
                        except OSError:
                            pass
                folder = os.path.dirname(p)
                # Leave no empty album/artist folders behind (never a root).
                while folder and not any(os.path.realpath(folder) == os.path.realpath(r) for r in self.roots):
                    try:
                        leftovers = [x for x in os.listdir(folder) if not x.lower().startswith(("cover.", "folder."))]
                        if leftovers:
                            break
                        for extra in os.listdir(folder):
                            os.remove(os.path.join(folder, extra))
                        os.rmdir(folder)
                    except OSError:
                        break
                    folder = os.path.dirname(folder)
            return n

        return self._write(change, paths)

    @property
    def opener(self) -> Callable[[str], Any]:
        return self._opener

    def write(self, change: Callable[[], Any], paths: list[str]) -> Any:
        """Run `change`, with the card open for writing if a path is on it."""
        return self._write(change, paths)

    def write_tags(self, path: str, fields: dict[str, Any], art: bytes | None = None,
                   before: Callable[[], Any] | None = None, also: Iterable[str] = (),
                   drop_art: bool = False) -> Song:
        """Write title, artist, album, album artist, year, genre and track
        number (and a JPEG or PNG cover) into the song. Only the fields given
        change; `drop_art` removes the embedded cover instead.
        `before` runs first in the same write window (the card is opened for it
        too when a path in `also` is on it); if it raises, nothing is written."""
        self._check(path)
        if art is not None and (len(art) > MAX_ART or not art.startswith((JPEG_MAGIC, PNG_MAGIC))):
            raise ValueError("The cover must be a JPEG or PNG of at most 4 MB")

        def change() -> Song:
            audio = self._opener(path)
            if audio is None:
                raise ValueError("Unsupported audio file")
            if before is not None:
                before()
            if getattr(audio, "tags", None) is None:
                audio.add_tags()
            apply_tags(audio, fields, art)
            if drop_art:
                remove_art(audio)
            audio.save()
            return read_song(path, self._opener)

        return self._write(change, [path, *also])


# --- tag formats ---------------------------------------------------------------
def embedded_art(audio: Any) -> tuple[bytes, str] | None:
    t = getattr(audio, "tags", None)
    pictures = getattr(audio, "pictures", None)  # FLAC
    if pictures:
        return bytes(pictures[0].data), pictures[0].mime or "image/jpeg"
    if t is None or not hasattr(t, "keys"):
        return None
    keys = list(t.keys())
    if "covr" in keys and t["covr"]:
        cover = t["covr"][0]
        fmt = getattr(cover, "imageformat", 13)
        return bytes(cover), "image/png" if fmt == 14 else "image/jpeg"
    for k in keys:
        if k.startswith("APIC"):
            frame = t[k]
            return bytes(frame.data), frame.mime or "image/jpeg"
    low = {k.lower(): k for k in keys}
    if "metadata_block_picture" in low:
        from mutagen.flac import Picture

        try:
            pic = Picture(base64.b64decode(_first(t[low["metadata_block_picture"]])))
            return bytes(pic.data), pic.mime or "image/jpeg"
        except Exception:  # noqa: BLE001
            return None
    return None


JPEG_MAGIC = b"\xff\xd8"
PNG_MAGIC = b"\x89PNG"


def _mime(art: bytes) -> str:
    return "image/png" if art.startswith(PNG_MAGIC) else "image/jpeg"


def remove_art(audio: Any) -> None:
    """Remove the embedded cover (all of them)."""
    if hasattr(audio, "clear_pictures"):
        audio.clear_pictures()
    t = getattr(audio, "tags", None)
    if t is None or not hasattr(t, "keys"):
        return
    if hasattr(t, "delall"):  # ID3
        t.delall("APIC")
        return
    for k in list(t.keys()):
        if k == "covr" or k.lower() == "metadata_block_picture":
            del t[k]


TAG_FIELDS = ("title", "artist", "album", "album_artist", "year", "genre", "track_no")


def apply_tags(audio: Any, fields: dict[str, Any], art: bytes | None) -> None:
    from .retag import _kind

    vals = {k: str(fields.get(k) or "").strip() for k in TAG_FIELDS if k in fields}
    if "track_no" in vals and vals["track_no"] and not vals["track_no"].split("/")[0].isdigit():
        raise ValueError("Track number must be a number")
    if "year" in vals and vals["year"] and not (vals["year"][:4].isdigit()):
        raise ValueError("Year must be a year, like 1997")
    kind = _kind(audio)
    t = audio.tags
    if kind == "mp4":
        names = {"title": "\xa9nam", "artist": "\xa9ART", "album": "\xa9alb", "album_artist": "aART",
                 "year": "\xa9day", "genre": "\xa9gen"}
        for k, key in names.items():
            if k in vals:
                if vals[k]:
                    t[key] = [vals[k]]
                elif key in t:
                    del t[key]
        if "track_no" in vals:
            if vals["track_no"]:
                n, total = _pair(vals["track_no"])
                t["trkn"] = [(n, total)]
            elif "trkn" in t:
                del t["trkn"]
        if art:
            from mutagen.mp4 import MP4Cover

            fmt = MP4Cover.FORMAT_PNG if art.startswith(PNG_MAGIC) else MP4Cover.FORMAT_JPEG
            t["covr"] = [MP4Cover(art, imageformat=fmt)]
    elif kind == "id3":
        from mutagen import id3

        frames = {"title": id3.TIT2, "artist": id3.TPE1, "album": id3.TALB, "album_artist": id3.TPE2,
                  "year": id3.TDRC, "genre": id3.TCON, "track_no": id3.TRCK}
        for k, frame in frames.items():
            if k in vals:
                t.delall(frame.__name__)
                if vals[k]:
                    t.add(frame(encoding=3, text=[vals[k]]))
        if art:
            t.delall("APIC")
            t.add(id3.APIC(encoding=3, mime=_mime(art), type=3, desc="Cover", data=art))
    elif kind == "vorbis":
        names = {"title": "title", "artist": "artist", "album": "album", "album_artist": "albumartist",
                 "year": "date", "genre": "genre", "track_no": "tracknumber"}
        for k, key in names.items():
            if k in vals:
                if vals[k]:
                    t[key] = [vals[k]]
                elif key in t:
                    del t[key]
        if art:
            from mutagen.flac import Picture

            pic = Picture()
            pic.type = 3
            pic.mime = _mime(art)
            pic.data = art
            if hasattr(audio, "add_picture"):  # FLAC keeps pictures in their own block
                audio.clear_pictures()
                audio.add_picture(pic)
            else:
                t["metadata_block_picture"] = [base64.b64encode(pic.write()).decode("ascii")]
    else:
        raise ValueError("Unsupported tag format")


__all__ = ["Library", "Song", "read_song", "apply_tags", "embedded_art", "library_roots"]
