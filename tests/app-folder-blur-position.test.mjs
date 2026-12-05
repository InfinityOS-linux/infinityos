import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';

const source = readFileSync(new URL('../vendor/gnome-shell/fedora-45/usr/share/gnome-shell/extensions/blur-my-shell@aunetx/components/appfolders.js', import.meta.url), 'utf8')
    .replace(/^import .*;\n/gm, '').replace('export const AppFoldersBlur', 'const AppFoldersBlur');

test('folder blur leaves V-Shell placement in charge of the opening and closing animations', () => {
    const zoomIn = () => {};
    const zoomOut = () => {};
    const listeners = new Map();
    const animations = [];
    const dialogPrototype = {_zoomAndFadeIn() {}, _zoomAndFadeOut() {}};
    const dialog = Object.assign(Object.create(dialogPrototype), {
        _viewBox: {remove_style_class_name() {}},
        add_effect(effect) { this.effect = effect; },
        get_effect() { return this.effect; },
        remove_effect_by_name() { delete this.effect; },
        remove_transition() {},
        ease_property(...args) { animations.push(args); },
    });
    const icon = {_dialog: dialog, _ensureFolderDialog() {}};
    const appDisplay = {_folderIcons: [icon]};
    const AppFoldersBlur = vm.runInNewContext(`${source}\nAppFoldersBlur`, {
        Main: {overview: {_overview: {controls: {_appDisplay: appDisplay}}}},
        Shell: {
            BlurEffect: class { set() {} },
            BlurMode: {BACKGROUND: 0},
        },
        Clutter: {AnimationMode: {EASE_OUT_QUAD: 0, EASE_IN_QUAD: 1}},
        PaintSignals: class { disconnect_all() {} },
    });
    const blur = new AppFoldersBlur({
        connect(actor, signal, handler) {
            if (actor === dialog) {
                assert.equal(listeners.has(signal), false);
                listeners.set(signal, handler);
            }
        },
        disconnect_all() { listeners.clear(); },
    }, {appfolder: {SIGMA: 12, BRIGHTNESS: 0.6, STYLE_DIALOGS: 0}});

    blur.enable();
    // V-Shell can load after Blur My Shell has already added the effect.
    dialogPrototype._zoomAndFadeIn = zoomIn;
    dialogPrototype._zoomAndFadeOut = zoomOut;
    blur.blur_appfolders();
    assert.equal(dialog._zoomAndFadeIn, zoomIn);
    assert.equal(dialog._zoomAndFadeOut, zoomOut);

    const onOpenStateChanged = listeners.get('open-state-changed');
    onOpenStateChanged(dialog, true);
    onOpenStateChanged(dialog, false);
    assert.deepEqual(animations.map(([property, target]) => [property, target]), [
        ['@effects.appfolder-blur.radius', 24],
        ['@effects.appfolder-blur.brightness', 0.6],
        ['@effects.appfolder-blur.radius', 0],
        ['@effects.appfolder-blur.brightness', 1],
    ]);

    blur.disable();
    assert.equal(listeners.size, 0);
    assert.equal(dialog.effect, undefined);
    assert.equal(dialog._zoomAndFadeIn, zoomIn);
    assert.equal(dialog._zoomAndFadeOut, zoomOut);
});
