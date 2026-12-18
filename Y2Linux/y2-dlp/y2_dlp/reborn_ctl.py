"""Client for Reborn's control socket (/run/reborn/control.sock).

The companion web page drives the player through it: what is playing, the
transport (play/pause, next, previous, seek, volume), playing a file from the
library and a library rescan. One request per connection: a JSON line
`{"version": 1, "id": n, "command": {...}}`, answered by one JSON line
`{"version": 1, "id": n, "ok": bool, "result": ..., "error": ...}`
(Y2Reborn crates/reborn-control).
"""

from __future__ import annotations

import itertools
import json
import os
import socket
from typing import Any

SOCKET_PATH = os.environ.get("Y2_DLP_REBORN_SOCKET", "/run/reborn/control.sock")
TIMEOUT = 5.0
MAX_REPLY = 2 * 1024 * 1024
_ids = itertools.count(1)


class RebornError(Exception):
    """Reborn could not be reached, or refused the command."""


def call(command: dict[str, Any], socket_path: str | None = None, timeout: float = TIMEOUT) -> Any:
    """Send one command; return its `result`, or raise RebornError."""
    path = socket_path or SOCKET_PATH
    request = {"version": 1, "id": next(_ids), "command": command}
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(timeout)
            sock.connect(path)
            sock.sendall((json.dumps(request) + "\n").encode("utf-8"))
            data = bytearray()
            while len(data) <= MAX_REPLY:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                data.extend(chunk)
                if data.endswith(b"\n"):
                    break
    except OSError as exc:
        raise RebornError(f"The player is not answering ({exc})") from exc
    try:
        reply = json.loads(data.decode("utf-8", errors="replace"))
    except json.JSONDecodeError as exc:
        raise RebornError("The player gave an unreadable answer") from exc
    if not isinstance(reply, dict) or not reply.get("ok"):
        error = reply.get("error") if isinstance(reply, dict) else None
        raise RebornError(str(error or "The player refused the command"))
    return reply.get("result")


def status(socket_path: str | None = None) -> dict[str, Any]:
    result = call({"op": "status"}, socket_path)
    return result if isinstance(result, dict) else {}


# Playback actions as the web page names them -> Reborn's PlaybackAction.
_ACTIONS = {"play", "pause", "resume", "stop", "next", "previous", "seek", "volume", "play_path"}


def playback(action: str, value: Any = None, socket_path: str | None = None) -> Any:
    """One transport action. `seek` takes milliseconds, `volume` 0..100,
    `play_path` a library file's path."""
    if action not in _ACTIONS:
        raise RebornError(f"Unknown playback action: {action}")
    inner: dict[str, Any] = {"action": action}
    if action == "seek":
        inner["value"] = max(0, int(value or 0))
    elif action == "volume":
        inner["value"] = max(0, min(100, int(value or 0)))
    elif action in ("play", "play_path"):
        if value in (None, ""):
            raise RebornError(f"{action} needs a value")
        inner["value"] = int(value) if action == "play" else str(value)
    return call({"op": "playback", "action": inner}, socket_path)


def scan(socket_path: str | None = None) -> Any:
    """Ask Reborn to rescan the library (after files changed)."""
    return call({"op": "scan"}, socket_path)


def phone_done(token: str, socket_path: str | None = None) -> Any:
    """The phone finished a song's Edit Metadata / Delete Track: Reborn closes
    the QR code it shows for `token` ("Done on phone")."""
    return call({"op": "phone_done", "token": str(token)}, socket_path)


def now_playing(socket_path: str | None = None) -> dict[str, Any]:
    """What the Now Playing remote shows, flattened from Reborn's status."""
    st = status(socket_path)
    pb = st.get("playback") or {}
    track = pb.get("track") or {}
    state = str(pb.get("state") or "stopped").lower()
    return {
        "available": True,
        "state": state,
        "playing": state in ("playing", "buffering"),
        "title": str(track.get("title") or ""),
        "artist": str(track.get("artist") or ""),
        "album": str(track.get("album") or ""),
        "path": str(track.get("path") or ""),
        "radio": bool(track.get("radio")),
        "track_id": pb.get("track_id"),
        "position_ms": int(pb.get("position_ms") or 0),
        "duration_ms": int(pb.get("duration_ms") or track.get("duration_ms") or 0),
        "volume": pb.get("volume"),
        "queue_position": int(pb.get("queue_position") or 0),
        "queue_length": int(pb.get("queue_length") or 0),
        "scanning": bool((st.get("library") or {}).get("scanning")),
    }
