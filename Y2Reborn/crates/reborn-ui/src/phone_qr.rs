//! A song's Edit Metadata and Delete Track (hold menu): both finish on the phone.
//!
//! Picking either asks y2-dlp for a one-time token naming that file
//! (`Y2DlpRequest::IssueToken`) and shows the companion address that carries
//! it as a QR code (`Modal::PhoneQr`). The phone edits the tags or, after
//! three confirms, deletes the file; y2-dlp then has Reborn rescan and sends
//! `phone_done` over the control socket: the code reads "Done on phone ✓" for
//! 2 s and closes. Back closes it at once; after the token's 10 minutes it
//! closes by itself.
use crate::{
    canvas::{Canvas, Icon},
    components,
    text::Face,
    theme::{color, HEIGHT, WIDTH},
    Item, Ui,
};
use reborn_core::{y2_dlp::Y2DlpRequest, AppModel, Effect, Modal, Track};
use std::time::{Duration, Instant};

/// As long as y2-dlp keeps the token.
pub const PHONE_TTL: Duration = Duration::from_secs(600);
/// How long "Done on phone ✓" shows before the code closes.
pub const DONE_SHOWN: Duration = Duration::from_secs(2);

const QR_DARK: u32 = 0x111111FF;
const QR_LIGHT: u32 = 0xF5F5F7FF;

#[derive(Clone, Debug)]
pub struct PhoneTask {
    pub delete: bool,
    pub title: String,
    pub artist: String,
    /// The token and its address, once y2-dlp answered.
    pub token: Option<String>,
    pub url: Option<String>,
    pub error: Option<String>,
    pub opened: Instant,
    pub done_at: Option<Instant>,
}

impl Ui {
    /// Edit Metadata (`delete` false) or Delete Track for this song.
    pub(crate) fn open_phone(&mut self, m: &mut AppModel, track: &Track, delete: bool) -> Effect {
        Self::close_modal(m);
        Self::open_modal(m, Modal::PhoneQr);
        self.phone = Some(PhoneTask {
            delete,
            title: track.title.clone(),
            artist: track.artist.clone(),
            token: None,
            url: None,
            error: None,
            opened: Instant::now(),
            done_at: None,
        });
        Effect::Y2Dlp(Y2DlpRequest::IssueToken {
            path: track.path.to_string_lossy().into_owned(),
            delete,
        })
    }

    /// y2-dlp's answer: the token and its address, or why there is none.
    pub fn phone_token(&mut self, answer: Result<(String, String), String>) {
        let Some(task) = self.phone.as_mut() else {
            return;
        };
        match answer {
            Ok((token, url)) => {
                task.token = Some(token);
                task.url = Some(url);
            }
            Err(error) => task.error = Some(error),
        }
    }

    /// The phone finished the job for `token`; true when this code showed it.
    pub fn phone_done(&mut self, m: &AppModel, token: &str) -> bool {
        let shown = m.navigation.modal == Some(Modal::PhoneQr);
        match self.phone.as_mut() {
            Some(task) if shown && task.token.as_deref() == Some(token) => {
                task.done_at.get_or_insert_with(Instant::now);
                true
            }
            _ => false,
        }
    }

    /// Closes the code 2 s after "Done", or when its token ran out; forgets it once closed
    /// (Back). True when the screen changed.
    pub fn phone_tick(&mut self, m: &mut AppModel, now: Instant) -> bool {
        let Some(task) = &self.phone else {
            return false;
        };
        if m.navigation.modal != Some(Modal::PhoneQr) {
            self.phone = None;
            return false;
        }
        let done = task.done_at.is_some_and(|at| now >= at + DONE_SHOWN);
        if done || now >= task.opened + PHONE_TTL {
            self.phone = None;
            Self::close_modal(m);
            return true;
        }
        false
    }

    pub(crate) fn phone_rows(&self) -> Vec<Item> {
        vec![Item::new("Close", "phone_close")]
    }

