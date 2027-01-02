// SPDX-License-Identifier: GPL-3.0-or-later
import Gio from 'gi://Gio';
import GioUnix from 'gi://GioUnix';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const tr = text => GLib.dgettext('infinityos-shell', text);

export function isLauncher(win) {
    return /^Infinity Launcher( \(DEBUG\))?$/.test(win?.get_title() ?? '');
}

function isSteamLibrary(win) {
    return /^(steam|steamwebhelper)$/i.test(win?.get_wm_class() ?? '') &&
        /^(Steam|Steam Big Picture( Mode)?)$/i.test(win.get_title() ?? '') &&
        win.get_window_type() === Meta.WindowType.NORMAL && !win.get_transient_for();
}

function launcherApp() {
    // Older InfinityApps packages also ship Launcher aliases for the setup tool.
    for (const id of ['eu.infinityos.InfinityLauncher.desktop',
        'eu.infinityos.InfinityLauncher.Debug.desktop', 'org.infinityos.Launcher.desktop',
        'infinity-launcher.desktop']) {
        const app = GioUnix.DesktopAppInfo.new(id);
        if (app && GLib.path_get_basename(app.get_executable() ?? '') !== 'infinity-setup')
            return app;
    }
    return null;
}

function launcherWindow() {
    return global.get_window_actors().map(actor => actor.meta_window).find(isLauncher);
}

function available(launcher) {
    return Main.sessionMode.currentMode === 'user' && !Main.sessionMode.isLocked &&
        !Main.sessionMode.isGreeter && !GLib.getenv('INFINITYOS_TV_EXIT_REQUEST') &&
        (launcher || launcherApp() !== null);
}

