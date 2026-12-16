# Y2Linux 1.0 Beta 9.3.43: films on the video chip after hours of use, emoji, skin fonts and Wi-Fi Share

Release `1.0.0-beta.9.3.43`, Y2Reborn `1.0.0-beta.9.3.43`, kernel `6.18.56-y2linux-1.0.0-beta.9.3.43`, update
sequence 20000, root `2026.08-platform-v1.318`. GitHub release `baseline-295` (build 295). Previous release:
[Beta 9.3.42](Y2-LINUX-1.0-BETA-9.3.42.md).

This report is written for people who use the player. A short technical appendix is at the end.

## In one paragraph

Films kept on the video chip even after the player has been on for days, emoji and symbols in titles and names,
skins that draw Cyrillic and Greek with their own font, and a Wi-Fi Share page that no longer shows a folder's
files under another folder's name. Error reports now also say what the Sleep Timer and the USB connection did.

## What changed

- **Films on the video chip after hours of use** ([Y2Linux #145](https://github.com/SchulzCode/Y2Linux/issues/145),
  first part). The player keeps copies of files it has read in memory, which is normal: that memory is handed back
  whenever something needs it. But the video chip needs its pictures in large unbroken pieces of memory (1 to 4 MB
  each, about 65 MB for a 1080p film), and once those copies had filled the memory the player had no way to put
  such pieces back together. Every film then fell back to decoding on the processor, which is slow and ran behind
  the sound. The player now keeps a 128 MB area that the video chip can always have; while no film plays, the same
  area holds those file copies, so no memory is lost. It can also gather large pieces elsewhere.
- **Emoji and symbols** ([Y2Reborn #213](https://github.com/SchulzCode/Y2Reborn/issues/213)): characters Reborn's own
  fonts lack come from Noto Emoji, Noto Sans Symbols and Noto Sans Symbols 2 (as Japanese, Chinese and Korean
  already came from Noto Sans CJK), instead of �. Emoji sequences such as flags are joined as one picture. They are
  drawn in one colour.
- **Skin fonts for more languages** ([Y2Reborn #221](https://github.com/SchulzCode/Y2Reborn/issues/221)): a skin's
  font was used for Latin letters only, so a Cyrillic name was drawn in Reborn's font next to the skin's. Now
  Cyrillic, then Greek, then the further Latin letters (Vietnamese, Romanian) come from the skin's font when it has
  them and the skin's picture texture still has room once its pictures and Latin letters are in. Each set goes in
  whole or not at all, so a word never mixes two fonts, and a skin that is out of room loads as before. The skins
  that ship with Reborn carry only Latin letters in their font files; Classic's fonts are complete and get
  Cyrillic in all six sizes and Greek in five.
- **Wi-Fi Share showed files in the wrong folder** ([Y2Linux #152](https://github.com/SchulzCode/Y2Linux/issues/152)):
  the page switched folder at once and drew whichever list arrived. The player answers every request separately,
  so a large folder (Music) could answer after the folder opened next and appear under its name; Rename and Delete
  then acted on the wrong folder. The page now draws only the folder opened last. Files were never moved.
- **Better error reports**: the Sleep Timer writes down when it is set, which choice, and when it pauses or ends
  ([Y2Reborn #208](https://github.com/SchulzCode/Y2Reborn/issues/208)); the USB connection keeps its last 12 changes
  (set up, connected, lost and why, cable states) for a report sent after a transfer broke
  ([Y2Linux #117](https://github.com/SchulzCode/Y2Linux/issues/117)).

## How it was tested

- **Tests**: the platform's full check, Reborn's tests and the 583 tests of the release images passed. New tests:
  a skin script fits whole or leaves no trace; the device tree's video memory area (size, place below high memory,
  shared with page cache) is a reviewed region; the USB change list records a lost connection and keeps only the
  last 12 entries.
- **On the developer's player** (build 295, installed by over-the-air update, Verified):
  - The kernel reserved the area at 0xa0000000 (128 MiB, low memory).
  - The same test as on 9.3.42: reading 520 MB of files filled the memory (13 MB free, no free 4 MB piece left, the
    video area lent entirely to file copies). On 9.3.42 the 1080p test film then fell back to the processor
    ("refused at configure: Cannot allocate memory"); on 9.3.43 it played on the video chip, the sound clock exact
    (15 069 ms in 15 039 ms). 29 pictures were dropped at the start while the area was cleared.
  - Music played normally (no dropouts or errors), the USB change list showed the connection set up and connected.
- **Not tested on the player**: emoji in titles, a Cyrillic title in a skin and the time a skin takes to load with
  the extra letters (about 11 ms for Classic on a PC), Wi-Fi Share from a phone, sleep and the overnight battery
  with the new memory area.

## Updating

Settings → System → Software Update → **Update Now**. Your music, playlists, settings, Wi-Fi networks and Bluetooth
pairings stay. **Restore Previous System** (Settings → System → About, tap Version seven times, then Diagnostics) goes
back to the version you had.

## Known issues

- In some films the sound position runs ahead of the clock (in one report 119 s of sound in 105 s), and the picture
  follows it; it depends on the file ([Y2Linux #145](https://github.com/SchulzCode/Y2Linux/issues/145), second part).
- The first second of a film can drop pictures while the video area is cleared.
- Videos larger than 1920 × 1080 are too much for the player.
- Everything listed for [Beta 9.3.42](Y2-LINUX-1.0-BETA-9.3.42.md#known-issues) still applies.

## Technical appendix

- Video memory: `CONFIG_COMPACTION`, `CONFIG_CMA`, `CONFIG_DMA_CMA` with `CONFIG_CMA_SIZE_MBYTES=0`; the default CMA
  area is the DT node `/reserved-memory/linux,cma` (`shared-dma-pool`, `reusable`, 128 MiB, `alloc-ranges`
  0x90000000 + 0x18000000, in the normal and the recovery tree, reviewed by `tools/validation/dev_dtb.py`). A
  Kconfig-sized area would go to highmem (`mm/cma.c` prefers it), where `vdec.c`'s `page_address()` has no mapping.
  `dma_alloc_pages` → `dma_direct_alloc_pages` → `dma_alloc_contiguous` takes from it; the driver is unchanged.
  Report 0132bce1 (install 4ff97dff): `configure 960x720, 8 frames of 1059840 bytes: -12`, MemFree 12.8 MB,
  buddyinfo order 9/10 = 1/0. Commits Linux `43d1c749`, `7709a355`.
- Emoji and symbols: `reborn_graphics::FallbackFont`, `reborn-ui/src/clusters.rs`, rustybuzz 0.20.1; packages
  `y2-font-noto-emoji`, `-symbols`, `-symbols2` (google/fonts `5026800714d0`). Commits Linux `2c643413`, Reborn
  `049b809`.
- Skin scripts: `skin::atlas::EXTRA_SCRIPTS`, `extend`, `extend_all`, `roll_back`. Commit Reborn `9ba10ea`.
- Wi-Fi Share: `share/page.html` listing ticket. Commit Reborn `6852293`.
- Logs: Reborn subsystem `sleep_timer` (`set`, `paused`, `ended`), commit `243b0ab`; `usb-transfer.json` `changes`
  (`setup`, `views`, `bound`, `responder_exited`, `failed`, `cable`), commits Linux `77850b22`, Reborn `b21c787`.
- Images built from Linux `7709a355`, Reborn `7799be7`.
