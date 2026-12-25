// SPDX-License-Identifier: GPL-3.0-or-later
import Clutter from 'gi://Clutter';
import St from 'gi://St';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import {QuickMenuToggle} from 'resource:///org/gnome/shell/ui/quickSettings.js';

const FLUXCAST = '/usr/bin/fluxcast';
const SHARE = '/usr/libexec/infinityos-share.py';
const ICON = 'video-display-symbolic';
const PAGE_SIZE = 5;
const PROTOCOLS = {wfd: 'Miracast', dlna: 'DLNA', cast: 'Chromecast'};

class CastMenuSection extends PopupMenu.PopupMenuSection {
    // Choosing a protocol or rescanning replaces the rows in the open menu.
    itemActivated() {}
}

export default class CastMenu {
    constructor(extension) {
        this.item = null;
        if (!GLib.file_test(FLUXCAST, GLib.FileTest.IS_EXECUTABLE))
            return;

        this._ = text => extension.gettext(text);
        this._scans = new Map();
        this._searched = new Set();
        this._devices = new Map();
        this._session = null;
        this._settingsProcess = null;
        this._showingDevices = false;
        this._protocol = null;
        this.item = new QuickMenuToggle({
            title: this._('Sharecast'),
            iconName: ICON,
            menuButtonAccessibleName: this._('Sharecast options'),
        });
        this.item.add_style_class_name('infinity-cast-toggle');
        this._body = new CastMenuSection();
        this.item.menu.addMenuItem(this._body);
        this.item.connect('clicked', () => this._showDevices());
        this.item.menu.connect('open-state-changed', (_menu, open) => {
            if (open && !this._showingDevices)
                this._showDevices(false);
            else if (!open)
                this._showingDevices = false;
        });
        Main.panel.statusArea.quickSettings.menu.addItem(this.item, 1);
        Main.sessionMode.connectObject('updated', () => this._syncVisibility(), this);
        this._syncVisibility();
    }

    _syncVisibility() {
        this.item.visible = !Main.sessionMode.isLocked && !Main.sessionMode.isGreeter;
        if (!this.item.visible && this._session?.share && !this._stopping)
            this._stop();
    }

    _showDevices(search = true) {
        this._showingDevices = true;
        this._page = 0;
        this._protocol = null;
        this.item.menu.setHeader(ICON, this._('Sharecast'));
        if (search && !this._session)
            this._scan();
        this._renderDevices();
        if (!this.item.menu.isOpen)
            this.item.menu.open();
    }

    _buildBrowser() {
        this._body.removeAll();
        this._body.addAction(this._('Share online'), () => this._startShare(), 'send-to-symbolic');
        const row = new PopupMenu.PopupBaseMenuItem({activate: false, hover: false, can_focus: false});
        row.add_style_class_name('infinity-cast-filters');
        this._filters = new Map();
        for (const protocol of [null, ...Object.keys(PROTOCOLS)]) {
            const button = new St.Button({
                label: PROTOCOLS[protocol] ?? this._('All'),
                style_class: 'infinity-cast-filter',
                can_focus: true, x_expand: true,
            });
            button.connect('clicked', () => {
                this._protocol = protocol;
                this._page = 0;
                this._scan(true);
                this._renderDevices();
            });
            row.add_child(button);
            this._filters.set(protocol, button);
        }
        this._body.addMenuItem(row);
        this._results = new CastMenuSection();
        this._body.addMenuItem(this._results);
        this._body.addAction(this._('Settings'), () => this._openSettings(), 'emblem-system-symbolic');
    }

    _protocols() {
        return this._protocol ? [this._protocol] : Object.keys(PROTOCOLS);
    }

