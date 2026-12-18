//! Background Unix-socket IPC client connecting Y2Reborn to `y2-dlp-daemon`.
use crate::Runtime;
use reborn_core::y2_dlp::{
    has_work, ipc_read_error, DrainWatch, Y2DlpIpcResponse, Y2DlpRequest, Y2DlpSearchResult,
    Y2DlpStatus, DEFAULT_SOCKET_PATH, DEFAULT_STATUS_PATH, SEARCH_TIMEOUT_SECS,
};
use reborn_core::{Event, Screen};
use serde_json::json;
use std::{
    fs,
    io::{BufRead, BufReader, Write},
    os::unix::net::UnixStream,
    sync::mpsc::{self, Receiver, Sender},
    thread,
    time::{Duration, Instant},
};

const POLL_INTERVAL: Duration = Duration::from_millis(1500);
/// Off the y2-dlp screens the queue is still followed while it has work, so
/// the library can be scanned when it runs dry.
const BACKGROUND_POLL_INTERVAL: Duration = Duration::from_secs(5);
/// Step of the "Preparing." -> ".." -> "..." animation.
const ANIM_INTERVAL: Duration = Duration::from_millis(500);
const CONTROL_TIMEOUT: Duration = Duration::from_secs(2);
const SEARCH_TIMEOUT: Duration = Duration::from_secs(SEARCH_TIMEOUT_SECS);

pub(crate) enum Y2DlpReply {
    Status(Result<Y2DlpStatus, String>),
    Search(Result<Vec<Y2DlpSearchResult>, String>),
    Notice(String),
    /// `issue_token`: the token and its phone address, for the hold menu's QR code.
    Token(Result<(String, String), String>),
}

pub(crate) struct Y2DlpWorker {
    tx: Sender<Y2DlpRequest>,
    rx: Receiver<Y2DlpReply>,
    last_poll: Option<Instant>,
    last_anim: Option<Instant>,
    drain: DrainWatch,
    /// The queue drained after finishing new songs; scan when the scanner is free.
    scan_due: bool,
}

impl Y2DlpWorker {
    pub(crate) fn spawn() -> Self {
        let (req_tx, req_rx) = mpsc::channel::<Y2DlpRequest>();
        let (rep_tx, rep_rx) = mpsc::channel::<Y2DlpReply>();
        let worker = Runner {
            rx: req_rx,
            tx: rep_tx,
        };
        let _ = thread::Builder::new()
            .name("y2-dlp-ipc".into())
            .spawn(move || worker.run());
        Self {
            tx: req_tx,
            rx: rep_rx,
            last_poll: None,
            last_anim: None,
            drain: DrainWatch::default(),
            scan_due: false,
        }
    }

    pub(crate) fn send(&self, req: Y2DlpRequest) {
        let _ = self.tx.send(req);
    }

    pub(crate) fn try_recv(&self) -> Option<Y2DlpReply> {
        self.rx.try_recv().ok()
    }
}

struct Runner {
    rx: Receiver<Y2DlpRequest>,
    tx: Sender<Y2DlpReply>,
}

