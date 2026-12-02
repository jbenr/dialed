# Development log

## Status (2026-11-29)

| Phase | State |
|---|---|
| 1 Core spotlight | done; verified on three physical monitors |
| 2 Rendering engine, Deep Space | done; on-screen check to be repeated after the last optimisations |
| 3 Dynamic focus, transitions, input policies | done; verified on three physical monitors |
| 4 Additional animations | done; reviewed as still images, not yet watched for long periods |
| 5 Settings and customization | done; tested through the real controls |
| 6 Refinement and packaging | executable builds and passes a smoke test; long-run testing outstanding |

The project was specified under the working title "Ethereal", was first called Deep
Focus, and is now called Dialed. Two names follow from the specification and are kept: the
*environment* "Deep Focus" (next to Soft Focus and Ambient Only) and the *animation*
"Ethereal Waves".

## Decisions

Reasons are in [docs/architecture.md](docs/architecture.md).

- Overlays are native Win32 windows in physical pixels; Qt provides event loop, tray and
  settings. A probe confirmed layered windows + OpenGL + regions before anything was built.
- Spotlight: topmost dim layer with a window region. Two layers cross-fade in log space.
- One WGL 3.3 context on one thread through a small ctypes binding. No PyOpenGL, ModernGL,
  QOpenGLWidget, pywin32 or Pydantic: the only dependency is PySide6-Essentials.
- Hotkeys on their own thread, so that the emergency exit survives a hung GUI.
- Continuous mode is the default. It works in physical pixels, so it is exact across
  resolutions; on mixed-DPI desktops objects are the same size in pixels, not in inches.

## Findings along the way

- `CreateRoundRectRgn` omits one pixel on the right and bottom.
- `GetPixel` waits for the compositor, about 17 ms per call. It misled one frame-rate
  reading; trust the engine's frame counter instead.
- A virtual environment's `python.exe` is a launcher; tests start the base interpreter.
- Files named `*_test.py` are imported by pytest; a helper with that suffix armed its
  watchdog inside the test run.
- Conda keeps `ffi-8.dll` in `Library\bin`; without the search path added in the spec, the
  packaged executable would not start.
- With every monitor off, the NVIDIA driver discards OpenGL presentation.
- The GPU rarely leaves idle clocks under this load, which inflates utilisation figures.
- Frame pacing used to make up for missed frames after a stall by rendering faster. Found
  by reading the code, fixed, covered by unit tests.
- Nebulae move so slowly that refreshing their low-resolution pass every third frame is
  invisible and saves a third of Deep Space's cost.

## Known limitations

- Windows surfaces in higher z-bands (Alt+Tab, Start, notifications, UAC) stay bright.
- Elevated windows send no events; they are followed by timer.
- With Dynamic Focus, an always-on-top window of another application that overlaps the
  focused one is bright within the opening. With Locked Focus it is dimmed.
- A window straddling two monitors is hidden on the ambient one (Deep Focus).
- After a graphics failure, animations stay off until Dialed is restarted.
- New shader files are found at startup only.

## Outstanding

1. On lit monitors: `python -m pytest tests/integration` (all suites, three monitors) and
   `python scripts/benchmark.py --worst-case --seconds 10`.
2. Mixed DPI on real hardware. Conversions are unit-tested, but every monitor of the
   development machine runs at 100%.
3. The manual checklist, above all: real applications' menus and dialogs, sleep and resume,
   session lock, cable unplugging, and a full working day.
4. Watch each animation for an hour at default settings and adjust by eye.
5. A signed installer and continuous integration.
