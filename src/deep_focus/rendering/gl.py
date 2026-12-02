"""A minimal OpenGL 3.3 core binding and WGL context.

Only the few dozen entry points the renderer needs are bound. ctypes releases the GIL
around every call, so a driver that blocks never stalls window tracking on the GUI thread.
"""

from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes as w

from deep_focus.platform.windows import api

log = logging.getLogger(__name__)

opengl32 = ctypes.WinDLL("opengl32", use_last_error=True)

FRAGMENT_SHADER = 0x8B30
VERTEX_SHADER = 0x8B31
COMPILE_STATUS = 0x8B81
LINK_STATUS = 0x8B82
INFO_LOG_LENGTH = 0x8B84
COLOR_BUFFER_BIT = 0x4000
TRIANGLES = 0x0004
TEXTURE_2D = 0x0DE1
TEXTURE0 = 0x84C0
TEXTURE_MIN_FILTER = 0x2801
TEXTURE_MAG_FILTER = 0x2800
TEXTURE_WRAP_S = 0x2802
TEXTURE_WRAP_T = 0x2803
LINEAR = 0x2601
CLAMP_TO_EDGE = 0x812F
RGBA = 0x1908
RGB = 0x1907
RGBA16F = 0x881A
RGBA8 = 0x8058
HALF_FLOAT = 0x140B
R11F_G11F_B10F = 0x8C3A
UNSIGNED_INT_10F_11F_11F_REV = 0x8C3B
UNSIGNED_BYTE = 0x1401
FRAMEBUFFER = 0x8D40
COLOR_ATTACHMENT0 = 0x8CE0
FRAMEBUFFER_COMPLETE = 0x8CD5
BLEND = 0x0BE2
ONE = 1
CONSTANT_ALPHA = 0x8003
DITHER = 0x0BD0
TIME_ELAPSED = 0x88BF
QUERY_RESULT = 0x8866
QUERY_RESULT_AVAILABLE = 0x8867
VERSION = 0x1F02
RENDERER = 0x1F01
PACK_ALIGNMENT = 0x0D05
OUT_OF_MEMORY = 0x0505
CONTEXT_LOST = 0x0507

_f, _i, _u, _p = ctypes.c_float, ctypes.c_int, ctypes.c_uint, ctypes.c_void_p
_up = ctypes.POINTER(ctypes.c_uint)
_ip = ctypes.POINTER(ctypes.c_int)

_FUNCTIONS: dict[str, tuple] = {
    "Clear": (None, _u),
    "ClearColor": (None, _f, _f, _f, _f),
    "Viewport": (None, _i, _i, _i, _i),
    "GetString": (ctypes.c_char_p, _u),
    "GetError": (_u,),
    "Enable": (None, _u),
    "Disable": (None, _u),
    "BlendFunc": (None, _u, _u),
    "BlendColor": (None, _f, _f, _f, _f),
    "DrawArrays": (None, _u, _i, _i),
    "Finish": (None,),
    "GenTextures": (None, _i, _up),
    "DeleteTextures": (None, _i, _up),
    "BindTexture": (None, _u, _u),
    "ActiveTexture": (None, _u),
    "TexImage2D": (None, _u, _i, _i, _i, _i, _i, _u, _u, _p),
    "TexParameteri": (None, _u, _u, _i),
    "ReadPixels": (None, _i, _i, _i, _i, _u, _u, _p),
    "PixelStorei": (None, _u, _i),
    "CreateShader": (_u, _u),
    "ShaderSource": (None, _u, _i, ctypes.POINTER(ctypes.c_char_p), _ip),
    "CompileShader": (None, _u),
    "GetShaderiv": (None, _u, _u, _ip),
    "GetShaderInfoLog": (None, _u, _i, _ip, ctypes.c_char_p),
    "DeleteShader": (None, _u),
    "CreateProgram": (_u,),
    "AttachShader": (None, _u, _u),
    "LinkProgram": (None, _u),
    "GetProgramiv": (None, _u, _u, _ip),
    "GetProgramInfoLog": (None, _u, _i, _ip, ctypes.c_char_p),
    "DeleteProgram": (None, _u),
    "UseProgram": (None, _u),
    "GetUniformLocation": (_i, _u, ctypes.c_char_p),
    "Uniform1i": (None, _i, _i),
    "Uniform1f": (None, _i, _f),
    "Uniform2f": (None, _i, _f, _f),
    "Uniform3fv": (None, _i, _i, ctypes.POINTER(_f)),
    "GenFramebuffers": (None, _i, _up),
    "BindFramebuffer": (None, _u, _u),
    "FramebufferTexture2D": (None, _u, _u, _u, _u, _i),
    "CheckFramebufferStatus": (_u, _u),
    "DeleteFramebuffers": (None, _i, _up),
    "GenVertexArrays": (None, _i, _up),
    "BindVertexArray": (None, _u),
    "GenQueries": (None, _i, _up),
    "BeginQuery": (None, _u, _u),
    "EndQuery": (None, _u),
    "GetQueryObjectuiv": (None, _u, _u, _up),
    "GetQueryObjectui64v": (None, _u, _u, ctypes.POINTER(ctypes.c_uint64)),
    "DeleteQueries": (None, _i, _up),
}


