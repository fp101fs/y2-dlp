"""Local Unix domain socket IPC server for Y2Reborn and CLI clients."""

from __future__ import annotations

import json
import os
import socket
import threading
from pathlib import Path
from typing import Any

from .ai_job import song_paths
from .library import Library, library_roots
from .queue import DownloadManager


def handle_command(manager: DownloadManager, req: dict[str, Any]) -> dict[str, Any]:
    """Dispatch a single JSON IPC command against the DownloadManager."""
    cmd = str(req.get("cmd") or "").strip().lower()
    try:
        if cmd == "status":
            return {"ok": True, "status": manager.snapshot()}
        if cmd == "enqueue":
            item = manager.enqueue(
                url=str(req.get("url") or ""),
                title=str(req.get("title") or ""),
                channel=str(req.get("channel") or ""),
                mode=str(req.get("mode") or "audio"),
            )
            return {"ok": True, "item": item.to_dict()}
        if cmd == "cancel":
            removed = manager.cancel(str(req.get("id") or ""))
            return {"ok": removed, "error": "" if removed else "Item not found"}
        if cmd == "retry":
            retried = manager.retry(str(req.get("id") or ""))
            return {"ok": retried, "error": "" if retried else "Item cannot be retried"}
        if cmd == "clear_finished":
            count = manager.clear_finished()
            return {"ok": True, "removed": count}
        if cmd == "toggle_pause":
            paused = manager.toggle_pause()
            return {"ok": True, "paused": paused}
        if cmd == "scan_queue":
            added = manager.scan_queue_file()
            return {"ok": True, "added": added}
        if cmd == "search":
            query = str(req.get("query") or "").strip()
            if not query:
                return {"ok": False, "error": "Empty search query", "results": []}
            results = manager.search(query)
            return {"ok": True, "results": results}
        if cmd == "set_config":
            audio_format = req.get("audio_format")
            output_dir = req.get("output_dir")
            online_tags = req.get("online_tags")
            if online_tags is not None and not isinstance(online_tags, bool):
                return {"ok": False, "error": "online_tags must be true or false"}
            cfg = manager.set_config(
                audio_format=str(audio_format) if audio_format is not None else None,
                output_dir=str(output_dir) if output_dir is not None else None,
                online_tags=online_tags,
                ai_endpoint=str(req["ai_endpoint"]) if req.get("ai_endpoint") is not None else None,
                ai_model=str(req["ai_model"]) if req.get("ai_model") is not None else None,
            )
            return {"ok": True, "config": cfg}
        if cmd == "ai_retag":
            paths = req.get("paths")
            if not isinstance(paths, (list, str)):
                return {"ok": False, "error": "paths must be a list of songs or folders"}
            return start_ai_retag(manager, paths)
        if cmd == "ai_retag_all":
            return start_ai_retag(manager, library_roots())
        if cmd == "ai_retag_cancel":
            cancelled = manager.ai_job.cancel()
            return {"ok": True, "cancelled": cancelled, "ai_retag": manager.ai_job.snapshot()}
        if cmd == "ai_undo":
            if not manager.ai_job.undo():
                return {"ok": False, "error": BUSY}
            return {"ok": True, "ai_retag": manager.ai_job.snapshot()}
        if cmd == "issue_token":
            return issue_token(manager, req)
        if cmd == "update_yt_dlp":
            ok, msg = manager.trigger_update()
            return {"ok": ok, "message": msg}
        return {"ok": False, "error": f"Unknown command: {cmd}"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


BUSY = "Fixing tags with AI is already running"
# One request line at most. An `ai_retag` of a big artist or folder lists
# every song's path (~150 bytes each): 4 MiB holds a whole library.
MAX_REQUEST = 4 * 1024 * 1024


def start_ai_retag(manager: DownloadManager, paths: list[Any] | str) -> dict[str, Any]:
    """Start the AI re-tag job over songs and folders of the library.
    Progress then shows in the status under "ai_retag"."""
    songs, ignored = song_paths(paths)
    if not songs:
        return {"ok": False, "error": "No songs to fix", "ignored": ignored}
    if not manager.ai_job.start(songs):
        return {"ok": False, "error": BUSY}
    return {"ok": True, "total": len(songs), "ignored": ignored, "ai_retag": manager.ai_job.snapshot()}


def issue_token(manager: DownloadManager, req: dict[str, Any]) -> dict[str, Any]:
    """A one-time phone address for a song's Edit Metadata or Delete Track
    (Reborn shows it as a QR code): `{"path", "action": "edit"|"delete"}`."""
    path = str(req.get("path") or "")
    action = str(req.get("action") or "")
    Library().check(path)  # inside the library, and there
    ip = manager.wifi_ip()
    if not ip:
        return {"ok": False, "error": "Connect Wi-Fi to finish this on your phone"}
    ticket = manager.tokens.issue(path, action)
    url = f"http://{ip}:{manager.cfg.listen_port}/?{action}={ticket.token}"
    return {"ok": True, "token": ticket.token, "url": url}


class IpcServer:
    """Line-delimited JSON server over a local Unix domain socket."""

    def __init__(self, socket_path: str, manager: DownloadManager) -> None:
        self.socket_path = socket_path
        self.manager = manager
        self._sock: socket.socket | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._sock_ino: int | None = None

    def start(self) -> None:
        sock_file = Path(self.socket_path)
        sock_file.parent.mkdir(parents=True, exist_ok=True)
        if sock_file.exists():
            sock_file.unlink()
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._sock.bind(self.socket_path)
        os.chmod(self.socket_path, 0o660)
        self._sock_ino = os.stat(self.socket_path).st_ino
        self._sock.listen(16)
        self._sock.settimeout(0.5)
        self._thread = threading.Thread(target=self._serve_loop, name="y2-dlp-ipc", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        # A replacement daemon may already have bound a new socket at this
        # path while we were shutting down: only remove the one we created.
        try:
            if self._sock_ino is not None and os.stat(self.socket_path).st_ino == self._sock_ino:
                os.unlink(self.socket_path)
        except OSError:
            pass

    def _serve_loop(self) -> None:
        assert self._sock is not None
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(
                target=self._handle_conn, args=(conn,), name="y2-dlp-ipc-client", daemon=True
            ).start()

    def _handle_conn(self, conn: socket.socket) -> None:
        with conn:
            conn.settimeout(30.0)
            data = bytearray()
            while len(data) < MAX_REQUEST:
                chunk = conn.recv(65536)
                if not chunk:
                    break
                data.extend(chunk)
                if b"\n" in chunk:
                    break
            raw = data.decode("utf-8", errors="replace").strip()
            if not raw:
                return
            try:
                req = json.loads(raw)
                if not isinstance(req, dict):
                    resp = {"ok": False, "error": "Request must be a JSON object"}
                else:
                    resp = handle_command(self.manager, req)
            except json.JSONDecodeError as exc:
                resp = {"ok": False, "error": f"Invalid JSON: {exc}"}
            encoded = (json.dumps(resp) + "\n").encode("utf-8")
            try:
                conn.sendall(encoded)
            except OSError:
                pass


def send_ipc_request(socket_path: str, payload: dict[str, Any], timeout: float = 30.0) -> dict[str, Any]:
    """Client helper to send one JSON request over the Unix socket."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        sock.connect(socket_path)
        sock.sendall((json.dumps(payload) + "\n").encode("utf-8"))
        chunks: list[bytes] = []
        while True:
            chunk = sock.recv(4096)
            if not chunk:
                break
            chunks.append(chunk)
            if b"\n" in chunk:
                break
    return json.loads(b"".join(chunks).decode("utf-8"))
