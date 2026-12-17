#!/bin/bash
# flash-y2.sh: guided y2-dlp flasher for the Innioasis Y2 (macOS).
#
#   bash flash-y2.sh                  # asks: update or first install
#   bash flash-y2.sh --update         # Y2 already runs y2-dlp: system only, keeps your data
#   bash flash-y2.sh --first-install  # Y2 runs stock firmware or Rockbox: full flash
#   bash flash-y2.sh --version 0.2.6  # a given release instead of the latest
#
# Downloads the release with the GitHub CLI, checks its SHA-256 sums, runs
# flash-mtk-macos.py (pinned to the same release) with its output in a log
# file, and tells you what to do with the Y2 at each moment.

set -u

REPO="fp101fs/y2-dlp"
README="https://github.com/$REPO#flashing-your-innioasis-y2"
APP="/Applications/Innioasis Updater.app"
PY="${Y2_PYTHON:-$APP/Contents/Resources/python/bin/python3.11}"
MTK="$APP/Contents/Resources/app/vendor/mtkclient"
WORK="${Y2_FLASH_DIR:-$HOME/y2-flash}"
TOTAL=6

MODE=""        # update | first
VERSION=""
FPID=""        # flasher pid
STAGE="setup"  # setup | waiting | writing | done

# ---------------------------------------------------------------- output ----
# Colours chosen to read on both light and dark terminals: green/red text,
# step headers in reverse video, actions as a black-on-yellow badge.
if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then
  B=$'\033[1m'; R=$'\033[0m'; GRN=$'\033[1;32m'; RED=$'\033[1;31m'
  REV=$'\033[1;7m'; ACT=$'\033[1;30;43m'; CLR=$'\r\033[K'; TTY=1
else
  B=""; R=""; GRN=""; RED=""; REV=""; ACT=""; CLR=""; TTY=0
fi

step()  { printf '\n%s STEP %s OF %s %s  %s%s%s\n\n' "$REV" "$1" "$TOTAL" "$R" "$B" "$2" "$R"; }
ok()    { printf '%s  %s✓%s %s\n' "$CLR" "$GRN" "$R" "$1"; }
say()   { printf '    %s\n' "$1"; }
cmd()   { printf '      %s%s%s\n' "$B" "$1" "$R"; }
todo()  { printf '\n  %s DO THIS %s %s%s%s\n' "$ACT" "$R" "$B" "$1" "$R"; }
fail()  {
  printf '%s  %s✗ %s%s\n' "$CLR" "$RED" "$1" "$R"
  shift
  for line in "$@"; do say "$line"; done
  printf '\n'
  exit 1
}

SPIN='⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'
SPIN_I=0
status() {  # one live line, redrawn in place
  [ "$TTY" = 1 ] || return 0
  SPIN_I=$(( (SPIN_I + 1) % 10 ))
  printf '%s  %s %s' "$CLR" "${SPIN:$SPIN_I:1}" "$1"
}

clock() { printf '%d:%02d' $(( $1 / 60 )) $(( $1 % 60 )); }

# Run a command in the background with a spinner; its output goes to a temp
# file that is shown only if it fails.
run() {
  local msg="$1"; shift
  local out; out="$(mktemp -t flash-y2)"
  "$@" >"$out" 2>&1 &
  local pid=$! start=$SECONDS
  while kill -0 "$pid" 2>/dev/null; do
    status "$msg  $(clock $((SECONDS - start)))"
    sleep 0.1
  done
  wait "$pid"; local rc=$?
  RUN_OUT="$(tail -n 8 "$out")"
  rm -f "$out"
  return $rc
}

# The Y2 on USB: MediaTek (preloader, stock Android) or Linux gadget (Y2Linux).
y2_plugged() { ioreg -p IOUSB -l -w0 2>/dev/null | grep -Eq '"idVendor" = (3725|1317)([^0-9]|$)'; }

wait_unplugged() {  # $1: what the user is told; $2=always: tell even if not seen
  if [ "${2:-}" != always ] && ! y2_plugged; then ok "The Y2 is unplugged."; return; fi
  todo "$1"
  printf '\n'
  while y2_plugged; do
    status "Waiting for the Y2 to be unplugged…  (press Enter to skip)"
    if read -r -t 1 _; then break; fi
  done
  ok "The Y2 is unplugged."
}

