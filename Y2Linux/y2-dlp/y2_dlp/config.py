"""Configuration and safe-storage validation for y2-dlp."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .ai import DEFAULT_ENDPOINT as DEFAULT_AI_ENDPOINT
from .ai import DEFAULT_MODEL as DEFAULT_AI_MODEL
from .ai import check_endpoint, check_model

VALID_FORMATS = ("m4a", "opus", "mp3")
DEFAULT_SDCARD_ROOT = "/media/sd"
DEFAULT_OUTPUT_DIR = "/media/sd/Music/y2-dlp"
# Films go where Reborn lists them as Videos (the scan reads the whole card).
DEFAULT_VIDEO_DIR = "/media/sd/Videos"
MODES = ("audio", "video")
DEFAULT_STATE_DIR = "/media/sd/y2-dlp"
DEFAULT_RUN_DIR = "/run/y2-dlp"
# Writable copy on the Y2DATA partition; `yt-dlp -U` cannot replace the
# image-installed /usr/bin/yt-dlp, so updates land here and win over it.
DATA_YT_DLP_BIN = "/data/y2-dlp/yt-dlp"


@dataclass
class Config:
    audio_format: str = "m4a"
    output_dir: str = DEFAULT_OUTPUT_DIR
    video_dir: str = DEFAULT_VIDEO_DIR
    archive_path: str = f"{DEFAULT_STATE_DIR}/archive.txt"
    # Its own archive, so a song kept as audio can still be fetched as a film.
    video_archive_path: str = f"{DEFAULT_STATE_DIR}/archive-video.txt"
    queue_file: str = f"{DEFAULT_STATE_DIR}/queue.txt"
    config_path: str = f"{DEFAULT_STATE_DIR}/config.json"
    # The tags AI re-tagging replaced, for undo (y2_dlp/ai_retag.py).
    ai_undo_path: str = f"{DEFAULT_STATE_DIR}/ai-undo.jsonl"
    status_path: str = f"{DEFAULT_RUN_DIR}/status.json"
    socket_path: str = f"{DEFAULT_RUN_DIR}/control.sock"
    yt_dlp_bin: str = "/usr/bin/yt-dlp"
    ffmpeg_bin: str = "/usr/bin/ffmpeg"
    ffprobe_bin: str = "/usr/bin/ffprobe"
    quickjs_bin: str = "/usr/bin/qjs"
    listen_host: str = "0.0.0.0"
    listen_port: int = 8080
    queue_poll_seconds: float = 3.0
    # Look up album, year, genre, track number and square cover art on
    # iTunes for ordinary uploads (y2_dlp/lookup.py, 0.2.4).
    online_tags: bool = True
    # The chat model (y2_dlp/ai.py): any OpenAI-compatible endpoint; the
    # default is Kilo Code's keyless gateway. The key is only for other
    # endpoints, set in config.json by hand, and never shown on the page.
    ai_endpoint: str = DEFAULT_AI_ENDPOINT
    ai_model: str = DEFAULT_AI_MODEL
    ai_api_key: str = ""

    def validate_output_dir(self, path: str) -> str:
        """Ensure media downloads only target microSD unless explicitly overridden for tests."""
        cleaned = os.path.normpath(path.strip())
        if not cleaned or not os.path.isabs(cleaned):
            raise ValueError("Output directory must be an absolute path")
        allow_any = os.environ.get("Y2_DLP_ALLOW_ANY_OUTPUT_DIR") == "1"
        if not allow_any:
            sd_root = os.path.normpath(os.environ.get("Y2_DLP_SDCARD_ROOT", DEFAULT_SDCARD_ROOT))
            if cleaned != sd_root and not cleaned.startswith(sd_root + os.sep):
                raise ValueError(
                    f"Refusing to write media outside microSD ({sd_root}): {cleaned}"
                )
        return cleaned

    def require_sd_mounted(self) -> None:
        """Without a card, /media/sd is a bare rootfs directory: never download there."""
        if os.environ.get("Y2_DLP_ALLOW_ANY_OUTPUT_DIR") == "1":
            return
        sd_root = os.path.normpath(os.environ.get("Y2_DLP_SDCARD_ROOT", DEFAULT_SDCARD_ROOT))
        if not os.path.ismount(sd_root):
            raise ValueError(f"No microSD card mounted at {sd_root}")
        # Mounted is not enough: a protected or damaged card is mounted ro.
        try:
            read_only = bool(os.statvfs(sd_root).f_flag & os.ST_RDONLY)
        except OSError:
            read_only = True
        if read_only or not os.access(sd_root, os.W_OK):
            raise ValueError("microSD is read-only - check/repair the card")

    def validate_format(self, audio_format: str) -> str:
        fmt = audio_format.strip().lower()
        if fmt not in VALID_FORMATS:
            raise ValueError(f"Unsupported audio format {fmt!r}; choose from {VALID_FORMATS}")
        return fmt

    def validate_mode(self, mode: str) -> str:
        cleaned = (mode or "audio").strip().lower()
        if cleaned not in MODES:
            raise ValueError(f"Unknown mode {cleaned!r}; choose audio or video")
        return cleaned

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "audio_format": self.audio_format,
            "output_dir": self.output_dir,
            "video_dir": self.video_dir,
            "archive_path": self.archive_path,
            "queue_file": self.queue_file,
            "listen_port": self.listen_port,
            "online_tags": self.online_tags,
            "ai_endpoint": self.ai_endpoint,
            "ai_model": self.ai_model,
            "ai_default_endpoint": DEFAULT_AI_ENDPOINT,
            "ai_default_model": DEFAULT_AI_MODEL,
        }

    def save(self) -> None:
        target = Path(self.config_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".json.tmp")
        payload = {
            "audio_format": self.audio_format,
            "output_dir": self.output_dir,
            "listen_port": self.listen_port,
            "online_tags": self.online_tags,
            "ai_endpoint": self.ai_endpoint,
            "ai_model": self.ai_model,
        }
        if self.ai_api_key:
            payload["ai_api_key"] = self.ai_api_key
        tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, target)

    @classmethod
    def load(cls, config_path: str | None = None) -> "Config":
        cfg = cls()
        if env_state := os.environ.get("Y2_DLP_STATE_DIR"):
            cfg.archive_path = os.path.join(env_state, "archive.txt")
            cfg.queue_file = os.path.join(env_state, "queue.txt")
            cfg.config_path = os.path.join(env_state, "config.json")
            cfg.video_archive_path = os.path.join(env_state, "archive-video.txt")
            cfg.ai_undo_path = os.path.join(env_state, "ai-undo.jsonl")
        if env_run := os.environ.get("Y2_DLP_RUN_DIR"):
            cfg.status_path = os.path.join(env_run, "status.json")
            cfg.socket_path = os.path.join(env_run, "control.sock")
        if env_out := os.environ.get("Y2_DLP_OUTPUT_DIR"):
            cfg.output_dir = cfg.validate_output_dir(env_out)
        if env_video := os.environ.get("Y2_DLP_VIDEO_DIR"):
            cfg.video_dir = cfg.validate_output_dir(env_video)
        if env_bin := os.environ.get("Y2_DLP_BIN"):
            cfg.yt_dlp_bin = env_bin
        elif os.access(DATA_YT_DLP_BIN, os.X_OK):
            cfg.yt_dlp_bin = DATA_YT_DLP_BIN
        if env_ff := os.environ.get("Y2_DLP_FFMPEG"):
            cfg.ffmpeg_bin = env_ff
        if env_probe := os.environ.get("Y2_DLP_FFPROBE"):
            cfg.ffprobe_bin = env_probe
        if env_port := os.environ.get("Y2_DLP_PORT"):
            cfg.listen_port = int(env_port)
        if config_path:
            cfg.config_path = config_path

        path = Path(cfg.config_path)
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    if "audio_format" in data:
                        cfg.audio_format = cfg.validate_format(str(data["audio_format"]))
                    if "output_dir" in data:
                        cfg.output_dir = cfg.validate_output_dir(str(data["output_dir"]))
                    if "listen_port" in data:
                        port = int(data["listen_port"])
                        if 1024 <= port <= 65535:
                            cfg.listen_port = port
                    if isinstance(data.get("online_tags"), bool):
                        cfg.online_tags = data["online_tags"]
                    if "ai_endpoint" in data:
                        cfg.ai_endpoint = check_endpoint(str(data["ai_endpoint"]))
                    if "ai_model" in data:
                        cfg.ai_model = check_model(str(data["ai_model"]))
                    if isinstance(data.get("ai_api_key"), str):
                        cfg.ai_api_key = data["ai_api_key"].strip()
            except (OSError, ValueError, TypeError):
                pass
        return cfg

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)
