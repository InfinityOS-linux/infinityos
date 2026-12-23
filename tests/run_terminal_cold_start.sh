#!/usr/bin/env bash
# Run on Fedora with GNOME Shell. Pass the usr directory of an extracted
# infinity-terminal RPM. Never send test commands to the user's terminal.
set -euo pipefail
export terminal_usr
terminal_usr=$(realpath "${1:?Pass the extracted terminal usr directory}")
test -x "$terminal_usr/libexec/infinityos/ghostty"
sandbox=$(mktemp -d)
trap 'rm -rf -- "$sandbox"' EXIT
export HOME=$sandbox XDG_RUNTIME_DIR="$sandbox/run" XDG_DATA_HOME="$sandbox/data"
export XDG_CONFIG_HOME="$sandbox/config" XDG_CACHE_HOME="$sandbox/cache"
export XDG_STATE_HOME="$sandbox/state" GHOSTTY_RESOURCES_DIR="$terminal_usr/share/ghostty"
export GTK_A11Y=none LIBGL_ALWAYS_SOFTWARE=1 SHELL=/usr/bin/zsh
unset DISPLAY WAYLAND_DISPLAY DBUS_SESSION_BUS_ADDRESS GSETTINGS_BACKEND
mkdir -m 700 "$XDG_RUNTIME_DIR"
extension=gnome-shell/extensions/ghostty@infinityos.org
export XDG_DATA_DIRS="$sandbox/system:/usr/local/share:/usr/share"
export GSETTINGS_SCHEMA_DIR="$sandbox/system/$extension/schemas"
mkdir -p "$sandbox/system/gnome-shell/extensions" "$sandbox/bin"
cp -r "$terminal_usr/share/$extension" "$sandbox/system/$extension"
ln -s "$terminal_usr/share/applications" "$sandbox/system/applications"
glib-compile-schemas --strict "$GSETTINGS_SCHEMA_DIR"
sed "s|/usr/share/infinityos/ghostty|$terminal_usr/share/infinityos/ghostty|g" \
    "$terminal_usr/share/infinityos/ghostty/config" > "$sandbox/terminal.conf"
# The Shell extension normally asks the user service manager for a cold
# start. Launch only the extracted renderer, on the private bus and display.
cat > "$sandbox/bin/systemctl" <<'STUB'
#!/usr/bin/env bash
[[ "$*" == "--user start ghostty.service" ]] || exit 1
export WAYLAND_DISPLAY=wayland-0 GDK_BACKEND=wayland
"$terminal_usr/libexec/infinityos/ghostty" --config-default-files=false \
    --config-file="$HOME/terminal.conf" </dev/null >>"$HOME/renderer.log" 2>&1 &
echo $! >> "$HOME/renderer-pids"
STUB
chmod +x "$sandbox/bin/systemctl"
export PATH="$sandbox/bin:$PATH"
dbus-run-session -- bash -eu <<'SESSION'
gsettings set org.gnome.shell allow-extension-installation false
gsettings set org.gnome.shell disable-user-extensions false
gsettings set org.gnome.shell enabled-extensions '["ghostty@infinityos.org"]'
gnome-shell --headless --no-x11 --virtual-monitor 1280x800 >"$HOME/shell.log" 2>&1 &
shell_pid=$!
trap 'kill "$shell_pid" 2>/dev/null || true' EXIT
export WAYLAND_DISPLAY=wayland-0 GDK_BACKEND=wayland
for attempt in {1..100}; do
    if [[ -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY" ]]; then break; fi
    sleep 0.1
done
test -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY"
for attempt in {1..50}; do
    if gnome-extensions list --active 2>/dev/null | grep -Fxq ghostty@infinityos.org; then break; fi
    sleep 0.1
done
gnome-extensions list --active | grep -Fxq ghostty@infinityos.org
sleep 1
# Race a fast command against the first frame, then verify the same process
# still accepts new tabs after the original command exits.
python3 -I - <<'PY'
from pathlib import Path
import os
import runpy
import time

home = Path.home()
helper = runpy.run_path(os.environ['terminal_usr'] + '/libexec/infinityos/terminal-tab')
open_tab = helper['open_tab']
open_tab.__globals__['SCHEMAS'] = os.environ['GSETTINGS_SCHEMA_DIR']
for name in ('first', 'second'):
    marker = home / name
    open_tab(['-e', '/usr/bin/touch', str(marker)])
    for _ in range(100):
        if marker.exists():
            break
        time.sleep(0.05)
    else:
        raise SystemExit(f'{name} command did not run')
    time.sleep(1)
PY
test "$(wc -l < "$HOME/renderer-pids")" -eq 1
kill -0 "$(cat "$HOME/renderer-pids")"
echo 'InfinityTerminal cold start passed'
SESSION
