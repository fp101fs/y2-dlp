# Y2Linux 1.0 Beta 9.3.48: a review of the player's screens: playlist moves, Storage, CJK lyrics and a lighter player

Release `1.0.0-beta.9.3.48`, Y2Reborn `1.0.0-beta.9.3.48`, kernel `6.18.56-y2linux-1.0.0-beta.9.3.48`, update
sequence 20500, root `2026.08-platform-v1.323`. GitHub release `baseline-300` (build 300). Previous release:
[Beta 9.3.47](Y2-LINUX-1.0-BETA-9.3.47.md).

This report is written for people who use the player. A short technical appendix is at the end. All of the changes
come from a review of Reborn's screens by a contributor, [jonasevcik](https://github.com/jonasevcik)
([Y2Reborn #240](https://github.com/SchulzCode/Y2Reborn/pull/240)); thank you.

## In one paragraph

Moving a song in a playlist can no longer carry over to the next playlist you open. The Storage page shows its
warnings on every look and its actions no longer run off the screen. Japanese, Chinese and Korean lyrics no longer
stay blank after browsing a large library. Reborn Light leaves films alone. And the player does less work on every
frame: Home, Now Playing, lists and a running scan redraw less and use less power.

## What changed

- **Playlists:** a song being moved ends with its page. Before, leaving the page with Play/Pause held, or by a
  button's command, left the move running: on the next playlist the wheel moved one of *its* songs and rewrote the
  file, or the player stopped on a shorter one. New Playlist… and Save Up Next as Playlist… no longer write other
  songs if a library scan finishes while you type the name. Moving a song no longer copies the whole playlist at
  every click of the wheel.
- **Reborn Light:** a film on Now Playing is left alone, as in skins (before, the letterbox turned grey and the
  subtitles near-black). Round artist pictures on Artists and Search get the focus row's colour at their corners.
- **Storage page:** with three or four actions the lower rows ran off the screen and the wheel could focus a row
  nobody could see; the actions now scroll like other settings lists. The page's warnings ("Storage Almost Full",
  "Storage Problem…") showed only in skins; they are now a banner on every look. "Checking Storage…" replaces an
  empty bar before the platform's first answer.
- **Skins:** an empty Audiobooks list with Cover Flow takes the same layouts as an empty Albums list; "1 stations"
  is "1 station" and counts get the thousands space; a translucent circle or pill 54 or 62 px across no longer has
  a darker 2 px cross; a `slice` that overflows is refused instead of drawing from outside its place in the
  texture; `gap`, `dim` and `charge` are now checked like every other field of a skin.
- **Japanese, Chinese and Korean lyrics:** after browsing a large library in those scripts the shared glyph page
  was full of small cells and a larger size such as Lyrics could not get room: its characters stayed blank and the
  player redrew every 34 ms without rest. A size with no room now takes over shelves nothing on screen uses, and a
  character with no room costs no drawing.
- **Thirteen smaller fixes** in menus, lists, search and Now Playing:
  - A genre's All Songs and Shuffle All tiles show no library-wide count line.
  - Select on an empty list without a Scan button no longer starts a scan.
  - The Quick Menu's Sleep Timer opens on the timer that is set (a quick Select no longer turns it off).
  - Play All on an artist plays the albums in the page's order.
  - The service menu's Software Update opens its own page.
  - The EQ icon and a skin's `eq` flag follow the EQ playback uses, including an imported headphone profile.
  - The wave and Cover Flow shelf recede with the screen when powering off.
  - A photo-like station logo no longer has a dark line on its right and bottom edges.
  - The search preview says "Playlist", not "Audiobook".
  - On a search's See All page, the Play All menu and Up Next show what was typed, not an internal marker.
  - The Play All song count is kept per search, not shared by all searches.
  - Search finds an album whose first track is a stale offline copy.
  - A button set to Up Next opens it on the song that is playing.
- **Less work on every frame:** Home and Now Playing no longer search the library for the playing song, or for an
  audiobook and a film, on every frame while music plays. While a scan, a Bluetooth connection or an update
  download runs, only a frame that draws a spinner asks for the next one, instead of every screen redrawing about
  29 times a second. Videos, book pages, Up Next, genre album grids, the Songs, Albums, Artists and Genres lists
  and Save Up Next as Playlist stop redoing per-frame or per-library-size work (a library of 120,000 songs was
  indexed again on the next open of Up Next; Save Up Next as Playlist took seconds for 5,000 queued songs).

## How it was tested

- **Tests**: the platform gate, Reborn's tests (`cargo fmt`, `clippy`, `test --workspace`, 384 in the interface
  crate) and the release image tests (583) passed, also after rebasing onto 9.3.47. Every fix has a test that
  failed before its commit. CJK lyrics were checked on the host with the real Noto Sans CJK font: after browsing
  about 16,000 Han characters at the list sizes, 0 of 100 lyric characters were drawn after 40 frames on 9.3.47
  and the loop kept asking for frames; now all 100 are drawn after 3 frames and it rests.
- **On a player**: the contributor tried a build of the branch on a player and checked it on its screen, except
  the CJK lyrics. This release image itself is **not tested on the player yet**.

## Updating

Settings → System → Software Update → **Update Now**. Your music, playlists, settings, Wi-Fi networks and Bluetooth
pairings stay. **Restore Previous System** (Settings → System → About, tap Version seven times, then Diagnostics) goes
back to the version you had.

## Known issues

- Everything listed for [Beta 9.3.47](Y2-LINUX-1.0-BETA-9.3.47.md#known-issues) still applies.

## Technical appendix

- Playlists: `Playlists::moving` is `(path, from, to)`; `Ui::moving_shown` ends a move unless its playlist's page
  is on screen and the file still has the song; `naming` keeps (place, source, path) of songs awaiting a name,
  `found_again` finds them after a rescan; `carry_moving` rotates the cached rows by one detent.
- Glyph cache: `Slot { key, used }` per cell; `repurpose` merges the stalest run of adjacent unused shelves;
  `full` per size class per frame; `waiting_helps` limits `pending()`; `atlas::bounds` / `coverage_within` split
  measuring from rasterising so a glyph without room costs no rasterising.
- Canvas: `far_corner` keeps the right and bottom corners of a snapped radius from overlapping.
- Storage: banner (`BANNER` 40 px) over the cards; `Spacing::shown` and `ui.group_window` scroll the actions.
- Frame work: `home::home_shelves(tracks)` replaces `Settings::home_shelves`; caches `shelves`, `playing_index`,
  `video_rows`, `genre_totals`, dropped by `invalidate_catalog`; `spinner_drawn` limits redraws while `spinning`.
- Commits (Reborn): `fe7c624`, `1a24762`, `4ec5751`, `f0a2018`, `d22e507`, `58b73ef`, `d7bcc65`, `6c0d1a6`.
  Images built from Linux `a7a0f532`, Reborn `0de643c`.
