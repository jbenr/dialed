# Manual test checklist

For what automation cannot establish. Record date, Windows build, GPU, monitor layout and
the result of each item. Leave an item blank rather than guess.

Items marked **(auto)** also have an automated live test; here they are about how it looks
and feels.

## Before you start

- `.\scripts\dev.ps1 run`, or the packaged executable
- Note Ctrl + Alt + Escape (emergency exit)
- Set transition duration to 800 ms, everything else to defaults

## Monitors

- [ ] Single monitor: dims around the application, no animation **(auto)**
- [ ] Two monitors **(auto)**
- [ ] Three monitors **(auto)**
- [ ] **Mixed DPI**: set one monitor to 125% and another to 150%. On each: opening has no
      dark or bright seam; overlays cover the monitor exactly; rounded corners match;
      settings open centred on the active monitor and are sharp
- [ ] Drag a window between monitors with different scaling, slowly and fast
- [ ] Portrait monitor as the active one, then as an ambient one
- [ ] Monitor above or below another (stacked)
- [ ] Non-primary monitor active; primary (with taskbar) ambient
- [ ] **Unplug** an ambient monitor during focus mode; plug it back in
- [ ] **Unplug** the active monitor during focus mode; plug it back in
- [ ] Change resolution, then orientation, during focus mode
- [ ] Turn a monitor off and on with its power button
- [ ] Two different GPUs (for example integrated and dedicated), if available

## Applications

- [ ] Maximized application: no bright line along any edge **(auto)**
- [ ] Move and resize by mouse: opening follows closely **(auto)**
- [ ] Windows Snap: Win+Left, Win+Right, quarter layouts, the Snap flyout
- [ ] Alt+Tab, Win+Tab, taskbar clicks **(auto: events)**
- [ ] Context menus in: Explorer, a browser, an Office application, VS Code, a UWP app
- [ ] Drop-downs, tooltips, autocomplete lists in the same applications
- [ ] File open dialog, message box, print dialog
- [ ] Dialog moved to another monitor **(auto)**
- [ ] Browser: new tab, second window, picture-in-picture, fullscreen video
- [ ] Application running as administrator (Task Manager): opening follows, with a delay
- [ ] UAC prompt appears and works; focus mode is intact afterwards
- [ ] Borderless and exclusive fullscreen game
- [ ] Virtual desktop switch (Ctrl+Win+Right) and back
- [ ] Typing, IME, drag and drop inside the focused application

## Focus mode

- [ ] Entering and leaving looks smooth, with no flash, at 60 Hz and higher
- [ ] Switching monitors with Ctrl+Alt+Right/Left looks smooth **(auto: no exposure)**
- [ ] Switching windows on one monitor cross-fades without brightness pulsing **(auto)**
- [ ] Many rapid toggles **(auto)**
- [ ] Emergency exit during and after transitions **(auto)**
- [ ] Start menu and notifications during focus mode
- [ ] Clicking the dimmed taskbar works; it dims again afterwards
- [ ] Protected: clicking, dragging and scrolling on an ambient monitor does nothing
- [ ] Pass-through: clicking an ambient monitor makes it active
- [ ] Locked focus: other windows stay dim even when in front **(auto: tracking)**
- [ ] Settings open, usable and on top during focus mode **(auto)**
- [ ] Tray icon readable on light and dark taskbars; menu appears above overlays

## Animations (an hour each, peripherally)

- [ ] Deep Space: calm; no visible repetition, banding or shimmer
- [ ] Ethereal Waves, Nebula, Liquid Darkness, Particle Field
- [ ] Continuous: shapes line up across monitor edges **(auto)**
- [ ] Ctrl+Alt+A cross-fades between animations
- [ ] OLED and IPS panels: nothing too bright in a dark room

## System

- [ ] Win+L and back during focus mode (rendering pauses, overlays are correct after)
- [ ] Sleep and resume during focus mode
- [ ] Hibernate and resume
- [ ] Sign out during focus mode: no "application is preventing sign-out"
- [ ] Kill the process in Task Manager during focus mode **(auto)**
- [ ] Unplug a laptop: 15 FPS, and back
- [ ] Update or restart the graphics driver (Win+Ctrl+Shift+B) during focus mode
- [ ] Launch at startup: sign out and in; tray only, no window
- [ ] Run a full working day

## Performance

1. `python scripts/benchmark.py --worst-case --seconds 10 --markdown results.md`.
   Do not touch the machine meanwhile.
2. Task Manager, Details, add the *GPU* column: compare with focus mode off, with
   Deep Space, and with Pure Black. Note the GPU clock (`nvidia-smi -q -d CLOCK`); at idle
   clocks percentages are several times higher for the same work.
3. `nvidia-smi dmon -s pucm` during focus mode: power, clocks and memory.
4. Frame pacing: PresentMon (`PresentMon.exe -process_name DeepFocus.exe`), 60 s; look at
   the 99th percentile of the frame interval.
5. Concurrent load: run a GPU compute job. Compare its throughput with focus mode off and
   on, and check the log for "Render quality is now" messages.
6. Leave it active for eight hours: private memory, handles and GDI objects must not grow.
