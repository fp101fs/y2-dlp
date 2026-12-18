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

from .config import DATA_YT_DLP_BIN, Config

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
# A film's picture and sound arrive as two files that ffmpeg joins (no re-encode).
MERGER_RE = re.compile(r'^\[Merger\]\s+Merging formats into\s+"(?P<path>.+)"$')
ARCHIVE_RE = re.compile(r"^\[download\].*has already been recorded in the archive")

# Phases a download moves through, in order. "starting" covers yt-dlp's own
# start-up (~20 s on the MT6582, no output), "extracting" the page/player
# fetches, "solving" YouTube's JS challenge in QuickJS (~110 s on the Y2).
# "converting" is a real re-encode (ffmpeg); "finishing" is the fast tail:
# container fixup, metadata, cover art.
PHASES = ("starting", "extracting", "solving", "downloading", "converting", "finishing")
PREPARING_PHASES = ("starting", "extracting", "solving")

# Real yt-dlp 2026.12 output lines, captured on the Y2 (-f bestaudio -x
# --audio-format m4a --embed-metadata --embed-thumbnail --newline):
#   [youtube] Extracting URL: https://www.youtube.com/watch?v=...
#   [youtube] <id>: Downloading webpage | tv samsung client config | player ...
#   [youtube] [jsc:quickjs] Solving JS challenges using quickjs
#   [youtube] <id>: Downloading m3u8 information
#   [info] <id>: Downloading 1 format(s): 140
#   [info] Downloading video thumbnail 41 ...
#   [download] Destination: /media/sd/.../Song.webm
#   [download]  48.3% of    2.07MiB at    3.45MiB/s ETA 00:00
#   [FixupM4a] Correcting container of "/media/sd/.../Song.m4a"
#   [ExtractAudio] Destination: /media/sd/.../Song.m4a        (re-encode follows)
#   [ExtractAudio] Not converting audio ...; file is already in target format m4a
#   [Metadata] Adding metadata to "..."
#   [ThumbnailsConvertor] Converting thumbnail "....webp" to png
#   [EmbedThumbnail] mutagen: Adding thumbnail to "..."
SOLVING_RE = re.compile(r"^\[youtube\]\s+\[jsc[^\]]*\]\s+Solving", re.I)
FINISHING_DETAILS = (
    ("[Fixup", "Fixing container"),
    ("[Merger]", "Fixing container"),
    ("[ExtractAudio] Not converting", "Finishing"),
    ("[Metadata]", "Adding metadata"),
    ("[ThumbnailsConvertor]", "Converting cover art"),
    ("[EmbedThumbnail]", "Embedding cover art"),
)
PHASE_DETAILS = {
    "starting": "Starting downloader",
    "extracting": "Fetching song info",
    "solving": "Solving puzzle… this is normal",
    "downloading": "",
    "converting": "Re-encoding audio",
}


@dataclass
class ProgressUpdate:
    state: str  # "downloading" | "converting" | "done"
    percent: float | None = None
    speed: str | None = None
    eta: str | None = None
    output_path: str | None = None
    already_archived: bool = False
    phase: str | None = None  # one of PHASES, or "done"
    detail: str | None = None  # short human label for the phase


def _phase(state: str, phase: str, detail: str | None = None, **kw: object) -> ProgressUpdate:
    return ProgressUpdate(
        state=state,
        phase=phase,
        detail=PHASE_DETAILS.get(phase, "") if detail is None else detail,
        **kw,  # type: ignore[arg-type]
    )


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
        return ProgressUpdate(
            state="done", percent=100.0, already_archived=True, phase="done", detail=""
        )
    if match := PROGRESS_RE.match(stripped):
        pct = min(100.0, max(0.0, float(match.group("pct"))))
        speed = match.group("speed") or ""
        eta = match.group("eta") or ""
        if speed == "Unknown":
            speed = ""
        if eta == "Unknown":
            eta = ""
        return _phase("downloading", "downloading", percent=pct, speed=speed, eta=eta)
    if match := DEST_RE.match(stripped):
        dest = match.group("path").strip()
        if stripped.startswith("[ExtractAudio]"):
            return _phase("converting", "converting", output_path=dest, speed="", eta="")
        return _phase("downloading", "downloading", output_path=dest)
    if match := MERGER_RE.match(stripped):
        return _phase(
            "converting", "finishing", "Joining picture and sound",
            percent=100.0, speed="", eta="", output_path=match.group("path").strip(),
        )
    for prefix, detail in FINISHING_DETAILS:
        if stripped.startswith(prefix):
            return _phase("converting", "finishing", detail, percent=100.0, speed="", eta="")
    if stripped.startswith("[ExtractAudio]"):
        return _phase("converting", "converting", percent=100.0, speed="", eta="")
    if SOLVING_RE.match(stripped):
        return _phase("downloading", "solving")
    if stripped.startswith(("[youtube]", "[info]", "[generic]")):
        return _phase("downloading", "extracting")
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


