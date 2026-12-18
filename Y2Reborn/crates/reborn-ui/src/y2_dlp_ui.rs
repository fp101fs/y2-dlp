//! UI state, page builders, and action handlers for the on-device `y2-dlp` screens.
use crate::{keyboard, pages::Page, Item, RowKind, Ui, WifiStatus};
use reborn_core::{
    y2_dlp::{self, Y2DlpRequest, Y2DlpSearchResult, Y2DlpStatus},
    AppModel, Effect, Screen, Track,
};
use std::path::Path;

/// Add Video's navigation filter on the hub (Add Audio's is empty).
pub(crate) const VIDEO: &str = "video";

#[derive(Clone, Debug, Default)]
pub struct Y2DlpView {
    /// Entered from Add Video: searches and Phone Drop queue films, not songs.
    pub video: bool,
    pub status: Y2DlpStatus,
    pub daemon_online: bool,
    pub daemon_error: Option<String>,
    pub search_query: String,
    pub search_results: Vec<Y2DlpSearchResult>,
    pub searching: bool,
    pub search_error: Option<String>,
    /// Advanced every 500 ms by the runtime while the active download shows
    /// animated dots ("Preparing." -> ".." -> "...").
    pub anim_frame: u32,
}

impl Y2DlpView {
    pub fn wifi_connected(&self, ui: &Ui) -> bool {
        matches!(ui.wifi.status, WifiStatus::Connected(_)) || !self.status.wifi_ip.is_empty()
    }

    pub fn web_url(&self) -> Option<String> {
        if !self.status.web_url.is_empty() {
            Some(self.status.web_url.clone())
        } else if !self.status.wifi_ip.is_empty() {
            Some(format!(
                "http://{}:{}",
                self.status.wifi_ip, self.status.config.listen_port
            ))
        } else {
            None
        }
    }

    /// The address Phone Drop's QR code opens: in Add Video, the page set to Video.
    pub fn drop_url(&self) -> Option<String> {
        let url = self.web_url()?;
        Some(if self.video {
            format!("{}/?mode=video", url.trim_end_matches('/'))
        } else {
            url
        })
    }
}

pub(crate) fn hub_page(ui: &Ui) -> Page {
    let active_note = if !ui.y2_dlp.daemon_online {
        "Service offline".to_owned()
    } else if let Some(active) = &ui.y2_dlp.status.active {
        y2_dlp::item_summary(active, ui.y2_dlp.anim_frame)
    } else if ui.y2_dlp.status.queued_count > 0 {
        format!("{} queued", ui.y2_dlp.status.queued_count)
    } else {
        "Idle".to_owned()
    };
    let drop_note = ui
        .y2_dlp
        .web_url()
        .map(|u| u.trim_start_matches("http://").to_owned())
        .unwrap_or_else(|| "Wi-Fi off".to_owned());
    let video = ui.y2_dlp.video;
    let fmt_note = if video {
        "MP4 · up to 480p".to_owned()
    } else {
        ui.y2_dlp.status.config.audio_format.to_uppercase()
    };

    let rows = vec![
        Item::new("Downloads / Queue", "y2dlp_queue")
            .with_secondary(active_note)
            .with_kind(RowKind::Chevron),
        Item::new(
            if video {
                "Search for Videos"
            } else {
                "Search for Music"
            },
            "y2dlp_search",
        )
        .with_secondary(match (ui.y2_dlp.wifi_connected(ui), video) {
            (false, _) => "Needs Wi-Fi",
            (true, false) => "Top 10 audio",
            (true, true) => "Top 10 videos",
        })
        .with_kind(RowKind::Chevron),
        Item::new("Phone Drop (Wi-Fi)", "y2dlp_drop")
            .with_secondary(drop_note)
            .with_kind(RowKind::Chevron),
        Item::new("Settings", "y2dlp_settings")
            .with_secondary(fmt_note)
            .with_kind(RowKind::Chevron),
    ];
    let mut page = Page::rows(rows);
    if let Some(err) = &ui.y2_dlp.daemon_error {
        page.status = Some(err.clone());
    } else if !ui.y2_dlp.wifi_connected(ui) {
        page.status = Some("Offline — connect Wi-Fi to search or download.".into());
    }
    page
}

