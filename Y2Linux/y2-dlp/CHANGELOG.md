# y2-dlp changelog

y2-dlp has its own version (`y2_dlp/__init__.py`, shown by `y2-dlp --version` and as
`version` in `/api/status`), independent of the Y2Linux/Y2Reborn base release it is
built on (`1.0.0-beta.9.3.70`).

## 0.2.11

- **Fix Tags with AI**: the Y2 fixes song tags with the AI on its own, no
  phone needed. Hold a song, album, artist or folder in Reborn's Library
  and pick **Fix Tags with AI**; Add Audio > Settings has **Fix All Tags
  with AI** (asks first), a progress line with a **Cancel** row while it
  runs, and **Undo AI Tags**. The AI gets each song's tags, file and folder
  name and source title, up to 20 songs a request, and only tags it is sure
  of are written (title, artist, album, album artist, year, genre, track).
  With online tags on, an iTunes match that agrees adds square cover art
  when the song has none or a video frame. The old tags go to
  `/media/sd/y2-dlp/ai-undo.jsonl` first; Undo puts the last run back.
  One job at a time, with the workload lease held; a slow or rate-limited
  AI is waited for and retried.
- CLI: `y2-dlp ai-retag [paths]` (none = the whole library; `--dry-run`
  only prints what would change, `--wait` follows the job),
  `y2-dlp ai-retag-cancel` and `y2-dlp ai-undo`; control-socket commands
  `ai_retag`, `ai_retag_all`, `ai_retag_cancel`, `ai_undo`, and
  `ai_retag` in `status`.
- The control socket takes requests up to 4 MiB (was 64 KiB), so a big
  artist's song list fits.
- **Chat** tab on the web page: talk to an AI from your phone. The history
  stays on the phone. **AI settings** under it set the endpoint (any
  OpenAI-compatible address) and model; the default is Kilo Code's keyless
  gateway (`https://api.kilo.ai/api/gateway`, `kilo-auto/free`), with no
  key or account. Saved in `config.json` as `ai_endpoint` / `ai_model`
  (`ai_api_key` only by hand, for other endpoints; never shown).
- `y2_dlp/ai.py`: one client for the rest of y2-dlp: `Client.from_config(cfg)`,
  then `.chat(messages)`, `.ask(prompt, system=)` or `.ask_json(...)` (for
  tag fixing later). Uses the standard library only (`urllib`).
  Replies stream in: a call gives up after 30 s of silence or 2 min in all
  (kilo-auto/free routes to reasoning models that can think 30-60 s). The
  Chat tab shows ". . ." while it waits and asks for short plain-text
  answers (about 4x faster on a long question). A rate limit (HTTP 429,
  or an error that says so) holds that endpoint back for its Retry-After
  (else 60 s): calls fail at once with the wait, without asking it again.
- Reborn: a library scan says "N new songs added" only for files at new
  paths. A re-tagged song (Fix Tags with AI, or an undo) is read again but
  is no longer announced as new.

## 0.2.10

- **REBEL Area 69 (1.0)**, a new dark Now Playing skin: a 3D alien in the
  lower right, nothing behind it but the dark lab, turns its head while music plays and stops
  on its frame when paused, going on from it on play; title, artist,
  album and the time sit large on the left. Sprite sheets can now run on
  a play clock (`"clock": "playing"`); others keep the wall clock.
- **Add Video**: Home's "Add Music" is now **Add Audio**, with **Add Video**
  below it. Add Video's search and Phone Drop queue films: H.264 at most
  480p with AAC sound, joined into an MP4 without re-encoding, saved to
  `/media/sd/Videos` (Reborn's Videos) with their own archive
  (`archive-video.txt`). ffprobe checks each film; one the Y2 can't play
  (HEVC, AV1) shows "Not playable on the Y2" in the queue and is removed.
  The web page has an Audio / Video toggle (`?mode=video` preselects it);
  `enqueue` takes `"mode": "video"`.
- **Edit Metadata and Delete Track** in a song's hold menu: each shows a
  QR code that finishes the job on the phone. The code carries a one-time
  token for that file (10 minutes, works once; IPC `issue_token`). Edit
  opens a form filled with the song's tags; Delete asks three times (the
  song, "type DELETE", a red Delete Forever) and removes the file with its
  own lyrics and cover beside it. Reborn then rescans, and the code reads
  "Done on phone" for 2 s and closes (control op `phone_done`). The code
  shows under every skin, and the rescan before "done" leaves it open.

