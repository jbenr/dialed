# Deep Focus

An immersive, multi-monitor focus environment for Windows.

Press **Ctrl + Alt + F**. Over about a second, everything around the application you are
working in fades into darkness, and your other monitors become a slow, dark view into deep
space. Press it again and the desktop returns exactly as it was.

Deep Focus lives in the system tray. It never moves, resizes, minimizes or closes your
windows, never captures the screen, needs no administrator rights, and uses no CPU or GPU
while focus mode is off.

## Run it

**Packaged application**: build it once (below), then start `dist\DeepFocus\DeepFocus.exe`.

**From source**: Windows 10 1903 or later (developed on Windows 11), Python 3.12+ and a
graphics driver with OpenGL 3.3.

```powershell
cd deep-focus
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m deep_focus
```

The only runtime dependency is `PySide6-Essentials`. Starting it a second time opens the
settings of the instance that is already running.

| Option | Effect |
|---|---|
| `--settings` | open the settings window |
| `--startup` | stay in the tray regardless of settings (used at sign-in) |
| `--verbose` | debug logging |

## Shortcuts

| Shortcut | Action |
|---|---|
| Ctrl + Alt + F | Enter or leave focus mode |
| Ctrl + Alt + Escape | Emergency exit: every overlay disappears at once |
| Ctrl + Alt + Right / Left | Make the next / previous monitor active |
| Ctrl + Alt + A | Next animation |
| Ctrl + Alt + L | Dynamic / Locked focus |

All of them can be changed in Settings, which also reports conflicts with other software.
On keyboard layouts with AltGr, Ctrl + Alt combinations coincide with AltGr.

## What you can choose

**Environment**

- *Deep Focus*: dim around the application; other monitors show the animation.
- *Soft Focus*: dim everything else; other monitors stay faintly visible.
- *Ambient Only*: leave the active monitor untouched; animate the others.

**Tracking**: *Dynamic* follows the window you switch to, across monitors. *Locked* stays
with the window you started in, and leaves focus mode when it closes.

**Ambient monitor input**: *Protected* (clicks on an animation do nothing) or
*Pass-through* (clicks reach the windows behind it).

**Animations**: Deep Space, Ethereal Waves, Nebula, Liquid Darkness, Particle Field and
Pure Black, in six colour palettes, each monitor optionally with its own. Adding one is a
matter of dropping a file in a folder: see [docs/shader-development.md](docs/shader-development.md).

Settings are stored in `%LOCALAPPDATA%\DeepFocus\config.json`, next to the log.

## Cost

On the development workstation (RTX 4070 Ti SUPER, i9-14900KS), animating 3440x1440 plus
1920x1080 at the default 30 FPS: 0.2-0.3% CPU, 70-131 MB private memory, no late frames.
While idle: 0.0% CPU and GPU. Details and caveats are in [docs/testing.md](docs/testing.md).

## Known limitations

- Windows shows some surfaces above every application: Alt+Tab, Start, notifications, the
  volume display, UAC prompts and the lock screen. They are not dimmed.
- Exclusive-fullscreen games own their display; overlays do not appear over them.
- Windows running as administrator do not report their movements to ordinary applications.
  The spotlight still follows them, through a timer, with a slight delay.
- While dragging a window quickly, the opening can trail it by a frame.
- Drop shadows around the focused window fall on the dimmed area, so they are dimmed too.

## Development

```powershell
.\scripts\dev.ps1 setup -Python C:\path\to\python.exe   # once
.\scripts\dev.ps1 run                                   # run with debug logging
.\scripts\dev.ps1 check                                 # lint, format check, unit tests
.\scripts\dev.ps1 live                                  # tests on the real desktop
.\scripts\build.ps1                                     # dist\DeepFocus\DeepFocus.exe
```

- [docs/architecture.md](docs/architecture.md): how it works and why
- [docs/shader-development.md](docs/shader-development.md): writing animations
- [docs/testing.md](docs/testing.md): tests, measurements, results
- [tests/manual/checklist.md](tests/manual/checklist.md): what only a person can verify
- [DEVLOG.md](DEVLOG.md): decisions, status and outstanding work

## License

[MIT](LICENSE)
