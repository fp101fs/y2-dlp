# Y2Linux 1.0 Beta 9.3.52: Bluetooth headphones get the music back after a quick drop

Release `1.0.0-beta.9.3.52`, Y2Reborn `1.0.0-beta.9.3.52`, kernel `6.18.56-y2linux-1.0.0-beta.9.3.52`, update
sequence 20900, root `2026.08-platform-v1.327`. GitHub release `baseline-304` (build 304). Previous release:
[Beta 9.3.51](Y2-LINUX-1.0-BETA-9.3.51.md).

This report is written for people who use the player. A short technical appendix is at the end.

## In one paragraph

Two rare ways for Bluetooth headphones to show as connected while the music played on the player's speaker are
closed: a drop and reconnect that came in together, and a switch to the headphones that failed after it had
started. Error reports now also say why connected headphones are not the output, so any case that is left can be
found.

## What changed

- **A quick drop and reconnect** ([Y2Reborn PR #200](https://github.com/SchulzCode/Y2Reborn/pull/200) by
  @jonasevcik): when the headphones dropped and came back before the player looked again (most likely right after
  waking), the music went to the speaker and the player never moved it back, because it still counted the
  headphones as switched to. It now notices every drop and switches back when they return.
- **A switch that did not hold** (same PR): a switch to the headphones counted as done when it began. If opening
  the stream then failed (headphones can take up to 8 s to answer), the music went back to the speaker and stayed
  there. The headphones now count as the output only once the music really plays on them; a failed start is
  tried again, up to five times, as a refused switch already was.
- Headphones you switch away from by hand still stay away until they reconnect, and working Bluetooth sound is
  never moved.
- **Error reports**: new rows say why connected headphones are not the output (the rule that held them back, the
  stream's codec, rate and channels, a switch that did not hold), and the Bluetooth connect and disconnect
  counters now count.

## How it was tested

- **Tests**: the platform gate, Reborn's tests (`cargo fmt`, `clippy`, `test --workspace`) and the release image
  tests passed. Seven new tests cover both faults and the cases that must not change (a hand-picked jack sticks, a
  working Bluetooth output stays, failed starts give up after the same five tries).
- **On a player**: neither fault was reproduced on a player; both follow from the code. **This release image is not
  tested on the player yet.**

## Updating

Settings → System → Software Update → **Update Now**. Your music, playlists, settings, Wi-Fi networks and Bluetooth
pairings stay. **Restore Previous System** (Settings → System → About, tap Version seven times, then Diagnostics) goes
back to the version you had.

## Known issues

- Everything listed for [Beta 9.3.51](Y2-LINUX-1.0-BETA-9.3.51.md#known-issues) still applies.

## Technical appendix

- `outputs.rs` `AutoOutput`: `observe` runs on every snapshot of a pass (not only the last), `forget` clears a lost
  selected peer, `started` parks an accepted switch in `in_flight`, `settle` moves it to `routed` when the output is
  on the peer once no reconfiguration is pending, else counts it as failed (`AUTO_OUTPUT_TRIES` 5,
  `AUTO_OUTPUT_RETRY` 2 s).
- Log rows: `peer_state`, `snapshots_coalesced`, `output_automatic_rolled_back`, `auto_output_held` (reasons
  `switch_starting`, `routed_but_output_is_not_it`, `resting_after_failure`, `not_ready: …`, `eligible`),
  `output_rolled_back`, `play_on_wired_with_peer`; counters `bluetooth_connects` / `bluetooth_disconnects`.
- Merge Reborn `0fa44fa`. Images built from Linux `e96ffbd8`, Reborn `cf397d2`.
