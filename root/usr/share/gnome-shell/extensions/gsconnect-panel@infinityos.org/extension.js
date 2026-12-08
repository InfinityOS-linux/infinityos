// SPDX-License-Identifier: GPL-3.0-or-later
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import St from 'gi://St';
import {Spinner} from 'resource:///org/gnome/shell/ui/animation.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const DEVICE_PATH = '/org/gnome/Shell/Extensions/GSConnect/Device/';

// GSConnect attaches a press-time gesture to each action button to dismiss its
// tooltip. On Shell 51 that gesture consumes the release St.Button needs to
// activate the action. Keep the native button, keyboard handling and Gio target.
class PhoneMenu {
    constructor(item) {
        this.actor = item.menu.actor;
        this.actor.add_style_class_name('infinity-phone-menu');
        this.boxes = [];
        this.gestures = new Map();
        const visit = actor => {
            if (actor.has_style_class_name?.('gsconnect-icon-box')) {
                this.boxes.push(actor);
                actor.connectObject('child-added', (_box, button) => this.prepare(button), this);
                for (const button of actor.get_children())
                    this.prepare(button);
            } else {
                actor.get_children().forEach(visit);
            }
        };
        visit(this.actor);
    }

    prepare(button) {
        if (!button.has_style_class_name?.('gsconnect-icon-button') || button.tooltip?.parent !== button)
            return;
        const gesture = button.get_actions().find(action => action instanceof Clutter.ClickGesture &&
            action.get_recognize_on_press() && action.get_enabled());
        if (!gesture)
            return;
        gesture.set_enabled(false);
        this.gestures.set(button, gesture);
        button.connectObject('destroy', () => this.gestures.delete(button), this);
    }

    restore() {
        this.actor.remove_style_class_name('infinity-phone-menu');
        for (const box of this.boxes)
            box.disconnectObject(this);
        for (const [button, gesture] of this.gestures) {
            button.disconnectObject(this);
            gesture.set_enabled(true);
        }
        this.gestures.clear();
    }
}

export default class PhonePanel extends Extension {
    enable() {
        this._menus = new Map();
        this._right = Main.panel._rightBox;
        this._grid = Main.panel.statusArea.quickSettings.menu._grid;
        // Shell registers the role after adding its actor. Reconcile once after
        // registration, including phones connected before this extension loaded.
        this._rightSignal = this._right.connect('child-added', () => this._queue());
        this._gridSignal = this._grid.connect('child-added', () => this._queue());
        this._sync();
    }

    _queue() {
        if (!this._idle) {
            this._idle = GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
                this._idle = 0;
                this._sync();
                return GLib.SOURCE_REMOVE;
            });
        }
    }

    _sync() {
        const area = Main.panel.statusArea;
        // Preserve the updater's place immediately before the system controls.
        const anchor = area['infinity-updater']?.container ?? area.quickSettings.container;
        const devices = Object.entries(area).filter(([role, item]) =>
            role.startsWith(DEVICE_PATH) && item.container.get_parent() === this._right);
        let next = anchor;
        for (const [, item] of devices.reverse()) {
            if (item.container.get_next_sibling() !== next)
                this._right.set_child_below_sibling(item.container, next);
            next = item.container;
            if (this._menus.has(item))
                continue;
            this._menus.set(item, new PhoneMenu(item));
            item.connectObject('notify::visible', () => this._queue(),
                'destroy', () => { this._menus.delete(item); this._queue(); }, this);
        }

        // GSConnect v73 also adds a service tile. Keep it when the user has
        // explicitly chosen GSConnect's list mode. In panel mode the launcher
        // still provides settings and pairing, even before a phone connects.
        const toggle = this._grid.get_children().find(actor =>
            GObject.type_name(actor.constructor.$gtype) === 'GSConnectServiceIndicator');
        if (toggle && toggle !== this._toggle) {
            this._toggle = toggle;
            this._toggleVisible = toggle.visible;
            toggle.settings.bind('show-indicators', toggle, 'visible',
                Gio.SettingsBindFlags.GET | Gio.SettingsBindFlags.INVERT_BOOLEAN);
            toggle.connectObject('notify::visible', () => this._queue(),
                'destroy', () => { this._toggle = null; this._queue(); }, this);
        }

        // GSConnect hides every device button until the LAN handshake completes.
        // Keep settings reachable at login and after disconnects in panel mode.
        const waiting = toggle?.settings.get_boolean('show-indicators') &&
            !devices.some(([, item]) => item.visible);
        if (waiting) {
            if (!this._waiting)
                this._createWaitingIndicator();
            if (this._waiting.container.get_next_sibling() !== next)
                this._right.set_child_below_sibling(this._waiting.container, next);
        } else if (this._waiting) {
            this._waiting.destroy();
            this._waiting = null;
        }
    }

    _createWaitingIndicator() {
        this._waiting = new PanelMenu.Button(0.0, 'GSConnect');
        const badge = new St.Widget({layout_manager: new Clutter.BinLayout(), y_align: Clutter.ActorAlign.CENTER});
        badge.add_child(new St.Icon({icon_name: 'phone-symbolic', style_class: 'system-status-icon'}));
        const spinner = new Spinner(10);
        spinner.add_style_class_name('infinity-phone-spinner');
        spinner.set({x_align: Clutter.ActorAlign.END, y_align: Clutter.ActorAlign.END});
        badge.add_child(spinner);
        spinner.play();
        this._waiting.add_child(badge);
        const status = GLib.dgettext('org.gnome.Shell.Extensions.GSConnect', 'Disconnected');
        this._waiting.menu.addMenuItem(new PopupMenu.PopupMenuItem(status, {reactive: false, can_focus: false}));
        const settings = GLib.dgettext('org.gnome.Shell.Extensions.GSConnect', 'Mobile Settings');
        this._waiting.menu.addSettingsAction(settings, 'org.gnome.Shell.Extensions.GSConnect.Preferences.desktop');
        Main.panel.addToStatusArea('infinity-phone-connect', this._waiting, 0, 'right');
    }

    disable() {
        this._right.disconnect(this._rightSignal);
        this._grid.disconnect(this._gridSignal);
        if (this._idle)
            GLib.source_remove(this._idle);
        this._idle = 0;
        if (this._toggle) {
            Gio.Settings.unbind(this._toggle, 'visible');
            this._toggle.disconnectObject(this);
            this._toggle.visible = this._toggleVisible;
            this._toggle = null;
        }
        for (const [item, menu] of this._menus) {
            item.disconnectObject(this);
            menu.restore();
        }
        this._menus.clear();
        this._waiting?.destroy();
        this._waiting = null;
        this._grid = this._right = null;
    }
}
