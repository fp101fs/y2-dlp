//! The album views beside Cover Flow (Customize > Album View): Crate, Wall and Tunnel. Each
//! draws the same list as Cover Flow from the same eased position (`Ui::flow_position`), so
//! the wheel, Select, Back and the letters behave as there; only the picture differs.
//!
//! - **Crate**: record sleeves standing in a wooden crate seen from above the front. The
//!   focused sleeve leans toward you; the ones behind stand upright, their tops showing; each
//!   click tips the next one forward and the one before falls away into the crate.
//! - **Wall**: four covers across, three rows. The focused one grows and its neighbours ease
//!   outward, a ripple; the wall scrolls a row at a time.
//! - **Tunnel**: the covers fly toward you down a winding tunnel, far ones fading into the
//!   dark; where the year changes it floats past at the side.
use crate::{
    canvas::Canvas,
    components::{self, art_key},
    flow::TransitionKind,
    screens::screen_title,
    text::{self, Face},
    theme::{color, fade, WIDTH},
    views_coverflow::{box_corners, captions, cover_look, lerp_corners, warp, PAGE_COVER},
    Item, Ui,
};
use reborn_core::{AlbumView, AppModel, Screen, Track};
use reborn_graphics::Tex;

/// One frame's place in the list.
pub(crate) struct Scene {
    pub focus: usize,
    /// The eased position (fractional index) the picture is drawn at.
    pub pos: f32,
    /// Back from the album page: 0..1 while the cover lands and the rest fades in.
    pub landing: Option<f32>,
}

pub(crate) fn begin(c: &mut Canvas, ui: &Ui, m: &AppModel, tracks: &[Track]) -> Scene {
    let count = ui.row_count(m, tracks);
    let focus = m.navigation.focus.min(count.saturating_sub(1));
    let title = match count {
        0 => screen_title(m),
        _ => format!("{} · {} of {count}", screen_title(m), focus + 1),
    };
    components::status_bar(c, ui, m, &title, true);
    let pos = ui
        .flow_position(m, focus)
        .clamp(0., count.saturating_sub(1) as f32);
    let landing = ui
        .transition_progress()
        .filter(|(kind, _)| *kind == TransitionKind::Close)
        .map(|(_, t)| t);
    Scene {
        focus,
        pos,
        landing,
    }
}

/// The rows `first..=last` (clamped to the list) with their indices.
pub(crate) fn rows(
    ui: &Ui,
    m: &AppModel,
    tracks: &[Track],
    first: i64,
    last: i64,
) -> Vec<(usize, Item)> {
    let count = ui.row_count(m, tracks) as i64;
    let (first, last) = (first.max(0), last.min(count - 1));
    if last < first {
        return vec![];
    }
    let first = first as usize;
    ui.visible_rows(m, tracks, first, last as usize + 1 - first)
        .into_iter()
        .enumerate()
        .map(|(i, r)| (first + i, r))
        .collect()
}

/// RGB scaled by `k` (0..1), alpha kept: a corner in shadow.
pub(crate) fn shade(rgba: u32, k: f32) -> u32 {
    let k = k.clamp(0., 1.);
    let ch = |shift: u32| ((((rgba >> shift) & 0xff) as f32 * k).round() as u32) << shift;
    ch(24) | ch(16) | ch(8) | (rgba & 0xff)
}

/// How a cover shows: each corner's light (0..1) and its opacity.
#[derive(Clone, Copy)]
struct Shown {
    light: [f32; 4],
    alpha: f32,
}

/// Draw one cover into `corners`, lit and faded as `shown` says; returns its quad.
fn cover(
    c: &mut Canvas,
    ui: &Ui,
    tracks: &[Track],
    (index, row): (usize, &Item),
    focused: bool,
    corners: [[f32; 2]; 4],
    Shown { light, alpha }: Shown,
) -> usize {
    let a = (255. * alpha.clamp(0., 1.)).round() as u8;
    let (tex, src, tint) = cover_look(ui, row, tracks, index, focused, 1., a);
    let at = c.draw.len();
    c.draw.push(warp(
        tex,
        src,
        corners,
        [
            shade(tint, light[0]),
            shade(tint, light[1]),
            shade(tint, light[2]),
            shade(tint, light[3]),
        ],
    ));
    at
}

