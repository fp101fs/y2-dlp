//! Typed IPC contract and domain helpers for the on-device `y2-dlp` downloader.
use serde::{Deserialize, Serialize};

pub const DEFAULT_SOCKET_PATH: &str = "/run/y2-dlp/control.sock";
pub const DEFAULT_STATUS_PATH: &str = "/run/y2-dlp/status.json";

/// How long Reborn waits for a search reply. The daemon gives `yt-dlp ytsearch`
/// 60 s (a warm search takes ~20 s on the MT6582, a cold one after boot longer)
/// and answers with "Search timed out, try again" itself; this must outlast it.
pub const SEARCH_TIMEOUT_SECS: u64 = 75;
// Reborn must wait longer than the daemon's own 60 s search timeout.
const _: () = assert!(SEARCH_TIMEOUT_SECS > 60);
pub const SEARCH_TIMEOUT_MESSAGE: &str = "Search timed out, try again";

pub const AUDIO_FORMATS: [&str; 3] = ["m4a", "opus", "mp3"];
pub const OUTPUT_DIRS: [&str; 2] = ["/media/sd/Music/y2-dlp", "/media/sd/Music"];

/// Requests the UI sends to the `y2-dlp` background worker.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Y2DlpRequest {
    Refresh,
    Enqueue {
        url: String,
        title: String,
        channel: String,
        /// Add Video: a film (H.264, at most 480p) into Videos, not the sound into Music.
        video: bool,
    },
    Cancel(String),
    Retry(String),
    ClearFinished,
    TogglePause,
    ScanQueue,
    Search(String),
    SetFormat(String),
    SetOutputDir(String),
    UpdateYtDlp,
    /// A one-time phone address for a song's Edit Metadata (or, with `delete`,
    /// Delete Track): the hold menu shows it as a QR code.
    IssueToken {
        path: String,
        delete: bool,
    },
    /// Fix Tags with AI: songs and/or folders of the library (a folder is
    /// every song under it). Progress then shows in `Y2DlpStatus::ai_retag`.
    AiRetag(Vec<String>),
    /// Fix All Tags with AI: every song of the library.
    AiRetagAll,
    /// Stop the AI job after the song in hand.
    AiRetagCancel,
    /// Undo AI Tags: put back the tags of the last AI run.
    AiUndo,
}

#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
pub struct Y2DlpItem {
    #[serde(default)]
    pub id: String,
    #[serde(default)]
    pub url: String,
    #[serde(default)]
    pub title: String,
    #[serde(default)]
    pub channel: String,
    /// `audio` or `video` (empty from a daemon that predates Add Video: audio).
    #[serde(default)]
    pub mode: String,
    #[serde(default)]
    pub state: String,
    #[serde(default)]
    pub percent: f32,
    #[serde(default)]
    pub speed: String,
    #[serde(default)]
    pub eta: String,
    #[serde(default)]
    pub error: String,
    #[serde(default)]
    pub output_path: String,
    /// Real yt-dlp phase parsed by the daemon: `starting`, `extracting`,
    /// `solving`, `downloading`, `converting`, `finishing`; empty when idle
    /// (or from a daemon that predates phases).
    #[serde(default)]
    pub phase: String,
    /// Short human label for the phase, e.g. "Solving puzzle… this is normal".
    #[serde(default)]
    pub detail: String,
    /// Seconds the current phase has been running (daemon clock).
    #[serde(default)]
    pub phase_elapsed: u32,
}

#[derive(Clone, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct Y2DlpSearchResult {
    #[serde(default)]
    pub id: String,
    #[serde(default)]
    pub title: String,
    #[serde(default)]
    pub channel: String,
    #[serde(default)]
    pub duration_sec: u64,
    #[serde(default)]
    pub duration_str: String,
    #[serde(default)]
    pub url: String,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct Y2DlpConfig {
    #[serde(default = "default_audio_format")]
    pub audio_format: String,
    #[serde(default = "default_output_dir")]
    pub output_dir: String,
    #[serde(default = "default_port")]
    pub listen_port: u16,
}

impl Default for Y2DlpConfig {
    fn default() -> Self {
        Self {
            audio_format: default_audio_format(),
            output_dir: default_output_dir(),
            listen_port: default_port(),
        }
    }
}

