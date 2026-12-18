//! Artists as bubbles (Customize > Artists View > Bubbles): soft light-blue rings rise from the
//! bottom, each with a round picture of the artist inside (Reborn has no artist photos: the
//! cover the Artists list already shows, an album of theirs with one). They drift on slow sine
//! waves and wobble a little, in A-to-Z order, so a turn of the wheel always means "next
//! artist"; the focused bubble comes to the middle, grows, glows and calms. Select pops it:
//! the ring bursts into droplets and the artist's page grows out of it; Back floats the bubble
//! up again.
use crate::{
    canvas::Canvas,
    components::art_key,
    text::{self, Face},
    theme::{color, fade, WIDTH},
    views_albums::{begin, rows},
    views_coverflow::{cover_look, warp},
    Item, Ui,
};
use reborn_core::{AppModel, Screen, Track};
use reborn_graphics::{Tex, CROP_UNIT};
use std::{sync::OnceLock, time::Instant};

const RING: u32 = 0xA8DCFFFF;
const FOCUS_SIZE: f32 = 112.;
/// The focused bubble's middle, and how far apart the bubbles rise.
const MIDDLE: [f32; 2] = [240., 162.];
const SPACING: f32 = 48.;
/// The bubbles keep between the status bar and the focused artist's name at the foot.
const TOP: f32 = 42.;
const BOTTOM: f32 = 294.;
/// How far either side of the focused one they show (they fade out over the last stretch).
const REACH: f32 = 3.2;
/// The lanes the bubbles rise in, by their place in the list: alternate sides, near and far.
const LANES: [f32; 4] = [-1.55, 1.55, -0.85, 0.85];
const LANE: f32 = 108.;
/// Slices of a round picture (each a strip of the cover between two chords).
const SLICES: usize = 24;

fn clock() -> f32 {
    static START: OnceLock<Instant> = OnceLock::new();
    START.get_or_init(Instant::now).elapsed().as_secs_f32()
}

/// A bubble's own look: its size when not focused (54-74) and where its waves start.
fn character(index: usize) -> (f32, f32) {
    let h = (index as u32).wrapping_mul(2_654_435_761);
    (
        54. + (h % 21) as f32,
        (h >> 8) as f32 % std::f32::consts::TAU,
    )
}

/// The bubble `d` places after the focused one: its middle and diameter at time `t`, and how
/// focused it is (1 in the middle, 0 a place away).
fn place(index: usize, d: f32, t: f32) -> ([f32; 2], f32, f32) {
    let (own, phase) = character(index);
    let focus = (1. - d.abs()).max(0.);
    let lane = LANES[index % LANES.len()];
    // Wandering left and right on its own slow wave; the focused one calms.
    let sway = (t * 0.55 + phase).sin() * 16. * (1. - 0.75 * focus);
    let x = MIDDLE[0] + lane * LANE * d.abs().min(1.) + sway;
    let wobble = 1. + (t * 1.7 + phase).sin() * 0.025;
    let size = (own + (FOCUS_SIZE - own) * focus) * wobble;
    let r = size / 2.;
    // Rising on its own slow wave too, but never up under the status bar, down into the name
    // or off the sides.
    let y = MIDDLE[1] + d * SPACING + (t * 0.8 + phase).cos() * 5.;
    let y = y.clamp(TOP + r, BOTTOM - r);
    let x = x.clamp(r + 2., WIDTH - r - 2.);
    ([x, y], size, focus)
}