/// The focused album's sharp cover once it rests, and the letter on a fast spin (as Cover Flow).
fn finish(
    c: &mut Canvas,
    ui: &Ui,
    m: &AppModel,
    tracks: &[Track],
    s: &Scene,
    at: Option<usize>,
    interactive: bool,
) {
    if interactive {
        if let Some(at) = at {
            c.mark_focus(at);
        }
    }
    if let Some((i, t)) = ui
        .row_at(m, tracks, s.focus)
        .and_then(|r| r.art)
        .and_then(|a| tracks.get(a).map(|t| (a, t)))
    {
        ui.request_cover(art_key(t), i);
    }
    if m.screen == Screen::Albums {
        crate::views_library::letter_bubble(c, ui, m, tracks, s.focus);
    }
}

/// The focused album's title, artist and detail, centred at `x` from `top`, fading by `shown`.
fn caption_lines(
    c: &mut Canvas,
    ui: &Ui,
    m: &AppModel,
    tracks: &[Track],
    x: f32,
    top: f32,
    shown: f32,
) {
    if c.skin_captions {
        c.flow_caption = Some((x - WIDTH / 2., shown));
        return;
    }
    if let Some([title, artist, detail]) = captions(ui, m, tracks) {
        for (y, line, face, colour) in [
            (top, title, Face::S20, color::TEXT),
            (top + 26., artist, Face::R15, color::MUTED),
            (top + 48., detail, Face::R13, color::DIM),
        ] {
            let line = text::fit(face, &line, 440.);
            c.text_center(x, y + face.mid_offset(), &line, face, fade(colour, shown));
        }
    }
}

// ---------------------------------------------------------------------------------- Crate

/// The crate seen from above its front: a camera at `EYE` looking at `AIM`.
const EYE: [f32; 3] = [0., 330., -330.];
const AIM: [f32; 3] = [0., 40., 150.];
const LENS: f32 = 560.;
const MID: [f32; 2] = [240., 150.];
/// A sleeve's edge, where the focused one stands, and the room each sleeve takes behind it.
const SLEEVE: f32 = 150.;
const FRONT_Z: f32 = 60.;
const GAP: f32 = 16.;
/// Lean (radians, forward negative): the ones behind, the focused one, one tipped past.
const LEAN_BACK: f32 = 0.10;
const LEAN_FOCUS: f32 = -0.30;
const LEAN_PAST: f32 = -0.5;
const SLEEVES_BEHIND: i64 = 10;
const WALL_H: f32 = 46.;
const WOOD: u32 = 0x6B4A_2EFF;
const WOOD_DARK: u32 = 0x4A32_1FFF;

fn crate_project(p: [f32; 3]) -> [f32; 2] {
    let (fy, fz) = (AIM[1] - EYE[1], AIM[2] - EYE[2]);
    let n = (fy * fy + fz * fz).sqrt();
    let (fy, fz) = (fy / n, fz / n);
    let v = [p[0] - EYE[0], p[1] - EYE[1], p[2] - EYE[2]];
    let z = v[1] * fy + v[2] * fz;
    let y = v[1] * fz - v[2] * fy;
    [MID[0] + LENS * v[0] / z, MID[1] - LENS * y / z]
}

fn lean(d: f32) -> f32 {
    if d >= 1. {
        LEAN_BACK
    } else if d >= 0. {
        LEAN_FOCUS + (LEAN_BACK - LEAN_FOCUS) * d
    } else {
        LEAN_PAST + (LEAN_FOCUS - LEAN_PAST) * (d + 1.).max(0.)
    }
}

/// The sleeve `d` places behind the focused one (negative: tipped past), raised by `lift`.
fn sleeve_corners(d: f32, lift: f32) -> [[f32; 2]; 4] {
    let a = lean(d);
    let z = FRONT_Z + if d >= 0. { d * GAP } else { d * 6. };
    let half = SLEEVE / 2.;
    let (top, zt) = (SLEEVE * a.cos() + lift, z + SLEEVE * a.sin());
    [
        crate_project([-half, top, zt]),
        crate_project([half, top, zt]),
        crate_project([half, lift, z]),
        crate_project([-half, lift, z]),
    ]
}

fn wood(c: &mut Canvas, corners: [[f32; 3]; 4], light: [f32; 4]) {
    let p = corners.map(crate_project);
    c.draw
        .push(warp(Tex::Solid, [0; 4], p, light.map(|k| shade(WOOD, k))));
}

