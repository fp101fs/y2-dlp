"""Online tags for ordinary uploads: Apple's iTunes Search API (0.2.4).

The title rules in metadata.py get the artist and song out of "Artist - Song"
titles, but they can't know the album, year, genre or track number, can't
fix a shortened artist ("Rick" for Rick Astley), and the cover art they leave
is a 16:9 video frame. One iTunes search (free, no key) returns all of that
plus square album art.

A wrong match is worse than none, so a result is used only when all of these
hold, else the title rules' tags stay as they are:

- its length is within DURATION_SLACK seconds of the audio's, or, for an
  official music video ("(Official Video)", "Official Music Video", ...),
  within MUSIC_VIDEO_SLACK of the album take's: videos add intros and outros
  or are edits ("Take On Me" 244 s vs 228.5 s, "Sweet Child O' Mine" 303 s vs
  356 s). In that wider window a track from a live album ("Live",
  "Unplugged", "In Concert") is not used, as live albums often name tracks
  without "(Live)";
- its song name is the title's, ignoring case, punctuation, accents and
  version notes ("(Remastered 2009)", "feat. X"): a "(Live)" or "(Remix)" on
  one side and not the other is a different recording, so no match;
- the artist agrees: for an "Artist - Song" title the title's artist words are
  all in the result's artist or the other way round ("Rick" ~ "Rick Astley");
  for a title without a dash the channel is the artist ("RickAstleyVEVO",
  "Rick Astley - Topic") or the title is the artist and song name together.

Of the results that pass, the original album wins over a single, an EP or a
compilation ("Greatest Hits", "Various Artists"), then the earliest year, then
an album not named after the artist (a best-of like Nirvana's "Nirvana"), then
the plain album over a deluxe edition. "Remaster(ed)" notes are dropped from
song and album names.
A full-album upload ("Artist - Album (Full Album)", 0.2.5) is looked up as an
album instead. Apple's album search misses many albums ("Korn Life Is
Peachy": no results), so it is a song search for the artist and album name,
and a result counts for its album: the album name must be the upload's
(ignoring remaster, deluxe, anniversary and similar notes and years, as there
is no length to compare), the artist exactly the same ("Korn", not "Korn
Tribute Band"), and singles and EPs don't count; the original album first as
above. A match sets album, album artist, year, genre and the square cover;
the file stays one file, titled after the album.
YouTube Music tracks (real artist/track metadata) are never looked up.

Searches are cached in CACHE_PATH (on /data, writable while the microSD is
protected) for CACHE_DAYS, and spaced MIN_INTERVAL apart: Apple allows about
20 searches a minute. Any network error means no match, never a failure.
"""

from __future__ import annotations

import json
import os
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

from . import __version__
from .metadata import clean_title, is_music_track, split_title

SEARCH_URL = "https://itunes.apple.com/search"
CACHE_PATH = "/data/y2-dlp/itunes-cache.json"
CACHE_DAYS = 30
CACHE_MAX_ENTRIES = 5000
TIMEOUT = 10.0
MIN_INTERVAL = 3.2  # seconds between searches (~20/min)
DURATION_SLACK = 5.0  # seconds: same recording, give or take silence
MUSIC_VIDEO_SLACK = 0.20  # of the album take's length, for official music videos
ARTWORK_SIZE = 600
USER_AGENT = f"y2-dlp/{__version__} (Innioasis Y2 music downloader)"
ONLINE_ENV = "Y2_DLP_ONLINE_TAGS"  # "0" turns lookups off (set by runner.py)

# The fields of a search result we keep (and cache).
_FIELDS = (
    "artistName", "trackName", "collectionName", "collectionArtistName",
    "trackTimeMillis", "releaseDate", "primaryGenreName", "trackNumber",
    "trackCount", "discNumber", "discCount", "artworkUrl100", "trackId",
    "wrapperType", "kind",
)


class LookupFailed(Exception):
    """The search could not be made (network, HTTP error, bad reply)."""