fn default_audio_format() -> String {
    "m4a".into()
}

fn default_output_dir() -> String {
    OUTPUT_DIRS[0].into()
}

fn default_port() -> u16 {
    8080
}

#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
pub struct Y2DlpStatus {
    #[serde(default)]
    pub paused: bool,
    #[serde(default)]
    pub wifi_ip: String,
    #[serde(default)]
    pub web_url: String,
    #[serde(default)]
    pub yt_dlp_version: String,
    #[serde(default)]
    pub updating: bool,
    #[serde(default)]
    pub update_message: String,
    #[serde(default)]
    pub config: Y2DlpConfig,
    #[serde(default)]
    pub active: Option<Y2DlpItem>,
    #[serde(default)]
    pub queued_count: usize,
    #[serde(default)]
    pub items: Vec<Y2DlpItem>,
    /// The AI re-tag job (idle from a daemon that predates it).
    #[serde(default)]
    pub ai_retag: Y2DlpAiJob,
}

/// The daemon's AI re-tag job, `status.ai_retag`. States: `idle` (never ran),
/// `running`, `waiting` (the AI's rate limit: it goes on by itself after
/// `resume_in` s), `cancelling`, `undoing`; at the end `done`, `cancelled`,
/// `undone` or `error` (`message` says why).
#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
pub struct Y2DlpAiJob {
    #[serde(default)]
    pub state: String,
    #[serde(default)]
    pub running: bool,
    #[serde(default)]
    pub done: usize,
    #[serde(default)]
    pub total: usize,
    /// Songs changed (for an undo: songs put back).
    #[serde(default)]
    pub fixed: usize,
    /// Songs left as they were (for an undo: changed since, or gone).
    #[serde(default)]
    pub skipped: usize,
    #[serde(default)]
    pub current: String,
    #[serde(default)]
    pub message: String,
    #[serde(default)]
    pub run: String,
    #[serde(default)]
    pub resume_in: u64,
    /// AI runs that can still be undone (0: Undo AI Tags has nothing to do).
    #[serde(default)]
    pub undo_runs: usize,
    #[serde(default)]
    pub started_at: f64,
    #[serde(default)]
    pub finished_at: f64,
}

/// Whether an AI job state is an end state the owner should hear about.
fn ai_ended(state: &str) -> bool {
    matches!(state, "done" | "cancelled" | "undone" | "error")
}

/// "1 song" / "3 songs".
fn songs(n: usize) -> String {
    if n == 1 {
        "1 song".into()
    } else {
        format!("{n} songs")
    }
}

/// Notice when an AI job is accepted: one song is just being asked about.
pub fn ai_start_notice(total: usize) -> String {
    if total <= 1 {
        "Asking the AI...".into()
    } else {
        format!("Fixing tags of {} with AI...", songs(total))
    }
}

/// One line of progress while the AI job runs; `None` when none runs.
pub fn ai_progress(job: &Y2DlpAiJob) -> Option<String> {
    let count = format!("{}/{}", job.done, job.total);
    match job.state.as_str() {
        "running" if job.total <= 1 => Some("Asking the AI...".into()),
        "running" => Some(format!("Fixing tags {count} · {} fixed", job.fixed)),
        "waiting" => Some(format!(
            "AI is busy, going on in {}",
            format_elapsed(job.resume_in.min(u64::from(u32::MAX)) as u32)
        )),
        "cancelling" => Some("Stopping after this song...".into()),
        "undoing" => Some(format!("Undoing AI tags {count}")),
        _ => None,
    }
}

/// The notice for an AI job that has ended; `None` while it runs or idles.
/// "312 fixed, 9 left as they were".
pub fn ai_end_notice(job: &Y2DlpAiJob) -> Option<String> {
    let counts = format!("{} fixed, {} left as they were", job.fixed, job.skipped);
    let msg = job.message.trim();
    Some(match job.state.as_str() {
        "done" if job.total == 1 && job.fixed == 1 => "Tags fixed".into(),
        "done" if job.total == 1 => "Tags left as they were".into(),
        "done" => counts,
        "cancelled" => format!("Stopped: {counts}"),
        "undone" if !msg.is_empty() => msg.to_owned(),
        "undone" if job.skipped > 0 => format!(
            "Put back {}, {} changed since",
            songs(job.fixed),
            job.skipped
        ),
        "undone" => format!("Put back {}", songs(job.fixed)),
        "error" if msg.is_empty() => "Fixing tags stopped".into(),
        "error" if msg.starts_with("Stopped") => msg.to_owned(),
        "error" => format!("Fixing tags stopped: {msg}"),
        _ => return None,
    })
}

