// SPDX-License-Identifier: GPL-3.0-or-later
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import {QuickMenuToggle} from 'resource:///org/gnome/shell/ui/quickSettings.js';

const FLUXCAST = '/usr/bin/fluxcast';
const ICON = 'video-display-symbolic';
const PROTOCOLS = {wfd: 'Miracast', dlna: 'DLNA', cast: 'Chromecast'};

export default class CastMenu {
    constructor(extension) {
        this.item = null;
        if (!GLib.file_test(FLUXCAST, GLib.FileTest.IS_EXECUTABLE))
            return;

        this._ = text => extension.gettext(text);
        this._scans = new Set();
        this._devices = [];
        this._session = null;
        this._scanSucceeded = false;
        this.item = new QuickMenuToggle({
            title: this._('Cast'),
            iconName: ICON,
            menuButtonAccessibleName: this._('Open Cast menu'),
        });
        this.item.add_style_class_name('infinity-cast-toggle');
        this.item.menu.setHeader(ICON, this._('Cast'));
        this._body = new PopupMenu.PopupMenuSection();
        this.item.menu.addMenuItem(this._body);
        this.item.connect('clicked', () => this.item.menu.open());
        this.item.menu.connect('open-state-changed', (_menu, open) => {
            if (open && !this._session && !this._scans.size)
                this._scan();
        });
        Main.panel.statusArea.quickSettings.menu.addItem(this.item, 2);
        Main.sessionMode.connectObject('updated', () => this._syncVisibility(), this);
        this._syncVisibility();
    }

    _syncVisibility() {
        this.item.visible = !Main.sessionMode.isLocked && !Main.sessionMode.isGreeter;
    }

    _scan() {
        this._devices = [];
        this._scanSucceeded = false;
        for (const protocol of Object.keys(PROTOCOLS)) {
            try {
                const process = Gio.Subprocess.new([
                    '/usr/bin/timeout', '--kill-after=2s', '22s', FLUXCAST,
                    '--discover-json', '--protocol', protocol,
                ], Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE);
                this._scans.add(process);
                process.communicate_utf8_async(null, null, (source, result) => {
                    if (!this._scans.delete(source))
                        return;
                    try {
                        const [, output, errors] = source.communicate_utf8_finish(result);
                        if (!source.get_successful())
                            throw new Error(errors.trim() || 'Discovery timed out');
                        for (const {id, name} of JSON.parse(output))
                            this._devices.push({id, name, protocol});
                        this._scanSucceeded = true;
                    } catch (error) {
                        console.debug(`FluxCast ${protocol} discovery: ${error}`);
                    }
                    if (!this._scans.size)
                        this._render();
                });
            } catch (error) {
                console.warn(`FluxCast ${protocol} discovery: ${error}`);
            }
        }
        this._render();
    }

    _render() {
        this._body.removeAll();
        if (this._session) {
            this.item.subtitle = this._session.name;
            this._status(this._stopping ? this._('Stopping…') : this._session.name);
            if (!this._stopping)
                this._body.addAction(this._('Stop casting'), () => this._stop());
            return;
        }
        this.item.subtitle = null;
        if (this._scans.size) {
            this._status(this._('Looking for displays…'));
            return;
        }
        if (!this._devices.length)
            this._status(this._scanSucceeded ? this._('No displays found') : this._('Could not look for displays'));
        for (const device of this._devices.sort((a, b) => a.name.localeCompare(b.name))) {
            const label = `${device.name} (${PROTOCOLS[device.protocol]})`;
            this._body.addAction(label, () => this._start(device));
        }
        this._body.addAction(this._('Search again'), () => this._scan(), 'view-refresh-symbolic');
    }

    _status(text) {
        this._body.addMenuItem(new PopupMenu.PopupMenuItem(text, {reactive: false, can_focus: false}));
    }

    _start(device) {
        if (this._session || !this.item.visible)
            return;
        const backend = Meta.is_wayland_compositor() ? 'portal' : 'x11grab';
        const args = device.protocol === 'wfd'
            ? [`--wfd-peer=${device.id}`, '--wfd-capture-backend', backend]
            : [`--device-id=${device.id}`, '--capture-backend', backend, '--transport', 'hls'];
        try {
            const process = Gio.Subprocess.new([FLUXCAST, '--protocol', device.protocol, ...args],
                Gio.SubprocessFlags.NONE);
            this._session = {process, name: device.name};
            this._stopping = false;
            this._render();
            Main.panel.closeQuickSettings();
            process.wait_async(null, (source, result) => {
                if (this._session?.process !== source)
                    return;
                const success = source.wait_finish(result) && source.get_successful();
                if (!success && !this._stopping)
                    this._notifyFailure();
                this._session = null;
                this._render();
            });
        } catch (error) {
            console.warn(`FluxCast session: ${error}`);
            this._notifyFailure();
        }
    }

    _notifyFailure() {
        Main.notifyError(this._('Cast'), this._('Could not cast to this display.'));
    }

    _stop() {
        this._stopping = true;
        this._session.process.send_signal(15);
        this._render();
    }

    destroy() {
        if (!this.item)
            return;
        Main.sessionMode.disconnectObject(this);
        for (const process of this._scans)
            process.send_signal(15);
        this._scans.clear();
        if (this._session && !this._stopping)
            this._session.process.send_signal(15);
        this._session = null;
        this.item.destroy();
        this.item = null;
    }
}
