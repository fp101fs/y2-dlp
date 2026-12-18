"""Thread-safe download queue, status.json writer, and queue.txt watcher."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from . import __version__
from .ai import DEFAULT_ENDPOINT as DEFAULT_AI_ENDPOINT
from .ai import DEFAULT_MODEL as DEFAULT_AI_MODEL
from .ai import check_endpoint, check_model
from .ai_job import AiRetagJob
from .config import Config
from .runner import (
    PHASE_DETAILS,
    ProgressUpdate,
    get_yt_dlp_version,
    probe_video_codec,
    run_download,
    run_search,
    run_self_update,
    run_video_download,
    unplayable_reason,
)
from .sdcard import READ_ONLY_MESSAGE, WriteWindow, short_write
from .tokens import TokenStore
from .workload import WorkloadLease

MAX_HISTORY_ITEMS = 50
# snapshot() runs for every yt-dlp progress line and every status poll; the
# Wi-Fi address changes rarely and its fallback spawns `ip` (1 s timeout).
WIFI_IP_TTL_SECONDS = 5.0


def detect_wifi_ip() -> str:
    """Best-effort non-blocking detection of the device's LAN IPv4 address."""
    # Prefer a UDP route probe (no packets sent, instant on Linux/macOS).
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.settimeout(0.2)
        sock.connect(("192.0.2.1", 80))
        ip = sock.getsockname()[0]
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    finally:
        sock.close()
    # Fallback: parse `ip -4 addr show wlan0` on Linux targets.
    try:
        proc = subprocess.run(
            ["ip", "-4", "-o", "addr", "show", "dev", "wlan0"],
            capture_output=True,
            text=True,
            timeout=1.0,
            check=False,
        )
        if proc.returncode == 0:
            for token in proc.stdout.split():
                if "/" in token and token[0].isdigit():
                    candidate = token.split("/", 1)[0]
                    if not candidate.startswith("127."):
                        return candidate
    except (OSError, subprocess.TimeoutExpired):
        pass
    return ""


