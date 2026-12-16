# Y2Linux 1.0 Beta 9.3.46: settings that say what they hold, and explain every setting

Release `1.0.0-beta.9.3.46`, Y2Reborn `1.0.0-beta.9.3.46`, kernel `6.18.56-y2linux-1.0.0-beta.9.3.46`, update
sequence 20300, root `2026.08-platform-v1.321`. GitHub release `baseline-298` (build 298). Previous release:
[Beta 9.3.45](Y2-LINUX-1.0-BETA-9.3.45.md).

This report is written for people who use the player. A short technical appendix is at the end.

## In one paragraph

Settings are rearranged into eight places whose names say what is inside, and every setting now explains itself.
A line at the bottom of each page says what the row you are on does. Hold the centre button on a setting to read
more about it, see how it came, and put it back with **Restore Default**. The title bar shows where you are
("Sound › Playback"). Nothing you set changes: only where it is.

## What changed

- **Eight places**: Bluetooth, Wi-Fi, Sound, **Display & Skin**, **Buttons & Wheel**, Library, **Battery** and
  System. "Customize" is gone; each of its settings moved to the place you would look for it first.
- **Where things went**:
  - Skin and Smooth Scrolling: **Display & Skin**.
  - Buttons, Hold Time, Wheel Click, Haptics and Lists Wrap Around: **Buttons & Wheel**.
  - Home Menu and Browsing (Cover Flow, sorting, Audiobook Series, FM Radio): **Library**.
  - Battery Saver: **Battery**, which also shows the charge.
  - The codec choices (Codec Preference, Quality, Auto Rate), once only in the hidden service menu:
    **Bluetooth › Sound Quality**.
  - The player's Name: **System** (it was inside About). Time Zone: the first row of **Date & Time**.
- **Every setting explained**: a line under every settings page for the row in focus; hold the centre button on
  a setting for a longer explanation, "Out of the box: …" and Restore Default while it differs.
- **Where you are**: below a place, the title bar names the place and the page; when the status icons leave too
  little room, just the page.
- **Sound**: the output is a row like the others ("AirPods Pro · AAC"), to leave room for the line under the page.

## How it was tested

- **Tests**: the platform gate, Reborn's tests and the 583 tests of the release images passed. New tests: the
  eight places and where every setting lives; every settings page with every row in focus has its line, and each
  fits; every longer explanation fits its page; holding the centre button explains a setting, offers Restore
  Default only while it differs, restores it and returns to its row. Previews of every new page, in Reborn's look
  and the Classic skin.
- **On the developer's player** (build 298, installed over the air, Acknowledged on the first start): Reborn
  healthy with no errors in its log; the new Library page with its line drawn on the screen.
- **Not tested on the player yet**: a full tour of every page, hold-to-explain and Restore Default by hand, and
  Sound Quality with headphones that offer several codecs.

## Updating

Settings → System → Software Update → **Update Now**. Your music, playlists, settings, Wi-Fi networks and Bluetooth
pairings stay. **Restore Previous System** (Settings → System → About, tap Version seven times, then Diagnostics) goes
back to the version you had.

## Known issues

- In skins whose pages put facts above the rows (Classic and its relatives), Battery leaves a gap between the charge
  and Battery Saver, as About does.
- Everything listed for [Beta 9.3.45](Y2-LINUX-1.0-BETA-9.3.45.md#known-issues) still applies.

## Technical appendix

- Plan and decisions: Y2Reborn `docs/ui/REBORN-SETTINGS-V2-PLAN.md`; the tree and the rules for a new setting:
  `docs/ui/REBORN-SETTINGS-MAP.md`.
- Words: `reborn_ui::settings_help` (`HELP`, `explained`, `hint`, `more`, `restore`; `Ui::open_more`,
  `Ui::more_about`); `pages::page` fills a settings page's `status` with the focused row's hint.
- No new `Screen` value: Buttons & Wheel is `Screen::Customize` without a filter, Sound Quality `Screen::Bluetooth`
  with "codecs", Battery Saver keeps `Screen::SettingsDisplay` with "battery_saver", so a session saved on any
  page reads in older versions.
- Path title: `screens::screen_title` ("Place › Page"), shortened in `components::status_bar` by width.
- Commits: Reborn `17c7afc`; Linux docs `ce78829d`. Images built from Linux `6c1a17fd`, Reborn `0ad9855`.
