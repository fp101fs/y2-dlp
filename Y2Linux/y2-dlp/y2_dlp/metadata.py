"""Tags for downloads that YouTube gives no music metadata.

YouTube Music tracks carry `artist` and `track` (and often `album`); ordinary
uploads do not, and yt-dlp's --embed-metadata then tagged the *channel* as the
artist. A full album uploaded by a fan channel ("Master Tape", "Rock
Mountain") showed up in Reborn's Music library under that channel's name
(0.2.1).

For an ordinary upload both artist and track are now the video title, and no
album is written (Reborn shows it as unknown): nothing is guessed, so nothing
is wrong, and the title is what people recognise. Real YouTube Music metadata
is kept as it is. `music_metadata` runs inside yt-dlp before the file name is
chosen (yt_dlp_plugins/postprocessor/y2meta.py).
"""

from __future__ import annotations

from typing import Any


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


def music_metadata(info: dict[str, Any]) -> dict[str, Any]:
    """Fields to set on yt-dlp's info dict before the file name and tags.

    `y2_folder` is the output folder (template `%(y2_folder,artist,uploader)s`):
    the real artist, or the channel for an ordinary upload, so the card keeps
    one folder per artist/channel rather than one per video.
    """
    if is_music_track(info):
        artist = _first(info, "artist", "artists")
        return {"y2_folder": artist}
    title = _first(info, "title") or _first(info, "id") or "Unknown"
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