@dataclass
class QueueItem:
    id: str
    url: str
    title: str = ""
    channel: str = ""
    mode: str = "audio"  # audio | video (config.MODES)
    state: str = "queued"  # queued | downloading | converting | done | error
    percent: float = 0.0
    speed: str = ""
    eta: str = ""
    error: str = ""
    output_path: str = ""
    # Real yt-dlp phase (runner.PHASES) while active, "" otherwise; detail is
    # a short human label ("Solving YouTube challenge"); phase_started_at feeds
    # phase_elapsed so clients can show how long the current phase has run.
    phase: str = ""
    detail: str = ""
    phase_started_at: float = 0.0
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def set_phase(self, phase: str, detail: str = "") -> None:
        if phase != self.phase:
            self.phase_started_at = time.time() if phase else 0.0
        self.phase = phase
        self.detail = detail

    def to_dict(self) -> dict[str, Any]:
        elapsed = (
            max(0, int(time.time() - self.phase_started_at)) if self.phase_started_at else 0
        )
        return {
            "id": self.id,
            "url": self.url,
            "title": self.title or self.url,
            "channel": self.channel,
            "mode": self.mode,
            "state": self.state,
            "percent": round(self.percent, 1),
            "speed": self.speed,
            "eta": self.eta,
            "error": self.error,
            "output_path": self.output_path,
            "phase": self.phase,
            "detail": self.detail,
            "phase_elapsed": elapsed,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class DownloadManager:
    """Manages queued/active/completed downloads, status.json, and queue.txt watching."""

    def __init__(
        self,
        cfg: Config,
        download_fn: Callable[
            [Config, str, Callable[[ProgressUpdate], None], Callable[[subprocess.Popen[str]], None] | None],
            tuple[int, str],
        ] = run_download,
        video_download_fn: Callable[
            [Config, str, Callable[[ProgressUpdate], None], Callable[[subprocess.Popen[str]], None] | None],
            tuple[int, str],
        ] = run_video_download,
        probe_fn: Callable[[Config, str], str | None] = probe_video_codec,
        search_fn: Callable[[Config, str], list[Any]] = run_search,
        update_fn: Callable[[Config], tuple[bool, str]] = run_self_update,
        ip_fn: Callable[[], str] = detect_wifi_ip,
        window_fn: Callable[[], Any] = WriteWindow,
        lease_fn: Callable[[], Any] = WorkloadLease,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.cfg = cfg
        self._window_fn = window_fn
        self._download_fn = download_fn
        self._video_download_fn = video_download_fn
        self._probe_fn = probe_fn
        self._search_fn = search_fn
        self._update_fn = update_fn
        self._ip_fn = ip_fn
        self._lease_fn = lease_fn
        self._clock = clock
        self._ip_lock = threading.Lock()
        self._ip_cache: tuple[float, str] | None = None
        # A song's Edit Metadata / Delete Track from Reborn's hold menu (shared with the web page).
        self.tokens = TokenStore(clock=clock)
        # Re-tagging songs with the AI, one job at a time (status.json "ai_retag").
        self.ai_job = AiRetagJob(cfg, on_change=self.write_status, lease_fn=lease_fn, window_fn=window_fn)

        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._stop = threading.Event()
        self._items: list[QueueItem] = []
        self._active_proc: subprocess.Popen[str] | None = None
        self._active_id: str | None = None
        self._cancelled_ids: set[str] = set()
        self._paused: bool = False
        self._updating: bool = False
        self._update_message: str = ""
        self._yt_dlp_version: str = ""
        # `yt-dlp --version` takes seconds on the Y2: never block start-up on it.
        threading.Thread(target=self._refresh_yt_dlp_version, daemon=True).start()

        self._worker_thread: threading.Thread | None = None
        self._watcher_thread: threading.Thread | None = None

    def start(self) -> None:
        self._stop.clear()
        self.write_status()
        self._worker_thread = threading.Thread(
            target=self._worker_loop, name="y2-dlp-worker", daemon=True
        )
        self._watcher_thread = threading.Thread(
            target=self._watcher_loop, name="y2-dlp-queue-watch", daemon=True
        )
        self._worker_thread.start()
        self._watcher_thread.start()

    def stop(self) -> None:
        self._stop.set()
        self.ai_job.cancel()
        with self._cond:
            if self._active_proc is not None:
                try:
                    self._active_proc.terminate()
                except OSError:
                    pass
            self._cond.notify_all()
        if self._worker_thread is not None:
            self._worker_thread.join(timeout=3.0)
        if self._watcher_thread is not None:
            self._watcher_thread.join(timeout=3.0)

    def enqueue(self, url: str, title: str = "", channel: str = "", mode: str = "audio") -> QueueItem:
        cleaned = url.strip()
        if not cleaned or not cleaned.startswith(("http://", "https://")):
            raise ValueError("URL must start with http:// or https://")
        mode = self.cfg.validate_mode(mode)
        with self._cond:
            for existing in self._items:
                if (
                    existing.url == cleaned
                    and existing.mode == mode
                    and existing.state in ("queued", "downloading", "converting")
                ):
                    return existing
            item = QueueItem(
                id=uuid.uuid4().hex[:10],
                url=cleaned,
                title=title.strip() or cleaned,
                channel=channel.strip(),
                mode=mode,
            )
            self._items.append(item)
            self._trim_history_locked()
            self._cond.notify_all()
        self.write_status()
        return item

    def cancel(self, item_id: str) -> bool:
        proc_to_kill: subprocess.Popen[str] | None = None
        with self._cond:
            target = self._find_locked(item_id)
            if target is None:
                return False
            if target.state == "queued":
                self._items = [it for it in self._items if it.id != item_id]
            elif target.state in ("downloading", "converting") and self._active_id == item_id:
                self._cancelled_ids.add(item_id)
                proc_to_kill = self._active_proc
                target.state = "error"
                target.error = "Cancelled"
                target.speed = ""
                target.eta = ""
                target.set_phase("")
                target.updated_at = time.time()
            else:
                self._items = [it for it in self._items if it.id != item_id]
            self._cond.notify_all()
        if proc_to_kill is not None:
            try:
                proc_to_kill.terminate()
            except OSError:
                pass
        self.write_status()
        return True

    def retry(self, item_id: str) -> bool:
        with self._cond:
            target = self._find_locked(item_id)
            if target is None or target.state != "error":
                return False
            target.state = "queued"
            target.percent = 0.0
            target.speed = ""
            target.eta = ""
            target.error = ""
            target.set_phase("")
            target.updated_at = time.time()
            self._cancelled_ids.discard(item_id)
            self._cond.notify_all()
        self.write_status()
        return True

    def clear_finished(self) -> int:
        with self._cond:
            before = len(self._items)
            self._items = [
                it for it in self._items if it.state not in ("done", "error")
            ]
            removed = before - len(self._items)
        self.write_status()
        return removed

    def toggle_pause(self) -> bool:
        with self._cond:
            self._paused = not self._paused
            paused = self._paused
            self._cond.notify_all()
        self.write_status()
        return paused

    def set_config(
        self,
        audio_format: str | None = None,
        output_dir: str | None = None,
        online_tags: bool | None = None,
        ai_endpoint: str | None = None,
        ai_model: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            if audio_format is not None:
                self.cfg.audio_format = self.cfg.validate_format(audio_format)
            if output_dir is not None:
                self.cfg.output_dir = self.cfg.validate_output_dir(output_dir)
            if online_tags is not None:
                self.cfg.online_tags = online_tags
            if ai_endpoint is not None:
                self.cfg.ai_endpoint = check_endpoint(ai_endpoint or DEFAULT_AI_ENDPOINT)
            if ai_model is not None:
                self.cfg.ai_model = check_model(ai_model or DEFAULT_AI_MODEL)
            public = self.cfg.to_public_dict()
        self.write_status()
        # config.json lives on the card: save it inside a short write window.
        with short_write() as (ok, err):
            try:
                if not ok:
                    raise OSError(err)
                self.cfg.save()
            except OSError as exc:
                raise RuntimeError(f"Setting applied but not saved: {exc}") from exc
        return public

    def search(self, query: str) -> list[dict[str, object]]:
        # A search from the web UI may run while the player is dark.
        with self._lease_fn():
            results = self._search_fn(self.cfg, query)
        return [r.to_dict() if hasattr(r, "to_dict") else dict(r) for r in results]

    def trigger_update(self) -> tuple[bool, str]:
        with self._lock:
            if self._updating:
                return True, "Update already in progress"
            self._updating = True
            self._update_message = "Updating yt-dlp..."
        self.write_status()

        def _do_update() -> None:
            with self._lease_fn():
                ok, msg = self._update_fn(self.cfg)
                ver = get_yt_dlp_version(self.cfg) if ok else ""
            with self._lock:
                self._updating = False
                self._update_message = msg
                if ver:
                    self._yt_dlp_version = ver
            self.write_status()

        threading.Thread(target=_do_update, name="y2-dlp-update", daemon=True).start()
        return True, "Updating yt-dlp..."

    def _refresh_yt_dlp_version(self) -> None:
        ver = get_yt_dlp_version(self.cfg)
        if ver:
            with self._lock:
                self._yt_dlp_version = ver
            self.write_status()

    def scan_queue_file(self) -> int:
        """Read `/media/sd/y2-dlp/queue.txt`, enqueue new URLs, and clear processed lines."""
        qpath = Path(self.cfg.queue_file)
        if not qpath.is_file():
            return 0
        try:
            raw_lines = qpath.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            return 0
        added = 0
        kept: list[str] = []
        for line in raw_lines:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                kept.append(line)
                continue
            if stripped.startswith(("http://", "https://")):
                try:
                    self.enqueue(stripped)
                    added += 1
                except ValueError:
                    kept.append(line)
            else:
                kept.append(line)
        if added > 0:
            with short_write():
                try:
                    tmp = qpath.with_suffix(".txt.tmp")
                    content = ("\n".join(kept) + "\n") if kept else ""
                    tmp.write_text(content, encoding="utf-8")
                    os.replace(tmp, qpath)
                except OSError:
                    pass
        return added

    def wifi_ip(self) -> str:
        """The Wi-Fi address, re-detected at most every WIFI_IP_TTL_SECONDS."""
        with self._ip_lock:
            now = self._clock()
            cached = self._ip_cache
            if cached is not None and now - cached[0] < WIFI_IP_TTL_SECONDS:
                return cached[1]
            ip = self._ip_fn()
            self._ip_cache = (now, ip)
            return ip

    def snapshot(self) -> dict[str, Any]:
        wifi_ip = self.wifi_ip()
        web_url = f"http://{wifi_ip}:{self.cfg.listen_port}" if wifi_ip else ""
        with self._lock:
            items = [it.to_dict() for it in self._items]
            active = next(
                (it.to_dict() for it in self._items if it.state in ("downloading", "converting")),
                None,
            )
            queued_count = sum(1 for it in self._items if it.state == "queued")
            return {
                "version": __version__,
                "paused": self._paused,
                "wifi_ip": wifi_ip,
                "web_url": web_url,
                "yt_dlp_version": self._yt_dlp_version,
                "updating": self._updating,
                "update_message": self._update_message,
                "config": self.cfg.to_public_dict(),
                "active": active,
                "queued_count": queued_count,
                "items": items,
                "ai_retag": self.ai_job.snapshot(),
                "updated_at": time.time(),
            }

    def write_status(self) -> None:
        data = self.snapshot()
        target = Path(self.cfg.status_path)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            os.replace(tmp, target)
        except OSError:
            pass

    def _find_locked(self, item_id: str) -> QueueItem | None:
        for it in self._items:
            if it.id == item_id:
                return it
        return None

    def _trim_history_locked(self) -> None:
        finished = [it for it in self._items if it.state in ("done", "error")]
        if len(finished) <= MAX_HISTORY_ITEMS:
            return
        drop_ids = {it.id for it in finished[:-MAX_HISTORY_ITEMS]}
        self._items = [it for it in self._items if it.id not in drop_ids]

    def _watcher_loop(self) -> None:
        while not self._stop.is_set():
            self.scan_queue_file()
            self._stop.wait(timeout=self.cfg.queue_poll_seconds)

    def _worker_loop(self) -> None:
        while not self._stop.is_set():
            with self._cond:
                next_item = None
                if not self._paused:
                    next_item = next((it for it in self._items if it.state == "queued"), None)
                if next_item is None:
                    self._cond.wait(timeout=1.0)
                    continue
                next_item.state = "downloading"
                next_item.percent = 0.0
                next_item.speed = ""
                next_item.eta = ""
                next_item.error = ""
                next_item.set_phase("starting", PHASE_DETAILS["starting"])
                next_item.updated_at = time.time()
                self._active_id = next_item.id
            self.write_status()
            self._process_item(next_item)

    def _check_film(self, item: QueueItem) -> tuple[int, str]:
        """A film the Y2 cannot show (HEVC, AV1) is reported and removed, not
        left in Videos. Runs inside the card's write window."""
        path = item.output_path
        if not path or not os.path.isfile(path):
            return 0, ""  # already in the archive: nothing new was written
        reason = unplayable_reason(self._probe_fn(self.cfg, path))
        if not reason:
            return 0, ""
        try:
            os.remove(path)
        except OSError:
            pass
        with self._lock:
            item.output_path = ""
        return 1, reason

    def _process_item(self, item: QueueItem) -> None:
        # Keep the player awake, its cores online and its Wi-Fi up for the
        # whole download (see workload.py): dark on battery it used to
        # suspend mid-download.
        with self._lease_fn():
            self._process_item_leased(item)

    def _process_item_leased(self, item: QueueItem) -> None:
        # Unlock the card (and prove it is writable) before yt-dlp spends
        # ~2 min solving YouTube's challenge, not after.
        window = self._window_fn()
        ok_sd, sd_err = window.open()
        if not ok_sd:
            with self._lock:
                item.state = "error"
                item.error = sd_err
                item.set_phase("")
                item.updated_at = time.time()
                self._active_id = None
                self._active_proc = None
            self.write_status()
            return

        def on_progress(upd: ProgressUpdate) -> None:
            with self._lock:
                if item.id in self._cancelled_ids:
                    return
                item.state = upd.state
                if upd.percent is not None:
                    item.percent = upd.percent
                if upd.speed is not None:
                    item.speed = upd.speed
                if upd.eta is not None:
                    item.eta = upd.eta
                if upd.phase is not None:
                    item.set_phase(upd.phase, upd.detail or "")
                if upd.output_path:
                    item.output_path = upd.output_path
                    if item.title == item.url:
                        item.title = Path(upd.output_path).stem
                item.updated_at = time.time()
            self.write_status()

        def on_spawn(proc: subprocess.Popen[str]) -> None:
            with self._lock:
                self._active_proc = proc

        fetch = self._video_download_fn if item.mode == "video" else self._download_fn
        try:
            rc, last_err = fetch(self.cfg, item.url, on_progress, on_spawn)
            if rc == 0 and item.mode == "video" and item.id not in self._cancelled_ids:
                rc, last_err = self._check_film(item)
        except Exception as exc:  # noqa: BLE001
            rc, last_err = 1, str(exc)
        finally:
            window.close()
        if rc != 0 and "Read-only file system" in (last_err or ""):
            last_err = READ_ONLY_MESSAGE

        with self._lock:
            cancelled = item.id in self._cancelled_ids
            self._cancelled_ids.discard(item.id)
            self._active_proc = None
            self._active_id = None
            if cancelled:
                item.state = "error"
                item.error = "Cancelled"
            elif rc == 0:
                item.state = "done"
                item.percent = 100.0
                item.speed = ""
                item.eta = ""
            else:
                item.state = "error"
                item.error = last_err or f"yt-dlp exited with code {rc}"
                item.speed = ""
                item.eta = ""
            item.set_phase("")
            item.updated_at = time.time()
            self._trim_history_locked()
        self.write_status()
