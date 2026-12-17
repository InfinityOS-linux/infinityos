// SPDX-License-Identifier: GPL-3.0-only
// Run only on a disposable Wayland display.
import Gtk from 'gi://Gtk?version=4.0';
import Gdk from 'gi://Gdk?version=4.0';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Graphene from 'gi://Graphene';
import {FolderPicture, drawFolder, holdFolder} from '../root/usr/share/gnome-shell/extensions/ding@rastersoft.com/app/folderPicture.js';
import {placeIconMenu} from '../root/usr/share/gnome-shell/extensions/ding@rastersoft.com/app/pointerMenu.js';

Gtk.init();
const check = (ok, message) => { if (!ok) throw new Error(message); };
const wait = ms => new Promise(resolve => GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
    resolve();
    return GLib.SOURCE_REMOVE;
}));
const settings = Gtk.Settings.get_default();
settings.gtk_enable_animations = true;
const grid = new Gtk.Fixed();
const window = new Gtk.Window({child: grid, decorated: false, default_width: 900, default_height: 600});
const folder = Gio.File.new_for_uri(import.meta.url).get_parent().get_parent()
    .resolve_relative_path('root/usr/share/infinityos/folder-icons');
const picture = () => {
    const icon = new FolderPicture({can_shrink: false});
    icon.trackFolder('file:///test');
    icon.set_paintable(Gtk.IconPaintable.new_for_file(folder.get_child('folder.svg'), 64, 1));
    grid.put(icon, 0, 0);
    return icon;
};
let icon = picture();
window.present();
await wait(400);

const files = folder.enumerate_children('standard::name', Gio.FileQueryInfoFlags.NONE, null);
let count = 0;
for (let info; (info = files.next_file(null));) {
    if (!/^(folder|user-).*\.svg$/.test(info.get_name()))
        continue;
    const paintable = Gtk.IconPaintable.new_for_file(files.get_child(info), 64, 1);
    const snapshot = Gtk.Snapshot.new();
    drawFolder(snapshot, paintable, 64, 1);
    const texture = window.get_renderer().render_texture(snapshot.to_node(), new Graphene.Rect().init(0, 0, 64, 64));
    check(texture.get_width() === 64, 'folder render failed: ' + info.get_name());
    count++;
}
files.close(null);
check(count >= 22, 'missing folder artwork');

icon.setDragHover(true);
await wait(360);
check(icon._progress === 1 && !icon._tick, 'hover did not settle open');
icon.setDragHover(false);
await wait(380);
check(icon._progress === 0 && !icon._tick, 'drag leave did not close');
const rejectEarlierDrop = holdFolder('file:///test', 1500);
holdFolder('file:///test', 600);
rejectEarlierDrop();
await wait(300);
check(icon._progress === 1, 'drop did not open folder');
grid.remove(icon);
icon = picture();
await wait(80);
check(icon._progress === 1, 'desktop refresh lost drop feedback');
await wait(680);
check(icon._progress === 0 && !icon._tick, 'folder stayed open after drop');
settings.gtk_enable_animations = false;
icon.setDragHover(true);
holdFolder('file:///test', 300);
check(icon._progress === 0 && !icon._tick, 'ignored reduced motion');
icon.setDragHover(false);

const model = new Gio.Menu();
for (let i = 0; i < 6; i++)
    model.append('Test menu item ' + i, 'app.test');
const width = grid.get_width();
const height = grid.get_height();
for (const x of [40, width - 40]) {
    for (const y of [40, height - 40]) {
        grid.move(icon, x - 24, y - 28);
        await wait(100);
        const menu = Gtk.PopoverMenu.new_from_model_full(model, Gtk.PopoverMenuFlags.NESTED);
        menu.add_css_class('desktopmenu');
        menu.add_css_class('fileitemmenu');
        check(placeIconMenu(menu, {container: icon, grid: {_container: grid}}, 24, 28), 'no anchor');
        menu.popup();
        await wait(200);
        const surface = menu.get_surface();
        const left = surface.get_position_x(), top = surface.get_position_y();
        const right = left + surface.get_width(), bottom = top + surface.get_height();
        check(menu.get_mapped() && !menu.has_css_class('menu-enter'), 'reduced-motion menu failed');
        check(Math.min(Math.abs(left - x), Math.abs(right - x)) < 24 &&
            Math.min(Math.abs(top - y), Math.abs(bottom - y)) < 24,
        `menu at ${left},${top}–${right},${bottom} missed pointer ${x},${y}`);
        menu.popdown();
        grid.remove(menu);
    }
}
window.destroy();
print(`Verified ${count} folder variants, hover, drop, reduced motion and four menu corners`);