press_enter() { printf '\n    %sPress Enter%s %s ' "$B" "$R" "$1"; read -r _; }

on_int() {
  case "$STAGE" in
    writing)
      printf '%s\n  %s DON’T STOP NOW %s %sThe Y2 is being written.%s\n' "$CLR" "$ACT" "$R" "$B" "$R"
      say "Stopping can leave it unable to start. It finishes by itself in a minute or two."
      printf '\n' ;;
    waiting)
      kill "$FPID" 2>/dev/null
      printf '%s\n' "$CLR"
      fail "Stopped. Nothing was written to the Y2." \
           "If it is plugged in and its screen is dark, unplug it and hold Power 10–15 s." ;;
    *)
      printf '%s\n' "$CLR"
      fail "Stopped." ;;
  esac
}
trap on_int INT

# ------------------------------------------------------------- arguments ----
while [ $# -gt 0 ]; do
  case "$1" in
    --update) MODE=update ;;
    --first-install) MODE=first ;;
    --version) VERSION="${2:-}"; shift ;;
    -h|--help) sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) fail "Unknown option: $1" "Run: bash flash-y2.sh --help" ;;
  esac
  shift
done

printf '\n  %sy2-dlp flasher%s for the Innioasis Y2\n' "$B" "$R"
say "Takes 3–8 minutes. Press Ctrl-C to stop at any time before writing starts."

# ---------------------------------------------------------- 1. check Mac ----
step 1 "Check this Mac"

[ "$(uname -s)" = Darwin ] || fail "This script runs on macOS only." \
  "On Windows or Linux, flash with SP Flash Tool instead:" "$README"
ok "macOS"

[ -x "$PY" ] && [ -d "$MTK" ] || fail "Innioasis Updater is not installed." \
  "It brings the Python and mtkclient this flasher uses." \
  "Install Innioasis Updater into /Applications, then run this again."
ok "Innioasis Updater"

command -v gh >/dev/null || fail "The GitHub CLI (gh) is not installed." \
  "Install it, sign in, then run this again:" "" \
  "  brew install gh" "  gh auth login"
gh auth status >/dev/null 2>&1 || fail "The GitHub CLI is not signed in." \
  "Sign in, then run this again:" "" "  gh auth login"
ok "GitHub CLI, signed in"

if [ -z "$VERSION" ]; then
  run "Finding the latest release…" gh release view --repo "$REPO" --json tagName -q .tagName \
    || fail "Can't read releases of $REPO." "GitHub said: $RUN_OUT" \
            "Check your internet connection and that your GitHub account can see the repo."
  VERSION="${RUN_OUT##*y2-dlp-v}"
fi
TAG="y2-dlp-v$VERSION"
ok "Release: y2-dlp $VERSION"

# --------------------------------------------------------- 2. choose mode ----
step 2 "Choose what to flash"

if [ -z "$MODE" ]; then
  printf '    %s1  Update%s          The Y2 already runs y2-dlp or Y2Linux.\n' "$B" "$R"
  say "                  Writes the system only, about 2 minutes."
  say "                  Keeps Wi-Fi, Bluetooth, your music and settings."
  printf '\n    %s2  First install%s   The Y2 runs the stock Innioasis firmware or Rockbox.\n' "$B" "$R"
  say "                  Writes everything, about 6 minutes."
  say "                  Wi-Fi and Bluetooth need one extra step afterwards."
  printf '\n'
  while [ -z "$MODE" ]; do
    printf '    %sType 1 or 2, then press Enter:%s ' "$B" "$R"
    read -r answer
    case "$answer" in
      1) MODE=update ;;
      2) MODE=first ;;
      *) printf '    %sPlease type 1 or 2.%s\n' "$RED" "$R" ;;
    esac
  done
  printf '\n'
fi
if [ "$MODE" = update ]; then ok "Update: system only, your data stays"
else ok "First install: everything"; fi

# ------------------------------------------------------- 3. download ----
step 3 "Download and check y2-dlp $VERSION"

