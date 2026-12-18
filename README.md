# y2-dlp

### Y2Reborn + yt-dlp
On-device `yt-dlp` audio downloader with a native click-wheel UI and LAN Phone Drop web companion for the **Innioasis Y2** running **Y2Linux** and **Y2Reborn**.

<p align="center">
  <a href="https://y2-dlp.vercel.app/"><img src="docs/buttons/flash-guide.svg" height="60" alt="Flash y2-dlp: step-by-step guide"></a>
</p>
<p align="center"><a href="https://y2-dlp.vercel.app/"><b>y2-dlp.vercel.app</b></a></p>
<p align="center">
  <a href="#let-an-ai-assistant-guide-you"><img src="docs/buttons/ai-prompt.svg" height="48" alt="Copy a prompt for your AI assistant"></a>
</p>

<table>
  <tr>
    <td align="center"><img src="docs/screenshots/01-home.png" width="400" alt="Home"><br><sub>Home</sub></td>
    <td align="center"><img src="docs/screenshots/02-add-music.png" width="400" alt="Add Music"><br><sub>Add Music</sub></td>
  </tr>
  <tr>
    <td align="center"><img src="docs/screenshots/03-search-keyboard.png" width="400" alt="Search for Music"><br><sub>Search for Music</sub></td>
    <td align="center"><img src="docs/screenshots/04-searching.png" width="400" alt="Searching…"><br><sub>Searching…</sub></td>
  </tr>
  <tr>
    <td align="center"><img src="docs/screenshots/05-search-results.png" width="400" alt="Search results"><br><sub>Search results</sub></td>
    <td align="center"><img src="docs/screenshots/06-downloading.png" width="400" alt="Downloading"><br><sub>Downloading</sub></td>
  </tr>
  <tr>
    <td align="center"><img src="docs/screenshots/07-downloads-done.png" width="400" alt="Downloads done"><br><sub>Downloads done</sub></td>
    <td align="center"><img src="docs/screenshots/08-now-playing.png" width="400" alt="Now Playing"><br><sub>Now Playing</sub></td>
  </tr>
  <tr>
    <td align="center"><img src="docs/screenshots/09-phone-drop.png" width="400" alt="Phone Drop"><br><sub>Phone Drop</sub></td>
    <td align="center"><a href="docs/screenshots/web-phone-drop-full.png"><img src="docs/screenshots/10-web-controls.png" width="400" alt="Phone Drop on a phone"></a><br><sub>Phone Drop on a phone</sub></td>
  </tr>
  <tr>
    <td align="center"><a href="docs/screenshots/web-phone-drop-full.png"><img src="docs/screenshots/11-web-downloads.png" width="400" alt="Phone Drop downloads"></a><br><sub>Phone Drop downloads</sub></td>
    <td align="center"><img src="docs/screenshots/12-settings.png" width="400" alt="Settings"><br><sub>Settings</sub></td>
  </tr>
</table>

<sub>Screenshots from a Y2 running y2-dlp 0.2.6, read from the live display; the Phone Drop web page on a Pixel 8 (tap it for the whole page).</sub>

## Contents

