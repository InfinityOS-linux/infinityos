// Exercise the same native GTK drag source and file formats used by the fan.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Gtk from 'gi://Gtk?version=4.0';
import Gdk from 'gi://Gdk?version=4.0';
import {registerDockFileSource} from '../root/usr/share/gnome-shell/extensions/ding@rastersoft.com/app/dockFileSource.js';

function check(value, message) {
    if (!value) throw new Error(message);
}

const app = new Gtk.Application({flags: Gio.ApplicationFlags.NON_UNIQUE});
app.register(null);
registerDockFileSource(app);
const id = GLib.uuid_string_random();
const send = (token, rows) =>
    app.activate_action('dock-file-source', new GLib.Variant('(sa(iiiiss))', [token, rows]));
const path = '/tmp/Downloads/a #1 ü.txt';
send(id, [[-200, 200, 155, 48, path, 'text-x-generic'],
    [-210, 135, 174, 48, '/tmp/Downloads/b', 'folder']]);
const [window] = app.get_windows();
check(window?.title === 'File drag -210,135@!T', 'wrong source origin on left monitor');
const row = window.get_child().get_first_child();
const controllers = row.observe_controllers();
const source = Array.from({length: controllers.get_n_items()}, (_, i) => controllers.get_item(i))
    .find(controller => controller instanceof Gtk.DragSource);
check(source?.actions === (Gdk.DragAction.COPY | Gdk.DragAction.MOVE), 'missing copy or move');
const provider = source.emit('prepare', 20, 20);
const formats = provider.ref_formats();
check(formats.contain_gtype(Gdk.FileList.$gtype), 'missing native file list');
check(!formats.contain_mime_type('x-special/ding-icon-list'), 'desktop will try to reposition an icon');
const output = Gio.MemoryOutputStream.new_resizable();
Gio._promisify(Gdk.ContentProvider.prototype, 'write_mime_type_async', 'write_mime_type_finish');
await provider.write_mime_type_async('text/uri-list', output, GLib.PRIORITY_DEFAULT, null);
output.close(null);
const data = new TextDecoder().decode(output.steal_as_bytes().get_data());
check(data === Gio.File.new_for_path(path).get_uri() + '\r\n', 'lost filename or encoded a different row');
send(GLib.uuid_string_random(), []);
check(app.get_windows().length === 1, 'stale cleanup closed the new fan');
send(id, []);
check(!app.get_windows().length, 'drag surface left behind');
print('Downloads drag source passed');
