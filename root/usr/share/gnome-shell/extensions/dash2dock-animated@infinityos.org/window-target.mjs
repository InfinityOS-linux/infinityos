// Mutter takes stage coordinates, in the same logical units as Clutter.
function iconRect(dock, item) {
  const renderer = item._renderer;
  let x, y, size;
  if (renderer?.visible && renderer._icon === item._icon && renderer._dockCenter) {
    // Match the optical center used by the running indicator, including zoom.
    const [left, top] = dock.renderArea.get_transformed_position();
    x = left + renderer._dockCenter[0];
    y = top + renderer._dockCenter[1];
    size = renderer._dockSize;
  } else {
    // A newly added item can be allocated before its renderer is ready.
    const [left, top] = item.get_transformed_position();
    const [width, height] = item.get_transformed_size();
    x = left + width / 2;
    y = top + height / 2;
    size = Math.min(width, height);
  }

  // Undo the slide on the perpendicular axis when the dock is off screen.
  // Keep the normal edge inset so the target coincides with the revealed icon.
  if (dock._hidden) {
    const edge = dock._edge_distance;
    switch (dock._position) {
      case 'bottom': y += -edge - dock.dash.translationY; break;
      case 'top': y += edge - dock.dash.translationY; break;
      case 'left': x += edge - dock.dash.translationX; break;
      case 'right': x += -edge - dock.dash.translationX; break;
    }
  }

  const monitor = dock._monitor;
  if (!monitor || ![x, y, size].every(Number.isFinite) || size < 1)
    return null;
  size = Math.round(Math.min(size, monitor.width, monitor.height));
  const origin = (center, start, extent) =>
    Math.max(start, Math.min(Math.round(center - size / 2), start + extent - size));
  return {
    x: origin(x, monitor.x, monitor.width),
    y: origin(y, monitor.y, monitor.height),
    width: size, height: size,
  };
}

export function windowTarget(docks, window, app) {
  const monitor = window.get_monitor();
  // Prefer the local dock, but support a single dock on a different monitor.
  for (const local of [true, false]) {
    for (const dock of docks) {
      if ((dock._monitorIndex === monitor) !== local || !dock.dash)
        continue;
      // The animation cache is discarded at rest. The dash children remain.
      for (const item of dock.dash._box.get_children()) {
        const button = item._appwell ?? item.child;
        if (!item.visible || !button?.visible || !button.app || item === dock._dragged)
          continue;
        if (button.app !== app && !button.app.get_windows?.()?.includes(window))
          continue;
        const rect = iconRect(dock, item);
        if (rect)
          return rect;
      }
    }
  }
  return null;
}
