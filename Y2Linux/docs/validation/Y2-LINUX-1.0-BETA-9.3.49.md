# Y2Linux 1.0 Beta 9.3.49: Shuffle All on artists, the queue place on Now Playing, a large Install ID, skin errors in full

Release `1.0.0-beta.9.3.49`, Y2Reborn `1.0.0-beta.9.3.49`, kernel `6.18.56-y2linux-1.0.0-beta.9.3.49`, update
sequence 20600, root `2026.08-platform-v1.324`. GitHub release `baseline-301` (build 301). Previous release:
[Beta 9.3.48](Y2-LINUX-1.0-BETA-9.3.48.md).

This report is written for people who use the player. A short technical appendix is at the end. It is the first
release after the [feature baseline](../FEATURE-BASELINE.md): four small improvements to what the player already
does, each asked for in an issue.

## In one paragraph

An artist's page has Shuffle All beside Play All. Reborn's own Now Playing shows the song's place in the queue
("3 of 12"). Holding the centre button on the Install ID shows it large. And a skin that can't be used tells you
why in full, with the size of a picture that is too large instead of an FFmpeg error number.

## What changed

- **Shuffle All on an artist's page** ([Y2Reborn #245](https://github.com/SchulzCode/Y2Reborn/issues/245)): beside
  Play All; it plays all of the artist's songs shuffled song by song (Shuffle Albums stays in the hold menu).
- **The queue place on Now Playing** ([Y2Reborn #188](https://github.com/SchulzCode/Y2Reborn/issues/188)): Reborn's
  own look shows "3 of 12" at the right of the quality line when the queue holds more than one song, as skins
  already could with `{queue_index}` and `{queue_length}`. Radio and audiobooks don't show it.
- **A large Install ID** ([Y2Linux #153](https://github.com/SchulzCode/Y2Linux/issues/153)): on Settings → System →
  Error Reports, holding the centre button on Install ID opens a page with the ID alone in large letters. A short
  press still offers a new ID, as before.
- **Skin errors in full** ([Y2Linux #161](https://github.com/SchulzCode/Y2Linux/issues/161)): a skin that can't be
  used was greyed out with its reason cut to one line, and the message when choosing it was cut off too. It now
  stays selectable with "Can't be used · Select for why", and selecting it shows the whole reason. A picture refused
  for its size names it ("it is 960 x 120, larger than 480 x 360") instead of "FFmpeg -34: Numerical result out of
  range", and the message and the [skin guide](https://github.com/SchulzCode/Y2Reborn/blob/main/docs/skins.md) say
  that a sprite sheet's frames side by side count as one picture: four frames of 120 pixels fit, eight do not.

## How it was tested

- **Tests**: the platform gate, Reborn's tests (`cargo fmt`, `clippy`, `test --workspace`, 386 in the interface
  crate) and the release image tests (583) passed. Each change has a test: Shuffle All on an artist plays the page's
  songs shuffled; "2 of 3" is drawn on Now Playing and nothing for one song; holding Select on Install ID opens the
  large page without asking for a new ID; selecting a skin that can't be used shows its whole reason.
- **Previews**: the artist page, Now Playing and the new Install ID page were checked in Reborn's preview renderer.
- **The skin from #161** was loaded on the host: it is refused with the new message naming `vinyl_spin.png` at
  960 x 120; with that sheet cut to 480 x 120 the whole skin loads.
- **On a player**: this release image is **not tested on the player yet**.

## Updating

Settings → System → Software Update → **Update Now**. Your music, playlists, settings, Wi-Fi networks and Bluetooth
pairings stay. **Restore Previous System** (Settings → System → About, tap Version seven times, then Diagnostics) goes
back to the version you had.

## Known issues

- Everything listed for [Beta 9.3.48](Y2-LINUX-1.0-BETA-9.3.48.md#known-issues) still applies.

## Technical appendix

- Artist page: `play_options::header_rows(Screen::Artist)` has Play All and Shuffle All; `views_library::ARTIST_HEAD`
  (2) offsets the album covers.
- Now Playing: `views_playing::queue_place` ("n of m" when the queue has more than one song), drawn right-aligned
  at x 458 on the info line.
- Install ID: `settings_help::open_install_id` (hold on `confirm:report_new_id`), `Ui::showing_install_id`,
  `views_system::install_id` (S36), shared `detail_buttons`; preview state `33j-install-id`.
- Skins: the theme picker keeps a skin with a `problem` enabled; `theme_set:` on it opens `Screen::ValueDetail`
  with the whole reason; `runtime/themes.rs` flashes "Couldn't use X. Select it to see why.". `media.c` returns the
  frame size with `AVERROR(ERANGE)`, `decode_image` turns it into "it is W x H, larger than MW x MH".
- Commits (Reborn): `7a86812`, bump `fa0fe5a`. Images built from Linux `02b2d3b0`, Reborn `fa0fe5a`.