/// A round picture: `tex` cut into strips between chords of the circle, each showing its own
/// rows of the picture (a crop for covers, the matching part of a skin picture), so no corner
/// shows and nothing needs masking. Each strip's rows are squeezed into its chords, which bends
/// the picture a little toward the rim, as seen through a bubble.
fn round_picture(c: &mut Canvas, tex: Tex, src: [u16; 4], centre: [f32; 2], r: f32, tint: u32) {
    let crop = matches!(tex, Tex::Thumb(_) | Tex::CollectionArt | Tex::Art);
    for i in 0..SLICES {
        let (v0, v1) = (i as f32 / SLICES as f32, (i + 1) as f32 / SLICES as f32);
        let half = |v: f32| {
            let y = v * 2. - 1.;
            (1. - y * y).max(0.).sqrt()
        };
        let (w0, w1) = (half(v0), half(v1));
        let w = w0.max(w1);
        let (y0, y1) = (centre[1] - r + v0 * 2. * r, centre[1] - r + v1 * 2. * r);
        let corners = [
            [centre[0] - w0 * r, y0],
            [centre[0] + w0 * r, y0],
            [centre[0] + w1 * r, y1],
            [centre[0] - w1 * r, y1],
        ];
        // The part of the picture under the strip: its rows, and the width of its wider chord.
        let (u0, u1) = ((1. - w) / 2., (1. + w) / 2.);
        let part = if crop {
            let unit = |f: f32| (f * CROP_UNIT).round() as u16;
            [
                unit(u0),
                unit(v0),
                unit(u1 - u0).max(1),
                unit(v1 - v0).max(1),
            ]
        } else if tex == Tex::Skin {
            let at = |o: u16, len: u16, f: f32| o + (f32::from(len) * f).round() as u16;
            let (x0, x1) = (at(src[0], src[2], u0), at(src[0], src[2], u1));
            let (y0, y1) = (at(src[1], src[3], v0), at(src[1], src[3], v1));
            [x0, y0, (x1 - x0).max(1), (y1 - y0).max(1)]
        } else {
            src
        };
        c.draw.push(warp(tex, part, corners, [tint; 4]));
    }
}

/// Where a bubble floats: its centre and size, how far it has grown into focus (0..1) and its
/// opacity.
#[derive(Clone, Copy)]
struct BubbleAt {
    centre: [f32; 2],
    size: f32,
    focus: f32,
    alpha: f32,
}

/// A bubble: its picture, the ring, a highlight, and (focused) a glow.
fn bubble(
    c: &mut Canvas,
    ui: &Ui,
    tracks: &[Track],
    (index, row): (usize, &Item),
    focused: bool,
    BubbleAt {
        centre,
        size,
        focus,
        alpha,
    }: BubbleAt,
) -> usize {
    let r = size / 2.;
    let [x, y] = centre;
    let a = (255. * alpha.clamp(0., 1.)).round() as u8;
    if focus > 0. {
        c.glow(
            x,
            y,
            r * 1.5,
            r * 1.5,
            crate::theme::alpha(RING, (70. * focus * alpha) as u8),
        );
    }
    let at = c.draw.len();
    let (tex, src, tint) = cover_look(ui, row, tracks, index, focused, 0.82 + 0.18 * focus, a);
    round_picture(c, tex, src, centre, r - 2., tint);
    c.ring(
        x,
        y,
        r,
        2. + focus,
        crate::theme::alpha(RING, (200. * alpha) as u8),
    );
    // A shine on the upper left, as on a soap bubble.
    c.arc(
        x - r * 0.18,
        y - r * 0.18,
        r * 0.62,
        0.12,
        crate::theme::alpha(0xFFFFFFFF, (110. * alpha) as u8),
    );
    at
}

