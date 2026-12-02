# Architecture

## Overview

```
                GUI thread (Qt event loop)                      other threads
 ┌──────────────────────────────────────────────────┐
 │ app.py        wires everything, applies settings │
 │   ├─ ui/            tray, settings window         │
 │   ├─ core/          focus manager, pure decisions │      ┌─ hotkeys ────────────┐
 │   │                 (planner, state, transitions) │ <────│ RegisterHotKey loop, │
 │   ├─ overlays/      one stage per monitor         │      │ emergency watchdog   │
 │   └─ platform/windows/  everything Win32          │      └──────────────────────┘
 │        native windows, WinEvents, monitors        │      ┌─ render ─────────────┐
 │   ──────────────── command queue ────────────────────>   │ the only GL context, │
 │   <─────────────── Qt signals ───────────────────────    │ draws every target   │
 └──────────────────────────────────────────────────┘      └──────────────────────┘
```

`core/planner.py`, `core/state.py`, `core/transitions.py`, `core/hotkey_text.py`,
`geometry.py`, `config/` and `rendering/{registry,uniforms,quality,palettes}.py` import
neither Win32 nor OpenGL. That is where the rules live and where unit tests aim.

## Decisions

### Overlays are plain Win32 windows

Qt windows work in logical coordinates and rescale themselves on DPI changes, which is the
wrong behaviour for a window that must cover a monitor to the pixel. Native windows live in
physical pixels, the space `EnumDisplayMonitors` and DWM report, so mixed-DPI desktops need
no conversion. Qt is used for what it is good at: the event loop, tray and settings.

Overlay styles: `WS_POPUP` with `TOPMOST | TOOLWINDOW | NOACTIVATE | LAYERED`, plus
`TRANSPARENT` when clicks must pass through. `WM_MOUSEACTIVATE` answers
`MA_NOACTIVATEANDEAT`, so protected overlays swallow clicks without taking focus. The
documented `NonRudeHWND` property keeps the shell from mistaking an overlay for a
fullscreen application.

### Layered windows and OpenGL

The risk identified up front was that layered windows and GPU rendering do not mix. The
distinction that matters: *per-pixel* alpha (`UpdateLayeredWindow`) cannot be combined with
OpenGL, but *constant* alpha (`SetLayeredWindowAttributes`) can. Before anything was built,
a probe verified on this machine, by reading screen pixels, that

- an OpenGL window at alpha 0/64/128/255 over white composites exactly;
- `SetWindowRgn` cuts a pixel-exact hole into a layered window, and areas that become
  covered again repaint black;
- `LAYERED | TRANSPARENT` passes hit-testing through for both kinds of window.

Constant alpha is all that is needed: overlays only ever fade as a whole. It also stops
drivers from promoting a monitor-sized OpenGL window to exclusive presentation, which would
flash and break composition.

### The spotlight is a region, not a bitmap

A 3440x1440 per-pixel-alpha overlay would be a 20 MB bitmap re-uploaded at every mouse move
during a drag. A window region is a few numbers, is applied by the compositor, and excludes
the hole from hit-testing as well. Rounded Windows 11 corners use a rounded region with a
radius one unit smaller than the real one, so the cut never touches application pixels.

An alternative was considered: leave the overlay non-topmost and place it directly *below*
the focused window, which needs no hole at all. It was rejected because the taskbar and
other topmost windows would stay bright, and because Locked Focus must dim other windows
even when they are in front of the locked one.

### What belongs to the application

`GetForegroundWindow` is resolved through visible owners to the application window. Lit
together with it are windows that resolve to the same application (dialogs, palettes) and
ownerless popups of the same process (menus, drop-downs). For UWP apps the process behind
the frame counts too. Explorer needs the same UI thread, since the taskbar shares its
process. Thin layered windows are shadows or glows and stay dark.

Popups stacked *above* the dim layer get no opening: they are bright anyway, and a hole
would draw a hard box around their soft shadow. Only members underneath it need one.

The **active monitor** follows the focused dialog if there is one, not its owner. A modal
dialog on another monitor would otherwise be hidden behind an animation.

### Transitions never expose the desktop

Each monitor has a *stage*, bottom to top: two dim layers, then the ambient window. When a
monitor changes role, what is being revealed is put in place before what covers it starts
to fade. Values are interruptible: reversing starts from what is on screen.

When the spotlight moves within a monitor, the dim is split across both layers. Stacked
opacities multiply, so the split happens in log space (`split_dim`): the product, and hence
the background brightness, is constant throughout the cross-fade.

### Events first, timer as a safety net

Foreground and minimize events are hooked system-wide. Movement and popup events are hooked
only for the focused application's processes; system-wide, location changes fire for every
cursor movement. Callbacks only set flags and schedule one flush on the Qt loop. A 750 ms
reconciliation pass catches what events cannot report (elevated windows), checks that the
overlays still exist, and returns above always-on-top windows such as the taskbar. It gives
up after three attempts per window rather than fight another application.

### Rendering

One thread owns one OpenGL 3.3 context and draws all targets in turn, sharing programs and
a single clock, so monitors are synchronised by construction. The binding is a 60-line
table over ctypes. PyOpenGL or ModernGL would add a dependency without removing the need
for WGL code, and ctypes releases the GIL on every call, so a blocking driver cannot stall
window tracking.

Each frame: optional low-resolution *backdrop* pass (refreshed every few frames), *scene*
pass at reduced resolution into a packed float buffer in linear light, then a *final* pass
that upscales (Catmull-Rom), encodes sRGB and dithers. Without dithering these dark
gradients band visibly on 8-bit panels.

Frames are paced with a high-resolution waitable timer that an event can interrupt. With
nothing to draw (focus off, Pure Black, locked, asleep) the thread blocks on that event and
the clock stands still, so nothing jumps on resume.

`QualityGovernor` lowers resolution when GPU time or late frames stay high, and raises it
again only after a long calm period.

### Configuration

Typed dataclasses with per-field bounds. Pydantic would be a large dependency for
six sections. A bad value falls back on its own; a corrupt file is set aside as
`config.invalid.json`. Saves go to a temporary file, are flushed, and replace the old file
in one step.

## Failure behaviour

| Failure | Response |
|---|---|
| Overlay creation or update fails | remove all overlays, report |
| An overlay window disappears | detected within 750 ms; leave focus mode |
| Exception in tracking | leave focus mode, report |
| Unhandled exception anywhere in the GUI | remove overlays |
| Shader does not compile | that animation shows black, message in log and tray |
| OpenGL unavailable or lost | ambient windows are rebuilt as plain black; focus continues |
| GUI thread hangs | the emergency hotkey lives on its own thread: if the GUI does not confirm within one second, the process ends, and Windows destroys its overlays |
| Process is killed | Windows destroys the overlays |
| Toggle and emergency hotkeys are both unavailable | focus mode refuses to start |
| Monitors change | stages are rebuilt; the active monitor is chosen again if it is gone |