class RateLimited(LookupFailed):
    """Apple answered 403/429: too many searches."""


@dataclass(frozen=True)
class Found:
    artist: str
    track: str
    album: str
    album_artist: str
    year: str
    genre: str
    track_no: int
    track_count: int
    disc_no: int
    disc_count: int
    artwork_url: str
    track_id: int
    whole_album: bool = False  # an album match for a full-album upload

    def summary(self) -> str:
        bits = [self.album, self.year]
        return f"{self.artist} - {self.track} ({', '.join(b for b in bits if b)})"


# --- matching ---------------------------------------------------------------

_VERSION_WORDS = re.compile(
    r"\b(remaster(ed)?|feat|ft|featuring|single\s+version|album\s+version|"
    r"original\s+version|mono|stereo|bonus\s+track)\b",
    re.IGNORECASE,
)
_GROUP = re.compile(r"\s*[(\[]([^()\[\]]*)[)\]]")
_DASH_TAIL = re.compile(r"\s+[-\u2013\u2014]\s+([^-\u2013\u2014]*)$")
_FEAT_TAIL = re.compile(r"\s+(feat\.?|ft\.?|featuring)\s.*$", re.IGNORECASE)
_REMASTER = re.compile(r"\bremaster(ed)?\b", re.IGNORECASE)
_ALBUM_KIND = re.compile(r"\s+-\s+(single|ep)$", re.IGNORECASE)
_COMPILATION = re.compile(
    r"\b(greatest\s+hits|best\s+of|the\s+essential|hits|collection|anthology|"
    r"gold|ultimate|now\s+that'?s|years|definitive|playlist|karaoke|the\s+singles)\b",
    re.IGNORECASE,
)
_EDITION = re.compile(r"\b(deluxe|expanded|anniversary|edition|special|bonus)\b", re.IGNORECASE)
_MUSIC_VIDEO = re.compile(
    r"\b(official\s+(?:(?:hd|hq|4k)\s+)?(?:music\s+)?video|music\s+video|video\s*clip|"
    r"video\s+oficial|clip\s+officiel)\b",
    re.IGNORECASE,
)
_LIVE_ALBUM = re.compile(r"\b(live|unplugged|in\s+concert)\b", re.IGNORECASE)
# Album-name words that only say which edition it is: dropped on both sides.
_ALBUM_NOTE_GROUP = re.compile(
    r"\b(remaster(ed)?|remix(ed)?|deluxe|expanded|extended|edition|anniversary|special|bonus|"
    r"reissue|version|original\s+mix|full\s+(album|ep|cd))\b",
    re.IGNORECASE,
)
_ALBUM_NOTE_WORDS = frozenset(
    "remaster remastered deluxe expanded extended edition anniversary special bonus reissue "
    "version and".split()
)
_ARTIST_STOP = {"the", "and", "feat", "ft", "featuring", "with", "x", "vs"}
_CHANNEL_TAIL = re.compile(r"(vevo|official|topic|music|tv)+$")


