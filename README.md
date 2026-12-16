# y2-dlp

On-device `yt-dlp` audio downloader with a native click-wheel UI and LAN Phone Drop web companion for the **Innioasis Y2** running **Y2Linux** and **Y2Reborn**.

## Highlights

- **Audio-Only Downloads on microSD:** Runs `/usr/bin/yt-dlp` + `/usr/bin/ffmpeg` (`-f bestaudio -x --audio-format m4a --embed-metadata --embed-thumbnail --no-playlist`) with duplicate prevention (`/mnt/sdcard/y2-dlp/archive.txt`). Strictly refuses to write media outside `/mnt/sdcard` so the 8 GB internal eMMC stays safe.
- **Native Click-Wheel UI (`Y2Reborn`):** Adds a **y2-dlp** entry to the Y2Reborn Home menu with 4 screens:
  1. **Downloads / Queue** — Live progress bar, percentage, speed, and ETA; Center on failed = Retry, Hold Select = Cancel, Play/Pause = Pause/Resume queue.
  2. **Search YouTube** — Native click-wheel keyboard → top 10 results (title, duration, channel) → Center to enqueue.
  3. **Phone Drop (Wi-Fi)** — Displays the Y2's LAN IP (`http://<ip>:8080`), a scannable QR code, and a **Scan `queue.txt`** action.
  4. **Settings** — Output format (`m4a` / `opus` / `mp3`), microSD output folder, and **Update `yt-dlp`** (`yt-dlp -U`).
- **Zero-Dependency LAN Companion Web UI (port `8080`):** Open `http://<y2-ip>:8080` from any phone or laptop on the same Wi-Fi to paste YouTube URLs, search, or monitor the download queue.
- **File-Based Queue Fallback:** Drop one URL per line into `/mnt/sdcard/y2-dlp/queue.txt` and `y2-dlp-daemon` automatically enqueues them.
- **Wi-Fi & Bluetooth Intact:** Preserves Y2Linux's full native Wi-Fi (`wpa_supplicant`, `y2-connectivity`) and Bluetooth (`bluez5-utils`, `bluez-alsa`, `dbus`) stack. `S85y2-dlp` starts after connectivity, never grabs audio devices, and handles offline states gracefully.

## Repository Layout

```text
.
├── Y2Linux/
│   ├── buildroot/
│   │   ├── Config.in
│   │   ├── configs/y2_production_defconfig   # Python 3, QuickJS, FFmpeg CLI/encoders, yt-dlp, y2-dlp
│   │   └── package/
│   │       ├── yt-dlp/                       # Platform-independent yt-dlp zipapp (/usr/bin/yt-dlp)
│   │       └── y2-dlp/                       # Daemon, CLI, and /etc/init.d/S85y2-dlp
│   ├── y2-dlp/                               # Python 3 stdlib daemon, Unix IPC, LAN Web UI, tests
│   ├── scripts/install-runtime-ssh.sh        # Fast SSH deployment to /data/y2-dlp (no image rebuild)
│   └── docs/y2-dlp.md                        # Detailed build & smoke-test guide
└── Y2Reborn/
    ├── crates/reborn-core/src/y2_dlp.rs      # Typed IPC contract & helpers
    ├── crates/reborn-ui/src/y2_dlp_ui.rs     # UI state, pages, click-wheel actions
    ├── crates/reborn-ui/src/views_y2_dlp.rs  # Native 480×360 views + QR Phone Drop screen
    └── app/reborn/src/y2_dlp.rs              # Non-blocking Unix socket IPC worker
```

## Building a Full Y2Linux Image (x86_64 Linux)

From `Y2Linux/` on an x86_64 Linux build host:

```bash
cd Y2Linux
python3 tools/production/build.py --output out/y2-build
```

## Fast Runtime Install Over SSH (No `Y2ROOT.img` Rebuild)

If your Y2 already has Python 3 and FFmpeg on target:

```bash
cd Y2Linux
./scripts/install-runtime-ssh.sh root@<y2-wifi-ip>
```

## Running Tests Locally

### Python Daemon & LAN UI Tests
```bash
python3 -m unittest discover -s Y2Linux/y2-dlp/tests -v
```

### Y2Reborn Rust Core Tests
```bash
cd Y2Reborn
cargo test -p reborn-core
cargo clippy -p reborn-core --all-targets -- -D warnings
```
*(Run `cargo test --workspace` on Linux where `libdrm` and Linux `stat.st_mtim` headers are available.)*

## SSH Smoke Tests on Device

```bash
# Check daemon status & detected Wi-Fi IP
ssh root@<y2-wifi-ip> '/usr/bin/y2-dlp status || /data/y2-dlp/y2-dlp status'

# Confirm Wi-Fi and Bluetooth daemons are running
ssh root@<y2-wifi-ip> 'pidof wpa_supplicant bluetoothd bluealsa || true'

# Lightweight YouTube metadata search
ssh root@<y2-wifi-ip> '/usr/bin/y2-dlp search "lofi hip hop"'

# Test queue.txt ingestion
ssh root@<y2-wifi-ip> 'echo "https://www.youtube.com/watch?v=jNQXAC9IVRw" >> /mnt/sdcard/y2-dlp/queue.txt && /usr/bin/y2-dlp scan'
```
