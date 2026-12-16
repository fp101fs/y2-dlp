#!/usr/bin/env bash
# Fast runtime installer for y2-dlp over SSH (no Y2ROOT.img rebuild required).
#
# Deploys y2-dlp to /data/y2-dlp (writable Y2DATA partition) and initializes
# /mnt/sdcard/y2-dlp and /mnt/sdcard/Music/y2-dlp so media is NEVER written to
# internal eMMC. Also fetches the platform-independent yt-dlp zipapp if missing.
#
# Usage:
#   ./scripts/install-runtime-ssh.sh root@<y2-ip>
#   Y2_PORT=8080 ./scripts/install-runtime-ssh.sh root@192.168.1.42

set -euo pipefail

if [ "$#" -lt 1 ]; then
    echo "Usage: $0 <user@host> [ssh-extra-args...]" >&2
    exit 2
fi

TARGET="$1"
shift
SSH_OPTS=("$@")
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC_DIR="$REPO_ROOT/y2-dlp"
REMOTE_APP="/data/y2-dlp"
YT_DLP_URL="${YT_DLP_URL:-https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp}"
Y2_PORT="${Y2_PORT:-8080}"

if [ ! -d "$SRC_DIR/y2_dlp" ]; then
    echo "ERROR: $SRC_DIR/y2_dlp not found" >&2
    exit 1
fi

echo "[1/5] Preparing remote directories on $TARGET..."
ssh "${SSH_OPTS[@]}" "$TARGET" "
    set -e
    mkdir -p '$REMOTE_APP/y2_dlp' /run/y2-dlp
    if [ -d /mnt/sdcard ]; then
        mkdir -p /mnt/sdcard/y2-dlp /mnt/sdcard/Music/y2-dlp
    else
        echo 'WARNING: /mnt/sdcard not mounted; mount microSD before downloading.' >&2
    fi
"

echo "[2/5] Copying y2-dlp daemon and CLI to $REMOTE_APP..."
tar -C "$SRC_DIR" -cf - y2_dlp y2-dlp-daemon y2-dlp \
    | ssh "${SSH_OPTS[@]}" "$TARGET" "tar -C '$REMOTE_APP' -xf - && chmod +x '$REMOTE_APP/y2-dlp-daemon' '$REMOTE_APP/y2-dlp'"

echo "[3/5] Ensuring yt-dlp zipapp is installed..."
ssh "${SSH_OPTS[@]}" "$TARGET" "
    set -e
    if [ -x /usr/bin/yt-dlp ]; then
        echo 'Using image-installed /usr/bin/yt-dlp'
    elif [ -x '$REMOTE_APP/yt-dlp' ]; then
        echo 'Using existing $REMOTE_APP/yt-dlp'
    else
        echo 'Downloading yt-dlp zipapp to $REMOTE_APP/yt-dlp...'
        curl -fsSL '$YT_DLP_URL' -o '$REMOTE_APP/yt-dlp'
        chmod +x '$REMOTE_APP/yt-dlp'
    fi
"

echo "[4/5] Checking target runtime prerequisites (python3, ffmpeg, Wi-Fi/BT intact)..."
ssh "${SSH_OPTS[@]}" "$TARGET" "
    command -v python3 >/dev/null 2>&1 || {
        echo 'ERROR: python3 not found on target. Rebuild Y2ROOT.img with BR2_PACKAGE_PYTHON3=y.' >&2
        exit 1
    }
    command -v ffmpeg >/dev/null 2>&1 || echo 'WARNING: /usr/bin/ffmpeg not found; audio conversion requires ffmpeg.' >&2
"

echo "[5/5] Starting y2-dlp-daemon on $TARGET (port $Y2_PORT)..."
ssh "${SSH_OPTS[@]}" "$TARGET" "
    set -e
    PIDFILE=/run/y2-dlp/daemon.pid
    start-stop-daemon -K -p \"\$PIDFILE\" 2>/dev/null || true
    rm -f /run/y2-dlp/control.sock
    YT_BIN=/usr/bin/yt-dlp
    [ -x \"\$YT_BIN\" ] || YT_BIN='$REMOTE_APP/yt-dlp'
    Y2_DLP_BIN=\"\$YT_BIN\" Y2_DLP_PORT='$Y2_PORT' \
        start-stop-daemon -S -b -m -p \"\$PIDFILE\" -x '$REMOTE_APP/y2-dlp-daemon'
    sleep 1
    '$REMOTE_APP/y2-dlp' status
"

echo "Done! LAN companion UI: http://<y2-ip>:$Y2_PORT"
