// SPDX-License-Identifier: GPL-3.0-or-later
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import {QuickMenuToggle} from 'resource:///org/gnome/shell/ui/quickSettings.js';

const FLUXCAST = '/usr/bin/fluxcast';
const SHARE = '/usr/libexec/infinityos-share.py';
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
            title: this._('Sharecast'),
            iconName: ICON,
            menuButtonAccessibleName: this._('Sharecast options'),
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
        if (!this.item.visible && this._session?.share && !this._stopping)
            this._stop();
    }

    _showOptions() {
        if (this._session?.share) {
            this._showingDevices = true;
            this.item.menu.setHeader(ICON, this._('Sharecast'));
            this._renderDevices();
            return;
        }
        this._showingDevices = false;
        this.item.menu.setHeader(ICON, this._('Sharecast'));
        this._body.removeAll();
        if (!this._session)
            this._body.addAction(this._('Share online'), () => this._startShare(), 'send-to-symbolic');
        this._body.addAction(this._('Cast via Miracast'), () => this._showDevices('wfd'));
        this._body.addAction(this._('Cast via DLNA/UPnP'), () => this._showDevices('dlna'));
        this._body.addAction(this._('Cast via Chromecast'), () => this._showDevices('cast'));
        this._body.addAction(this._('Rescan Devices'), () => this._showDevices(), 'view-refresh-symbolic');
        this._body.addAction(this._('Settings'), () => this._openSettings(), 'emblem-system-symbolic');
    }

    _showDevices(protocol = null) {
        this._showingDevices = true;
        this._protocol = protocol;
        this.item.menu.setHeader(ICON, this._('Sharecast'), protocol ? PROTOCOLS[protocol] : '');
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
                this._body.addAction(this._session.share ? this._('Stop Sharing') : this._('Stop casting'), () => this._stop());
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
            this._session = {process, name, share};
            this._stopping = false;
            this._renderDevices();
            Main.panel.closeQuickSettings();
            const finished = (source, result) => {
                if (this._session?.process !== source)
                    return;
                this._session = null;
                if (share && this.item.menu.isOpen)
                    this._showOptions();
                else
                    this._renderDevices();
                if (this._stopping)
                    return;
                let output;
                try {
                    if (share)
                        [, output] = source.communicate_utf8_finish(result);
                    else
                        source.wait_finish(result);
                    if (!source.get_successful())
                        this._notifyFailure(share);
                    else if (output) {
                        const reason = output.match(/^Sharecast ended: (.+)$/m)?.[1];
                        if (reason)
                            Main.notify(this._('Sharecast'), reason);
                    }
                } catch (error) {
                    this._notifyFailure(share);
                }
            };
            if (share)
                process.communicate_utf8_async(null, null, finished);
            else
                process.wait_async(null, finished);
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