def fold(text: str) -> str:
    """Lower case, no accents or punctuation, single spaces; "&" is "and"."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.casefold().replace("&", " and ").replace("'", "").replace("\u2019", "")
    return " ".join(re.sub(r"[^\w]+", " ", text).replace("_", " ").split())


def _drop_groups(text: str, words: re.Pattern[str]) -> str:
    """Remove (...) / [...] groups and a trailing " - ..." that hold `words`."""
    while True:
        before = text
        text = _GROUP.sub(lambda m: "" if words.search(m.group(1)) else m.group(0), text)
        tail = _DASH_TAIL.search(text)
        if tail and words.search(tail.group(1)):
            text = text[: tail.start()]
        text = text.strip()
        if text == before:
            return text


def title_key(title: str) -> str:
    """A song name for comparing: version notes and featured artists dropped."""
    return fold(_FEAT_TAIL.sub("", _drop_groups(title, _VERSION_WORDS)))


def album_key(name: str) -> str:
    """An album name for comparing: edition notes, years and ordinals dropped
    ("Rust in Peace Remastered & Extended" ~ "Rust In Peace (2004 Remix / Remaster)")."""
    name = _ALBUM_KIND.sub("", name)
    words = fold(_drop_groups(name, _ALBUM_NOTE_GROUP)).split()
    return " ".join(
        w for w in words if w not in _ALBUM_NOTE_WORDS and not re.fullmatch(r"\d{4}|\d+(st|nd|rd|th)", w)
    )


def artist_tokens(artist: str) -> set[str]:
    return set(fold(artist).split()) - _ARTIST_STOP


def artist_agrees(wanted: str, found: str) -> bool:
    w, f = artist_tokens(wanted), artist_tokens(found)
    return bool(w) and bool(f) and (w <= f or f <= w)


def _compact(text: str) -> str:
    words = fold(text).split()
    if words and words[0] == "the":
        words = words[1:]
    return "".join(words)


def channel_is_artist(channel: str, artist: str) -> bool:
    """"RickAstleyVEVO", "Rick Astley - Topic", "Rick Astley Official" ~ "Rick Astley"."""
    c, a = _compact(channel), _compact(artist)
    if not c or not a:
        return False
    return c == a or _CHANNEL_TAIL.sub("", c) == a


def is_music_video(video_title: str) -> bool:
    """"(Official Video)", "Official Music Video", "[Official HD Video]", ...;
    not "Official Audio", lyric videos or visualizers (those are the album take)."""
    return bool(_MUSIC_VIDEO.search(video_title))


def _seconds(result: dict[str, Any]) -> float | None:
    ms = result.get("trackTimeMillis")
    return ms / 1000.0 if isinstance(ms, (int, float)) and ms > 0 else None


def _is_compilation(result: dict[str, Any]) -> bool:
    album = str(result.get("collectionName") or "")
    various = fold(str(result.get("collectionArtistName") or "")) == "various artists"
    return various or bool(_COMPILATION.search(album))


def _is_self_titled(result: dict[str, Any]) -> bool:
    album = _drop_groups(_ALBUM_KIND.sub("", str(result.get("collectionName") or "")), _EDITION)
    return fold(album) == fold(str(result.get("artistName") or ""))


def _rank(result: dict[str, Any], duration: float) -> tuple[Any, ...]:
    album = str(result.get("collectionName") or "")
    return (
        _is_compilation(result),
        bool(_ALBUM_KIND.search(album)),
        str(result.get("releaseDate") or "9999")[:4],
        # Same year: a best-of named after the band (Nirvana's "Nirvana", 2002,
        # dates "Come As You Are" 1991) loses to the studio album. A self-titled
        # debut with nothing else that year still wins.
        _is_self_titled(result),
        bool(_EDITION.search(album)),
        str(result.get("releaseDate") or "9999"),
        abs((_seconds(result) or 0) - duration),
    )


@dataclass(frozen=True)
class Query:
    """What to search for and how a result must agree with the upload."""

    term: str
    track: str  # the song name a result must have
    artist: str  # from "Artist - Song", else ""
    title: str  # the cleaned video title (no-dash titles)
    channel: str
    music_video: bool = False  # an official video: wider length window

    def length_agrees(self, result: dict[str, Any], seconds: float, duration: float) -> bool:
        gap = abs(seconds - duration)
        if gap <= DURATION_SLACK:
            return True
        if not self.music_video or gap > MUSIC_VIDEO_SLACK * seconds:
            return False
        return not _LIVE_ALBUM.search(str(result.get("collectionName") or ""))

    def accepts(self, result: dict[str, Any], duration: float) -> bool:
        if result.get("wrapperType", "track") != "track" or result.get("kind", "song") != "song":
            return False
        seconds = _seconds(result)
        if seconds is None or not self.length_agrees(result, seconds, duration):
            return False
        r_artist = str(result.get("artistName") or "")
        r_track = str(result.get("trackName") or "")
        if not r_artist or not r_track:
            return False
        if self.artist:
            return title_key(r_track) == title_key(self.track) and artist_agrees(self.artist, r_artist)
        if title_key(r_track) == title_key(self.title):
            return channel_is_artist(self.channel, r_artist)
        a, t, whole = fold(r_artist), title_key(r_track), title_key(self.title)
        return whole in (f"{a} {t}", f"{t} {a}", f"{t} by {a}")


def make_query(video_title: str, channel: str) -> Query | None:
    """The search for an ordinary upload, None if it shouldn't be looked up."""
    split = split_title(video_title)
    if split is not None:
        if split.album:  # a whole album in one file: no single track matches
            return None
        return Query(f"{split.artist} {split.track}", split.track, split.artist, "", channel,
                     is_music_video(video_title))
    title = clean_title(video_title)
    if not fold(title):
        return None
    return Query(title, title, "", title, channel, is_music_video(video_title))


