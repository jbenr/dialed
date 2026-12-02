"""Raw Win32 declarations (ctypes).

This is the only module that talks to the DLLs. Every function gets explicit
``argtypes``/``restype`` so that 64-bit handles are never truncated. Only documented
APIs are declared here.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes as w

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
shcore = ctypes.WinDLL("shcore", use_last_error=True)
wtsapi32 = ctypes.WinDLL("wtsapi32", use_last_error=True)

LRESULT = ctypes.c_ssize_t
LONG_PTR = ctypes.c_ssize_t

WNDPROC = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
WNDENUMPROC = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
MONITORENUMPROC = ctypes.WINFUNCTYPE(w.BOOL, w.HMONITOR, w.HDC, ctypes.POINTER(w.RECT), w.LPARAM)
WINEVENTPROC = ctypes.WINFUNCTYPE(
    None, w.HANDLE, w.DWORD, w.HWND, w.LONG, w.LONG, w.DWORD, w.DWORD
)

# --- constants ---------------------------------------------------------------

WS_POPUP = 0x80000000
WS_CHILD = 0x40000000
WS_VISIBLE = 0x10000000
WS_CAPTION = 0x00C00000

WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000

GWL_STYLE = -16
GWL_EXSTYLE = -20

GA_ROOT = 2
GW_OWNER = 4

CS_OWNDC = 0x0020

HWND_TOP = 0
HWND_TOPMOST = -1
HWND_NOTOPMOST = -2

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040
SWP_HIDEWINDOW = 0x0080
SWP_NOOWNERZORDER = 0x0200

SW_HIDE = 0
SW_SHOWNOACTIVATE = 4

LWA_ALPHA = 0x00000002

WM_NULL = 0x0000
WM_DESTROY = 0x0002
WM_ACTIVATE = 0x0006
WM_CLOSE = 0x0010
WM_QUIT = 0x0012
WM_ENDSESSION = 0x0016
WM_SETCURSOR = 0x0020
WM_MOUSEACTIVATE = 0x0021
WM_DISPLAYCHANGE = 0x007E
WM_HOTKEY = 0x0312
WM_POWERBROADCAST = 0x0218
WM_WTSSESSION_CHANGE = 0x02B1
WM_DPICHANGED = 0x02E0
WM_APP = 0x8000

MA_NOACTIVATEANDEAT = 4
PM_REMOVE = 1

PBT_APMSUSPEND = 0x0004
PBT_APMRESUMESUSPEND = 0x0007
PBT_APMPOWERSTATUSCHANGE = 0x000A
PBT_APMRESUMEAUTOMATIC = 0x0012

WTS_SESSION_LOCK = 0x7
WTS_SESSION_UNLOCK = 0x8
NOTIFY_FOR_THIS_SESSION = 0

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

MONITOR_DEFAULTTONULL = 0
MONITOR_DEFAULTTONEAREST = 2
MONITORINFOF_PRIMARY = 1
MDT_EFFECTIVE_DPI = 0

DWMWA_EXTENDED_FRAME_BOUNDS = 9
DWMWA_CLOAKED = 14
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_CAPTION_COLOR = 35

RGN_OR = 2
RGN_DIFF = 4
BLACK_BRUSH = 4
IDC_ARROW = 32512

EVENT_SYSTEM_FOREGROUND = 0x0003
EVENT_SYSTEM_MOVESIZEEND = 0x000B
EVENT_SYSTEM_MINIMIZESTART = 0x0016
EVENT_SYSTEM_MINIMIZEEND = 0x0017
EVENT_OBJECT_DESTROY = 0x8001
EVENT_OBJECT_SHOW = 0x8002
EVENT_OBJECT_HIDE = 0x8003
EVENT_OBJECT_LOCATIONCHANGE = 0x800B
EVENT_OBJECT_CLOAKED = 0x8017
EVENT_OBJECT_UNCLOAKED = 0x8018
OBJID_WINDOW = 0
CHILDID_SELF = 0
WINEVENT_OUTOFCONTEXT = 0x0000
WINEVENT_SKIPOWNPROCESS = 0x0002

ERROR_ALREADY_EXISTS = 183
ERROR_HOTKEY_ALREADY_REGISTERED = 1409

DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4

QDC_ONLY_ACTIVE_PATHS = 2
DISPLAYCONFIG_DEVICE_INFO_GET_SOURCE_NAME = 1
DISPLAYCONFIG_DEVICE_INFO_GET_TARGET_NAME = 2

PFD_DOUBLEBUFFER = 0x00000001
PFD_DRAW_TO_WINDOW = 0x00000004
PFD_SUPPORT_OPENGL = 0x00000020
PFD_SUPPORT_COMPOSITION = 0x00008000


# --- structures --------------------------------------------------------------


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", w.UINT),
        ("style", w.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", w.HINSTANCE),
        ("hIcon", w.HICON),
        ("hCursor", w.HANDLE),
        ("hbrBackground", w.HBRUSH),
        ("lpszMenuName", w.LPCWSTR),
        ("lpszClassName", w.LPCWSTR),
        ("hIconSm", w.HICON),
    ]


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", w.DWORD),
        ("rcMonitor", w.RECT),
        ("rcWork", w.RECT),
        ("dwFlags", w.DWORD),
        ("szDevice", w.WCHAR * 32),
    ]


class LUID(ctypes.Structure):
    _fields_ = [("LowPart", w.DWORD), ("HighPart", w.LONG)]


class DISPLAYCONFIG_PATH_SOURCE_INFO(ctypes.Structure):
    _fields_ = [
        ("adapterId", LUID),
        ("id", w.UINT),
        ("modeInfoIdx", w.UINT),
        ("statusFlags", w.UINT),
    ]


class DISPLAYCONFIG_RATIONAL(ctypes.Structure):
    _fields_ = [("Numerator", w.UINT), ("Denominator", w.UINT)]


class DISPLAYCONFIG_PATH_TARGET_INFO(ctypes.Structure):
    _fields_ = [
        ("adapterId", LUID),
        ("id", w.UINT),
        ("modeInfoIdx", w.UINT),
        ("outputTechnology", w.UINT),
        ("rotation", w.UINT),
        ("scaling", w.UINT),
        ("refreshRate", DISPLAYCONFIG_RATIONAL),
        ("scanLineOrdering", w.UINT),
        ("targetAvailable", w.BOOL),
        ("statusFlags", w.UINT),
    ]


class DISPLAYCONFIG_PATH_INFO(ctypes.Structure):
    _fields_ = [
        ("sourceInfo", DISPLAYCONFIG_PATH_SOURCE_INFO),
        ("targetInfo", DISPLAYCONFIG_PATH_TARGET_INFO),
        ("flags", w.UINT),
    ]


class DISPLAYCONFIG_MODE_INFO(ctypes.Structure):
    # The trailing union is opaque to us; its size (48 bytes) is fixed by the ABI.
    _fields_ = [
        ("infoType", w.UINT),
        ("id", w.UINT),
        ("adapterId", LUID),
        ("_union", ctypes.c_uint64 * 6),
    ]


class DISPLAYCONFIG_DEVICE_INFO_HEADER(ctypes.Structure):
    _fields_ = [
        ("type", w.UINT),
        ("size", w.UINT),
        ("adapterId", LUID),
        ("id", w.UINT),
    ]


class DISPLAYCONFIG_SOURCE_DEVICE_NAME(ctypes.Structure):
    _fields_ = [
        ("header", DISPLAYCONFIG_DEVICE_INFO_HEADER),
        ("viewGdiDeviceName", w.WCHAR * 32),
    ]


class DISPLAYCONFIG_TARGET_DEVICE_NAME(ctypes.Structure):
    _fields_ = [
        ("header", DISPLAYCONFIG_DEVICE_INFO_HEADER),
        ("flags", w.UINT),
        ("outputTechnology", w.UINT),
        ("edidManufactureId", w.USHORT),
        ("edidProductCodeId", w.USHORT),
        ("connectorInstance", w.UINT),
        ("monitorFriendlyDeviceName", w.WCHAR * 64),
        ("monitorDevicePath", w.WCHAR * 128),
    ]


class SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_ubyte),
        ("BatteryFlag", ctypes.c_ubyte),
        ("BatteryLifePercent", ctypes.c_ubyte),
        ("SystemStatusFlag", ctypes.c_ubyte),
        ("BatteryLifeTime", w.DWORD),
        ("BatteryFullLifeTime", w.DWORD),
    ]


class PIXELFORMATDESCRIPTOR(ctypes.Structure):
    _fields_ = [
        ("nSize", w.WORD),
        ("nVersion", w.WORD),
        ("dwFlags", w.DWORD),
        ("iPixelType", ctypes.c_ubyte),
        ("cColorBits", ctypes.c_ubyte),
        ("_colour_layout", ctypes.c_ubyte * 6),
        ("cAlphaBits", ctypes.c_ubyte),
        ("cAlphaShift", ctypes.c_ubyte),
        ("_accum", ctypes.c_ubyte * 5),
        ("cDepthBits", ctypes.c_ubyte),
        ("cStencilBits", ctypes.c_ubyte),
        ("cAuxBuffers", ctypes.c_ubyte),
        ("iLayerType", ctypes.c_ubyte),
        ("bReserved", ctypes.c_ubyte),
        ("dwLayerMask", w.DWORD),
        ("dwVisibleMask", w.DWORD),
        ("dwDamageMask", w.DWORD),
    ]


# --- prototypes --------------------------------------------------------------


def _proto(dll, name, restype, *argtypes):
    fn = getattr(dll, name)
    fn.restype = restype
    fn.argtypes = argtypes
    return fn


def optional_function(dll, name, restype, *argtypes):
    """Resolve an export that may be missing on older Windows builds."""
    try:
        return _proto(dll, name, restype, *argtypes)
    except AttributeError:
        return None


_P = ctypes.POINTER
_int = ctypes.c_int

# windows
GetForegroundWindow = _proto(user32, "GetForegroundWindow", w.HWND)
SetForegroundWindow = _proto(user32, "SetForegroundWindow", w.BOOL, w.HWND)
GetWindowRect = _proto(user32, "GetWindowRect", w.BOOL, w.HWND, _P(w.RECT))
GetClientRect = _proto(user32, "GetClientRect", w.BOOL, w.HWND, _P(w.RECT))
IsWindow = _proto(user32, "IsWindow", w.BOOL, w.HWND)
IsWindowVisible = _proto(user32, "IsWindowVisible", w.BOOL, w.HWND)
IsIconic = _proto(user32, "IsIconic", w.BOOL, w.HWND)
IsZoomed = _proto(user32, "IsZoomed", w.BOOL, w.HWND)
GetAncestor = _proto(user32, "GetAncestor", w.HWND, w.HWND, w.UINT)
GetWindow = _proto(user32, "GetWindow", w.HWND, w.HWND, w.UINT)
EnumWindows = _proto(user32, "EnumWindows", w.BOOL, WNDENUMPROC, w.LPARAM)
EnumChildWindows = _proto(user32, "EnumChildWindows", w.BOOL, w.HWND, WNDENUMPROC, w.LPARAM)
GetClassNameW = _proto(user32, "GetClassNameW", _int, w.HWND, w.LPWSTR, _int)
GetWindowTextW = _proto(user32, "GetWindowTextW", _int, w.HWND, w.LPWSTR, _int)
GetWindowThreadProcessId = _proto(user32, "GetWindowThreadProcessId", w.DWORD, w.HWND, _P(w.DWORD))
GetWindowLongPtrW = _proto(user32, "GetWindowLongPtrW", LONG_PTR, w.HWND, _int)
SetWindowLongPtrW = _proto(user32, "SetWindowLongPtrW", LONG_PTR, w.HWND, _int, LONG_PTR)
SetWindowPos = _proto(
    user32, "SetWindowPos", w.BOOL, w.HWND, w.HWND, _int, _int, _int, _int, w.UINT
)
ShowWindow = _proto(user32, "ShowWindow", w.BOOL, w.HWND, _int)
SetWindowRgn = _proto(user32, "SetWindowRgn", _int, w.HWND, w.HRGN, w.BOOL)
SetLayeredWindowAttributes = _proto(
    user32, "SetLayeredWindowAttributes", w.BOOL, w.HWND, w.COLORREF, ctypes.c_ubyte, w.DWORD
)
InvalidateRect = _proto(user32, "InvalidateRect", w.BOOL, w.HWND, _P(w.RECT), w.BOOL)
SetPropW = _proto(user32, "SetPropW", w.BOOL, w.HWND, w.LPCWSTR, w.HANDLE)
RemovePropW = _proto(user32, "RemovePropW", w.HANDLE, w.HWND, w.LPCWSTR)
WindowFromPoint = _proto(user32, "WindowFromPoint", w.HWND, w.POINT)
GetCursorPos = _proto(user32, "GetCursorPos", w.BOOL, _P(w.POINT))

# window classes and messages
RegisterClassExW = _proto(user32, "RegisterClassExW", w.ATOM, _P(WNDCLASSEXW))
CreateWindowExW = _proto(
    user32,
    "CreateWindowExW",
    w.HWND,
    *(w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, _int, _int, _int, _int),
    *(w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID),
)
DestroyWindow = _proto(user32, "DestroyWindow", w.BOOL, w.HWND)
DefWindowProcW = _proto(user32, "DefWindowProcW", LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
LoadCursorW = _proto(user32, "LoadCursorW", w.HANDLE, w.HINSTANCE, w.LPVOID)
FindWindowW = _proto(user32, "FindWindowW", w.HWND, w.LPCWSTR, w.LPCWSTR)
PostMessageW = _proto(user32, "PostMessageW", w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
PostThreadMessageW = _proto(
    user32, "PostThreadMessageW", w.BOOL, w.DWORD, w.UINT, w.WPARAM, w.LPARAM
)
GetMessageW = _proto(user32, "GetMessageW", _int, _P(w.MSG), w.HWND, w.UINT, w.UINT)
PeekMessageW = _proto(user32, "PeekMessageW", w.BOOL, _P(w.MSG), w.HWND, w.UINT, w.UINT, w.UINT)
TranslateMessage = _proto(user32, "TranslateMessage", w.BOOL, _P(w.MSG))
DispatchMessageW = _proto(user32, "DispatchMessageW", LRESULT, _P(w.MSG))
RegisterWindowMessageW = _proto(user32, "RegisterWindowMessageW", w.UINT, w.LPCWSTR)
AllowSetForegroundWindow = _proto(user32, "AllowSetForegroundWindow", w.BOOL, w.DWORD)

# monitors and dpi
EnumDisplayMonitors = _proto(
    user32, "EnumDisplayMonitors", w.BOOL, w.HDC, _P(w.RECT), MONITORENUMPROC, w.LPARAM
)
GetMonitorInfoW = _proto(user32, "GetMonitorInfoW", w.BOOL, w.HMONITOR, _P(MONITORINFOEXW))
MonitorFromWindow = _proto(user32, "MonitorFromWindow", w.HMONITOR, w.HWND, w.DWORD)
GetDpiForMonitor = _proto(
    shcore, "GetDpiForMonitor", ctypes.c_long, w.HMONITOR, _int, _P(w.UINT), _P(w.UINT)
)
SetProcessDpiAwarenessContext = _proto(user32, "SetProcessDpiAwarenessContext", w.BOOL, w.HANDLE)
GetThreadDpiAwarenessContext = _proto(user32, "GetThreadDpiAwarenessContext", w.HANDLE)
AreDpiAwarenessContextsEqual = _proto(
    user32, "AreDpiAwarenessContextsEqual", w.BOOL, w.HANDLE, w.HANDLE
)
GetDisplayConfigBufferSizes = _proto(
    user32, "GetDisplayConfigBufferSizes", w.LONG, w.UINT, _P(w.UINT), _P(w.UINT)
)
QueryDisplayConfig = _proto(
    user32,
    "QueryDisplayConfig",
    w.LONG,
    w.UINT,
    *(_P(w.UINT), _P(DISPLAYCONFIG_PATH_INFO), _P(w.UINT), _P(DISPLAYCONFIG_MODE_INFO)),
    w.LPVOID,
)
DisplayConfigGetDeviceInfo = _proto(user32, "DisplayConfigGetDeviceInfo", w.LONG, w.LPVOID)

# dwm
DwmGetWindowAttribute = _proto(
    dwmapi, "DwmGetWindowAttribute", ctypes.c_long, w.HWND, w.DWORD, w.LPVOID, w.DWORD
)
DwmSetWindowAttribute = _proto(
    dwmapi, "DwmSetWindowAttribute", ctypes.c_long, w.HWND, w.DWORD, w.LPVOID, w.DWORD
)

# hooks and hotkeys
SetWinEventHook = _proto(
    user32,
    "SetWinEventHook",
    w.HANDLE,
    *(w.DWORD, w.DWORD, w.HMODULE, WINEVENTPROC, w.DWORD, w.DWORD, w.DWORD),
)
UnhookWinEvent = _proto(user32, "UnhookWinEvent", w.BOOL, w.HANDLE)
RegisterHotKey = _proto(user32, "RegisterHotKey", w.BOOL, w.HWND, _int, w.UINT, w.UINT)
UnregisterHotKey = _proto(user32, "UnregisterHotKey", w.BOOL, w.HWND, _int)

# session and power
WTSRegisterSessionNotification = _proto(
    wtsapi32, "WTSRegisterSessionNotification", w.BOOL, w.HWND, w.DWORD
)
WTSUnRegisterSessionNotification = _proto(
    wtsapi32, "WTSUnRegisterSessionNotification", w.BOOL, w.HWND
)
GetSystemPowerStatus = _proto(kernel32, "GetSystemPowerStatus", w.BOOL, _P(SYSTEM_POWER_STATUS))

# gdi
CreateRectRgn = _proto(gdi32, "CreateRectRgn", w.HRGN, _int, _int, _int, _int)
CreateRoundRectRgn = _proto(
    gdi32, "CreateRoundRectRgn", w.HRGN, _int, _int, _int, _int, _int, _int
)
CombineRgn = _proto(gdi32, "CombineRgn", _int, w.HRGN, w.HRGN, w.HRGN, _int)
DeleteObject = _proto(gdi32, "DeleteObject", w.BOOL, w.HANDLE)
GetStockObject = _proto(gdi32, "GetStockObject", w.HANDLE, _int)
CreateSolidBrush = _proto(gdi32, "CreateSolidBrush", w.HBRUSH, w.COLORREF)
GetDC = _proto(user32, "GetDC", w.HDC, w.HWND)
ReleaseDC = _proto(user32, "ReleaseDC", _int, w.HWND, w.HDC)
GetPixel = _proto(gdi32, "GetPixel", w.COLORREF, w.HDC, _int, _int)
ChoosePixelFormat = _proto(gdi32, "ChoosePixelFormat", _int, w.HDC, _P(PIXELFORMATDESCRIPTOR))
SetPixelFormat = _proto(gdi32, "SetPixelFormat", w.BOOL, w.HDC, _int, _P(PIXELFORMATDESCRIPTOR))
SwapBuffers = _proto(gdi32, "SwapBuffers", w.BOOL, w.HDC)

# kernel
GetModuleHandleW = _proto(kernel32, "GetModuleHandleW", w.HMODULE, w.LPCWSTR)
GetCurrentThreadId = _proto(kernel32, "GetCurrentThreadId", w.DWORD)
CreateMutexW = _proto(kernel32, "CreateMutexW", w.HANDLE, w.LPVOID, w.BOOL, w.LPCWSTR)
CloseHandle = _proto(kernel32, "CloseHandle", w.BOOL, w.HANDLE)

#: Windows 10 1903+ (documented): whether the window is in a Snap arrangement.
IsWindowArranged = optional_function(user32, "IsWindowArranged", w.BOOL, w.HWND)


def last_error() -> int:
    return ctypes.get_last_error()


def winerror(context: str) -> OSError:
    """Build an OSError for the calling thread's last Win32 error."""
    code = ctypes.get_last_error()
    return OSError(0, f"{context}: {ctypes.FormatError(code).strip()}", None, code)