pub(crate) fn queue_page(ui: &Ui) -> Page {
    if !ui.y2_dlp.daemon_online {
        return Page::rows(vec![Item::new("Retry Connection", "y2dlp_refresh")]);
    }
    let mut rows = vec![];
    let pause_label = if ui.y2_dlp.status.paused {
        "Resume Queue"
    } else {
        "Pause Queue"
    };
    rows.push(Item::new(pause_label, "y2dlp_toggle_pause"));
    for item in ui.y2_dlp.status.items.iter().rev() {
        let summary = y2_dlp::item_summary(item, ui.y2_dlp.anim_frame);
        rows.push(
            Item::new(item.title.clone(), format!("y2dlp_item:{}", item.id)).with_secondary(
                if item.mode == "video" {
                    format!("Video · {summary}")
                } else {
                    summary
                },
            ),
        );
    }
    if ui
        .y2_dlp
        .status
        .items
        .iter()
        .any(|i| i.state == "done" || i.state == "error")
    {
        rows.push(Item::new("Clear Completed & Failed", "y2dlp_clear"));
    }
    let mut page = Page::rows(rows);
    page.status = Some(if ui.y2_dlp.status.paused {
        "Queue paused · Select Resume Queue to continue.".into()
    } else {
        "Select to play or retry · Hold Select to remove.".into()
    });
    page
}

pub(crate) fn search_page(ui: &Ui) -> Page {
    if !ui.y2_dlp.wifi_connected(ui) {
        let mut page = Page::rows(vec![Item::new("Wi-Fi Settings", "wifi")]);
        page.status = Some("Offline — connect to Wi-Fi to search for music.".into());
        return page;
    }
    let mut rows = vec![Item::new("New Search", "y2dlp_search_prompt")
        .with_secondary(ui.y2_dlp.search_query.clone())
        .with_kind(RowKind::Chevron)];
    for (idx, res) in ui.y2_dlp.search_results.iter().enumerate() {
        let detail = if res.channel.is_empty() {
            res.duration_str.clone()
        } else {
            format!("{} · {}", res.duration_str, res.channel)
        };
        rows.push(Item::new(res.title.clone(), format!("y2dlp_add:{idx}")).with_secondary(detail));
    }
    let mut page = Page::rows(rows);
    if ui.y2_dlp.searching {
        page.status = Some("Searching…".into());
    } else if let Some(err) = &ui.y2_dlp.search_error {
        page.status = Some(err.clone());
    } else if !ui.y2_dlp.search_results.is_empty() {
        page.status = Some(if ui.y2_dlp.video {
            "Select a result to add to the video queue.".into()
        } else {
            "Select a result to add to the audio queue.".into()
        });
    }
    page
}

pub(crate) fn drop_page(ui: &Ui) -> Page {
    if !ui.y2_dlp.wifi_connected(ui) {
        let mut page = Page::rows(vec![
            Item::new("Wi-Fi Settings", "wifi"),
            Item::new("Scan queue.txt", "y2dlp_scan_queue"),
        ]);
        page.status = Some("Offline — connect Wi-Fi for Phone Drop, or use queue.txt.".into());
        return page;
    }
    let mut page = Page::rows(vec![Item::new("Scan queue.txt", "y2dlp_scan_queue")
        .with_secondary("/media/sd/y2-dlp/queue.txt")]);
    page.status = Some("Open the URL on your phone to paste links or search.".into());
    page
}

pub(crate) fn settings_page(ui: &Ui) -> Page {
    let cfg = &ui.y2_dlp.status.config;
    let ver = if ui.y2_dlp.status.yt_dlp_version.is_empty() {
        "Unknown".to_owned()
    } else {
        ui.y2_dlp.status.yt_dlp_version.clone()
    };
    let update_note = if ui.y2_dlp.status.updating {
        "Updating…".to_owned()
    } else if !ui.y2_dlp.status.update_message.is_empty() {
        ui.y2_dlp.status.update_message.clone()
    } else {
        ver
    };
    let mut rows = vec![
        Item::new("Audio Format", "y2dlp_cycle_format")
            .with_secondary(cfg.audio_format.to_uppercase()),
        Item::new("Output Folder", "y2dlp_cycle_outdir").with_secondary(cfg.output_dir.clone()),
        Item::new("Update Downloader", "y2dlp_update").with_secondary(update_note),
    ];
    rows.extend(ai_rows(ui));
    let mut page = Page::rows(rows);
    // While the AI fixes tags, the line under the page follows it.
    page.status = Some(
        y2_dlp::ai_progress(&ui.y2_dlp.status.ai_retag)
            .unwrap_or_else(|| "Downloads always save to microSD (/media/sd).".into()),
    );
    page
}