    pub(crate) fn phone_close(&mut self, m: &mut AppModel) -> Effect {
        self.phone = None;
        Self::close_modal(m);
        Effect::None
    }
}

/// The code on a sheet over the screen: the QR on the left, what to do on the right.
pub(crate) fn draw(c: &mut Canvas, ui: &Ui, m: &AppModel) {
    let Some(task) = &ui.phone else {
        return;
    };
    components::scrim(c, false);
    let (x, y, w, h) = (8., 8., WIDTH - 16., HEIGHT - 16.);
    c.rrect(x, y, w, h, 18., color::SHEET);
    c.rrect_outline(x, y, w, h, 18., 1., color::GLASS);
    let heading = if task.delete {
        "Delete Track"
    } else {
        "Edit Metadata"
    };
    let tx = 232.;
    let tw = WIDTH - tx - 24.;
    if task.done_at.is_some() {
        c.icon(
            Icon::Check,
            WIDTH / 2.,
            HEIGHT / 2. - 48.,
            36.,
            color::SUCCESS,
        );
        c.text_center(
            WIDTH / 2.,
            HEIGHT / 2. + Face::S17.mid_offset(),
            "Done on phone",
            Face::S17,
            color::SUCCESS,
        );
        c.text_center(
            WIDTH / 2.,
            HEIGHT / 2. + 28. + Face::R13.mid_offset(),
            &task.title,
            Face::R13,
            color::MUTED,
        );
        return;
    }
    match (&task.url, &task.error) {
        (Some(url), _) => {
            if let Some(code) = crate::qr::encode(url.as_bytes()) {
                qr(c, &code, 24., 32., 190.);
            }
            c.text_mid(tx, 48., tw, heading, Face::S17, color::TEXT);
            c.text_mid(tx, 76., tw, &task.title, Face::S15, color::TEXT);
            c.text_mid(tx, 98., tw, &task.artist, Face::R13, color::MUTED);
            c.text_mid(
                tx,
                134.,
                tw,
                "Scan with your phone",
                Face::R13,
                color::MUTED,
            );
            c.text_mid(
                tx,
                154.,
                tw,
                if task.delete {
                    "and confirm there to delete."
                } else {
                    "and change the tags there."
                },
                Face::R13,
                color::MUTED,
            );
            c.text_mid(
                tx,
                184.,
                tw,
                "Same Wi-Fi · works once · 10 min",
                Face::R11,
                color::MUTED,
            );
        }
        (None, Some(error)) => {
            c.text_mid(24., 60., WIDTH - 48., heading, Face::S17, color::TEXT);
            c.text_mid(24., 92., WIDTH - 48., error, Face::R13, color::WARNING);
        }
        (None, None) => {
            c.text_mid(24., 60., WIDTH - 48., heading, Face::S17, color::TEXT);
            c.text_mid(
                24.,
                92.,
                WIDTH - 48.,
                "Getting a code…",
                Face::R13,
                color::MUTED,
            );
        }
    }
    // The one row, Close (Back closes too).
    let rows = ui.phone_rows();
    let selected = m.navigation.modal_focus == 0;
    let (bx, by, bw, bh) = (WIDTH - 24. - 120., HEIGHT - 24. - 40., 120., 40.);
    c.rrect(
        bx,
        by,
        bw,
        bh,
        12.,
        if selected { ui.accent() } else { color::GLASS },
    );
    c.text_center(
        bx + bw / 2.,
        by + bh / 2. + Face::S15.mid_offset(),
        &rows[0].label,
        Face::S15,
        color::TEXT,
    );
}

/// A QR code at (`x0`, `y0`), at most `room` wide, on a light square with its quiet zone.
fn qr(c: &mut Canvas, code: &crate::qr::Code, x0: f32, y0: f32, room: f32) {
    let module = (room / (code.size as f32 + 8.)).floor().max(2.);
    let side = module * (code.size as f32 + 8.);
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
