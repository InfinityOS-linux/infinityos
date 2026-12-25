// SPDX-License-Identifier: GPL-3.0-or-later
import Gio from 'gi://Gio';

export const DIRECTORY = '/usr/libexec/infinityos-game-overlay';

function spawn(directory, args, interactive = false) {
    const flags = Gio.SubprocessFlags.STDOUT_PIPE | (interactive ? Gio.SubprocessFlags.STDIN_PIPE : 0);
    return Gio.Subprocess.new(['/usr/bin/python3', '-I', directory + '/' + args[0] + '.py',
        ...args.slice(1).map(String)], flags);
}

export function request(directory, args, callback) {
    try {
        const child = spawn(directory, args);
        child.communicate_utf8_async(null, null, (proc, result) => {
            let response;
            try {
                const [, output] = proc.communicate_utf8_finish(result);
                response = JSON.parse(output);
            } catch {
                response = {error: 'Game helper unavailable. Check installed packages.'};
            }
            callback(response);
        });
    } catch (e) {
        callback({error: e.message});
    }
}

// Read one JSON record at a time. Never run GStreamer, drivers or disk I/O in Shell.
export class Worker {
    constructor(directory, args, onMessage, onExit) {
        this.child = spawn(directory, args, ['record', 'voice', 'voice_session', 'controller', 'obs'].includes(args[0]));
        this._input = new Gio.DataInputStream({base_stream: this.child.get_stdout_pipe()});
        this._next = () => this._input.read_line_async(0, null, (stream, result) => {
            let entry;
            try {
                const [line] = stream.read_line_finish_utf8(result);
                if (line) entry = JSON.parse(line);
            } catch { /* Treat a broken pipe as worker exit. */ }
            if (!entry) {
                this.child = null;
                onExit();
                return;
            }
            this._next();
            onMessage(entry);
        });
        this._next();
    }

    stopSensor() {
        this.child?.force_exit();
    }

    send(command) {
        if (!this.child) return;
        const stream = this.child.get_stdin_pipe();
        try {
            if (command === 'stop') stream.close(null);
            else stream.write_all(new TextEncoder().encode(command + '\n'), null);
        } catch { /* The recorder has already finished. */ }
    }
}

// GNOME logical coordinates alone do not describe the physical display mode.
export function displayMode(monitor, update) {
    const api = 'org.gnome.Mutter.DisplayConfig';
    Gio.DBus.session.call(api, '/org/gnome/Mutter/DisplayConfig', api, 'GetCurrentState',
        null, null, Gio.DBusCallFlags.NO_AUTO_START, 1500, null, (bus, result) => {
            let state;
            try {
                state = bus.call_finish(result).recursiveUnpack();
            } catch { return; }
            const [, displays, logical] = state;
            const layout = logical.find(([x, y]) => x === monitor.x && y === monitor.y);
            if (!layout || layout[5].length !== 1) return;
            const connected = displays.find(([spec]) => spec[0] === layout[5][0][0]);
            const mode = connected?.[1].find(m => m[6]['is-current']);
            if (!mode) return;
            const [w, h] = layout[3] % 2 ? [mode[2], mode[1]] : [mode[1], mode[2]];
            update({width: w, height: h, hz: mode[3], hdr: connected[2]['color-mode'] === 1,
                vrr: mode[6]['refresh-rate-mode'] === 'variable'});
        });
}
