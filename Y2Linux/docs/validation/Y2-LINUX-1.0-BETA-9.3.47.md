# Y2Linux 1.0 Beta 9.3.47: hold menus that scroll in skins, a low-battery banner that steps aside, Cyrillic and Greek in your skin's font

Release `1.0.0-beta.9.3.47`, Y2Reborn `1.0.0-beta.9.3.47`, kernel `6.18.56-y2linux-1.0.0-beta.9.3.47`, update
sequence 20400, root `2026.08-platform-v1.322`. GitHub release `baseline-299` (build 299). Previous release:
[Beta 9.3.46](Y2-LINUX-1.0-BETA-9.3.46.md).

This report is written for people who use the player. A short technical appendix is at the end.

## In one paragraph

Three fixes from your reports. In skins, a menu opened by holding the centre button scrolls properly again. The
low-battery banner no longer covers the song's progress for good once you have dismissed the low-battery message.
And names in Cyrillic and Greek now use your skin's own font, and in Reborn's own look they are sharp and bold
where Latin is.

## What changed

- **Hold menus in skins** ([Y2Reborn #237](https://github.com/SchulzCode/Y2Reborn/issues/237)): since 9.3.44, in
  skins other than Reborn's own, a hold menu stood still while its highlight moved, its top row went blank, the list
  behind it moved and long menus (such as the one for several chosen songs) showed rows on top of each other. The
  menu and the list behind it shared one scrolling motion and pulled it in two directions; each now has its own.
- **Low-battery banner** ([Y2Reborn #238](https://github.com/SchulzCode/Y2Reborn/issues/238)): from 10 % down to
  5 % "Battery low" stayed on screen, over the song's progress, even after the low-battery message was dismissed.
  Now it stays until you dismiss that message; after that each further percent down shows it for about two
  seconds. While the player turns itself off at 5 % it stays, as before.
- **Cyrillic and Greek in your skin's font** ([Y2Reborn #221](https://github.com/SchulzCode/Y2Reborn/issues/221)):
  - The skins that come with Reborn now carry Cyrillic and Greek letters in their fonts (they had only Latin).
  - A skin you made with a full font got Cyrillic only in some of its fonts, often not the list's: the letters
    most languages use now come first, and small fonts (lists, captions) before large ones.
  - Reborn's own look drew Cyrillic and Greek from one thin, scaled copy; they are now drawn at every size in the
    normal and bold weight, like Latin.

## How it was tested

- **Tests**: the platform gate, Reborn's tests and the release image tests passed. New tests: a hold menu over a
  scrolled list scrolls on its own, keeps the list behind it still and comes to rest with its top row drawn (this
  test fails on 9.3.46); the low-battery banner leaves once dismissed, shows briefly at each lower percent and stays
  while shutting down; a skin's small fonts get Cyrillic first when room is short (fails on 9.3.46); Reborn's fonts
  carry Cyrillic and Greek at every size in both weights. Every skin that comes with Reborn still loads and fits.
- **Previews**: a Cyrillic library in Reborn's look (bold Cyrillic titles) and in the Winamp skin (Cyrillic in the
  skin's own font).
- **Not tested on the player yet.**

## Updating

Settings → System → Software Update → **Update Now**. Your music, playlists, settings, Wi-Fi networks and Bluetooth
pairings stay. **Restore Previous System** (Settings → System → About, tap Version seven times, then Diagnostics) goes
back to the version you had.

## Known issues

- In Big Type, Gilded Grove and Zune the large list font has no room left for Cyrillic in the skin's texture; those
  rows draw Cyrillic in Reborn's font.
- Everything listed for [Beta 9.3.46](Y2-LINUX-1.0-BETA-9.3.46.md#known-issues) still applies.

## Technical appendix

- #237: `Moving::Rows` carries `layer` (2 screen, 3 sheet); `motion::apply` eases `list:{layer}:{screen}` per list.
- #238: `Ui::battery_banner` (Critical until the alert is acknowledged, ShuttingDown always); `Ui::observe` flashes
  the same words at each lower percent after acknowledgement.
- #221: skin atlas `EXTRA_SCRIPTS` = basic Cyrillic + Ґ, Greek, rare Cyrillic, Latin Extended-B/Additional;
  `extend_all` fills fonts smallest first. `tools/assets/build_skins.py` subsets add U+0370–03FF, U+0400–045F,
  U+0490–0491 (skins +1.3 MB). `tools/assets/build_ui_assets.py` adds Greek and Cyrillic to the exact-size sets
  (pages 1272 and 1720 texels tall).
- Commits: Reborn `0581252`, `261c317`, `1f304cf`. Images built from Linux `7c6d624c`, Reborn `5a7c8fa`.