DIR="$WORK/$VERSION"
PKG="$DIR/y2-dlp-first-install"
ZIP="y2-dlp-$VERSION-first-install.zip"
FLASHER="$DIR/flash-mtk-macos.py"
LOG="$WORK/flash-$(date +%Y%m%d-%H%M%S).log"
mkdir -p "$DIR" || fail "Can't create $DIR."
say "Folder: $DIR"

if [ -f "$DIR/$ZIP" ] && (cd "$DIR" && shasum -a 256 -c SHA256SUMS >/dev/null 2>&1); then
  ok "Already downloaded"
else
  run "Downloading $ZIP…" gh release download "$TAG" --repo "$REPO" -D "$DIR" --clobber \
      -p "$ZIP" -p SHA256SUMS \
    || fail "Download failed." "GitHub said: $RUN_OUT"
  ok "Downloaded $ZIP"
  (cd "$DIR" && shasum -a 256 -c SHA256SUMS >/dev/null 2>&1) \
    || fail "The download is damaged (its SHA-256 sum does not match)." \
            "Delete $DIR and run this again."
fi
ok "Download checked (SHA-256)"

rm -rf "$PKG"
run "Unpacking…" unzip -oq "$DIR/$ZIP" -d "$DIR" || fail "Can't unpack $ZIP." "$RUN_OUT"
(cd "$PKG" && shasum -a 256 -c SHA256SUMS >/dev/null 2>&1) \
  || fail "An image inside the zip is damaged (SHA-256 mismatch)." \
          "Delete $DIR and run this again."
ok "Images checked (SHA-256)"

run "Downloading the flasher…" sh -c 'gh api "repos/$1/contents/Y2Linux/scripts/flash-mtk-macos.py?ref=$2" \
      -H "Accept: application/vnd.github.raw" > "$3"' _ "$REPO" "$TAG" "$FLASHER" \
  && grep -q 'FLASH COMPLETE' "$FLASHER" \
  || fail "Can't download flash-mtk-macos.py for $TAG." "$RUN_OUT"
ok "Flasher for $TAG"

# ------------------------------------------------------- 4. unplug ----
step 4 "Unplug the Y2"
say "The flasher must start while the Y2 is unplugged."
wait_unplugged "Unplug the Y2 from this Mac."

# ------------------------------------------------------- 5. flash ----
step 5 "Flash"

ARGS=(--pkg "$PKG"); [ "$MODE" = update ] && ARGS+=(--rootfs-only)
# Ignore hang-ups so closing this window can't kill a write; Ctrl-C is
# already ignored by background jobs and handled by on_int above.
( trap '' HUP
  export DYLD_LIBRARY_PATH="$APP/Contents/MacOS" PYTHONPATH="$MTK"
  exec "$PY" -u "$FLASHER" "${ARGS[@]}" ) >"$LOG" 2>&1 &
FPID=$!
caffeinate -i -w "$FPID" >/dev/null 2>&1 &
STAGE=waiting
ok "Flasher started. Log: $LOG"

todo "Turn the Y2 off: hold Power for 10–15 seconds until the screen goes dark."
todo "Then plug it into this Mac. Don't press any button."
printf '\n'

if [ "$MODE" = update ]; then IMAGES=1; else IMAGES=4; fi
has() { grep -q "$1" "$LOG" 2>/dev/null; }
start=$SECONDS; hinted=0; seen=""; done_imgs=0