    _scan(onlyMissing = false) {
        for (const protocol of this._protocols()) {
            if (this._scans.has(protocol) || (onlyMissing && this._searched.has(protocol)))
                continue;
            this._searched.add(protocol);
            this._devices.delete(protocol);
            try {
                const process = Gio.Subprocess.new([
                    FLUXCAST, '--desktop', '--discover-json', '--protocol', protocol,
                ], Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE);
                this._scans.set(protocol, process);
                process.communicate_utf8_async(null, null, (source, result) => {
                    if (this._scans.get(protocol) !== source)
                        return;
                    this._scans.delete(protocol);
                    try {
                        const [, output, errors] = source.communicate_utf8_finish(result);
                        if (!source.get_successful())
                            throw new Error(errors.trim() || 'Discovery timed out');
                        const records = JSON.parse(output);
                        if (!Array.isArray(records))
                            throw new Error('Invalid display list');
                        const unique = new Map();
                        for (const record of records) {
                            if (typeof record?.id !== 'string' || !record.id.trim() ||
                                typeof record.name !== 'string' || !record.name.trim())
                                continue;
                            unique.set(record.id, {id: record.id, name: record.name.trim(), protocol});
                        }
                        this._devices.set(protocol, [...unique.values()]);
                    } catch (error) {
                        console.debug(`FluxCast ${protocol} discovery: ${error}`);
                    }
                    if (!this._session && (!this._protocol || this._protocol === protocol))
                        this._renderDevices();
                });
            } catch (error) {
                console.warn(`FluxCast ${protocol} discovery: ${error}`);
            }
        }
    }

    _renderDevices() {
        this.item.subtitle = this._session?.name ?? null;
        if (!this._showingDevices)
            return;
        if (this._session) {
            this._results = null;
            this._filters = null;
            this._body.removeAll();
            this._status(this._stopping ? this._('Stopping…') : this._session.name);
            if (!this._stopping)
                this._body.addAction(this._session.share ? this._('Stop Sharing') : this._('Stop casting'), () => this._stop());
            return;
        }
        if (!this._results)
            this._buildBrowser();
        for (const [protocol, button] of this._filters)
            button.checked = protocol === this._protocol;
        this._results.removeAll();
        const protocols = this._protocols();
        const scanning = protocols.some(protocol => this._scans.has(protocol));
        const devices = protocols.flatMap(protocol => this._devices.get(protocol) ?? []);
        const searched = protocols.every(protocol => this._searched.has(protocol));
        if (scanning)
            this._status(this._('Looking for displays…'));
        else if (searched) {
            const successful = protocols.filter(protocol => this._devices.has(protocol)).length;
            if (!successful)
                this._status(this._('Could not look for displays'));
            else if (successful < protocols.length)
                this._status(this._('Could not search all casting protocols'));
            else if (!devices.length)
                this._status(this._('No displays found'));
        }
        devices.sort((a, b) => a.name.localeCompare(b.name));
        const first = this._page * PAGE_SIZE;
        for (const device of devices.slice(first, first + PAGE_SIZE)) {
            const row = this._results.addAction(device.name, () => this._start(device), ICON);
            row.label.x_expand = true;
            if (!this._protocol) {
                row.add_child(new St.Label({
                    text: PROTOCOLS[device.protocol],
                    style_class: 'infinity-cast-protocol',
                    y_align: Clutter.ActorAlign.CENTER,
                }));
                row.accessible_name = device.name + ' (' + PROTOCOLS[device.protocol] + ')';
            }
        }
        if (devices.length > PAGE_SIZE) {
            const row = new PopupMenu.PopupBaseMenuItem({activate: false, hover: false, can_focus: false});
            row.add_style_class_name('infinity-cast-filters');
            const pages = Math.ceil(devices.length / PAGE_SIZE);
            for (const offset of [-1, 1]) {
                const page = this._page + offset;
                const enabled = page >= 0 && page < pages;
                const button = new St.Button({
                    label: offset < 0 ? this._('Previous') : this._('Next'),
                    style_class: 'infinity-cast-filter',
                    can_focus: enabled, reactive: enabled, x_expand: true,
                    opacity: enabled ? 255 : 100,
                });
                button.connect('clicked', () => {
                    this._page = page;
                    this._renderDevices();
                });
                row.add_child(button);
                if (offset < 0) {
                    row.add_child(new St.Label({
                        text: (this._page + 1) + ' / ' + pages,
                        y_align: Clutter.ActorAlign.CENTER,
                    }));
                }
            }
            this._results.addMenuItem(row);
        }
        if (!scanning) {
            this._results.addAction(searched ? this._('Search again') : this._('Search for displays'), () => {
                this._page = 0;
                this._scan();
                this._renderDevices();
            }, 'view-refresh-symbolic');
        }
    }

    _status(text) {
        (this._results ?? this._body).addMenuItem(new PopupMenu.PopupMenuItem(text, {reactive: false, can_focus: false}));
    }