## 0.2.9

- **Our skins are named REBEL and every skin and view shows its version**:
  REBEL NeoTokyo (1.3) and REBEL Walker (2.0); the Skin picker shows each
  skin's version beside its name, and Settings › Library › Browsing ›
  Views the version of Crate (1.1), Wall (1.2), Tunnel (1.2) and Bubbles
  (1.1).
- **REBEL NeoTokyo keeps the cover on the record all the way**: the
  stack's top record shows the next song's cover; when a song starts, the
  arm lifts that record, cover and all, and carries it to the turntable,
  where the record under it on the stack shows the song after. Set down,
  it starts turning from where it lies, without a jump. The carried
  record draws the song's library thumbnail, so from the first frame
  after Next it shows the new song's cover, never the last song's while
  the full cover decodes. Skins can move a
  cover or picture frame by frame with a song change (`path`), show the
  next song's cover (`source: "next"`), put a picture on a quadrilateral
  (`corners`) and start a spinning cover later (`spin_from`).

## 0.2.8

- **The companion web page becomes a phone app for the Y2** (port 8080),
  in three tabs. **Download** as before, plus **Import**: a playlist or
  album link lists every song (`yt-dlp --flat-playlist`), ticked unless the
  download archive already has it, and queues the ticked ones one by one.
  **Library**: the card's music by artist, album and song with covers,
  search and free space; Play on the Y2, Delete (asked twice), Rescan, and
  a tag editor (title, artist, album, album artist, year, genre, track
  number, a new cover) with Find metadata from iTunes. **Now Playing**: a
  remote with the cover, progress (tap to seek), previous, play/pause,
  next and volume. Library changes happen in the microSD write window and
  Reborn rescans.
- **Reborn** (in this image): Settings › Library › Browsing › Views shows
  Albums as Cover Flow, Crate, Wall, Tunnel or a list, and Artists as a
  list or Bubbles; two new Now Playing skins, Neo-Tokyo Jukebox
  and Walker (a real animated 3D robot on a treadmill in a
  pre-rendered test bay, the cover on its monitor); the control socket's status gives
  the playing song and volume, and `play_path` plays a library file.
- **Reborn, after the first test on the device**: skins' moving pictures
  and Bubbles redraw exactly when their next frame is due (steady, no
  jitter); Wall grows the focused cover half again in place, no covers
  dimmed, with its name under the grid; Tunnel's years are small labels
  under their covers, never half hidden behind a nearer one; Bubbles stay
  on screen, show more at once and pop visibly; Neo-Tokyo's arm moves in
  36 eased frames, holds the record by its rim, and the tonearm swings off
  the platter while the record changes; its light tubes sit on the jukebox
  face; skins can put the cover on any quadrilateral (`corners`).
  Mecha-DJ is gone.

## 0.2.7

