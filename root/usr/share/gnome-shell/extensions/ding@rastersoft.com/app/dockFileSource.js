// SPDX-License-Identifier: GPL-3.0-or-later
import Cairo from 'cairo';
import Gdk from 'gi://Gdk?version=4.0';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Gtk from 'gi://Gtk?version=4.0';

// Wayland requires the client starting a drag to own the original press.
// Use one input surface for the visible rows, leaving the artwork in Shell.
export function registerDockFileSource(app) {
    let current = null;
    const action = Gio.SimpleAction.new_stateful('dock-file-source',
        new GLib.VariantType('(sa(iiiiss))'), new GLib.Variant('s', ''));
    action.connect('activate', (_, param) => {
        const [id, rows] = param.deepUnpack();
        if (!rows.length) {
            if (current?.id === id)
                current.close();
            return;
        }
        if (!GLib.uuid_string_is_valid(id) || rows.length > 32 ||
            rows.some(([, , w, h, path]) => w <= 0 || h <= 0 || !GLib.path_is_absolute(path)))
            return;
        const x = Math.min(...rows.map(row => row[0]));
        const y = Math.min(...rows.map(row => row[1]));
        const width = Math.max(...rows.map(([left, , w]) => left + w)) - x;
        const height = Math.max(...rows.map(([, top, , h]) => top + h)) - y;
        if (width > 4096 || height > 8192)
            return;
        current?.close();
        const window = new Gtk.Window({application: app, title: `File drag ${x},${y}@!T`,
            decorated: false, resizable: false, focusable: false,
            default_width: width, default_height: height});
        window.add_css_class('infinity-bin-target');
        const fixed = new Gtk.Fixed();
        window.set_child(fixed);
        const region = new Cairo.Region();
        let dragging = false;
        const close = () => {
            if (current?.id === id)
                current = null;
            if (dragging)
                window.get_surface()?.set_input_region(new Cairo.Region());
            else
                window.destroy();
        };
        current = {id, close};
        for (const [left, top, w, h, path, icon] of rows) {
            region.unionRectangle({x: left - x, y: top - y, width: w, height: h});
            const row = new Gtk.Box({width_request: w, height_request: h});
            fixed.put(row, left - x, top - y);
            const file = Gio.File.new_for_path(path);
            const source = new Gtk.DragSource({actions: Gdk.DragAction.COPY | Gdk.DragAction.MOVE});
            row.add_controller(source);
            source.connect('prepare', () => {
                const paintable = Gtk.IconTheme.get_for_display(row.get_display()).lookup_icon(
                    icon || 'text-x-generic', null, 40, row.get_scale_factor(), Gtk.TextDirection.NONE, 0);
                source.set_icon(paintable, 20, 20);
                // Do not advertise DING's private desktop-reposition format.
                const uris = new TextEncoder().encode(file.get_uri() + '\r\n');
                return Gdk.ContentProvider.new_union([
                    Gdk.ContentProvider.new_for_bytes('text/uri-list', uris),
                    Gdk.ContentProvider.new_for_value(Gdk.FileList.new_from_list([file])),
                ]);
            });
            source.connect('drag-begin', () => {
                dragging = true;
                action.set_state(new GLib.Variant('s', id));
                // Keep the source alive for the drop, but expose targets underneath.
                close();
            });
            source.connect('drag-end', () => {
                dragging = false;
                close();
            });
            const click = new Gtk.GestureClick({button: Gdk.BUTTON_PRIMARY});
            row.add_controller(click);
            click.connect('released', (_gesture, count, px, py) => {
                if (dragging || !count || !row.contains(px, py) || current?.id !== id)
                    return;
                action.set_state(new GLib.Variant('s', id));
                Gio.AppInfo.launch_default_for_uri_async(file.get_uri(), row.get_display().get_app_launch_context(),
                    null, (_app, result) => {
                        try { Gio.AppInfo.launch_default_for_uri_finish(result); }
                        catch (error) { console.error(error); }
                    });
                close();
            });
        }
        window.connect('map', () => window.get_surface().set_input_region(region));
        window.set_visible(true);
    });
    app.add_action(action);
}
