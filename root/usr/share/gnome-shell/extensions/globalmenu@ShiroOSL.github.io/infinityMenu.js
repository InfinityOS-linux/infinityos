// SPDX-License-Identifier: GPL-3.0-or-later
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GioUnix from 'gi://GioUnix';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import * as Dialog from 'resource:///org/gnome/shell/ui/dialog.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as ModalDialog from 'resource:///org/gnome/shell/ui/modalDialog.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import * as Util from 'resource:///org/gnome/shell/misc/util.js';
import {RecentItemsRow} from './recentItems.js';

const tr = text => GLib.dgettext('infinityos-shell', text);

const ABOUT = Gio.File.new_for_uri(import.meta.url).get_parent().get_child('systemInfoPanel.js');

function openApp(label, id) {
    // org.infinityos.Launcher and infinity-launcher are legacy InfinityApps aliases.
    const app = GioUnix.DesktopAppInfo.new(id);
    if (!app) {
        Main.notify(label, tr('This application is not installed.'));
        return;
    }
    try {
        app.launch([], global.create_app_launch_context(0, -1));
    } catch (e) {
        Main.notify(label, e.message);
    }
}

function confirmQuit(window) {
    if (!window || window.is_skip_taskbar() || !window.can_close() ||
        window.get_window_type() === Meta.WindowType.DESKTOP) {
        Main.notify(tr('Force Quit'), tr('Select an application window first.'));
        return;
    }
    const name = Shell.WindowTracker.get_default().get_window_app(window)?.get_name();
    const dialog = new ModalDialog.ModalDialog();
    dialog.contentLayout.add_child(new Dialog.MessageDialogContent({
        title: name ? tr('Force quit {name}?').replace('{name}', () => name) : tr('Force quit this application?'),
        description: tr('Unsaved changes in this application will be lost.'),
    }));
    window.connectObject('unmanaged', () => dialog.close(), dialog);
    dialog.setButtons([
        {label: tr('Cancel'), key: Clutter.KEY_Escape, default: true, action: () => dialog.close()},
        {label: tr('Force Quit'), styleClass: 'destructive-action', action: () => {
            dialog.close();
            if (global.display.list_all_windows().includes(window))
                window.kill();
        }},
    ]);
    if (!dialog.open())
        dialog.destroy();
}

// Use the existing, theme-aware WACK panel mark as the Global Menu anchor.
export function populateInfinityMenu(button, desktop) {
    const {menu} = button;
    menu.box.add_style_class_name('infinity-system-menu');
    const add = (label, icon, action) => {
        const item = new PopupMenu.PopupImageMenuItem(tr(label), icon);
        item.connect('activate', () => {
            menu.close({animate: false});
            action();
        });
        menu.addMenuItem(item);
    };
    const separator = () => menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
    const app = (label, icon, id) => add(label, icon, () => openApp(tr(label), id));
    let target = null;
    menu.connect('open-state-changed', (_menu, open) => {
        if (open)
            target = global.display.get_focus_window();
    });

    add('About InfinityOS', 'dialog-information-symbolic', () =>
        Util.spawn(['gjs', '-m', ABOUT.get_path()]));
    menu.addMenuItem(new RecentItemsRow(menu, new PopupMenu.PopupMenuManager(button)));
    separator();
    add('Show All Windows', 'view-grid-symbolic', () => Main.overview.show());
    add('Show Desktop', 'video-display-symbolic', () => {
        if (Main.overview.visible)
            Main.overview.hide();
        desktop.toggle();
    });
    add('Force Quit…', 'window-close-symbolic', () => {
        // Release the menu grab before trying to open a confirmation dialog.
        const window = target;
        GLib.idle_add(GLib.PRIORITY_DEFAULT, () => {
            confirmQuit(global.display.list_all_windows().includes(window) ? window : null);
            return GLib.SOURCE_REMOVE;
        });
    });
    separator();
    app('InfinityConfig', 'preferences-other-symbolic', 'org.infinityos.Config.desktop');
    app('InfinityApps', 'view-app-grid-symbolic', 'org.infinityos.Setup.desktop');
    separator();
    app('System Settings', 'emblem-system-symbolic', 'org.gnome.Settings.desktop');
    app('InfinityLauncher', 'infinityos-symbolic', 'eu.infinityos.InfinityLauncher.desktop');
}
