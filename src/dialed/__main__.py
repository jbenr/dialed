"""Entry point: ``python -m dialed``."""

from __future__ import annotations

import argparse
import faulthandler
import logging
import sys
import time
from logging.handlers import RotatingFileHandler

from dialed import APP_NAME, __version__


def _setup_logging(verbose: bool) -> None:
    from dialed.config.storage import data_dir

    handlers: list[logging.Handler] = []
    try:
        folder = data_dir()
        folder.mkdir(parents=True, exist_ok=True)
        handlers.append(
            RotatingFileHandler(
                folder / "dialed.log", maxBytes=512_000, backupCount=2, encoding="utf-8"
            )
        )
        faulthandler.enable(open(folder / "crash.log", "w", encoding="utf-8"))  # noqa: SIM115
    except OSError:
        pass  # an unwritable log must not stop the application
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
        handlers=handlers or None,
    )


def main(argv: list[str] | None = None) -> int:
    started = time.perf_counter()
    parser = argparse.ArgumentParser(prog="dialed", description=APP_NAME)
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    parser.add_argument("--startup", action="store_true", help="launched at sign-in: stay in tray")
    parser.add_argument("--settings", action="store_true", help="open the settings window")
    parser.add_argument("--verbose", action="store_true", help="log debug information")
    options, qt_args = parser.parse_known_args(sys.argv[1:] if argv is None else argv)

    if sys.platform != "win32":
        print(f"{APP_NAME} requires Windows.", file=sys.stderr)
        return 1

    _setup_logging(options.verbose)
    from dialed.platform.windows.dpi import enable_per_monitor_v2
    from dialed.platform.windows.system_events import SingleInstance, notify_running_instance

    enable_per_monitor_v2()
    instance = SingleInstance()
    if not instance.acquired:
        notify_running_instance()
        return 0
    try:
        from dialed.app import run

        show = True if options.settings else (False if options.startup else None)
        return run([sys.argv[0], *qt_args], show_settings=show, started=started)
    finally:
        instance.release()


if __name__ == "__main__":
    sys.exit(main())