# yt-dlp added --js-runtimes in 2025.11.12 (together with EJS) and
# --plugin-dirs in 2025.02. Older builds reject them with "no such option", so
# read `--help` once per binary (keyed by path + mtime so a `yt-dlp -U`
# re-probes) instead of passing them blindly.
_HELP_CACHE: dict[tuple[str, float], str] = {}


def _yt_dlp_help(cfg: Config) -> str:
    try:
        key = (cfg.yt_dlp_bin, os.stat(cfg.yt_dlp_bin).st_mtime)
    except OSError:
        return ""
    cached = _HELP_CACHE.get(key)
    if cached is not None:
        return cached
    try:
        proc = subprocess.run(
            [cfg.yt_dlp_bin, "--help"],
            capture_output=True,
            text=True,
            timeout=30.0,
            check=False,
        )
        text = proc.stdout
    except (OSError, subprocess.TimeoutExpired):
        text = ""
    _HELP_CACHE[key] = text
    return text


def _supports_js_runtimes(cfg: Config) -> bool:
    return "--js-runtimes" in _yt_dlp_help(cfg)


# y2-dlp's install directory (/usr/lib/y2-dlp or /data/y2-dlp): holds y2_dlp/
# and the yt-dlp plugin yt_dlp_plugins/postprocessor/y2meta.py.
Y2_DLP_ROOT = str(Path(__file__).resolve().parent.parent)
_Y2META_PLUGIN = os.path.join(Y2_DLP_ROOT, "yt_dlp_plugins", "postprocessor", "y2meta.py")


def _metadata_args(cfg: Config) -> list[str]:
    """Tags from y2_dlp/metadata.py (video title for ordinary uploads)."""
    if not os.path.isfile(_Y2META_PLUGIN) or "--plugin-dirs" not in _yt_dlp_help(cfg):
        return []
    return [
        "--plugin-dirs",
        Y2_DLP_ROOT,
        "--use-postprocessor",
        "Y2Meta:when=pre_process",
    ]


_SCALE_CACHE: dict[tuple[str, float], bool] = {}


def _ffmpeg_can_convert_images(cfg: Config) -> bool:
    """--embed-thumbnail converts webp -> png, which needs ffmpeg's `scale`
    filter for the pixel-format change. Images built before it was enabled
    lack it, so skip thumbnails there instead of failing the whole download."""
    try:
        key = (cfg.ffmpeg_bin, os.stat(cfg.ffmpeg_bin).st_mtime)
    except OSError:
        return False
    cached = _SCALE_CACHE.get(key)
    if cached is not None:
        return cached
    try:
        proc = subprocess.run(
            [cfg.ffmpeg_bin, "-hide_banner", "-filters"],
            capture_output=True,
            text=True,
            timeout=30.0,
            check=False,
        )
        ok = re.search(r"^\s*\S+\s+scale\s", proc.stdout, re.M) is not None
    except (OSError, subprocess.TimeoutExpired):
        ok = False
    _SCALE_CACHE[key] = ok
    return ok


def _js_runtime_args(cfg: Config) -> list[str]:
    if not _has_quickjs(cfg) or not _supports_js_runtimes(cfg):
        return []
    qjs = cfg.quickjs_bin if os.path.isfile(cfg.quickjs_bin) else shutil.which("qjs")
    return ["--js-runtimes", f"quickjs:{qjs}"]