while kill -0 "$FPID" 2>/dev/null; do
  t=$(( SECONDS - start ))
  if has '=== Flashing'; then
    if [ "$STAGE" != writing ]; then
      STAGE=writing
      ok "Y2 connected and checked (ANDROID! headers found)"
      say "${B}Writing. Leave the Y2 plugged in until this says it's done.${R}"
      printf '\n'
    fi
    n=$(grep -c '^=== Flashing' "$LOG")
    name=$(grep '^=== Flashing' "$LOG" | tail -n 1 | sed 's/^=== Flashing \([A-Z]*\) (\([^,]*\), \([^)]*\)).*/\2 (\3)/')
    while [ "$done_imgs" -lt "$(grep -c '^=== .* OK ===$' "$LOG")" ]; do
      done_imgs=$(( done_imgs + 1 ))
      ok "Written $done_imgs of $IMAGES"
    done
    pct=$(tail -c 300 "$LOG" | tr '\r' '\n' | grep -Eo '[0-9]+\.[0-9]%' | tail -n 1)
    p=${pct%%.*}; p=${p:-0}
    filled=$(( p * 20 / 100 ))
    bar="$(printf '%*s' "$filled" '' | tr ' ' '█')$(printf '%*s' $(( 20 - filled )) '' | tr ' ' '░')"
    status "Writing $n of $IMAGES: $name  $bar ${pct:-0%}"
  elif has 'Device detected'; then
    [ "$seen" = detected ] || { ok "Y2 found"; seen=detected; }
    status "Talking to the Y2 and checking its layout…  $(clock "$t")"
  else
    status "Waiting for the Y2…  $(clock "$t")"
    if [ "$t" -ge 75 ] && [ "$hinted" = 0 ]; then
      hinted=1
      printf '%s  %s NOTHING YET? %s The Y2 was probably not fully off.\n' "$CLR" "$ACT" "$R"
      say "Unplug it, hold Power 15 seconds until the screen is dark, plug it in again."
      say "Still waiting; nothing has been written."
      printf '\n'
    fi
  fi
  sleep 0.25
done
wait "$FPID"; rc=$?
STAGE=done

if [ "$rc" -ne 0 ] || ! has 'FLASH COMPLETE!'; then
  printf '%s' "$CLR"
  if has 'ABORTING'; then
    fail "Stopped before writing: the Y2's layout is not what this flasher expects." \
      "Nothing was written. Its BOOTIMG/RECOVERY did not start with ANDROID!." \
      "Unplug the Y2 and hold Power 10–15 s to restart it. Ask for help with the log:" "$LOG"
  fi
  printf '  %s✗ The flasher stopped with an error (exit %s).%s\n\n' "$RED" "$rc" "$R"
  say "Last lines of the log:"
  tr '\r' '\n' < "$LOG" | sed $'s/\033\\[[0-9;]*m//g' | grep -v '^ *$' | grep -v 'Progress:' \
    | tail -n 8 | sed 's/^/      /'
  printf '\n'
  if has '=== Flashing'; then
    say "${B}Writing had started, so the Y2 won't start until a flash completes.${R}"
    say "Unplug it, hold Power 10–15 s, then run this again with the same choice."
  else
    say "Nothing was written. Unplug the Y2, hold Power 10–15 s, then run this again."
  fi
  say "Full log: $LOG"
  printf '\n'
  exit 1
fi
while [ "$done_imgs" -lt "$IMAGES" ]; do done_imgs=$(( done_imgs + 1 )); ok "Written $done_imgs of $IMAGES"; done
has 'readback verified' && ok "First image read back, matches byte for byte"
ok "${B}Flash complete${R} in $(clock $(( SECONDS - start )))"

# ------------------------------------------------------- 6. start up ----
step 6 "Start the Y2"
wait_unplugged "Unplug the Y2. (It waits in its loader and won't start while plugged in.)" always
todo "Press Power once. Reborn's menu appears in about 30 seconds."
press_enter "when you see the menu."
ok "Y2 started"

if [ "$MODE" = first ]; then
  printf '\n  %sOne more thing: turn on Wi-Fi and Bluetooth%s\n\n' "$B" "$R"
  say "1. Hold Power and choose Restart. This sets up the Internal Storage."
  say "2. Plug the Y2 in. Copy the stock Innioasis Y2 v3.2.0 FM system.img"
  say "   into the Firmware folder on the player."
  say "3. Reborn checks the file and turns on Wi-Fi and Bluetooth by itself."
  say "4. Settings → Wi-Fi: join your network."
fi

printf '\n  %sCheck it worked%s\n\n' "$B" "$R"
say "On the Y2: Home → Add Music → Phone Drop shows a web address."
say "Open it on a phone or laptop on the same Wi-Fi to add music."
printf '\n  %s✓ All done.%s Log: %s\n\n' "$GRN" "$R" "$LOG"
