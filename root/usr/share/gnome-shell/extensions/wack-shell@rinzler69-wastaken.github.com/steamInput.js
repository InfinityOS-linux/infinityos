// SPDX-License-Identifier: GPL-3.0-or-later
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

function read(pid, file) {
    return new TextDecoder().decode(GLib.file_get_contents(`/proc/${pid}/${file}`)[1]);
}

// Steam's X11 focus tracking misses the native Wayland Gamescope window.
// Only claim launches verified by Infinity's own Proton HDR hook. Gamescope
// has CAP_SYS_NICE, so its environ and exe links can be inaccessible.
export function gameId(win) {
    if (!win || win.get_client_type() !== Meta.WindowClientType.WAYLAND)
        return '0';
    const pid = win.get_pid();
    try {
        if (pid <= 1 || !/^gamescope(-wl)?$/.test(read(pid, 'comm').trim()))
            return '0';
        const parent = /^PPid:\s+(\d+)$/m.exec(read(pid, 'status'))?.[1];
        if (!parent)
            return '0';
        const [, , hook, command] = read(parent, 'cmdline').split('\0');
        if (hook !== '/usr/libexec/infinityos-steam-hdr' || !command)
            return '0';
        const args = read(pid, 'cmdline').split('\0');
        if (args[0] !== '/usr/bin/gamescope' || !args.includes('--hdr-enabled') ||
            args.at(-2) !== command)
            return '0';
        const [, argv] = GLib.shell_parse_argv(command);
        const id = /^AppId=([1-9]\d{0,9})$/.exec(argv[4])?.[1];
        if (argv[3] === 'SteamLaunch' && id && Number(id) <= 0xffffffff)
            return id;
    } catch {
        // The window can outlive its process during shutdown.
    }
    return '0';
}

export class SteamInput {
    constructor() {
        this._active = '0';
        this._target = '0';
        this._remote = GLib.get_home_dir() +
            '/.steam/root/ubuntu12_32/steam-runtime/amd64/usr/bin/steam-runtime-steam-remote';
        global.display.connectObject('notify::focus-window', () => this._sync(), this);
        Main.sessionMode.connectObject('updated', () => this._sync(), this);
        this._sync();
    }

    _sync() {
        this._target = Main.sessionMode.currentMode === 'user'
            ? gameId(global.display.focus_window) : '0';
        this._apply();
    }

    _apply() {
        // Serialize rapid focus changes. Only contact the running client,
        // never start Steam on focus loss or logout.
        const target = this._target;
        if (this._busy || this._active === target)
            return;
        try {
            const process = Gio.Subprocess.new([
                this._remote, '-silent', `steam://forceinputappid/${target}`,
            ], Gio.SubprocessFlags.NONE);
            this._busy = true;
            process.wait_check_async(null, (proc, result) => {
                this._busy = false;
                try {
                    proc.wait_check_finish(result);
                    this._active = target;
                } catch (error) {
                    console.warn(`[InfinityOS] Steam Input unavailable: ${error.message}`);
                }
                if (this._target !== target)
                    this._apply();
            });
        } catch (error) {
            console.warn(`[InfinityOS] Steam Input unavailable: ${error.message}`);
        }
    }

    destroy() {
        global.display.disconnectObject(this);
        Main.sessionMode.disconnectObject(this);
        this._target = '0';
        this._apply();
    }
}