/// Download Settings' AI rows: Fix All Tags with AI (asks first), Undo AI Tags (greyed out with
/// nothing to undo) and, while a fix runs, Cancel. Both start rows rest while a job runs.
fn ai_rows(ui: &Ui) -> Vec<Item> {
    let status = &ui.y2_dlp.status;
    let job = &status.ai_retag;
    let running = y2_dlp::ai_running(status);
    let online = ui.y2_dlp.daemon_online;
    let mut fix = Item::new("Fix All Tags with AI", "confirm:ai_retag_all").with_secondary(
        if running && job.state != "undoing" && job.total > 0 {
            format!("{}/{}", job.done, job.total)
        } else {
            String::new()
        },
    );
    fix.enabled = online && !running;
    let mut undo = Item::new("Undo AI Tags", AI_UNDO).with_secondary(match job.undo_runs {
        0 => "Nothing to undo".to_owned(),
        _ if job.state == "undoing" => format!("{}/{}", job.done, job.total),
        _ => "Last run".to_owned(),
    });
    undo.enabled = online && !running && job.undo_runs > 0;
    let mut rows = vec![fix, undo];
    if matches!(job.state.as_str(), "running" | "waiting" | "cancelling") {
        let mut cancel = Item::new("Cancel Fixing Tags", AI_CANCEL);
        if job.state == "cancelling" {
            cancel = cancel.with_secondary("Stopping…");
            cancel.enabled = false;
        }
        rows.push(cancel);
    }
    rows
}

/// Download Settings' Undo AI Tags row.
pub(crate) const AI_UNDO: &str = "y2dlp_ai_undo";
/// Download Settings' Cancel row while the AI fixes tags.
pub(crate) const AI_CANCEL: &str = "y2dlp_ai_cancel";

/// The library song a finished download wrote. The daemon reports the last
/// destination yt-dlp printed; a file renamed afterwards still matches by its
/// folder and name without the extension.
pub(crate) fn downloaded_track(tracks: &[Track], output_path: &str) -> Option<usize> {
    let wanted = Path::new(output_path);
    tracks.iter().position(|t| t.path == wanted).or_else(|| {
        let stem = wanted.file_stem()?;
        tracks
            .iter()
            .position(|t| t.path.parent() == wanted.parent() && t.path.file_stem() == Some(stem))
    })
}

