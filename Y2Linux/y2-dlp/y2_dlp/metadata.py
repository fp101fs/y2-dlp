"""Tags for downloads that YouTube gives no music metadata.

YouTube Music tracks carry `artist` and `track` (and often `album`); ordinary
uploads do not, and yt-dlp's --embed-metadata then tagged the *channel* as the
artist. A full album uploaded by a fan channel ("Master Tape", "Rock
Mountain") showed up in Reborn's Music library under that channel's name
(0.2.1).

Rules, first match wins:

1. Real YouTube Music metadata is kept as it is.
2. A title written "Artist - Song" (also with – or —) is split at the first
   dash: "Korn - Life Is Peachy (Full Album) HQ" is artist "Korn", track
   "Life Is Peachy". Noise such as "(Official Music Video)", "[HD]", "HQ",
   " - Official Audio" or "| Full CD Session" is dropped from the track. A
   "Full Album" / "Full EP" / "Full CD" upload also gets that name as album
   (album artist = artist). (0.2.3)
3. Otherwise artist and track are both the video title and no album is
   written (0.2.2): nothing is guessed, so nothing is wrong.

`music_metadata` runs inside yt-dlp before the file name is chosen
(yt_dlp_plugins/postprocessor/y2meta.py). The file keeps the video title as
its name; the folder is the artist (YouTube Music or "Artist - Song"), else
the channel. `y2-dlp retag` (y2_dlp/retag.py) applies the same rules to files
already on the card.
"""

from __future__ import annotations

import re
from typing import Any, NamedTuple

# " - ", " – ", " — " with spaces around: "AC-DC" or "Jay-Z" stay whole.
_DASH = re.compile(r"\s+[-\u2013\u2014]\s+")
# Everything after " | " is channel noise ("| Full CD Session & ...").
_BAR = re.compile(r"\s+[|\uff5c]\s+.*$")
# A bracketed group is noise when it holds one of these words.
_NOISE = re.compile(
    r"\b(official|video|audio|lyrics?|visuali[sz]er|hd|hq|4k|full\s+(album|ep|cd)|"
    r"m/?v|explicit|out\s+now|premiere|color\s+coded)\b",
    re.IGNORECASE,
)
_NOISE_ARTIST = re.compile(r"(official|lyrics?|audio|video|hd|hq)\b", re.IGNORECASE)
_ANY_GROUP = re.compile(r"[(\[]([^()\[\]]*)[)\]]")
_TRAILING_GROUP = re.compile(r"\s*[(\[]([^()\[\]]*)[)\]]\s*$")
_TRAILING_WORD = re.compile(r"\s+(hd|hq|4k|1080p|720p)\s*$", re.IGNORECASE)
_TRAILING_DASH = re.compile(r"\s+[-\u2013\u2014]\s+([^-\u2013\u2014]*)$")
_FULL_ALBUM = re.compile(r"\bfull\s+(album|ep|cd)\b", re.IGNORECASE)


class Split(NamedTuple):
    artist: str
    track: str
    album: str  # "" unless the upload is a full album


def _clean_track(text: str) -> str:
    text = _BAR.sub("", text).strip()
    text = _ANY_GROUP.sub(lambda m: " " if _NOISE.search(m.group(1)) else m.group(0), text)
    text = re.sub(r"\s{2,}", " ", text).strip()
    while True:
        before = text
        group = _TRAILING_GROUP.search(text)
        if group and _NOISE.search(group.group(1)):
            text = text[: group.start()]
        dash = _TRAILING_DASH.search(text)
        if dash and _NOISE.search(dash.group(1)):
            text = text[: dash.start()]
        text = _TRAILING_WORD.sub("", text).strip(" -\u2013\u2014")
        if text == before:
            return text


def clean_title(title: str) -> str:
    """`title` without noise such as "(Official Video)", "[HD]" or "| Full CD"."""
    return _clean_track(title.strip())


def split_title(title: str) -> Split | None:
    """"Artist - Song ..." -> (artist, song, album); None if it isn't one."""
    parts = _DASH.split(title.strip(), maxsplit=1)
    if len(parts) != 2:
        return None
    artist, rest = parts[0].strip(), parts[1]
    # "01 - Intro", "(Live) - Song", "Official Video - ..." are not artists.
    if not artist or len(artist) > 80 or not re.search(r"[^\W\d_]", artist):
        return None
    if artist[0] in "([" or _NOISE_ARTIST.match(artist):
        return None
    track = _clean_track(rest)
    if not track:
        return None
    album = track if _FULL_ALBUM.search(title) else ""
    return Split(artist, track, album)


def _first(info: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = info.get(key)
        if isinstance(value, (list, tuple)):
            value = ", ".join(str(v) for v in value if v)
        if value:
            return str(value).strip()
    return ""


def is_music_track(info: dict[str, Any]) -> bool:
    """YouTube Music metadata: a real artist and track name."""
    return bool(_first(info, "artist", "artists") and _first(info, "track"))


def upload_tags(title: str) -> Split:
    """Artist, track and album for an ordinary upload titled `title`."""
    return split_title(title) or Split(title, title, "")


def music_metadata(info: dict[str, Any]) -> dict[str, Any]:
    """Fields to set on yt-dlp's info dict before the file name and tags.

    `y2_folder` is the output folder (template `%(y2_folder,artist,uploader)s`):
    the artist when known, else the channel, so the card keeps one folder per
    artist/channel rather than one per video.
    """
    if is_music_track(info):
        artist = _first(info, "artist", "artists")
        return {"y2_folder": artist}
    title = _first(info, "title") or _first(info, "id") or "Unknown"
    split = split_title(title)
    if split is None:
        channel = _first(info, "uploader", "channel", "uploader_id") or "Unknown"
        return {
            "y2_folder": channel,
            "artist": title,
            "artists": [title],
            "track": title,
            "album": None,
            "album_artist": None,
            "album_artists": None,
        }
    return {
        "y2_folder": split.artist,
        "artist": split.artist,
        "artists": [split.artist],
        "track": split.track,
        "album": split.album or None,
        "album_artist": split.artist if split.album else None,
        "album_artists": [split.artist] if split.album else None,
    }
