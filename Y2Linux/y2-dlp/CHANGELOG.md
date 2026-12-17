# y2-dlp changelog

y2-dlp has its own version (`y2_dlp/__init__.py`, shown by `y2-dlp --version` and as
`version` in `/api/status`), independent of the Y2Linux/Y2Reborn base release it is
built on (`1.0.0-beta.9.3.70`).

## 0.2.1

- **Downloads work without USB attached.** Y2Linux mounts a healthy microSD
  read-only between writes ("protected"); y2-dlp never asked for a write window, so it
  only worked while USB was connected (the platform's `usb` holder kept the card
  writable). y2-dlp now holds its own `y2-dlp` window (`y2-platform media write
  --holder y2-dlp`, 180 s, renewed every 60 s) for the whole download, and short
  windows for `config.json`, `queue.txt` and the SSH key drop.
- The card is checked for writability **before** yt-dlp starts, so a read-only or
  damaged card fails at once ("microSD is read-only - check/repair the card",
  "microSD has filesystem errors ... repair it") instead of after ~2 min of Preparing.
- Search: no `--js-runtimes` for flat searches (no `yt-dlp --help` probe before a cold
  first search); a timed-out search answers "Search timed out, try again". Reborn waits
  75 s (was 25 s, below the daemon's 60 s) and runs searches on their own thread.
- Reborn: Play/Pause always plays/pauses music, also on the Downloads screen (it used to
  pause the download queue there, so a press meant to stop a song paused the downloads
  instead); the queue is paused from its **Pause/Resume Queue** row, and the screen says
  when the queue is paused.
- Reborn: IPC timeouts read as friendly text instead of the raw OS error (EAGAIN,
  "Resource temporarily unavailable"); Settings/Phone Drop paths fixed to `/media/sd`.

## 0.2.0 (347c0a9)

- Real yt-dlp phases in status (`starting`, `extracting`, `solving`, `downloading`,
  `converting`, `finishing`) with `phase`, `detail`, `phase_elapsed`.
- Reborn shows **Preparing…** (animated dots, elapsed time, "can take about 2 min"
  hint) while YouTube's JS challenge is solved in QuickJS, and an animated
  "Converting audio…" for real re-encodes.
- Native streams: `bestaudio[ext=m4a]` for M4A and `bestaudio[acodec=opus]` for Opus,
  so `-x` only remuxes (post-processing ~30 s → ~2 s for a 2-min track).

## 0.1.0

- First release: daemon, Unix-socket IPC, LAN web UI, queue.txt watcher, Reborn screens.
