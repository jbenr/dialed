"""Draws animations: optional backdrop pass, scene pass, then upscale and dither.

The scene is rendered in linear light at reduced resolution into a floating-point buffer.
The final pass upscales it with a bicubic filter, converts to sRGB and dithers. Dithering
is what keeps these very dark gradients free of visible banding on 8-bit displays.
"""

from __future__ import annotations

import ctypes
from collections.abc import Sequence
from dataclasses import dataclass, field

from deep_focus.rendering import gl
from deep_focus.rendering.registry import SHADER_DIR, Animation
from deep_focus.rendering.uniforms import Look, View

_VERTEX = """#version 330 core
out vec2 vUv;
void main() {
    vUv = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(vUv * 2.0 - 1.0, 0.0, 1.0);
}
"""

_FOOTER = """
#line 1 2
void main() {
    vec2 p = uOrigin + vUv * uExtent;
#ifdef BACKDROP_PASS
    fragColor = max(backdrop(p), 0.0);
#else
    fragColor = vec4(max(scene(p), 0.0), 1.0);
#endif
}
"""


class Program:
    def __init__(self, ctx: gl.Context, fragment: str):
        self._ctx = ctx
        self.id = ctx.compile_program(_VERTEX, fragment)
        self._locations: dict[str, int] = {}

    def location(self, name: str) -> int:
        location = self._locations.get(name)
        if location is None:
            location = self._ctx.GetUniformLocation(self.id, name.encode())
            self._locations[name] = location
        return location

    def use(self) -> None:
        self._ctx.UseProgram(self.id)

    def set1i(self, name: str, value: int) -> None:
        if (location := self.location(name)) >= 0:
            self._ctx.Uniform1i(location, value)

    def set1f(self, name: str, value: float) -> None:
        if (location := self.location(name)) >= 0:
            self._ctx.Uniform1f(location, value)

    def set2f(self, name: str, value: tuple[float, float]) -> None:
        if (location := self.location(name)) >= 0:
            self._ctx.Uniform2f(location, *value)

    def set3fv(self, name: str, values: Sequence[float]) -> None:
        if (location := self.location(name)) >= 0:
            array = (ctypes.c_float * len(values))(*values)
            self._ctx.Uniform3fv(location, len(values) // 3, array)

    def delete(self) -> None:
        self._ctx.DeleteProgram(self.id)


class Surface:
    """A texture that can be rendered to; reallocated only when its size changes."""

    def __init__(self, ctx: gl.Context, internal: int, layout: int, kind: int):
        self._ctx = ctx
        self._format = (internal, layout, kind)
        self.size = (0, 0)
        self.texture = 0
        self.framebuffer = 0

    def ensure(self, width: int, height: int) -> None:
        if self.size == (width, height):
            return
        self.delete()
        ctx, (internal, layout, kind) = self._ctx, self._format
        self.texture = ctx.gen(ctx.GenTextures)
        ctx.BindTexture(gl.TEXTURE_2D, self.texture)
        ctx.TexImage2D(gl.TEXTURE_2D, 0, internal, width, height, 0, layout, kind, None)
        for name, value in (
            (gl.TEXTURE_MIN_FILTER, gl.LINEAR),
            (gl.TEXTURE_MAG_FILTER, gl.LINEAR),
            (gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE),
            (gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE),
        ):
            ctx.TexParameteri(gl.TEXTURE_2D, name, value)
        self.framebuffer = ctx.gen(ctx.GenFramebuffers)
        ctx.BindFramebuffer(gl.FRAMEBUFFER, self.framebuffer)
        ctx.FramebufferTexture2D(
            gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, self.texture, 0
        )
        if ctx.CheckFramebufferStatus(gl.FRAMEBUFFER) != gl.FRAMEBUFFER_COMPLETE:
            self.delete()
            raise gl.GraphicsError(f"cannot render to a {width}x{height} buffer")
        self.size = (width, height)

    def bind(self) -> None:
        self._ctx.BindFramebuffer(gl.FRAMEBUFFER, self.framebuffer)
        self._ctx.Viewport(0, 0, *self.size)

    def delete(self) -> None:
        if self.framebuffer:
            self._ctx.delete(self._ctx.DeleteFramebuffers, self.framebuffer)
        if self.texture:
            self._ctx.delete(self._ctx.DeleteTextures, self.texture)
        self.texture = self.framebuffer = 0
        self.size = (0, 0)


@dataclass
class Buffers:
    """Per-monitor intermediate surfaces."""

    ctx: gl.Context
    scene: Surface = field(init=False)
    backdrop: Surface = field(init=False)
    backdrop_of: str | None = None  #: animation whose backdrop is stored
    backdrop_age: int = 0  #: frames since it was drawn

    def __post_init__(self):
        # The packed format has ample precision for dark images at half the bandwidth.
        packed = (gl.R11F_G11F_B10F, gl.RGB, gl.UNSIGNED_INT_10F_11F_11F_REV)
        self.scene = Surface(self.ctx, *packed)
        self.backdrop = Surface(self.ctx, gl.RGBA16F, gl.RGBA, gl.HALF_FLOAT)

    def invalidate(self) -> None:
        """Forget cached content after a break in time."""
        self.backdrop_of = None

    def delete(self) -> None:
        self.scene.delete()
        self.backdrop.delete()


@dataclass(frozen=True, slots=True)
class Layer:
    """One animation and its weight; two of them during a cross-fade."""

    animation: Animation
    weight: float = 1.0


def scaled(size: tuple[int, int], scale: float) -> tuple[int, int]:
    return max(8, round(size[0] * scale)), max(8, round(size[1] * scale))


class Pipeline:
    def __init__(self, ctx: gl.Context):
        self._ctx = ctx
        self._common = (SHADER_DIR / "common.glsl").read_text(encoding="utf-8")
        self._programs: dict[tuple[str, bool], Program] = {}
        self._failed: dict[str, str] = {}
        self._final = Program(ctx, (SHADER_DIR / "final.glsl").read_text(encoding="utf-8"))
        self._vertex_array = ctx.gen(ctx.GenVertexArrays)
        ctx.BindVertexArray(self._vertex_array)
        ctx.Disable(gl.DITHER)

    def prepare(self, animation: Animation) -> str | None:
        """Compile an animation if needed. Returns an error message on failure."""
        if animation.is_black:
            return None
        if animation.id in self._failed:
            return self._failed[animation.id]
        try:
            for backdrop in (True, False) if animation.backdrop else (False,):
                if (animation.id, backdrop) not in self._programs:
                    self._programs[animation.id, backdrop] = Program(
                        self._ctx, self._assemble(animation, backdrop)
                    )
        except gl.ShaderError as exc:
            self._failed[animation.id] = str(exc)
            return str(exc)
        return None

    def draw(
        self,
        buffers: Buffers,
        framebuffer: int,
        size: tuple[int, int],
        layers: Sequence[Layer],
        view: View,
        look: Look,
        time: float,
        scale: float,
    ) -> None:
        ctx = self._ctx
        visible = [la for la in layers if la.weight > 0 and not la.animation.is_black]
        if not visible:
            ctx.BindFramebuffer(gl.FRAMEBUFFER, framebuffer)
            ctx.Viewport(0, 0, *size)
            ctx.ClearColor(0, 0, 0, 1)
            ctx.Clear(gl.COLOR_BUFFER_BIT)
            return

        scene_size = scaled(size, scale * max(la.animation.scale for la in visible))
        buffers.scene.ensure(*scene_size)
        buffers.scene.bind()
        ctx.ClearColor(0, 0, 0, 0)
        ctx.Clear(gl.COLOR_BUFFER_BIT)
        for layer in visible:
            animation = layer.animation
            if animation.backdrop:
                if self._backdrop_stale(buffers, animation, size):
                    buffers.backdrop.bind()
                    program = self._programs[animation.id, True]
                    self._set_uniforms(program, buffers.backdrop.size, view, look, time)
                    ctx.DrawArrays(gl.TRIANGLES, 0, 3)
                    buffers.scene.bind()
                ctx.ActiveTexture(gl.TEXTURE0)
                ctx.BindTexture(gl.TEXTURE_2D, buffers.backdrop.texture)
            program = self._programs[animation.id, False]
            self._set_uniforms(program, buffers.scene.size, view, look, time)
            # Layers add up to one, so cross-fades blend in linear light.
            ctx.Enable(gl.BLEND)
            ctx.BlendColor(0, 0, 0, layer.weight)
            ctx.BlendFunc(gl.CONSTANT_ALPHA, gl.ONE)
            ctx.DrawArrays(gl.TRIANGLES, 0, 3)
            ctx.Disable(gl.BLEND)

        ctx.BindFramebuffer(gl.FRAMEBUFFER, framebuffer)
        ctx.Viewport(0, 0, *size)
        ctx.ActiveTexture(gl.TEXTURE0)
        ctx.BindTexture(gl.TEXTURE_2D, buffers.scene.texture)
        final = self._final
        final.use()
        final.set1i("uScene", 0)
        final.set2f("uSceneSize", buffers.scene.size)
        final.set2f("uOutputSize", size)
        final.set1f("uGain", look.brightness * 4.0)  # 25% is the designed exposure
        ctx.DrawArrays(gl.TRIANGLES, 0, 3)

    @staticmethod
    def _backdrop_stale(buffers: Buffers, animation: Animation, size: tuple[int, int]) -> bool:
        """Decide whether the stored backdrop must be redrawn, and account for this frame.

        Backdrops hold slow, soft shapes, so they can be refreshed less often than the
        scene drawn over them.
        """
        wanted = scaled(size, animation.backdrop)
        buffers.backdrop_age += 1
        if (
            buffers.backdrop.size == wanted
            and buffers.backdrop_of == animation.id
            and buffers.backdrop_age < animation.backdrop_every
        ):
            return False
        buffers.backdrop.ensure(*wanted)
        buffers.backdrop_of, buffers.backdrop_age = animation.id, 0
        return True

    def delete(self) -> None:
        for program in (*self._programs.values(), self._final):
            program.delete()
        self._programs.clear()

    # -- internals ------------------------------------------------------------

    def _assemble(self, animation: Animation, backdrop: bool) -> str:
        version, _, body = self._common.partition("\n")
        define = "#define BACKDROP_PASS\n" if backdrop else ""
        # Source string 1 is the animation's own file, so error messages carry its lines.
        return f"{version}\n{define}{body}\n#line 1 1\n{animation.source}\n{_FOOTER}"

    @staticmethod
    def _set_uniforms(
        program: Program, resolution: tuple[int, int], view: View, look: Look, time: float
    ) -> None:
        program.use()
        program.set1f("uTime", time)
        program.set2f("uResolution", resolution)
        program.set2f("uOrigin", view.origin)
        program.set2f("uExtent", view.extent)
        program.set1f("uPixel", view.extent[1] / resolution[1])
        program.set2f("uMonitorPosition", view.position)
        program.set2f("uMonitorSize", view.size)
        program.set2f("uVirtualSize", view.virtual)
        program.set1f("uSpeed", look.speed)
        program.set1f("uBrightness", look.brightness)
        program.set1f("uIntensity", look.intensity)
        program.set1f("uSeed", view.seed)
        program.set3fv("uPalette", look.palette)
        program.set1i("uBackdrop", 0)
