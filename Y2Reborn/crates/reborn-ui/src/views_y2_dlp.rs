//! Native 480×360 screens for the on-device `y2-dlp` audio downloader.
use crate::{
    canvas::{Canvas, Icon},
    components, pages,
    screens::screen_title,
    text::Face,
    theme::{color, HEIGHT, WIDTH},
    views_system, Item, Ui,
};
use reborn_core::{AppModel, Screen, Track};

const QR_DARK: u32 = 0x111111FF;
const QR_LIGHT: u32 = 0xF5F5F7FF;

pub fn screen(c: &mut Canvas, ui: &Ui, m: &AppModel, tracks: &[Track], interactive: bool) {
    let page = pages::page(ui, m, tracks);
    match m.screen {
        Screen::Y2Dlp => hub(c, ui, m, &page, interactive),
        Screen::Y2DlpQueue => queue(c, ui, m, &page, interactive),
        Screen::Y2DlpDrop => phone_drop(c, ui, m, &page, interactive),
        Screen::Y2DlpSearch | Screen::Y2DlpSettings => {
            views_system::page(c, ui, m, tracks, interactive)
        }
        _ => {}
    }
}

fn entry_style(key: &str) -> (u32, Icon) {
    match key {
        "y2dlp_queue" => (0x4C8DFFFF, Icon::Download),
        "y2dlp_search" => (0xFF6B6BFF, Icon::Search),
        "y2dlp_drop" => (0x38C982FF, Icon::Wifi),
        "y2dlp_settings" => (0xA07BFFFF, Icon::Sliders),
        _ => (color::MUTED, Icon::Download),
    }
}

fn hub(c: &mut Canvas, ui: &Ui, m: &AppModel, page: &pages::Page, interactive: bool) {
    components::status_bar(c, ui, m, &screen_title(m), true);
    let focus = m.navigation.focus.min(page.rows.len().saturating_sub(1));
    let mut y = 44.;
    for (i, row) in page.rows.iter().enumerate() {
        let (tint, icon) = entry_style(&row.key);
        components::menu_entry(c, row, y, 52., tint, icon, interactive && i == focus);
        y += 52.;
    }
    if let Some(status) = &page.status {
        c.text_mid(
            16.,
            HEIGHT - 20.,
            WIDTH - 32.,
            status,
            Face::R13,
            color::MUTED,
        );
    }
}

fn queue(c: &mut Canvas, ui: &Ui, m: &AppModel, page: &pages::Page, interactive: bool) {
    let accent = ui.accent();
    components::status_bar(c, ui, m, &screen_title(m), true);
    let mut y = 42.;

    // Active download progress banner at the top when downloading or converting.
    if let Some(active) = &ui.y2_dlp.status.active {
        let hint = reborn_core::y2_dlp::item_hint(active);
        let hint_h = if hint.is_some() { 16. } else { 0. };
        let (x, w, h) = (12., WIDTH - 24., 66. + hint_h);
        c.rrect(x, y, w, h, 12., color::GLASS_FAINT);
        c.text_mid(
            x + 12.,
            y + 18.,
            w - 24.,
            &active.title,
            Face::S15,
            color::TEXT,
        );
        let pct = active.percent.clamp(0.0, 100.0);
        let frame = ui.y2_dlp.anim_frame;
        let detail = reborn_core::y2_dlp::item_summary(active, frame);
        c.text_mid(x + 12., y + 36., w - 24., &detail, Face::R13, color::MUTED);
        if let Some(hint) = &hint {
            c.text_mid(x + 12., y + 52., w - 24., hint, Face::R11, color::MUTED);
        }
        let bar_x = x + 12.;
        let bar_w = w - 24.;
        let bar_y = y + 50. + hint_h;
        c.rrect(bar_x, bar_y, bar_w, 6., 3., color::GLASS);
        if reborn_core::y2_dlp::animates(active) && pct < 100.0 {
            // No real percentage yet: a short segment steps across the track
            // with the dots (6 positions, one per 500 ms frame).
            let seg = bar_w * 0.25;
            let step = (frame % 6) as f32 / 5.0;
            c.rrect(bar_x + (bar_w - seg) * step, bar_y, seg, 6., 3., accent);
        } else {
            let fill_w = (bar_w * (pct / 100.0)).max(6.0);
            c.rrect(bar_x, bar_y, fill_w.min(bar_w), 6., 3., accent);
        }
        y += h + 8.;
    }

    let focus = m.navigation.focus.min(page.rows.len().saturating_sub(1));
    let row_h = 40.;
    let bottom = HEIGHT - 30.;
    let visible = ((bottom - y) / row_h).floor().max(1.) as usize;
    let first = components::list_window(m, focus, visible);
    for (i, row) in page.rows.iter().enumerate().skip(first).take(visible) {
        draw_queue_row(c, row, y, row_h, interactive && i == focus);
        y += row_h;
    }
    if page.rows.len() > visible {
        components::scroll_rail(
            c,
            44.,
            HEIGHT - 60.,
            first,
            page.rows.len(),
            visible,
            accent,
        );
    }
    if let Some(status) = &page.status {
        c.text_mid(
            14.,
            HEIGHT - 16.,
            WIDTH - 28.,
            status,
            Face::R11,
            color::MUTED,
        );
    }
}

