# y2-dlp changelog

y2-dlp has its own version (`y2_dlp/__init__.py`, shown by `y2-dlp --version` and as
`version` in `/api/status`), independent of the Y2Linux/Y2Reborn base release it is
built on (`1.0.0-beta.9.3.70`).

## 0.2.3

- **"Artist - Song" titles are split.** An ordinary upload titled like
  "Korn - Life Is Peachy (Full Album) HQ" is now tagged artist **Korn**, track
  **Life Is Peachy**, and filed under `Korn/`. The title is split at the first
  " - " (also – or —); noise such as "(Official Music Video)", "[HD]", "HQ",
  " - Official Audio" or "| Full CD Session ..." is dropped from the track. A
  "Full Album" / "Full EP" / "Full CD" upload also gets that name as album
  (album artist = artist). Titles without a dash keep the 0.2.2 rule (video
  title as artist and track); real YouTube Music metadata is kept as before.
  Rules in `y2_dlp/metadata.py` (`split_title`).
- **`y2-dlp retag [--apply]`** re-tags music downloaded by older versions by
  these rules: files with the channel as artist (before 0.2.2) or the video
  title as artist (0.2.2). A dry run lists every change; `--apply` writes them
  inside a microSD write window. YouTube Music tracks (album, album artist or
  "Provided to YouTube by"), hand-edited files and non-YouTube files are left
  alone. Each file is tagged on a hidden copy beside it, read back, synced and
  renamed over the original (same name and folder), so a power loss can't
  leave a half-written file. Running it again changes nothing. Afterwards run
  **Scan for Music** in Reborn: the automatic scan can miss tag-only edits.
  Run on the developer's Y2: 12 of 14 files retagged, cover art kept, Reborn's
  library shows the new artists after Scan for Music.

## 0.2.2

- **The Y2 no longer sleeps in the middle of a download.** On battery with the
  screen dark, Reborn put the player into deep suspend after 60 s and the
  kernel parked CPU cores: nothing told the platform y2-dlp was working. The
  web UI (`/api/status`) stopped answering from the screen blank until the
  next button press (~160 s seen on 0.2.1) and the download stalled meanwhile.
  It was not the daemon: during the ~2 min challenge solve `/api/status`
  answers in ~6 ms on the Y2 and ~20 ms over Wi-Fi. y2-dlp now holds the
  platform's own `NetworkTransfer` workload lease for each download, search
  and update (shared `/run/y2/activity.lock` + `/dev/y2-workload`, renewed
  every second, as `y2-platform` does for its transfers): sleep is refused,
  cores stay online with a 598 MHz floor.
- Reborn: a live `NetworkTransfer` lease counts as network use, so Wi-Fi is
  not powered down after 5 dark minutes during a long queue, and as busy, so
  Reborn does not keep asking for sleep (and releasing its audio sink) while
  a download runs.
- **Tags:** ordinary YouTube uploads were tagged with the uploader's channel
  as the artist (a fan channel's "Full Album" upload showed up in Music under
  that channel's name). Now artist and track are both the video title and no
  album is written; real YouTube Music metadata (artist, track, album) is
  kept. Done by a yt-dlp plugin (`yt_dlp_plugins/postprocessor/y2meta.py`,
  rules in `y2_dlp/metadata.py`) before the file is named; files still go to
  a folder per artist (YouTube Music) or channel.
- The Wi-Fi address in status is cached for 5 s (it was re-detected for every
  yt-dlp progress line and status poll).

## 0.2.1 (c5d8958)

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
