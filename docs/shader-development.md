# Writing animations

An animation is one GLSL file. Put it in `%LOCALAPPDATA%\DeepFocus\shaders` (or, to ship
it, in `src/deep_focus/rendering/shaders`), restart Deep Focus, and it appears in the tray
and the settings. Nothing needs to be registered.

## The smallest animation

`quiet_rain.frag`; the file name (lowercase letters, digits, `_`) is its identifier:

```glsl
// @name Quiet Rain
// @order 60

vec3 scene(vec2 p) {
    float glow = exp(-dot(p, p) * 3.0);
    return uPalette[0] + uPalette[2] * glow * 0.1 * uIntensity;
}
```

`scene` returns **linear light**, not sRGB. At the default brightness, 0.01 is a visible
dark tone, 0.05 is already bright for this application, and 1.0 is reserved for star cores.

## Coordinates

`p` is in scene units: 1 unit is 1080 physical pixels, y points up. In continuous mode the
origin is the centre of the whole virtual desktop, so monitors show adjoining parts of one
picture as long as you only use `p` (never `vUv` or `gl_FragCoord`) for composition. A
monitor may lie entirely at negative coordinates, be portrait, or be three units wide.

## Uniforms

| Uniform | Meaning |
|---|---|
| `float uTime` | seconds, already multiplied by the speed setting |
| `vec3 uPalette[5]` | void, shadow, body, accent, highlight |
| `float uIntensity` | 0..1, how present the effect is (default 0.4) |
| `float uPixel` | size of one rendered pixel in scene units |
| `float uSeed` | differs per monitor in independent mode |
| `float uSpeed`, `uBrightness` | raw settings; brightness is applied for you |
| `vec2 uResolution` | size of the buffer being rendered |
| `vec2 uMonitorPosition`, `uMonitorSize`, `uVirtualSize` | physical pixels |
| `vec2 uOrigin`, `uExtent` | this monitor's part of the scene |

## Helpers

`noise(vec3)` and `fbm(vec3, octaves)` (roughly -1..1), `hash3(ivec2 cell, int layer)`
(three values in 0..1), `rotate(vec2, angle)`, `luminance(vec3)`, `TAU`. Hashes are integer
based and stay exact after hours of drift; `fract(sin(x) * 43758.5)` does not.

## Tags

| Tag | Meaning |
|---|---|
| `@name` | display name (default: from the file name) |
| `@order` | position in lists (default 500) |
| `@scale` | multiplies the user's render resolution; use 0.4 for soft images |
| `@backdrop` | resolution of an extra pass, see below |
| `@backdrop_every` | frames between updates of that pass (default 1) |

### Backdrop pass

Expensive, soft things (clouds) can be painted at a fraction of the resolution and used by
the sharp pass:

```glsl
// @backdrop 0.2
// @backdrop_every 3

#ifdef BACKDROP_PASS
vec4 backdrop(vec2 p) { return vec4(uPalette[1] * fbm(vec3(p, uTime * 0.01), 5), 1.0); }
vec3 scene(vec2 p) { return vec3(0.0); }
#else
vec3 scene(vec2 p) { return backdropAt(vUv).rgb; }   // smoothly enlarged
#endif
```

Four floats are stored; negative values are clamped.

## Looking at it

```powershell
.\.venv\Scripts\python.exe scripts\render_still.py quiet_rain out.png --size 3440x1440
.\.venv\Scripts\python.exe scripts\render_still.py quiet_rain out.png --brightness 1 --time 900
```

Try `--origin` for other parts of the scene, several `--time` values including very large
ones, and `--palette graphite`. If it does not compile, Deep Focus shows black instead; the
compiler message, with line numbers of your file, is in `%LOCALAPPDATA%\DeepFocus\deep_focus.log`.

## House rules

- It will be seen from the corner of an eye for hours. No flashes, no pulsing, nothing
  that crosses the screen. Judge it at default speed (0.35), brightness (25%) and intensity.
- Most of the picture is black.
- Nothing may visibly repeat or loop. Let time be one dimension of the noise.
- Points need a minimum size of about `0.75 * uPixel`, with brightness reduced in return,
  or they shimmer as they move.
- Measure: `python scripts/benchmark.py --only quiet_rain`. The built-in animations take
  0.14 to 0.20 ms per 3440x1440 frame at full clocks on an RTX 4070 Ti SUPER.

The tests in `tests/integration/test_live_rendering.py` check every built-in animation for
darkness, response to brightness, frame-to-frame steadiness, validity after long runs,
seamless monitor edges and per-monitor seeds.