export class SteamFallback {
    constructor(path, pointer = null, notice = null) {
        this._notice = notice;
        this._pointer = pointer;
        this._lifetime = {};
        this._path = path;
        this._next = 0;
        this._retryAt = 0;
        this._guardUntil = 0;
        Main.sessionMode.connectObject('updated', () => this.sync(), this);
        global.display.connectObject('notify::focus-window', () => this.sync(), this);
        Main.overview?.connectObject?.('showing', () => this.sync(), 'shown', () => this.sync(),
            'hidden', () => this.sync(), this);
        global.display?.connectObject('in-fullscreen-changed', () => this.sync(), this);
        global.window_manager?.connectObject('map', (_, actor) => this.sync(actor.meta_window),
            'unminimize', (_, actor) => this.sync(actor.meta_window),
            'destroy', () => this.sync(), this);
        // Catch client installation, delayed window titles and a minimized
        // launcher exiting without changing the focused window.
        this._timer = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 15, () => {
            this.sync();
            return GLib.SOURCE_CONTINUE;
        });
        this.sync();
    }

    _stopStarting() {
        if (this._starting) GLib.Source.remove(this._starting);
        this._starting = 0;
    }

    _showStarting(app) {
        this._stopStarting();
        const icon = app.get_icon() ?? new Gio.ThemedIcon({name: 'applications-games-symbolic'});
        const show = () => Main.osdWindowManager.showOne(global.display.get_current_monitor(),
            icon, tr('Infinity Launcher is starting…'), null, null);
        show();
        // Keep one GNOME OSD visible through a slow debug build. A window
        // map normally ends the wait. Also check for a delayed title.
        this._starting = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 1100, () => {
            if (GLib.get_monotonic_time() >= this._next || launcherWindow() ||
                Main.sessionMode.isLocked || Main.sessionMode.isGreeter) {
                this._starting = 0;
                this.sync();
                return GLib.SOURCE_REMOVE;
            }
            show();
            return GLib.SOURCE_CONTINUE;
        });
    }

    _backgroundSteam(win, launcher) {
        if (this._guardUntil <= GLib.get_monotonic_time() ||
            Main.actionMode !== Shell.ActionMode.NORMAL || Main.sessionMode.isLocked ||
            Main.overview.visible || !isSteamLibrary(win))
            return;
        // Steam Input also sees the physical button. Cover both the initial
        // raise and a second one on release, even before Godot maps a window.
        const focused = win === global.display.focus_window;
        if (!win.minimized && win.can_minimize()) win.minimize();
        // An unminimize request can apply focus after the window was
        // minimized again. Restore input even when it is already hidden.
        if (focused && launcher) Main.activateWindow(launcher);
    }

    sync(shown = null) {
        const pointer = this._pointer;
        const launcher = launcherWindow();
        if (this._launcher !== launcher) {
            this._launcher?.disconnectObject?.(this._lifetime);
            this._launcher = launcher;
            launcher?.connectObject?.('unmanaged', () => {
                if (this._launcher !== launcher) return;
                // The old window actor may outlive its Meta.Window during
                // the close animation. Do not let it reopen a guide.
                this._closing = launcher;
                this.sync();
            }, this._lifetime);
            this._next = 0;
            this._guardUntil = launcher ?
                Math.min(this._guardUntil, GLib.get_monotonic_time() + 1500000) : 0;
        }
        const running = Boolean(launcher && launcher !== this._closing);
        const locked = Main.sessionMode.isLocked || Main.sessionMode.isGreeter;
        if (running || locked) this._stopStarting();
        if (locked)
            this._notice?.destroy();
        if (locked || (launcher && !running)) this._guardUntil = 0;
        this._backgroundSteam(shown ?? global.display.focus_window, running ? launcher : null);
        const changed = pointer?.sync(running);
        if (changed) {
            this._tracked?.disconnectObject(this);
            this._tracked = pointer.window;
            this._tracked?.connectObject('notify::title', () => this.sync(),
                'notify::wm-class', () => this.sync(), 'notify::fullscreen', () => this.sync(), this);
        }
        // Steam Input can consume Guide while a game or the launcher has
        // focus. Keep listening across focus changes, including fullscreen.
        if (locked || Main.sessionMode.currentMode !== 'user' || GLib.getenv('INFINITYOS_TV_EXIT_REQUEST') ||
            (!pointer && !available(running))) {
            this._stop();
            this._next = 0;
            return;
        }
        try {
            if (this._child) {
                if (changed)
                    this._configure();
                return;
            }
            if (GLib.get_monotonic_time() < this._retryAt) return;
            const flags = Gio.SubprocessFlags.STDIN_PIPE | Gio.SubprocessFlags.STDOUT_PIPE;
            const local = this._path + '/guide.py';
            const worker = GLib.file_test(local, GLib.FileTest.IS_REGULAR)
                ? local : '/usr/share/gnome-shell/extensions/launcher@infinityos.eu/guide.py';
            const child = Gio.Subprocess.new(['/usr/bin/python3', '-I', worker], flags);
            this._child = child;
            this._configure();
            const input = new Gio.DataInputStream({base_stream: child.get_stdout_pipe()});
            const read = () => input.read_line_async(0, null, (stream, result) => {
                if (child !== this._child) return;
                let line;
                try { [line] = stream.read_line_finish_utf8(result); }
                catch { /* The worker may have gone away during logout. */ }
                if (!line) {
                    this._stop();
                    this._retrySoon();
                    return;
                }
                read();
                if (line === 'hold') this._hold();
                else if (line.startsWith('connected ')) this._connected(line.slice(10));
                else this._pointer?.handle(line);
            });
            read();
        } catch (error) {
            this._stop();
            this._retrySoon();
            console.warn('Infinity GameHelper: ' + error.message);
        }
    }

    _retrySoon() {
        if (this._retry) return;
        this._retryAt = GLib.get_monotonic_time() + 2000000;
        this._retry = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 2, () => {
            this._retry = this._retryAt = 0;
            this.sync();
            return GLib.SOURCE_REMOVE;
        });
    }

    _configure() {
        if (!this._pointer) return;
        const {epoch, mode, wantsHints} = this._pointer;
        const message = new TextEncoder().encode(epoch + ' ' + mode + (this._launcher && this._launcher !== this._closing ? ' running' : '') + (wantsHints ? ' hints' : '') + '\n');
        // One small atomic pipe write. Never stall GNOME on a busy reader.
        this._child.get_stdin_pipe().write_nonblocking(message, null);
    }

    _connected(model) {
        // The short connection card belongs to the whole desktop session.
        // Only the larger pointer tutorial depends on a launcher window.
        if (Main.sessionMode.currentMode !== 'user' || Main.sessionMode.isLocked ||
            Main.sessionMode.isGreeter || GLib.getenv('INFINITYOS_TV_EXIT_REQUEST'))
            return;
        this._notice?.show(model);
    }

    _hold() {
        // Recheck ownership at dispatch, even if a report was already queued.
        const launcher = launcherWindow();
        if (!available(launcher)) return;
        const overview = Main.overview.visible && Main.actionMode === Shell.ActionMode.OVERVIEW;
        if (!overview && (Main.actionMode !== Shell.ActionMode.NORMAL || Main.overview.visible))
            return;
        const now = GLib.get_monotonic_time();
        if (now < this._next) return;
        this._next = now + 2500000;
        try {
            if (overview) Main.overview.hide();
            if (launcher && launcher === this._closing) return;
            this._guardUntil = now + 2500000;
            this._backgroundSteam(global.display.focus_window, null);
            if (launcher) {
                if (global.display.focus_window !== launcher)
                    Main.activateWindow(launcher);
                return;
            }
            const app = launcherApp();
            if (!app || !app.launch([], global.create_app_launch_context(0, -1))) {
                this._guardUntil = this._next = 0;
                return;
            }
            this._next = now + 15000000;
            this._guardUntil = this._next;
            this._notice?.destroy();
            this._showStarting(app);
        } catch (error) {
            this._guardUntil = this._next = 0;
            this._stopStarting();
            console.warn('Infinity GameHelper: ' + error.message);
        }
    }

    _stop() {
        this._notice?.destroy();
        const child = this._child;
        this._child = null;
        this._pointer?.reset();
        if (child) {
            try { child.get_stdin_pipe().close(null); }
            catch { child.force_exit(); }
        }
    }

    destroy() {
        if (this._retry) GLib.Source.remove(this._retry);
        this._stopStarting();
        this._tracked?.disconnectObject(this);
        this._launcher?.disconnectObject?.(this._lifetime);
        this._launcher = this._closing = null;
        global.window_manager?.disconnectObject(this);
        Main.overview?.disconnectObject?.(this);
        Main.sessionMode.disconnectObject(this);
        global.display.disconnectObject(this);
        GLib.Source.remove(this._timer);
        this._stop();
    }
}
