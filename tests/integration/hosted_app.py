"""Runs the complete application in its own process, controlled over stdin.

``LOCALAPPDATA`` must point at a scratch folder, so the real configuration is never used.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

threading.Timer(60, lambda: os._exit(98)).start()  # never strand overlays

from deep_focus.platform.windows.dpi import enable_per_monitor_v2  # noqa: E402

enable_per_monitor_v2()

from PySide6.QtCore import QObject, Signal  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from deep_focus.app import DeepFocusApp  # noqa: E402
from deep_focus.platform.windows import windows  # noqa: E402

if "DEEP_FOCUS_TEST_SPLIT" in os.environ:  # see --split-monitors in conftest.py
    sys.path.insert(0, str(Path(__file__).parent))
    from conftest import split

    from deep_focus.core import focus_manager
    from deep_focus.platform.windows.monitors import enumerate_monitors

    parts = int(os.environ["DEEP_FOCUS_TEST_SPLIT"])
    focus_manager.enumerate_monitors = lambda: split(enumerate_monitors(), parts)


class Commands(QObject):
    received = Signal(dict)


def main() -> None:
    qt = QApplication([])
    qt.setQuitOnLastWindowClosed(False)
    app = DeepFocusApp()
    app.start(show_settings=False)
    qt.aboutToQuit.connect(app.shutdown)

    def reply(**values):
        print(json.dumps(values), flush=True)

    def handle(command: dict) -> None:
        op = command["op"]
        if op == "foreground":  # pretend; see conftest.foreground
            windows.foreground_window = lambda: command["hwnd"]
            reply(ok=True)
        elif op == "toggle":
            app.toggle_focus()
            reply(ok=True)
        elif op == "state":
            reply(
                state=app.focus.state.value,
                active=app.focus.active_monitor_id,
                target=app.focus.target.hwnd if app.focus.target else None,
                errors=app.hotkeys.errors,
                animation=app.config.animation.name,
                tracking=app.config.focus.tracking.value,
            )
        elif op == "settings":
            app.open_settings()
            window = app._settings
            reply(hwnd=int(window.winId()))
        elif op == "close_settings":
            app._settings.close()
            reply(ok=True)
        elif op == "hang":
            reply(ok=True)
            time.sleep(30)
        elif op == "raise":
            reply(ok=True)
            raise RuntimeError("deliberate failure in an event handler")
        elif op == "quit":
            reply(ok=True)
            qt.quit()

    commands = Commands()
    commands.received.connect(handle)
    previous = sys.excepthook

    def on_exception(*args):
        app.focus.emergency_exit()
        previous(*args)

    sys.excepthook = on_exception

    def read() -> None:
        for line in sys.stdin:
            commands.received.emit(json.loads(line))
        qt.quit()

    threading.Thread(target=read, daemon=True).start()
    reply(ready=True)
    qt.exec()
    os._exit(0)


if __name__ == "__main__":
    main()
