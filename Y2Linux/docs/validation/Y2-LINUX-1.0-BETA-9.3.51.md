# Y2Linux 1.0 Beta 9.3.51: sleep that no longer fails for a whole night, Bluetooth headphones that connect by themselves, PIN pairing for cars

Release `1.0.0-beta.9.3.51`, Y2Reborn `1.0.0-beta.9.3.51`, kernel `6.18.56-y2linux-1.0.0-beta.9.3.51`, update
sequence 20800, root `2026.08-platform-v1.326`. GitHub release `baseline-303` (build 303). Previous release:
[Beta 9.3.49](Y2-LINUX-1.0-BETA-9.3.49.md). Beta 9.3.50 (build 302) was a test build and was not published; its
change is part of this release.

This report is written for people who use the player. A short technical appendix is at the end.

## In one paragraph

On some starts the player could not go to sleep at all, so a night in your pocket cost about half the battery and
the back got warm. It now waits for the sleep handshake as long as the original firmware does. Headphones that
connect by themselves (case lid open, switched on) now get normal stereo sound at full speed on the first connect,
instead of one ear, stutter, or sound from the speaker. And an older car radio that asks for a PIN can pair: the
player shows a code to type on the car.

## What changed

- **Sleep on every start** ([Y2Linux #169](https://github.com/SchulzCode/Y2Linux/issues/169)): before sleeping,
  the player asks the chip to switch off the serial port's clock and waits for its answer. The original firmware
  waits up to 2.5 ms; Y2Linux waited 0.1 ms. On some starts the answer always came later, so every sleep was
  refused until the next restart, and the player stayed awake in the dark all night (about 70 mA instead of 2 to
  9 mA). The player now waits as long as the original, records how long the answer took for error reports, and
  pauses its idle saving for ten minutes if the answer keeps not coming.
- **Headphones that connect by themselves get stereo** (Y2Linux PR #165 by @jonasevcik): the player offered AAC
  with 5.1 and 7.1 surround as well. Some headphones that connect on their own picked 7.1, so the player sent eight
  channels to headphones that play two: sound in one ear, the stream falling behind, or the music staying on the
  speaker while the headphones showed as connected. The player now offers AAC as stereo only and reads any
  surround choice as stereo.
- **Full Bluetooth speed on those links** (Y2Linux PR #166 by @jonasevcik): a connection the headphones open
  stayed on Bluetooth's slow basic packets, which carry only about 60 % of an AAC stream with Wi-Fi on; the music
  played a second, paused, played a second. The player now asks for the fast packets on such a connection, as it
  already used them on connections it opens itself.
- **PIN pairing for older car radios** ([Y2Reborn #239](https://github.com/SchulzCode/Y2Reborn/issues/239),
  Y2Linux PR #167 by @jonasevcik): a car that asks for a PIN was refused silently. The player now shows
  "Type PIN 1234" (a new random code each time); select Yes and type the same code on the car. A car that only
  shows a fixed PIN of its own and can't take one can't pair yet.

## How it was tested

- **Tests**: the platform gate (format, lints, unit tests, the code-quality ratchet) and the release image tests
  passed. The PIN pairing has a new scenario against a simulated BlueZ (PIN shown and answered, No refused, typing
  a code on the player refused). The packet-type request's message building and answer reading have unit tests.
  The BlueALSA patch series applies in order to BlueALSA 5.0.0.
- **On players**: the contributor checked the two Bluetooth changes on their player with Niceboy Beans 4 (AAC):
  before, the headphones chose 7.1 and got an eight-channel stream with no sound; after, stereo on the first
  connect in three rounds, and the stalls dropped from 73 per 10 s to none. The sleep fix was built as test build
  302; the report that showed the problem came from a player we don't have.
- **This release image is not tested on the player yet.** The PIN pairing is untested with a real car.

## Updating

Settings → System → Software Update → **Update Now**. Your music, playlists, settings, Wi-Fi networks and Bluetooth
pairings stay. **Restore Previous System** (Settings → System → About, tap Version seven times, then Diagnostics) goes
back to the version you had.

## Known issues

- A car radio that shows its own fixed PIN and has no way to type one can't pair yet.
- Headphones that only play mono AAC fall back to another codec.
- Everything listed for [Beta 9.3.49](Y2-LINUX-1.0-BETA-9.3.49.md#known-issues) still applies.

## Technical appendix

- Sleep: both UART clock-off ACK waits (`kernel/platform/spm-uart-policy.h`, `spm-suspend-policy.h`) poll every
  10 us up to the stock 2.5 ms (stock `spm_request_uart_to_sleep`, FM kernel 0xc0033180: ten `udelay(250)`).
  DORMANT records `uart_ack_us`, `uart_ack_us_max`, `uart_slow_acks` and pauses its handshake for ten minutes after
  32 timeouts in a row (`uart_pauses`); `summary.py` prints a "kernel sleep" line. Commits `0ed9b2d0`, `d0848897`.
- AAC: `buildroot/patches/bluez-alsa/0011-y2-aac-offer-stereo-only.patch` (source endpoint `channel_mode` =
  stereo); `0006-y2-aac-a2dp13-channel-bits.patch` maps any configuration with the 5.1 or 7.1 bit to stereo
  (Niceboy Beans 4 `0x01`, AirPods Pro `0x07`). Merge `74d0f313`, follow-up `a07a0b9e`.
- Packet types: `y2p-core::hci::allow_packet_types` sends HCI Change Connection Packet Type with the adapter's ACL
  types (`0xcc18` on the player) on an incoming ACL link; mainline Linux does this only for controllers older than
  Bluetooth 2.0. 300 ms limit for the whole wait, filter on Command Status and Packet Type Changed. Journal events
  `packet_types` / `packet_types_failed`. Four reviewed `unsafe` blocks. Merge `d4ebdba8`, follow-up `b4ce22aa`.
- PIN: `y2-radiod` agent answers `RequestPinCode` with a random 4-digit PIN after the owner's yes; shows
  `DisplayPinCode` / `DisplayPasskey`; refuses `RequestPasskey` and journals `agent_refused`. Merge `795c3a04`.
- Images built from Linux `2a343692`, Reborn `f34ec60`.
