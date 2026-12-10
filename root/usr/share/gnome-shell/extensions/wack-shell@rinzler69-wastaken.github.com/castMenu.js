// SPDX-License-Identifier: GPL-3.0-or-later
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import {QuickMenuToggle} from 'resource:///org/gnome/shell/ui/quickSettings.js';

const FLUXCAST = '/usr/bin/fluxcast';
const ICON = 'video-display-symbolic';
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
        this._devices = new Map();
        this._session = null;
        this._settingsProcess = null;
        this._showingDevices = false;
        this._protocol = null;
        this.item = new QuickMenuToggle({
            title: this._('Cast'),
            iconName: ICON,
            menuButtonAccessibleName: this._('Cast options'),
        });
        this.item.add_style_class_name('infinity-cast-toggle');
        this._body = new CastMenuSection();
        this.item.menu.addMenuItem(this._body);
        this.item.connect('clicked', () => this._showDevices());
        this.item._menuButton.connect('clicked', () => {
            if (this._showingDevices)
                this._showOptions();
        });
        this.item.menu.connect('open-state-changed', (_menu, open) => {
            if (open && !this._showingDevices)
                this._showOptions();
            else if (!open)
                this._showingDevices = false;
        });
        Main.panel.statusArea.quickSettings.menu.addItem(this.item, 1);
        Main.sessionMode.connectObject('updated', () => this._syncVisibility(), this);
        this._syncVisibility();
    }

    _syncVisibility() {
        this.item.visible = !Main.sessionMode.isLocked && !Main.sessionMode.isGreeter;
    }

    _showOptions() {
        this._showingDevices = false;
        this.item.menu.setHeader(ICON, this._('Cast options'));
        this._body.removeAll();
        this._body.addAction(this._('Cast via Miracast'), () => this._showDevices('wfd'));
        this._body.addAction(this._('Cast via DLNA/UPnP'), () => this._showDevices('dlna'));
        this._body.addAction(this._('Cast via Chromecast'), () => this._showDevices('cast'));
        this._body.addAction(this._('Rescan Devices'), () => this._showDevices(), 'view-refresh-symbolic');
        this._body.addAction(this._('Settings'), () => this._openSettings(), 'emblem-system-symbolic');
    }

    _showDevices(protocol = null) {
        this._showingDevices = true;
        this._protocol = protocol;
        this.item.menu.setHeader(ICON, this._('Cast'), protocol ? PROTOCOLS[protocol] : '');
        if (!this._session)
            this._scan();
        this._renderDevices();
        this.item.menu.open();
    }

    _protocols() {
        return this._protocol ? [this._protocol] : Object.keys(PROTOCOLS);
    }

    _scan() {
        for (const protocol of this._protocols()) {
            if (this._scans.has(protocol))
                continue;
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
                        this._devices.set(protocol, JSON.parse(output).map(({id, name}) => ({id, name, protocol})));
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
        this._body.removeAll();
        if (this._session) {
            this._status(this._stopping ? this._('Stopping…') : this._session.name);
            if (!this._stopping)
                this._body.addAction(this._('Stop casting'), () => this._stop());
            return;
        }
        const protocols = this._protocols();
        const scanning = protocols.some(protocol => this._scans.has(protocol));
        const devices = protocols.flatMap(protocol => this._devices.get(protocol) ?? []);
        if (scanning)
            this._status(this._('Looking for displays…'));
        else if (!devices.length) {
            const successful = protocols.filter(protocol => this._devices.has(protocol)).length;
            if (successful === protocols.length)
                this._status(this._('No displays found'));
            else if (successful)
                this._status(this._('Could not search all casting protocols'));
            else
                this._status(this._('Could not look for displays'));
        }
        for (const device of devices.sort((a, b) => a.name.localeCompare(b.name))) {
            const label = this._protocol ? device.name : `${device.name} (${PROTOCOLS[device.protocol]})`;
            this._body.addAction(label, () => this._start(device));
        }
        if (!scanning)
            this._body.addAction(this._('Search again'), () => this._showDevices(this._protocol), 'view-refresh-symbolic');
    }

    _status(text) {
        this._body.addMenuItem(new PopupMenu.PopupMenuItem(text, {reactive: false, can_focus: false}));
    }

    _start(device) {
        if (this._session || !this.item.visible)
            return;
        const target = device.protocol === 'wfd' ? `--wfd-peer=${device.id}` : `--device-id=${device.id}`;
        try {
            const process = Gio.Subprocess.new([FLUXCAST, '--desktop', '--protocol', device.protocol, target],
                Gio.SubprocessFlags.NONE);
            this._session = {process, name: device.name};
            this._stopping = false;
            this._renderDevices();
            Main.panel.closeQuickSettings();
            process.wait_async(null, (source, result) => {
                if (this._session?.process !== source)
                    return;
                const success = source.wait_finish(result) && source.get_successful();
                if (!success && !this._stopping)
                    this._notifyFailure();
                this._session = null;
                this._renderDevices();
            });
        } catch (error) {
            console.warn(`FluxCast session: ${error}`);
            this._notifyFailure();
        }
    }

    _notifyFailure() {
        Main.notifyError(this._('Cast'), this._('Could not cast to this display.'));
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
        Main.notifyError(this._('Cast'), this._('Could not open Cast settings.'));
    }

    _stop() {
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