/// Watches daemon statuses for an AI job that ends, to tell the owner once.
/// A job that ended before the first status (before Reborn started) is not
/// told; a fast one (an empty undo) still is, by its new `finished_at`.
#[derive(Clone, Debug, Default)]
pub struct AiJobWatch {
    /// `finished_at` of the last end told (or seen first); `None` before the first status.
    last_end: Option<f64>,
}

impl AiJobWatch {
    /// Feed every status; the end notice once per job that ends.
    pub fn observe(&mut self, status: &Y2DlpStatus) -> Option<String> {
        let job = &status.ai_retag;
        let end = if ai_ended(&job.state) {
            job.finished_at
        } else {
            0.0
        };
        let last = self.last_end.replace(end)?;
        if end == 0.0 || end == last {
            return None;
        }
        ai_end_notice(job)
    }
}

/// Envelope returned by the `y2-dlp` Unix domain socket IPC.
#[derive(Clone, Debug, Default, Deserialize)]
pub struct Y2DlpIpcResponse {
    #[serde(default)]
    pub ok: bool,
    #[serde(default)]
    pub error: String,
    #[serde(default)]
    pub message: String,
    #[serde(default)]
    pub added: usize,
    #[serde(default)]
    pub status: Option<Y2DlpStatus>,
    #[serde(default)]
    pub results: Vec<Y2DlpSearchResult>,
    /// `issue_token`: the one-time token and the companion address that carries it.
    #[serde(default)]
    pub token: String,
    #[serde(default)]
    pub url: String,
    /// `ai_retag` / `ai_retag_all`: songs the job will look at, and names
    /// left out (outside the library, missing, not audio).
    #[serde(default)]
    pub total: usize,
    #[serde(default)]
    pub ignored: usize,
    /// `ai_retag_cancel`: a running job was asked to stop.
    #[serde(default)]
    pub cancelled: bool,
    /// The AI job as the command left it.
    #[serde(default)]
    pub ai_retag: Option<Y2DlpAiJob>,
}

/// Cycle to the next supported audio format (`m4a` -> `opus` -> `mp3` -> `m4a`).
pub fn next_audio_format(current: &str) -> &'static str {
    let idx = AUDIO_FORMATS
        .iter()
        .position(|&f| f.eq_ignore_ascii_case(current))
        .unwrap_or(0);
    AUDIO_FORMATS[(idx + 1) % AUDIO_FORMATS.len()]
}

/// Cycle to the next safe microSD output directory.
pub fn next_output_dir(current: &str) -> &'static str {
    let idx = OUTPUT_DIRS.iter().position(|&d| d == current).unwrap_or(0);
    OUTPUT_DIRS[(idx + 1) % OUTPUT_DIRS.len()]
}

/// Phases before the first byte arrives: yt-dlp start-up, page/player
/// fetches and YouTube's JS challenge in QuickJS (~2 min on the MT6582).
pub fn is_preparing(item: &Y2DlpItem) -> bool {
    matches!(item.phase.as_str(), "starting" | "extracting" | "solving")
}

/// Whether the item's status shows animated dots (no real percentage).
pub fn animates(item: &Y2DlpItem) -> bool {
    is_preparing(item)
        || matches!(item.phase.as_str(), "converting" | "finishing")
        || (item.phase.is_empty() && item.state == "converting")
}

/// Animated ellipsis for `frame` (advanced every 500 ms): ".", "..", "...".
pub fn dots(frame: u32) -> &'static str {
    [".", "..", "..."][(frame % 3) as usize]
}

/// `m:ss` for a phase's elapsed seconds.
pub fn format_elapsed(secs: u32) -> String {
    format!("{}:{:02}", secs / 60, secs % 60)
}