- **The click wheel moves the keyboard focus** on every on-screen keyboard
  (Search for Music, library search, Wi-Fi, station search, playlist names,
  Last.fm, the player's name): one key per click in reading order, along
  the row and on to the next row's first key; the last key wraps to the
  first. Select types the key; the buttons still move as arrows. In the
  library search the wheel now stays on the keys: Up from the top row or
  Search goes into the results.

## 0.2.6

- **Select on a finished download plays it** (Reborn's Downloads screen):
  the song plays now and what was playing goes on after it. A song the
  library has not read yet starts Scan for Music instead.
- **The library is scanned when the queue runs dry** after finishing new
  songs (once per queue, a quick scan), even off the Add Music screens; the
  toast says "N new songs added". Reborn follows the queue every 5 s in the
  background while downloads are pending.
- **"Add Music" instead of y2-dlp, no "YouTube" on the Y2.** Home's entry and
  its screen are "Add Music" (the home menu key stays `y2_dlp`), search is
  "Search for Music" ("Song, artist, album or keyword"), and messages say
  "downloader" ("Downloader is busy, try again", "Update Downloader").
- **Plainer wording.** The slow step now reads "Solving puzzle… this is
  normal" with the hint "this step takes up to 3 min" (the solve is ~110 s on
  the Y2, a whole download 2.2–2.5 min). The other phases say "Starting
  downloader" and "Fetching song info". The Phone Drop page is titled "Add
  Music", asks for "a video link" and searches by "Song, artist, album or
  keyword"; it no longer says "YouTube". The CLI, logs and README keep the
  names yt-dlp and y2-dlp.

## 0.2.5

- **Official music videos match on iTunes despite a different length.** A
  video titled "(Official Video)", "Official Music Video", "[Official HD
  Video]", "Videoclip", "Video Oficial" or "Clip Officiel" may now differ from
  the album take by up to 20% of the album take's length (was 5 s): videos add
  intros and outros or are shorter edits. In that wider window a track from a
  live album ("Live", "Unplugged", "In Concert") is not used. "Official
  Audio", lyric videos, visualizers and other uploads keep the 5 s rule, and
  the song name and artist must still agree as before. On the developer's
  card, the 6 official videos with no match in 0.2.4 now match their studio
  albums: "Take On Me" (244 s vs 228.5 s), "Africa" (271 s vs 295 s),
  "Smells Like Teen Spirit" (278 s vs 301 s), "Perfect" (282 s vs 263 s),
  "Schism" (446 s vs 408 s) and "Sweet Child O' Mine" (303 s vs 356 s).
- **Full-album uploads are looked up as albums.** "Artist - Album (Full
  Album)" uploads were never looked up; now they get the album's year, genre,
  album artist and square cover, and the album's name as album and title
  (still one file: nothing is split). Apple's album search finds nothing for
  many albums ("Korn Life Is Peachy"), so it is one song search for the artist
  and album name, and a result counts for its album: the album name must be
  the upload's, ignoring remaster, deluxe, anniversary and similar notes and
  years ("Rust in Peace Remastered & Extended" ~ "Rust In Peace (2004 Remix /
  Expanded Edition)"); the artist must be exactly the same ("Korn", not "Korn
  Tribute Band"), as there is no length to compare; singles and EPs don't
  count; the original album wins, and edition notes are dropped from the name
  ("As The Palaces Burn (10th Anniversary Deluxe Edition)" -> "As The Palaces
  Burn"). Uploads without " - " ("LAMB OF GOD Sacrament FULL ALBUM") are not
  album uploads to the title rules and are still looked up as songs.
  `retag --online` now looks up album files too and leaves one alone once its
  tags read as the match.
- "The Singles ..." albums (e.g. a-ha's *The Singles 1984-2004*) count as
  compilations, so the studio album wins over them. Between albums of the
  same year, one named after the artist loses: Nirvana's 2002 best-of
  *Nirvana* dates "Come As You Are" 1991 like *Nevermind*, and the wider
  window let it win (found on the Y2); a self-titled debut with nothing else
  that year (Korn's *Korn*) still wins.
- Run `y2-dlp retag --online` to look up songs already on the card again
  (searches from the last 30 days are cached, so it is quick). On the
  developer's Y2 (0.2.5 pushed over SSH), the dry run over the 23-file card
  took 18 s and matched 12: the 6 official videos above and all 6 "Artist -
  Album (Full Album)" uploads (Korn *Korn* and *Life Is Peachy*, Megadeth
  *Peace Sells... But Who's Buying?* and *Rust In Peace*, Lamb of God *As The
  Palaces Burn*, ODESZA *A Moment Apart*). `--apply` wrote all 12 in 19 s
  (square covers, full-length audio intact); a dry run afterwards had nothing
  left to retag.
- Measured on the Y2 (rootfs-only flash of this build, CI run 50030953614):
  "Nirvana - Lithium (Official Music Video)", not on the card before, matched
  *Nevermind* (1991, Rock, track 5/13, 600x600 cover), not the best-of
  *Nirvana*, in 2:27 end to end. "Nirvana - In Bloom (Official Music Video)"
  was queued over Wi-Fi and finished with USB unplugged in 2:14 (challenge
  solve ~105 s, download and tagging ~7 s); it was written and tagged normally.

## 0.2.4

- **Tags and cover art are looked up on iTunes.** An ordinary upload (not
  YouTube Music) is searched on Apple's iTunes Search API (free, no key)
  before it is named. A confident match tags it with the real artist and
  song name, album, album artist, year, genre, track and disc number, embeds
  the 600x600 album cover instead of the 16:9 video frame, and files it under
  the matched artist: "Rick - Never gonna give you up" becomes **Rick
  Astley** / **Never Gonna Give You Up** on *Whenever You Need Somebody*
  (1987). A result is used only if its length is within 5 s of the video's,
  its song name is the title's (ignoring case, punctuation and version notes
  like "(Remastered 2009)" or "feat. X"; "(Live)" or "(Remix)" on one side
  only is a different recording) and its artist agrees with the title's (or,
  for a title without " - ", with the channel, e.g. "RickAstleyVEVO"). The
  original album is preferred over singles, EPs and compilations. No match,
  no network or an Apple error: the 0.2.3 title rules' tags, as before.
  YouTube Music tracks and full-album uploads are not looked up. Rules in
  `y2_dlp/lookup.py`; searches are cached for 30 days in
  `/data/y2-dlp/itunes-cache.json`. If the cover can't be fetched, yt-dlp
  embeds the video thumbnail as before.
