import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import { test } from 'node:test';

import { PopupBlurTargets } from '../vendor/gnome-shell/fedora-45/usr/share/gnome-shell/extensions/blur-my-shell@aunetx/components/popup/targets.js';

test('popup blur skips Snap Assistant without affecting other menus', () => {
    const finder = new PopupBlurTargets({
        is_internal_actor: () => false,
        watch_actor: () => true,
    });
    const targets = finder.create_targets();
    finder.add(targets, { has_style_class_name: name => name === 'snap-assistant' });
    assert.equal(targets.actors.length, 0);

    const menu = { has_style_class_name: name => name === 'popup-menu-content' };
    finder.add(targets, menu);
    assert.deepEqual(targets.actors, [menu]);
});

test('crossing a tile cancels its preview, while a quick drop selects it immediately', () => {
    const source = readFileSync(new URL('../root/usr/share/gnome-shell/extensions/tilingshell@ferrarodomenico.com/components/snapassist/snapAssist.js', import.meta.url), 'utf8');
    const events = [];
    let pending;
    const Content = vm.runInNewContext(source.slice(source.indexOf('const SNAP_ASSIST_SIGNAL'),
        source.indexOf('registerGObjectClass(_SnapAssistContent')) + '\n_SnapAssistContent', {
        St: {BoxLayout: class {}},
        Clutter: {AnimationMode: {}, TextDirection: {RTL: 1}},
        GLib: {
            timeout_add(_, ms, f) { assert.equal(ms, 120); pending = f; return 1; },
            Source: {remove() { pending = undefined; }},
        },
        Tile: class {},
        getScalingFactorOf: () => [false, 1],
    });
    const tile = {tile: {width: 1}, set_hover(value) { this.hover = value; }};
    const picker = Object.assign(Object.create(Content.prototype), {
        _snapAssistantThreshold: 54, _previewTimer: 0,
        _container: {x: 0, y: 32, width: 1000, emit: (_, __, id) => events.push(id)},
        _snapAssistLayouts: [{layout: {id: 'main'}, width: 57, height: 34,
            getTileBelow: (x, y) => x >= 0 && x < 57 && y >= 0 && y < 34 ? tile : undefined}],
        _layoutSpacing: 16, width: 89, height: 58, x: 456,
        get_text_direction: () => 0, open() { this._showing = true; }, ease() {},
    });
    const over = {x: 500, y: 114};
    picker.onMovingWindow(over);
    assert.ok(tile.hover && pending);
    assert.deepEqual(events, []);
    picker.close();
    assert.equal(tile.hover, false);
    assert.equal(pending, undefined);
    picker.onMovingWindow(over);
    picker.commitPreview();
    assert.deepEqual(events, ['main']);
    assert.equal(pending, undefined);
    picker.onMovingWindow({x: 500, y: 65});
    assert.deepEqual(events, ['main', '']);
    picker.onMovingWindow(over);
    pending();
    assert.deepEqual(events, ['main', '', 'main']);
});
