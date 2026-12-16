#!/usr/bin/env python3
"""Build custom Y2Linux Buildroot userspace (Y2ROOT.img) in CI without Alpine kernel bwrap."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
REBORN = PROJECT.parent / "Y2Reborn"
sys.path.insert(0, str(PROJECT))

from tools.production.application import source_version as reborn_source_version
from tools.production.build import build_userspace, lastfm_key, report_upload_key
from tools.production.ffmpeg9 import apply as apply_ffmpeg9
from tools.production.modernize_buildroot import apply as apply_buildroot_modernization
from tools.production.prepare import buildroot_source


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--public", action="store_true")
    args = parser.parse_args()

    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)

    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=PROJECT, text=True).strip()
    reborn_commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REBORN, text=True).strip()
    reborn_version = reborn_source_version((REBORN / "Cargo.toml").read_text())
    versions = {
        **json.loads((PROJECT / "tools/production/release.json").read_text()),
        "layout_version": 1,
        "kernel_version": "6.18.56-y2linux-prod",
        "data_schema_version": 1,
        "reborn_version": reborn_version,
        "build_git_commit": commit,
        "reborn_source_commit": reborn_commit,
    }
    (out / "versions.json").write_text(json.dumps(versions, indent=2) + "\n")

    source, lock = buildroot_source(PROJECT)
    apply_buildroot_modernization(source)
    apply_ffmpeg9(source, PROJECT / ".cache/buildroot-dl")
    lastfm_key(out)
    report_upload_key(out)

    env = os.environ.copy()
    env.pop("Y2_PUBLIC_KEY_FILE", None)
    env.pop("Y2_OWNER_FIRMWARE", None)
    build_id = versions.get(
        "build_id",
        "Y2LINUX-REBORN-PREMIUM-" + versions["rootfs_version"].rsplit(".", 1)[-1].zfill(2),
    )
    env.update(
        Y2_ARTIFACT_DIR=str(out),
        BR2_DL_DIR=str(PROJECT / ".cache/buildroot-dl"),
        SOURCE_DATE_EPOCH=str(lock["source_date_epoch"]),
        E2FSPROGS_FAKE_TIME=str(lock["source_date_epoch"]),
        Y2_BUILD_ID=build_id,
        LC_ALL="C",
        TZ="UTC",
    )

    def run(argv: list[str], log: str) -> None:
        print(f"=== {log} ===", flush=True)
        with (out / log).open("a") as f:
            proc = subprocess.Popen(
                argv, cwd=PROJECT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
            )
            assert proc.stdout is not None
            for line in proc.stdout:
                f.write(line)
                if line.startswith(">>> "):
                    print(line, end="", flush=True)
            rc = proc.wait()
        if rc != 0:
            lines = (out / log).read_text(errors="replace").splitlines()
            print(f"--- First make error context in {log} ---", file=sys.stderr, flush=True)
            for idx, line in enumerate(lines):
                if "*** [" in line or "ERROR:" in line or "error:" in line.lower():
                    start = max(0, idx - 25)
                    end = min(len(lines), idx + 10)
                    print("\n".join(lines[start:end]), file=sys.stderr, flush=True)
                    print("---", file=sys.stderr, flush=True)
                    if "*** [" in line:
                        break
            print(f"--- Tail of {log} ---", file=sys.stderr, flush=True)
            print("\n".join(lines[-40:]), file=sys.stderr, flush=True)
            raise SystemExit(f"{log} failed with exit code {rc}")

    build_userspace(PROJECT, out, source, run, public=args.public)
    rootfs = out / "buildroot/images/rootfs.ext4"
    if not rootfs.is_file():
        raise SystemExit(f"Expected rootfs image missing: {rootfs}")
    print(f"Built custom Y2ROOT.img at {rootfs} ({rootfs.stat().st_size} bytes)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