1. [Features](#features)
2. [Quick Start: Flash y2-dlp onto Your Innioasis Y2](#quick-start-flash-y2-dlp-onto-your-innioasis-y2)
   - 2.1 [Let an AI Assistant Guide You](#let-an-ai-assistant-guide-you)
3. [Repository Layout](#repository-layout)
4. [Releases (Prebuilt Images)](#releases-prebuilt-images)
5. [Building the Flashable Image](#building-the-flashable-image)
   - 5.1 [Option A: GitHub Actions (Recommended, x86_64 Linux)](#option-a-github-actions-recommended-x86_64-linux)
   - 5.2 [Option B: Local x86_64 Linux Build](#option-b-local-x86_64-linux-build)
6. [Flashing Your Innioasis Y2](#flashing-your-innioasis-y2)
   - 6.1 [macOS (via bundled mtkclient in Innioasis Updater.app)](#macos-via-bundled-mtkclient-in-innioasis-updaterapp)
   - 6.2 [Windows / Linux (SP Flash Tool v5.2032)](#windows--linux-sp-flash-tool-v52032)
   - 6.3 [Activating Wi-Fi & Bluetooth (First Install Only)](#activating-wi-fi--bluetooth-first-install-only)
7. [Fast Runtime Updates Over SSH (No Image Rebuild)](#fast-runtime-updates-over-ssh-no-image-rebuild)
   - 7.1 [On-device notes](#on-device-notes)
8. [Versioning](#versioning)
9. [Incremental Image Builds (CI)](#incremental-image-builds-ci)
10. [Running Tests Locally](#running-tests-locally)

## Features

- **Audio-Only Downloads on microSD:** Runs `/usr/bin/yt-dlp` + `/usr/bin/ffmpeg` + `/usr/bin/ffprobe` (`-f bestaudio -x --audio-format m4a --embed-metadata --embed-thumbnail --no-playlist`) with duplicate prevention (`/media/sd/y2-dlp/archive.txt`). Refuses to write media outside `/media/sd` so internal eMMC stays safe.
- **Video Downloads:** Home's **Add Video** (below **Add Audio**, which was Add Music) opens the same screens in video mode: search or Phone Drop queue a film, fetched as H.264 picture at most 480p with AAC sound (`-f "bv*[vcodec^=avc1][height<=480]+ba[ext=m4a]/b[ext=mp4][height<=480]"`), joined into an MP4 without re-encoding and saved to `/media/sd/Videos`, where Reborn lists it in Videos. `ffprobe` checks the picture afterwards: a film the Y2 can't show (HEVC, AV1) is reported "Not playable" in the queue and removed. The web page has an **Audio / Video** toggle; the Y2's Add Video QR opens it set to Video.
- **Native Click-Wheel UI (`Y2Reborn`):** Adds **Add Audio** and **Add Video** entries to the Home menu with 4 screens:
  1. **Downloads / Queue** — Active track progress bar, percentage, speed, and ETA; Center on failed = Retry, Hold Select = Cancel, **Pause/Resume Queue** row. Play/Pause always controls music, as on every screen.
  2. **Search for Music** — On-screen keyboard (turn the wheel to move along the keys, Center to type) → top 10 results (title, duration, channel) → Center to enqueue. A search takes ~20 s on the MT6582; Reborn waits up to 75 s and shows "Search timed out, try again" past that.
  3. **Phone Drop (Wi-Fi)** — Displays the Y2's LAN IP (`http://<ip>:8080`), a scannable QR code, and a **Scan `queue.txt`** action.
  4. **Settings** — Output format (`m4a` / `opus` / `mp3`), microSD output directory, and **Update Downloader** (`yt-dlp -U`).
- **Zero-Dependency LAN Companion Web App (port `8080`):** Open `http://<y2-ip>:8080` from any phone or laptop on the same Wi-Fi. Three tabs:
  1. **Download** — paste URLs, search YouTube, watch the queue; **Import** a playlist or album link: every song listed and ticked, the ones already on the card greyed out, "Add N to queue" downloads each on its own.
  2. **Library** — the card's music by artist → album → song with covers, search and free space; **Play** on the Y2, **Delete** (asked twice), **Rescan**, and a **tag editor** (title, artist, album, album artist, year, genre, track, new cover) with **Find metadata** from iTunes. Changes happen inside the microSD write window and the player rescans.
  3. **Now Playing** (branded **REBEL Remote**, for now; the tab keeps its "Now Playing" name) — a remote: cover, progress (tap to seek), previous / play-pause / next and volume, through Reborn's control socket.
- **Edit Metadata / Delete Track from the Wheel:** Hold Select on a song: **Edit Metadata** and **Delete Track** show a QR code; scan it on the same Wi-Fi and finish on the phone. Edit opens the song's tags in a form (title, artist, album, album artist, track, year, genre); Delete asks three times (the song, type DELETE, a red Delete Forever) and also removes the song's own `.lrc` and cover file. The code works once and for 10 minutes; when the phone is done the Y2 rescans and shows "Done on phone". Back closes the code.
- **Album Views and Bubbles:** Settings › Library › Browsing › Views shows Albums as Cover Flow, **Crate** (record sleeves tipped forward one by one), **Wall** (four across, the focused cover grows) or **Tunnel** (covers flying toward you with the years), or a List; Artists as a list or **Bubbles**. Each of our views shows its version beside its name (Crate 1.1, Wall 1.2, Tunnel 1.2, Bubbles 1.1).
- **Now Playing Skins:** **REBEL NeoTokyo** 1.3 (a pre-rendered 3D room with a robot arm that lifts the next record, its cover already on it, off the stack and sets it spinning on the turntable) and **REBEL Walker** 2.0 (a real animated 3D robot, CC-BY-4.0 "Walking robot" by komov, walking a treadmill in a pre-rendered test bay while music plays, the cover on the bay's monitor) and **REBEL Area 69** 1.0 (a dark containment lab, green haze and scanlines: a real animated 3D alien, CC-BY-4.0 "Alien" by Willy Decarpentrie, turns its head in a lit specimen tank while music plays and freezes mid-move when paused, resuming from the same frame), plus the engine features they use (sprite sheets in grids, chained sheets, once-per-song animations, sheets on a play clock, tilted covers, covers in perspective). The Skin picker shows each skin's version beside its name.
- **File-Based Queue Fallback:** Drop one URL per line into `/media/sd/y2-dlp/queue.txt` and `y2-dlp-daemon` automatically enqueues them.
- **Wi-Fi & Bluetooth Intact:** Preserves Y2Linux's native Wi-Fi (`wpa_supplicant`, `y2-connectivity`) and Bluetooth (`bluez5-utils`, `bluez-alsa` strictly on SBC/AAC/LDAC with `--disable-mp3lame`, `dbus`). `S85y2-dlp` starts after connectivity and never touches radios or audio devices.

## Quick Start: Flash y2-dlp onto Your Innioasis Y2

Short version for humans and AI agents. Details: [Releases](#releases-prebuilt-images),
[Flashing](#flashing-your-innioasis-y2), [Wi-Fi & Bluetooth](#activating-wi-fi--bluetooth-first-install-only),
[SSH](#fast-runtime-updates-over-ssh-no-image-rebuild).

**Pick one:**
- **(a) Update** a Y2 that already runs Y2Linux/y2-dlp: flash `Y2ROOT.img` only
  (`--rootfs-only`, ~1.5 min). Wi-Fi, Bluetooth, `/data` and SSH keys are kept.
- **(b) First install** from stock Android/Rockbox: full flash, then activate Wi-Fi/Bluetooth (step 7).

**Easiest:** paste this into Terminal on a Mac and follow what it says. It does steps 1–6 for you:
```bash
bash <(curl -fsSL https://raw.githubusercontent.com/fp101fs/y2-dlp/main/Y2Linux/scripts/flash-y2.sh)
```

You need: a Mac with **Innioasis Updater.app** installed in `/Applications`
(it bundles the Python + `mtkclient` the flasher uses), a USB data
cable, and a microSD card in the Y2. On Windows/Linux, use SP Flash Tool instead of steps 3–5
(see [Windows / Linux](#windows--linux-sp-flash-tool-v52032)).

1. **Download and verify the release** (replace `0.2.9` with the
   [latest release](https://github.com/fp101fs/y2-dlp/releases)):
   ```bash
   V=0.2.9
   mkdir -p ./release && cd ./release
   U=https://github.com/fp101fs/y2-dlp/releases/download/y2-dlp-v$V
   curl -fL -O $U/SHA256SUMS -O $U/y2-dlp-$V-first-install.zip
   shasum -a 256 -c SHA256SUMS                 # expect: y2-dlp-$V-first-install.zip: OK
   unzip -q y2-dlp-$V-first-install.zip
   (cd y2-dlp-first-install && shasum -a 256 -c SHA256SUMS)   # expect: every line OK
   cd ..
   ```
   Stop if any line says `FAILED`: download again.

2. **Unplug the Y2** from the Mac. Start the flasher only *after* it is unplugged.

3. **Start the flasher from the repo root**, logging to a file. Add `--rootfs-only` for (a);
   leave it out for (b):
   ```bash
   DYLD_LIBRARY_PATH="/Applications/Innioasis Updater.app/Contents/MacOS" \
   PYTHONPATH="/Applications/Innioasis Updater.app/Contents/Resources/app/vendor/mtkclient" \
   "/Applications/Innioasis Updater.app/Contents/Resources/python/bin/python3.11" \
     Y2Linux/scripts/flash-mtk-macos.py --pkg ./release/y2-dlp-first-install --rootfs-only \
     > flash.log 2>&1
   ```
   Watch progress from a second terminal window with `tail -f flash.log`.
   **Never pipe the flasher through `grep`, `head` or similar.** If the pipe closes, the
   flasher dies mid-write and leaves the Y2 stuck in download mode.

4. **Power the Y2 off** (hold **Power 10–15 s** until the screen goes dark), then **plug it in
   without pressing any button**. You should see the flasher catch the preloader, verify the
   `ANDROID!` headers and write. A few `Handshake failed, retrying...` lines are normal.

5. **Wait for `FLASH COMPLETE!`** (a trailing `[Errno 2] Entity not found` is harmless). The Y2
   now sits in preloader: **unplug it, press Power**, and plug it back in once Reborn's menu is up.

6. **Check it worked.** On the Y2, the Home menu has an **Add Audio** entry (**Add Music** on older builds). Its **Phone Drop**
   screen shows the Y2's Wi-Fi address; from a phone or laptop on the same Wi-Fi:
   ```bash
   curl -s http://<y2-ip>:8080/api/status | python3 -m json.tool | grep '"version"'
   ```
   or open `http://<y2-ip>:8080` in a browser. If you have [SSH set up](#fast-runtime-updates-over-ssh-no-image-rebuild):
   `ssh root@10.42.0.1 y2-dlp --version` should print the release's version.

7. **First install only: activate Wi-Fi and Bluetooth.** Hold **Power → Restart** once (expands
   Internal Storage), then copy the stock Innioasis Y2 v3.2.0 FM `system.img` into the player's
   `Firmware/` folder over USB. Reborn enables Wi-Fi and Bluetooth by itself
   ([details](#activating-wi-fi--bluetooth-first-install-only)). Connect the Y2 to your Wi-Fi, then do step 6.

**If something goes wrong:**
- The flasher hangs before writing anything: the Y2 was plugged in (maybe left in download
  mode) when it started. Stop it (Ctrl-C), unplug the Y2, hold Power 10–15 s, and start again from step 2.
- Nothing happens after plugging in: the Y2 was not fully off. Unplug, hold Power 10–15 s, replug.
- No y2-dlp web UI: the Y2 must be on the same Wi-Fi as your phone/laptop; the address
  is on the **Phone Drop** screen.
- Downloads: the first ~2 min of each one show **Preparing…** (YouTube's challenge is
  solved on the Y2's slow CPU); that is normal.

### Let an AI Assistant Guide You

Copy this prompt (use the copy icon at the top right of the box) and paste it into ChatGPT,
Claude, Gemini or another AI assistant. It walks you through flashing one step at a time.

```text
Help me install y2-dlp on my Innioasis Y2 music player, one step at a time.
I'm not technical: tell me exactly what to click, type or press, then wait for me
to say I'm done before giving the next step.

Read these first:
- Step-by-step guide: https://y2-dlp.vercel.app/
- Full instructions: https://github.com/fp101fs/y2-dlp#quick-start-flash-y2-dlp-onto-your-innioasis-y2

In short: on a Mac with the Innioasis Updater app in Applications, I open Terminal
and paste this line, and it tells me when to unplug, switch off and plug in the Y2:
bash <(curl -fsSL https://raw.githubusercontent.com/fp101fs/y2-dlp/main/Y2Linux/scripts/flash-y2.sh)

Rules: never tell me to unplug the Y2 or close Terminal while it is writing, and
never suggest piping the flasher's output into grep, head or similar commands.

Start by asking: am I on a Mac, and does my Y2's Home screen already show "Add Audio" (or, on older builds, "Add Music")?
```

## Repository Layout

```text
.
├── .github/workflows/build-y2-dlp.yml          # x86_64 Linux CI build -> y2-dlp-first-install artifact
├── docs/screenshots/                           # Y2 screens shown at the top of this README
├── Y2Linux/
│   ├── buildroot/
│   │   ├── Config.in
│   │   ├── board/y2/post-build-production.sh   # Allows Python3 when y2-dlp/yt-dlp is enabled
│   │   ├── configs/y2_production_defconfig     # Python3 (+xml/ssl/zlib/sqlite/unicodedata/bz2/xz/decimal), QuickJS, FFmpeg CLI/encoders, yt-dlp, y2-dlp
│   │   └── package/
│   │       ├── yt-dlp/                         # Platform-independent yt-dlp zipapp (/usr/bin/yt-dlp)
│   │       └── y2-dlp/                         # Daemon, CLI, and /etc/init.d/S85y2-dlp
│   ├── y2-dlp/                                 # Python 3 stdlib daemon, Unix IPC, LAN Web UI, unit tests
│   ├── tools/production/
│   │   ├── modernize_buildroot.py              # Keeps BlueALSA on SBC/AAC/LDAC (--disable-mp3lame)
│   │   └── verify-ffmpeg.py                    # Allows y2-dlp FFmpeg CLI + audio encoders/muxers
│   ├── scripts/
│   │   ├── build-userspace-ci.py               # CI Buildroot userspace builder (Y2ROOT.img)
│   │   ├── flash-mtk-macos.py                  # Safe macOS MT6582 flasher (full or --rootfs-only)
│   │   └── install-runtime-ssh.sh              # Fast SSH runtime deploy to /data/y2-dlp (no rebuild)
│   └── docs/y2-dlp.md                          # Build & SSH smoke-test guide
└── Y2Reborn/
    ├── crates/reborn-core/src/y2_dlp.rs        # Typed IPC contract & helpers
    ├── crates/reborn-ui/src/y2_dlp_ui.rs       # UI state, pages, click-wheel actions
    ├── crates/reborn-ui/src/views_y2_dlp.rs    # Native 480×360 screens + QR Phone Drop
    └── app/reborn/src/y2_dlp.rs                # Non-blocking Unix socket IPC worker
```

## Releases (Prebuilt Images)

Tested images are published as GitHub releases tagged `y2-dlp-v<version>` (y2-dlp's own
version, see [Versioning](#versioning)). Each one carries
`y2-dlp-<version>-first-install.zip` (the whole `y2-dlp-first-install` package: images,
scatter files, `manifest.json`, `metadata/`, inner `SHA256SUMS`) and a `SHA256SUMS` for the zip:

```bash
gh release download y2-dlp-v0.2.9 --repo fp101fs/y2-dlp -D ./release
(cd ./release && shasum -a 256 -c SHA256SUMS && unzip -q y2-dlp-0.2.9-first-install.zip)
(cd ./release/y2-dlp-first-install && shasum -a 256 -c SHA256SUMS)
```
Then flash `./release/y2-dlp-first-install` as below (`--rootfs-only` to update an installed Y2).
To publish one: download the CI artifact of the tagged commit, verify it, flash and test it
on the Y2 (incl. a download over Wi-Fi with USB unplugged), zip it, then
`gh release create y2-dlp-v<version> <zip> SHA256SUMS --target <commit>`.

## Building the Flashable Image

### Option A: GitHub Actions (Recommended, x86_64 Linux)
Pushes to `main` touching `Y2Linux/` or `Y2Reborn/` (or manual `workflow_dispatch`) run `.github/workflows/build-y2-dlp.yml`, producing the ready-to-flash **`y2-dlp-first-install`** artifact (`BOOTIMG.img`, `RECOVERY.img`, `Y2ROOT.img`, `Y2DATA.img`, `MT6582_Android_scatter.txt`, `SHA256SUMS`):

```bash
gh run download --repo fp101fs/y2-dlp -n y2-dlp-first-install -D ./y2-dlp-first-install
(cd ./y2-dlp-first-install && shasum -a 256 -c SHA256SUMS)
```

### Option B: Local x86_64 Linux Build
```bash
cd Y2Linux
python3 tools/production/build.py --output out/y2-build --public
```

## Flashing Your Innioasis Y2

### macOS (via bundled `mtkclient` in `Innioasis Updater.app`)
`flash-mtk-macos.py` verifies live `ANDROID!` magic bytes at MT6582's native `EMMC_USER` offsets (`scatter_physical + 0xB80000`) before writing anything, and never touches Preloader, LK, NVRAM, calibration, or FAT storage.

**First-time install** (replaces stock Android / Rockbox with Y2Linux + `y2-dlp`):
```bash
DYLD_LIBRARY_PATH="/Applications/Innioasis Updater.app/Contents/MacOS" \
PYTHONPATH="/Applications/Innioasis Updater.app/Contents/Resources/app/vendor/mtkclient" \
"/Applications/Innioasis Updater.app/Contents/Resources/python/bin/python3.11" \
  Y2Linux/scripts/flash-mtk-macos.py --pkg ./y2-dlp-first-install
```

**Rootfs-only update** (~1.5 min — updates `Y2ROOT.img` only, preserving Wi-Fi credentials, Bluetooth firmware, and `/data`):
```bash
DYLD_LIBRARY_PATH="/Applications/Innioasis Updater.app/Contents/MacOS" \
PYTHONPATH="/Applications/Innioasis Updater.app/Contents/Resources/app/vendor/mtkclient" \
"/Applications/Innioasis Updater.app/Contents/Resources/python/bin/python3.11" \
  Y2Linux/scripts/flash-mtk-macos.py --pkg ./y2-dlp-first-install --rootfs-only
```

**Device sequence (macOS):**
1. Start the flasher **only after** the Y2 is unplugged (if it attaches to a Y2 left in
   download-agent mode, USB `0e8d:2001`, it hangs on a USB read).
2. Power the Y2 off (hold Power ~10–15 s), then plug it in **without pressing buttons**:
   the flasher catches the preloader (`0e8d:2000`), verifies the `ANDROID!` headers, writes.
3. After `FLASH COMPLETE!` the Y2 waits in preloader: **unplug, press Power**, and plug it
   back in once Reborn is up.

A few `Preloader - Status: Handshake failed, retrying...` lines while the Y2 is plugged in
are normal; the flasher connects on a later try (rootfs-only write: ~1.5 min). The trailing
`DeviceClass - [Errno 2] Entity not found` after `FLASH COMPLETE!` is the USB link dropping
on reboot. After replugging, USB SSH (`10.42.0.1`) can take ~15 s to answer.

Never pipe the flasher through `grep`/`head`: if the pipe closes, the flasher dies mid-session
and leaves the Y2 in download-agent mode (recover: unplug, hold Power, re-run the flasher).
Redirect to a file instead (`> flash.log 2>&1`).

### Windows / Linux (SP Flash Tool v5.2032)
Use **Download Only** mode with `y2-dlp-first-install/MT6582_Android_scatter.txt` (`BOOTIMG`, `RECOVERY`, `ANDROID`/`Y2ROOT.img`, `USRDATA`/`Y2DATA.img`).

### Activating Wi-Fi & Bluetooth (First Install Only)
1. Boot Y2Linux once, then hold **Power → Restart** so Internal Storage expands to its full 5.4 GB.
2. Connect the Y2 over USB (MTP) and copy the stock **Innioasis Y2 v3.2.0 FM `system.img`** into the player's `Firmware/` folder.
3. Reborn automatically verifies the 5 MediaTek radio files, deletes the copy, and enables Wi-Fi and Bluetooth.

## Fast Runtime Updates Over SSH (No Image Rebuild)

For `y2-dlp` Python daemon or LAN Web UI edits (~15 s, no rebuild, no flash). SSH listens
**only on USB** (`10.42.0.1`) and only once a public key is provisioned.

**One-time Mac setup.** The Y2 appears as a USB Ethernet adapter named "Y2" but serves no
DHCP; give the Mac a static address on it:
```bash
networksetup -setmanual "Y2" 10.42.0.2 255.255.255.0
```

**One-time key setup.** Copy your public key to the microSD card (exFAT or FAT32) as
`y2-dlp/authorized_keys`:
```bash
cp ~/.ssh/id_rsa.pub /Volumes/<SD>/y2-dlp/authorized_keys
```
The y2-dlp daemon checks every 5 s, appends it to `/data/ssh/authorized_keys.d/authorized_keys`
and deletes it from the card (works whenever the card mounts, not only at boot).

**Deploy:**
```bash
cd Y2Linux
./scripts/install-runtime-ssh.sh root@10.42.0.1
```
This pushes `y2_dlp/` to `/data/y2-dlp`, installs the latest yt-dlp zipapp to
`/data/y2-dlp/yt-dlp` (writable, so `yt-dlp -U` from the UI works) and the pure-Python
`mutagen` (cover-art embedding) to `/data/y2-dlp/pylib`, then restarts the daemon and waits
for its IPC socket. `S85y2-dlp` prefers `/data/y2-dlp/y2-dlp-daemon`, and the wrappers load
their own `y2_dlp/` first, so pushed code survives reboots and is never shadowed by the
image's `/usr/lib/y2-dlp`.

### On-device notes
- microSD mounts at **`/media/sd`**: downloads go to `/media/sd/Music/y2-dlp/<artist>/`,
  state (`archive.txt`, `queue.txt`, `config.json`) to `/media/sd/y2-dlp/`. Downloads are
  refused when no card is mounted.
- **The card is read-only between writes.** Y2Linux mounts a healthy FAT/exFAT card `ro`
  ("protected", `read_only` in `/run/y2/media-mount.json`) and remounts it `rw` only while a
  named holder keeps a write window open (`y2-platform media write --holder <h> --seconds N`,
  ≤ 600 s, recorded in `/run/y2/sd-write.json`; a 3 s reconcile tick makes it `ro` again).
  y2-dlp holds its own `y2-dlp` window for each download (180 s, renewed every 60 s) and
  short ones for `config.json`, `queue.txt` and the key drop. A card with filesystem
  errors (e.g. after a forced power-off) stays `ro` until **Repair**.
- **USB hides a missing window:** while USB is attached the platform's `usb` holder keeps
  the card writable, so SD writes that work during SSH testing can still fail unplugged.
  Test card writes again over Wi-Fi with USB unplugged (`curl http://<y2-ip>:8080/api/status`).
- y2-dlp checks that the card is *writable* before yt-dlp starts, so a read-only card fails
  at once ("microSD is read-only - check/repair the card") instead of after ~2 min of
  Preparing.
- Reborn logs to `/data/reborn/logs/reborn-current.jsonl` (playback, power, scanner,
  Bluetooth events; button presses are not logged); platform events to `/data/logs/system.log`.
- `--js-runtimes quickjs:/usr/bin/qjs` is passed only when the yt-dlp binary supports it
  (probed once via `--help`). Solving YouTube's challenge in QuickJS takes **~2 min** on the
  MT6582, during which progress stays at 0%; the whole short-track download takes ~2.5–5 min.
- Status shows yt-dlp's real phases, parsed from its output (`runner.parse_progress_line`):
  `starting` → `extracting` → `solving` (shown as **Preparing…** with elapsed time and a
  "can take about 2 min" hint) → `downloading` (real %) → `converting` (only on a real
  re-encode) → `finishing` (container fixup, metadata, cover art). Items carry `phase`,
  `detail` and `phase_elapsed` in status/IPC.
- Downloads request the target codec natively (`bestaudio[ext=m4a]/bestaudio` for M4A,
  `bestaudio[acodec=opus]/bestaudio` for Opus), so `-x` only remuxes. Measured on the Y2
  for a 2-min track: post-processing 30 s → ~2 s (opus→AAC re-encode skipped). MP3 still
  re-encodes; yt-dlp doesn't stream ffmpeg progress, so that shows an animated
  "Converting audio…" with elapsed time instead of a percentage.
- yt-dlp post-processing needs these ffmpeg components (enabled in the defconfig, checked by
  `verify-ffmpeg.py`): `ffmetadata`, `image2`, `image_png_pipe`, `image_webp_pipe` demuxers,
  `image2` muxer, `scale` filter. Cover art is embedded with mutagen because the `ipod` (m4a)
  muxer rejects png/jpeg cover streams. Without `scale`, y2-dlp skips `--embed-thumbnail`.
- Searches are flat (`ytsearch10: --flat-playlist`) and pass no `--js-runtimes`: they never
  run YouTube's player JS, and the flag's one-time `yt-dlp --help` probe made a cold first
  search ~30 s slower. Measured (0.2.1): cold first search ~21 s; a short track ~2.5 min
  end to end over USB, ~3.7 min over Wi-Fi with USB unplugged.
- **Sleep and downloads.** On battery with the screen dark, Reborn asks for deep suspend
  after 60 s (and powers Wi-Fi down after 5 min), and the kernel parks CPU cores unless a
  workload lease is held. y2-dlp holds a `NetworkTransfer` lease (shared
  `/run/y2/activity.lock` + `/dev/y2-workload`, renewed every second) for each download,
  search and update, so the player stays awake and online until the queue is done
  (`cat /sys/module/workload/parameters/leases`, `grep FLOCK /proc/locks`). Before 0.2.2
  the Y2 suspended mid-download: the web UI went silent until a button press. Measured on
  0.2.2 over Wi-Fi with USB unplugged and the screen dark: `/api/status` answered every
  3-s poll in 13–51 ms through the challenge solve, and a 5-min song finished in ~2.4 min
  (0.2.1: ~3.7 min, part of it asleep). Suspends
  show as `PM: suspend entry (deep)` in `/data/logs/system.log` (logged at resume).
- **Tags.** YouTube Music tracks keep their real artist/track/album. An ordinary upload
  titled "Artist - Song" is split at the first dash (– and — too) into artist and track,
  with noise like "(Official Music Video)", "[HD]" or " - Official Audio" dropped; a
  "Full Album"/"Full EP"/"Full CD" upload also gets that name as album. Any other upload has
  the video title as both artist and track and no album. The rules are in
  `y2_dlp/metadata.py`, run by the yt-dlp plugin `yt_dlp_plugins/postprocessor/y2meta.py`
  (`--plugin-dirs`, yt-dlp ≥ 2025.02). Files are named after the video title and go to
  `Music/y2-dlp/<artist, or channel>/`.
- **iTunes lookup (0.2.4).** Ordinary uploads are also searched on Apple's iTunes Search
  API (free, no key). Only a confident match is used: length within 5 s (within 20% of the
  album take for official music videos, which add intros or are edits; live albums excluded
  then), the same song name
  (version notes like "(Remastered)" ignored, "(Live)"/"(Remix)" not) and an agreeing artist
  (from the title, or the channel for titles without " - "). A match adds the real artist,
  album, year, genre, track/disc number and the square album cover; anything else keeps the
  title rules' tags. A full-album upload ("Artist - Album (Full Album)", 0.2.5) is looked up
  as an album: same artist exactly, same album name (edition notes ignored), original album
  first; it gets the album's year, genre and square cover and stays one file. Rules in
  `y2_dlp/lookup.py`, cache in `/data/y2-dlp/itunes-cache.json`.
  On by default; turn it off in the web UI, with `y2-dlp online-tags off`, or with
  `"online_tags": false` in `config.json` (a lookup sends the video title to Apple).
  Measured on the Y2 (0.2.4): an uncached lookup adds ~1.2 s to a download (search 0.44 s,
  600x600 cover 0.80 s); a download takes ~2.2–2.5 min end to end, almost all of it
  YouTube's challenge solve. "Rick Astley - Never Gonna Give You Up (Official Video)" matched
  (*Whenever You Need Somebody*, 1987, Pop, 1/10, square cover). In 0.2.4 official videos
  with an intro or a video edit didn't match ("Take On Me" 244 s vs 228.5 s on the album,
  "Africa" 271 s vs 295 s); 0.2.5's wider window for official videos matches them. An
  unplugged download over Wi-Fi was written and tagged normally.
  Measured on the Y2 (0.2.5, rootfs-only flash): "Nirvana - Lithium (Official Music Video)"
  matched *Nevermind* (1991, Rock, 5/13, 600x600 cover), not the 2002 best-of *Nirvana*;
  2:27 end to end. "Nirvana - In Bloom (Official Music Video)",
  queued over Wi-Fi and finished with USB unplugged, took 2:14 (challenge solve ~105 s,
  download and tagging ~7 s) and was written and tagged normally.
- **Fixing older downloads:** `y2-dlp retag` lists how files downloaded before 0.2.3 would
  be re-tagged by these rules (channel or video title as artist); `y2-dlp retag --apply`
  writes the tags (files are not moved or renamed; YouTube Music and hand-edited files are
  left alone). Then run **Scan for Music** in Reborn: its automatic scan can miss tag-only
  edits. `y2-dlp retag --online [--apply]` also looks these files up on iTunes (album, year,
  genre, track number, square cover); new searches are ~3 s apart, so ~25 min for 500 songs
  the first time; cached ones are instant. Measured on the Y2 (0.2.4) over a 23-file card:
  dry run 56 s (2 iTunes matches, 3 full-album uploads retagged by title, 17 with no match),
  `--apply` 9 s from the cache. With 0.2.5 a second run matched 12 more (6 official videos,
  6 full-album uploads): dry run 18 s, `--apply` 19 s.
- Useful on-device checks: `ffmpeg -hide_banner -filters | grep scale`,
  `/data/y2-dlp/y2-dlp --version`, `/data/y2-dlp/y2-dlp status`,
  `curl -s http://127.0.0.1:8080/api/status`, `y2-platform media status --json`,
  `cat /run/y2/sd-write.json`.

## Versioning

y2-dlp has its own version in `Y2Linux/y2-dlp/y2_dlp/__init__.py` (`y2-dlp --version`,
`version` in `/api/status`; the Buildroot package reads it) with history in
[`Y2Linux/y2-dlp/CHANGELOG.md`](Y2Linux/y2-dlp/CHANGELOG.md). Bump both together. The
`1.0.0-beta.9.3.70` in `Y2Reborn/Cargo.toml`, `tools/production/release.json` and the kernel
localversion is the upstream Y2Linux base release; it feeds the OTA update check and release
tests, so leave it alone.

## Incremental Image Builds (CI)

The workflow caches the whole Buildroot output tree (`Y2Linux/out/y2-build/buildroot`,
~1.9 GB, keyed on `inputs.lock.json`). Before building, `tools/production/build.py`:
- always dircleans the small local packages (incl. `y2-dlp`) so repo edits are picked up;
- diffs `.config` against the last successful build (`.y2-last-config`) and dircleans only
  the packages whose `BR2_PACKAGE_*` options changed, plus everything that depends on them.
  A change outside package symbols (toolchain, system) starts a clean tree.

Typical times: changing one package's options (e.g. ffmpeg components) ≈ 6–7 min build step
(~15 min run); a cold tree ≈ 19–30 min. A tree restored from a different `inputs.lock.json`
is discarded. Older cache entries are pruned automatically (10 GB GitHub limit).

## Running Tests Locally

```bash
# Python daemon, progress parser, search JSON, IPC, queue.txt watcher, LAN web app (library, import, tags, remote)
python3 -m unittest discover -s Y2Linux/y2-dlp/tests -v

# Y2Reborn Rust core tests
cd Y2Reborn && cargo test -p reborn-core && cargo clippy -p reborn-core --all-targets -- -D warnings
```

Only `reborn-core` builds on macOS: `reborn-ui`/`reborn-graphics` need Linux DRM/GBM/EGL and
`y2-platform` is Linux-only. CI's "Rust workspace check" step type-checks everything and runs
the targeted `reborn-ui` (y2-dlp Play/Pause) and `y2-platform` (SD write holders, CLI
contract/help) tests.
