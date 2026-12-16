"""Subprocess wrappers and stdout parsers for yt-dlp."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .config import Config

# Example yt-dlp progress lines:
# [download]  42.3% of   4.50MiB at  1.23MiB/s ETA 00:02
# [download] 100% of 4.50MiB in 00:03 at 1.50MiB/s
# [download]  12.0% of ~ 5.00MiB at  512.00KiB/s ETA 00:08
PROGRESS_RE = re.compile(
    r"^\[download\]\s+(?P<pct>\d+(?:\.\d+)?)%\s+of\s+~?\s*\S+"
    r"(?:\s+at\s+(?P<speed>\S+))?"
    r"(?:\s+ETA\s+(?P<eta>\S+))?"
)
DEST_RE = re.compile(r"^\[(?:download|ExtractAudio)\]\s+Destination:\s+(?P<path>.+)$")
ARCHIVE_RE = re.compile(r"^\[download\].*has already been recorded in the archive")
CONVERT_PREFIXES = (
    "[ExtractAudio]",
    "[Metadata]",
    "[EmbedThumbnail]",
    "[Fixup",
    "[Merger]",
)


@dataclass
class ProgressUpdate:
    state: str  # "downloading" | "converting" | "done"
    percent: float | None = None
    speed: str | None = None
    eta: str | None = None
    output_path: str | None = None
    already_archived: bool = False


@dataclass
class SearchResult:
    id: str
    title: str
    channel: str
    duration_sec: int
    duration_str: str
    url: str

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "title": self.title,
            "channel": self.channel,
            "duration_sec": self.duration_sec,
            "duration_str": self.duration_str,
            "url": self.url,
        }


def format_duration(seconds: int | float | None) -> str:
    if seconds is None or seconds < 0:
        return "--:--"
    total = int(seconds)
    hours, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{mins:02d}:{secs:02d}"
    return f"{mins}:{secs:02d}"


def parse_progress_line(line: str) -> ProgressUpdate | None:
    """Parse a single yt-dlp stdout line into a structured progress update."""
    stripped = line.strip()
    if not stripped:
        return None
    if ARCHIVE_RE.match(stripped):
        return ProgressUpdate(state="done", percent=100.0, already_archived=True)
    if match := PROGRESS_RE.match(stripped):
        pct = min(100.0, max(0.0, float(match.group("pct"))))
        speed = match.group("speed") or ""
        eta = match.group("eta") or ""
        if speed == "Unknown":
            speed = ""
        if eta == "Unknown":
            eta = ""
        return ProgressUpdate(state="downloading", percent=pct, speed=speed, eta=eta)
    if match := DEST_RE.match(stripped):
        dest = match.group("path").strip()
        state = "converting" if stripped.startswith("[ExtractAudio]") else "downloading"
        return ProgressUpdate(state=state, output_path=dest)
    if stripped.startswith(CONVERT_PREFIXES):
        return ProgressUpdate(state="converting", percent=100.0, speed="", eta="")
    return None


def parse_search_json_lines(output: str) -> list[SearchResult]:
    """Parse newline-delimited JSON emitted by `yt-dlp ytsearch10:<q> --flat-playlist --dump-json`."""
    results: list[SearchResult] = []
    for raw in output.splitlines():
        line = raw.strip()
        if not line or not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(obj, dict):
            continue
        vid = str(obj.get("id") or "").strip()
        title = str(obj.get("title") or vid or "Untitled").strip()
        channel = str(
            obj.get("channel") or obj.get("uploader") or obj.get("uploader_id") or ""
        ).strip()
        dur_raw = obj.get("duration")
        dur_sec = int(dur_raw) if isinstance(dur_raw, (int, float)) and dur_raw >= 0 else 0
        url = str(obj.get("webpage_url") or obj.get("url") or "").strip()
        if url and not url.startswith(("http://", "https://")) and vid:
            url = f"https://www.youtube.com/watch?v={vid}"
        elif not url and vid:
            url = f"https://www.youtube.com/watch?v={vid}"
        if not url:
            continue
        results.append(
            SearchResult(
                id=vid or url,
                title=title,
                channel=channel,
                duration_sec=dur_sec,
                duration_str=format_duration(dur_sec if dur_raw is not None else None),
                url=url,
            )
        )
    return results


def _has_quickjs(cfg: Config) -> bool:
    return os.path.isfile(cfg.quickjs_bin) or shutil.which("qjs") is not None


def build_download_cmd(cfg: Config, url: str) -> list[str]:
    """Build the yt-dlp command for audio-only download to microSD."""
    out_dir = cfg.validate_output_dir(cfg.output_dir)
    fmt = cfg.validate_format(cfg.audio_format)
    template = os.path.join(out_dir, "%(artist,uploader)s", "%(title)s.%(ext)s")
    cmd = [
        cfg.yt_dlp_bin,
        "-f",
        "bestaudio",
        "-x",
        "--audio-format",
        fmt,
        "--embed-metadata",
        "--embed-thumbnail",
        "--no-playlist",
        "--newline",
        "--progress",
        "--download-archive",
        cfg.archive_path,
        "-o",
        template,
    ]
    if os.path.isfile(cfg.ffmpeg_bin):
        cmd.extend(["--ffmpeg-location", cfg.ffmpeg_bin])
    if _has_quickjs(cfg):
        cmd.extend(["--js-runtimes", "quickjs"])
    cmd.append(url)
    return cmd


def build_search_cmd(cfg: Config, query: str, limit: int = 10) -> list[str]:
    cleaned = query.strip()
    cmd = [
        cfg.yt_dlp_bin,
        f"ytsearch{limit}:{cleaned}",
        "--flat-playlist",
        "--dump-json",
        "--no-warnings",
    ]
    if _has_quickjs(cfg):
        cmd.extend(["--js-runtimes", "quickjs"])
    return cmd


def run_search(cfg: Config, query: str, timeout: float = 25.0) -> list[SearchResult]:
    cleaned = query.strip()
    if not cleaned:
        return []
    cmd = build_search_cmd(cfg, cleaned, limit=10)
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if proc.returncode != 0 and not proc.stdout.strip():
        err = (proc.stderr or "Search failed").strip().splitlines()
        raise RuntimeError(err[-1] if err else "Search failed")
    return parse_search_json_lines(proc.stdout)


def run_self_update(cfg: Config, timeout: float = 60.0) -> tuple[bool, str]:
    """Run `yt-dlp -U` and return (ok, summary_line)."""
    try:
        proc = subprocess.run(
            [cfg.yt_dlp_bin, "-U"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    lines = [
        ln.strip()
        for ln in (proc.stdout + "\n" + proc.stderr).splitlines()
        if ln.strip()
    ]
    summary = lines[-1] if lines else ("Updated" if proc.returncode == 0 else "Update failed")
    return proc.returncode == 0, summary


def get_yt_dlp_version(cfg: Config) -> str:
    try:
        proc = subprocess.run(
            [cfg.yt_dlp_bin, "--version"],
            capture_output=True,
            text=True,
            timeout=5.0,
            check=False,
        )
        if proc.returncode == 0:
            return proc.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    return ""


def run_download(
    cfg: Config,
    url: str,
    on_progress: Callable[[ProgressUpdate], None],
    on_spawn: Callable[[subprocess.Popen[str]], None] | None = None,
) -> tuple[int, str]:
    """Execute yt-dlp download, streaming progress updates via callback."""
    Path(cfg.output_dir).mkdir(parents=True, exist_ok=True)
    Path(cfg.archive_path).parent.mkdir(parents=True, exist_ok=True)
    cmd = build_download_cmd(cfg, url)
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    if on_spawn:
        on_spawn(proc)
    last_error = ""
    assert proc.stdout is not None
    for line in proc.stdout:
        update = parse_progress_line(line)
        if update is not None:
            on_progress(update)
        elif "ERROR:" in line:
            last_error = line.strip()
    rc = proc.wait()
    return rc, last_error
