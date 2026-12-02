"""Measure what Deep Focus costs on this machine.

    python scripts/benchmark.py                 # the active window's monitor stays active
    python scripts/benchmark.py --worst-case    # animate the largest monitors
    python scripts/benchmark.py --seconds 10 --markdown results.md

Runs the complete application with a temporary configuration and covers the other
monitors for a few seconds per animation. Ctrl+Alt+Escape works throughout.

CPU is the share of the whole machine (all cores), as Task Manager shows it. GPU is this
process's 3D engine time from the Windows "GPU Engine" counters; note that a nearly idle
GPU runs at low clocks, which inflates percentages. "GPU ms" is driver-measured time per
frame for all ambient monitors together.
"""

from __future__ import annotations

import argparse
import ctypes
import os
import platform
import sys
import tempfile
import time
from ctypes import wintypes as w
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from deep_focus.platform.windows.dpi import enable_per_monitor_v2

enable_per_monitor_v2()

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from deep_focus.app import DeepFocusApp  # noqa: E402
from deep_focus.config.storage import ConfigStore  # noqa: E402
from deep_focus.platform.windows import api  # noqa: E402
from deep_focus.platform.windows.monitors import enumerate_monitors  # noqa: E402

pdh = ctypes.WinDLL("pdh")
psapi = ctypes.WinDLL("psapi", use_last_error=True)


