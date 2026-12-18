"""Zero-dependency LAN companion web UI (port 8080): downloads, the library,
the tag editor and a Now Playing remote for the Y2 (page in web_page.py)."""

from __future__ import annotations

import base64
import binascii
import json
import threading
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable

from . import ai, companion, reborn_ctl
from .ipc import handle_command
from .library import Library
from .queue import DownloadManager
from .web_page import INDEX_HTML
from .workload import WorkloadLease

# A cover upload (base64 JPEG) is the largest body the page sends.
MAX_BODY = 8 * 1024 * 1024
PHONE_FIELDS = ("title", "artist", "album", "album_artist", "track_no", "year", "genre")
# The Chat tab shows plain text on a phone; short answers also come back sooner.
CHAT_SYSTEM = ("You are the music assistant on an Innioasis Y2 music player, read on a phone. "
               "Answer briefly, in plain text: no Markdown, no headings, no bold; simple numbered lines are fine.")
PLAYBACK_ACTIONS = ("pause", "resume", "next", "previous", "seek", "volume")


class Api:
    """The companion page's JSON routes beyond the download queue. Each
    returns (payload, status); errors come back as {"ok": false, "error"}."""

    def __init__(
        self,
        manager: DownloadManager,
        library: Library | None = None,
        reborn: Any = reborn_ctl,
        helpers: Any = companion,
        lease_fn: Callable[[], Any] = WorkloadLease,
        ai_client: Callable[[Any], Any] = ai.Client.from_config,
    ) -> None:
        self.manager = manager
        self.library = library or Library()
        self.reborn = reborn
        self.helpers = helpers
        self.lease_fn = lease_fn
        self.ai_client = ai_client

    # -- now playing -------------------------------------------------------
    def now(self) -> dict[str, Any]:
        return {"ok": True, "now": self.reborn.now_playing()}

    def playback(self, body: dict[str, Any]) -> dict[str, Any]:
        action = str(body.get("action") or "")
        if action not in PLAYBACK_ACTIONS:
            raise ValueError(f"Unknown action: {action}")
        self.reborn.playback(action, body.get("value"))
        return {"ok": True}

    def play(self, body: dict[str, Any]) -> dict[str, Any]:
        path = str(body.get("path") or "")
        self.library.song(path)  # inside the library, and there
        self.reborn.playback("play_path", path)
        return {"ok": True}

    # -- library -----------------------------------------------------------
    def library_list(self, query: dict[str, list[str]]) -> dict[str, Any]:
        q = (query.get("q") or [""])[0]
        if (query.get("refresh") or [""])[0]:
            self.library.invalidate()
        with self.lease_fn():
            data = self.library.grouped(q)
        return {"ok": True, **data}

    def rescan(self) -> dict[str, Any]:
        self.library.invalidate()
        self.reborn.scan()
        return {"ok": True}

    def _rescan_quietly(self) -> None:
        try:
            self.reborn.scan()
        except Exception:  # noqa: BLE001 - the change is made; Reborn rescans on its own later
            pass

    def delete(self, body: dict[str, Any]) -> dict[str, Any]:
        paths = body.get("paths")
        if not isinstance(paths, list) or not paths or not all(isinstance(p, str) for p in paths):
            raise ValueError("Give the songs to delete")
        if len(paths) > 500:
            raise ValueError("At most 500 songs at once")
        n = self.library.delete(paths)
        self._rescan_quietly()
        return {"ok": True, "deleted": n}

    # -- a song's Edit Metadata / Delete Track from the Y2's QR code ---------
    def _phone_done(self, token: str) -> None:
        """The Y2 rescans and closes its QR code ("Done on phone")."""
        self._rescan_quietly()
        try:
            self.reborn.phone_done(token)
        except Exception:  # noqa: BLE001 - the Y2's code closes by itself in 10 minutes
            pass

    def phone(self, query: dict[str, list[str]]) -> dict[str, Any]:
        ticket = self.manager.tokens.get((query.get("t") or [""])[0])
        song = self.library.song(ticket.path)
        return {"ok": True, "action": ticket.action, "tags": song.public()}

    def phone_edit(self, body: dict[str, Any]) -> dict[str, Any]:
        token = str(body.get("token") or "")
        ticket = self.manager.tokens.get(token, "edit")
        fields = {k: body[k] for k in PHONE_FIELDS if k in body}
        song = self.library.write_tags(ticket.path, fields)
        self.manager.tokens.use(token, "edit")
        self._phone_done(token)
        return {"ok": True, "tags": song.public()}

    def phone_delete(self, body: dict[str, Any]) -> dict[str, Any]:
        """Deletes only after all three: the summary seen, DELETE typed, the red button."""
        token = str(body.get("token") or "")
        ticket = self.manager.tokens.get(token, "delete")
        if body.get("summary") is not True:
            raise ValueError("Look over the song first")
        if str(body.get("typed") or "") != "DELETE":
            raise ValueError("Type DELETE to go on")
        if body.get("final") is not True:
            raise ValueError("Press Delete Forever to finish")
        self.library.delete([ticket.path], sidecars=True)
        self.manager.tokens.use(token, "delete")
        self._phone_done(token)
        return {"ok": True}

    def tags(self, query: dict[str, list[str]]) -> dict[str, Any]:
        song = self.library.song((query.get("path") or [""])[0])
        return {"ok": True, "tags": song.public()}

    def save_tags(self, body: dict[str, Any]) -> dict[str, Any]:
        path = str(body.get("path") or "")
        art = None
        if body.get("art_base64"):
            try:
                art = base64.b64decode(str(body["art_base64"]), validate=True)
            except (binascii.Error, ValueError) as exc:
                raise ValueError("The cover is not readable") from exc
        elif body.get("art_url"):
            art = self.helpers.fetch_cover(str(body["art_url"]))
        fields = {k: body[k] for k in ("title", "artist", "album", "album_artist", "year", "genre", "track_no")
                  if k in body}
        song = self.library.write_tags(path, fields, art)
        self._rescan_quietly()
        return {"ok": True, "tags": song.public()}

    def lookup(self, body: dict[str, Any]) -> dict[str, Any]:
        with self.lease_fn():
            found = self.helpers.candidates(str(body.get("artist") or ""), str(body.get("title") or ""),
                                            str(body.get("album") or ""))
        return {"ok": True, "candidates": found}

    # -- chat ------------------------------------------------------------------
    def chat(self, body: dict[str, Any]) -> dict[str, Any]:
        """{"messages": [{role, content}]} -> {"reply"}; the page keeps the history."""
        messages = ai.clean_messages(body.get("messages"))
        if messages[0]["role"] != "system":
            messages.insert(0, {"role": "system", "content": CHAT_SYSTEM})
        client = self.ai_client(self.manager.cfg)
        with self.lease_fn():
            reply = client.chat(messages)
        return {"ok": True, "reply": reply, "model": client.model}

    # -- import --------------------------------------------------------------
    def expand(self, body: dict[str, Any]) -> dict[str, Any]:
        with self.lease_fn():
            entries = self.helpers.expand(self.manager.cfg, str(body.get("url") or ""))
        return {"ok": True, "entries": entries}

    def enqueue_many(self, body: dict[str, Any]) -> dict[str, Any]:
        items = body.get("items")
        if not isinstance(items, list) or not items:
            raise ValueError("Nothing to add")
        mode = str(body.get("mode") or "audio")
        added = 0
        for it in items[:500]:
            if isinstance(it, dict) and it.get("url"):
                self.manager.enqueue(str(it["url"]), str(it.get("title") or ""), str(it.get("channel") or ""),
                                     mode=str(it.get("mode") or mode))
                added += 1
        return {"ok": True, "added": added}

    def art(self, query: dict[str, list[str]]) -> tuple[bytes, str] | None:
        return self.library.art((query.get("path") or [""])[0])

    def get(self, route: str, query: dict[str, list[str]]) -> dict[str, Any] | None:
        table: dict[str, Callable[[], dict[str, Any]]] = {
            "/api/now": self.now,
            "/api/library": lambda: self.library_list(query),
            "/api/tags": lambda: self.tags(query),
            "/api/phone": lambda: self.phone(query),
        }
        fn = table.get(route)
        return None if fn is None else guarded(fn)

    def post(self, route: str, body: dict[str, Any]) -> dict[str, Any] | None:
        table: dict[str, Callable[[], dict[str, Any]]] = {
            "/api/playback": lambda: self.playback(body),
            "/api/play": lambda: self.play(body),
            "/api/rescan": self.rescan,
            "/api/delete": lambda: self.delete(body),
            "/api/tags": lambda: self.save_tags(body),
            "/api/lookup": lambda: self.lookup(body),
            "/api/chat": lambda: self.chat(body),
            "/api/expand": lambda: self.expand(body),
            "/api/enqueue_many": lambda: self.enqueue_many(body),
            "/api/phone/edit": lambda: self.phone_edit(body),
            "/api/phone/delete": lambda: self.phone_delete(body),
        }
        fn = table.get(route)
        return None if fn is None else guarded(fn)


