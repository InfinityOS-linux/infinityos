import assert from 'node:assert/strict';
import {test} from 'node:test';
import {windowTarget} from '../root/usr/share/gnome-shell/extensions/dash2dock-animated@infinityos.org/window-target.mjs';

const app = {};
const win = {get_monitor: () => 1};
function dock(index, left, top) {
    const item = {
        visible: true, _icon: {}, _appwell: {visible: true, app},
        get_transformed_position: () => [left + 20, top + 50],
        get_transformed_size: () => [44, 40],
    };
    item._renderer = {visible: true, _icon: item._icon, _dockCenter: [100, 550], _dockSize: 64};
    return {
        _monitorIndex: index, _monitor: {x: left, y: top, width: 800, height: 600},
        _edge_distance: 10, _position: 'bottom',
        dash: {_box: {get_children: () => [item]}, translationX: 0, translationY: -10},
        renderArea: {get_transformed_position: () => [left, top]},
        item,
    };
}

test('prefer the window monitor and follow the actual icon center and zoom on restore', () => {
    const primary = dock(0, 0, 0);
    const second = dock(1, -800, 100);
    const docks = [primary, second];
    assert.deepEqual(windowTarget(docks, win, app), {x: -732, y: 618, width: 64, height: 64});
    second.item._renderer._dockCenter = [225, 512];
    second.item._renderer._dockSize = 84;
    assert.deepEqual(windowTarget(docks, win, app), {x: -617, y: 570, width: 84, height: 84});
    assert.deepEqual(windowTarget([primary], win, app), {x: 68, y: 518, width: 64, height: 64});
});

test('hidden docks target the revealed position at all four edges', () => {
    const d = dock(1, 0, 0);
    d._hidden = true;
    for (const [edge, x, y, tx, ty, expectedX, expectedY] of [
        ['bottom', 400, 640, 0, 80, 368, 518],
        ['top', 400, -40, 0, -80, 368, 18],
        ['right', 840, 300, 80, 0, 718, 268],
        ['left', -40, 300, -80, 0, 18, 268],
    ]) {
        d._position = edge;
        d.item._renderer._dockCenter = [x, y];
        Object.assign(d.dash, {translationX: tx, translationY: ty});
        assert.deepEqual(windowTarget([d], win, app),
            {x: expectedX, y: expectedY, width: 64, height: 64}, edge);
    }
});

test('ignore unrelated icons and stale renderers, including custom launchers with no windows', () => {
    const d = dock(1, 0, 0);
    d.item._appwell.app = {get_windows: () => null};
    assert.equal(windowTarget([d], win, app), null);
    d.item._appwell.app = {get_windows: () => [win]};
    d.item._renderer._icon = {};
    assert.deepEqual(windowTarget([d], win, null), {x: 22, y: 50, width: 40, height: 40});
    d.item.visible = false;
    assert.equal(windowTarget([d], win, app), null);
    d.item.visible = true;
    d.item.get_transformed_size = () => [0, 0];
    assert.equal(windowTarget([d], win, app), null);
});
