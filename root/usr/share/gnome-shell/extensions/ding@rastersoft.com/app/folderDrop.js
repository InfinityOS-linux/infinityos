// SPDX-License-Identifier: GPL-3.0-or-later
import Gdk from 'gi://Gdk?version=4.0';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Gtk from 'gi://Gtk?version=4.0';
import * as DBusUtils from './dbusUtils.js';

// Nautilus acknowledges the request before it starts transferring files. Wait
// for a corresponding entry to arrive, including a temporary file renamed into
// place on overwrite. A batch produces one animation even on a busy folder.
export function watchFolderArrival(folder, files, onArrival) {
    const names = new Set(files.map(file => file.get_basename()));
    const monitor = folder.monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, null);
    const cancellable = new Gio.Cancellable();
    let expiry = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 60, () => {
        expiry = 0;
        stop();
        return GLib.SOURCE_REMOVE;
    });
    function stop() {
        cancellable.cancel();
        monitor.cancel();
        if (expiry) {
            GLib.source_remove(expiry);
            expiry = 0;
        }
    }
    monitor.connect('changed', (_, file, other, event) => {
        const events = Gio.FileMonitorEvent;
        if (![events.CREATED, events.MOVED_IN, events.RENAMED, events.CHANGES_DONE_HINT].includes(event))
            return;
        const entry = event === events.RENAMED ? other : file;
        if (!entry || !names.has(entry.get_basename()))
            return;
        entry.query_info_async('standard::icon', Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS,
            GLib.PRIORITY_DEFAULT, cancellable, (source, result) => {
                let info;
                try {
                    info = source.query_info_finish(result);
                } catch {
                    return;
                }
                if (!cancellable.is_cancelled()) {
                    stop();
                    onArrival(info.get_icon()?.to_string() || 'text-x-generic');
                }
            });
    });
    return stop;
}

export function transferToFolder(dropInfo, folder, onArrival, onRejected = null) {
    const uris = dropInfo.filelist;
    if (!uris.length)
        return;
    let stop;
    let icon;
    let accepted = false;
    function playIfReady() {
        if (accepted && icon)
            onArrival(icon);
    }
    if (Gtk.Settings.get_default().gtk_enable_animations) {
        try {
            stop = watchFolderArrival(folder, uris.map(uri => Gio.File.new_for_uri(uri)), arrived => {
                icon = arrived;
                playIfReady();
            });
        } catch (error) {
            console.debug('Folder drop feedback unavailable: ' + error.message);
        }
    }
    function acknowledged(_, error) {
        if (error) {
            stop?.();
            onRejected?.();
            return;
        }
        accepted = true;
        playIfReady();
    }
    const operations = DBusUtils.RemoteFileOperations;
    try {
        if (dropInfo.action === Gdk.DragAction.MOVE)
            operations.MoveURIsRemote(uris, folder.get_uri(), acknowledged);
        else
            operations.CopyURIsRemote(uris, folder.get_uri(), acknowledged);
    } catch (error) {
        stop?.();
        throw error;
    }
}

export function showFolderDrop(x, y, size, icon, dock = false) {
    DBusUtils.extensionControl.activate_action('folderDrop',
        new GLib.Variant('(iiisb)', [Math.round(x), Math.round(y), Math.round(size), icon, dock]));
}
