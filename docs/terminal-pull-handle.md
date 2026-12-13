# InfinityTerminal pull handle

The GNOME panel has a 180 × 18 logical-pixel handle below its clock, centered
on the primary monitor. The live panel blur ends at the panel edge.
Cairo paints the grip, panel tint and dimming inside one curved outline.
The grip has no separate rectangular blur surface.
The handle reserves no extra desktop work area.

Click or press Enter or Space to toggle InfinityTerminal. Pull down to preview
the drawer height and release to save it. Escape cancels the preview and keeps
the saved height. Releasing with 60 pixels or less of terminal space closes
the drawer. Super+T, three-finger swipes and lower-edge resize remain available.

The handle shrinks to half size when the terminal is open or a window reaches
the panel. Fullscreen, the GNOME overview and the lock screen hide the handle.
While it is visible, the primary monitor's Snap Assist chooser stays hidden
until a dragged window approaches the drop zone below the clock.

InfinityTerminal's own tab overview stays inside the drawer. The overview
background is transparent so Shell can show the same blur as the terminal.
The controls and tab previews retain their normal colors.

## Validation

Run the pull-handle, edge-resize, first-frame, gestures, resize and window-lifecycle
Node tests. Before release, run GNOME 51 shell smoke tests and visually check:

- Centering at 100% and 200% scale, including a secondary monitor.
- Click, slow drag, rapid drag/release, Escape, and cold terminal launch.
- Fullscreen enter/exit, overview, lock/unlock and extension disable during drag.
- Existing keyboard toggle, hardware strip, lower-edge resize and focus handling.
- Dragging windows away from the handle and into the Snap Assist drop zone.
- Opening tab overview in both light and dark themes.
- Splitting left and right with a partially typed command, then closing panes.
  Check for a single active prompt per pane and intact command text. The PTY
  regression test in `tests/test_terminal_prompt.py` checks the OSC 133 prompt
  markers emitted by the patched Ghostty Zsh integration and Powerlevel10k.

Build `infinity-terminal` and `infinityos-shell-extensions` together from the
same source revision. The first package supplies the handle and Ghostty shell
integration. The second supplies the panel blur and Snap Assist changes.

The handle reconnects when Blur My Shell initializes late or replaces its panel
background. Visibility and brightness changes update the translucent fill.
The native Shell smoke test samples pixels inside both corners of the handle
allocation, outside the curve, in normal and compact mode. Check those corners
while hovering and while the clock updates.
After installing updated GNOME extensions on Wayland, log out and back in so
the session loads the new JavaScript for both the panel and terminal together.

The handle remains usable while compact. Its panel outline remains visible.
Light and dark styles follow the system preference and panel theme. The hamburger
is raised three logical pixels inside the unchanged curve. The adaptive dock
gets a matching top hairline; custom dock borders keep their chosen colors.

Window movement, resizing, minimization and workspace changes update the compact
state. Reduced motion switches size without animation. Dock overlap detection
also runs in live sessions, while retaining pointer access and installer rules.

