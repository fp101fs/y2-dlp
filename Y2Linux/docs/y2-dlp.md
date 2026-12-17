# y2-dlp: On-Device `yt-dlp` Audio Downloader for Innioasis Y2

`y2-dlp` adds on-device YouTube audio downloading to **Y2Linux** and **Y2Reborn**, designed around the Innioasis Y2's hardware constraints (MT6582 32-bit ARMv7, 1 GB RAM, 8 GB eMMC + microSD at `/media/sd`).

## Key Design & Safety Guarantees

- **microSD-only media storage:** All audio outputs are enforced to live under `/media/sd` (default `/media/sd/Music/y2-dlp/%(artist,uploader)s/%(title)s.%(ext)s`), with duplicate prevention via `/media/sd/y2-dlp/archive.txt`. Internal eMMC is never used for media downloads.
- **Wi-Fi & Bluetooth preserved:** `y2_production_defconfig` keeps the full native connectivity stack (`wpa_supplicant`, `iw`, `wireless-regdb`, `y2-connectivity`, `bluez5-utils`, `bluez-alsa`, `dbus`, `alsa-plugins`) untouched. `S85y2-dlp` starts after `S41y2-connectivity` and before `S90reborn`, never opens ALSA/BlueZ audio devices, and handles offline / Wi-Fi-disconnected states cleanly without hanging the UI.
- **Zero heavy Python dependencies:** `y2-dlp-daemon` uses Python 3 stdlib only, paired with the standalone `/usr/bin/yt-dlp` zipapp, `/usr/bin/ffmpeg` + `/usr/bin/ffprobe`, and QuickJS (`qjs`) for YouTube signature challenges.

## Components

1. **Buildroot packages & defconfig (`Y2Linux/buildroot/`)**
   - `buildroot/package/yt-dlp/` — installs the platform-independent `yt-dlp` zipapp to `/usr/bin/yt-dlp`.
   - `buildroot/package/y2-dlp/` — installs `/usr/lib/y2-dlp/`, `/usr/bin/y2-dlp-daemon`, `/usr/bin/y2-dlp`, and `/etc/init.d/S85y2-dlp`.
   - `buildroot/configs/y2_production_defconfig` — enables `BR2_PACKAGE_PYTHON3` (+ SSL, Zlib, SQLite), `BR2_PACKAGE_CA_CERTIFICATES`, `BR2_PACKAGE_QUICKJS`, `BR2_PACKAGE_LAME`, `BR2_PACKAGE_FFMPEG_FFMPEG` / `FFPROBE` (with `aac`, `opus`, `libmp3lame` encoders and `ipod`/`mp4`/`ogg`/`opus`/`mp3` muxers), `BR2_PACKAGE_YT_DLP`, and `BR2_PACKAGE_Y2_DLP`.
2. **Background Daemon & LAN Companion (`Y2Linux/y2-dlp/`)**
   - Unix domain socket IPC at `/run/y2-dlp/control.sock` + atomic status snapshot at `/run/y2-dlp/status.json`.
   - Automatic file-based queue watcher on `/media/sd/y2-dlp/queue.txt` (one URL per line).
   - Zero-dependency LAN companion web UI on port `8080` (`http://<y2-ip>:8080`).
3. **Y2Reborn Click-Wheel UI (`../Y2Reborn/`)**
   - Main menu entry **y2-dlp** with 4 screens:
     1. **Downloads / Queue** (live progress bar + speed/ETA, Center on failed = Retry, Hold Select = Cancel, Pause/Resume Queue row; Play/Pause always controls music)
     2. **Search YouTube** (click-wheel keyboard → top 10 results with title/duration/channel → Center to enqueue)
     3. **Phone Drop (Wi-Fi)** (current Wi-Fi IP + `http://<ip>:8080` + QR code + "Scan `queue.txt`" button)
     4. **Settings** (format `m4a` / `opus` / `mp3`, output directory, and **Update `yt-dlp`**)

## Full Buildroot Image Rebuild (x86_64 Linux)

Run on an x86_64 Linux build host from the `Y2Linux/` repository root:

```bash
python3 tools/production/build.py --output out/y2-build
```

## Fast Runtime Testing Over SSH (No `Y2ROOT.img` Rebuild)

If your Y2 already has Python 3 and FFmpeg installed, deploy and restart `y2-dlp` directly onto `/data/y2-dlp` over SSH:

```bash
./scripts/install-runtime-ssh.sh root@<y2-wifi-ip>
```

### SSH Smoke-Test Steps

```bash
# 1. Verify daemon status & Wi-Fi IP detection
ssh root@<y2-wifi-ip> '/usr/bin/y2-dlp status || /data/y2-dlp/y2-dlp status'

# 2. Verify Wi-Fi and Bluetooth services remain healthy
ssh root@<y2-wifi-ip> 'pidof wpa_supplicant bluetoothd bluealsa || true'

# 3. Run a lightweight metadata search (no media download)
ssh root@<y2-wifi-ip> '/usr/bin/y2-dlp search "lofi hip hop"'

# 4. Test file-based queue.txt ingestion
ssh root@<y2-wifi-ip> 'echo "https://www.youtube.com/watch?v=jNQXAC9IVRw" >> /media/sd/y2-dlp/queue.txt && /usr/bin/y2-dlp scan'

# 5. Open the LAN Phone Drop UI from your phone or laptop on the same Wi-Fi:
#    http://<y2-wifi-ip>:8080
```
