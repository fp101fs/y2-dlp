# y2-dlp idea scores (2026-12-17)

Each idea is scored on four axes, 0–25 each, summed to /100:

- **Impact**: how much it improves day-to-day use of the Y2.
- **Priority**: how soon it should land (user-visible pain, unblocks other ideas).
- **Ease**: how little code it needs and how little it disturbs (25 = a string change).
- **Risk**: how safe it is (25 = can't break anything; low = data loss, bricking, regressions).

Code references are where the change would go today.

## Ranking

| Rank | # | Idea | Impact | Priority | Ease | Risk | **Score** |
|---|---|---|---|---|---|---|---|
| 1 | 0 | "Solving…" wording + "this step takes up to 3 min" | 20 | 22 | 25 | 24 | **91** |
| 2 | 5b | Rename the home entry y2-dlp → "Add Music" | 16 | 17 | 24 | 23 | **80** |
| 3 | 4 | Select on a completed download plays it | 20 | 18 | 17 | 21 | **76** |
| 4 | 5a | Remove "YouTube" from the UI | 14 | 15 | 23 | 22 | **74** |
| 5 | 9 | "Song, artist, album or keyword" | 8 | 16 | 25 | 25 | **74** |
| 6 | 5c | "yt-dlp"/"y2-dlp" → "downloader" in messages | 13 | 14 | 23 | 22 | **72** |
| 7 | 7 | Scan for Music when the queue finishes | 19 | 19 | 18 | 16 | **72** |
| 8 | 12 | Bigger status text on the current download | 13 | 14 | 19 | 21 | **67** |
| 9 | 10b | Search history (last 10) | 15 | 13 | 16 | 21 | **65** |
| 10 | 10c | "+ album" button (+ filter out short results) | 17 | 13 | 14 | 17 | **61** |
| 11 | 10a | Clear (×) button in the search field | 12 | 12 | 15 | 21 | **60** |
| 12 | 2 | Click wheel moves the keyboard focus | 18 | 14 | 12 | 15 | **59** |
| 13 | 6 | Bigger "Searching…" with animated dots | 10 | 11 | 16 | 22 | **59** |
| 14 | 11 | Smaller right-aligned "⏸ Pause queue" button | 6 | 6 | 14 | 22 | **48** |
| 15 | 8 | Delete track/album with double confirm | 16 | 11 | 10 | 8 | **45** |
| 16 | 13 | Settings cog on Search / Queue screens | 4 | 3 | 18 | 20 | **45** |
| 17 | 3 | "Edit info" in the track long-press menu | 14 | 8 | 7 | 12 | **41** |
| 18 | 1 | Web flasher / "doctor" | 22 | 8 | 3 | 5 | **38** |

**Suggested first batch (one release, mostly strings):** 0, 5a, 5b, 5c, 9, plus 4 and 7
together. All except 4 and 7 are string changes; 4 and 7 are small, related logic changes.

## Notes per idea

### 0. Solving wording — 91
- Phase label lives in `Y2Linux/y2-dlp/y2_dlp/runner.py:64` (`"Solving YouTube challenge"`);
  the hint in `Y2Reborn/crates/reborn-core/src/y2_dlp.rs:255` and the web UI in
  `y2_dlp/web_ui.py:149`. A test asserts the joined string (`y2_dlp.rs:358`).
- Suggest: `Solving puzzle… this is normal` / hint `this step takes up to 3 min`. Fits with 5a.
- "Up to 3 min" matches measurements: the solve is ~110 s, a whole download 2.2–2.5 min.

### 1. Web flasher / doctor — 38
- A browser flasher would mean porting the MT6582 preloader/DA protocol (mtkclient, Python)
  to WebUSB/WebSerial. That's months of work, and a mistake leaves the Y2 stuck in DA mode
  (it already happened once when the flasher was killed mid-write). Very high impact, very
  low ease and safety.
- **Cheaper alternative (~65 on its own):** a Mac "doctor" script that wraps
  `flash-mtk-macos.py` and does the error-prone parts automatically: verify the release
  checksums, wait until the Y2 is unplugged, tell the user to hold Power and replug, log
  to a file (never piped), then print the post-flash steps. It could also check USB SSH,
  the y2-dlp version and which daemon is running.

### 2. Click wheel on the keyboard — 59
- Today the wheel deliberately never reaches the keyboard (`keyboard.rs:4`, `:320`), and in
  library search a wheel turn folds the keys into the results (tests at `keyboard.rs:1004`).
  The keyboard is shared with Wi-Fi passwords and station search.
- Doable as a y2-dlp-search-only (or global) mode where the wheel steps through keys in
  reading order, but it conflicts with the fold-on-wheel behaviour. Decide which wins.

### 3. Edit info on long-press — 41
- Needs a tag editor screen with one keyboard session per field, a tag writer (Reborn has
  none; the y2-dlp daemon has mutagen, so it could go over its socket), opening the SD
  write window, and a forced library rescan (Reborn's automatic scan can miss tag-only
  edits). Several moving parts for an occasional fix; `y2-dlp retag` covers bulk cases.

### 4. Select on a completed download plays it — 76
- Queue items already carry `output_path` (`reborn-core/src/y2_dlp.rs`). Today, Select on a
  `done` item only shows "Hold Select to cancel or remove" (`y2_dlp_ui.rs:253`).
- Needs: find the track in the library by path, start playback, open Now Playing. If the
  file isn't scanned yet, scan first (pairs with 7) or play the path directly.

### 5a. Remove "YouTube" from the UI — 74
- On-device: hub row "Search YouTube", "Searching YouTube…", "connect to Wi-Fi to search
  YouTube" (`y2_dlp_ui.rs`), phase label (`runner.py:64`). Web UI placeholders
  ("Paste YouTube URL…", "Search YouTube audio…", `web_ui.py:83,87,226`).
- Strings only; update the tests that assert them. The Phone Drop web page still needs to
  say what kind of link to paste ("Paste a video link…").

### 5b. "Add Music" home entry — 80
- `reborn-core/src/home.rs:20,36` and the screen title `screens.rs:831`. Keep the internal
  key `y2_dlp` so customised home menus and saved settings keep working.

### 5c. "downloader" instead of yt-dlp / y2-dlp — 72
- "y2-dlp is busy, try again" (`reborn-core/src/y2_dlp.rs:267`), "y2-dlp Settings"
  (`screens.rs:835`), "Update yt-dlp" (`y2_dlp_ui.rs` settings page). Suggest "Downloader is
  busy", "Add Music Settings", "Update downloader" (still showing the version number).
- Keep the real names in the CLI, logs and README, where they help debugging.

### 6. Bigger animated "Searching…" — 59
- The animated dots are easy: `anim_frame` already drives the download dots.
- Double size is harder: it's the page's single status line, so a bigger one needs a custom
  draw for the Search page (or an empty-state centred label while no results exist).

### 7. Scan for Music when the queue finishes — 72
- `Effect::ScanLibrary` exists (`main_loop.rs:1839`); trigger it when the queue goes from
  active to idle with at least one new `done` item. Toast with the existing `scan_toast`.
- Risk: a scan competes with playback for the MT6582's CPU; debounce it and only scan once
  per drained queue. Makes 4 reliable.

### 8. Delete track/album — 45
- The confirm framework exists (`ConfirmAction::DeletePlaylist`, `context_menus.rs:101`), so
  the two-step dialog is moderate work.
- The hard part is safety: deleting files can't be undone, the card is mounted `ro` between
  writes (Reborn would need its own write-window holder), and an album delete must not
  remove files outside the album folder or the folder of a shared compilation. Needs
  careful tests. Double confirm as described (move with a hardware button, then Select,
  twice with different buttons) fits the existing button model.

### 9. "Song, artist, album or keyword" — 74
- `keyboard.rs:119`. Check it still fits the 480 px field (shorten to "Song, artist,
  album…" if not). Easy and safe, but small impact.

### 10a. Clear (×) in the search field — 60
- Needs a new focus target inside the keyboard's text field, reachable with the existing
  Up/Down/Left/Right model. A "Clear" key on the keys row would be simpler and just as
  quick.

### 10b. Search history — 65
- Keep the last 10 queries (in the y2-dlp config or Reborn state), shown as rows like search
  results; Select fills the field. Low risk, useful on a device where typing is slow.

### 10c. "+ album" — 61
- Appending " album" is trivial. The filter needs a numeric duration in search results
  (there's `duration_str` today) and probably more than the current top 10 results, or an
  album search can come back nearly empty.
- Full-album uploads already get album tags from the iTunes lookup (0.2.5), so this fits.
- Layout: three buttons on the hint's row is tight at 480 px; consider icons only.

### 11. Pause queue button — 48
- Queue rows are full-width list `Item`s; a narrow right-aligned button needs a new row kind
  or custom draw. A pause/play icon on the existing row gets most of the value for little
  work.

### 12. Bigger text for the current download — 67
- Give the active item's secondary lines a larger face, but only for the top item. Good
  readability win on the small screen; check that long statuses still fit or wrap.

### 13. Settings cog — 45
- y2-dlp already has a Settings screen (hub row "Settings": audio format, output folder,
  update). A cog on Search/Queue would duplicate it. Low value unless the hub goes away.
