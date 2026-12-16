#!/usr/bin/env python3
"""Assemble a ready-to-flash SP Flash Tool first-install folder from out/y2-build."""

from __future__ import annotations

import argparse
import hashlib
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from tools.production.layout import TARGETS, make_public_scatter, make_scatter


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build_empty_data_img(build_dir: Path, out_img: Path) -> None:
    seed = build_dir / "data-seed-ci"
    if seed.exists():
        shutil.rmtree(seed)
    seed.mkdir(parents=True)
    (seed / ".y2data-schema").write_text("1\n", encoding="utf-8")
    for directory in (
        "settings",
        "apps",
        "y2player",
        "logs",
        "cache",
        "updates",
        "ssh/authorized_keys.d",
        "ssh/host-keys",
    ):
        (seed / directory).mkdir(parents=True, exist_ok=True)
    for directory in ("ssh", "ssh/authorized_keys.d", "ssh/host-keys"):
        (seed / directory).chmod(0o700)
    auth = seed / "ssh/authorized_keys.d/authorized_keys"
    auth.write_bytes(b"")
    auth.chmod(0o600)

    fakeroot = build_dir / "buildroot/host/bin/fakeroot"
    mkfs = build_dir / "buildroot/host/sbin/mkfs.ext4"
    with out_img.open("wb") as f:
        f.truncate(TARGETS["USRDATA"]["size"])
    script = build_dir / "make-data-ci.sh"
    uuid = TARGETS["USRDATA"]["uuid"]
    script.write_text(
        "#!/bin/sh\nset -eu\n"
        + f"chown -R 0:0 {shlex.quote(str(seed))}\n"
        + shlex.join(
            [
                str(mkfs),
                "-q",
                "-F",
                "-L",
                "Y2DATA",
                "-U",
                uuid,
                "-O",
                "^64bit",
                "-E",
                f"lazy_itable_init=0,lazy_journal_init=0,hash_seed={uuid}",
                "-d",
                str(seed),
                str(out_img),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    env = os.environ.copy()
    env["E2FSPROGS_FAKE_TIME"] = "1787518700"
    env["FAKEROOTDONTTRYCHOWN"] = "1"
    subprocess.run([str(fakeroot), "--", "sh", str(script)], env=env, check=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--scatter", type=Path, default=None)
    args = parser.parse_args()

    out = args.output
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    bootimg = args.build / "BOOTIMG.img"
    rootfs = args.build / "buildroot/images/rootfs.ext4"
    recovery = args.build / "RECOVERY.img"

    shutil.copy2(bootimg, out / "BOOTIMG.img")
    shutil.copy2(rootfs, out / "Y2ROOT.img")
    if recovery.is_file():
        shutil.copy2(recovery, out / "RECOVERY.img")
    build_empty_data_img(args.build, out / "Y2DATA.img")

    if args.scatter and args.scatter.is_file():
        stock_text = args.scatter.read_text(encoding="utf-8")
        scatter_text = (
            make_public_scatter(stock_text)
            if (out / "RECOVERY.img").is_file()
            else make_scatter(stock_text, True)
        )
        (out / "MT6582_Android_scatter.txt").write_text(scatter_text, encoding="utf-8")
        (out / "MT6582_preserve_data_scatter.txt").write_text(
            make_scatter(stock_text, False), encoding="utf-8"
        )

    sums = []
    for path in sorted(out.iterdir()):
        if path.is_file():
            sums.append(f"{sha256(path)}  {path.name}")
    (out / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="utf-8")
    print(f"Packaged first-install image into {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