- **On by default; can be turned off** in the web UI ("Tags: from title
  only"), with `y2-dlp online-tags off`, or `"online_tags": false` in
  `config.json`. A lookup sends the video title to Apple.
- **`y2-dlp retag --online [--apply]`** does the same for files already on the
  card: every y2-dlp download the title rules handle (to retag, or already
  done, and no album yet) is looked up, matched against the file's own
  length, and on a match gets the full tags and the square cover (written by
  the same safe copy-and-rename). Searches are spaced ~3 s apart (Apple
  allows ~20 a minute), so a first run over 500 songs takes ~25 minutes;
  cached searches are instant, so `--apply` after the dry run is quick. On
  Apple's rate limit it waits a minute, then stops looking up. Matched files
  have an album, so later runs leave them alone. YouTube Music tracks,
  hand-edited and non-y2-dlp files are never touched.
- Checked on the developer's Mac with yt-dlp 2026.12.12 (the device's
  version): a download of "Rick Astley - Never Gonna Give You Up (Official
  Video) (4K Remaster)" was filed under `Rick Astley/` with album, year
  1987, genre Pop, track 1/10 and a 600x600 JPEG cover.
- Measured on the Y2 (rootfs-only flash of this build): an uncached lookup adds
  ~1.2 s to a download (iTunes search 0.44 s, cover 0.80 s); downloads took
  ~2.2–2.5 min end to end, almost all of it YouTube's challenge solve. The Rick
  Astley video matched with the same tags and 600x600 cover as on the Mac.
  Official videos with an intro or a video edit don't match on length ("a-ha -
  Take On Me (Official Video)" 244 s vs 228.5 s on the album, "Toto - Africa
  (Official HD Video)" 271 s vs 295 s) and keep the title rules' tags. The
  Africa download ran over Wi-Fi with USB unplugged and was written normally.
  `y2-dlp retag --online` on a 23-file card: dry run 56 s (2 matches: ODESZA
  "A Moment Apart" and TOOL "Right In Two"; 3 full-album uploads retagged by
  title; 17 no match), `--apply` 9 s from the cache.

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
