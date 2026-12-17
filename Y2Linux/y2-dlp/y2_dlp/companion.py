"""The companion web page's helpers beyond downloading one link.

- `expand`: a playlist or album link -> its songs (`yt-dlp --flat-playlist`),
  each marked when the download archive already has it, so the Import list
  can grey those out. Each chosen song is then queued on its own (downloads
  keep `--no-playlist`).
- `candidates`: "Find metadata" for the tag editor: iTunes songs matching an
  artist/title (lookup.Lookup, cached and rate-limited like the downloads').
- `fetch_cover`: a candidate's cover, only from Apple's artwork servers.
"""

from __future__ import annotations

import subprocess
import urllib.parse
from typing import Any, Callable

from .config import Config
from .lookup import Lookup, LookupFailed, to_found
from .runner import parse_search_json_lines

EXPAND_TIMEOUT = 150.0
EXPAND_LIMIT = 500


def build_expand_cmd(cfg: Config, url: str) -> list[str]:
    return [cfg.yt_dlp_bin, url, "--flat-playlist", "--dump-json", "--no-warnings",
            "--playlist-end", str(EXPAND_LIMIT)]


def archived_ids(archive_path: str) -> set[str]:
    """Video ids in yt-dlp's download archive ("youtube <id>" lines)."""
    ids: set[str] = set()
    try:
        with open(archive_path, encoding="utf-8", errors="replace") as f:
            for line in f:
                parts = line.split()
                if len(parts) >= 2:
                    ids.add(parts[1])
    except OSError:
        pass
    return ids


def expand(cfg: Config, url: str, run: Callable[..., Any] = subprocess.run,
           timeout: float = EXPAND_TIMEOUT) -> list[dict[str, Any]]:
    """The songs of a playlist/album link, in order; one link gives itself."""
    cleaned = url.strip()
    if not cleaned.startswith(("http://", "https://")):
        raise ValueError("URL must start with http:// or https://")
    try:
        proc = run(build_expand_cmd(cfg, cleaned), capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Reading the playlist timed out, try again") from exc
    if proc.returncode != 0 and not (proc.stdout or "").strip():
        err = (proc.stderr or "Could not read that link").strip().splitlines()
        raise RuntimeError(err[-1] if err else "Could not read that link")
    have = archived_ids(cfg.archive_path)
    out = []
    for r in parse_search_json_lines(proc.stdout or ""):
        d = r.to_dict()
        d["downloaded"] = r.id in have
        out.append(d)
    return out


def candidates(artist: str, title: str, album: str = "", lookup: Lookup | None = None,
               limit: int = 8) -> list[dict[str, Any]]:
    """iTunes songs for "artist title" (best first, as iTunes ranks them)."""
    term = " ".join(x for x in (artist.strip(), title.strip()) if x)
    if not term:
        raise ValueError("Give an artist or a title to search for")
    lk = lookup or Lookup()
    try:
        results = lk.search(term)
    except LookupFailed as exc:
        raise RuntimeError(f"Lookup failed: {exc}") from exc
    found = []
    seen = set()
    want_album = album.strip().casefold()
    for r in results:
        f = to_found(r)
        key = (f.artist.casefold(), f.track.casefold(), f.album.casefold())
        if key in seen:
            continue
        seen.add(key)
        found.append({
            "artist": f.artist, "title": f.track, "album": f.album, "album_artist": f.album_artist,
            "year": f.year, "genre": f.genre,
            "track_no": f"{f.track_no}/{f.track_count}" if f.track_no and f.track_count else
            (str(f.track_no) if f.track_no else ""),
            "art_url": f.artwork_url,
        })
    if want_album:
        found.sort(key=lambda c: c["album"].casefold() != want_album)
    return found[:limit]


ART_HOSTS = (".mzstatic.com",)


def fetch_cover(url: str, lookup: Lookup | None = None) -> bytes:
    host = urllib.parse.urlparse(url).hostname or ""
    if not url.startswith("https://") or not any(host.endswith(h) for h in ART_HOSTS):
        raise ValueError("Covers come only from Apple's artwork servers")
    try:
        return (lookup or Lookup()).artwork(url)
    except LookupFailed as exc:
        raise RuntimeError(f"Cover download failed: {exc}") from exc