def guarded(fn: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001 - every failure is said on the page
        return {"ok": False, "error": str(exc) or exc.__class__.__name__}

class WebServer:
    """Threaded HTTP server exposing the LAN companion UI and JSON API."""

    def __init__(self, host: str, port: int, manager: DownloadManager, api: Api | None = None) -> None:
        self.host = host
        self.port = port
        self.manager = manager
        self.api = api or Api(manager)
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def bound_port(self) -> int:
        if self._httpd is None:
            return self.port
        return int(self._httpd.server_address[1])

    def start(self) -> None:
        manager = self.manager
        api = self.api

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _send_json(self, payload: dict[str, Any], code: int = HTTPStatus.OK) -> None:
                body = json.dumps(payload).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _read_json(self) -> dict[str, Any]:
                length = int(self.headers.get("Content-Length") or "0")
                if length <= 0 or length > MAX_BODY:
                    return {}
                raw = self.rfile.read(length).decode("utf-8", errors="replace")
                parsed = json.loads(raw)
                return parsed if isinstance(parsed, dict) else {}

            def do_GET(self) -> None:  # noqa: N802
                parts = urllib.parse.urlsplit(self.path)
                route, query = parts.path, urllib.parse.parse_qs(parts.query)
                if route == "/api/art":
                    try:
                        found = api.art(query)
                    except Exception:  # noqa: BLE001
                        found = None
                    if found is None:
                        self.send_response(HTTPStatus.NOT_FOUND)
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    data, mime = found
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", mime)
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Cache-Control", "max-age=60")
                    self.end_headers()
                    self.wfile.write(data)
                    return
                answer = api.get(route, query)
                if answer is not None:
                    self._send_json(answer)
                    return
                if route in ("/", "/index.html"):
                    body = INDEX_HTML.encode("utf-8")
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if self.path == "/api/status":
                    self._send_json(handle_command(manager, {"cmd": "status"}))
                    return
                self._send_json({"ok": False, "error": "Not found"}, HTTPStatus.NOT_FOUND)

            def do_POST(self) -> None:  # noqa: N802
                route_map = {
                    "/api/enqueue": "enqueue",
                    "/api/search": "search",
                    "/api/cancel": "cancel",
                    "/api/retry": "retry",
                    "/api/pause": "toggle_pause",
                    "/api/scan": "scan_queue",
                    "/api/clear": "clear_finished",
                    "/api/config": "set_config",
                    "/api/update": "update_yt_dlp",
                }
                try:
                    body = self._read_json()
                except json.JSONDecodeError as exc:
                    self._send_json({"ok": False, "error": f"Invalid JSON: {exc}"}, HTTPStatus.BAD_REQUEST)
                    return
                answer = api.post(self.path, body)
                if answer is not None:
                    self._send_json(answer)
                    return
                cmd = route_map.get(self.path)
                if cmd is None:
                    self._send_json({"ok": False, "error": "Not found"}, HTTPStatus.NOT_FOUND)
                    return
                body["cmd"] = cmd
                resp = handle_command(manager, body)
                code = HTTPStatus.OK if resp.get("ok", False) else HTTPStatus.BAD_REQUEST
                self._send_json(resp, code)

        self._httpd = ThreadingHTTPServer((self.host, self.port), Handler)
        self._thread = threading.Thread(
            target=self._httpd.serve_forever, name="y2-dlp-http", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
