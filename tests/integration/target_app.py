"""A scripted stand-in application for live tests.

Runs in its own process, owns windows filled with known colours, and obeys one-line JSON
commands on stdin. Knowing every colour lets tests verify real screen pixels without
looking at anything else on the desktop.
"""

from __future__ import annotations

import ctypes
import json
import queue
import sys
import threading
import time
from ctypes import wintypes as w
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from deep_focus.platform.windows import api
from deep_focus.platform.windows.dpi import enable_per_monitor_v2

WS_OVERLAPPEDWINDOW = 0x00CF0000
SW = {"minimize": 6, "maximize": 3, "restore": 9}

windows: dict[str, int] = {}
brushes: dict[int, int] = {}
clicks: dict[str, int] = {}


@api.WNDPROC
def proc(hwnd, message, wparam, lparam):
    if message == 0x0201:  # WM_LBUTTONDOWN
        name = next((n for n, h in windows.items() if h == hwnd), "?")
        clicks[name] = clicks.get(name, 0) + 1
    if message == 0x0014 and hwnd in brushes:  # WM_ERASEBKGND
        rect = w.RECT()
        api.GetClientRect(hwnd, ctypes.byref(rect))
        fill_rect(wparam, ctypes.byref(rect), brushes[hwnd])
        return 1
    return api.DefWindowProcW(hwnd, message, wparam, lparam)


fill_rect = api._proto(
    api.user32, "FillRect", ctypes.c_int, w.HDC, ctypes.POINTER(w.RECT), w.HBRUSH
)
pending_brush = 0


def create(name, x, y, width, height, color, kind="app", owner=None, show=True):
    r, g, b = color
    styles = {
        "app": (WS_OVERLAPPEDWINDOW, 0),
        "backdrop": (api.WS_POPUP, api.WS_EX_TOOLWINDOW | api.WS_EX_NOACTIVATE),
        "dialog": (api.WS_POPUP | 0x00C80000, 0),  # caption + sysmenu, not topmost
        "menu": (api.WS_POPUP, api.WS_EX_TOOLWINDOW | api.WS_EX_TOPMOST | api.WS_EX_NOACTIVATE),
        "topmost": (api.WS_POPUP, api.WS_EX_TOPMOST),
        "glow": (api.WS_POPUP, api.WS_EX_TOOLWINDOW | api.WS_EX_LAYERED | api.WS_EX_NOACTIVATE),
    }
    style, ex = styles[kind]
    hwnd = api.CreateWindowExW(
        ex, "DeepFocusTestTarget", f"Deep Focus test: {name}", style,
        x, y, width, height, windows.get(owner) if owner else None, None,
        api.GetModuleHandleW(None), None,
    )  # fmt: skip
    windows[name] = hwnd
    brushes[hwnd] = api.CreateSolidBrush(r | g << 8 | b << 16)
    if kind == "glow":
        api.SetLayeredWindowAttributes(hwnd, 0, 255, api.LWA_ALPHA)
    if show:
        api.ShowWindow(hwnd, 4)
        if kind in ("app", "backdrop", "dialog"):
            bring_to_front(hwnd)
        api.InvalidateRect(hwnd, None, True)
    return hwnd


def bring_to_front(hwnd):
    """Top of the ordinary band, without activating.

    A background process would otherwise open its windows behind whatever is on screen.
    """
    flags = api.SWP_NOMOVE | api.SWP_NOSIZE | api.SWP_NOACTIVATE
    api.SetWindowPos(hwnd, api.HWND_TOPMOST, 0, 0, 0, 0, flags)
    api.SetWindowPos(hwnd, api.HWND_NOTOPMOST, 0, 0, 0, 0, flags)
    return True


def handle(cmd):
    op = cmd.pop("op")
    if op == "create":
        return create(**cmd)
    if op == "foreground":
        api.SetForegroundWindow(windows[cmd["name"]])
        return api.GetForegroundWindow() == windows[cmd["name"]]
    if op == "move":
        flags = api.SWP_NOZORDER | api.SWP_NOACTIVATE
        return api.SetWindowPos(
            windows[cmd["name"]], None, cmd["x"], cmd["y"], cmd["width"], cmd["height"], flags
        )
    if op == "front":
        return bring_to_front(windows[cmd["name"]])
    if op == "slide":  # smooth programmatic movement, for latency measurements
        for i in range(cmd["steps"]):
            flags = api.SWP_NOZORDER | api.SWP_NOACTIVATE | api.SWP_NOSIZE
            api.SetWindowPos(
                windows[cmd["name"]], None, cmd["x"] + i * cmd["dx"], cmd["y"], 0, 0, flags
            )
            time.sleep(cmd.get("delay", 0.01))
        return True
    if op == "show":
        return api.ShowWindow(windows[cmd["name"]], SW[cmd["state"]])
    if op == "destroy":
        return api.DestroyWindow(windows.pop(cmd["name"]))
    if op == "clicks":
        return dict(clicks)
    raise ValueError(op)


def main():
    enable_per_monitor_v2()
    definition = api.WNDCLASSEXW(
        cbSize=ctypes.sizeof(api.WNDCLASSEXW),
        lpfnWndProc=proc,
        hInstance=api.GetModuleHandleW(None),
        hCursor=api.LoadCursorW(None, api.IDC_ARROW),
        lpszClassName="DeepFocusTestTarget",
    )
    api.RegisterClassExW(ctypes.byref(definition))
    commands: queue.Queue = queue.Queue()

    def read():
        for line in sys.stdin:
            commands.put(json.loads(line))
        commands.put(None)

    threading.Thread(target=read, daemon=True).start()
    message = w.MSG()
    while True:
        while api.PeekMessageW(ctypes.byref(message), None, 0, 0, api.PM_REMOVE):
            api.TranslateMessage(ctypes.byref(message))
            api.DispatchMessageW(ctypes.byref(message))
        try:
            cmd = commands.get_nowait()
        except queue.Empty:
            time.sleep(0.002)
            continue
        if cmd is None:
            return
        try:
            reply = {"ok": handle(cmd)}
        except Exception as exc:
            reply = {"error": repr(exc)}
        print(json.dumps(reply), flush=True)


if __name__ == "__main__":
    main()
