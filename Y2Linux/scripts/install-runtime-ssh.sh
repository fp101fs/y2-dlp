#!/usr/bin/env bash
# Fast runtime installer for y2-dlp over SSH (no Y2ROOT.img rebuild required).
#
# Deploys y2-dlp to /data/y2-dlp (writable Y2DATA partition) and initializes
# /media/sd/y2-dlp and /media/sd/Music/y2-dlp so media is NEVER written to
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
ssh ${SSH_OPTS[@]+"${SSH_OPTS[@]}"} "$TARGET" "
    set -e
    mkdir -p '$REMOTE_APP/y2_dlp' /run/y2-dlp
    if [ -d /media/sd ]; then
        mkdir -p /media/sd/y2-dlp /media/sd/Music/y2-dlp
    else
        echo 'WARNING: /media/sd not mounted; mount microSD before downloading.' >&2
    fi
"

echo "[2/5] Copying y2-dlp daemon and CLI to $REMOTE_APP..."
tar -C "$SRC_DIR" --exclude __pycache__ -cf - y2_dlp yt_dlp_plugins y2-dlp-daemon y2-dlp \
    | ssh ${SSH_OPTS[@]+"${SSH_OPTS[@]}"} "$TARGET" "tar -C '$REMOTE_APP' -xf - && chmod +x '$REMOTE_APP/y2-dlp-daemon' '$REMOTE_APP/y2-dlp'"

echo "[3/5] Ensuring an up-to-date yt-dlp zipapp in $REMOTE_APP (writable, wins over /usr/bin)..."
# Download on the Mac (the Y2 may lack CA certs/curl) and stream it over SSH.
YT_CACHE="${TMPDIR:-/tmp}/y2-dlp-yt-dlp"
if [ ! -s "$YT_CACHE" ] || [ -n "${YT_DLP_REFRESH:-}" ]; then
    curl -fsSL "$YT_DLP_URL" -o "$YT_CACHE.part" && mv "$YT_CACHE.part" "$YT_CACHE"
fi
LOCAL_VER=$(python3 "$YT_CACHE" --version 2>/dev/null || echo unknown)
REMOTE_VER=$(ssh ${SSH_OPTS[@]+"${SSH_OPTS[@]}"} "$TARGET" "[ -x '$REMOTE_APP/yt-dlp' ] && '$REMOTE_APP/yt-dlp' --version 2>/dev/null || echo none")
if [ "$LOCAL_VER" != "$REMOTE_VER" ]; then
    echo "Installing yt-dlp $LOCAL_VER (device had: $REMOTE_VER)"
    ssh ${SSH_OPTS[@]+"${SSH_OPTS[@]}"} "$TARGET" "cat > '$REMOTE_APP/yt-dlp.new' && chmod 755 '$REMOTE_APP/yt-dlp.new' && mv '$REMOTE_APP/yt-dlp.new' '$REMOTE_APP/yt-dlp'" < "$YT_CACHE"
else
    echo "yt-dlp $REMOTE_VER already current"
fi

# mutagen (pure Python): yt-dlp embeds m4a cover art with it instead of ffmpeg.
PYLIB_CACHE="${TMPDIR:-/tmp}/y2-dlp-pylib"
if [ ! -d "$PYLIB_CACHE/mutagen" ]; then
    rm -rf "$PYLIB_CACHE" && mkdir -p "$PYLIB_CACHE/wheels"
    python3 -m pip download --quiet --no-deps --only-binary :all: --dest "$PYLIB_CACHE/wheels" mutagen
    python3 -m zipfile -e "$PYLIB_CACHE"/wheels/mutagen-*.whl "$PYLIB_CACHE"
fi
tar -C "$PYLIB_CACHE" -cf - mutagen \
    | ssh ${SSH_OPTS[@]+"${SSH_OPTS[@]}"} "$TARGET" "rm -rf '$REMOTE_APP/pylib' && mkdir -p '$REMOTE_APP/pylib' && tar -C '$REMOTE_APP/pylib' -xf -"
echo "Installed mutagen to $REMOTE_APP/pylib"

echo "[4/5] Checking target runtime prerequisites (python3, ffmpeg, Wi-Fi/BT intact)..."
ssh ${SSH_OPTS[@]+"${SSH_OPTS[@]}"} "$TARGET" "
    command -v python3 >/dev/null 2>&1 || {
        echo 'ERROR: python3 not found on target. Rebuild Y2ROOT.img with BR2_PACKAGE_PYTHON3=y.' >&2
        exit 1
    }
    command -v ffmpeg >/dev/null 2>&1 || echo 'WARNING: /usr/bin/ffmpeg not found; audio conversion requires ffmpeg.' >&2
"

echo "[5/5] Starting y2-dlp-daemon on $TARGET (port $Y2_PORT)..."
ssh ${SSH_OPTS[@]+"${SSH_OPTS[@]}"} "$TARGET" "
    set -e
    PIDFILE=/run/y2-dlp/daemon.pid
    OLD=\$(cat \"\$PIDFILE\" 2>/dev/null || true)
    start-stop-daemon -K -p \"\$PIDFILE\" 2>/dev/null || true
    # Wait for the old daemon to exit so it cannot remove the new socket.
    for i in \$(seq 1 20); do [ -n \"\$OLD\" ] && kill -0 \"\$OLD\" 2>/dev/null || break; sleep 0.5; done
    rm -f /run/y2-dlp/control.sock
    Y2_DLP_BIN='$REMOTE_APP/yt-dlp' Y2_DLP_PORT='$Y2_PORT' \
        start-stop-daemon -S -b -m -p \"\$PIDFILE\" -x '$REMOTE_APP/y2-dlp-daemon'
    # Python start-up on the MT6582 takes a few seconds.
    for i in \$(seq 1 30); do [ -S /run/y2-dlp/control.sock ] && break; sleep 0.5; done
    '$REMOTE_APP/y2-dlp' status
"

echo "Done! LAN companion UI: http://<y2-ip>:$Y2_PORT"
