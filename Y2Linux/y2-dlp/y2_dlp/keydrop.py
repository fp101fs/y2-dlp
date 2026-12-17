"""One-shot SSH public-key import from the microSD card.

A key dropped at /media/sd/y2-dlp/authorized_keys is appended to the Y2's
USB-only SSH key list and removed from the card. The daemon checks every few
seconds, so it works whenever the card mounts (boot order or hot-insert).
Physical access already allows reflashing, so this grants nothing new.
"""

from __future__ import annotations

import os
import re

from .sdcard import short_write

KEYDROP_PATH = "/media/sd/y2-dlp/authorized_keys"
AUTHORIZED_KEYS = "/data/ssh/authorized_keys.d/authorized_keys"
KEY_RE = re.compile(r"^(ssh-(ed25519|rsa)|ecdsa-sha2-nistp(256|384|521)|sk-ssh-ed25519@openssh\.com) [A-Za-z0-9+/=]+( .*)?$")


def import_keydrop(
    drop: str = KEYDROP_PATH,
    dest: str = AUTHORIZED_KEYS,
    sd_root: str | None = "/media/sd",
) -> int:
    """Import valid keys from `drop` into `dest`; return how many were added."""
    if sd_root is not None and not os.path.ismount(sd_root):
        return 0
    if os.path.islink(drop) or not os.path.isfile(drop):
        return 0
    try:
        with open(drop, encoding="utf-8", errors="replace") as f:
            keys = [ln.strip() for ln in f.read(65536).splitlines() if KEY_RE.match(ln.strip())]
        os.makedirs(os.path.dirname(dest), mode=0o700, exist_ok=True)
        existing: set[str] = set()
        if os.path.isfile(dest):
            with open(dest, encoding="utf-8", errors="replace") as f:
                existing = {ln.strip() for ln in f}
        new = [k for k in keys if k not in existing]
        if new:
            fd = os.open(dest, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as f:
                f.write("".join(k + "\n" for k in new))
        os.chmod(dest, 0o600)
        # The card is read-only between writes: unlock it to remove the drop.
        if sd_root is None:
            os.remove(drop)
        else:
            with short_write():
                os.remove(drop)
    except OSError:
        return 0
    if new:
        try:
            with open("/dev/kmsg", "w") as kmsg:
                kmsg.write(f"y2-dlp: imported {len(new)} SSH key(s) from microSD\n")
        except OSError:
            pass
    return len(new)