def best_match(query: Query, results: list[dict[str, Any]], duration: float | None) -> dict[str, Any] | None:
    if duration is None or duration <= 0:
        return None
    ok = [r for r in results if query.accepts(r, duration)]
    return min(ok, key=lambda r: _rank(r, duration)) if ok else None


@dataclass(frozen=True)
class AlbumQuery:
    """A full-album upload: "Artist - Album (Full Album)"."""

    term: str
    artist: str
    album: str  # the title rules' album name

    def accepts(self, result: dict[str, Any]) -> bool:
        """A song search result whose album is this one."""
        if result.get("wrapperType", "track") != "track" or result.get("kind", "song") != "song":
            return False
        r_album = str(result.get("collectionName") or "")
        r_artist = str(result.get("collectionArtistName") or result.get("artistName") or "")
        key = album_key(self.album)
        # No length to compare, so the artist must be the same one, not a part
        # of it: "Korn" is not "Korn Tribute Band".
        return (
            bool(key)
            and not _ALBUM_KIND.search(r_album)
            and album_key(r_album) == key
            and _compact(r_artist) == _compact(self.artist)
        )


def _album_term(artist: str, album: str) -> str:
    """"Megadeth Peace Sells but Who's Buying" from "Peace Sells… but Who’s
    Buying? (Original Mix)": iTunes finds nothing with the notes left in."""
    text = _drop_groups(album, _ALBUM_NOTE_GROUP).replace("\u2019", "'")
    words = [
        w for w in re.sub(r"[^\w']+", " ", text).split()
        if w.casefold() not in _ALBUM_NOTE_WORDS and not re.fullmatch(r"\d{4}|\d+(st|nd|rd|th)", w, re.IGNORECASE)
    ]
    return " ".join([artist, *words])


def make_album_query(video_title: str) -> AlbumQuery | None:
    split = split_title(video_title)
    if split is None or not split.album:
        return None
    return AlbumQuery(_album_term(split.artist, split.album), split.artist, split.album)


def best_album(query: AlbumQuery, results: list[dict[str, Any]]) -> dict[str, Any] | None:
    ok = [r for r in results if query.accepts(r)]
    return min(ok, key=lambda r: _rank(r, 0.0)) if ok else None


def _int(value: Any) -> int:
    return value if isinstance(value, int) and value > 0 else 0


def to_found(result: dict[str, Any]) -> Found:
    artist = str(result.get("artistName") or "").strip()
    track = _drop_groups(str(result.get("trackName") or ""), _REMASTER) or str(result["trackName"])
    album = _ALBUM_KIND.sub("", str(result.get("collectionName") or "")).strip()
    album = _drop_groups(album, _REMASTER) or album
    album_artist = str(result.get("collectionArtistName") or "").strip() or artist
    art = str(result.get("artworkUrl100") or "")
    if art:
        art = re.sub(r"/\d+x\d+bb\.(jpg|png)$", f"/{ARTWORK_SIZE}x{ARTWORK_SIZE}bb.jpg", art)
    return Found(
        artist=artist,
        track=track.strip(),
        album=album,
        album_artist=album_artist if album else "",
        year=str(result.get("releaseDate") or "")[:4],
        genre=str(result.get("primaryGenreName") or "").strip(),
        track_no=_int(result.get("trackNumber")),
        track_count=_int(result.get("trackCount")),
        disc_no=_int(result.get("discNumber")),
        disc_count=_int(result.get("discCount")),
        artwork_url=art,
        track_id=_int(result.get("trackId")),
    )


