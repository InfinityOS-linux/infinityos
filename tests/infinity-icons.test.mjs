import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const read = p => readFileSync(new URL('../' + p, import.meta.url), 'utf8');
const ding = 'root/usr/share/gnome-shell/extensions/ding@rastersoft.com/';

test('desktop special folders keep ordinary, non-directory and custom icon fallbacks', () => {
    const source = read(ding + 'app/desktopIconItem.js');
    const method = source.match(/    _getDefaultIcon\(\) \{[\s\S]*?\n    \}/)[0];
    const env = {
        Gtk: {Settings: {get_default: () => ({gtk_icon_theme_name: env.theme})}},
        Gio: {ThemedIcon: {new_with_default_fallbacks: n => n}},
        Enums: {FileType: {NONE: 0, EXTERNAL_DRIVE: 1}}, theme: 'InfinityIcons',
    };
    const get = vm.runInNewContext('({' + method + '})._getDefaultIcon', env);
    const item = {_fileExtra: 0, _isDirectory: true, _fileInfo: {get_icon: () => 'original'}};
    for (const [fileName, icon] of [['RAMDrive', 'folder-ramdrive'], ['My Data', 'folder-my-data'],
        ['Saved Files', 'folder-saved-files'], ['Other', 'original']]) {
        assert.equal(get.call({...item, fileName}), icon);
        assert.equal(get.call({...item, fileName, _isDirectory: false}), 'original');
    }
    env.theme = 'another-theme';
    assert.equal(get.call({...item, fileName: 'RAMDrive'}), 'original');
    assert.ok(source.indexOf('metadata::custom-icon') < source.indexOf('this._getDefaultIcon()'));
});

test('shell, desktop, Files and image defaults use the same icon theme', () => {
    for (const file of ['app/binPicture.js', 'dockBin.js', 'binPoof.js'])
        assert.match(read(ding + file), /'InfinityIcons'/);
    assert.match(read('packages/nautilus/folder-motion.patch'), /\/InfinityIcons\/places\//);
    assert.match(read('root/usr/share/infinityos/gnome-defaults'), /icon-theme='InfinityIcons'/);
    for (const file of ['app/binPicture.js', 'dockBinMotion.js'])
        assert.match(read(ding + file), /drawBin\(cr,/);
    assert.match(read(ding + 'binMotion.js'), /'org.infinityos.Trash',\s*'Emptied'/);
});

test('Files opens nested folders and keeps hover, drop and reduced-motion handling', () => {
    const patch = read('packages/nautilus/folder-motion.patch');
    assert.match(patch, /!self->zoom_back && nautilus_folder_face_capture/);
    assert.match(patch, /nautilus_folder_face_draw \(&self->zoom_face, snapshot, self->zoom_open/);
    assert.match(patch, /nautilus_folder_face_draw \(&priv->face, snapshot, priv->open, priv->drop/);
    assert.match(patch, /!adw_get_enable_animations \(widget\)/);
    assert.match(patch, /GRAPHENE_RECT_INIT \(5, 21, 54, 35\)/);
    assert.match(read(ding + 'app/folderPicture.js'), /rect\(5, 21, 54, 35\)/);
});

test('Files paints the fully open folder before it starts the zoom clock', () => {
    const patch = read('packages/nautilus/folder-motion.patch');
    const start = patch.indexOf('if (self->zoom_face.icon != NULL && self->zoom_open < 1.0f');
    const wait = patch.indexOf('if (self->zoom_started == 0 && self->transition_timeout_id != 0)');
    assert.ok(start >= 0 && start < wait, 'the cover must move while the directory loads');
    const opening = patch.slice(start, wait).replace(/^\+/gm, '');
    assert.match(opening, /adw_get_enable_animations \(widget\)/);
    assert.match(opening, /now - self->cover_started/);
    assert.match(opening, /self->zoom_open = [^;]+;\s*gtk_widget_queue_draw \(widget\);\s*return G_SOURCE_CONTINUE;/);
    assert.doesNotMatch(opening, /self->zoom_(started|progress)\s*=/);
    assert.match(patch, /self->cover_started = 0;/);
});
