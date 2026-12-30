// SPDX-License-Identifier: GPL-3.0-or-later
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';

const dir = '../root/usr/share/gnome-shell/extensions/wack-shell@rinzler69-wastaken.github.com/gameOverlay/';
const source = readFileSync(new URL(dir + 'overlay.js', import.meta.url), 'utf8')
    .replace(/^import .*;$/gm, '').replace('export class GameOverlay', 'class GameOverlay');

function fixture(animate = true) {
    const requests = [], slides = [], hints = [];
    const Overlay = vm.runInNewContext(source + '\nGameOverlay', {
        unbound: {}, text() {}, motionEnabled: () => animate,
        request: (_dir, args, reply) => requests.push({args, reply}),
        revealTab: (_page, direction) => { if (animate) slides.push(direction); },
    });
    const overlay = Object.assign(Object.create(Overlay.prototype), {
        _root: {}, _panel: {}, _grab: {}, _tab: 'Performance', _prefs: {},
        _tabs: Object.fromEntries(['Performance', 'Recording', 'LSFG'].map(k => [k, {set_style_class_name() {}}])),
        _page: {opacity: 255, destroy_all_children() {}, remove_all_transitions() {}, ease(opts) { hints.push(opts); }},
        _notice: {hide() {}}, _bindings: {leave() {}},
        _performance() {}, _layout() {}, _refresh() {},
    });
    return {overlay, requests, slides, hints};
}

test('an immediate switch waits for encoders and slides in the completed page only once', () => {
    const {overlay, requests, slides, hints} = fixture();
    overlay._probe();
    overlay._select('Recording');
    assert.equal(requests.length, 1);
    assert.deepEqual(slides, []);
    assert.equal(overlay._page.opacity, 0);
    assert.ok(hints[0].delay > 0);
    requests[0].reply({encoders: {}});
    assert.deepEqual(slides, [1]);
    overlay._select('Recording');
    assert.deepEqual(slides, [1]);
});

test('late results cannot change the active tab or populate a reopened overlay', () => {
    const {overlay, requests, slides} = fixture();
    overlay._select('Recording');
    overlay._select('Performance');
    requests[0].reply({encoders: {x264enc: 'H.264'}});
    assert.equal(overlay._tab, 'Performance');
    assert.deepEqual(slides, [-1]);
    assert.equal(overlay._prefs.encoder, undefined);
    overlay._caps = null;
    overlay._probe();
    overlay._loadProfile(0);
    overlay._root = {};
    requests[1].reply({encoders: {}});
    requests[2].reply({steam: true});
    assert.equal(overlay._caps, null);
    assert.equal(overlay._profile, undefined);
});

test('reduced motion keeps loading hints visible and skips the entrance', () => {
    const {overlay, requests, hints, slides} = fixture(false);
    overlay._select('Recording');
    assert.equal(overlay._page.opacity, 255);
    requests[0].reply({encoders: {}});
    assert.deepEqual(hints, []);
    assert.deepEqual(slides, []);
    assert.equal(overlay._pendingDirection, null);
});

test('Pin releases the grab and controller, keeps the live panel, and closes without another wave', () => {
    const calls = [];
    const events = {};
    const top = {};
    const root = {
        mapped: true,
        connect(name, callback) { events[name] = callback; },
        destroy() { events.destroy(); calls.push('destroy'); },
    };
    const Overlay = vm.runInNewContext(source + '\nGameOverlay', {
        unbound: {}, motionEnabled: () => true,
        global: {top_window_group: top, compositor: {
            disable_unredirect: () => calls.push('hold'),
            enable_unredirect: () => calls.push('release'),
        }},
        Main: {
            popModal: () => calls.push('pop'),
            layoutManager: {untrackChrome: a => assert.equal(a, root)},
            uiGroup: {set_child_above_sibling(a, sibling) {
                assert.equal(a, root);
                assert.equal(sibling, top);
            }},
        },
        Shell: {util_set_hidden_from_pick: (a, v) => { assert.equal(a, root); assert.ok(v); }},
    });
    const overlay = Object.assign(Object.create(Overlay.prototype), {
        _root: root, _panel: {}, _grab: {}, _pinned: true, _timer: 123,
        _motion: {pin: () => calls.push('pin')},
        _bindings: {cancel() {}}, _footer: {hide() {}}, _pinHint: {show() {}},
        _controller: {destroy: () => calls.push('pad')},
        _retirePage() {}, _syncHud() {}, _retire: () => calls.push('stop'),
    });
    overlay._pinPanel();
    overlay._pinPanel();
    assert.equal(overlay._timer, 123);
    assert.ok(overlay._panel && overlay._floating && !overlay._pinned && !overlay._grab);
    for (const mapped of [true, false, false, true]) {
        root.mapped = mapped;
        events['notify::mapped']();
    }
    overlay.toggle();
    assert.deepEqual(calls, ['pad', 'pin', 'hold', 'pop', 'release', 'hold', 'release', 'destroy', 'stop']);
    assert.ok(!overlay._panel && !overlay._floating);
});

test('resolution changes reflow both pins on the game monitor without taking a new grab', () => {
    const monitor = {index: 1, x: 1920, y: 0, width: 1280, height: 720};
    const layoutManager = {monitors: [{index: 0}, monitor]};
    const Overlay = vm.runInNewContext(source + '\nGameOverlay', {
        unbound: {}, Main: {layoutManager}, displayMode() {},
    });
    const calls = [];
    const overlay = Object.assign(Object.create(Overlay.prototype), {
        _floating: true, _motion: {}, _window: {get_monitor: () => 1},
        _root: {
            set_position: (x, y) => calls.push([x, y]),
            set_size: (w, h) => calls.push([w, h]),
        },
        _layout: () => calls.push('panel'), _syncHud: () => calls.push('mini'),
    });
    overlay._monitorsChanged();
    assert.equal(overlay._monitor, monitor);
    assert.equal(overlay._motion.monitor, monitor);
    overlay._floating = false;
    overlay._pinned = true;
    overlay._monitorsChanged();
    assert.deepEqual(calls, [[1920, 0], [1280, 720], 'panel', 'mini']);
});