# Pure-Python extras pushed by install-runtime-ssh.sh (e.g. mutagen, which
# yt-dlp uses to embed m4a cover art without ffmpeg).
DATA_PYLIB = "/data/y2-dlp/pylib"


def _yt_dlp_env(cfg: Config | None = None) -> dict[str, str]:
    env = os.environ.copy()
    if cfg is not None:
        # Read by the Y2Meta plugin (y2_dlp/lookup.py): iTunes lookups on/off.
        env["Y2_DLP_ONLINE_TAGS"] = "1" if cfg.online_tags else "0"
    # Y2_DLP_ROOT: the Y2Meta plugin imports y2_dlp.metadata.
    paths = [p for p in (DATA_PYLIB,) if os.path.isdir(p)] + [Y2_DLP_ROOT]
    env["PYTHONPATH"] = os.pathsep.join(p for p in (*paths, env.get("PYTHONPATH", "")) if p)
    return env


def native_audio_selector(audio_format: str) -> str:
    """Prefer a stream already in the target codec so -x only remuxes.

    On the MT6582 re-encoding YouTube's Opus to AAC takes ~30 s for a 2-minute
    track; YouTube's native m4a (format 140, AAC) needs no re-encode (measured:
    post-processing 30 s -> ~2 s) and avoids a lossy-to-lossy transcode.
    """
    if audio_format == "m4a":
        return "bestaudio[ext=m4a]/bestaudio"
    if audio_format == "opus":
        return "bestaudio[acodec=opus]/bestaudio"
    return "bestaudio"


def build_download_cmd(cfg: Config, url: str) -> list[str]:
    """Build the yt-dlp command for audio-only download to microSD."""
    out_dir = cfg.validate_output_dir(cfg.output_dir)
    fmt = cfg.validate_format(cfg.audio_format)
    # y2_folder (Y2Meta plugin): the artist (YouTube Music or "Artist - Song"), else the channel.
    template = os.path.join(out_dir, "%(y2_folder,artist,uploader)s", "%(title)s.%(ext)s")
    cmd = [
        cfg.yt_dlp_bin,
        "-f",
        native_audio_selector(fmt),
        "-x",
        "--audio-format",
        fmt,
        "--embed-metadata",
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
    if not os.path.isfile(cfg.ffmpeg_bin) or _ffmpeg_can_convert_images(cfg):
        cmd.append("--embed-thumbnail")
    cmd.extend(_js_runtime_args(cfg))
    cmd.extend(_metadata_args(cfg))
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
    # No --js-runtimes: a flat search reads only the results page, never the
    # player JS. Adding it cost a cold daemon an extra `yt-dlp --help` probe
    # (a second zipapp start, up to 30 s) before its first search.
    return cmd


SEARCH_TIMEOUT_SECONDS = 60.0
SEARCH_TIMEOUT_MESSAGE = "Search timed out, try again"


def run_search(cfg: Config, query: str, timeout: float = SEARCH_TIMEOUT_SECONDS) -> list[SearchResult]:
    cleaned = query.strip()
    if not cleaned:
        return []
    cmd = build_search_cmd(cfg, cleaned, limit=10)
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(SEARCH_TIMEOUT_MESSAGE) from exc
    if proc.returncode != 0 and not proc.stdout.strip():
        err = (proc.stderr or "Search failed").strip().splitlines()
        raise RuntimeError(err[-1] if err else "Search failed")
    return parse_search_json_lines(proc.stdout)


def run_self_update(cfg: Config, timeout: float = 60.0) -> tuple[bool, str]:
    """Run `yt-dlp -U` and return (ok, summary_line).

    The image's /usr/bin/yt-dlp sits on the read-only rootfs, so first copy it
    to the writable /data/y2-dlp/yt-dlp and update that copy instead.
    """
    if not os.access(cfg.yt_dlp_bin, os.W_OK) and cfg.yt_dlp_bin != DATA_YT_DLP_BIN:
        try:
            Path(DATA_YT_DLP_BIN).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(cfg.yt_dlp_bin, DATA_YT_DLP_BIN)
            os.chmod(DATA_YT_DLP_BIN, 0o755)
            cfg.yt_dlp_bin = DATA_YT_DLP_BIN
        except OSError as exc:
            return False, f"Cannot make writable yt-dlp copy: {exc}"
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
            timeout=60.0,  # zipapp start-up is slow on the MT6582
            check=False,
        )
        if proc.returncode == 0:
            return proc.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    return ""


