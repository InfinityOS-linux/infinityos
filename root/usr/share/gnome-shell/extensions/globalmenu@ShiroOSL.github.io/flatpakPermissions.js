// SPDX-License-Identifier: GPL-3.0-or-later
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Shell from 'gi://Shell';
import {InjectionManager} from 'resource:///org/gnome/shell/extensions/extension.js';
import {AppDisplay, AppIcon, FolderView} from 'resource:///org/gnome/shell/ui/appDisplay.js';
import {AppMenu} from 'resource:///org/gnome/shell/ui/appMenu.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {flatpakId, permissionsLabel} from './permissions.mjs';

const FLATSEAL = 'com.github.tchx84.Flatseal';

function gridAppId(icon) {
    if (!(icon instanceof AppIcon))
        return null;

    // Dash and search icons also use AppMenu. Only extend the grid and its folders.
    for (let parent = icon.get_parent(); parent; parent = parent.get_parent()) {
        if (parent instanceof AppDisplay || parent instanceof FolderView)
            return flatpakId(icon.app.get_app_info());
    }
    return null;
}

function showPermissions(id) {
    // Flatseal exports a string-valued "show" action for both new and open windows.
    Gio.DBus.session.call(FLATSEAL, '/com/github/tchx84/Flatseal',
        'org.freedesktop.Application', 'ActivateAction',
        new GLib.Variant('(sava{sv})', ['show', [new GLib.Variant('s', id)], {}]),
        null, Gio.DBusCallFlags.NONE, -1, null, (bus, result) => {
            try {
                bus.call_finish(result);
            } catch (error) {
                Main.notifyError('Flatseal', error.message);
            }
        });
    Main.overview.hide();
}

export class FlatpakPermissions {
    constructor() {
        this._items = new Map();
        this._injections = new InjectionManager();
        const permissions = this;
        this._injections.overrideMethod(AppMenu.prototype, 'open', original => function (...args) {
            try {
                permissions._sync(this);
            } catch (error) {
                // A missing desktop entry must not break the rest of the menu.
                console.error('Cannot update the Flatseal shortcut', error);
            }
            return original.apply(this, args);
        });
    }

    _sync(menu) {
        const id = gridAppId(menu.sourceActor);
        const available = id && Shell.AppSystem.get_default().lookup_app(FLATSEAL + '.desktop');
        const previous = this._items.get(menu);
        if (available && previous?.id === id)
            return;
        previous?.item.destroy();
        if (!available)
            return;

        const item = menu.addAction(permissionsLabel(GLib.get_language_names()), () => showPermissions(id));
        this._items.set(menu, {id, item});
        item.connect('destroy', () => this._items.delete(menu));
        const position = menu._getMenuItems().indexOf(menu._detailsItem);
        if (position >= 0)
            menu.moveMenuItem(item, position);
    }

    destroy() {
        this._injections.clear();
        for (const {item} of this._items.values())
            item.destroy();
        this._items.clear();
    }
}