class GraphicsError(RuntimeError):
    pass


class ShaderError(GraphicsError):
    pass


def _wgl(name, restype, *argtypes):
    fn = getattr(opengl32, name)
    fn.restype, fn.argtypes = restype, argtypes
    return fn


wglCreateContext = _wgl("wglCreateContext", w.HANDLE, w.HDC)
wglDeleteContext = _wgl("wglDeleteContext", w.BOOL, w.HANDLE)
wglMakeCurrent = _wgl("wglMakeCurrent", w.BOOL, w.HDC, w.HANDLE)
wglGetProcAddress = _wgl("wglGetProcAddress", _p, ctypes.c_char_p)


def _proc_address(name: str) -> int | None:
    address = wglGetProcAddress(name.encode())
    # Some drivers report failure with small sentinel values instead of NULL.
    return None if address in (None, 0, 1, 2, 3, 0xFFFFFFFFFFFFFFFF) else address


class Context:
    """A core-profile context, usable with any window sharing its pixel format.

    ``hwnd`` is a hidden window that keeps the context current while nothing is on screen.
    It must belong to a thread that pumps messages.
    """

    def __init__(self, hwnd: int):
        self._handle = None
        self._current = None
        self._home_dc = self.prepare_window(hwnd)
        legacy = wglCreateContext(self._home_dc)
        if not legacy or not wglMakeCurrent(self._home_dc, legacy):
            raise GraphicsError("OpenGL is not available")
        create = _proc_address("wglCreateContextAttribsARB")
        if create:
            create_attribs = ctypes.WINFUNCTYPE(w.HANDLE, w.HDC, w.HANDLE, _ip)(create)
            # 3.3 core profile
            attributes = (_i * 7)(0x2091, 3, 0x2092, 3, 0x9126, 0x1, 0)
            self._handle = create_attribs(self._home_dc, None, attributes)
        wglMakeCurrent(None, None)
        wglDeleteContext(legacy)
        if not self._handle:
            raise GraphicsError("OpenGL 3.3 is not supported by the graphics driver")
        self.make_current(None)
        self._load()
        swap_interval = _proc_address("wglSwapIntervalEXT")
        self._swap_interval = (
            ctypes.WINFUNCTYPE(w.BOOL, _i)(swap_interval) if swap_interval else None
        )
        log.info(
            "OpenGL %s on %s",
            self.GetString(VERSION).decode(errors="replace"),
            self.GetString(RENDERER).decode(errors="replace"),
        )

    def _load(self) -> None:
        for name, (restype, *argtypes) in _FUNCTIONS.items():
            prototype = ctypes.WINFUNCTYPE(restype, *argtypes)
            address = _proc_address(f"gl{name}")
            if address:
                function = prototype(address)
            else:  # OpenGL 1.1 entry points live in opengl32.dll itself
                try:
                    function = prototype((f"gl{name}", opengl32))
                except AttributeError:
                    raise GraphicsError(f"missing OpenGL function gl{name}") from None
            setattr(self, name, function)

    @staticmethod
    def prepare_window(hwnd: int) -> int:
        """Give a window the shared pixel format and return its device context."""
        dc = api.GetDC(hwnd)
        if not dc:
            raise GraphicsError("window has no device context")
        descriptor = api.PIXELFORMATDESCRIPTOR(
            nSize=ctypes.sizeof(api.PIXELFORMATDESCRIPTOR),
            nVersion=1,
            dwFlags=api.PFD_DRAW_TO_WINDOW
            | api.PFD_SUPPORT_OPENGL
            | api.PFD_DOUBLEBUFFER
            | api.PFD_SUPPORT_COMPOSITION,
            cColorBits=32,
        )
        chosen = api.ChoosePixelFormat(dc, ctypes.byref(descriptor))
        if not chosen or not api.SetPixelFormat(dc, chosen, ctypes.byref(descriptor)):
            raise GraphicsError(f"no usable pixel format (error {api.last_error()})")
        return dc

    def make_current(self, dc: int | None) -> None:
        dc = dc or self._home_dc
        if dc == self._current:
            return
        if not wglMakeCurrent(dc, self._handle):
            self._current = None
            raise GraphicsError(f"wglMakeCurrent failed (error {api.last_error()})")
        self._current = dc

    def disable_vsync(self) -> None:
        """Frames are paced by the engine; the desktop compositor prevents tearing."""
        if self._swap_interval:
            self._swap_interval(0)

    def swap(self, dc: int) -> None:
        if not api.SwapBuffers(dc):
            raise GraphicsError(f"SwapBuffers failed (error {api.last_error()})")

    def check(self) -> None:
        """Raise on errors that mean rendering cannot continue."""
        error = self.GetError()
        if error in (OUT_OF_MEMORY, CONTEXT_LOST):
            raise GraphicsError(f"OpenGL error 0x{error:04x}")

    def destroy(self) -> None:
        if self._handle:
            wglMakeCurrent(None, None)
            wglDeleteContext(self._handle)
            self._handle = self._current = None

    # -- helpers --------------------------------------------------------------

    def gen(self, function) -> int:
        name = ctypes.c_uint()
        function(1, ctypes.byref(name))
        return name.value

    def delete(self, function, name: int) -> None:
        function(1, ctypes.byref(ctypes.c_uint(name)))

    def compile_program(self, vertex: str, fragment: str) -> int:
        shaders = []
        program = self.CreateProgram()
        try:
            for kind, source in ((VERTEX_SHADER, vertex), (FRAGMENT_SHADER, fragment)):
                shader = self.CreateShader(kind)
                shaders.append(shader)
                text = ctypes.c_char_p(source.encode())
                self.ShaderSource(shader, 1, ctypes.byref(text), None)
                self.CompileShader(shader)
                if not self._status(self.GetShaderiv, shader, COMPILE_STATUS):
                    raise ShaderError(
                        self._info_log(self.GetShaderiv, self.GetShaderInfoLog, shader)
                    )
                self.AttachShader(program, shader)
            self.LinkProgram(program)
            if not self._status(self.GetProgramiv, program, LINK_STATUS):
                raise ShaderError(
                    self._info_log(self.GetProgramiv, self.GetProgramInfoLog, program)
                )
            return program
        except ShaderError:
            self.DeleteProgram(program)
            raise
        finally:
            for shader in shaders:
                self.DeleteShader(shader)

    @staticmethod
    def _status(getter, name: int, what: int) -> int:
        value = ctypes.c_int()
        getter(name, what, ctypes.byref(value))
        return value.value

    def _info_log(self, getter, reader, name: int) -> str:
        length = max(1, self._status(getter, name, INFO_LOG_LENGTH))
        buffer = ctypes.create_string_buffer(length)
        reader(name, length, None, buffer)
        return buffer.value.decode(errors="replace").strip() or "unknown shader error"
