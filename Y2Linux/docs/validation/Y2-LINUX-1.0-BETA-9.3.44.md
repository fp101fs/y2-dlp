# Y2Linux 1.0 Beta 9.3.44: a name for the player, an equalizer per output, gliding skins and updates that install what you saw

Release `1.0.0-beta.9.3.44`, Y2Reborn `1.0.0-beta.9.3.44`, kernel `6.18.56-y2linux-1.0.0-beta.9.3.44`, update
sequence 20100, root `2026.08-platform-v1.319`. GitHub release `baseline-296` (build 296). Previous release:
[Beta 9.3.43](Y2-LINUX-1.0-BETA-9.3.43.md).

This report is written for people who use the player. A short technical appendix is at the end.

## In one paragraph

You can give the player its own name for cars, phones and headphones, and every output (speaker, headphone jack,
each Bluetooth device) keeps its own equalizer. Lists glide in every skin, several shipped skins come alive while
music plays, and skin makers get turning, animation, new bar fills, screen and volume conditions and their own icons.
Update Now now installs exactly the version the page showed, and a release that has to be taken back can be.
Most of this came from contributors' pull requests.

## What changed

- **Name your player** ([Y2Reborn #217](https://github.com/SchulzCode/Y2Reborn/issues/217), pull requests
  [Y2Linux #158](https://github.com/SchulzCode/Y2Linux/pull/158) and [Y2Reborn #220](https://github.com/SchulzCode/Y2Reborn/pull/220)
  by jonasevcik): Settings › System › About › Name. Up to 32 bytes; empty puts back "Y2Linux". The name is kept by
  the Bluetooth stack across restarts and updates; Reset clears it.
- **An equalizer for each output** ([Y2Reborn #222](https://github.com/SchulzCode/Y2Reborn/issues/222), pull request
  [#224](https://github.com/SchulzCode/Y2Reborn/pull/224) by jonasevcik): the speaker, the headphone jack and each
  Bluetooth device keep their own preset, Custom bands and headphone profile; it follows the output by itself. An
  output used for the first time starts with what was playing, so nothing sounds different after the update.
- **Updates install what you saw** (pull requests [Y2Linux #157](https://github.com/SchulzCode/Y2Linux/pull/157) and
  [Y2Reborn #219](https://github.com/SchulzCode/Y2Reborn/pull/219) by jonasevcik, and a signed list of releases):
  every release now carries a small signed list naming the release to install, its folder and its exact manifest,
  and any release that was withdrawn. Update Now downloads only from the folder of the version the page showed, even
  if a newer one came out meanwhile; a withdrawn release is never downloaded and the page offers the current one.
  The download screen names the version, and Cancel says "Update cancelled. Nothing was changed." again.
- **Lists glide in skins** ([Y2Reborn #114](https://github.com/SchulzCode/Y2Reborn/issues/114)): the rows and the
  highlight slide like Reborn's own. Settings › Customize › Browsing › **Smooth Scrolling** turns all list gliding
  off for those who prefer rows that jump.
- **Shipped skins**: Classic, Nano Glass and the Minis show the volume in the progress bar's place on Now Playing, as
  an iPod does; Winamp shows no volume line on Now Playing (it has its own); Cassette's reels turn, Terminal's cursor
  blinks, Pixel Quest's text-box arrow bobs, Bunny Bow's sparkles twinkle and Gilded Grove's fireflies glow, all only
  while music plays; Terminal's progress bar is drawn in blocks and Neon Night's in one gradient; Pixel Quest and
  Bunny Bow draw the status icons in pixels.
- **For skin makers** ([Y2Reborn #140](https://github.com/SchulzCode/Y2Reborn/issues/140),
  [#141](https://github.com/SchulzCode/Y2Reborn/issues/141), [#143](https://github.com/SchulzCode/Y2Reborn/issues/143),
  [#164](https://github.com/SchulzCode/Y2Reborn/issues/164), [#186](https://github.com/SchulzCode/Y2Reborn/issues/186)):
  turning elements, round covers, sprite-sheet animation, bars that reveal or repeat a picture, conditions for the
  screen underneath and for wheel or buttons, and your own pictures for Reborn's icons and for a missing cover. The
  [skin guide](https://github.com/SchulzCode/Y2Reborn/blob/main/docs/skins.md) explains them with examples.
- **Audiobooks**: the Now Playing menu no longer offers Lyrics for a book (pull request
  [Y2Reborn #210](https://github.com/SchulzCode/Y2Reborn/pull/210) by AbeEstrada).
- **For contributors**: every pull request is now checked automatically (formatting, clippy, the tests and the
  platform gate), and the platform's test suite passes on any Linux (pull requests by jonasevcik).

## How it was tested

- **Tests**: the platform gate, Reborn's tests and the 583 tests of the release images passed. New tests: the
  update core accepts a signed release list and refuses a forged one, a manifest posing as one, an unsafe folder
  name and an older list; a check reads the release named in the list from its folder; Update Now installs the
  release it showed while a newer one is out; a withdrawn release is refused and the current one offered; a folder
  serving another manifest than the list names is refused; without a list the check works as before. In skins: lists
  glide and Smooth Scrolling stops it, turned elements, round covers, sprite sheets, revealed and tiled bars, screen
  and volume conditions, icon pictures. Contributors' changes carry their own tests (renaming against a simulated
  Bluetooth stack, the equalizer per output).
- **On the developer's player** (build 296, installed by over-the-air update, Acknowledged on the first start): the
  new system runs, the Bluetooth service publishes the player's name, and Check for Updates said "up to date" through
  the old path (no release list was published yet). The new skin features drew on the player's graphics chip:
  Cassette's reels, Pixel Quest's pixel icons and text-box arrow, Terminal's cursor and block bar, and the volume
  line; no errors in Reborn's log.
- **Not tested on the player**: renaming the player with a car or headphones, the equalizer switching between
  outputs, how the gliding feels and what the animations cost in battery, and an update through the new release list
  (the first one is this release; the next update will use it).

## Updating

Settings → System → Software Update → **Update Now**. Your music, playlists, settings, Wi-Fi networks and Bluetooth
pairings stay. **Restore Previous System** (Settings → System → About, tap Version seven times, then Diagnostics) goes
back to the version you had.

## Known issues

- In some films the sound position runs ahead of the clock and the picture follows it; it depends on the file
  ([Y2Linux #145](https://github.com/SchulzCode/Y2Linux/issues/145)).
- A car that is already paired may keep showing the player's old name until it is paired again.
- Everything listed for [Beta 9.3.43](Y2-LINUX-1.0-BETA-9.3.43.md#known-issues) still applies.

## Technical appendix

- Release list: `releases.json` + `releases.sig` (schema `org.y2linux.release-index/v1`, Ed25519 release key,
  `serial`), verified by `y2-update-core check-index`, highest serial in `/data/updates/release-index.json`; channel
  `index_url` and `release_url` (`{tag}`); download.json `tag` and `manifest_sha256`; refusals
  `update_release_withdrawn`, `update_release_index_mismatch`; `release.py publish` signs it into the assets,
  `release.py withdraw` takes a release back ([details](../architecture/platform-update-v1.md#the-signed-release-index-shipped-channel)).
  Commits Linux `72b16c76`, Reborn `d0fc300`.
- Player name: radiod `DeviceName` (BlueZ adapter `Alias`), state `bluetooth.name`; Linux `3d1aed59`, Reborn `5942523`.
- Equalizer per output: `reborn_core::output_eq`; Reborn `91aa26e`.
- Skins: Reborn `6615e62` (engine), `ce6ad73` (shipped skins, guide).
- CI: `.github/workflows/ci.yml` in both repositories; goldens portable (Linux `762b3776`, `0bd46dfc`).
- Images built from Linux `47621a84`, Reborn `1448fc7`.
