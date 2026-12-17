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
    theme::{color, fade, HEIGHT, WIDTH},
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

/// Draw one cover into `corners` with each corner's light (`light`, 0..1); returns its quad.
#[allow(clippy::too_many_arguments)]
fn cover(
    c: &mut Canvas,
    ui: &Ui,
    tracks: &[Track],
    (index, row): (usize, &Item),
    focused: bool,
    corners: [[f32; 2]; 4],
    light: [f32; 4],
    alpha: f32,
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
            [dim, dim, dim * foot, dim * foot],
            alpha,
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
const CELL: f32 = 96.;
const GAP_X: f32 = 14.;
const GAP_Y: f32 = 8.;
const WALL_TOP: f32 = 46.;
/// How much the focused cover grows, and how far it pushes its neighbours.
const GROW: f32 = 0.4;
const PUSH: f32 = 14.;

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
        let [mut x, mut y] = cell_centre(*index, top);
        if y < WALL_TOP - CELL || y > HEIGHT + CELL {
            continue;
        }
        // The ripple: pushed away from a growing cover, less the further it is.
        for (src, g) in &sources {
            if src == index || *g <= 0. {
                continue;
            }
            let [sx, sy] = cell_centre(*src, top);
            let (dx, dy) = (x - sx, y - sy);
            let dist = (dx * dx + dy * dy).sqrt().max(1.);
            let k = g * PUSH * (-(dist - CELL) / 160.).exp().min(1.);
            x += dx / dist * k;
            // Never up under the status bar.
            y = (y + dy / dist * k).max(WALL_TOP + CELL / 2. - 4.);
        }
        let g = grown(*index);
        let size = CELL * (1. + GROW * g);
        let mut corners = box_corners(x - size / 2., y - size / 2., size);
        if let (Some(t), true) = (s.landing, *index == s.focus) {
            let (px, py, ps) = PAGE_COVER;
            corners = lerp_corners(box_corners(px, py, ps), corners, t);
        }
        placed.push((g, *index, corners, size));
    }
    // The grown cover over its neighbours.
    placed.sort_by(|a, b| a.0.total_cmp(&b.0));
    let mut focus_at = None;
    for (g, index, corners, size) in placed {
        let Some((_, row)) = list.iter().find(|(i, _)| *i == index) else {
            continue;
        };
        let focused = index == s.focus;
        let alpha = if focused { 1. } else { fade_in };
        if g > 0.05 {
            // Its shadow on the wall.
            let [tl, _, br, _] = corners;
            let off = 6. * g;
            c.rrect(
                tl[0] + off,
                tl[1] + off,
                br[0] - tl[0],
                br[1] - tl[1],
                6.,
                0x0000_0060,
            );
        }
        let light = 0.72 + 0.28 * g;
        let at = cover(
            c,
            ui,
            tracks,
            (index, row),
            focused,
            corners,
            [light; 4],
            alpha,
        );
        if focused {
            focus_at = Some(at);
            // Its name on a band across the foot of the grown cover.
            if g > 0.6 && !c.skin_captions {
                let [tl, _, br, _] = corners;
                let band = 40.;
                c.rect(tl[0], br[1] - band, size, band, 0x0000_00B0);
                if let Some([title, artist, _]) = captions(ui, m, tracks) {
                    let line = text::fit(Face::S15, &title, size - 12.);
                    c.text_center(
                        (tl[0] + br[0]) / 2.,
                        br[1] - band + 14. + Face::S15.mid_offset(),
                        &line,
                        Face::S15,
                        fade(color::TEXT, (g - 0.6) / 0.4),
                    );
                    let line = text::fit(Face::R11, &artist, size - 12.);
                    c.text_center(
                        (tl[0] + br[0]) / 2.,
                        br[1] - 11. + Face::R11.mid_offset(),
                        &line,
                        Face::R11,
                        fade(color::MUTED, (g - 0.6) / 0.4),
                    );
                }
            }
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

pub fn tunnel(c: &mut Canvas, ui: &Ui, m: &AppModel, tracks: &[Track], interactive: bool) {
    let s = begin(c, ui, m, tracks);
    let fade_in = s.landing.unwrap_or(1.);
    // The far end glows faintly.
    let ([vx, vy], _, _) = tunnel_place(AHEAD);
    c.glow(vx, vy, 150., 110., crate::theme::alpha(ui.accent(), 0x22));
    let base = s.pos.floor() as i64;
    // Ahead of what shows, so the thumbs load before they come into view.
    let list = rows(ui, m, tracks, base - 1, base + AHEAD as i64 + 3);
    let year = |row: &Item| row.art.and_then(|a| tracks.get(a)).map_or(0, |t| t.year);
    let mut focus_at = None;
    for (n, (index, row)) in list.iter().enumerate().rev() {
        let d = *index as f32 - s.pos;
        if d <= -1. / 1.6 || d > AHEAD {
            continue;
        }
        let ([x, y], size, shown) = tunnel_place(d);
        // Where the year changes, it floats past beside the cover.
        let y_now = year(row);
        let y_before = n.checked_sub(1).map(|p| year(&list[p].1));
        if y_now != 0 && y_before.is_some_and(|b| b != y_now) && d > -0.3 {
            let face = if size > 110. {
                Face::S25
            } else if size > 60. {
                Face::S20
            } else {
                Face::R15
            };
            let side = if x < TUNNEL_X { 1. } else { -1. };
            let tx = x + side * (size / 2. + 34.);
            c.text_mid_center(
                tx,
                y - size / 2. - 6.,
                &y_now.to_string(),
                face,
                fade(ui.accent(), shown * fade_in * 0.9),
            );
        }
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
            [light; 4],
            alpha,
        );
        if focused {
            focus_at = Some(at);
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
            let size = CELL * (1. + GROW);
            box_corners(WIDTH / 2. - size / 2., 150. - size / 2., size)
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
        assert!(y0 - CELL / 2. >= WALL_TOP - 0.01 && y8 + CELL / 2. <= HEIGHT);
    }
}
