# y2-dlp

On-device `yt-dlp` audio downloader with a native click-wheel UI and LAN Phone Drop web companion for the **Innioasis Y2** running **Y2Linux** and **Y2Reborn**.

## Features

- **Audio-Only Downloads on microSD:** Runs `/usr/bin/yt-dlp` + `/usr/bin/ffmpeg` + `/usr/bin/ffprobe` (`-f bestaudio -x --audio-format m4a --embed-metadata --embed-thumbnail --no-playlist`) with duplicate prevention (`/media/sd/y2-dlp/archive.txt`). Refuses to write media outside `/media/sd` so internal eMMC stays safe.
- **Native Click-Wheel UI (`Y2Reborn`):** Adds a **y2-dlp** entry to the Home menu with 4 screens:
  1. **Downloads / Queue** — Active track progress bar, percentage, speed, and ETA; Center on failed = Retry, Hold Select = Cancel, **Pause/Resume Queue** row. Play/Pause always controls music, as on every screen.
  2. **Search YouTube** — Click-wheel keyboard → top 10 results (title, duration, channel) → Center to enqueue. A search takes ~20 s on the MT6582; Reborn waits up to 75 s and shows "Search timed out, try again" past that.
  3. **Phone Drop (Wi-Fi)** — Displays the Y2's LAN IP (`http://<ip>:8080`), a scannable QR code, and a **Scan `queue.txt`** action.
  4. **Settings** — Output format (`m4a` / `opus` / `mp3`), microSD output directory, and **Update `yt-dlp`** (`yt-dlp -U`).
- **Zero-Dependency LAN Companion Web UI (port `8080`):** Open `http://<y2-ip>:8080` from any phone or laptop on the same Wi-Fi to paste URLs, search YouTube, or monitor the download queue.
- **File-Based Queue Fallback:** Drop one URL per line into `/media/sd/y2-dlp/queue.txt` and `y2-dlp-daemon` automatically enqueues them.
- **Wi-Fi & Bluetooth Intact:** Preserves Y2Linux's native Wi-Fi (`wpa_supplicant`, `y2-connectivity`) and Bluetooth (`bluez5-utils`, `bluez-alsa` strictly on SBC/AAC/LDAC with `--disable-mp3lame`, `dbus`). `S85y2-dlp` starts after connectivity and never touches radios or audio devices.

## Repository Layout

```text
.
├── .github/workflows/build-y2-dlp.yml          # x86_64 Linux CI build -> y2-dlp-first-install artifact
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
gh release download y2-dlp-v0.2.1 --repo fp101fs/y2-dlp -D ./release
(cd ./release && shasum -a 256 -c SHA256SUMS && unzip -q y2-dlp-0.2.1-first-install.zip)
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
- While yt-dlp solves the challenge, the LAN web UI (`/api/status`) can stop answering for
  a minute or more (seen once, ~80 s, over Wi-Fi); it recovers on its own and the download
  is unaffected. Not yet investigated (CPU saturation or Wi-Fi power saving).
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
# Python daemon, progress parser, search JSON, IPC, queue.txt watcher, LAN Web UI
python3 -m unittest discover -s Y2Linux/y2-dlp/tests -v

# Y2Reborn Rust core tests
cd Y2Reborn && cargo test -p reborn-core && cargo clippy -p reborn-core --all-targets -- -D warnings
```

Only `reborn-core` builds on macOS: `reborn-ui`/`reborn-graphics` need Linux DRM/GBM/EGL and
`y2-platform` is Linux-only. CI's "Rust workspace check" step type-checks everything and runs
the targeted `reborn-ui` (y2-dlp Play/Pause) and `y2-platform` (SD write holders, CLI
contract/help) tests.
