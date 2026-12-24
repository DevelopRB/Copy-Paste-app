from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

# Allow `python main.py` from the agent directory and PyInstaller.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from config.store import AgentConfig, FolderConfig
from core.logging_setup import configure_logging
from core.service import AgentService
from core.startup import set_run_at_startup, startup_command
from tray.app import run_tray


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="File tracking agent for printer folders")
    parser.add_argument("--headless", action="store_true", help="Run without the system tray icon")
    parser.add_argument("--server", help="Central server URL, for example http://10.0.0.5:8000")
    parser.add_argument("--add-folder", help="Folder to monitor")
    parser.add_argument("--printer", help="Printer name for --add-folder")
    parser.add_argument("--recursive", action="store_true", help="Also watch subfolders of --add-folder")
    parser.add_argument("--startup", choices=["on", "off"], help="Register or remove Windows logon startup")
    return parser.parse_args()


def apply_args(config: AgentConfig, args: argparse.Namespace) -> None:
    if args.server:
        config.server_url = args.server.strip()
    if args.add_folder:
        if not args.printer:
            raise SystemExit("--printer is required with --add-folder")
        config.upsert_folder(
            FolderConfig(
                path=args.add_folder,
                printer_name=args.printer,
                recursive=args.recursive,
                enabled=True,
            )
        )
    if args.startup:
        enabled = args.startup == "on"
        config.start_with_windows = enabled
        set_run_at_startup(enabled, startup_command())
    config.save()


def main() -> None:
    args = parse_args()
    configure_logging(args.headless)
    config = AgentConfig.load()
    apply_args(config, args)
    service = AgentService(config)
    service.start()
    try:
        if args.headless:
            logging.getLogger("filetrack").info("Running headless. Press Ctrl+C to stop.")
            service.wait_forever()
        else:
            run_tray(service)
    except KeyboardInterrupt:
        service.stop()


if __name__ == "__main__":
    main()