def album_found(result: dict[str, Any]) -> Found:
    """An album match: the file is the whole album, so its title is the album's."""
    found = to_found(result)
    name = _drop_groups(found.album, _ALBUM_NOTE_GROUP) or found.album
    return Found(
        artist=str(result.get("collectionArtistName") or found.artist).strip(),
        track=name,
        album=name,
        album_artist=found.album_artist,
        year=found.year,
        genre=found.genre,
        track_no=0,
        track_count=0,
        disc_no=0,
        disc_count=0,
        artwork_url=found.artwork_url,
        track_id=0,
        whole_album=True,
    )


# --- searching --------------------------------------------------------------


def _http_get(url: str, timeout: float = TIMEOUT) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 429):
            raise RateLimited(f"HTTP {exc.code}") from exc
        raise LookupFailed(f"HTTP {exc.code}") from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise LookupFailed(str(getattr(exc, "reason", exc)) or type(exc).__name__) from exc


class Cache:
    """{term: [time, results]} in a JSON file; every error just means no cache."""

    def __init__(self, path: str | None = CACHE_PATH, clock: Callable[[], float] = time.time) -> None:
        self.path = path
        self.clock = clock
        self._data: dict[str, Any] | None = None

    def _load(self) -> dict[str, Any]:
        if self._data is None:
            self._data = {}
            if self.path:
                try:
                    with open(self.path, encoding="utf-8") as fh:
                        data = json.load(fh)
                    if isinstance(data, dict):
                        self._data = data
                except (OSError, ValueError):
                    pass
        return self._data

    def get(self, term: str) -> list[dict[str, Any]] | None:
        entry = self._load().get(term.casefold())
        if not isinstance(entry, list) or len(entry) != 2 or not isinstance(entry[1], list):
            return None
        if self.clock() - float(entry[0]) > CACHE_DAYS * 86400:
            return None
        return entry[1]

    def put(self, term: str, results: list[dict[str, Any]]) -> None:
        data = self._load()
        data[term.casefold()] = [self.clock(), results]
        if len(data) > CACHE_MAX_ENTRIES:
            for key in sorted(data, key=lambda k: data[k][0])[: len(data) - CACHE_MAX_ENTRIES]:
                del data[key]
        if not self.path:
            return
        tmp = f"{self.path}.tmp"
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(data, fh, separators=(",", ":"))
            os.replace(tmp, self.path)
        except OSError:
            pass