pub fn crate_dig(c: &mut Canvas, ui: &Ui, m: &AppModel, tracks: &[Track], interactive: bool) {
    let s = begin(c, ui, m, tracks);
    let fade_in = s.landing.unwrap_or(1.);
    let w = SLEEVE / 2. + 14.;
    let back = FRONT_Z + GAP * (SLEEVES_BEHIND as f32 + 0.5);
    let front = FRONT_Z - 24.;
    // The crate's inner side walls, behind the sleeves.
    for x in [-w, w] {
        wood(
            c,
            [
                [x, -6., front],
                [x, -6., back],
                [x, WALL_H, back],
                [x, WALL_H, front],
            ],
            [0.55, 0.35, 0.35, 0.55],
        );
    }
    let base = s.pos.floor() as i64;
    let list = rows(ui, m, tracks, base - 1, base + SLEEVES_BEHIND);
    let mut focus_at = None;
    // Back to front.
    for (index, row) in list.iter().rev() {
        let d = *index as f32 - s.pos;
        if d <= -1. || d > SLEEVES_BEHIND as f32 {
            continue;
        }
        let focused = *index == s.focus;
        let mut corners = sleeve_corners(d, 0.);
        let mut alpha = if d < 0. { (1. + d).powi(2) } else { 1. };
        if let Some(t) = s.landing {
            if focused {
                let (x, y, size) = PAGE_COVER;
                corners = lerp_corners(box_corners(x, y, size), corners, t);
            } else {
                alpha *= t;
            }
        }
        // The ones behind sit in the shadow of the sleeves in front: dark at the foot.
        let dim = 1. - 0.06 * d.max(0.);
        let foot = if d > 0.5 { 0.45 } else { 0.8 };
        let at = cover(
            c,
            ui,
            tracks,
            (*index, row),
            focused,
            corners,
            Shown {
                light: [dim, dim, dim * foot, dim * foot],
                alpha,
            },
        );
        if focused {
            focus_at = Some(at);
        }
    }
    // The crate's front, over the sleeves' feet: two planks and their seam.
    wood(
        c,
        [
            [-w, -6., front],
            [w, -6., front],
            [w, WALL_H, front],
            [-w, WALL_H, front],
        ],
        [1., 1., 0.7, 0.7],
    );
    let seam = [
        crate_project([-w, WALL_H / 2. - 1., front]),
        crate_project([w, WALL_H / 2. - 1., front]),
        crate_project([w, WALL_H / 2. + 1., front]),
        crate_project([-w, WALL_H / 2. + 1., front]),
    ];
    c.draw.push(warp(Tex::Solid, [0; 4], seam, [WOOD_DARK; 4]));
    let shown = (1. - (s.focus as f32 - s.pos).abs().min(1.) * 0.6) * fade_in;
    caption_lines(c, ui, m, tracks, WIDTH / 2., 284., shown);
    finish(c, ui, m, tracks, &s, focus_at, interactive);
}

/// Crate's record sliding out of the opening sleeve, turning, behind the cover in flight to the
/// album page (drawn under the cover quads that start at `cover_at`).
pub(crate) fn disc_out(c: &mut Canvas, cover_at: usize, to: (f32, f32, f32), t: f32) {
    let (bx, by, bs) = PAGE_COVER;
    let from = (bx + bs / 2., by + bs / 2., bs * 0.46);
    let (x, y, r) = (
        from.0 + (to.0 - from.0) * t,
        from.1 + (to.1 - from.1) * t,
        from.2 + (to.2 - from.2) * t,
    );
    let mut disc = Canvas::new();
    disc.disc(x, y, r, 0x101014FF);
    disc.ring(x, y, r * 0.8, 1., 0x2A2A33FF);
    disc.ring(x, y, r * 0.6, 1., 0x2A2A33FF);
    disc.disc(x, y, r * 0.3, color::ACCENT);
    // A glint going round as it turns.
    disc.arc(x, y, r * 0.9, t * 1.5, 0xFFFFFF40);
    let quads = disc.finish();
    c.draw.splice(cover_at..cover_at, quads.into_iter().skip(1));
}

// ---------------------------------------------------------------------------------- Wall

