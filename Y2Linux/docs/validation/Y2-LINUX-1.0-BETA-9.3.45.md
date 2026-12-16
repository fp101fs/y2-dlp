# Y2Linux 1.0 Beta 9.3.45: skin menus answer at once again

Release `1.0.0-beta.9.3.45`, Y2Reborn `1.0.0-beta.9.3.45`, kernel `6.18.56-y2linux-1.0.0-beta.9.3.45`, update
sequence 20200, root `2026.08-platform-v1.320`. GitHub release `baseline-297` (build 297). Previous release:
[Beta 9.3.44](Y2-LINUX-1.0-BETA-9.3.44.md).

This report is written for people who use the player. A short technical appendix is at the end.

## In one paragraph

In Beta 9.3.44 the menus of most skins felt sluggish. When you turned the wheel, the highlight slid to the new row on
its own while the text changed straight away, so the row you had just left still looked selected and the new row's
light text sat on the plain background (in Classic's Home menu: white on white) until the highlight arrived. Now the
focused row moves as one: highlight and text land on the new row at once. Lists still glide when they scroll, and the
focused row keeps still while the other rows slide past it.

## What changed

- **Skin menus answer at once**: the highlight and the text of the focused row land together on the row you turned
  to, in every skin and in the menus that slide up. Scrolling lists still glide; Settings › Customize › Browsing ›
  **Smooth Scrolling** still turns that off. Reborn's own look is unchanged.
- **For skin makers**: nothing to change in your skin. The highlight no longer has to come first in `focused`; the
  [skin guide](https://github.com/SchulzCode/Y2Reborn/blob/main/docs/skins.md) says so.

## How it was tested

- **Tests**: the platform gate, Reborn's tests and the 583 tests of the release images passed. The skin list tests now
  check that the focused row's highlight and its text are on the same row in the first frame after a turn, that the
  focused row keeps still while the list scrolls and the other rows glide, and that Smooth Scrolling off still makes
  everything jump; the same for a highlight kept in a part (as the shipped skins do).
- **Not tested on the player**: how the menus feel with this build. It is a drawing change on the host-tested path.

## Updating

Settings → System → Software Update → **Update Now**. Your music, playlists, settings, Wi-Fi networks and Bluetooth
pairings stay. **Restore Previous System** (Settings → System → About, tap Version seven times, then Diagnostics) goes
back to the version you had.

## Known issues

- Everything listed for [Beta 9.3.44](Y2-LINUX-1.0-BETA-9.3.44.md#known-issues) still applies.

## Technical appendix

- Cause: Reborn `6615e62` (#114) marked only the focused template's leading rect/gradient/image as `Moving::Focus` and
  eased it with `QUICK` (≈125 ms), while the row's text was drawn at the new row at once.
- Fix: `skin::draw` marks the whole focused row as `Moving::Focus` (layer 2, 3 in sheets) and `motion::apply` never
  eases those layers; the mark only keeps the row out of the `Moving::Rows` scroll. `draw::split` and
  `draw::highlight` are gone. Reborn `ab75b3a`.
- Images built from Linux `24de2bca`, Reborn `0232f51`.