pub fn artists(c: &mut Canvas, ui: &Ui, m: &AppModel, tracks: &[Track], interactive: bool) {
    let s = begin(c, ui, m, tracks);
    let t = if ui.motion_fixed { 0. } else { clock() };
    let fade_in = s.landing.unwrap_or(1.);
    let base = s.pos.floor() as i64;
    let list = rows(ui, m, tracks, base - 4, base + 5);
    // The far ones first, the focused one on top.
    let mut order: Vec<(usize, &Item, f32)> = list
        .iter()
        .map(|(i, r)| (*i, r, *i as f32 - s.pos))
        .collect();
    order.sort_by(|a, b| b.2.abs().total_cmp(&a.2.abs()));
    let mut focus_at = None;
    for (index, row, d) in order {
        let ([x, mut y], size, focus) = place(index, d, t);
        // Out at the top, in from the bottom.
        let mut alpha = (1. - (d.abs() - (REACH - 0.8)).max(0.) / 0.8).clamp(0., 1.);
        let focused = index == s.focus;
        if let Some(p) = s.landing {
            // Back from the artist: the bubble floats up into place, the others come back.
            if focused {
                y = (y + (1. - p) * 140.).min(BOTTOM - size / 2.);
            } else {
                alpha *= p;
            }
        }
        if alpha <= 0. {
            continue;
        }
        let at = bubble(
            c,
            ui,
            tracks,
            (index, row),
            focused,
            BubbleAt {
                centre: [x, y],
                size,
                focus,
                alpha,
            },
        );
        if focused {
            focus_at = Some(at);
            // The name in the band at the foot, under every bubble.
            let label = text::fit(Face::S20, &row.label, 440.);
            let below = BOTTOM + 18.;
            let x = MIDDLE[0];
            c.text_center(
                x,
                below + Face::S20.mid_offset(),
                &label,
                Face::S20,
                fade(color::TEXT, focus * fade_in),
            );
            let more = text::fit(Face::R13, &row.secondary, 440.);
            c.text_center(
                x,
                below + 22. + Face::R13.mid_offset(),
                &more,
                Face::R13,
                fade(color::MUTED, focus * fade_in),
            );
        }
    }
    if interactive {
        if let Some(at) = focus_at {
            c.mark_focus(at);
        }
    }
    if !ui.motion_fixed {
        // They drift for as long as they show, a step every 34 ms (≈30 fps, the calm frame gap).
        c.frame_in(std::time::Duration::from_millis(34));
    }
    if let Some((i, track)) = ui
        .row_at(m, tracks, s.focus)
        .and_then(|r| r.art)
        .and_then(|a| tracks.get(a).map(|t| (a, t)))
    {
        ui.request_cover(art_key(track), i);
    }
    if m.screen == Screen::Artists {
        crate::views_library::letter_bubble(c, ui, m, tracks, s.focus);
    }
}