impl Ui {
    pub(crate) fn y2_dlp_select(
        &mut self,
        m: &mut AppModel,
        tracks: &[Track],
        key: &str,
    ) -> Effect {
        match key {
            "y2_dlp" | "y2_dlp_video" => {
                // Add Audio and Add Video share the screens; the mode says what is queued.
                let video = key == "y2_dlp_video";
                if video != self.y2_dlp.video {
                    self.y2_dlp.search_results.clear();
                    self.y2_dlp.search_error = None;
                }
                self.y2_dlp.video = video;
                Self::go(m, Screen::Y2Dlp, if video { VIDEO } else { "" });
                Effect::Y2Dlp(Y2DlpRequest::Refresh)
            }
            "y2dlp_queue" => {
                Self::go(m, Screen::Y2DlpQueue, "");
                Effect::Y2Dlp(Y2DlpRequest::Refresh)
            }
            "y2dlp_search" | "y2dlp_search_prompt" => {
                if !self.y2_dlp.wifi_connected(self) {
                    self.flash("Connect to Wi-Fi first");
                    Self::go(m, Screen::Y2DlpSearch, "");
                    return Effect::None;
                }
                self.keyboard = Some(keyboard::Keyboard::new(
                    keyboard::Purpose::Y2DlpSearch {
                        video: self.y2_dlp.video,
                    },
                    &self.y2_dlp.search_query,
                ));
                Effect::None
            }
            "y2dlp_drop" => {
                Self::go(m, Screen::Y2DlpDrop, "");
                Effect::Y2Dlp(Y2DlpRequest::Refresh)
            }
            "y2dlp_settings" => {
                Self::go(m, Screen::Y2DlpSettings, "");
                Effect::Y2Dlp(Y2DlpRequest::Refresh)
            }
            "y2dlp_refresh" => Effect::Y2Dlp(Y2DlpRequest::Refresh),
            "y2dlp_toggle_pause" => Effect::Y2Dlp(Y2DlpRequest::TogglePause),
            "y2dlp_clear" => Effect::Y2Dlp(Y2DlpRequest::ClearFinished),
            "y2dlp_scan_queue" => {
                self.flash("Scanning queue.txt…");
                Effect::Y2Dlp(Y2DlpRequest::ScanQueue)
            }
            "y2dlp_cycle_format" => {
                let next = y2_dlp::next_audio_format(&self.y2_dlp.status.config.audio_format);
                self.y2_dlp.status.config.audio_format = next.to_owned();
                self.flash(format!("Format: {}", next.to_uppercase()));
                Effect::Y2Dlp(Y2DlpRequest::SetFormat(next.to_owned()))
            }
            "y2dlp_cycle_outdir" => {
                let next = y2_dlp::next_output_dir(&self.y2_dlp.status.config.output_dir);
                self.y2_dlp.status.config.output_dir = next.to_owned();
                self.flash(format!("Output: {next}"));
                Effect::Y2Dlp(Y2DlpRequest::SetOutputDir(next.to_owned()))
            }
            AI_UNDO => {
                self.flash("Undoing AI tags...");
                Effect::Y2Dlp(Y2DlpRequest::AiUndo)
            }
            AI_CANCEL => Effect::Y2Dlp(Y2DlpRequest::AiRetagCancel),
            "y2dlp_update" => {
                if !self.y2_dlp.wifi_connected(self) {
                    self.flash("Connect to Wi-Fi to update the downloader");
                    return Effect::None;
                }
                self.flash("Updating downloader…");
                Effect::Y2Dlp(Y2DlpRequest::UpdateYtDlp)
            }
            other => {
                if let Some(id) = other.strip_prefix("y2dlp_item:") {
                    if let Some(item) = self.y2_dlp.status.items.iter().find(|i| i.id == id) {
                        if item.state == "error" {
                            self.flash("Retrying download…");
                            return Effect::Y2Dlp(Y2DlpRequest::Retry(id.to_owned()));
                        }
                        if item.state == "done" && !item.output_path.is_empty() {
                            if let Some(index) = downloaded_track(tracks, &item.output_path) {
                                Self::go(m, Screen::NowPlaying, "");
                                return Effect::PlayNow(index);
                            }
                            // Not scanned yet (the scan after the queue
                            // drains may still be running).
                            if m.library.scanning {
                                self.flash("Adding to your library… try again shortly");
                                return Effect::None;
                            }
                            return Effect::ScanLibrary;
                        }
                        self.flash("Hold Select to cancel or remove");
                    }
                    return Effect::None;
                }
                if let Some(idx_str) = other.strip_prefix("y2dlp_add:") {
                    if let Ok(idx) = idx_str.parse::<usize>() {
                        if let Some(res) = self.y2_dlp.search_results.get(idx).cloned() {
                            self.flash(format!("Queued: {}", res.title));
                            return Effect::Y2Dlp(Y2DlpRequest::Enqueue {
                                url: res.url,
                                title: res.title,
                                channel: res.channel,
                                video: self.y2_dlp.video,
                            });
                        }
                    }
                }
                Effect::None
            }
        }
    }

    /// Hold Select on a queue item cancels/removes it.
    pub(crate) fn y2_dlp_hold_select(&mut self, m: &AppModel) -> Option<Effect> {
        if m.screen != Screen::Y2DlpQueue {
            return None;
        }
        let page = queue_page(self);
        let row = page.rows.get(m.navigation.focus)?;
        let id = row.key.strip_prefix("y2dlp_item:")?;
        self.flash("Cancelled item");
        Some(Effect::Y2Dlp(Y2DlpRequest::Cancel(id.to_owned())))
    }
}
