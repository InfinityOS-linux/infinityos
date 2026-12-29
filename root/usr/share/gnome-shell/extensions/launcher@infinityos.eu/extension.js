// SPDX-License-Identifier: GPL-3.0-or-later
import {PadPointer} from './pointer.js';
import {isLauncher, SteamFallback} from './fallback.js';
import Gio from 'gi://Gio';
import {ConnectionNotice} from './hints.js';
import GLib from 'gi://GLib';
import Shell from 'gi://Shell';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const iface = `<node><interface name="org.infinity.Launcher">
    <method name="Control">
        <arg type="s" direction="in" name="action"/>
        <arg type="s" direction="in" name="steamApp"/>
        <arg type="s" direction="out" name="result"/>
    </method>
</interface></node>`;

// Only the launcher may request a switch. Follow the gdbus client and
// optional shell wrapper to their actual parent, never a caller-supplied PID.
function launcherFor(pid, windows) {
    for (let depth = 0; depth < 2; depth++) {
        const status = new TextDecoder().decode(GLib.file_get_contents(`/proc/${pid}/status`)[1]);
        pid = Number(/^PPid:\s+(\d+)$/m.exec(status)?.[1]);
        if (!pid || pid === 1) break;
        const win = windows.find(w => w.get_pid() === pid && isLauncher(w));
        if (win) return win;
    }
    return null;
}

export default class LauncherControls extends Extension {
    enable() {
        this._bus = Gio.DBusExportedObject.wrapJSObject(iface, this);
        this._bus.export(Gio.DBus.session, '/org/infinity/Launcher');
        this._fallback = new SteamFallback(this.path, new PadPointer(), new ConnectionNotice());
    }

    disable() {
        this._fallback?.destroy();
        this._fallback = null;
        this._endLaunch();
        this._bus?.unexport();
        this._bus = this._launcher = this._target = null;
    }

    ControlAsync([action, app], invocation) {
        const reply = result => invocation.return_value(new GLib.Variant('(s)', [result]));
        if (!['launch', 'show', 'resume', 'toggle', 'finish'].includes(action) || !/^\d{0,10}$/.test(app))
            return reply('invalid');
        Gio.DBus.session.call('org.freedesktop.DBus', '/org/freedesktop/DBus',
            'org.freedesktop.DBus', 'GetConnectionUnixProcessID',
            new GLib.Variant('(s)', [invocation.get_sender()]), null,
            Gio.DBusCallFlags.NONE, 1000, null, (bus, result) => {
                try {
                    const [pid] = bus.call_finish(result).deepUnpack();
                    if (!this._bus || Main.sessionMode.isLocked || Main.sessionMode.isGreeter)
                        return reply('blocked');
                    const windows = global.get_window_actors().map(a => a.meta_window).filter(Boolean);
                    const launcher = launcherFor(pid, windows);
                    if (!launcher) return reply('unavailable');
                    return reply(this._control(action, app, launcher, windows));
                } catch (error) {
                    console.warn(`Infinity Launcher: ${error.message}`);
                    return reply('unavailable');
                }
            });
    }

    _endLaunch() {
        if (this._watch) global.display.disconnect(this._watch);
        if (this._deadline) GLib.Source.remove(this._deadline);
        this._watch = this._deadline = 0;
    }

    _launch(launcher) {
        this._target = null;
        // A running client may still raise its library despite -silent. Give
        // back focus once, but leave sign-in, cloud conflicts and games alone.
        const check = () => {
            const win = global.display.focus_window;
            if (!win || win === launcher) return;
            this._endLaunch();
            if (/^(steam|steamwebhelper)$/i.test(win.get_wm_class() ?? '') &&
                win.get_title() === 'Steam' && !win.get_transient_for() &&
                launcher.get_compositor_private() && Main.actionMode === Shell.ActionMode.NORMAL &&
                !Main.sessionMode.isLocked && !Main.overview.visible)
                Main.activateWindow(launcher);
        };
        this._watch = global.display.connect('notify::focus-window', check);
        this._deadline = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 8000, () => {
            this._deadline = 0;
            this._endLaunch();
            return GLib.SOURCE_REMOVE;
        });
        check();
    }

    _control(action, app, launcher, windows) {
        this._endLaunch();
        // Use the very same GameHub instance as Ctrl+Shift+G, so closing
        // with Escape or the keyboard can never desynchronise the toggle.
        const hub = Main.extensionManager.lookup('wack-shell@rinzler69-wastaken.github.com')
            ?.stateObj?._gameOverlay;
        if (!hub?._panel && (Main.actionMode !== Shell.ActionMode.NORMAL || Main.overview.visible))
            return 'blocked';
        const current = global.display.focus_window;
        const game = app && windows.find(w => w.get_wm_class()?.toLowerCase() === 'steam_app_' + app);
        if (this._launcher !== launcher || !windows.includes(this._target))
            this._target = null;
        this._launcher = launcher;
        if (action === 'launch') {
            this._launch(launcher);
            return 'ok';
        }
        if (action === 'finish') {
            const previous = this._target;
            this._target = null;
            // Do not drag someone back from another app after they alt-tabbed.
            if (current && current !== launcher && current !== previous && current !== game &&
                !/^(steam|steamwebhelper)$/i.test(current.get_wm_class() ?? ''))
                return 'blocked';
            if (hub?._panel) hub.close();
            Main.activateWindow(launcher);
            return 'ok';
        }
        if (current && current !== launcher && !current.is_skip_taskbar())
            this._target = current;
        if (action === 'show') {
            if (hub?._panel) hub.close();
            Main.activateWindow(launcher);
            return 'ok';
        }
        if (action === 'toggle' && !hub) return 'unavailable';
        const target = game || this._target;
        const closing = Boolean(hub?._panel);
        if (closing) hub.close();
        if (target) Main.activateWindow(target);
        if (action === 'toggle' && !closing) {
            hub.toggle();
            return hub._panel ? 'ok' : 'unavailable';
        }
        return target || closing ? 'ok' : 'unavailable';
    }
}
