# Y2Linux 1.0 Beta 9.3.53: the screen no longer comes on by itself while the player sleeps

Release `1.0.0-beta.9.3.53`, Y2Reborn `1.0.0-beta.9.3.53`, kernel `6.18.56-y2linux-1.0.0-beta.9.3.53`, update
sequence 21000, root `2026.08-platform-v1.328`. GitHub release `baseline-305` (build 305). Previous release:
[Beta 9.3.52](Y2-LINUX-1.0-BETA-9.3.52.md).

This report is written for people who use the player. A short technical appendix is at the end.

## In one paragraph

While it sleeps, the player wakes briefly every 30 minutes or more to check the battery, then goes back to sleep
with the screen off. On the developer's player one of these checks turned the screen, Wi-Fi and Bluetooth on as if
Power had been pressed, although nobody touched it. The player now turns the screen on only when the Power button
was really pressed.

## What changed

- **A battery check that looked like a Power press**: the player decided "someone pressed Power" by counting the
  Power button's signals from the power chip. On 2 December 2026 that count went up by two during a 30-minute
  check although the chip itself said the timer had woken the player, and the screen came on for a minute. The
  player now also listens to the Power button itself while it sleeps: only a real press turns the screen on. A
  signal with no press behind it is noted in the sleep record and the player sleeps on.
- A real Power press, an alarm, a cable and anything the player cannot be sure about still wake it as before.

## How it was tested

- **Tests**: the platform gate and the release image tests passed. Two new tests replay the night of 2 December
  (two Power signals, no press: the player stays dark and sleeps on) and a real press at the same moment (the
  screen comes on); the first of them fails on the old code.
- **On a player**: the fault was found in the developer's player's sleep record (Beta 9.3.46). It is rare and cannot
  be triggered on purpose, so the fix itself is shown by the tests, not on a player.
  The release image is installed on the developer's player (update Acknowledged, Reborn started, the Power
  key's input device `mtk-pmic-keys` present where the helper looks for it); a night asleep on it is still owed.

## Updating

Settings → System → Software Update → **Update Now**. Your music, playlists, settings, Wi-Fi networks and Bluetooth
pairings stay. **Restore Previous System** (Settings → System → About, tap Version seven times, then Diagnostics) goes
back to the version you had.

## Known issues

- Everything listed for [Beta 9.3.52](Y2-LINUX-1.0-BETA-9.3.52.md#known-issues) still applies.

## Technical appendix

- Evidence (boot `50b4e131`, 9.3.46): `Y2SPM: suspend result=0 resumes=30 wake=0x1 ticks32k=58982535` (1800 s),
  `timer_wake=1`, receipt `wake_irqs_before {power: 16}` → `wake_irqs_after {power: 18}`, `wake_reason: "power"`,
  stages `kernel_resumed` → `screen_restoring`; the 16 timer wakes of the same boot before it re-entered dark. The two
  new counts were serviced on CPU3, all earlier Power IRQs on CPU0.
- `suspend/helper/power_key.rs`: the helper opens the `mtk-pmic-keys` evdev node (`O_NONBLOCK`) before each kernel
  entry; after the return it drains the queued `input_event`s. `timer_only(…, pressed)` accepts a changed Power
  count only when that drain proves no `KEY_POWER` down (`Some(false)`); no device, a read error or `SYN_DROPPED`
  keep the old count rule. The driver reports a key down only when the debounced PMIC state says pressed, so an IRQ
  without a press leaves no down event. Progress row `power_irq_without_press` marks such a return.
- Images built from Linux `25f572b1` (fix `8ca63463`), Reborn `5b5dc96`.