class MemoryCounters(ctypes.Structure):
    _fields_ = [
        ("cb", w.DWORD),
        ("PageFaultCount", w.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
        ("PrivateUsage", ctypes.c_size_t),
        ("PrivateWorkingSetSize", ctypes.c_size_t),
        ("SharedCommitUsage", ctypes.c_uint64),
    ]


def memory() -> tuple[float, float]:
    """Private working set (Task Manager's "Memory") and full working set, in MB."""
    counters = MemoryCounters(cb=ctypes.sizeof(MemoryCounters))
    process = api._proto(api.kernel32, "GetCurrentProcess", w.HANDLE)()
    get = api._proto(psapi, "GetProcessMemoryInfo", w.BOOL, w.HANDLE, w.LPVOID, w.DWORD)
    if not get(process, ctypes.byref(counters), counters.cb):  # extended form: Windows 11 22H2+
        counters.cb = ctypes.sizeof(MemoryCounters) - 16
        get(process, ctypes.byref(counters), counters.cb)
    private = counters.PrivateWorkingSetSize or counters.PrivateUsage
    return private / 2**20, counters.WorkingSetSize / 2**20


class GpuCounter:
    """Sum of "GPU Engine" 3D utilisation for this process."""

    class Value(ctypes.Structure):
        _fields_ = (("status", w.DWORD), ("value", ctypes.c_double))

    class Item(ctypes.Structure):
        pass

    Item._fields_ = (("name", w.LPWSTR), ("value", Value))

    def __init__(self):
        self._query, self._counter = w.HANDLE(), w.HANDLE()
        path = rf"\GPU Engine(pid_{os.getpid()}_*engtype_3D)\Utilization Percentage"
        self.available = not pdh.PdhOpenQueryW(None, 0, ctypes.byref(self._query)) and not (
            pdh.PdhAddEnglishCounterW(self._query, path, 0, ctypes.byref(self._counter))
        )

    def collect(self) -> float | None:
        if not self.available or pdh.PdhCollectQueryData(self._query):
            return None
        size, count = w.DWORD(0), w.DWORD(0)
        double = 0x200
        pdh.PdhGetFormattedCounterArrayW(
            self._counter, double, ctypes.byref(size), ctypes.byref(count), None
        )
        if not size.value:
            return None
        buffer = ctypes.create_string_buffer(size.value)
        if pdh.PdhGetFormattedCounterArrayW(
            self._counter, double, ctypes.byref(size), ctypes.byref(count), buffer
        ):
            return None
        items = ctypes.cast(buffer, ctypes.POINTER(self.Item))
        return sum(items[i].value.value for i in range(count.value))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seconds", type=float, default=5.0)
    parser.add_argument("--worst-case", action="store_true")
    parser.add_argument("--fps", type=int, choices=(15, 24, 30, 60), default=30)
    parser.add_argument("--scale", type=float, default=0.75)
    parser.add_argument("--only", help="comma-separated animation ids")
    parser.add_argument("--markdown", type=Path)
    args = parser.parse_args()

    qt = QApplication([])
    qt.setQuitOnLastWindowClosed(False)
    with tempfile.TemporaryDirectory() as folder:
        app = DeepFocusApp(ConfigStore(Path(folder) / "config.json"))
        app.config.performance.target_fps = args.fps
        app.config.performance.resolution_scale = args.scale
        app.config.performance.adaptive_quality = False  # measure, do not adapt
        app.start(show_settings=False)
        gpu = GpuCounter()

        def wait(seconds: float) -> None:
            loop = QEventLoop()
            QTimer.singleShot(int(seconds * 1000), loop.quit)
            loop.exec()

        rows: list[tuple[str, ...]] = []

        def measure(label: str) -> None:
            wait(1.2)  # settle: transitions and shader compilation
            gpu.collect()
            frames, late = app.engine.stats.frames, app.engine.stats.late
            cpu, wall = time.process_time(), time.perf_counter()
            samples = []
            while time.perf_counter() - wall < args.seconds:
                wait(1.0)
                value = gpu.collect()
                if value is not None:
                    samples.append(value)
            elapsed = time.perf_counter() - wall
            busy = (time.process_time() - cpu) / elapsed * 100
            stats = app.engine.stats
            rendered = stats.frames - frames
            private, working = memory()
            rows.append(
                (
                    label,
                    f"{busy / (os.cpu_count() or 1):.2f}%",
                    f"{busy:.1f}%",
                    f"{sum(samples) / len(samples):.1f}%" if samples else "0.0%",
                    f"{stats.gpu_ms:.2f}" if rendered else "-",
                    f"{rendered / elapsed:.1f}" if rendered else "0",
                    f"{stats.late - late}",
                    f"{private:.0f}",
                    f"{working:.0f}",
                )
            )
            print("  ".join(rows[-1]), flush=True)

        wait(2.0)
        measure("Idle in tray")
        app.focus.activate()
        latency = app.focus.last_activation_ms
        wait(1.0)
        if args.worst_case:
            smallest = min(enumerate_monitors(), key=lambda m: m.bounds.area)
            app.focus.select_monitor(smallest.id, focus=False)
        wanted = args.only.split(",") if args.only else None
        for animation in app.registry.animations:
            if wanted and animation.id not in wanted:
                continue
            if not app.focus.engaged:
                print("Focus mode was exited; stopping.")
                break
            app.change(lambda c, a=animation: setattr(c.animation, "name", a.id))
            measure(animation.name)
        active = app.focus.active_monitor_id
        app.focus.deactivate()
        wait(1.5)
        measure("Idle after exit")
        started = time.perf_counter()
        app.focus.activate()
        wait(0.5)
        started = time.perf_counter()
        app.focus.emergency_exit()
        emergency = (time.perf_counter() - started) * 1000

        header = (
            "State", "CPU (machine)", "CPU (one core)", "GPU 3D", "GPU ms/frame", "FPS",
            "Late frames", "Private MB", "Working set MB",
        )  # fmt: skip
        ambient = [m for m in enumerate_monitors() if m.id != active]
        lines = [
            f"- System: {platform.platform()}, {os.cpu_count()} logical processors",
            "- Ambient monitors: "
            + ", ".join(f"{m.bounds.width}x{m.bounds.height}" for m in ambient),
            f"- Settings: {args.fps} FPS, {args.scale:.0%} resolution, adaptive quality off",
            f"- Activation latency: {latency:.1f} ms; emergency exit call: {emergency:.1f} ms",
            "",
            "| " + " | ".join(header) + " |",
            "|" + "---|" * len(header),
            *("| " + " | ".join(row) + " |" for row in rows),
        ]
        report = "\n".join(lines)
        print("\n" + report)
        if args.markdown:
            args.markdown.write_text(report + "\n", encoding="utf-8")
        app.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
