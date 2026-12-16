//! Whether the kernel delivered a Power press while the player slept. The Power IRQ count alone
//! is not proof: on 2026-12-02 (9.3.46, boot 50b4e131) a maintenance-timer return (`wake=0x1`,
//! `timer_wake=1`) found the `mtk-pmic-keys` count 2 higher although nobody touched the player, and
//! the screen came on. The key driver reads the debounced PMIC state at each IRQ and reports a key
//! down only for a real press, so a press is a `KEY_POWER` down event on its input device. The
//! device is opened before the kernel entry, so evdev keeps every event of the sleep for us
//! (Reborn reopens its own handles after the wake and never sees these).
// SPDX-License-Identifier: GPL-2.0-only
use std::fs::{File, OpenOptions};
use std::io::{ErrorKind, Read};
use std::os::unix::fs::OpenOptionsExt;
use y2p_core::Root;

/// The PMIC key driver's input device name.
const DEVICE_NAME: &str = "mtk-pmic-keys";
const EV_SYN: u16 = 0;
const EV_KEY: u16 = 1;
const SYN_DROPPED: u16 = 3;
const KEY_POWER: u16 = 116;
/// `struct input_event` as the kernel writes it: two `__kernel_ulong_t` (seconds, microseconds),
/// then type, code (u16) and value (i32). 16 bytes on the player.
const EVENT_SIZE: usize = 2 * std::mem::size_of::<libc::c_ulong>() + 8;
/// Reads per check; a sleep queues a handful of events, evdev holds at most a few hundred.
const MAX_READS: usize = 32;

/// The open Power key input device of one kernel entry.
pub struct PowerKey(File);

impl PowerKey {
    /// Open the device (non-blocking) before an entry; `None` when the player has none or it
    /// cannot be opened (the IRQ counts alone decide then, as before).
    pub fn open(root: &Root) -> Option<Self> {
        let event = root
            .glob("/sys/class/input/event*")
            .into_iter()
            .find(|dir| {
                std::fs::read_to_string(dir.join("device/name"))
                    .is_ok_and(|name| name.trim() == DEVICE_NAME)
            })?;
        let name = event.file_name()?.to_str()?;
        OpenOptions::new()
            .read(true)
            .custom_flags(libc::O_NONBLOCK | libc::O_CLOEXEC)
            .open(root.path(&format!("/dev/input/{name}")))
            .ok()
            .map(Self)
    }

    /// Whether a Power down event arrived since the open: `None` when that is unknown (a read
    /// error or evdev dropped events).
    pub fn pressed(&mut self) -> Option<bool> {
        let mut pending = Vec::new();
        let mut buffer = [0u8; EVENT_SIZE * 16];
        for _ in 0..MAX_READS {
            match self.0.read(&mut buffer) {
                Ok(0) => break,
                Ok(n) => pending.extend_from_slice(&buffer[..n]),
                Err(e) if e.kind() == ErrorKind::WouldBlock => break,
                Err(e) if e.kind() == ErrorKind::Interrupted => continue,
                Err(_) => return None,
            }
        }
        press_in(&pending)
    }
}

/// A `KEY_POWER` down (or repeat) among whole events; `None` once evdev reported lost events.
fn press_in(bytes: &[u8]) -> Option<bool> {
    let mut pressed = false;
    for event in bytes.as_chunks::<EVENT_SIZE>().0 {
        let [k0, k1, c0, c1, v0, v1, v2, v3] = event[EVENT_SIZE - 8..] else {
            return None;
        };
        let kind = u16::from_ne_bytes([k0, k1]);
        let code = u16::from_ne_bytes([c0, c1]);
        let value = i32::from_ne_bytes([v0, v1, v2, v3]);
        if kind == EV_SYN && code == SYN_DROPPED {
            return None;
        }
        pressed |= kind == EV_KEY && code == KEY_POWER && value != 0;
    }
    Some(pressed)
}

/// One event as the kernel writes it (tests).
#[cfg(test)]
pub fn event(kind: u16, code: u16, value: i32) -> Vec<u8> {
    let mut bytes = vec![0u8; EVENT_SIZE - 8];
    bytes.extend_from_slice(&kind.to_ne_bytes());
    bytes.extend_from_slice(&code.to_ne_bytes());
    bytes.extend_from_slice(&value.to_ne_bytes());
    bytes
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_a_power_down_is_a_press() {
        let release = [event(EV_KEY, KEY_POWER, 0), event(EV_SYN, 0, 0)].concat();
        assert_eq!(press_in(&release), Some(false));
        let press = [event(EV_KEY, KEY_POWER, 1), event(EV_SYN, 0, 0)].concat();
        assert_eq!(press_in(&press), Some(true));
        assert_eq!(press_in(&event(EV_KEY, 114, 1)), Some(false));
        assert_eq!(press_in(&event(EV_SYN, SYN_DROPPED, 0)), None);
        assert_eq!(press_in(&[]), Some(false));
    }
}