impl Runner {
    fn run(self) {
        while let Ok(req) = self.rx.recv() {
            match req {
                Y2DlpRequest::Refresh => {
                    let res = fetch_status();
                    let _ = self.tx.send(Y2DlpReply::Status(res));
                }
                Y2DlpRequest::Search(query) => {
                    // A search can take over a minute on the MT6582: run it on
                    // its own thread so queue status keeps refreshing meanwhile.
                    let tx = self.tx.clone();
                    let _ = thread::Builder::new()
                        .name("y2-dlp-search".into())
                        .spawn(move || {
                            let res =
                                ipc_call(json!({"cmd": "search", "query": query}), SEARCH_TIMEOUT)
                                    .and_then(|r| {
                                        if r.ok {
                                            Ok(r.results)
                                        } else {
                                            Err(non_empty(r.error, "Search failed"))
                                        }
                                    });
                            let _ = tx.send(Y2DlpReply::Search(res));
                        });
                }
                Y2DlpRequest::IssueToken { path, delete } => {
                    let payload = json!({
                        "cmd": "issue_token",
                        "path": path,
                        "action": if delete { "delete" } else { "edit" },
                    });
                    let res = ipc_call(payload, CONTROL_TIMEOUT).and_then(|r| {
                        if r.ok && !r.token.is_empty() && !r.url.is_empty() {
                            Ok((r.token, r.url))
                        } else {
                            Err(non_empty(r.error, "No code from the downloader"))
                        }
                    });
                    let _ = self.tx.send(Y2DlpReply::Token(res));
                }
                other => {
                    let (payload, notice_label) = match other {
                        Y2DlpRequest::Enqueue {
                            url,
                            title,
                            channel,
                            video,
                        } => (
                            json!({
                                "cmd": "enqueue",
                                "url": url,
                                "title": title,
                                "channel": channel,
                                "mode": if video { "video" } else { "audio" },
                            }),
                            None,
                        ),
                        Y2DlpRequest::Cancel(id) => (json!({"cmd": "cancel", "id": id}), None),
                        Y2DlpRequest::Retry(id) => (json!({"cmd": "retry", "id": id}), None),
                        Y2DlpRequest::ClearFinished => (json!({"cmd": "clear_finished"}), None),
                        Y2DlpRequest::TogglePause => (json!({"cmd": "toggle_pause"}), None),
                        Y2DlpRequest::ScanQueue => (json!({"cmd": "scan_queue"}), Some("scan")),
                        Y2DlpRequest::SetFormat(audio_format) => (
                            json!({"cmd": "set_config", "audio_format": audio_format}),
                            None,
                        ),
                        Y2DlpRequest::SetOutputDir(output_dir) => {
                            (json!({"cmd": "set_config", "output_dir": output_dir}), None)
                        }
                        Y2DlpRequest::UpdateYtDlp => {
                            (json!({"cmd": "update_yt_dlp"}), Some("update"))
                        }
                        Y2DlpRequest::Refresh
                        | Y2DlpRequest::Search(_)
                        | Y2DlpRequest::IssueToken { .. } => continue,
                    };
                    match ipc_call(payload, CONTROL_TIMEOUT) {
                        Ok(resp) => {
                            if !resp.ok && !resp.error.is_empty() {
                                let _ = self.tx.send(Y2DlpReply::Notice(resp.error));
                            } else if notice_label == Some("scan") {
                                let msg = if resp.added == 0 {
                                    "No new URLs in queue.txt".into()
                                } else {
                                    format!("Queued {} from queue.txt", resp.added)
                                };
                                let _ = self.tx.send(Y2DlpReply::Notice(msg));
                            } else if notice_label == Some("update") && !resp.message.is_empty() {
                                let _ = self.tx.send(Y2DlpReply::Notice(resp.message));
                            }
                            let _ = self.tx.send(Y2DlpReply::Status(fetch_status()));
                        }
                        Err(err) => {
                            let _ = self.tx.send(Y2DlpReply::Status(Err(err)));
                        }
                    }
                }
            }
        }
    }
}

fn non_empty(s: String, fallback: &str) -> String {
    if s.is_empty() {
        fallback.into()
    } else {
        s
    }
}

fn fetch_status() -> Result<Y2DlpStatus, String> {
    if let Ok(resp) = ipc_call(json!({"cmd": "status"}), CONTROL_TIMEOUT) {
        if let Some(status) = resp.status {
            return Ok(status);
        }
    }
    let raw = fs::read_to_string(DEFAULT_STATUS_PATH)
        .map_err(|_| "Downloader is not running".to_owned())?;
    serde_json::from_str::<Y2DlpStatus>(&raw).map_err(|_| "Invalid downloader status".to_owned())
}

fn ipc_call(payload: serde_json::Value, timeout: Duration) -> Result<Y2DlpIpcResponse, String> {
    let mut stream = UnixStream::connect(DEFAULT_SOCKET_PATH)
        .map_err(|_| "Downloader is not running".to_owned())?;
    let _ = stream.set_read_timeout(Some(timeout));
    let _ = stream.set_write_timeout(Some(CONTROL_TIMEOUT));
    let line = format!("{payload}\n");
    stream
        .write_all(line.as_bytes())
        .map_err(|e| format!("IPC write failed: {e}"))?;
    let mut reader = BufReader::new(stream);
    let mut buf = String::new();
    reader
        .read_line(&mut buf)
        .map_err(|e| ipc_read_error(e.kind(), timeout >= SEARCH_TIMEOUT))?;
    serde_json::from_str::<Y2DlpIpcResponse>(buf.trim())
        .map_err(|e| format!("Invalid IPC reply: {e}"))
}

