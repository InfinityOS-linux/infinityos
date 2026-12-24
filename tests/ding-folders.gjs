// SPDX-License-Identifier: GPL-3.0-only
// Run only on a disposable Wayland display.
import Gtk from 'gi://Gtk?version=4.0';
import Gdk from 'gi://Gdk?version=4.0';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Graphene from 'gi://Graphene';
import {BinPicture, droppedInBin} from '../root/usr/share/gnome-shell/extensions/ding@rastersoft.com/app/binPicture.js';
import {drawBin} from '../root/usr/share/gnome-shell/extensions/ding@rastersoft.com/binMotion.js';
import {FolderPicture, drawFolder, holdFolder} from '../root/usr/share/gnome-shell/extensions/ding@rastersoft.com/app/folderPicture.js';
import {AskRenamePopup} from '../root/usr/share/gnome-shell/extensions/ding@rastersoft.com/app/askRenamePopup.js';
import {FileItemMenu} from '../root/usr/share/gnome-shell/extensions/ding@rastersoft.com/app/fileItemMenu.js';
import {placeIconMenu} from '../root/usr/share/gnome-shell/extensions/ding@rastersoft.com/app/pointerMenu.js';

Gtk.init();
const check = (ok, message) => { if (!ok) throw new Error(message); };
const wait = ms => new Promise(resolve => GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
    resolve();
    return GLib.SOURCE_REMOVE;
}));
// Software-rendered CI can miss frames while uploading the icon textures.
// Check the actual animation state with a deadline, not a single sample.
async function until(ready, message) {
    const deadline = GLib.get_monotonic_time() + 3000000;
    while (!ready()) {
        check(GLib.get_monotonic_time() < deadline, message);
        await wait(16);
    }
}
const settings = Gtk.Settings.get_default();
settings.gtk_enable_animations = true;
settings.gtk_icon_theme_name = 'InfinityIcons';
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
await until(() => icon.get_mapped() && icon.get_width() > 0, 'folder was not allocated');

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

// A crop starting above the hinge captures the paper twice, once on the
// moving front. Check both sides of the lip throughout the Home animation.
for (const size of [48, 64, 96]) {
    const home = Gtk.IconPaintable.new_for_file(folder.get_child('user-home.svg'), size, 1);
    for (const progress of [.25, .5, .75, 1]) {
        const snapshot = Gtk.Snapshot.new();
        drawFolder(snapshot, home, size, progress);
        const frame = window.get_renderer().render_texture(snapshot.to_node(),
            new Graphene.Rect().init(0, 0, size, size));
        const image = Gdk.pixbuf_get_from_texture(frame);
        const pixels = image.get_pixels();
        const red = (x, y) => pixels[Math.floor(y * size / 64) * image.rowstride +
            Math.floor(x * size / 64) * image.n_channels];
        const lip = 21 + 35 * .225 * progress;
        const label = `Home at ${size}px, ${progress * 100}% open`;
        for (const x of [21, 26, 38, 43]) {
            check(red(x, lip + 2) < 198, 'paper crossed the cover on ' + label);
            if (progress >= .5)
                check(red(x, lip - 2) > 160, 'paper disappeared behind the tab on ' + label);
        }
    }
}

