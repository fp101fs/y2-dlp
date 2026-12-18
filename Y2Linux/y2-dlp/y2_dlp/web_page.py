"""The companion web page (served at / on port 8080): Download, Library and
Now Playing tabs, the playlist import and the tag editor. One self-contained
HTML document, no external files, so it works with the phone offline from
the internet."""

INDEX_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover,interactive-widget=resizes-content">
<meta name="theme-color" content="#0f1115">
<title>Add Music · Innioasis Y2</title>
<style>
  :root {
    --bg: #0f1115; --card: #181c24; --card2: #1e2330; --border: #272d3a;
    --text: #eef2f7; --muted: #8b95a7; --accent: #4c8dff;
    --ok: #38c982; --err: #ff6b6b; --warn: #f5b942;
  }
  * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
  body {
    margin: 0; padding: 0 0 24px; background: var(--bg); color: var(--text);
    font: 15px/1.45 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  }
  .wrap { max-width: 680px; margin: 0 auto; padding: 0 14px; display: grid; gap: 14px; }
  header.top {
    position: sticky; top: 0; z-index: 5; background: rgba(15,17,21,.94);
    backdrop-filter: blur(8px); border-bottom: 1px solid var(--border);
  }
  .bar-in { max-width: 680px; margin: 0 auto; padding: 10px 14px 0; }
  .brand { display: flex; justify-content: space-between; align-items: baseline; gap: 12px; }
  h1 { margin: 0; font-size: 19px; letter-spacing: -0.01em; white-space: nowrap; }
  #meta { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .pill { font-size: 12px; color: var(--muted); }
  nav.tabs { display: flex; gap: 4px; margin-top: 8px; }
  nav.tabs button {
    flex: 1; background: transparent; color: var(--muted); border-radius: 0;
    border-bottom: 2px solid transparent; padding: 10px 4px; font-weight: 600;
  }
  nav.tabs button.on { color: var(--text); border-bottom-color: var(--accent); }
  main { padding-top: 14px; }
  .tab { display: none; }
  .tab.on { display: grid; gap: 14px; }
  .card {
    background: var(--card); border: 1px solid var(--border);
    border-radius: 12px; padding: 14px; display: grid; gap: 10px;
  }
  .row { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
  input[type=text], input[type=url], input[type=search], select {
    flex: 1 1 180px; background: #101319; color: var(--text); min-width: 0;
    border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; font-size: 15px;
  }
  button {
    background: var(--accent); color: #fff; border: 0; border-radius: 8px;
    padding: 10px 14px; font-size: 14px; font-weight: 600; cursor: pointer;
  }
  button.sec { background: #262c38; color: var(--text); }
  button.danger { background: #4a2328; color: #ffb3b3; }
  button.icon { background: #262c38; color: var(--text); padding: 7px 10px; font-size: 15px; line-height: 1; }
  button:disabled { opacity: 0.5; cursor: default; }
  .item { border-top: 1px solid var(--border); padding-top: 10px; display: grid; gap: 6px; }
  .item:first-child { border-top: 0; padding-top: 0; }
  .meta { display: flex; justify-content: space-between; gap: 8px; font-size: 13px; color: var(--muted); align-items: center; }
  .title { font-weight: 600; word-break: break-word; }
  .bar { height: 6px; background: #101319; border-radius: 4px; overflow: hidden; }
  .bar > div { height: 100%; background: var(--accent); transition: width 0.2s; }
  .bar.indet > div { width: 30% !important; transition: none; animation: slide 1.6s ease-in-out infinite; }
  @keyframes slide { from { transform: translateX(-100%); } to { transform: translateX(340%); } }
  .dots { display: inline-block; width: 1.2em; text-align: left; }
  .hint { font-size: 12px; color: var(--muted); }
  .state-done { color: var(--ok); } .state-error { color: var(--err); }
  .state-downloading, .state-converting { color: var(--accent); } .state-queued { color: var(--warn); }
  .seg { display: flex; gap: 0; border: 1px solid var(--border); border-radius: 10px; overflow: hidden; width: max-content; }
  .seg button { border-radius: 0; background: transparent; color: var(--muted); padding: 7px 18px; }
  .seg button.on { background: var(--accent); color: #fff; }
  .toast { font-size: 13px; color: var(--ok); min-height: 18px; }
  /* import checklist */
  .check { display: flex; gap: 10px; align-items: flex-start; padding: 6px 0; border-top: 1px solid var(--border); }
  .check:first-child { border-top: 0; }
  .check input { margin-top: 3px; width: 18px; height: 18px; flex: none; }
  .check.have { opacity: .45; }
  .check .t { flex: 1; min-width: 0; }
  .check .t small { display: block; color: var(--muted); }
  /* library */
  .space { height: 8px; background: #101319; border-radius: 4px; overflow: hidden; }
  .space > div { height: 100%; background: linear-gradient(90deg, var(--accent), #8a5cff); }
  details.artist { border-top: 1px solid var(--border); }
  details.artist:first-of-type { border-top: 0; }
  details.artist > summary { list-style: none; cursor: pointer; padding: 10px 2px; display: flex; gap: 10px; align-items: center; font-weight: 600; }
  details.artist > summary .pill { margin-left: auto; }
  details.artist > summary::-webkit-details-marker { display: none; }
  details.artist > summary::after { content: "›"; color: var(--muted); transform: rotate(0); transition: transform .15s; }
  details.artist[open] > summary::after { transform: rotate(90deg); }
  .album { background: var(--card2); border-radius: 10px; padding: 10px; margin: 0 0 10px; display: grid; gap: 8px; }
  .album-head { display: flex; gap: 10px; align-items: center; }
  .cover { width: 56px; height: 56px; border-radius: 8px; background: #101319 center/cover no-repeat; flex: none; }
  .album-head .t { flex: 1; min-width: 0; }
  .album-head .t b { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .song { display: flex; gap: 6px; align-items: center; padding: 4px 0; border-top: 1px solid var(--border); }
  .song .n { width: 22px; color: var(--muted); font-size: 12px; text-align: right; flex: none; }
  .song .t { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .song .d { color: var(--muted); font-size: 12px; flex: none; }
  /* now playing */
  .np { display: grid; gap: 14px; justify-items: center; text-align: center; }
  .np .art { width: min(78vw, 320px); aspect-ratio: 1; border-radius: 14px; background: #101319 center/cover no-repeat; box-shadow: 0 12px 40px rgba(0,0,0,.5); }
  .np .t1 { font-size: 20px; font-weight: 700; }
  .np .t2 { color: var(--muted); }
  .seek { width: 100%; height: 10px; background: #101319; border-radius: 5px; position: relative; cursor: pointer; }
  .seek > div { height: 100%; background: var(--accent); border-radius: 5px; }
  .times { width: 100%; display: flex; justify-content: space-between; font-size: 12px; color: var(--muted); }
  .transport { display: flex; gap: 18px; align-items: center; }
  .transport button { width: 56px; height: 56px; border-radius: 50%; font-size: 22px; padding: 0; background: #262c38; color: var(--text); }
  .transport button.big { width: 72px; height: 72px; font-size: 28px; background: var(--accent); color: #fff; }
  .vol { width: 100%; display: flex; gap: 10px; align-items: center; }
  .vol input { flex: 1; accent-color: var(--accent); }
  /* tag editor */
  .sheet { position: fixed; inset: 0; background: rgba(0,0,0,.6); display: none; z-index: 20; overflow-y: auto; }
  .sheet.on { display: block; }
  .sheet .panel { max-width: 560px; margin: 24px auto; background: var(--card); border: 1px solid var(--border); border-radius: 14px; padding: 16px; display: grid; gap: 10px; }
  .form { display: grid; grid-template-columns: 96px 1fr; gap: 8px 10px; align-items: center; }
  .form label { color: var(--muted); font-size: 13px; }
  .cands .c { display: flex; gap: 10px; align-items: center; padding: 8px; border-radius: 8px; background: var(--card2); margin-bottom: 6px; cursor: pointer; }
  .cands .c img { width: 44px; height: 44px; border-radius: 6px; }
  .cands .c .t { flex: 1; min-width: 0; font-size: 13px; }
  .cands .c .t b { display: block; font-size: 14px; }
  /* a song's Edit / Delete from the Y2's QR code */
  .steps { display: flex; gap: 6px; } .steps span { flex: 1; height: 4px; border-radius: 2px; background: #262c38; }
  .steps span.on { background: var(--err); }
  button.red { background: #c62f3a; color: #fff; width: 100%; padding: 14px; font-size: 16px; }
  button.done { background: transparent; color: var(--ok); border: 1px solid var(--ok); }
  .hint, .album-head .t span { overflow-wrap: anywhere; }
  .sheet .panel { margin: 12px auto; width: calc(100% - 20px); max-width: 560px; min-width: 0; }
  .form { grid-template-columns: auto minmax(0, 1fr); }
  .form input { width: 100%; }
  /* the phone's Edit Metadata: one column, bigger type */
  #phone .panel { font-size: 19px; gap: 14px; }
  #phone strong { font-size: 22px; }
  #phone .hint { font-size: 15px; }
  #phone .form { grid-template-columns: minmax(0, 1fr); gap: 4px; }
  #phone .form label { font-size: 16px; margin-top: 8px; }
  #phone .form input { font-size: 19px; padding: 12px 14px; }
  #phone .toast { font-size: 17px; text-align: center; }
  #phone button { font-size: 18px; padding: 12px 18px; }
  #phone button.icon { padding: 8px 12px; }
  #phSave { min-width: 60%; padding: 14px 22px; font-size: 20px; }
  .qrfab { position: fixed; right: 16px; bottom: calc(16px + env(safe-area-inset-bottom)); z-index: 30;
    width: 60px; height: 60px; border-radius: 50%; padding: 0; display: flex; align-items: center; justify-content: center;
    background: var(--accent); box-shadow: 0 6px 20px rgba(0,0,0,.5); text-decoration: none; }
  .qrfab svg { width: 30px; height: 30px; }
  /* chat */
  #chatLog { display: flex; flex-direction: column; gap: 8px; max-height: 60vh; overflow-y: auto; }
  .msg { padding: 9px 12px; border-radius: 12px; max-width: 88%; white-space: pre-wrap; overflow-wrap: anywhere; }
  .msg.user { align-self: flex-end; background: var(--accent); color: #fff; }
  .msg.assistant { align-self: flex-start; background: var(--card2); }
  .typing i { display: inline-block; width: 7px; height: 7px; margin: 0 3px; border-radius: 50%; background: var(--muted);
    animation: blink 1.2s infinite both; }
  .typing i:nth-child(2) { animation-delay: .2s; } .typing i:nth-child(3) { animation-delay: .4s; }
  @keyframes blink { 0%, 80%, 100% { opacity: .2; } 40% { opacity: 1; } }
  .msg.err { align-self: flex-start; background: #4a2328; color: #ffb3b3; }
  #chatIn { flex: 1 1 180px; min-width: 0; resize: vertical; min-height: 44px; background: #101319; color: var(--text);
    border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; font: inherit; }
  #tab-chat input { width: 100%; }
</style>
</head>
<body>
<header class="top"><div class="bar-in">
  <div class="brand"><h1>Innioasis Y2</h1><span class="pill" id="meta">Connecting...</span></div>
  <nav class="tabs">
    <button data-tab="download" class="on">Download</button>
    <button data-tab="library">Library</button>
    <button data-tab="now">Now Playing</button>
    <button data-tab="chat">Chat</button>
  </nav>
</div></header>
<main class="wrap">

<!-- ======================= DOWNLOAD ======================= -->
<section class="tab on" id="tab-download">
  <section class="card">
    <div class="seg" role="group" aria-label="Download as">
      <button id="modeAudio" class="on">Audio</button>
      <button id="modeVideo">Video</button>
    </div>
    <div class="row">
      <input id="url" type="url" placeholder="Paste a video link...">
      <button id="addBtn">Add</button>
    </div>
    <div class="row">
      <input id="q" type="text" placeholder="Song, artist, album or keyword...">
      <button class="sec" id="searchBtn">Search</button>
    </div>
    <div class="hint" id="modeHint">Saves the sound to Music.</div>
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
    <div class="toast" id="toast"></div>
  </section>

  <section class="card">
    <strong>Import a playlist or album</strong>
    <div class="row">
      <input id="plUrl" type="url" placeholder="Paste a playlist or album link...">
      <button class="sec" id="plBtn">Read</button>
    </div>
    <div class="hint" id="plHint">Lists every song; the ones already on the card are greyed out.</div>
    <div id="plList"></div>
    <div class="row" id="plActions" style="display:none">
      <button class="sec" id="plAll">All</button>
      <button class="sec" id="plNone">None</button>
      <span class="pill" id="plCount"></span>
      <span style="flex:1"></span>
      <button id="plAdd">Add to queue</button>
    </div>
  </section>

  <section class="card" id="searchCard" style="display:none">
    <strong>Search Results</strong>
    <div id="results"></div>
  </section>

  <section class="card">
    <strong>Downloads</strong>
    <div id="queue"><span class="pill">No downloads yet.</span></div>
  </section>
</section>

<!-- ======================= LIBRARY ======================= -->
<section class="tab" id="tab-library">
  <section class="card">
    <div class="row">
      <input id="libQ" type="search" placeholder="Search your music...">
      <button class="sec" id="libRescan">Rescan</button>
    </div>
    <div class="space"><div id="spaceBar" style="width:0"></div></div>
    <div class="meta"><span id="libCount">Loading...</span><span id="spaceText"></span></div>
    <div class="toast" id="libToast"></div>
  </section>
  <section class="card" id="libList"><span class="pill">Loading...</span></section>
</section>

<!-- ======================= NOW PLAYING ======================= -->
<section class="tab" id="tab-now">
  <section class="card np">
    <div class="art" id="npArt"></div>
    <div><div class="t1" id="npTitle">Nothing playing</div><div class="t2" id="npArtist"></div><div class="hint" id="npAlbum"></div></div>
    <div class="seek" id="npSeek"><div id="npBar" style="width:0"></div></div>
    <div class="times"><span id="npEl">0:00</span><span id="npQ"></span><span id="npRem">0:00</span></div>
    <div class="transport">
      <button id="npPrev" aria-label="Previous">&#9198;</button>
      <button id="npPlay" class="big" aria-label="Play or pause">&#9654;</button>
      <button id="npNext" aria-label="Next">&#9197;</button>
    </div>
    <div class="vol"><span>&#128264;</span><input type="range" id="npVol" min="0" max="100" step="1"><span id="npVolN" class="pill"></span></div>
    <div class="toast" id="npToast"></div>
  </section>
</section>

<!-- ======================= CHAT ======================= -->
<section class="tab" id="tab-chat">
  <section class="card">
    <div id="chatLog"><span class="pill" id="chatEmpty">Ask the AI anything about music.</span></div>
    <div class="row">
      <textarea id="chatIn" rows="2" placeholder="Message..."></textarea>
      <button id="chatSend">Send</button>
    </div>
    <div class="row" style="justify-content:space-between"><span class="hint" id="chatModel"></span><button class="sec" id="chatNew">New chat</button></div>
  </section>
  <details class="card">
    <summary style="cursor:pointer;font-weight:600">AI settings</summary>
    <div class="form">
      <label for="aiEndpoint">Endpoint</label><input type="url" id="aiEndpoint" autocomplete="off" placeholder="https://.../v1">
      <label for="aiModel">Model</label><input type="text" id="aiModel" autocomplete="off" autocapitalize="off">
    </div>
    <div class="hint">Any OpenAI-compatible address (it adds /chat/completions). The default needs no key.</div>
    <div class="row" style="justify-content:flex-end"><button class="sec" id="aiReset">Default</button><button id="aiSave">Save</button></div>
    <div class="toast" id="aiToast"></div>
  </details>
</section>
</main>

<!-- ======================= TAG EDITOR ======================= -->
<div class="sheet" id="editor"><div class="panel">
  <div class="row" style="justify-content:space-between"><strong>Edit tags</strong><button class="icon" id="edClose">&#10005;</button></div>
  <div class="hint" id="edPath"></div>
  <div class="album-head">
    <div class="cover" id="edCover" style="width:96px;height:96px"></div>
    <div class="t" style="display:grid;gap:6px">
      <label class="sec" style="display:inline-block"><input type="file" id="edFile" accept="image/*" style="display:none"><span class="pill" style="cursor:pointer;text-decoration:underline">Replace cover...</span></label>
      <button class="sec" id="edFind">Find metadata</button>
    </div>
  </div>
  <div class="form">
    <label for="f_title">Title</label><input type="text" id="f_title">
    <label for="f_artist">Artist</label><input type="text" id="f_artist" list="dlArtists" autocomplete="off">
    <label for="f_album">Album</label><input type="text" id="f_album" list="dlAlbums" autocomplete="off">
    <label for="f_album_artist">Album artist</label><input type="text" id="f_album_artist" list="dlArtists" autocomplete="off">
    <label for="f_year">Year</label><input type="text" id="f_year" inputmode="numeric">
    <label for="f_genre">Genre</label><input type="text" id="f_genre">
    <label for="f_track_no">Track</label><input type="text" id="f_track_no" placeholder="3 or 3/12">
  </div>
  <div class="cands" id="edCands"></div>
  <div class="toast" id="edToast"></div>
  <div class="row" style="justify-content:flex-end"><button class="sec" id="edCancel">Cancel</button><button id="edSave">Save</button></div>
</div></div>

<!-- ============ A SONG'S EDIT / DELETE (QR code on the Y2) ============ -->
<div class="sheet" id="phone"><div class="panel">
  <div class="row" style="justify-content:space-between"><strong id="phTitle">On your phone</strong><button class="icon" id="phClose">&#10005;</button></div>
  <div id="phBody"><span class="pill">Loading...</span></div>
  <div class="toast" id="phToast"></div>
</div></div>

<a class="qrfab" id="qrFab" href="#" aria-label="Scan a QR code"><svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round"><path d="M3 8V5a2 2 0 0 1 2-2h3M16 3h3a2 2 0 0 1 2 2v3M21 16v3a2 2 0 0 1-2 2h-3M8 21H5a2 2 0 0 1-2-2v-3M7 12h10"/></svg></a>
<input type="file" id="qrCam" accept="image/*" capture="environment" style="display:none">
<datalist id="dlArtists"></datalist><datalist id="dlAlbums"></datalist>

<script>
const $ = (id) => document.getElementById(id);
const say = (el, msg, err=false) => { $(el).textContent = msg; $(el).style.color = err ? "var(--err)" : "var(--ok)"; };
const toast = (msg, err=false) => say("toast", msg, err);
async function api(path, body, ms=0) {
  const ctl = ms ? new AbortController() : null, timer = ms ? setTimeout(() => ctl.abort(), ms) : 0;
  try {
    const res = await fetch(path, Object.assign(body ? {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)
    } : {}, ctl ? {signal: ctl.signal} : {}));
    return await res.json();
  } finally { clearTimeout(timer); }
}
// A failed or hung request says so instead of leaving a button stuck.
async function safeApi(path, body, ms=90000) {
  try { return await api(path, body, ms); }
  catch (e) { return {ok: false, error: e && e.name === "AbortError" ? "The Y2 took too long to answer; try again" : "Could not reach the Y2; try again"}; }
}
// Artist and album names already in the library, offered as you type.
let namesLoaded = false;
async function loadNames() {
  if (namesLoaded) return;
  const r = await safeApi("/api/library?q=", undefined, 30000);
  if (!r.ok) return;
  namesLoaded = true;
  const artists = new Set(), albums = new Set();
  r.artists.forEach((a) => { if (a.name) artists.add(a.name);
    a.albums.forEach((b) => { if (b.name) albums.add(b.name);
      b.songs.forEach((s) => { if (s.artist) artists.add(s.artist); }); }); });
  const opts = (set) => [...set].sort((x, y) => x.localeCompare(y)).map((v) => `<option value="${esc(v)}">`).join("");
  $("dlArtists").innerHTML = opts(artists); $("dlAlbums").innerHTML = opts(albums);
}
const LIST_FOR = {artist: "dlArtists", album_artist: "dlArtists", album: "dlAlbums"};
const typing = () => { const a = document.activeElement; return a && (a.tagName === "INPUT" || a.tagName === "TEXTAREA"); };
// Scan: the phone's camera (its own app reads QR codes), else a photo.
$("qrFab").onclick = (e) => {
  e.preventDefault();
  if (/Android/i.test(navigator.userAgent)) {
    location.href = "intent:#Intent;action=android.media.action.STILL_IMAGE_CAMERA;end";
  } else $("qrCam").click();
};
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}
const artUrl = (p) => "/api/art?path=" + encodeURIComponent(p);
const mmss = (s) => { s = Math.max(0, Math.floor(Number(s) || 0));
  const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, r = String(s % 60).padStart(2, "0");
  return h ? h + ":" + String(m).padStart(2, "0") + ":" + r : m + ":" + r; };
const songs = (n) => n + (n === 1 ? " song" : " songs");
const size = (b) => b > 1e9 ? (b / 1e9).toFixed(1) + " GB" : (b / 1e6).toFixed(0) + " MB";

// ---------------------------------------------------------------- tabs
let tab = "download";
function show(name) {
  tab = name;
  document.querySelectorAll("nav.tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === name));
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("on", t.id === "tab-" + name));
  if (name === "library" && !libData) loadLibrary();
  if (name === "now") refreshNow();
  if (name === "chat") loadAi();
  history.replaceState(null, "", "#" + name);
}
document.querySelectorAll("nav.tabs button").forEach((b) => b.onclick = () => show(b.dataset.tab));

// ---------------------------------------------------------------- download
const PREPARING = ["starting", "extracting", "solving"];
let dotN = 0;
const dots = () => ".".repeat(dotN % 3 + 1);
function describe(it) {
  const pct = Number(it.percent || 0), ph = it.phase || "", el = mmss(it.phase_elapsed);
  if (PREPARING.includes(ph))
    return {label: "Preparing", anim: true, indet: true, hint: [it.detail, el, "this step takes up to 3 min"].filter(Boolean).join(" · ")};
  if (ph === "converting") return {label: "Converting audio", anim: true, indet: true, hint: [it.detail, el].filter(Boolean).join(" · ")};
  if (ph === "finishing") return {label: it.detail || "Finishing", anim: true, indet: false, hint: ""};
  if (it.state === "downloading")
    return {label: "Downloading " + pct.toFixed(0) + "%", anim: false, indet: false, hint: [it.speed, it.eta ? "ETA " + it.eta : ""].filter(Boolean).join(" · ")};
  if (it.state === "converting") return {label: "Converting audio", anim: true, indet: true, hint: ""};
  if (it.state === "error") return {label: "Failed" + (it.error ? ": " + it.error : ""), anim: false, indet: false, hint: ""};
  return {label: it.state === "done" ? "Done" : "Queued", anim: false, indet: false, hint: ""};
}
setInterval(() => { dotN++; document.querySelectorAll(".dots").forEach((e) => { e.textContent = dots(); }); }, 500);
async function refresh() {
  try {
    const data = await api("/api/status");
    const st = data.status || data;
    $("meta").textContent = (st.config ? st.config.output_dir : "") + (st.yt_dlp_version ? " · downloader " + st.yt_dlp_version : "");
    if (st.config && st.config.audio_format) $("fmt").value = st.config.audio_format;
    if (st.config && typeof st.config.online_tags === "boolean") $("tags").value = st.config.online_tags ? "on" : "off";
    $("pauseBtn").textContent = st.paused ? "Resume" : "Pause";
    const items = st.items || [];
    if (!items.length) { $("queue").innerHTML = '<span class="pill">Queue is empty.</span>'; return; }
    $("queue").innerHTML = items.slice().reverse().map((it) => {
      const pct = Number(it.percent || 0).toFixed(1), d = describe(it);
      const delay = d.indet ? ` style="animation-delay:-${(Date.now() % 1600) / 1000}s"` : "";
      const retry = it.state === "error" ? `<button class="sec" onclick="act('retry','${esc(it.id)}')">Retry</button>` : "";
      const cancel = `<button class="danger" onclick="act('cancel','${esc(it.id)}')">Remove</button>`;
      const tag = it.mode === "video" ? '<span class="pill">Video</span> ' : "";
      return `<div class="item"><div class="title">${tag}${esc(it.title)}</div>
        <div class="bar${d.indet ? " indet" : ""}"><div${delay || ` style="width:${pct}%"`}></div></div>
        <div class="meta"><span class="state-${esc(it.state)}">${esc(d.label)}${d.anim ? `<span class="dots">${dots()}</span>` : ""}</span><span>${retry} ${cancel}</span></div>
        ${d.hint ? `<div class="hint">${esc(d.hint)}</div>` : ""}</div>`;
    }).join("");
  } catch (e) { $("meta").textContent = "Offline"; }
}
window.act = async (cmd, id) => { await api("/api/" + cmd, {id}); refresh(); };
// Audio (Music) or Video (H.264, at most 480p, into Videos); the Y2's Add Video
// QR opens the page with ?mode=video.
let mode = new URLSearchParams(location.search).get("mode") === "video" ? "video" : "audio";
function setMode(m) {
  mode = m;
  $("modeAudio").classList.toggle("on", m === "audio");
  $("modeVideo").classList.toggle("on", m === "video");
  $("fmt").style.display = $("tags").style.display = m === "video" ? "none" : "";
  $("q").placeholder = m === "video" ? "Video, channel or keyword..." : "Song, artist, album or keyword...";
  $("modeHint").textContent = m === "video" ? "Saves the film to Videos (H.264, up to 480p)." : "Saves the sound to Music.";
}
$("modeAudio").onclick = () => setMode("audio");
$("modeVideo").onclick = () => setMode("video");
setMode(mode);
window.addResult = async (btn, url, title, channel) => {
  btn.disabled = true;
  const r = await safeApi("/api/enqueue", {url, title, channel, mode});
  if (r.ok) { btn.innerHTML = "&#10003; Queued"; btn.classList.add("done"); }
  else btn.disabled = false;
  toast(r.ok ? "Queued: " + title : (r.error || "Failed"), !r.ok); refresh();
};
$("addBtn").onclick = async () => {
  const url = $("url").value.trim(); if (!url) return;
  const r = await api("/api/enqueue", {url, mode});
  if (r.ok) { $("url").value = ""; toast("Added to queue"); } else toast(r.error || "Invalid URL", true);
  refresh();
};
$("searchBtn").onclick = async () => {
  const query = $("q").value.trim(); if (!query) return;
  $("searchBtn").disabled = true; toast("Searching...");
  try {
    const r = await api("/api/search", {query});
    if (!r.ok) { toast(r.error || "Search failed", true); return; }
    const list = r.results || [];
    $("searchCard").style.display = "grid";
    $("results").innerHTML = list.length ? list.map((x) => `<div class="item"><div class="title">${esc(x.title)}</div>
      <div class="meta"><span>${esc(x.channel)} · ${esc(x.duration_str)}</span>
      <button onclick='addResult(this,${esc(JSON.stringify(x.url))},${esc(JSON.stringify(x.title))},${esc(JSON.stringify(x.channel))})'>+ Queue</button></div></div>`).join("")
      : '<span class="pill">No results.</span>';
    toast("Found " + list.length + " results");
  } finally { $("searchBtn").disabled = false; }
};
$("fmt").onchange = async () => { const r = await api("/api/config", {audio_format: $("fmt").value});
  toast(r.ok ? "Format set to " + $("fmt").value : (r.error || "Error"), !r.ok); };
$("tags").onchange = async () => { const on = $("tags").value === "on";
  const r = await api("/api/config", {online_tags: on});
  toast(r.ok ? (on ? "Tags: looked up on iTunes" : "Tags: from the title only") : (r.error || "Error"), !r.ok); };
$("pauseBtn").onclick = async () => { await api("/api/pause", {}); refresh(); };
$("scanBtn").onclick = async () => { const r = await api("/api/scan", {});
  toast(r.ok ? "Scanned queue.txt (+" + (r.added || 0) + ")" : (r.error || "Error"), !r.ok); refresh(); };
$("clearBtn").onclick = async () => { await api("/api/clear", {}); refresh(); };

// ---------------------------------------------------------------- import
let plItems = [];
function plCount() {
  const n = document.querySelectorAll("#plList input:checked").length;
  $("plCount").textContent = n + " of " + plItems.length + " ticked";
  $("plAdd").textContent = "Add " + n + " to queue"; $("plAdd").disabled = !n;
}
$("plBtn").onclick = async () => {
  const url = $("plUrl").value.trim(); if (!url) return;
  $("plBtn").disabled = true; $("plHint").textContent = "Reading the list... this takes up to a minute on the Y2.";
  $("plList").innerHTML = ""; $("plActions").style.display = "none";
  try {
    const r = await api("/api/expand", {url});
    if (!r.ok) { $("plHint").textContent = r.error || "Could not read that link"; return; }
    plItems = r.entries || [];
    const have = plItems.filter((x) => x.downloaded).length;
    $("plHint").textContent = plItems.length + " songs" + (have ? ", " + have + " already on the card" : "");
    $("plList").innerHTML = plItems.map((x, i) => `<label class="check${x.downloaded ? " have" : ""}">
      <input type="checkbox" data-i="${i}" ${x.downloaded ? "" : "checked"}>
      <span class="t">${esc(x.title)}<small>${esc(x.channel)}${x.duration_str ? " · " + esc(x.duration_str) : ""}${x.downloaded ? " · on the card" : ""}</small></span></label>`).join("");
    document.querySelectorAll("#plList input").forEach((c) => c.onchange = plCount);
    $("plActions").style.display = plItems.length ? "flex" : "none"; plCount();
  } finally { $("plBtn").disabled = false; }
};
$("plAll").onclick = () => { document.querySelectorAll("#plList input").forEach((c) => c.checked = true); plCount(); };
$("plNone").onclick = () => { document.querySelectorAll("#plList input").forEach((c) => c.checked = false); plCount(); };
$("plAdd").onclick = async () => {
  const items = [...document.querySelectorAll("#plList input:checked")].map((c) => plItems[Number(c.dataset.i)])
    .map((x) => ({url: x.url, title: x.title, channel: x.channel}));
  const r = await api("/api/enqueue_many", {items, mode});
  $("plHint").textContent = r.ok ? "Queued " + r.added + " songs" : (r.error || "Failed");
  if (r.ok) { $("plList").innerHTML = ""; $("plActions").style.display = "none"; }
  refresh();
};

// ---------------------------------------------------------------- library
let libData = null, libTimer = null;
async function loadLibrary(refreshNow=false) {
  try {
    const r = await api("/api/library?q=" + encodeURIComponent($("libQ").value.trim()) + (refreshNow ? "&refresh=1" : ""));
    if (!r.ok) { $("libList").innerHTML = `<span class="pill">${esc(r.error || "Could not read the library")}</span>`; return; }
    libData = r; renderLibrary();
  } catch (e) { $("libList").innerHTML = '<span class="pill">Offline</span>'; }
}
function renderLibrary() {
  const r = libData, sp = r.space || {};
  $("libCount").textContent = songs(r.count) + " · " + r.artists.length + (r.artists.length === 1 ? " artist" : " artists");
  if (sp.total) { $("spaceBar").style.width = (100 * sp.used / sp.total).toFixed(1) + "%";
    $("spaceText").textContent = size(sp.free) + " free of " + size(sp.total); }
  const open = r.artists.length <= 3 || $("libQ").value.trim();
  $("libList").innerHTML = r.artists.length ? r.artists.map((a, ai) => `<details class="artist"${open ? " open" : ""}>
    <summary><span>${esc(a.name)}</span><span class="pill">${songs(a.albums.reduce((n, b) => n + b.songs.length, 0))}</span></summary>
    ${a.albums.map((b, bi) => `<div class="album"><div class="album-head">
      <div class="cover" data-art="${esc(b.art)}"></div>
      <div class="t"><b>${esc(b.name)}</b><span class="pill">${esc(b.year)}${b.year ? " · " : ""}${songs(b.songs.length)}</span></div>
      <button class="icon" title="Play" onclick="playSong(${ai},${bi},0)">&#9654;</button>
      <button class="icon" title="Delete album" onclick="delAlbum(${ai},${bi})">&#128465;</button></div>
      ${b.songs.map((s, si) => `<div class="song"><span class="n">${s.track_no || ""}</span>
        <span class="t">${esc(s.title)}${s.artist !== a.name ? ` <span class="pill">${esc(s.artist)}</span>` : ""}</span>
        <span class="d">${mmss(s.duration)}</span>
        <button class="icon" title="Play" onclick="playSong(${ai},${bi},${si})">&#9654;</button>
        <button class="icon" title="Edit tags" onclick="editSong(${ai},${bi},${si})">&#9998;</button>
        <button class="icon" title="Delete" onclick="delSong(${ai},${bi},${si})">&#128465;</button></div>`).join("")}
    </div>`).join("")}</details>`).join("") : '<span class="pill">No songs found.</span>';
  lazyCovers();
}
function lazyCovers() {
  const io = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) {
    e.target.style.backgroundImage = `url("${artUrl(e.target.dataset.art)}")`; io.unobserve(e.target); } }));
  document.querySelectorAll(".cover[data-art]").forEach((c) => io.observe(c));
}
const songAt = (ai, bi, si) => libData.artists[ai].albums[bi].songs[si];
window.playSong = async (ai, bi, si) => {
  const s = songAt(ai, bi, si);
  const r = await api("/api/play", {path: s.path});
  say("libToast", r.ok ? "Playing " + s.title : (r.error || "Could not play"), !r.ok);
};
async function deletePaths(paths, what) {
  if (!confirm("Delete " + what + " from the Y2?")) return;
  if (!confirm("Really delete " + paths.length + (paths.length === 1 ? " file" : " files") + "? This cannot be undone.")) return;
  say("libToast", "Deleting...");
  const r = await api("/api/delete", {paths});
  say("libToast", r.ok ? "Deleted " + r.deleted + (r.deleted === 1 ? " song" : " songs") : (r.error || "Delete failed"), !r.ok);
  loadLibrary(true);
}
window.delSong = (ai, bi, si) => { const s = songAt(ai, bi, si); deletePaths([s.path], '"' + s.title + '"'); };
window.delAlbum = (ai, bi) => { const b = libData.artists[ai].albums[bi];
  deletePaths(b.songs.map((s) => s.path), 'the album "' + b.name + '"'); };
$("libQ").oninput = () => { clearTimeout(libTimer); libTimer = setTimeout(() => loadLibrary(), 300); };
$("libRescan").onclick = async () => {
  const r = await api("/api/rescan", {});
  say("libToast", r.ok ? "The Y2 is rescanning its library" : (r.error || "Rescan failed"), !r.ok);
  loadLibrary(true);
};

// ---------------------------------------------------------------- tag editor
const FIELDS = ["title", "artist", "album", "album_artist", "year", "genre", "track_no"];
let edPath = "", edArt = null, edArtUrl = "";
window.editSong = async (ai, bi, si) => {
  const s = songAt(ai, bi, si);
  edPath = s.path; edArt = null; edArtUrl = "";
  $("edPath").textContent = s.path; $("edCands").innerHTML = ""; say("edToast", "");
  $("edCover").style.backgroundImage = `url("${artUrl(s.path)}&t=${Date.now()}")`;
  const r = await api("/api/tags?path=" + encodeURIComponent(s.path));
  const t = r.ok ? r.tags : s;
  FIELDS.forEach((f) => { $("f_" + f).value = f === "track_no" ? (t.track_no ? t.track_no + (t.track_count ? "/" + t.track_count : "") : "") : (t[f] || ""); });
  $("editor").classList.add("on"); loadNames();
};
const closeEd = () => $("editor").classList.remove("on");
$("edClose").onclick = closeEd; $("edCancel").onclick = closeEd;
$("edFile").onchange = () => {
  const file = $("edFile").files[0]; if (!file) return;
  const img = new Image();
  img.onload = () => {
    const n = Math.min(800, Math.max(img.width, img.height)), c = document.createElement("canvas");
    c.width = n; c.height = n;
    const k = Math.max(n / img.width, n / img.height), w = img.width * k, h = img.height * k;
    c.getContext("2d").drawImage(img, (n - w) / 2, (n - h) / 2, w, h);
    const data = c.toDataURL("image/jpeg", 0.88);
    edArt = data.split(",")[1]; edArtUrl = "";
    $("edCover").style.backgroundImage = `url("${data}")`;
    URL.revokeObjectURL(img.src);
  };
  img.src = URL.createObjectURL(file);
};
$("edFind").onclick = async () => {
  say("edToast", "Looking up...");
  const r = await api("/api/lookup", {artist: $("f_artist").value, title: $("f_title").value, album: $("f_album").value});
  if (!r.ok) { say("edToast", r.error || "Lookup failed", true); return; }
  say("edToast", r.candidates.length ? "Pick one to fill the form" : "Nothing found", !r.candidates.length);
  $("edCands").innerHTML = r.candidates.map((c, i) => `<div class="c" data-i="${i}">
    ${c.art_url ? `<img src="${esc(c.art_url)}" alt="">` : ""}
    <div class="t"><b>${esc(c.title)}</b>${esc(c.artist)} · ${esc(c.album)}${c.year ? " · " + esc(c.year) : ""}</div></div>`).join("");
  document.querySelectorAll("#edCands .c").forEach((el) => el.onclick = () => {
    const c = r.candidates[Number(el.dataset.i)];
    FIELDS.forEach((f) => { if (c[f]) $("f_" + f).value = c[f]; });
    if (c.art_url) { edArtUrl = c.art_url; edArt = null; $("edCover").style.backgroundImage = `url("${c.art_url}")`; }
    $("edCands").innerHTML = ""; say("edToast", "Filled in; check it and Save");
  });
};
$("edSave").onclick = async () => {
  const body = {path: edPath};
  FIELDS.forEach((f) => { body[f] = $("f_" + f).value; });
  if (edArt) body.art_base64 = edArt; else if (edArtUrl) body.art_url = edArtUrl;
  $("edSave").disabled = true; say("edToast", "Saving...");
  try {
    const r = await safeApi("/api/tags", body);
    if (!r.ok) { say("edToast", r.error || "Save failed", true); return; }
    say("edToast", "Saved"); closeEd(); say("libToast", "Saved; the Y2 is rescanning");
    loadLibrary(true);
  } finally { $("edSave").disabled = false; }
};

// ---------------------------------------------------------------- now playing
let np = null, npArtPath = null, volDrag = false;
async function refreshNow() {
  try {
    const r = await api("/api/now");
    if (!r.ok) { $("npTitle").textContent = "The player is not answering"; $("npArtist").textContent = r.error || ""; return; }
    np = r.now; np.at = Date.now();
    $("npTitle").textContent = np.title || (np.state === "stopped" ? "Nothing playing" : "");
    $("npArtist").textContent = np.artist; $("npAlbum").textContent = np.album;
    $("npPlay").innerHTML = np.playing ? "&#10074;&#10074;" : "&#9654;";
    $("npQ").textContent = np.queue_length ? (np.queue_position + 1) + " / " + np.queue_length : "";
    if (np.path !== npArtPath) { npArtPath = np.path;
      $("npArt").style.backgroundImage = np.path && !np.radio ? `url("${artUrl(np.path)}")` : "none"; }
    if (!volDrag && np.volume != null) { $("npVol").value = np.volume; $("npVolN").textContent = np.volume; }
    paintTime();
  } catch (e) { $("npTitle").textContent = "Offline"; }
}
function paintTime() {
  if (!np) return;
  const pos = np.position_ms + (np.playing ? Date.now() - np.at : 0), dur = np.duration_ms || 0;
  $("npBar").style.width = dur ? Math.min(100, 100 * pos / dur) + "%" : "0";
  $("npEl").textContent = mmss(pos / 1000); $("npRem").textContent = "-" + mmss(Math.max(0, dur - pos) / 1000);
}
async function transport(action, value) {
  const r = await api("/api/playback", value === undefined ? {action} : {action, value});
  if (!r.ok) say("npToast", r.error || "The player refused", true); else say("npToast", "");
  setTimeout(refreshNow, 250);
}
$("npPrev").onclick = () => transport("previous");
$("npNext").onclick = () => transport("next");
$("npPlay").onclick = () => transport(np && np.playing ? "pause" : "resume");
$("npSeek").onclick = (e) => { if (!np || !np.duration_ms) return;
  const k = (e.clientX - $("npSeek").getBoundingClientRect().left) / $("npSeek").clientWidth;
  transport("seek", Math.round(Math.max(0, Math.min(1, k)) * np.duration_ms)); };
$("npVol").oninput = () => { volDrag = true; $("npVolN").textContent = $("npVol").value; };
$("npVol").onchange = () => { volDrag = false; transport("volume", Number($("npVol").value)); };

// ---------------------------------------------------------------- start
refresh();
setInterval(() => { if (tab === "download" && !typing()) refresh(); }, 1500);
setInterval(() => { if (tab === "now" && !document.hidden) refreshNow(); }, 2000);
setInterval(() => { if (tab === "now") paintTime(); }, 250);
const start = location.hash.slice(1);
if (["download", "library", "now", "chat"].includes(start)) show(start);

// ---------------------------------------------------------------- chat
// The history lives on the phone (localStorage); each send posts all of it.
let chat = [];
try { chat = JSON.parse(localStorage.getItem("y2chat") || "[]"); } catch (e) { chat = []; }
let aiDefaults = null;
function paintChat(err, waiting=false) {
  $("chatLog").innerHTML = chat.length || err ? chat.map((m) => `<div class="msg ${m.role}">${esc(m.content)}</div>`).join("")
    + (waiting ? '<div class="msg assistant typing" aria-label="Waiting for the answer"><i></i><i></i><i></i></div>' : "")
    + (err ? `<div class="msg err">${esc(err)}</div>` : "") : '<span class="pill">Ask the AI anything about music.</span>';
  $("chatLog").scrollTop = $("chatLog").scrollHeight;
  localStorage.setItem("y2chat", JSON.stringify(chat.slice(-40)));
}
async function sendChat() {
  const text = $("chatIn").value.trim();
  if (!text || $("chatSend").disabled) return;
  chat.push({role: "user", content: text}); $("chatIn").value = "";
  $("chatSend").disabled = true; $("chatSend").textContent = "...";
  paintChat("", true);
  const r = await safeApi("/api/chat", {messages: chat}, 135000);
  $("chatSend").disabled = false; $("chatSend").textContent = "Send";
  if (r.ok) { chat.push({role: "assistant", content: r.reply}); paintChat(); }
  else { chat.pop(); $("chatIn").value = text; paintChat(r.error || "No answer"); }
}
$("chatSend").onclick = sendChat;
$("chatIn").onkeydown = (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendChat(); } };
$("chatNew").onclick = () => { chat = []; paintChat(); };
async function loadAi() {
  paintChat();
  const r = await safeApi("/api/status");
  const c = (r.status || r).config || {};
  aiDefaults = {endpoint: c.ai_default_endpoint || "", model: c.ai_default_model || ""};
  if (document.activeElement !== $("aiEndpoint")) $("aiEndpoint").value = c.ai_endpoint || "";
  if (document.activeElement !== $("aiModel")) $("aiModel").value = c.ai_model || "";
  $("chatModel").textContent = c.ai_model ? "Model: " + c.ai_model : "";
}
async function saveAi(endpoint, model) {
  const r = await safeApi("/api/config", {ai_endpoint: endpoint, ai_model: model});
  say("aiToast", r.ok ? "Saved" : (r.error || "Not saved"), !r.ok);
  if (r.ok) loadAi();
}
$("aiSave").onclick = () => saveAi($("aiEndpoint").value.trim(), $("aiModel").value.trim());
$("aiReset").onclick = () => aiDefaults && saveAi(aiDefaults.endpoint, aiDefaults.model);

// ---------------------------------------------------------------- edit / delete from the Y2's QR code
// The Y2's hold menu opens /?edit=<token> or /?delete=<token>: one song, one use, 10 minutes.
const PH_FIELDS = [["title", "Title"], ["artist", "Artist"], ["album", "Album"], ["album_artist", "Album artist"],
  ["track_no", "Track"], ["year", "Year"], ["genre", "Genre"]];
const phQuery = new URLSearchParams(location.search);
const phAction = phQuery.get("edit") ? "edit" : phQuery.get("delete") ? "delete" : "";
const phToken = phQuery.get(phAction) || "";
let phSong = null;
function phDone(msg) {
  $("phBody").innerHTML = `<p><b>${esc(msg)}</b></p><p class="hint">The Y2 has updated its library. You can close this page.</p>`;
  say("phToast", "");
  history.replaceState(null, "", location.pathname);
}
function phSummary() {
  const s = phSong;
  return `<div class="album-head"><div class="cover" style="background-image:url('${artUrl(s.path)}')"></div>
    <div class="t"><b>${esc(s.title)}</b><span class="hint">${esc(s.artist)}${s.album ? " · " + esc(s.album) : ""}</span></div></div>
    <div class="hint">${esc(s.path)}</div>`;
}
function phSteps(n) { return `<div class="steps">${[1, 2, 3].map((i) => `<span class="${i <= n ? "on" : ""}"></span>`).join("")}</div>`; }
function phEdit() {
  $("phTitle").textContent = "Edit Metadata";
  const t = phSong;
  const val = (f) => f === "track_no" ? (t.track_no ? t.track_no + (t.track_count ? "/" + t.track_count : "") : "") : (t[f] || "");
  $("phBody").innerHTML = phSummary() + `<div class="form">${PH_FIELDS.map(([f, label]) =>
    `<label for="p_${f}">${label}</label><input type="text" id="p_${f}" value="${esc(val(f))}" autocomplete="off"${LIST_FOR[f] ? ` list="${LIST_FOR[f]}"` : ""}${f === "year" || f === "track_no" ? ' inputmode="numeric"' : ""}>`).join("")}</div>
    <div class="row" style="justify-content:center"><button id="phSave">Save</button></div>`;
  loadNames();
  $("phSave").onclick = async () => {
    const body = {token: phToken};
    PH_FIELDS.forEach(([f]) => { body[f] = $("p_" + f).value; });
    $("phSave").disabled = true; say("phToast", "Saving...");
    const r = await safeApi("/api/phone/edit", body);
    if (!r.ok) { $("phSave").disabled = false; say("phToast", r.error || "Save failed", true); return; }
    phDone("Saved.");
  };
}
function phDelete(step) {
  $("phTitle").textContent = "Delete Track";
  if (step === 1) {
    $("phBody").innerHTML = phSteps(1) + phSummary() +
      `<p>This deletes the song from the Y2's card, with its lyrics and cover files. It cannot be undone.</p>
      <div class="row" style="justify-content:flex-end"><button class="sec" id="phNo">Keep It</button><button class="danger" id="phNext">Continue</button></div>`;
    $("phNo").onclick = phCancel; $("phNext").onclick = () => phDelete(2);
  } else if (step === 2) {
    $("phBody").innerHTML = phSteps(2) + `<p>Type <b>DELETE</b> to go on.</p>
      <input type="text" id="phTyped" autocomplete="off" autocapitalize="characters" placeholder="DELETE">
      <div class="row" style="justify-content:flex-end"><button class="sec" id="phNo">Keep It</button><button class="danger" id="phNext" disabled>Continue</button></div>`;
    $("phTyped").oninput = () => { $("phNext").disabled = $("phTyped").value !== "DELETE"; };
    $("phNo").onclick = phCancel; $("phNext").onclick = () => phDelete(3);
    $("phTyped").focus();
  } else {
    $("phBody").innerHTML = phSteps(3) + `<p>Last step: <b>${esc(phSong.title)}</b> will be gone for good.</p>
      <button class="red" id="phGo">Delete Forever</button>
      <div class="row" style="justify-content:flex-end"><button class="sec" id="phNo">Keep It</button></div>`;
    $("phNo").onclick = phCancel;
    $("phGo").onclick = async () => {
      $("phGo").disabled = true; say("phToast", "Deleting...");
      const r = await safeApi("/api/phone/delete", {token: phToken, summary: true, typed: "DELETE", final: true});
      if (!r.ok) { $("phGo").disabled = false; say("phToast", r.error || "Delete failed", true); return; }
      phDone("Deleted.");
    };
  }
}
function phCancel() { $("phone").classList.remove("on"); history.replaceState(null, "", location.pathname); }
$("phClose").onclick = phCancel;
async function phOpen() {
  $("phone").classList.add("on");
  const r = await api("/api/phone?t=" + encodeURIComponent(phToken));
  if (!r.ok) { $("phBody").innerHTML = `<p>${esc(r.error || "This code does not work any more.")}</p>`; return; }
  phSong = r.tags;
  if (r.action !== phAction) { $("phBody").innerHTML = "<p>This code is for something else.</p>"; return; }
  if (phAction === "edit") phEdit(); else phDelete(1);
}
if (phAction) phOpen();
</script>
</body>
</html>
"""
