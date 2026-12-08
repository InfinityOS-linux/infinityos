// SPDX-License-Identifier: GPL-3.0-or-later
import Gdk from 'gi://Gdk?version=4.0';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Gtk from 'gi://Gtk?version=4.0';
import * as Enums from './enums.js';
import {manageIconDrop} from './dndClipboardUtils.js';
import {transferToFolder, showFolderDrop} from './folderDrop.js';
import * as DBusUtils from './dbusUtils.js';

// Nautilus owns the move and its Undo history. Its D-Bus reply only acknowledges
// the request. Match a newly trashed entry to this drop before playing feedback.
export function watchTrashDrop(files, confirmed) {
    const paths = new Set(files.map(file => file.get_path()).filter(Boolean));
    const trash = Gio.File.new_for_uri('trash:///');
    const monitor = trash.monitor_directory(Gio.FileMonitorFlags.NONE, null);
    let active = true;
    let timeout = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 60, () => {
        timeout = 0;
        stop();
        return GLib.SOURCE_REMOVE;
    });
    function stop() {
        if (!active)
            return;
        active = false;
        monitor.cancel();
        if (timeout)
            GLib.source_remove(timeout);
    }
    monitor.connect('changed', (_, entry, other, type) => {
        if (type !== Gio.FileMonitorEvent.CREATED && type !== Gio.FileMonitorEvent.MOVED_IN)
            return;
        entry.query_info_async('trash::orig-path,standard::icon', Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS,
            GLib.PRIORITY_DEFAULT, null, (file, result) => {
                let info;
                try {
                    info = file.query_info_finish(result);
                } catch {
                    return; // Already restored or emptied.
                }
                if (active && paths.has(info.get_attribute_byte_string('trash::orig-path'))) {
                    stop();
                    confirmed(info.get_icon()?.to_string() || 'text-x-generic');
                }
            });
    });
    return stop;
}

export function addBinTarget(widget, getFeedback) {
    const target = Gtk.DropTarget.new(Gdk.FileList.$gtype, Gdk.DragAction.MOVE);
    target.connect('drop', (_, value) => {
        const files = value.get_files();
        if (!files.length || files.some(file => !file.get_path() || !file.get_parent()))
            return false;
        const feedback = getFeedback();
        let stop = () => {};
        if (feedback && Gtk.Settings.get_default().gtk_enable_animations) {
            try {
                stop = watchTrashDrop(files, feedback);
            } catch (error) {
                console.warn('Bin animation unavailable: ' + error.message);
            }
        }
        try {
            DBusUtils.RemoteFileOperations.TrashURIsRemote(files.map(file => file.get_uri()),
                (_, error) => { if (error) stop(); });
        } catch (error) {
            stop();
            console.error(error);
            return false;
        }
        return true;
    });
    widget.add_controller(target);
}

// The desktop rebuilds its file widgets after a move. Keep the impact on
// the grid for its short lifetime so that refresh cannot interrupt the bounce.
export function animateDesktopBin(grid, bounds, before) {
    grid._finishBinImpact?.();
    const width = Math.round(bounds.get_width());
    const height = Math.round(bounds.get_height());
    const picture = new Gtk.Picture({paintable: before, can_target: false, can_shrink: true,
        width_request: width, height_request: height});
    grid.add_css_class('infinity-bin-animating');
    picture.add_css_class('infinity-bin-impact');
    grid.put(picture, bounds.get_x(), bounds.get_y());
    let impact = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 140, () => {
        impact = 0;
        const theme = Gtk.IconTheme.get_for_display(picture.get_display());
        picture.paintable = theme.lookup_icon('user-trash-full', null, Math.min(width, height),
            picture.get_scale_factor(), picture.get_direction(), 0);
        return GLib.SOURCE_REMOVE;
    });
    const end = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 705, () => {
        finish();
        return GLib.SOURCE_REMOVE;
    });
    function finish() {
        grid._finishBinImpact = null;
        grid.remove_css_class('infinity-bin-animating');
        if (picture.get_parent() === grid)
            grid.remove(picture);
    }
    grid._finishBinImpact = () => {
        if (impact)
            GLib.source_remove(impact);
        GLib.source_remove(end);
        finish();
    };
}

export function showPoof(x, y, size, icon, dock) {
    DBusUtils.extensionControl.activate_action('binPoof',
        new GLib.Variant('(iiisb)', [Math.round(x), Math.round(y), Math.round(size), icon, dock]));
}

// Shell cannot receive native file lists. A transparent GTK surface at the
// dock icon gives Wayland a real drop target during a file drag.
export function registerDockFileTarget(app) {
    let window = null;
    const action = Gio.SimpleAction.new('dock-file-target', new GLib.VariantType('(iiis)'));
    action.connect('activate', (_, param) => {
        window?.destroy();
        window = null;
        const [x, y, size, uri] = param.deepUnpack();
        if (size <= 0 || size > 512)
            return;
        window = new Gtk.Window({application: app, title: `File drop ${x},${y}@!T`,
            decorated: false, resizable: false, focusable: false,
            default_width: size, default_height: size});
        window.set_child(new Gtk.Box({width_request: size, height_request: size}));
        window.add_css_class('infinity-bin-target');
        const cx = x + size / 2, cy = y + size / 2;
        if (uri === 'trash:///') {
            addBinTarget(window, () => icon => showPoof(cx, cy, size, icon, true));
        } else {
            const target = new Gtk.DropTargetAsync();
            target.set_actions(Gdk.DragAction.MOVE | Gdk.DragAction.COPY);
            target.set_formats(Gdk.ContentFormats.new([Enums.DndTargetInfo.URI_LIST]));
            const action = (_, drop) => {
                const allowed = drop.get_actions() & target.get_actions();
                const selected = drop.get_drag()?.get_selected_action();
                const preferred = (selected && (selected & allowed)) ||
                    (drop.get_drag() && (allowed & Gdk.DragAction.MOVE)) ||
                    (allowed & Gdk.DragAction.COPY) || (allowed & Gdk.DragAction.MOVE);
                drop.status(allowed, preferred);
                return preferred;
            };
            target.connect('drag-enter', action);
            target.connect('drag-motion', action);
            target.connect('drop', (_, drop) => {
                manageIconDrop({uri}, drop).then(info => {
                    if (info)
                        transferToFolder(info, Gio.File.new_for_uri(uri),
                            icon => showFolderDrop(cx, cy, size, icon, true));
                }).catch(console.error);
                return true;
            });
            window.add_controller(target);
        }
        window.set_visible(true);
    });
    app.add_action(action);
}