class Lookup:
    """Searches iTunes with a cache and the rate limit; one per process."""

    def __init__(
        self,
        cache: Cache | None = None,
        fetch: Callable[[str], bytes] = _http_get,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        country: str = "US",
    ) -> None:
        self.cache = cache if cache is not None else Cache(os.environ.get("Y2_DLP_LOOKUP_CACHE", CACHE_PATH))
        self.fetch = fetch
        self.sleep = sleep
        self.clock = clock
        self.country = country
        self._last = float("-inf")
        self.searches = 0  # network searches made

    def search(self, term: str) -> list[dict[str, Any]]:
        cached = self.cache.get(term)
        if cached is not None:
            return cached
        wait = self._last + MIN_INTERVAL - self.clock()
        if wait > 0:
            self.sleep(wait)
        params = {"term": term, "media": "music", "entity": "song", "limit": "25", "country": self.country}
        url = f"{SEARCH_URL}?{urllib.parse.urlencode(params)}"
        try:
            body = self.fetch(url)
        finally:
            self._last = self.clock()
            self.searches += 1
        try:
            raw = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise LookupFailed("unreadable reply") from exc
        results = [
            {k: r[k] for k in _FIELDS if k in r}
            for r in (raw.get("results") or [] if isinstance(raw, dict) else [])
            if isinstance(r, dict)
        ]
        self.cache.put(term, results)
        return results

    def find(self, video_title: str, channel: str, duration: float | None) -> tuple[Found | None, str]:
        """(match, why not). Raises LookupFailed if the search could not be made."""
        album = make_album_query(video_title)
        if album is not None:
            return self.find_album(album)
        query = make_query(video_title, channel)
        if query is None:
            return None, "nothing to search for"
        if duration is None or duration <= 0:
            return None, "length unknown"
        results = self.search(query.term)
        if not results:
            return None, "no results"
        best = best_match(query, results, duration)
        if best is None:
            return None, f"none of {len(results)} results matched"
        return to_found(best), ""

    def find_album(self, query: AlbumQuery) -> tuple[Found | None, str]:
        results = self.search(query.term)
        if not results:
            return None, "no results"
        best = best_album(query, results)
        if best is None:
            return None, f"the album is not among {len(results)} results"
        return album_found(best), ""

    def artwork(self, url: str) -> bytes:
        """The JPEG cover; raises LookupFailed."""
        data = self.fetch(url)
        if not data.startswith(b"\xff\xd8"):
            raise LookupFailed("cover art is not a JPEG")
        return data


# --- yt-dlp (Y2Meta plugin) -------------------------------------------------


def online_enabled() -> bool:
    return os.environ.get(ONLINE_ENV, "1") != "0"


def info_fields(found: Found) -> dict[str, Any]:
    """yt-dlp info-dict fields for --embed-metadata (meta_* override its own)."""
    fields: dict[str, Any] = {
        "y2_folder": found.artist,
        "artist": found.artist,
        "artists": [found.artist],
        "track": found.track,
        "album": found.album or None,
        "album_artist": found.album_artist or None,
        "album_artists": [found.album_artist] if found.album_artist else None,
        "genre": found.genre or None,
        "genres": [found.genre] if found.genre else None,
    }
    if found.year:
        fields["meta_date"] = found.year
    if found.track_no:
        fields["meta_track"] = f"{found.track_no}/{found.track_count}" if found.track_count else str(found.track_no)
    if found.disc_no:
        fields["meta_disc"] = f"{found.disc_no}/{found.disc_count}" if found.disc_count else str(found.disc_no)
    return fields


def with_artwork(thumbnails: Any, found: Found) -> list[dict[str, Any]]:
    """yt-dlp tries thumbnails from the last; if the cover fails it falls
    back to the video's own."""
    out = [dict(t) for t in (thumbnails or []) if isinstance(t, dict)]
    if found.artwork_url:
        out.append({"id": "itunes", "url": found.artwork_url, "ext": "jpg"})
    return out


def online_metadata(info: dict[str, Any], lookup: Lookup | None = None) -> tuple[dict[str, Any], str]:
    """(fields to set on yt-dlp's info dict after music_metadata, message).

    Empty fields when the upload is a YouTube Music track, the search fails or
    nothing matches; the message says which.
    """
    if is_music_track(info):
        return {}, ""
    title = str(info.get("title") or "").strip()
    channel = str(info.get("uploader") or info.get("channel") or "").strip()
    duration = info.get("duration")
    duration = float(duration) if isinstance(duration, (int, float)) else None
    try:
        found, why = (lookup or Lookup()).find(title, channel, duration)
    except LookupFailed as exc:
        return {}, f"iTunes lookup failed ({exc}); tags from the title"
    if found is None:
        return {}, f"no iTunes match ({why}); tags from the title"
    fields = info_fields(found)
    fields["thumbnails"] = with_artwork(info.get("thumbnails"), found)
    return fields, f"Matched on iTunes: {found.summary()}"
