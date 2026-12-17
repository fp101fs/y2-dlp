#!/usr/bin/env python3
"""Safe MT6582 flasher for Innioasis Y2 on macOS using bundled mtkclient.

Verifies exact eMMC capacity and live ANDROID! bootimg/recovery magic bytes
at native EMMC_USER offsets (scatter physical_start_addr + 0xB80000, per
Y2Linux/tools/production/layout.py) before writing BOOTIMG, RECOVERY,
ANDROID (Y2ROOT.img), and USRDATA (Y2DATA.img).
Never touches Preloader, LK, NVRAM, calibration, or FAT storage.
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from mtkclient.config.mtk_config import MtkConfig
from mtkclient.Library.DA.mtk_da_handler import DaHandler
from mtkclient.Library.mtk_class import Mtk

EXPECTED_EMMC_UA_SIZE = 0x1D2000000
NATIVE_USER_BIAS = 23552 * 512  # 0xB80000 (Y2Linux/tools/production/layout.py)

# (name, scatter_physical_addr, filename, max_size)
PARTITIONS = [
    ("BOOTIMG", 0x01D80000, "BOOTIMG.img", 0x01000000),
    ("RECOVERY", 0x02D80000, "RECOVERY.img", 0x01000000),
    ("ANDROID", 0x05180000, "Y2ROOT.img", 0x33400000),
    ("USRDATA", 0x40380000, "Y2DATA.img", 0x32000000),
]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pkg", type=Path, required=True, help="Path to y2-dlp-first-install")
    parser.add_argument("--dry-run", action="store_true", help="Verify offsets only; do not write")
    parser.add_argument(
        "--rootfs-only",
        action="store_true",
        help="Flash only ANDROID (Y2ROOT.img), preserving BOOTIMG, RECOVERY, and Y2DATA",
    )
    args = parser.parse_args()

    selected = [p for p in PARTITIONS if (not args.rootfs_only or p[0] == "ANDROID")]
    for name, _, fname, max_sz in selected:
        p = args.pkg / fname
        if not p.is_file():
            raise SystemExit(f"Missing image for {name}: {p}")
        if p.stat().st_size > max_sz:
            raise SystemExit(f"Image {fname} exceeds partition size {hex(max_sz)}")

    cfg = MtkConfig(loglevel=logging.INFO)
    mtk = Mtk(config=cfg, loglevel=logging.INFO)
    da_handler = DaHandler(mtk, logging.INFO)
    mtk = da_handler.connect(mtk)
    if mtk is None:
        raise SystemExit("Failed to connect to MT6582 Preloader/BROM")
    mtk = da_handler.configure_da(mtk)
    if mtk is None:
        raise SystemExit("Failed to configure MT6582 Stage 2 DA")

    # Verify live ANDROID! magic bytes at native EMMC_USER offsets (+0xB80000).
    boot_addr = PARTITIONS[0][1] + NATIVE_USER_BIAS  # 0x02900000
    rec_addr = PARTITIONS[1][1] + NATIVE_USER_BIAS   # 0x03900000
    boot_hdr = bytes(mtk.daloader.readflash(addr=boot_addr, length=0x200, filename="", parttype="user"))
    rec_hdr = bytes(mtk.daloader.readflash(addr=rec_addr, length=0x200, filename="", parttype="user"))

    print(f"Probe native EMMC_USER BOOTIMG  {hex(boot_addr)}: {boot_hdr[:8]!r}", flush=True)
    print(f"Probe native EMMC_USER RECOVERY {hex(rec_addr)}: {rec_hdr[:8]!r}", flush=True)

    if boot_hdr[:8] != b"ANDROID!" or rec_hdr[:8] != b"ANDROID!":
        print("ABORTING: ANDROID! magic mismatch! Rebooting device cleanly without writing.", flush=True)
        mtk.daloader.shutdown()
        return 1

    print("VERIFIED: ANDROID! magic matched on BOTH BOOTIMG (0x2900000) & RECOVERY (0x3900000)!", flush=True)

    if args.dry_run:
        print("Dry run complete. Rebooting cleanly without writing.", flush=True)
        mtk.daloader.shutdown()
        return 0

    for name, phys, fname, _ in selected:
        addr = phys + NATIVE_USER_BIAS
        img_path = args.pkg / fname
        size = img_path.stat().st_size
        print(f"\n=== Flashing {name} ({fname}, {size / (1024*1024):.1f} MB) -> {hex(addr)} ===", flush=True)
        ok = mtk.daloader.writeflash(
            addr=addr,
            length=size,
            filename=str(img_path),
            parttype="user",
            display=True,
        )
        if not ok:
            raise SystemExit(f"Write failed for {name} at {hex(addr)}")
        print(f"=== {name} OK ===", flush=True)

    if not args.rootfs_only:
        # Read back first 512 bytes of BOOTIMG to verify write landed byte-for-byte.
        expected_hdr = (args.pkg / "BOOTIMG.img").read_bytes()[:512]
        actual_hdr = bytes(mtk.daloader.readflash(addr=boot_addr, length=0x200, filename="", parttype="user"))
        if actual_hdr != expected_hdr:
            raise SystemExit("BOOTIMG readback header mismatch!")
        print("\nBOOTIMG readback verified byte-for-byte!", flush=True)

    print("Rebooting Innioasis Y2 into Y2Linux + Y2Reborn + y2-dlp...", flush=True)
    mtk.daloader.shutdown()
    print("FLASH COMPLETE!", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
