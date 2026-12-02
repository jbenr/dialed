# Testing

## Suites

| Command | What | Needs |
|---|---|---|
| `python -m pytest` | unit tests: geometry, DPI, planner, state, transitions, config, hotkeys, registry, pacing, quality, window grouping | nothing |
| `python -m pytest tests/integration` | live tests: real overlays, real pixels, real hotkeys, real GPU | Windows, an unlocked session, a few minutes |
| `python -m pytest tests/integration --split-monitors 2` | the same with each display treated as two monitors | as above |
| [tests/manual/checklist.md](../tests/manual/checklist.md) | what only a person can judge | patience |

Live tests cover the screen with overlays, press keys F13-F18 and F24 with
Ctrl+Alt+Shift, and briefly take the foreground. Do not use the machine meanwhile. Every
process involved has a watchdog, and tests that lack monitors skip themselves.

They work by placing a scripted application (`target_app.py`) with known colours on every
monitor, entering focus mode, and reading back single screen pixels, hit-testing results,
window styles and positions. They use scratch configuration and registry locations.

`--split-monitors` is a simulation. It exercises multi-monitor logic, transitions and
rendering, but not separate physical displays, refresh rates or DPI.

## Results

Windows 11 Pro 26200, i9-14900KS, RTX 4070 Ti SUPER (driver 610.88), 2026-11-29.
Monitors: 1920x1080 at (-1920, 212), 3440x1440 primary at (0, 0), 1080x1920 portrait at
(3440, -487), all at 100% scaling.

During the session Windows stopped reporting all monitors but one, most likely because they
were switched off. Results are therefore listed by where they were obtained.

| Suite | Three physical monitors | Later, final code, one display |
|---|---|---|
| Unit | n/a | 217 passed |
| Spotlight | all 28 tests then in the suite passed, across two runs | all eligible passed, split and unsplit, with one exception (1) |
| Application (hotkeys, hang, kill, quit, single instance, settings) | 9 passed | 9 passed, split |
| Rendering, off-screen | passed | passed, 5 animations |
| Rendering, on screen | passed, before the last optimisations (2) | all but one pass, split (2) |
| Settings window | not run | 12 passed |
| Packaged executable | not run | 1 passed, with no Python on PATH |

1. In one run, one activation took 350 ms. The other samples of that run took 2-19 ms, and
   it did not recur in 200 further activations (median 9.6 ms, 99th percentile 27 ms).
2. With the monitors off, OpenGL output does not reach the screen at all, not even a plain
   clear, while the back buffer holds the right colours.
   `test_animation_reaches_the_screen` therefore fails there. The packed scene buffer,
   five-tap upscale and backdrop caching were verified off-screen and by back buffer, and
   must be **re-verified on lit monitors**.

Never run on physical hardware: mixed DPI (all monitors are at 100%), unplugging cables
(simulated only, and that test needs three monitors, so it has not run yet), sleep and
resume, session lock (pausing is tested by command, not by locking), multiple GPUs, OLED
panels, real menus of real applications, exclusive fullscreen, a full working day.

## Performance

| Objective | Target | Measured |
|---|---|---|
| Idle CPU | near 0% | 0.00% (0.01% after leaving focus mode) |
| Active CPU | < 2% | 0.13-0.31% of the machine, 4-10% of one core |
| Active GPU | preferably < 5% | 3-8% as reported, at idle clocks (see below) |
| Frame rate | 30 | 29.9-30.1, no late frames |
| Memory | preferably < 150 MB | private 54 MB in tray, 68-78 MB active, 131 MB after cycling through every animation; working set up to 179 MB |
| Activation latency | < 150 ms | 3-16 ms on three monitors; see note 1 above |
| Emergency exit, key press to clear desktop | < 100 ms | 27 ms on three monitors |
| Spotlight lag at 1200 px/s | - | mean below 1 px, max 12 px (one step) |

Worst case, ambient 3440x1440 + 1920x1080, 30 FPS, 75% resolution, adaptive quality off,
5 s per animation, **before** the final GPU optimisations:

| State | CPU (machine) | CPU (one core) | GPU 3D | GPU ms/frame | FPS | Late frames | Private MB | Working set MB |
|---|---|---|---|---|---|---|---|---|
| Idle in tray | 0.00% | 0.0% | 0.0% | - | 0 | 0 | 54 | 94 |
| Deep Space | 0.28% | 8.8% | 7.2% | 5.52 | 30.0 | 0 | 68 | 111 |
| Ethereal Waves | 0.25% | 8.1% | 2.9% | 3.32 | 29.9 | 0 | 71 | 114 |
| Nebula | 0.26% | 8.4% | 8.0% | 4.75 | 29.9 | 0 | 72 | 115 |
| Liquid Darkness | 0.31% | 9.9% | 5.0% | 4.30 | 30.1 | 0 | 78 | 120 |
| Particle Field | 0.23% | 7.5% | 4.6% | 3.44 | 30.1 | 0 | 131 | 179 |
| Pure Black | 0.00% | 0.0% | 0.0% | - | 0 | 0 | 131 | 179 |
| Idle after exit | 0.01% | 0.3% | 0.0% | - | 0 | 0 | 131 | 179 |

After the first round of optimisations the same measurement gave Deep Space 5.3%, Nebula
7.0% and Liquid Darkness 6.0%. After the second round it could not be repeated on lit
monitors.

**Reading the GPU column.** The load is so light that the GPU stays at 225-960 MHz (P8/P5)
instead of 2610 MHz, and the same work takes proportionally longer. An empty shader already
reports 2.2%. At full clocks, rendering one 3440x1440 frame off-screen takes:

| Animation | First version | Final |
|---|---|---|
| Deep Space | 0.274 ms | 0.168 ms |
| Ethereal Waves | 0.163 ms | 0.137 ms |
| Nebula | 0.417 ms | 0.202 ms |
| Liquid Darkness | 0.235 ms | 0.173 ms |
| Particle Field | 0.175 ms | 0.160 ms |

At 30 frames per second that is about 0.6% of the GPU per such monitor. The preferred
figure of 5% as displayed by Windows is nevertheless not met by every animation in the
worst case. Lowering render resolution or frame rate, or choosing Waves, brings it down.

To repeat: `python scripts/benchmark.py --worst-case --seconds 10 --markdown results.md`.
Further measurements (PresentMon, `nvidia-smi dmon`, concurrent load, long runs) are
described in the manual checklist.