# Video mode: H.264 picture at most 480p with AAC sound, joined into an MP4
# without re-encoding; else one MP4 file that already holds both (format 18).
VIDEO_FORMAT_SELECTOR = "bv*[vcodec^=avc1][height<=480]+ba[ext=m4a]/b[ext=mp4][height<=480]"
# Picture codecs Reborn shows (reborn_core Track::video_playable).
PLAYABLE_VIDEO_CODECS = ("h264", "mpeg4", "h263", "msmpeg4v3", "vp8", "vp9")


def build_video_cmd(cfg: Config, url: str) -> list[str]:
    """Build the yt-dlp command for a film (H.264/AAC, <= 480p) into the Videos folder."""
    out_dir = cfg.validate_output_dir(cfg.video_dir)
    cmd = [
        cfg.yt_dlp_bin,
        "-f",
        VIDEO_FORMAT_SELECTOR,
        "--merge-output-format",
        "mp4",
        "--embed-metadata",
        "--no-playlist",
        "--newline",
        "--progress",
        "--download-archive",
        cfg.video_archive_path,
        "-o",
        os.path.join(out_dir, "%(title)s.%(ext)s"),
    ]
    if os.path.isfile(cfg.ffmpeg_bin):
        cmd.extend(["--ffmpeg-location", cfg.ffmpeg_bin])
    cmd.extend(_js_runtime_args(cfg))
    cmd.append(url)
    return cmd


def build_probe_cmd(cfg: Config, path: str) -> list[str]:
    return [
        cfg.ffprobe_bin, "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=codec_name", "-of", "default=nw=1:nk=1", path,
    ]


def probe_video_codec(cfg: Config, path: str) -> str | None:
    """The film's picture codec as FFmpeg names it ("h264"); "" for a file with
    no picture; None when ffprobe cannot be run (the film is then kept)."""
    try:
        proc = subprocess.run(
            build_probe_cmd(cfg, path), capture_output=True, text=True, timeout=60.0, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    lines = proc.stdout.strip().splitlines()
    return lines[0].strip().lower() if lines else ""


def unplayable_reason(codec: str | None) -> str:
    """Why the Y2 cannot show a film with this picture codec, or "" if it can."""
    if codec is None or codec in PLAYABLE_VIDEO_CODECS:
        return ""
    return f"Not playable on the Y2 ({codec.upper() or 'no picture'})"


def run_download(
    cfg: Config,
    url: str,
    on_progress: Callable[[ProgressUpdate], None],
    on_spawn: Callable[[subprocess.Popen[str]], None] | None = None,
) -> tuple[int, str]:
    """Execute yt-dlp download, streaming progress updates via callback."""
    try:
        cfg.require_sd_mounted()
    except ValueError as exc:
        return 1, f"ERROR: {exc}"
    Path(cfg.output_dir).mkdir(parents=True, exist_ok=True)
    Path(cfg.archive_path).parent.mkdir(parents=True, exist_ok=True)
    return _stream(cfg, build_download_cmd(cfg, url), on_progress, on_spawn)


def run_video_download(
    cfg: Config,
    url: str,
    on_progress: Callable[[ProgressUpdate], None],
    on_spawn: Callable[[subprocess.Popen[str]], None] | None = None,
) -> tuple[int, str]:
    """Download a film into the Videos folder, streaming progress like run_download."""
    try:
        cfg.require_sd_mounted()
    except ValueError as exc:
        return 1, f"ERROR: {exc}"
    Path(cfg.video_dir).mkdir(parents=True, exist_ok=True)
    Path(cfg.video_archive_path).parent.mkdir(parents=True, exist_ok=True)
    return _stream(cfg, build_video_cmd(cfg, url), on_progress, on_spawn)


def _stream(
    cfg: Config,
    cmd: list[str],
    on_progress: Callable[[ProgressUpdate], None],
    on_spawn: Callable[[subprocess.Popen[str]], None] | None,
) -> tuple[int, str]:
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        env=_yt_dlp_env(cfg),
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