const COLS: usize = 4;
const CELL: f32 = 80.;
const GAP_X: f32 = 18.;
const GAP_Y: f32 = 10.;
/// The grid's first row starts here, under the status bar; its three rows end at `WALL_BOTTOM`,
/// and the focused album's name sits in the band under it.
const WALL_TOP: f32 = 50.;
const WALL_BOTTOM: f32 = WALL_TOP + 3. * CELL + 2. * GAP_Y;
/// The status bar's foot: nothing of the wall reaches above it.
const WALL_CEILING: f32 = 42.;
/// How much the focused cover grows (in place), and how much its neighbours give way: they
/// shrink a little, never move. Every cover keeps its full light.
const GROW: f32 = 0.5;
const YIELD: f32 = 0.06;

fn cell_centre(index: usize, top_row: f32) -> [f32; 2] {
    let left = (WIDTH - COLS as f32 * CELL - (COLS - 1) as f32 * GAP_X) / 2.;
    let (col, row) = ((index % COLS) as f32, (index / COLS) as f32 - top_row);
    [
        left + col * (CELL + GAP_X) + CELL / 2.,
        WALL_TOP + row * (CELL + GAP_Y) + CELL / 2.,
    ]
}

/// The first row shown, fractional while the wall scrolls: the focused row stays in the middle
/// row where it can.
fn wall_top_row(pos: f32, count: usize) -> f32 {
    let rows = count.div_ceil(COLS).max(1) as f32;
    let row = (pos / COLS as f32).floor();
    (row - 1.).clamp(0., (rows - 3.).max(0.))
}

pub fn wall(c: &mut Canvas, ui: &Ui, m: &AppModel, tracks: &[Track], interactive: bool) {
    let s = begin(c, ui, m, tracks);
    let count = ui.row_count(m, tracks);
    let fade_in = s.landing.unwrap_or(1.);
    // The scroll eases with the position: the row the eased position is in.
    let top = {
        let a = wall_top_row(s.pos.floor(), count);
        let b = wall_top_row(s.pos.ceil(), count);
        a + (b - a) * s.pos.fract()
    };
    let first = (top.floor() as i64) * COLS as i64;
    let list = rows(ui, m, tracks, first - COLS as i64, first + 4 * COLS as i64);
    // How far each cover has grown: the eased position shares it between two neighbours.
    let grown = |index: usize| (1. - (index as f32 - s.pos).abs()).max(0.);
    let sources: Vec<(usize, f32)> = [s.pos.floor() as usize, s.pos.ceil() as usize]
        .into_iter()
        .filter(|i| *i < count)
        .map(|i| (i, grown(i)))
        .collect();
    let mut placed: Vec<(f32, usize, [[f32; 2]; 4], f32)> = vec![];
    for (index, _) in &list {
        let [x, mut y] = cell_centre(*index, top);
        if y < WALL_TOP - CELL || y > WALL_BOTTOM + CELL {
            continue;
        }
        // A neighbour of a growing cover gives way in place: a little smaller.
        let near: f32 = sources
            .iter()
            .filter(|(src, _)| src != index)
            .map(|(src, g)| {
                let [sx, sy] = cell_centre(*src, top);
                let cells = ((x - sx).abs() / (CELL + GAP_X)).max((y - sy).abs() / (CELL + GAP_Y));
                if cells < 1.5 {
                    *g
                } else {
                    0.
                }
            })
            .fold(0., f32::max);
        let g = grown(*index);
        let size = CELL * (1. + GROW * g - YIELD * near);
        // The grown cover stays on the wall: never up under the status bar or down into the band.
        let half = size / 2.;
        if g > 0. {
            y = y.max(WALL_CEILING + half).min(WALL_BOTTOM + 4. - half);
        }
        let mut corners = box_corners(x - half, y - half, size);
        if let (Some(t), true) = (s.landing, *index == s.focus) {
            let (px, py, ps) = PAGE_COVER;
            corners = lerp_corners(box_corners(px, py, ps), corners, t);
        }
        placed.push((g - near, *index, corners, size));
    }
    // The grown cover over its neighbours: drawn last.
    placed.sort_by(|a, b| a.0.total_cmp(&b.0));
    let mut focus_at = None;
    for (rank, index, corners, size) in placed {
        let Some((_, row)) = list.iter().find(|(i, _)| *i == index) else {
            continue;
        };
        let [tl, _, br, _] = corners;
        // Rows scrolling in or out fade as they leave the wall rather than cross the bars: gone
        // once a third of a cover is outside it.
        let overflow = (WALL_TOP - tl[1]).max(br[1] - WALL_BOTTOM) - 6.;
        let edge = (1. - overflow.max(0.) / (CELL / 3.)).clamp(0., 1.);
        if edge <= 0. {
            continue;
        }
        let g = rank.max(0.);
        let focused = index == s.focus;
        let alpha = if focused { 1. } else { fade_in } * edge;
        if g > 0.05 {
            // A soft shadow on the wall, a little below: it lifts off.
            components::cover_shadow(c, tl[0], tl[1] + 3. * g, size);
        }
        let at = cover(
            c,
            ui,
            tracks,
            (index, row),
            focused,
            corners,
            Shown {
                light: [1.; 4],
                alpha,
            },
        );
        if focused {
            focus_at = Some(at);
        }
    }
    // The focused album's name in the band under the grid, never over the art.
    if !c.skin_captions {
        let shown = (1. - (s.focus as f32 - s.pos).abs().min(1.)) * fade_in;
        if let Some([title, artist, _]) = captions(ui, m, tracks) {
            let line = text::fit(Face::S15, &title, 440.);
            c.text_center(
                WIDTH / 2.,
                WALL_BOTTOM + 17. + Face::S15.mid_offset(),
                &line,
                Face::S15,
                fade(color::TEXT, shown),
            );
            let line = text::fit(Face::R13, &artist, 440.);
            c.text_center(
                WIDTH / 2.,
                WALL_BOTTOM + 37. + Face::R13.mid_offset(),
                &line,
                Face::R13,
                fade(color::MUTED, shown),
            );
        }
    }
    if c.skin_captions {
        c.flow_caption = Some((0., fade_in));
    }
    finish(c, ui, m, tracks, &s, focus_at, interactive);
}

