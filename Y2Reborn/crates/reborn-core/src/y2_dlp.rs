//! Typed IPC contract and domain helpers for the on-device `y2-dlp` downloader.
use serde::{Deserialize, Serialize};

pub const DEFAULT_SOCKET_PATH: &str = "/run/y2-dlp/control.sock";
pub const DEFAULT_STATUS_PATH: &str = "/run/y2-dlp/status.json";

pub const AUDIO_FORMATS: [&str; 3] = ["m4a", "opus", "mp3"];
pub const OUTPUT_DIRS: [&str; 2] = ["/mnt/sdcard/Music/y2-dlp", "/mnt/sdcard/Music"];

/// Requests the UI sends to the `y2-dlp` background worker.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Y2DlpRequest {
    Refresh,
    Enqueue {
        url: String,
        title: String,
        channel: String,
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

/// Compact secondary status text for a queue item row.
pub fn item_summary(item: &Y2DlpItem) -> String {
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
        "converting" => "Converting audio…".into(),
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

#[cfg(test)]
mod tests {
    use super::*;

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
                    "output_dir": "/mnt/sdcard/Music/y2-dlp",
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
        assert_eq!(item_summary(&status.items[0]), "42% · 1.2MiB/s · 00:02");
    }
}