fn draw_queue_row(c: &mut Canvas, row: &Item, y: f32, h: f32, selected: bool) {
    let at = c.draw.len();
    if selected {
        c.rrect(
            12.,
            y + 2.,
            WIDTH - 24.,
            h - 4.,
            10.,
            components::FOCUS_FILL,
        );
        c.mark_focus(at);
    }
    c.text_mid(
        22.,
        y + 14.,
        WIDTH - 44.,
        &row.label,
        Face::S15,
        color::TEXT,
    );
    if !row.secondary.is_empty() {
        let tone = if row.secondary.starts_with("Failed") {
            color::WARNING
        } else if row.secondary == "Done" {
            color::SUCCESS
        } else {
            color::MUTED
        };
        c.text_mid(22., y + 30., WIDTH - 44., &row.secondary, Face::R11, tone);
    }
}

fn phone_drop(c: &mut Canvas, ui: &Ui, m: &AppModel, page: &pages::Page, interactive: bool) {
    components::status_bar(c, ui, m, &screen_title(m), true);
    let focus = m.navigation.focus.min(page.rows.len().saturating_sub(1));
    let (Some(url), Some(qr_url)) = (ui.y2_dlp.web_url(), ui.y2_dlp.drop_url()) else {
        c.text_mid(
            24.,
            78.,
            WIDTH - 48.,
            "Wi-Fi Disconnected",
            Face::S17,
            color::TEXT,
        );
        c.text_mid(
            24.,
            104.,
            WIDTH - 48.,
            "Connect Wi-Fi for Phone Drop, or add URLs to /media/sd/y2-dlp/queue.txt.",
            Face::R13,
            color::MUTED,
        );
        let mut y = 160.;
        for (i, row) in page.rows.iter().enumerate() {
            draw_queue_row(c, row, y, 44., interactive && i == focus);
            y += 46.;
        }
        return;
    };

    // Draw QR code on the left for instant phone scanning.
    if let Some(code) = crate::qr::encode(qr_url.as_bytes()) {
        let room = 188.;
        let module = (room / (code.size as f32 + 8.)).floor().max(2.);
        let side = module * (code.size as f32 + 8.);
        let (x0, y0) = (20., 48.);
        c.rrect(x0, y0, side, side, 10., QR_LIGHT);
        let inner = x0 + module * 4.;
        let top = y0 + module * 4.;
        for y in 0..code.size {
            let mut x = 0;
            while x < code.size {
                if !code.dark(x, y) {
                    x += 1;
                    continue;
                }
                let start = x;
                while x < code.size && code.dark(x, y) {
                    x += 1;
                }
                c.rect(
                    inner + start as f32 * module,
                    top + y as f32 * module,
                    (x - start) as f32 * module,
                    module,
                    QR_DARK,
                );
            }
        }
    }

    let tx = 224.;
    let tw = WIDTH - tx - 16.;
    c.text_mid(tx, 72., tw, "Phone Drop (Wi-Fi)", Face::S17, color::TEXT);
    c.text_mid(tx, 100., tw, "Scan QR or open:", Face::R13, color::MUTED);
    c.text_mid(tx, 126., tw, &url, Face::S15, color::ACCENT);
    c.text_mid(
        tx,
        154.,
        tw,
        if ui.y2_dlp.video {
            "Opens set to Video · same Wi-Fi"
        } else {
            "Same Wi-Fi network · port 8080"
        },
        Face::R11,
        color::MUTED,
    );

    if let Some(row) = page.rows.first() {
        draw_queue_row(c, row, 256., 44., interactive && focus == 0);
    }
    if let Some(status) = &page.status {
        c.text_mid(
            16.,
            HEIGHT - 18.,
            WIDTH - 32.,
            status,
            Face::R11,
            color::MUTED,
        );
    }
}
