import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';

const read = path => readFileSync(new URL('../root/usr/share/' + path, import.meta.url), 'utf8');
const tiling = path => read('gnome-shell/extensions/tilingshell@ferrarodomenico.com/' + path);
const ui = tiling('utils/ui.js');
const utils = tiling('components/layout/TileUtils.js');
const edges = tiling('components/tilingsystem/edgeTilingManager.js');

// Mtk.Rectangle stores integers even when a property is assigned after creation.
function buildRectangle(values = {}) {
    const rect = new Proxy({}, {
        set(target, key, value) { target[key] = Math.trunc(value); return true; },
    });
    return Object.assign(rect, {x: 0, y: 0, width: 0, height: 0}, values);
}

const Settings = {bind() {}, EDGE_TILING_MODE: 'default', EDGE_TILING_OFFSET: 16, TOP_EDGE_MAXIMIZE: true};
const {TileUtils, Edge} = vm.runInNewContext([
    ui.slice(ui.indexOf('const isPointInsideRect'), ui.indexOf('const isTileOnContainerBorder')),
    utils.slice(utils.indexOf('class TileUtils'), utils.indexOf('export {')),
    edges.slice(edges.indexOf('const TOP_EDGE_TILING_OFFSET'), edges.indexOf('registerGObjectClass(_Edge')),
    '({TileUtils, Edge: _EdgeTilingManager})',
].join('\n'), {
    buildRectangle, GObject: {Object: class {}}, logger() {},
    Settings,
    EdgeTilingMode: {DEFAULT: 'default', ADAPTIVE: 'adaptive', GRANULAR: 'granular'},
});

test('InfinityOS enables glass and top-edge maximise with zero tile gaps', () => {
    const defaults = read('infinityos/gnome-defaults').split('[org/gnome/shell/extensions/tilingshell]\n')[1].split('\n[')[0];
    assert.match(defaults, /^enable-blur-snap-assistant=true$/m);
    assert.match(defaults, /^top-edge-maximize=true$/m);
    assert.match(defaults, /^inner-gaps=uint32 0$/m);
    assert.match(defaults, /^outer-gaps=uint32 0$/m);
});

for (const area of [{x: 0, y: 32, width: 3440, height: 1408}, {x: -1281, y: -25, width: 1281, height: 769}]) {
    const {x, y, width, height} = area;
    test('edge snaps and corners share a divider at width ' + width, () => {
        function snap(px, py) {
            const edge = new Edge(area);
            edge.quarterActivationPercentage = 20;
            const result = edge.startEdgeTiling({x: px, y: py});
            assert.ok(result.changed);
            return result.rect;
        }
        const left = snap(x, y + 300);
        const right = snap(x + width - 1, y + 300);
        assert.equal(left.x, x);
        assert.equal(left.x + left.width, right.x);
        assert.equal(right.x + right.width, x + width);
        for (const half of [left, right]) {
            const px = half === left ? x : x + width - 1;
            const first = snap(px, y + 1);
            const last = snap(px, y + height - 1);
            assert.equal(first.y, y);
            assert.equal(first.y + first.height, last.y);
            assert.equal(last.y + last.height, y + height);
            for (const corner of [first, last]) {
                assert.equal(corner.x, half.x);
                assert.equal(corner.width, half.width);
            }
        }
    });
    test('snap assistant rows and columns cover the work area at width ' + width, () => {
        for (const n of [2, 3, 4]) {
            let right = x, bottom = y;
            for (let i = 0; i < n; i++) {
                const r = TileUtils.apply_props({x: i/n, y: i/n, width: 1/n, height: 1/n}, area);
                assert.equal(r.x, right);
                assert.equal(r.y, bottom);
                right += r.width;
                bottom += r.height;
            }
            assert.equal(right, x + width);
            assert.equal(bottom, y + height);
        }
    });
}

test('only the top centre uses the extra space above the picker', () => {
    const edge = new Edge({x: -1200, y: 32, width: 1200, height: 900});
    edge.quarterActivationPercentage = 20;
    const point = {x: -600, y: 87};
    assert.equal(edge.canActivateEdgeTiling(point, 56), true);
    assert.equal(edge.canActivateEdgeTiling({...point, y: 88}, 56), false);
    assert.equal(edge.canActivateEdgeTiling({...point, x: -1100}, 56), false);
    assert.equal(edge.canActivateEdgeTiling(point), false);
    edge.startEdgeTiling(point);
    assert.equal(edge.needMaximize(), true);
    Settings.TOP_EDGE_MAXIMIZE = false;
    try {
        assert.equal(edge.canActivateEdgeTiling(point, 56), false);
        assert.equal(edge.needMaximize(), false);
        assert.equal(edge.canActivateEdgeTiling({...point, y: 33}, 56), true);
    } finally {
        Settings.TOP_EDGE_MAXIMIZE = true;
    }
});
