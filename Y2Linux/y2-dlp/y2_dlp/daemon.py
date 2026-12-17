"""Main daemon entrypoint combining DownloadManager, Unix IPC, and LAN HTTP UI."""

from __future__ import annotations

import argparse
import signal
import sys
import threading

from .config import Config
from .ipc import IpcServer
from .keydrop import import_keydrop
from .queue import DownloadManager
from .web_ui import WebServer


def run_daemon(cfg: Config) -> int:
    stop_event = threading.Event()

    def _on_signal(_signum: int, _frame: object) -> None:
        stop_event.set()

    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)

    manager = DownloadManager(cfg)
    ipc = IpcServer(cfg.socket_path, manager)
    web = WebServer(cfg.listen_host, cfg.listen_port, manager)

    manager.start()
    ipc.start()
    try:
        web.start()
    except OSError as exc:
        # Keep the Unix IPC & queue worker running even if port 8080 cannot bind yet.
        print(f"y2-dlp-daemon: HTTP UI bind warning ({cfg.listen_host}:{cfg.listen_port}): {exc}", file=sys.stderr)

    try:
        ticks = 0
        while not stop_event.is_set():
            if ticks % 5 == 0:
                import_keydrop()
            ticks += 1
            stop_event.wait(timeout=1.0)
    finally:
        web.stop()
        ipc.stop()
        manager.stop()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="y2-dlp background downloader daemon")
    parser.add_argument("--config", help="Path to config.json", default=None)
    parser.add_argument("--port", type=int, help="Override HTTP companion port", default=None)
    args = parser.parse_args(argv)
    cfg = Config.load(args.config)
    if args.port is not None:
        cfg.listen_port = args.port
    return run_daemon(cfg)


if __name__ == "__main__":
    raise SystemExit(main())
