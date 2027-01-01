import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';
import * as Enums from '../root/usr/share/gnome-shell/extensions/ding@rastersoft.com/app/enums.js';
import * as MonitorLayouts from '../root/usr/share/gnome-shell/extensions/ding@rastersoft.com/app/monitorLayouts.js';

const directory = '../root/usr/share/gnome-shell/extensions/ding@rastersoft.com/app/';
const context = {
    MonitorLayouts, Enums,
    Prefs: {desktopSettings: {get_boolean: () => false}, getStartCorner: () => [false, false]},
    DesktopIconsUtil: {clamp: (value, low, high) => Math.min(high, Math.max(low, value)),
        distanceBetweenPoints: (x1, y1, x2, y2) => (x1 - x2) ** 2 + (y1 - y2) ** 2},
    imports: {gettext: {domain: () => ({gettext: text => text})}, signals: {addSignalMethods() {}}},
    GioUnix: {DesktopAppInfo: {new_from_filename: () => null}},
    Gio: {
        FileQueryInfoFlags: {NONE: 0},
        FileInfo: class {
            attributes = {};
            set_attribute_string(name, value) { this.attributes[name] = value; }
        }},
    desktopIconItem: {desktopIconItem: class {}},
    SignalManager: {SignalManager: class {}},
    Gdk: {DragAction: {MOVE: 2, COPY: 1}, ContentFormats: {new() {}}},
    Gtk: {Widget: class {}, DropTargetAsync: class { set_actions() {} set_formats() {} }}, GObject: {registerClass() {}},
    print: text => { throw new Error(text); }, console,
};
function prototype(name, filename) {
    const source = readFileSync(new URL(directory + filename, import.meta.url), 'utf8')
        .replace(/^import .*;\n/gm, '').replace('export var ', 'var ');
    return vm.runInNewContext(`${source}\n${name}.prototype`, {...context});
}
const Manager = prototype('DesktopManager', 'desktopManager.js');
context.desktopIconItem.desktopIconItem = prototype('desktopIconItem', 'desktopIconItem.js').constructor;
const File = prototype('FileItem', 'fileItem.js');
const Grid = prototype('DesktopGrid', 'desktopGrid.js');
const laptop = {x: 0, y: 0, width: 800, height: 600, scaleFactor: 1, monitorIndex: 0};
const external = {...laptop, x: 800, monitorIndex: 1};

function makeGrid(manager, area) {
    const grid = Object.create(Grid);
    Object.assign(grid, {
        _desktopManager: manager, _x: area.x, _y: area.y,
        _width: 800, _height: 600, _windowWidth: 800, _windowHeight: 600, _zoom: 1,
        _maxColumns: 8, _maxRows: 6, _elementWidth: 100, _elementHeight: 100,
        _gridStatus: Array(48).fill(false), _fileItems: {}, _container: {put() {}, remove() {}}, _paintContainer: {selectedList: null},
        _coordinatesBelongToThisGrid: (x, y) => x >= area.x && x < area.x + 800 &&
            y >= area.y && y < area.y + 600,
        coordinatesGlobalToLocal: (x, y) => [x - area.x, y - area.y],
        coordinatesLocalToGlobal: (x, y) => [x + area.x, y + area.y],
    });
    return grid;
}

function makeFile(manager, metadata, uri = 'file:///Desktop/example') {
    const item = Object.create(File);
    Object.assign(item, {
        _desktopManager: manager,
        _dropCoordinates: null, _fileExtra: 0,
        _file: {set_attributes_from_info(info) {
            metadata.writes = (metadata.writes ?? 0) + 1;
            Object.assign(metadata, info.attributes);
            metadata.legacy = metadata['metadata::nautilus-icon-position'];
        }},
        container: {},
        getCoordinates() { return [...this.actual]; },
        setCoordinates(x, y, width, height, spacing, grid) {
            this.actual = [x, y];
            this._grid = grid;
        },
    });
    item._readSavedPositions({
        get_attribute_as_string: name => (name === 'metadata::nautilus-icon-position' ?
            metadata.legacy : metadata[name]) ?? null,
    });
    Object.defineProperty(item, 'uri', {value: uri});
    return item;
}

function place(areas, metadata) {
    return placeMany(areas, [metadata])[0];
}

function placeMany(areas, records) {
    const manager = Object.create(Manager);
    manager._iconLayoutKey = MonitorLayouts.layoutKey(areas);
    manager._primaryScreen = areas[0];
    manager._desktops = areas.map(area => makeGrid(manager, area));
    const items = records.map((metadata, index) => makeFile(manager, metadata, `file:///Desktop/${index}`));
    manager._fileList = items;
    manager._placeAllFilesOnGrids();
    return items;
}

