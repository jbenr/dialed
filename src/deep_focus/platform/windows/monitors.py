"""Monitor enumeration with stable identifiers and friendly names."""

from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes as w

from deep_focus.geometry import BASE_DPI, Monitor, Rect
from deep_focus.platform.windows import api

log = logging.getLogger(__name__)


def to_rect(r: w.RECT) -> Rect:
    return Rect(r.left, r.top, r.right, r.bottom)


def enumerate_monitors() -> list[Monitor]:
    """All active monitors, in physical pixels."""
    identities = _display_identities()
    handles: list[int] = []

    @api.MONITORENUMPROC
    def collect(handle, _dc, _rect, _data):
        handles.append(handle)
        return True

    api.EnumDisplayMonitors(None, None, collect, 0)

    monitors = []
    for index, handle in enumerate(handles, start=1):
        info = api.MONITORINFOEXW(cbSize=ctypes.sizeof(api.MONITORINFOEXW))
        if not api.GetMonitorInfoW(handle, ctypes.byref(info)):
            continue  # disconnected between the two calls
        dpi_x, dpi_y = w.UINT(BASE_DPI), w.UINT(BASE_DPI)
        api.GetDpiForMonitor(
            handle, api.MDT_EFFECTIVE_DPI, ctypes.byref(dpi_x), ctypes.byref(dpi_y)
        )
        device = info.szDevice
        path, name = identities.get(device, ("", ""))
        monitors.append(
            Monitor(
                id=path or device,
                device=device,
                name=name or f"Display {index}",
                bounds=to_rect(info.rcMonitor),
                work_area=to_rect(info.rcWork),
                dpi=dpi_x.value or BASE_DPI,
                primary=bool(info.dwFlags & api.MONITORINFOF_PRIMARY),
            )
        )
    return monitors


def _display_identities() -> dict[str, tuple[str, str]]:
    """Map GDI device name -> (stable device path, friendly name).

    GDI names such as ``\\\\.\\DISPLAY2`` are reassigned when cables move, so they make poor
    keys for per-monitor settings. The display-config device path identifies the panel and
    the connector it is plugged into.
    """
    result: dict[str, tuple[str, str]] = {}
    path_count, mode_count = w.UINT(), w.UINT()
    flags = api.QDC_ONLY_ACTIVE_PATHS
    if api.GetDisplayConfigBufferSizes(flags, ctypes.byref(path_count), ctypes.byref(mode_count)):
        return result
    paths = (api.DISPLAYCONFIG_PATH_INFO * path_count.value)()
    modes = (api.DISPLAYCONFIG_MODE_INFO * mode_count.value)()
    if api.QueryDisplayConfig(
        flags, ctypes.byref(path_count), paths, ctypes.byref(mode_count), modes, None
    ):
        return result
    for path in paths[: path_count.value]:
        source = api.DISPLAYCONFIG_SOURCE_DEVICE_NAME()
        source.header.type = api.DISPLAYCONFIG_DEVICE_INFO_GET_SOURCE_NAME
        source.header.size = ctypes.sizeof(source)
        source.header.adapterId = path.sourceInfo.adapterId
        source.header.id = path.sourceInfo.id
        target = api.DISPLAYCONFIG_TARGET_DEVICE_NAME()
        target.header.type = api.DISPLAYCONFIG_DEVICE_INFO_GET_TARGET_NAME
        target.header.size = ctypes.sizeof(target)
        target.header.adapterId = path.targetInfo.adapterId
        target.header.id = path.targetInfo.id
        if api.DisplayConfigGetDeviceInfo(ctypes.byref(source)):
            continue
        if api.DisplayConfigGetDeviceInfo(ctypes.byref(target)):
            continue
        device = source.viewGdiDeviceName
        # Cloned displays share one source; the first target represents the pair.
        result.setdefault(device, (target.monitorDevicePath, target.monitorFriendlyDeviceName))
    return result