icon.setDragHover(true);
await until(() => icon._progress === 1 && !icon._tick, 'hover did not settle open');
icon.setDragHover(false);
await until(() => icon._progress === 0 && !icon._tick, 'drag leave did not close');
const rejectEarlierDrop = holdFolder('file:///test', 1500);
holdFolder('file:///test', 1500);
rejectEarlierDrop();
await until(() => icon._progress === 1, 'drop did not open folder');
grid.remove(icon);
icon = picture();
await until(() => icon._progress === 1, 'desktop refresh lost drop feedback');
await until(() => icon._progress === 0 && !icon._tick, 'folder stayed open after drop');
// Render the same artwork used by the dock, without touching real Trash.
for (const args of [[false, 1], [true, 1], [false, 0, 170], [true, 0, null, 420], [true, 0, null, 1140]]) {
    const snapshot = new Gtk.Snapshot();
    const cr = snapshot.append_cairo(new Graphene.Rect().init(0, -24, 64, 88));
    drawBin(cr, ...args);
    cr.$dispose();
    check(snapshot.to_node(), 'missing Bin animation frame');
}
const bin = new BinPicture({width_request: 64, height_request: 64});
bin.trackBin();
grid.put(bin, 100, 100);
await until(() => bin.get_mapped(), 'Bin was not mapped');
bin.previewOpen();
await until(() => bin._open === 1, 'launch did not raise the lid');
await until(() => bin._open === 0 && !bin._tick, 'launch did not close the lid');
bin.setDragHover(true);
await until(() => bin._open === 1 && !bin._tick, 'Bin did not settle on hover');
bin.setDragHover(false);
await until(() => bin._open === 0 && !bin._tick, 'Bin stayed open after leave');
droppedInBin(false);
check(bin._tick, 'missing drop animation');
grid.remove(bin);
check(!bin._tick, 'removed Bin retained its frame callback');
settings.gtk_enable_animations = false;
grid.put(bin, 100, 100);
bin.setDragHover(true);
droppedInBin(true);
check(!bin._tick && !bin._open, 'Bin ignored reduced motion');
grid.remove(bin);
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
// GTK closes a menu before activating its item. Exercise the real GTK button
// with a local action group so this test can never empty a user's Trash.
const actions = new Gio.SimpleActionGroup();
const empty = new Gio.SimpleAction({name: 'empty-trash'});
let activations = 0;
empty.connect('activate', () => activations++);
actions.add_action(empty);
grid.insert_action_group('app', actions);
const menuOwner = Object.create(FileItemMenu.prototype);
menuOwner._createMenu = () => {
    const menu = new Gio.Menu();
    menu.append('Empty Trash', 'app.empty-trash');
    return menu;
};
function findButton(widget) {
    if (widget.get_css_name() === 'modelbutton')
        return widget;
    for (let child = widget.get_first_child(); child; child = child.get_next_sibling()) {
        const button = findButton(child);
        if (button)
            return button;
    }
    return null;
}
for (const activate of [false, true, true]) {
    const before = activations;
    menuOwner.showMenu({container: icon, grid: {_container: grid}}, 24, 28);
    const menu = menuOwner._lastMenu;
    await wait(100);
    if (activate)
        check(findButton(menu)?.activate(), 'could not activate the Trash menu item');
    else
        menu.popdown();
    await wait(300);
    check(activations === before + Number(activate), 'desktop menu lost or repeated the selected action');
    check(!menuOwner._lastMenu && !menu.get_parent(), 'closed icon menu leaked into the grid');
}
// A directory event may rebuild the file widgets while the user is typing.
const desktop = {_container: grid, coordinatesGlobalToLocal: (x, y) => [x, y]};
const item = {
    fileName: 'Example.txt', displayName: 'Example.txt', container: icon,
    relativeX: 0.1, width: 64, height: 64, grid: desktop, getCoordinates: () => [40, 40],
};
let closed = 0;
const editor = new AskRenamePopup({showPopup() {}, hidePopup() {}}, item, false, () => closed++);
editor._textArea.text = 'Draft.txt';
grid.remove(icon);
const replacement = {...item, container: picture()};
editor.updateFileItem(replacement);
await wait(100);
check(editor._popover.get_mapped() && editor._fileItem === replacement &&
    editor._textArea.text === 'Draft.txt', 'desktop refresh lost an in-progress rename');
editor.updateFileItem(null);
await wait(100);
check(closed === 1 && !editor._popover.get_parent(), 'removed file left its rename popup behind');

window.destroy();
print(`Verified ${count} folder variants, Bin hover, drop, recycling, reduced motion, four menu corners, action dispatch and rename refresh`);