// ---------------------------------------------------------------------------------- Tunnel

const TUNNEL_F: f32 = 300.;
/// The depth between covers, the front cover's depth, and how far ahead the tunnel shows.
const STRIDE: f32 = 150.;
const TUNNEL_NEAR: f32 = 60.;
const AHEAD: f32 = 9.;
const TUNNEL_SIZE: f32 = 150.;
const TUNNEL_X: f32 = 240.;
const TUNNEL_Y: f32 = 128.;

/// Where the cover `d` places ahead of the front one is: its centre, size and how much of it
/// shows (far ones fade into the dark, the one flying past fades out).
fn tunnel_place(d: f32) -> ([f32; 2], f32, f32) {
    let z = TUNNEL_NEAR + d * STRIDE;
    let k = TUNNEL_F / (TUNNEL_F + z.max(-TUNNEL_F * 0.7));
    // The path winds round the tunnel: the next covers wait up and to the side of the front one,
    // further ones curl round toward the far end.
    let wx = (d * 0.8).sin() * 230.;
    let wy = 20. * (d * 0.8).cos() - 105. * d.clamp(0., 1.5) / 1.5;
    let at = [TUNNEL_X + wx * k, TUNNEL_Y + wy * k];
    let near = TUNNEL_F / (TUNNEL_F + TUNNEL_NEAR);
    let size = TUNNEL_SIZE * k / near;
    let shown = if d < 0. {
        (1. + d * 1.6).max(0.)
    } else {
        (1. - ((d - (AHEAD - 3.)) / 3.).max(0.)).max(0.)
    };
    (at, size, shown)
}

/// A year shown in the Tunnel, under its cover.
#[derive(Debug, Clone, PartialEq)]
struct YearLabel {
    index: usize,
    text: String,
    face: Face,
    x: f32,
    baseline: f32,
    shown: f32,
    /// Its box on the screen: left, top, right, bottom.
    rect: [f32; 4],
}