    // GameHub uses the same session owner as Quick Settings. Expose no
    // invitation, receiver name, viewer identity or process to the overlay.
    get gameStatus() {
        const session = this._session;
        if (!session) return null;
        return {id: session.id, online: session.share, viewers: session.viewers,
            stopping: this._stopping};
    }

    shareOnline() {
        this._startShare();
    }

    showReceivers() {
        if (!this.item.visible || this._session) return;
        Main.panel.statusArea.quickSettings.menu.open();
        this._showDevices();
    }

    stopSession(id) {
        if (id && this._session?.id === id) this._stop();
    }

    _startShare() {
        this._launch(['/usr/bin/python3', '-IB', SHARE], this._('Infinity Share'), true);
    }

    _start(device) {
        const target = device.protocol === 'wfd' ? `--wfd-peer=${device.id}` : `--device-id=${device.id}`;
        this._launch([FLUXCAST, '--desktop', '--protocol', device.protocol, target], device.name);
    }

    _launch(argv, name, share = false) {
        if (this._session || !this.item.visible)
            return;
        try {
            const process = Gio.Subprocess.new(argv, share ? Gio.SubprocessFlags.STDOUT_PIPE : Gio.SubprocessFlags.NONE);
            this._session = {process, name, share, id: Symbol(), viewers: null};
            this._stopping = false;
            this._renderDevices();
            Main.panel.closeQuickSettings();
            let reason;
            const finished = (source, result) => {
                if (this._session?.process !== source)
                    return;
                this._session = null;
                this._renderDevices();
                if (this._stopping)
                    return;
                try {
                    source.wait_finish(result);
                    if (!source.get_successful())
                        this._notifyFailure(share);
                    else if (reason)
                        Main.notify(this._('Sharecast'), reason);
                } catch (error) {
                    this._notifyFailure(share);
                }
            };
            if (!share) {
                process.wait_async(null, finished);
                return;
            }
            const input = new Gio.DataInputStream({base_stream: process.get_stdout_pipe()});
            const read = () => input.read_line_async(0, null, (stream, result) => {
                let line;
                try {
                    [line] = stream.read_line_finish_utf8(result);
                } catch { line = null; }
                if (line === null) {
                    process.wait_async(null, finished);
                    return;
                }
                if (this._session?.process === process) {
                    const count = line.match(/^Sharecast viewers: ([0-4])$/);
                    if (count) this._session.viewers = Number(count[1]);
                    reason = line.match(/^Sharecast ended: (.+)$/)?.[1] ?? reason;
                }
                read();
            });
            read();
        } catch (error) {
            console.warn(`FluxCast session: ${error}`);
            this._notifyFailure(share);
        }
    }

    _notifyFailure(share) {
        Main.notifyError(this._('Sharecast'), share
            ? this._('Could not open Infinity Share.')
            : this._('Could not cast to this display.'));
    }

    _openSettings() {
        if (!this.item.visible)
            return;
        Main.panel.closeQuickSettings();
        if (this._settingsProcess)
            return;
        try {
            const process = Gio.Subprocess.new([FLUXCAST, '--settings'], Gio.SubprocessFlags.NONE);
            this._settingsProcess = process;
            process.wait_check_async(null, (source, result) => {
                if (this._settingsProcess !== source)
                    return;
                this._settingsProcess = null;
                try {
                    source.wait_check_finish(result);
                } catch (error) {
                    this._notifySettingsFailure(error);
                }
            });
        } catch (error) {
            this._notifySettingsFailure(error);
        }
    }

    _notifySettingsFailure(error) {
        console.warn(`FluxCast settings: ${error}`);
        Main.notifyError(this._('Sharecast'), this._('Could not open Sharecast settings.'));
    }

    _stop() {
        if (!this._session || this._stopping)
            return;
        this._stopping = true;
        this._session.process.send_signal(15);
        this._renderDevices();
    }

    destroy() {
        if (!this.item)
            return;
        Main.sessionMode.disconnectObject(this);
        for (const process of this._scans.values())
            process.send_signal(15);
        this._scans.clear();
        if (this._session && !this._stopping)
            this._session.process.send_signal(15);
        this._session = null;
        this._settingsProcess = null;
        this.item.destroy();
        this.item = null;
    }
}
