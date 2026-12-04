import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';

const app = '../root/usr/share/gnome-shell/extensions/ding@rastersoft.com/app/';
const DragAction = {COPY: 1, MOVE: 2, ASK: 8};

function loadSource(name, context) {
    const source = readFileSync(new URL(app + name + '.js', import.meta.url), 'utf8')
        .replace(/^import .*;\n/gm, '')
        .replace(/^export /gm, '');
    vm.runInNewContext(source, context);
    return context;
}

function setup() {
    const Enums = loadSource('enums', {});
    const context = {
        Enums, TextDecoder, console,
        Gdk: {DragAction, ContentFormats: {new() {}}},
        Gtk: {Widget: class {}, DropTargetAsync: class {
            set_actions() {}
            set_formats() {}
        }},
        GObject: {registerClass() {}},
        SignalManager: {SignalManager: class {}},
        imports: {gettext: {domain: () => ({})}},
        FileUtils: {readAll: async data => data},
        GLib: {Uri: {peek_scheme: uri => uri.match(/^[a-z][a-z\d+.-]*(?=:)/i)?.[0]}},
    };
    context.dndClipboardUtils = loadSource('dndClipboardUtils', {...context});
    const {DesktopManager} = loadSource('desktopManager', context);
    const {DesktopGrid} = loadSource('desktopGrid', {...context});
    return {DesktopManager, DesktopGrid, context, formats: Enums.DndTargetInfo};
}

test('desktop requests a copy for a Firefox URI list and a move for a file manager drag', () => {
    const {DesktopGrid, formats} = setup();
    const handlers = {};
    const grid = {
        connectSignal: (_target, signal, handler) => { handlers[signal] = handler; },
        coordinatesLocalToGlobal: (x, y) => [x, y],
        _desktopManager: {onDragMotion() {}},
    };
    DesktopGrid.prototype.setDropDestination.call(grid, {add_controller() {}});

    for (const [mime, expected] of [[formats.URI_LIST, DragAction.COPY], [formats.GNOME_ICON_LIST, DragAction.MOVE]]) {
        const drop = {
            get_drag: () => null,
            get_actions: () => DragAction.COPY | DragAction.MOVE,
            get_formats: () => ({contain_mime_type: type => type === mime}),
        };
        assert.equal(handlers['drag-enter'](null, drop), expected);
        assert.equal(handlers['drag-motion'](null, drop, 10, 20), expected);
    }
});

test('a web URI is copied even when a move was selected', async () => {
    const {DesktopManager, context, formats} = setup();
    const imageUri = 'HTTPS://example.test/image.png';
    const localUri = 'file:///home/test/image.png';
    const destination = 'file:///home/test/Desktop';
    const finished = [];
    const operations = [];
    const drop = {
        get_drag: () => ({get_selected_action: () => DragAction.MOVE}),
        get_actions: () => DragAction.COPY | DragAction.MOVE,
        read_async_promise: async () => [new TextEncoder().encode(`${localUri}\r\n${imageUri}\r\n`), formats.URI_LIST],
        finish: action => finished.push(action),
    };
    context.DBusUtils = {RemoteFileOperations: {
        MoveURIsRemote: () => assert.fail('web URI drops must never request a move'),
        CopyURIsRemote: (uris, target) => operations.push([[...uris], target]),
    }};
    const manager = {
        onDragLeave() {},
        _desktopDir: {get_uri: () => destination},
        clearFileCoordinates(uris, position) {
            assert.deepEqual([...uris], [localUri, imageUri]);
            assert.deepEqual([...position], [10, 20]);
        },
    };
    const dropInfo = await context.dndClipboardUtils.manageIconDrop({}, drop);
    assert.deepEqual(finished, [DragAction.COPY]);
    DesktopManager.prototype.onDragDataReceived.call(manager, dropInfo, 10, 20);
    assert.deepEqual(operations, [[[localUri, imageUri], destination]]);

    drop.get_actions = () => DragAction.MOVE;
    assert.equal(await context.dndClipboardUtils.manageIconDrop({}, drop), null);
    assert.deepEqual(finished, [DragAction.COPY, 0]);
});
