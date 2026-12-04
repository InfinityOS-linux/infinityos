const INTERNAL_APPS = new Set([
  'org.infinityos.updater', 'org.infinityos.steamboot', 'com.rastersoft.ding',
  'ding.js', 'infinity-updater', 'infinity-security-monitor', 'mutter-x11-frames', 'prlcc',
]);
const SESSION_HELPER = /^(?:gsd-[\w-]+|ibus-(?:daemon|extension-gtk3|x11|portal|engine-[\w-]+))$/i;
const SCRIPT_WINDOW = /^(?:sh|bash|dash|zsh|fish|ksh|gjs(?:-console)?|(?:org\.gnome\.)?zenity|yad|infinityos-[\w-]+|[^/]+\.sh)$/i;
const RUNTIME = /^(?:python(?:w|\d+(?:\.\d+)*)?|node(?:js)?|gjs(?:-console)?)$/i;
const SCRIPT_FILE = /\.(?:pyw?|m?js|sh)$/i;
const RUNTIME_COMMAND = /^(?:\S*\/)?(?:gjs|python[\d.]*|node)\s+(?:-|\S+\.(?:py|m?js)\b)/i;
const TASK_WINDOW_TYPES = new Set([0, 3, 4]); // Meta.WindowType.NORMAL, DIALOG, MODAL_DIALOG

function identities(window) {
  return [window.get_gtk_application_id?.(), window.get_wm_class?.(), window.get_wm_class_instance?.()];
}

function basename(id) {
  return id?.split('/').at(-1).replace(/\.desktop$/i, '') ?? '';
}

function isInternal(id) {
  const name = basename(id).toLowerCase();
  return INTERNAL_APPS.has(name) || SESSION_HELPER.test(name);
}

function isScript(id) {
  return SCRIPT_WINDOW.test(basename(id));
}

function isWindowBacked(app) {
  return Boolean(app?.is_window_backed?.() || app?.get_id?.()?.startsWith('window:'));
}

function isHelperApp(app) {
  const id = app?.get_id?.();
  const info = app?.get_app_info?.();
  const name = app?.get_name?.();
  return isInternal(id) || isScript(id) ||
    (info?.get_nodisplay?.() && !info.get_icon?.()) ||
    ((!id?.endsWith('.desktop') || isWindowBacked(app)) && (isScript(name) || RUNTIME_COMMAND.test(name)));
}

function isInternalWindow(window) {
  for (let owner = window; owner; owner = owner.get_transient_for?.()) {
    if (identities(owner).some(isInternal)) return true;
  }
  return false;
}

function isDockWindow(window, windowBacked) {
  if (window.skip_taskbar || window.is_override_redirect?.() || window.get_transient_for?.())
    return false;
  const type = window.get_window_type?.();
  if (type !== undefined && !TASK_WINDOW_TYPES.has(type))
    return false;
  const ids = identities(window).filter(Boolean);
  if (ids.some(isInternal) || ids.some(isScript)) return false;
  if (!windowBacked) return true;
  if (isPlaceholderSize(window) || ids.some(id => RUNTIME_COMMAND.test(id))) return false;

  // A mapped Wayland surface can acquire its title and app identity later.
  // Keep unregistered GUI apps as soon as they supply a useful identity or title.
  if (ids.some(id => !RUNTIME.test(basename(id)) && !SCRIPT_FILE.test(id) && basename(id).toLowerCase() !== 'run')) return true;
  return hasTaskTitle(window.get_title?.());
}

export function isPlaceholderSize(window) {
  const frame = window.get_frame_rect?.();
  return Boolean(frame && frame.width <= 1 && frame.height <= 1);
}

export function hasTaskTitle(value) {
  const title = value?.trim();
  return Boolean(title && !isInternal(title) && !isScript(title) &&
    !RUNTIME.test(basename(title)) && !SCRIPT_FILE.test(title) &&
    !/^(?:run|Desktop Icons \d+)$/i.test(title) &&
    !RUNTIME_COMMAND.test(title));
}

export function dockWindows(app) {
  const windowBacked = isWindowBacked(app);
  if (isHelperApp(app)) return [];
  return (app?.get_windows?.() ?? []).filter(window => isDockWindow(window, windowBacked));
}

export function excludeFromDock(app, favorite = false) {
  if (!app) return false;
  if (isHelperApp(app)) return true;
  const windowBacked = isWindowBacked(app);

  const windows = app.get_windows?.() ?? [];
  // Keep registered favorites and their launch animation when they are closed.
  // A window-backed entry is only useful when it has a real task window.
  if (!windows.length) return Boolean(windowBacked);
  if (favorite) return windows.every(isInternalWindow);
  return !windows.some(window => isDockWindow(window, windowBacked));
}