test('a selected folder yields the drop so the group can move one row and retain its layout', () => {
    const records = [{legacy: '102,102'}, {legacy: '102,202'}, {legacy: '202,202'}];
    const [top, bottom, neighbor] = placeMany([laptop], records);
    const manager = top._desktopManager;
    const grid = top._grid;
    top._isSelected = bottom._isSelected = true;
    bottom._isDirectory = neighbor._isDirectory = true;
    const drag = {};
    manager.onDragBegin(top, drag, manager.prepareDrag(top));

    function handlers(item, method) {
        const signals = {};
        item.connectSignal = (_target, signal, callback) => { signals[signal] = callback; };
        item[method]({add_controller() {}, add_css_class(name) { assert.equal(name, 'nodropborder'); }});
        return signals;
    }
    const local = {
        get_drag: () => drag,
        get_actions: () => context.Gdk.DragAction.MOVE,
        get_formats: () => ({match: () => true,
            contain_mime_type: type => type === Enums.DndTargetInfo.DING_ICON_LIST}),
        finish(action) {
            assert.equal(action, context.Gdk.DragAction.MOVE);
            manager.onDragEnd();
        },
    };
    const target = handlers(bottom, '_setDropDestination');
    assert.equal(target.accept(null, local), false);
    assert.equal(target.accept(null, {...local, get_drag: () => null}), true);
    assert.equal(handlers(neighbor, '_setDropDestination').accept(null, local), true);
    const expected = [[102, 202], [102, 302], [202, 202]];
    assert.equal(handlers(grid, 'setDropDestination').drop(null, local, 145, 245), true);
    assert.equal(manager.dragItem, null);
    assert.deepEqual([top, bottom, neighbor].map(item => item.actual), expected);
    assert.deepEqual(placeMany([laptop], records).map(item => item.actual), expected);
});

test('undocking keeps icons visible; reconnecting restores the external layout after edits and restart', () => {
    const metadata = {legacy: '1102,202'};
    assert.deepEqual(place([laptop, external], metadata).actual, [1102, 202]);
    const single = place([laptop], metadata);
    assert.ok(single.actual[0] >= 0 && single.actual[0] < laptop.width);
    assert.ok(single.actual[1] >= 0 && single.actual[1] < laptop.height);
    single.savedCoordinates = [102, 402];
    // Every place() creates new FileItems from serialized attributes, as after login.
    assert.deepEqual(place([laptop], metadata).actual, [102, 402]);
    assert.deepEqual(place([laptop, external], metadata).actual, [1102, 202]);
    assert.deepEqual(place([laptop], metadata).actual, [102, 402]);
});

test('first launch undocked preserves pre-upgrade coordinates through a move and redocking', () => {
    const metadata = {legacy: '1102,202'};
    const single = place([laptop], metadata);
    assert.ok(single.actual[0] < laptop.width);
    assert.equal(metadata[MonitorLayouts.LEGACY_POSITION_ATTRIBUTE], '1102,202');
    single.savedCoordinates = [102, 402];
    assert.equal(metadata.legacy, '102,402');
    assert.deepEqual(place([laptop, external], metadata).actual, [1102, 202]);
    assert.deepEqual(place([laptop], metadata).actual, [102, 402]);
});

test('unchanged desktop redraw does not rewrite position metadata', () => {
    const metadata = {legacy: '1102,202'};
    place([laptop, external], metadata);
    const writes = metadata.writes;
    place([laptop, external], metadata);
    assert.equal(metadata.writes, writes);
});

test('temporary grid reflow preserves a known preferred position; explicit user moves replace it', () => {
    const metadata = {legacy: '1102,202'};
    const item = place([laptop, external], metadata);
    const writes = metadata.writes;
    item.actual = [1102, 302]; // For example, a temporary work-area or occupied-cell change.
    item.rememberMonitorPosition();
    assert.equal(metadata.writes, writes);
    assert.deepEqual(place([laptop, external], metadata).actual, [1102, 202]);
    item.savedCoordinates = [1102, 302];
    assert.deepEqual(place([laptop, external], metadata).actual, [1102, 302]);
});

test('undocked fallback avoids existing icons and restores both monitor positions', () => {
    const records = [{legacy: '702,2'}, {legacy: '802,2'}];
    const original = placeMany([laptop, external], records).map(item => item.actual);
    const single = placeMany([laptop], records).map(item => item.actual);
    assert.deepEqual(single[0], [702, 2]);
    assert.notDeepEqual(single[0], single[1]);
    assert.ok(single.every(([x, y]) => x >= 0 && x < 800 && y >= 0 && y < 600));
    assert.deepEqual(placeMany([laptop, external], records).map(item => item.actual), original);
});

test('new icons and corrupt profile metadata use normal placement and establish a profile', () => {
    const metadata = {[MonitorLayouts.ATTRIBUTE]: '{broken'};
    const item = place([laptop], metadata);
    assert.deepEqual(item.actual, [2, 2]);
    assert.deepEqual(place([laptop], metadata).actual, [2, 2]);
});