/// The years to show: on each cover where the year changes from the one before, under its
/// bottom-left corner, sized by the cover's depth and faded with it. Nearer ones win: a label
/// that would overlap one already placed, sit behind a nearer cover, reach up under the status
/// bar or off the screen, or sit over the captions is left out.
fn tunnel_years(list: &[(usize, Item)], tracks: &[Track], pos: f32) -> Vec<YearLabel> {
    let year = |row: &Item| row.art.and_then(|a| tracks.get(a)).map_or(0, |t| t.year);
    let mut wanted: Vec<(f32, YearLabel)> = vec![];
    for (n, (index, row)) in list.iter().enumerate() {
        let d = *index as f32 - pos;
        if d <= -0.3 || d > AHEAD {
            continue;
        }
        let y_now = year(row);
        let y_before = n.checked_sub(1).map(|p| year(&list[p].1));
        if y_now == 0 || !y_before.is_some_and(|b| b != y_now) {
            continue;
        }
        let ([x, y], size, shown) = tunnel_place(d);
        let face = if size > 100. {
            Face::S15
        } else if size > 55. {
            Face::R13
        } else if size > 30. {
            Face::R11
        } else {
            continue;
        };
        let text = y_now.to_string();
        let (left, below) = (x - size / 2., y + size / 2. + 3.);
        let height = face.px() + 2.;
        let width = text::width(face, &text);
        let rect = [left, below, left + width, below + height];
        // A nearer cover is drawn over it: rather than a digit peeking out, no label.
        let hidden = list.iter().any(|(other, _)| {
            let e = *other as f32 - pos;
            if e >= d || e <= -1. / 1.6 {
                return false;
            }
            let ([ox, oy], osize, oshown) = tunnel_place(e);
            let half = osize / 2.;
            oshown > 0.1
                && rect[0] < ox + half
                && rect[2] > ox - half
                && rect[1] < oy + half
                && rect[3] > oy - half
        });
        if hidden {
            continue;
        }
        let light = (1. - 0.09 * d.max(0.)).max(0.2);
        wanted.push((
            d,
            YearLabel {
                index: *index,
                text,
                face,
                x: left,
                baseline: below + height / 2. + face.mid_offset(),
                shown: shown * light,
                rect,
            },
        ));
    }
    wanted.sort_by(|a, b| a.0.abs().total_cmp(&b.0.abs()));
    let mut placed: Vec<YearLabel> = vec![];
    for (_, label) in wanted {
        let [l, t, r, b] = label.rect;
        let clear = placed.iter().all(|p| {
            let [pl, pt, pr, pb] = p.rect;
            r + 4. <= pl || l >= pr + 4. || b + 2. <= pt || t >= pb + 2.
        });
        // Not under the status bar, not off the screen, not into the captions below.
        if clear && t >= 40. && l >= 4. && r <= WIDTH - 4. && b <= 262. {
            placed.push(label);
        }
    }
    placed
}

pub fn tunnel(c: &mut Canvas, ui: &Ui, m: &AppModel, tracks: &[Track], interactive: bool) {
    let s = begin(c, ui, m, tracks);
    let fade_in = s.landing.unwrap_or(1.);
    // The far end glows faintly.
    let ([vx, vy], _, _) = tunnel_place(AHEAD);
    c.glow(vx, vy, 150., 110., crate::theme::alpha(ui.accent(), 0x22));
    let base = s.pos.floor() as i64;
    // Ahead of what shows, so the thumbs load before they come into view.
    let list = rows(ui, m, tracks, base - 1, base + AHEAD as i64 + 3);
    let labels = tunnel_years(&list, tracks, s.pos);
    let mut focus_at = None;
    for (index, row) in list.iter().rev() {
        let d = *index as f32 - s.pos;
        if d <= -1. / 1.6 || d > AHEAD {
            continue;
        }
        let ([x, y], size, shown) = tunnel_place(d);
        let focused = *index == s.focus;
        let mut corners = box_corners(x - size / 2., y - size / 2., size);
        let mut alpha = shown;
        if let Some(t) = s.landing {
            if focused {
                let (px, py, ps) = PAGE_COVER;
                corners = lerp_corners(box_corners(px, py, ps), corners, t);
                alpha = 1.;
            } else {
                alpha *= t;
            }
        }
        let light = (1. - 0.09 * d.max(0.)).max(0.2);
        let at = cover(
            c,
            ui,
            tracks,
            (*index, row),
            focused,
            corners,
            Shown {
                light: [light; 4],
                alpha,
            },
        );
        if focused {
            focus_at = Some(at);
        }
        // Where the year changes, a small label under the cover's bottom-left corner, as far
        // away as the cover and as dim (drawn with it, so nearer covers pass in front of it).
        if let Some(label) = labels.iter().find(|l| l.index == *index) {
            c.text(
                label.x,
                label.baseline,
                &label.text,
                label.face,
                fade(ui.accent(), label.shown * fade_in),
            );
        }
    }
    let shown = (1. - (s.focus as f32 - s.pos).abs().min(1.) * 0.8) * fade_in;
    caption_lines(c, ui, m, tracks, WIDTH / 2., 270., shown);
    finish(c, ui, m, tracks, &s, focus_at, interactive);
}