/// The artist's page in its first moments after Select: the bubble's ring bursts into droplets
/// that fly apart and fade, the picture swells to fill the screen and fades, and the page (the
/// quads from `start`) rises and fades in under it.
pub(crate) fn pop(
    c: &mut Canvas,
    ui: &Ui,
    m: &AppModel,
    tracks: &[Track],
    start: usize,
    eased: f32,
) {
    // The time itself (the flight's progress is eased out): the burst takes the first half, the
    // page comes in over the second.
    let t = 1. - (1. - eased.clamp(0., 1.)).cbrt();
    let page = ((t - 0.4) / 0.6).clamp(0., 1.);
    let page = page * page * (3. - 2. * page);
    let rest = c.draw.len();
    for q in &mut c.draw[start..rest] {
        q.y += (1. - page) * 24.;
        let a = ((q.color & 0xff) as f32 * page).round() as u32;
        q.color = q.color & !0xff | a;
        if let Some(w) = &mut q.warp {
            for p in &mut w.corners {
                p[1] += (1. - page) * 24.;
            }
        }
    }
    let [x, y] = MIDDLE;
    // The picture swells away.
    let head = tracks
        .iter()
        .enumerate()
        .find(|(_, tr)| crate::track_matches(tr, &m.navigation.filter));
    if let Some((_, track)) = head.filter(|(_, tr)| tr.artwork) {
        let key = art_key(track);
        if ui.thumb_resident(key) {
            let r = FOCUS_SIZE / 2. + page * 260.;
            let a = ((1. - page) * 230.) as u8;
            round_picture(
                c,
                Tex::Thumb(key),
                [0; 4],
                [x, y],
                r,
                crate::views_coverflow::gray(1., a),
            );
        }
    }
    // The ring bursts: a quick swell, then it breaks into droplets that fly out and fade.
    let burst = (t / 0.55).min(1.);
    let swell = (burst / 0.25).min(1.);
    let r = FOCUS_SIZE / 2. * (1. + swell * 0.12 + burst * 0.35);
    let fade_out = ((1. - burst) * 235.) as u8;
    if fade_out > 0 {
        if burst < 0.3 {
            // Whole for a moment, stretched thin.
            c.ring(
                x,
                y,
                r,
                3. - swell * 2.,
                crate::theme::alpha(RING, fade_out),
            );
        }
        for k in 0..14 {
            let a = k as f32 / 14. * std::f32::consts::TAU + 0.3;
            let fly = ((burst - 0.2) / 0.8).max(0.);
            let dist = r + fly * (50. + (k % 3) as f32 * 14.);
            let size = 4.5 * (1. - fly) + 1.;
            c.disc(
                x + a.cos() * dist,
                y + a.sin() * dist,
                size,
                crate::theme::alpha(RING, fade_out),
            );
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn bubbles_rise_in_order_and_the_focused_one_is_largest_in_the_middle() {
        let ([x, y], size, focus) = place(4, 0., 0.);
        assert!((size - FOCUS_SIZE).abs() < FOCUS_SIZE * 0.03 && focus == 1.);
        assert!((x - MIDDLE[0]).abs() < 8. && (y - MIDDLE[1]).abs() < 6.);
        // The next artist waits below, the one before has risen above.
        let (next, s_next, _) = place(5, 1., 0.);
        let (prev, _, _) = place(3, -1., 0.);
        assert!(next[1] > y && prev[1] < y);
        assert!(s_next < size);
        // One after another they stand on alternate sides.
        let (after, _, _) = place(6, 2., 0.);
        assert!((next[0] - MIDDLE[0]).signum() != (after[0] - MIDDLE[0]).signum());
        assert!(prev[0] != x);
        // Sizes keep to 54-112.
        for i in 0..50 {
            let (own, _) = character(i);
            assert!((54. ..=74.).contains(&own));
        }
    }

    #[test]
    fn every_bubble_stays_under_the_status_bar_and_on_the_screen() {
        // Every place a bubble shows at, at every moment of its drift.
        let mut shown = 0;
        for k in 0..40 {
            let t = k as f32 * 0.37;
            for index in 0..12 {
                let d = index as f32 - 5. + (k % 4) as f32 * 0.25;
                if d.abs() >= REACH {
                    continue;
                }
                let ([x, y], size, _) = place(index, d, t);
                let r = size / 2.;
                assert!(
                    y - r >= TOP - 0.01 && y + r <= BOTTOM + 0.01,
                    "{index} {d}: {y} {r}"
                );
                assert!(x - r >= 0. && x + r <= WIDTH, "{index} {d}: {x} {r}");
                if k == 0 {
                    shown += 1;
                }
            }
        }
        assert!(shown >= 6, "a few at once: {shown}");
        const { assert!(TOP >= 40.) };
    }

    #[test]
    fn the_pop_bursts_before_the_page_takes_over() {
        use crate::flow::{Transition, TransitionKind, POP_MS};
        let t0 = Instant::now();
        let flight = Transition {
            kind: TransitionKind::Open,
            start: t0,
            ms: POP_MS,
        };
        assert!((350. ..=450.).contains(&POP_MS));
        // A third of the way in, the page is still mostly hidden and the burst is under way.
        let eased = flight
            .progress(t0 + std::time::Duration::from_millis(140))
            .unwrap();
        let t = 1. - (1. - eased).cbrt();
        assert!(
            (t - 140. / POP_MS).abs() < 0.01,
            "the pop runs on the plain time"
        );
        let ui = Ui::default();
        let m = AppModel::default();
        let mut c = Canvas::new();
        c.rect(0., 0., 10., 10., 0xFFFFFFFF);
        pop(&mut c, &ui, &m, &[], 0, eased);
        assert!(
            c.draw[0].color & 0xFF < 0x40,
            "the page waits for the burst"
        );
        assert!(c.draw.len() > 5, "droplets fly");
    }

    #[test]
    fn a_round_picture_is_strips_inside_its_circle() {
        let mut c = Canvas::new();
        let before = c.draw.len();
        round_picture(&mut c, Tex::Thumb(7), [0; 4], [100., 100.], 50., 0xFFFFFFFF);
        let strips = &c.draw[before..];
        assert_eq!(strips.len(), SLICES);
        for q in strips {
            let w = q.warp.expect("warped");
            for [px, py] in w.corners {
                assert!((50. ..=150.).contains(&px) && (50. ..=150.).contains(&py));
            }
            // Each strip shows its own rows of the cover.
            assert!(q.src[3] > 0 && u32::from(q.src[1]) + u32::from(q.src[3]) <= 4097);
        }
        // The middle strips are wider than the top one.
        let width = |q: &reborn_graphics::Quad| {
            let w = q.warp.unwrap();
            w.corners[1][0] - w.corners[0][0]
        };
        assert!(width(&strips[SLICES / 2]) > width(&strips[0]) * 2.);
    }
}