test('monitor enumeration, primary selection and panel margins do not reset a layout', () => {
    const key = MonitorLayouts.layoutKey([laptop, external]);
    assert.equal(key, MonitorLayouts.layoutKey([
        {...external, monitorIndex: 0, primaryMonitor: 0, marginTop: 40},
        {...laptop, monitorIndex: 1, primaryMonitor: 0, marginBottom: 80},
    ]));
    assert.notEqual(key, MonitorLayouts.layoutKey([laptop, {...external, x: -800}]));
    assert.notEqual(key, MonitorLayouts.layoutKey([laptop, {...external, scaleFactor: 2}]));
    assert.notEqual(key, MonitorLayouts.layoutKey([laptop, {...external, y: -600}]));
    assert.equal(MonitorLayouts.layoutKey([]), null);
});

test('a negative-origin monitor restores independently of the laptop layout', () => {
    const left = {...external, x: -800};
    const metadata = {legacy: '-598,102'};
    assert.deepEqual(place([laptop, left], metadata).actual, [-598, 102]);
    assert.ok(place([laptop], metadata).actual[0] >= 0);
    assert.deepEqual(place([left, laptop], metadata).actual, [-598, 102]);
});

test('position resets affect only the active configuration; invalid history is ignored and bounded', () => {
    const dual = MonitorLayouts.layoutKey([laptop, external]);
    const single = MonitorLayouts.layoutKey([laptop]);
    let positions = MonitorLayouts.rememberPosition({}, dual, [1102, 202]);
    positions = MonitorLayouts.rememberPosition(positions, single, null);
    assert.equal(MonitorLayouts.positionForLayout(positions, single, [1, 2]), null);
    assert.deepEqual(MonitorLayouts.positionForLayout(positions, dual, null), [1102, 202]);
    assert.deepEqual(MonitorLayouts.readLayouts('{"v1:bad":["1",2]}'), {});
    for (let i = 0; i < 30; i++)
        positions = MonitorLayouts.rememberPosition(positions, `v1:${i}`, [i, i]);
    assert.equal(Object.keys(MonitorLayouts.readLayouts(JSON.stringify(positions))).length, 16);
});

test('nearest-screen fallback uses the vertical coordinate and skips full grids', () => {
    const grid = makeGrid({}, laptop);
    assert.equal(grid.getDistance(1000, 900), 600 ** 2 + 600 ** 2);
    grid._gridStatus.fill(true);
    assert.equal(grid.getDistance(1000, 900), -1);
});

test('changing only the primary monitor updates the new-file target without rebuilding icons', () => {
    const manager = Object.create(Manager);
    manager._desktopList = [laptop, external];
    manager._primaryIndex = 0;
    manager._primaryScreen = laptop;
    manager._createGridWindows = () => assert.fail('unchanged geometry should not recreate windows');
    manager.updateGridWindows([{...laptop, primaryMonitor: 1}, {...external, primaryMonitor: 1}]);
    assert.equal(manager._primaryScreen.x, external.x);
});

test('repeat drags ignore stale keyboard focus and preserve the original selection until drop', () => {
    const [a, b, target] = placeMany([laptop], [
        {legacy: '102,102'}, {legacy: '202,102'}, {legacy: '302,102'},
    ]);
    const manager = a._desktopManager;
    const first = {}, second = {};
    a._isSelected = true;
    b._isKeyboardSelected = true;
    assert.deepEqual(Array.from(manager.prepareDrag(a)), [a]);
    manager.onDragBegin(a, first, manager.prepareDrag(a));
    manager.onDragMotion(110, 211);
    assert.equal(manager._dragList.length, 1);
    // A keyboard event during a drag must never swap the file being moved.
    b._isSelected = true;
    a._isSelected = false;
    manager.doMoveWithDragAndDrop(...a.actual, 102, 202);
    assert.deepEqual([a.actual, b.actual], [[102, 202], [202, 102]]);
    manager.onDragEnd(first);
    assert.equal(manager._dragList, null);
    assert.equal(a._grid._paintContainer.selectedList, null);
    a._isSelected = true;
    manager.onDragBegin(b, second, manager.prepareDrag(b));
    manager.onDragEnd(first);
    assert.equal(manager.dragItem, b);
    assert.deepEqual(Array.from(manager._dragItems), [b, a]);
    assert.ok(!manager._dragItems.includes(target));
    manager.onDragEnd(second);
    assert.equal(manager.dragItem, null);
    assert.equal(manager._dragItems, null);
    assert.equal(manager.prepareDrag({}), null);
});

test('private desktop drags cannot move Home into a folder or use a stale drop', () => {
    const [home, folder] = placeMany([laptop], [{legacy: '102,102'}, {legacy: '202,102'}]);
    const manager = home._desktopManager;
    home._isSpecial = true;
    home._isSelected = true;
    const drag = {};
    manager.onDragBegin(home, drag, manager.prepareDrag(home));
    assert.equal(manager.isCurrentDrag(drag), true);
    assert.equal(manager.canDropOnItem(drag, folder), false);
    assert.equal(manager.canDropOnItem({}, folder), false);
    manager.onDragEnd(drag);
    assert.equal(manager.isCurrentDrag(drag), false);
});