// ---------------------------------------------------------------------------------- flights

/// Where the focused cover stands at rest in `view`: the album page's cover flies from here.
pub(crate) fn focus_corners(view: AlbumView) -> [[f32; 2]; 4] {
    match view {
        // Lifted out of the crate first.
        AlbumView::Crate => sleeve_corners(0., 40.),
        AlbumView::Wall => {
            // Grown in place in the middle row.
            let size = CELL * (1. + GROW);
            let y = WALL_TOP + CELL + GAP_Y + CELL / 2.;
            box_corners(WIDTH / 2. - size / 2., y - size / 2., size)
        }
        AlbumView::Tunnel => {
            let ([x, y], size, _) = tunnel_place(0.);
            box_corners(x - size / 2., y - size / 2., size)
        }
        _ => crate::flow::cover_corners(0.),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::theme::HEIGHT;

    #[test]
    fn the_crate_tips_each_sleeve_forward_in_turn() {
        // Behind: upright and smaller, higher up; the focused one leans toward the viewer.
        let focus = sleeve_corners(0., 0.);
        let behind = sleeve_corners(1., 0.);
        let width = |c: [[f32; 2]; 4]| c[1][0] - c[0][0];
        assert!(width(focus) > width(behind));
        assert!(
            focus[0][1] > behind[0][1],
            "the sleeve behind shows above it"
        );
        assert!(lean(0.) < 0. && lean(2.) > 0. && lean(-1.) < lean(0.));
        // The lean eases continuously as the position glides.
        for i in 0..40 {
            let d = -1. + i as f32 * 0.05;
            assert!((lean(d) - lean(d + 0.05)).abs() < 0.05);
        }
        // Everything stays on the screen.
        for d in [-0.9, 0., 0.5, 1., 5., 10.] {
            for p in sleeve_corners(d, 0.) {
                assert!(
                    p[0] > 0. && p[0] < WIDTH && p[1] > 0. && p[1] < HEIGHT,
                    "{d}: {p:?}"
                );
            }
        }
    }

    #[test]
    fn the_tunnel_brings_covers_closer_and_fades_the_far_ones() {
        let (_, near, shown) = tunnel_place(0.);
        let (_, far, far_shown) = tunnel_place(AHEAD - 0.5);
        assert!((near - TUNNEL_SIZE).abs() < 0.01 && shown == 1.);
        assert!(far < near / 4. && far_shown < 0.5);
        let (_, past, past_shown) = tunnel_place(-0.5);
        assert!(
            past > near && past_shown < 0.5,
            "flying past, bigger and fading"
        );
    }

    #[test]
    fn the_wall_keeps_the_focused_row_in_the_middle() {
        assert_eq!(wall_top_row(0., 40), 0.);
        assert_eq!(wall_top_row(9., 40), 1.);
        assert_eq!(wall_top_row(39., 40), 7.);
        assert_eq!(wall_top_row(5., 6), 0., "a short list starts at the top");
        let [x0, y0] = cell_centre(0, 0.);
        let [x3, _] = cell_centre(3, 0.);
        assert!(x0 - CELL / 2. > 0. && x3 + CELL / 2. < WIDTH);
        let [_, y8] = cell_centre(8, 0.);
        assert!(y0 - CELL / 2. >= WALL_TOP - 0.01 && y8 + CELL / 2. <= WALL_BOTTOM + 0.01);
        // The captions' band fits under the grid.
        const { assert!(WALL_BOTTOM + 44. <= HEIGHT) };
    }

    /// Forty albums, one song each, the year changing every second album.
    fn albums(view: AlbumView) -> (Ui, AppModel) {
        let tracks: Vec<Track> = (0..40)
            .map(|i| Track {
                id: i,
                source_id: "internal".into(),
                title: format!("Song {i}"),
                artist: format!("Artist {i}"),
                album: format!("Album {i:02}"),
                album_artist: format!("Artist {i}"),
                year: 1980 + (i / 2) as u16,
                path: format!("/data/music/album{i}/song.flac").into(),
                filename: "song.flac".into(),
                duration_ms: 200_000,
                online: true,
                ..Default::default()
            })
            .collect();
        let mut m = AppModel {
            screen: Screen::Albums,
            ..Default::default()
        };
        m.library.tracks = tracks;
        m.sources = vec![reborn_core::Source {
            id: "internal".into(),
            kind: reborn_core::MediaSource::Internal,
            root: "/data/music".into(),
            online: true,
            mount: "internal".into(),
            mount_id: None,
        }];
        m.settings.album_view = view;
        let ui = Ui {
            motion_fixed: true,
            ..Default::default()
        };
        (ui, m)
    }

    #[test]
    fn the_wall_grows_the_focused_cover_in_place_and_keeps_the_rows_on_screen() {
        let (ui, mut m) = albums(AlbumView::Wall);
        let tracks = m.library.tracks.clone();
        for focus in [0usize, 5, 9, 39] {
            m.navigation.focus = focus;
            ui.normalize(&mut m, &tracks);
            let drawn = ui.draw(&m, &tracks, false);
            // Each cover's box on the screen: x, y, w, h from its corners.
            let covers: Vec<[f32; 4]> = drawn
                .iter()
                .filter_map(|q| q.warp.map(|w| w.corners))
                .map(|k| {
                    let xs = k.map(|p| p[0]);
                    let ys = k.map(|p| p[1]);
                    let x0 = xs.iter().copied().fold(f32::MAX, f32::min);
                    let y0 = ys.iter().copied().fold(f32::MAX, f32::min);
                    let x1 = xs.iter().copied().fold(f32::MIN, f32::max);
                    let y1 = ys.iter().copied().fold(f32::MIN, f32::max);
                    [x0, y0, x1 - x0, y1 - y0]
                })
                .filter(|b| b[2] > CELL * 0.5)
                .collect();
            assert!(covers.len() >= 4, "{focus}: {covers:?}");
            for b in &covers {
                assert!(b[1] >= WALL_CEILING - 0.5, "{focus}: {b:?}");
                assert!(b[1] + b[3] <= WALL_BOTTOM + 4.5, "{focus}: {b:?}");
            }
            // The largest is the focused one, half again a cell, and it is the last cover drawn.
            let biggest = covers.iter().map(|b| b[2]).fold(0., f32::max);
            assert!(
                (biggest - CELL * (1. + GROW)).abs() < 1.,
                "{focus}: {biggest}"
            );
            assert!(
                (covers.last().unwrap()[2] - biggest).abs() < 0.5,
                "drawn last"
            );
            // Neighbours keep their cells: never shoved, only a little smaller.
            for b in &covers {
                assert!(b[2] >= CELL * (1. - YIELD) - 0.5, "{focus}: {b:?}");
            }
        }
    }

    #[test]
    fn tunnel_years_sit_under_their_covers_apart_and_below_the_status_bar() {
        let (_, m) = albums(AlbumView::Tunnel);
        let tracks = m.library.tracks.clone();
        let list: Vec<(usize, Item)> = (0..40)
            .map(|i| {
                let mut item = Item::new("", "");
                item.art = Some(i);
                (i, item)
            })
            .collect();
        let mut seen = 0;
        for pos in [0., 0.5, 1., 2., 3., 4., 7.25] {
            let labels = tunnel_years(&list, &tracks, pos);
            seen += labels.len();
            for (k, a) in labels.iter().enumerate() {
                assert!(a.rect[1] >= 40., "{a:?}");
                let ([x, y], size, _) = tunnel_place(a.index as f32 - pos);
                assert!(
                    (a.x - (x - size / 2.)).abs() < 0.01,
                    "at its cover's left edge"
                );
                assert!(a.rect[1] >= y + size / 2., "under its cover");
                // No nearer cover, drawn over it, hides any of it.
                for (other, _) in &list {
                    let e = *other as f32 - pos;
                    let d = a.index as f32 - pos;
                    let ([ox, oy], osize, oshown) = tunnel_place(e);
                    let h = osize / 2.;
                    let overlaps = a.rect[0] < ox + h
                        && a.rect[2] > ox - h
                        && a.rect[1] < oy + h
                        && a.rect[3] > oy - h;
                    assert!(
                        e >= d || e <= -1. / 1.6 || oshown <= 0.1 || !overlaps,
                        "{a:?} behind cover {other}"
                    );
                }
                for b in &labels[k + 1..] {
                    let apart = a.rect[2] <= b.rect[0]
                        || b.rect[2] <= a.rect[0]
                        || a.rect[3] <= b.rect[1]
                        || b.rect[3] <= a.rect[1];
                    assert!(apart, "{a:?} {b:?}");
                }
            }
        }
        assert!(seen > 0, "some years show");
    }
}
