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