/// Compact status text for a queue item row; `frame` animates the dots.
pub fn item_summary(item: &Y2DlpItem, frame: u32) -> String {
    if is_preparing(item) {
        return format!("Preparing{}", dots(frame));
    }
    match item.phase.as_str() {
        "converting" => return format!("Converting audio{}", dots(frame)),
        "finishing" => {
            let label = if item.detail.is_empty() {
                "Finishing"
            } else {
                item.detail.as_str()
            };
            return format!("{label}{}", dots(frame));
        }
        _ => {}
    }
    match item.state.as_str() {
        "downloading" => {
            let pct = item.percent.clamp(0.0, 100.0);
            if !item.speed.is_empty() && !item.eta.is_empty() {
                format!("{pct:.0}% · {} · {}", item.speed, item.eta)
            } else if !item.speed.is_empty() {
                format!("{pct:.0}% · {}", item.speed)
            } else {
                format!("Downloading {pct:.0}%")
            }
        }
        "converting" => format!("Converting audio{}", dots(frame)),
        "queued" => "Queued".into(),
        "done" => "Done".into(),
        "error" => {
            if item.error.is_empty() {
                "Failed · Select to retry".into()
            } else {
                format!("Failed: {}", item.error)
            }
        }
        other => other.into(),
    }
}

/// Extra line under the summary for slow phases: the real sub-step, how long
/// it has run, and (while preparing) that the step can take up to 3 minutes
/// (the challenge solve alone is ~110 s on the Y2).
pub fn item_hint(item: &Y2DlpItem) -> Option<String> {
    let slow = is_preparing(item) || item.phase == "converting";
    if !slow {
        return None;
    }
    let mut parts: Vec<String> = Vec::new();
    if !item.detail.is_empty() {
        parts.push(item.detail.clone());
    }
    parts.push(format_elapsed(item.phase_elapsed));
    if is_preparing(item) {
        parts.push("this step takes up to 3 min".into());
    }
    Some(parts.join(" · "))
}

/// True while the daemon's AI job runs (its status is then followed).
pub fn ai_running(status: &Y2DlpStatus) -> bool {
    status.ai_retag.running
        || matches!(
            status.ai_retag.state.as_str(),
            "running" | "waiting" | "cancelling" | "undoing"
        )
}

/// True while the daemon is downloading or has songs waiting.
pub fn has_work(status: &Y2DlpStatus) -> bool {
    status.active.is_some() || status.queued_count > 0
}

/// Watches daemon statuses for a queue that finished something new and then
/// ran dry: the new files are not in the library until it is scanned, once.
#[derive(Clone, Debug, Default)]
pub struct DrainWatch {
    /// Ids already `done` in the last status; `None` before the first, so
    /// downloads finished before the player started do not count.
    known_done: Option<std::collections::HashSet<String>>,
    /// A new download finished since the last drained queue.
    finished: bool,
}

impl DrainWatch {
    /// Feed every status; true once per drained queue that finished at
    /// least one new download.
    pub fn observe(&mut self, status: &Y2DlpStatus) -> bool {
        let done: std::collections::HashSet<String> = status
            .items
            .iter()
            .filter(|i| i.state == "done")
            .map(|i| i.id.clone())
            .collect();
        if let Some(known) = &self.known_done {
            if done.iter().any(|id| !known.contains(id)) {
                self.finished = true;
            }
        }
        self.known_done = Some(done);
        if self.finished && !has_work(status) {
            self.finished = false;
            return true;
        }
        false
    }
}