impl Runtime {
    pub(crate) fn y2_dlp_request(&mut self, req: Y2DlpRequest) {
        self.y2_dlp.send(req);
    }

    pub(crate) fn y2_dlp_tick(&mut self) {
        let mut changed = false;
        while let Some(reply) = self.y2_dlp.try_recv() {
            changed = true;
            match reply {
                Y2DlpReply::Status(Ok(status)) => {
                    if self.y2_dlp.drain.observe(&status) {
                        self.y2_dlp.scan_due = true;
                    }
                    self.ui.y2_dlp.status = status;
                    self.ui.y2_dlp.daemon_online = true;
                    self.ui.y2_dlp.daemon_error = None;
                }
                Y2DlpReply::Status(Err(err)) => {
                    self.ui.y2_dlp.daemon_online = false;
                    self.ui.y2_dlp.daemon_error = Some(err);
                }
                Y2DlpReply::Search(Ok(results)) => {
                    self.ui.y2_dlp.searching = false;
                    self.ui.y2_dlp.search_error = if results.is_empty() {
                        Some("No results found.".into())
                    } else {
                        None
                    };
                    self.ui.y2_dlp.search_results = results;
                }
                Y2DlpReply::Search(Err(err)) => {
                    self.ui.y2_dlp.searching = false;
                    self.ui.y2_dlp.search_error = Some(err);
                }
                Y2DlpReply::Notice(msg) => {
                    self.ui.flash(msg);
                }
                Y2DlpReply::Token(answer) => self.ui.phone_token(answer),
            }
        }
        if changed {
            self.dirty.mark_render();
        }
        let on_y2_dlp = matches!(
            self.model.screen,
            Screen::Y2Dlp
                | Screen::Y2DlpQueue
                | Screen::Y2DlpSearch
                | Screen::Y2DlpDrop
                | Screen::Y2DlpSettings
        );
        let interval = if on_y2_dlp {
            Some(POLL_INTERVAL)
        } else if self.ui.y2_dlp.daemon_online && has_work(&self.ui.y2_dlp.status) {
            Some(BACKGROUND_POLL_INTERVAL)
        } else {
            None
        };
        if interval.is_some_and(|every| self.y2_dlp.last_poll.is_none_or(|t| t.elapsed() >= every))
        {
            self.y2_dlp.last_poll = Some(Instant::now());
            self.y2_dlp.send(Y2DlpRequest::Refresh);
        }
        let animating = on_y2_dlp
            && self
                .ui
                .y2_dlp
                .status
                .active
                .as_ref()
                .is_some_and(reborn_core::y2_dlp::animates);
        if animating
            && self
                .y2_dlp
                .last_anim
                .is_none_or(|t| t.elapsed() >= ANIM_INTERVAL)
        {
            self.y2_dlp.last_anim = Some(Instant::now());
            self.ui.y2_dlp.anim_frame = self.ui.y2_dlp.anim_frame.wrapping_add(1);
            self.dirty.mark_render();
        }
        self.y2_dlp_scan_new_songs();
    }

    /// The queue ran dry after finishing new songs: one quick scan (unchanged
    /// folders are skipped) puts them in the library; its toast says how
    /// many were added. Waits while another scan runs or the player sleeps.
    fn y2_dlp_scan_new_songs(&mut self) {
        if !self.y2_dlp.scan_due
            || self.model.library.scanning
            || self.sleep_prepared
            || self.model.sources.is_empty()
        {
            return;
        }
        if self.scanner.scan(self.model.sources.clone()).is_ok() {
            self.y2_dlp.scan_due = false;
            self.model.apply(Event::LibraryScanStarted);
            self.dirty.mark_render();
        }
    }
}
