"""Zero-dependency LAN Companion Web UI (port 8080) for phone/laptop URL dropping."""

from __future__ import annotations

import json
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from .ipc import handle_command
from .queue import DownloadManager

INDEX_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Add Music · Innioasis Y2</title>
<style>
  :root {
    --bg: #0f1115; --card: #181c24; --border: #272d3a;
    --text: #eef2f7; --muted: #8b95a7; --accent: #4c8dff;
    --ok: #38c982; --err: #ff6b6b; --warn: #f5b942;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; padding: 16px; background: var(--bg); color: var(--text);
    font: 15px/1.45 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  }
  .wrap { max-width: 640px; margin: 0 auto; display: grid; gap: 14px; }
  header { display: flex; justify-content: space-between; align-items: baseline; }
  h1 { margin: 0; font-size: 20px; letter-spacing: -0.01em; }
  .pill { font-size: 12px; color: var(--muted); }
  .card {
    background: var(--card); border: 1px solid var(--border);
    border-radius: 12px; padding: 14px; display: grid; gap: 10px;
  }
  .row { display: flex; gap: 8px; flex-wrap: wrap; }
  input[type=text], input[type=url], select {
    flex: 1 1 180px; background: #101319; color: var(--text);
    border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px;
    font-size: 15px;
  }
  button {
    background: var(--accent); color: #fff; border: 0; border-radius: 8px;
    padding: 10px 14px; font-size: 14px; font-weight: 600; cursor: pointer;
  }
  button.sec { background: #262c38; color: var(--text); }
  button.danger { background: #4a2328; color: #ffb3b3; }
  button:disabled { opacity: 0.5; cursor: default; }
  .item {
    border-top: 1px solid var(--border); padding-top: 10px; display: grid; gap: 6px;
  }
  .item:first-child { border-top: 0; padding-top: 0; }
  .meta { display: flex; justify-content: space-between; gap: 8px; font-size: 13px; color: var(--muted); }
  .title { font-weight: 600; word-break: break-word; }
  .bar { height: 6px; background: #101319; border-radius: 4px; overflow: hidden; }
  .bar > div { height: 100%; background: var(--accent); transition: width 0.2s; }
  .bar.indet > div {
    width: 30% !important; transition: none;
    animation: slide 1.6s ease-in-out infinite;
  }
  @keyframes slide { from { transform: translateX(-100%); } to { transform: translateX(340%); } }
  .dots { display: inline-block; width: 1.2em; text-align: left; }
  .hint { font-size: 12px; color: var(--muted); }
  .state-done { color: var(--ok); }
  .state-error { color: var(--err); }
  .state-downloading, .state-converting { color: var(--accent); }
  .state-queued { color: var(--warn); }
  #toast { font-size: 13px; color: var(--ok); min-height: 18px; }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <h1>Add Music</h1>
    <span class="pill" id="meta">Connecting...</span>
  </header>

  <section class="card">
    <div class="row">
      <input id="url" type="url" placeholder="Paste a video link...">
      <button id="addBtn">Add</button>
    </div>
    <div class="row">
      <input id="q" type="text" placeholder="Song, artist, album or keyword...">
      <button class="sec" id="searchBtn">Search</button>
    </div>
    <div class="row">
      <select id="fmt" aria-label="Audio format">
        <option value="m4a">Format: M4A (AAC)</option>
        <option value="opus">Format: Opus</option>
        <option value="mp3">Format: MP3</option>
      </select>
      <select id="tags" aria-label="Tags">
        <option value="on">Tags: title + iTunes lookup</option>
        <option value="off">Tags: from title only</option>
      </select>
      <button class="sec" id="pauseBtn">Pause</button>
      <button class="sec" id="scanBtn">Scan queue.txt</button>
      <button class="sec" id="clearBtn">Clear Done</button>
    </div>
    <div id="toast"></div>
  </section>

  <section class="card" id="searchCard" style="display:none">
    <strong>Search Results</strong>
    <div id="results"></div>
  </section>

  <section class="card">
    <strong>Downloads</strong>
    <div id="queue"><span class="pill">No downloads yet.</span></div>
  </section>
</div>
<script>
const $ = (id) => document.getElementById(id);
const toast = (msg, err=false) => {
  $("toast").textContent = msg;
  $("toast").style.color = err ? "var(--err)" : "var(--ok)";
};
async function api(path, body) {
  const res = await fetch(path, body ? {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(body)
  } : undefined);
  return res.json();
}
function esc(s) {
  return String(s || "").replace(/[&<>"']/g, (c) => ({
    "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"
  }[c]));
}
// Phases come from yt-dlp's real output (runner.PHASES). Preparing (page
// fetch + YouTube's JS challenge in QuickJS) takes ~2 min on the Y2.
const PREPARING = ["starting", "extracting", "solving"];
let dotN = 0;
const dots = () => ".".repeat(dotN % 3 + 1);
const mmss = (s) => { s = Math.max(0, Math.floor(Number(s) || 0));
  return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0"); };
function describe(it) {
  const pct = Number(it.percent || 0);
  const ph = it.phase || "";
  const el = mmss(it.phase_elapsed);
  if (PREPARING.includes(ph))
    return {label: "Preparing", anim: true, indet: true,
            hint: [it.detail, el, "this step takes up to 3 min"].filter(Boolean).join(" · ")};
  if (ph === "converting")
    return {label: "Converting audio", anim: true, indet: true,
            hint: [it.detail, el].filter(Boolean).join(" · ")};
  if (ph === "finishing")
    return {label: it.detail || "Finishing", anim: true, indet: false, hint: ""};
  if (it.state === "downloading")
    return {label: "Downloading " + pct.toFixed(0) + "%", anim: false, indet: false,
            hint: [it.speed, it.eta ? "ETA " + it.eta : ""].filter(Boolean).join(" · ")};
  if (it.state === "converting")
    return {label: "Converting audio", anim: true, indet: true, hint: ""};
  if (it.state === "error")
    return {label: "Failed" + (it.error ? ": " + it.error : ""), anim: false, indet: false, hint: ""};
  return {label: it.state === "done" ? "Done" : "Queued", anim: false, indet: false, hint: ""};
}
setInterval(() => {
  dotN++;
  document.querySelectorAll(".dots").forEach((e) => { e.textContent = dots(); });
}, 500);
async function refresh() {
  try {
    const data = await api("/api/status");
    const st = data.status || data;
    $("meta").textContent = (st.config ? st.config.output_dir : "") +
      (st.yt_dlp_version ? " · downloader " + st.yt_dlp_version : "");
    if (st.config && st.config.audio_format) $("fmt").value = st.config.audio_format;
    if (st.config && typeof st.config.online_tags === "boolean")
      $("tags").value = st.config.online_tags ? "on" : "off";
    $("pauseBtn").textContent = st.paused ? "Resume" : "Pause";
    const items = st.items || [];
    if (!items.length) {
      $("queue").innerHTML = '<span class="pill">Queue is empty.</span>';
      return;
    }
    $("queue").innerHTML = items.slice().reverse().map((it) => {
      const pct = Number(it.percent || 0).toFixed(1);
      const d = describe(it);
      // Keep the sliding bar's phase continuous across the 1.5 s re-render.
      const delay = d.indet ? ` style="animation-delay:-${(Date.now() % 1600) / 1000}s"` : "";
      const retry = it.state === "error"
        ? `<button class="sec" onclick="act('retry','${esc(it.id)}')">Retry</button>` : "";
      const cancel = `<button class="danger" onclick="act('cancel','${esc(it.id)}')">Remove</button>`;
      return `<div class="item">
        <div class="title">${esc(it.title)}</div>
        <div class="bar${d.indet ? " indet" : ""}"><div${delay || ` style="width:${pct}%"`}></div></div>
        <div class="meta">
          <span class="state-${esc(it.state)}">${esc(d.label)}${d.anim ? `<span class="dots">${dots()}</span>` : ""}</span>
          <span>${retry} ${cancel}</span>
        </div>
        ${d.hint ? `<div class="hint">${esc(d.hint)}</div>` : ""}
      </div>`;
    }).join("");
  } catch (e) {
    $("meta").textContent = "Offline";
  }
}
window.act = async (cmd, id) => {
  await api("/api/" + cmd, {id});
  refresh();
};
window.addResult = async (url, title, channel) => {
  const r = await api("/api/enqueue", {url, title, channel});
  toast(r.ok ? "Queued: " + title : (r.error || "Failed"), !r.ok);
  refresh();
};
$("addBtn").onclick = async () => {
  const url = $("url").value.trim();
  if (!url) return;
  const r = await api("/api/enqueue", {url});
  if (r.ok) { $("url").value = ""; toast("Added to queue"); }
  else toast(r.error || "Invalid URL", true);
  refresh();
};
$("searchBtn").onclick = async () => {
  const query = $("q").value.trim();
  if (!query) return;
  $("searchBtn").disabled = true;
  toast("Searching...");
  try {
    const r = await api("/api/search", {query});
    if (!r.ok) { toast(r.error || "Search failed", true); return; }
    const list = r.results || [];
    $("searchCard").style.display = "grid";
    $("results").innerHTML = list.length ? list.map((x) => `
      <div class="item">
        <div class="title">${esc(x.title)}</div>
        <div class="meta">
          <span>${esc(x.channel)} · ${esc(x.duration_str)}</span>
          <button onclick='addResult(${JSON.stringify(x.url)},${JSON.stringify(x.title)},${JSON.stringify(x.channel)})'>+ Queue</button>
        </div>
      </div>`).join("") : '<span class="pill">No results.</span>';
    toast("Found " + list.length + " results");
  } finally {
    $("searchBtn").disabled = false;
  }
};
$("fmt").onchange = async () => {
  const r = await api("/api/config", {audio_format: $("fmt").value});
  toast(r.ok ? "Format set to " + $("fmt").value : (r.error || "Error"), !r.ok);
};
$("tags").onchange = async () => {
  const on = $("tags").value === "on";
  const r = await api("/api/config", {online_tags: on});
  toast(r.ok ? (on ? "Tags: looked up on iTunes" : "Tags: from the title only") : (r.error || "Error"), !r.ok);
};
$("pauseBtn").onclick = async () => { await api("/api/pause", {}); refresh(); };
$("scanBtn").onclick = async () => {
  const r = await api("/api/scan", {});
  toast(r.ok ? "Scanned queue.txt (+" + (r.added || 0) + ")" : (r.error || "Error"), !r.ok);
  refresh();
};
$("clearBtn").onclick = async () => { await api("/api/clear", {}); refresh(); };
refresh();
setInterval(refresh, 1500);
</script>
</body>
</html>
"""


class WebServer:
    """Threaded HTTP server exposing the LAN companion UI and JSON API."""

    def __init__(self, host: str, port: int, manager: DownloadManager) -> None:
        self.host = host
        self.port = port
        self.manager = manager
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def bound_port(self) -> int:
        if self._httpd is None:
            return self.port
        return int(self._httpd.server_address[1])

    def start(self) -> None:
        manager = self.manager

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
                if length <= 0 or length > 65536:
                    return {}
                raw = self.rfile.read(length).decode("utf-8", errors="replace")
                parsed = json.loads(raw)
                return parsed if isinstance(parsed, dict) else {}

            def do_GET(self) -> None:  # noqa: N802
                if self.path in ("/", "/index.html"):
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
                cmd = route_map.get(self.path)
                if cmd is None:
                    self._send_json({"ok": False, "error": "Not found"}, HTTPStatus.NOT_FOUND)
                    return
                try:
                    body = self._read_json()
                except json.JSONDecodeError as exc:
                    self._send_json({"ok": False, "error": f"Invalid JSON: {exc}"}, HTTPStatus.BAD_REQUEST)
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
