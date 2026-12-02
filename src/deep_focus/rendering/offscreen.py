"""Rendering a still frame without any visible window (screenshots, tests)."""

from __future__ import annotations

import ctypes

from deep_focus import APP_ID
from deep_focus.geometry import Rect
from deep_focus.platform.windows import api
from deep_focus.platform.windows.native_window import OVERLAY_CLASS, _ensure_class
from deep_focus.rendering import gl, palettes
from deep_focus.rendering.pipeline import Buffers, Layer, Pipeline, Surface
from deep_focus.rendering.registry import Animation
from deep_focus.rendering.uniforms import Look, view_for


def create_hidden_window() -> int:
    """A never-shown window that can hold an OpenGL context."""
    _ensure_class()
    hwnd = api.CreateWindowExW(
        api.WS_EX_TOOLWINDOW, OVERLAY_CLASS, f"{APP_ID} graphics", api.WS_POPUP,
        0, 0, 1, 1, None, None, api.GetModuleHandleW(None), None,
    )  # fmt: skip
    if not hwnd:
        raise api.winerror("CreateWindowEx (graphics)")
    return hwnd


class OffscreenRenderer:
    def __init__(self):
        self._hwnd = create_hidden_window()
        self.ctx = gl.Context(self._hwnd)
        self.pipeline = Pipeline(self.ctx)
        self._buffers = Buffers(self.ctx)
        self._output = Surface(self.ctx, gl.RGBA8, gl.RGBA, gl.UNSIGNED_BYTE)

    def render(
        self,
        animation: Animation,
        bounds: Rect,
        *,
        virtual: Rect | None = None,
        time: float = 100.0,
        palette: str = palettes.DEFAULT_PALETTE,
        brightness: float = 0.25,
        intensity: float = 0.40,
        scale: float = 0.75,
        continuous: bool = True,
    ) -> bytes:
        """Return top-down RGBA rows for the given monitor rectangle."""
        error = self.pipeline.prepare(animation)
        if error:
            raise gl.ShaderError(error)
        size = (bounds.width, bounds.height)
        self._output.ensure(*size)
        self._buffers.invalidate()
        look = Look(0.35, brightness, intensity, palettes.get(palette).linear)
        view = view_for(bounds, virtual or bounds, "offscreen", continuous)
        self.pipeline.draw(
            self._buffers, self._output.framebuffer, size, [Layer(animation)],
            view, look, time, scale,
        )  # fmt: skip
        self._output.bind()
        row = size[0] * 4
        data = (ctypes.c_ubyte * (row * size[1]))()
        self.ctx.PixelStorei(gl.PACK_ALIGNMENT, 1)
        self.ctx.ReadPixels(0, 0, *size, gl.RGBA, gl.UNSIGNED_BYTE, data)
        raw = bytes(data)
        return b"".join(raw[y * row : (y + 1) * row] for y in range(size[1] - 1, -1, -1))

    def close(self) -> None:
        self._buffers.delete()
        self._output.delete()
        self.pipeline.delete()
        self.ctx.destroy()
        api.DestroyWindow(self._hwnd)