/// A failed IPC read in the owner's words. A socket read timeout surfaces as
/// `WouldBlock` (EAGAIN, "Resource temporarily unavailable") on Linux or
/// `TimedOut`; neither raw OS text belongs on screen.
pub fn ipc_read_error(kind: std::io::ErrorKind, searching: bool) -> String {
    use std::io::ErrorKind::{TimedOut, WouldBlock};
    match (kind, searching) {
        (WouldBlock | TimedOut, true) => SEARCH_TIMEOUT_MESSAGE.into(),
        (WouldBlock | TimedOut, false) => "Downloader is busy, try again".into(),
        _ => "Lost connection to the downloader, try again".into(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ipc_timeouts_read_as_friendly_text() {
        use std::io::ErrorKind;
        // EAGAIN from a timed-out read on the Y2 (Linux: os error 11).
        #[cfg(target_os = "linux")]
        assert_eq!(
            ipc_read_error(std::io::Error::from_raw_os_error(11).kind(), true),
            "Search timed out, try again"
        );
        assert_eq!(
            ipc_read_error(ErrorKind::WouldBlock, true),
            SEARCH_TIMEOUT_MESSAGE
        );
        assert_eq!(
            ipc_read_error(ErrorKind::TimedOut, true),
            SEARCH_TIMEOUT_MESSAGE
        );
        assert_eq!(
            ipc_read_error(ErrorKind::WouldBlock, false),
            "Downloader is busy, try again"
        );
        assert!(!ipc_read_error(ErrorKind::ConnectionReset, true).contains("os error"));
    }

    fn status_of(items: &[(&str, &str)], queued: usize) -> Y2DlpStatus {
        let items: Vec<Y2DlpItem> = items
            .iter()
            .map(|(id, state)| {
                serde_json::from_value(serde_json::json!({"id": id, "state": state}))
                    .expect("item JSON")
            })
            .collect();
        Y2DlpStatus {
            active: items.iter().find(|i| i.state == "downloading").cloned(),
            queued_count: queued,
            items,
            ..Y2DlpStatus::default()
        }
    }

    #[test]
    fn a_drained_queue_asks_for_one_scan() {
        let mut watch = DrainWatch::default();
        // Songs finished before the player started are already scanned.
        assert!(!watch.observe(&status_of(&[("a", "done")], 0)));
        assert!(!watch.observe(&status_of(&[("a", "done"), ("b", "downloading")], 1)));
        // b finished but c is still waiting: not yet.
        assert!(!watch.observe(&status_of(&[("a", "done"), ("b", "done")], 1)));
        assert!(!watch.observe(&status_of(
            &[("a", "done"), ("b", "done"), ("c", "downloading")],
            0
        )));
        // c failed and the queue ran dry: b is new, so scan once.
        let drained = status_of(&[("a", "done"), ("b", "done"), ("c", "error")], 0);
        assert!(watch.observe(&drained));
        assert!(!watch.observe(&drained));
        // A queue that only failed, or was cleared, asks for nothing.
        assert!(!watch.observe(&status_of(&[("d", "error")], 0)));
        assert!(!watch.observe(&status_of(&[], 0)));
    }

    fn ai_status(job: serde_json::Value) -> Y2DlpStatus {
        serde_json::from_value(serde_json::json!({"ai_retag": job})).expect("status JSON")
    }

    #[test]
    fn parses_the_ai_job_and_its_command_replies() {
        // A daemon that predates the AI job: idle, nothing to undo.
        let old: Y2DlpStatus = serde_json::from_str(r#"{"paused": false}"#).expect("old status");
        assert_eq!(old.ai_retag, Y2DlpAiJob::default());
        assert!(!ai_running(&old));

        let raw = r#"{"ok": true, "total": 12, "ignored": 1, "ai_retag": {
            "state": "running", "running": true, "done": 0, "total": 12, "fixed": 0,
            "skipped": 0, "current": "/media/sd/Music/a.mp3", "message": "", "run": "r1",
            "resume_in": 0, "undo_runs": 2, "started_at": 1766000000.5, "finished_at": 0.0}}"#;
        let resp: Y2DlpIpcResponse = serde_json::from_str(raw).expect("ai_retag reply");
        assert!(resp.ok);
        assert_eq!((resp.total, resp.ignored), (12, 1));
        let job = resp.ai_retag.expect("job");
        assert_eq!(job.undo_runs, 2);
        assert_eq!(job.current, "/media/sd/Music/a.mp3");

        let cancel: Y2DlpIpcResponse =
            serde_json::from_str(r#"{"ok": true, "cancelled": true}"#).expect("cancel reply");
        assert!(cancel.cancelled);
        let busy: Y2DlpIpcResponse = serde_json::from_str(
            r#"{"ok": false, "error": "Fixing tags with AI is already running"}"#,
        )
        .expect("busy reply");
        assert!(!busy.ok && busy.error.contains("already running"));
    }

    #[test]
    fn ai_progress_reads_each_running_state() {
        let mut job = ai_status(serde_json::json!({
            "state": "running", "running": true, "done": 40, "total": 312, "fixed": 31
        }))
        .ai_retag;
        assert_eq!(
            ai_progress(&job).as_deref(),
            Some("Fixing tags 40/312 · 31 fixed")
        );
        job.total = 1;
        assert_eq!(ai_progress(&job).as_deref(), Some("Asking the AI..."));
        job.state = "waiting".into();
        job.resume_in = 75;
        assert_eq!(
            ai_progress(&job).as_deref(),
            Some("AI is busy, going on in 1:15")
        );
        job.state = "cancelling".into();
        assert_eq!(
            ai_progress(&job).as_deref(),
            Some("Stopping after this song...")
        );
        job.state = "undoing".into();
        job.done = 3;
        job.total = 10;
        assert_eq!(ai_progress(&job).as_deref(), Some("Undoing AI tags 3/10"));
        for ended in ["idle", "done", "cancelled", "undone", "error", ""] {
            job.state = ended.into();
            assert_eq!(ai_progress(&job), None, "{ended}");
        }
        assert_eq!(ai_start_notice(1), "Asking the AI...");
        assert_eq!(ai_start_notice(0), "Asking the AI...");
        assert_eq!(ai_start_notice(12), "Fixing tags of 12 songs with AI...");
    }

    #[test]
    fn ai_end_notices_say_what_happened() {
        let notice = |job: serde_json::Value| ai_end_notice(&ai_status(job).ai_retag);
        use serde_json::json;
        assert_eq!(
            notice(json!({"state": "done", "total": 321, "fixed": 312, "skipped": 9})).as_deref(),
            Some("312 fixed, 9 left as they were")
        );
        assert_eq!(
            notice(json!({"state": "done", "total": 1, "fixed": 1})).as_deref(),
            Some("Tags fixed")
        );
        assert_eq!(
            notice(json!({"state": "done", "total": 1, "skipped": 1})).as_deref(),
            Some("Tags left as they were")
        );
        assert_eq!(
            notice(json!({"state": "cancelled", "total": 50, "fixed": 4, "skipped": 2})).as_deref(),
            Some("Stopped: 4 fixed, 2 left as they were")
        );
        assert_eq!(
            notice(json!({"state": "undone", "fixed": 4})).as_deref(),
            Some("Put back 4 songs")
        );
        assert_eq!(
            notice(json!({"state": "undone", "fixed": 1, "skipped": 2})).as_deref(),
            Some("Put back 1 song, 2 changed since")
        );
        assert_eq!(
            notice(json!({"state": "undone", "message": "Nothing to undo"})).as_deref(),
            Some("Nothing to undo")
        );
        assert_eq!(
            notice(json!({"state": "error", "message": "AI unreachable"})).as_deref(),
            Some("Fixing tags stopped: AI unreachable")
        );
        assert_eq!(
            notice(json!({"state": "error", "message": "Stopped: boom"})).as_deref(),
            Some("Stopped: boom")
        );
        assert_eq!(
            notice(json!({"state": "error"})).as_deref(),
            Some("Fixing tags stopped")
        );
        for quiet in ["idle", "running", "waiting", "cancelling", "undoing"] {
            assert_eq!(notice(json!({"state": quiet})), None, "{quiet}");
        }
    }

    #[test]
    fn an_ai_job_that_ends_is_told_once() {
        use serde_json::json;
        let mut watch = AiJobWatch::default();
        // A job that ended before Reborn started is old news.
        let old = ai_status(json!({"state": "done", "fixed": 3, "total": 5, "finished_at": 10.0}));
        assert_eq!(watch.observe(&old), None);
        assert_eq!(watch.observe(&old), None);

        let running = ai_status(json!({"state": "running", "running": true, "total": 5}));
        assert!(ai_running(&running));
        assert_eq!(watch.observe(&running), None);
        let done = ai_status(
            json!({"state": "done", "total": 5, "fixed": 4, "skipped": 1, "finished_at": 20.0}),
        );
        assert!(!ai_running(&done));
        assert_eq!(
            watch.observe(&done).as_deref(),
            Some("4 fixed, 1 left as they were")
        );
        assert_eq!(watch.observe(&done), None);

        // An empty undo ends before any poll sees it running: still told.
        let undone = ai_status(
            json!({"state": "undone", "message": "Nothing to undo", "finished_at": 30.0}),
        );
        assert_eq!(watch.observe(&undone).as_deref(), Some("Nothing to undo"));
        assert_eq!(watch.observe(&undone), None);

        // A restarted daemon is idle again: nothing to tell.
        assert_eq!(watch.observe(&ai_status(json!({"state": "idle"}))), None);

        // Seen idle first, then the same end comes back: told once.
        let mut fresh = AiJobWatch::default();
        assert_eq!(fresh.observe(&ai_status(json!({"state": "idle"}))), None);
        assert_eq!(
            fresh
                .observe(&ai_status(
                    json!({"state": "cancelled", "fixed": 1, "finished_at": 5.0})
                ))
                .as_deref(),
            Some("Stopped: 1 fixed, 0 left as they were")
        );
    }

    #[test]
    fn cycles_formats_and_output_dirs_safely() {
        assert_eq!(next_audio_format("m4a"), "opus");
        assert_eq!(next_audio_format("opus"), "mp3");
        assert_eq!(next_audio_format("mp3"), "m4a");
        assert_eq!(next_audio_format("unknown"), "opus");

        assert_eq!(next_output_dir(OUTPUT_DIRS[0]), OUTPUT_DIRS[1]);
        assert_eq!(next_output_dir(OUTPUT_DIRS[1]), OUTPUT_DIRS[0]);
    }

    #[test]
    fn parses_daemon_status_and_search_responses() {
        let raw = r#"{
            "ok": true,
            "status": {
                "paused": false,
                "wifi_ip": "192.168.1.42",
                "web_url": "http://192.168.1.42:8080",
                "yt_dlp_version": "2025.03.31",
                "config": {
                    "audio_format": "opus",
                    "output_dir": "/media/sd/Music/y2-dlp",
                    "listen_port": 8080
                },
                "queued_count": 1,
                "items": [{
                    "id": "a1",
                    "title": "Track A",
                    "state": "downloading",
                    "percent": 42.3,
                    "speed": "1.2MiB/s",
                    "eta": "00:02"
                }]
            }
        }"#;
        let parsed: Y2DlpIpcResponse = serde_json::from_str(raw).expect("valid status JSON");
        assert!(parsed.ok);
        let status = parsed.status.expect("status present");
        assert_eq!(status.wifi_ip, "192.168.1.42");
        assert_eq!(status.config.audio_format, "opus");
        assert_eq!(status.items.len(), 1);
        assert_eq!(item_summary(&status.items[0], 0), "42% · 1.2MiB/s · 00:02");
        assert_eq!(item_hint(&status.items[0]), None);
    }

    #[test]
    fn summarises_real_phases_with_animated_dots() {
        let raw = r#"{"id": "a", "state": "downloading", "percent": 0.0,
            "phase": "solving", "detail": "Solving puzzle… this is normal", "phase_elapsed": 65}"#;
        let mut item: Y2DlpItem = serde_json::from_str(raw).expect("item JSON");
        assert!(is_preparing(&item) && animates(&item));
        assert_eq!(item_summary(&item, 0), "Preparing.");
        assert_eq!(item_summary(&item, 1), "Preparing..");
        assert_eq!(item_summary(&item, 2), "Preparing...");
        assert_eq!(item_summary(&item, 3), "Preparing.");
        assert_eq!(
            item_hint(&item).as_deref(),
            Some("Solving puzzle… this is normal · 1:05 · this step takes up to 3 min")
        );

        item.state = "converting".into();
        item.phase = "converting".into();
        item.detail = "Re-encoding audio".into();
        item.phase_elapsed = 12;
        assert_eq!(item_summary(&item, 1), "Converting audio..");
        assert_eq!(
            item_hint(&item).as_deref(),
            Some("Re-encoding audio · 0:12")
        );

        item.phase = "finishing".into();
        item.detail = "Embedding cover art".into();
        assert_eq!(item_summary(&item, 2), "Embedding cover art...");
        assert_eq!(item_hint(&item), None);

        // A daemon without phases still reads as before.
        let legacy: Y2DlpItem =
            serde_json::from_str(r#"{"state": "converting"}"#).expect("legacy JSON");
        assert_eq!(item_summary(&legacy, 0), "Converting audio.");
        assert!(animates(&legacy));
    }
}
