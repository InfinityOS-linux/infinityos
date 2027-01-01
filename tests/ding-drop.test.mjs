import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';

const app = '../root/usr/share/gnome-shell/extensions/ding@rastersoft.com/app/';
const DragAction = {COPY: 1, MOVE: 2, LINK: 4, ASK: 8};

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
    DesktopGrid.prototype.setDropDestination.call(grid, {add_controller() {}, add_css_class(name) { assert.equal(name, 'nodropborder'); }});

    for (const [mime, expected] of [
        [formats.URI_LIST, DragAction.COPY], [formats.PNG, DragAction.COPY],
        [formats.MOZ_URL, DragAction.COPY], [formats.NETSCAPE_URL, DragAction.COPY],
        [formats.GNOME_ICON_LIST, DragAction.MOVE],
    ]) {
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

test('Firefox images take priority over the link, and file-manager drops keep file semantics', () => {
    const {context, formats} = setup();
    const choose = (...types) => context.dndClipboardUtils.browserDropFormat({
        get_formats: () => ({contain_mime_type: type => types.includes(type)}),
    });
    assert.equal(choose(formats.MOZ_URL, formats.URI_LIST, formats.PNG), formats.PNG);
    assert.equal(choose(formats.MOZ_URL, formats.TEXT_PLAIN), formats.MOZ_URL);
    assert.equal(choose(formats.GNOME_ICON_LIST, formats.PNG), null);
});

test('Firefox bookmark drops use the URL and title field, including UTF-16 titles', async () => {
    const {DesktopManager, context, formats} = setup();
    const coordinates = [20, 40];
    const url = 'https://example.test/path?a=1&b=2';
    const title = 'Zażółć';
    for (const [format, encoding] of [[formats.NETSCAPE_URL, 'utf8'], [formats.MOZ_URL, 'utf16le']]) {
        const result = [];
        const drop = {read_async_promise: async types => {
            assert.deepEqual([...types], [format]);
            return [Buffer.from(`${url}\n${title}\0`, encoding)];
        }};
        await DesktopManager.prototype.saveBrowserDrop.call({
            writeURLlinktoDesktop: (...args) => result.push(args),
        }, drop, format, coordinates);
        assert.deepEqual(result, [[url, coordinates, title]]);
    }
});

test('ordinary dragged text is saved even when it has no URI scheme', () => {
    const {DesktopManager, context} = setup();
    const result = [];
    context.GLib.uuid_string_random = () => 'unique';
    context.DesktopIconsUtil = {writeTextFileToDesktop: (...args) => result.push(args)};
    DesktopManager.prototype.detectURLorText.call({}, 'A few words', [5, 7]);
    assert.deepEqual(result, [['A few words', 'Dragged Text-unique.txt', [5, 7]]]);
});

test('Bin feedback matches the original path and runs once for a batch', () => {
    let changed, expire, cancelled = 0;
    const monitor = {
        connect(_name, cb) { changed = cb; },
        cancel() { ++cancelled; },
    };
    const context = loadSource('binDrop', {
        Gio: {
            File: {new_for_uri: () => ({monitor_directory: () => monitor})},
            FileMonitorFlags: {NONE: 0}, FileMonitorEvent: {CREATED: 1, MOVED_IN: 2},
            FileQueryInfoFlags: {NOFOLLOW_SYMLINKS: 1},
        },
        GLib: {
            timeout_add_seconds(_priority, _seconds, callback) { expire = callback; return 1; },
            source_remove() {},
        },
    });
    const files = ['/first/note', '/second/music'].map(path => ({get_path: () => path}));
    const played = [];
    function emit(path, type) {
        changed(monitor, {
            query_info_async(_attrs, _flags, _priority, _cancel, cb) { cb(this, null); },
            query_info_finish() {
                return {get_attribute_byte_string: () => path, get_icon: () => ({to_string: () => 'audio'})};
            },
        }, null, type);
    }
    context.watchTrashDrop(files, icon => played.push(icon));
    emit('/other/note', 1);
    emit('/first/note', 3);
    assert.deepEqual(played, []);
    emit('/second/music', 2);
    emit('/first/note', 1);
    assert.deepEqual(played, ['audio']);
    assert.equal(cancelled, 1);

    context.watchTrashDrop(files, () => assert.fail('expired drop played'));
    expire();
    emit('/first/note', 1);
    assert.equal(cancelled, 2);
});

test('dropping on a folder clears its highlight and cursor without a drag-leave signal', async () => {
    const {context} = setup();
    let finishRead, arrived, rejected;
    const transfers = [];
    const motion = [];
    const uri = 'file:///dest';
    context.imports = {
        gettext: {domain: () => ({gettext: text => text})},
        signals: {addSignalMethods() {}},
    };
    const {FileItem} = loadSource('fileItem', {
        ...context,
        GioUnix: {DesktopAppInfo: {new_from_filename: () => null}},
        desktopIconItem: loadSource('desktopIconItem', {...context}),
        dndClipboardUtils: {manageIconDrop: () => new Promise(resolve => { finishRead = resolve; })},
        transferToFolder(info, file, onArrival, onRejected) {
            transfers.push([info, file]);
            arrived = onArrival;
            rejected = onRejected;
        },
        holdFolder(id, ms) {
            motion.push([id, ms]);
            return () => motion.push([id, 0]);
        },
        showFolderDrop: (...args) => motion.push(args),
    });
    const handlers = {};
    const classes = new Set();
    const folder = Object.assign(Object.create(FileItem.prototype), {
        _isDirectory: true,
        _desktopManager: {onDragLeave() {}},
        _file: {get_uri: () => uri},
        _icon: {setDragHover: open => motion.push(open)},
        _dropIconBounds: () => ({grid: {}, x: 90, y: 120, size: 64}),
        _getDefaultLaunchContext: () => ({}),
        _doOpenContext: () => motion.push('launch'),
        connectSignal: (_target, signal, handler) => { handlers[signal] = handler; },
        container: {
            add_controller() {},
            add_css_class: name => classes.add(name),
            remove_css_class: name => classes.delete(name),
            set_cursor_from_name(name) { this.cursor = name; },
            set_cursor(cursor) { this.cursor = cursor; },
        },
    });
    folder.doOpen(42);
    assert.deepEqual(motion.splice(0), [[uri, 285], 'launch']);
    folder._setDropDestination(folder.container);
    const drop = {get_drag: () => null, get_actions: () => DragAction.MOVE, status() {}};
    handlers['drag-enter'](null, drop);
    handlers['drag-leave']();
    assert.deepEqual(motion.splice(0), [true, false]);
    assert.equal(handlers['drag-motion'](null, drop, 10, 20), DragAction.MOVE);
    assert.equal(classes.has('file-item-drop-target'), true);
    assert.equal(folder.container.cursor, 'dnd-move');

    assert.equal(handlers.drop(null, drop), true);
    assert.equal(classes.has('file-item-drop-target'), false);
    assert.equal(folder.container.cursor, null);
    assert.deepEqual(transfers, []);

    const info = {action: DragAction.MOVE, filelist: ['file:///source/note.txt']};
    finishRead(info);
    await Promise.resolve();
    assert.deepEqual(transfers, [[info, folder.file]]);
    assert.deepEqual(motion.splice(0), [true, false, [uri, 1500]]);
    // DING can rebuild the grid before the file operation finishes.
    folder._icon = null;
    arrived('text-x-generic');
    assert.deepEqual(motion.splice(0), [[uri, 460], [90, 120, 64, 'text-x-generic']]);
    folder._icon = {setDragHover: open => motion.push(open)};
    handlers.drop(null, drop);
    finishRead(info);
    await Promise.resolve();
    rejected();
    assert.deepEqual(motion.splice(0), [false, [uri, 1500], [uri, 0]]);
    handlers.drop(null, drop);
    finishRead(null);
    await Promise.resolve();
    assert.deepEqual(motion, [false, [uri, 1500], [uri, 0]]);
});

test('folder drop feedback waits for both arrival and acknowledgement and plays once', () => {
    let report, reply, operation;
    let cancelled = 0;
    const directory = {
        get_uri: () => 'file:///dest',
        monitor_directory: () => ({
            connect(_, callback) { report = callback; },
            cancel() { cancelled++; },
        }),
    };
    const transfer = method => (uris, dest, callback) => {
        operation = [method, ...uris, dest];
        reply = callback;
    };
    const context = loadSource('folderDrop', {
        console, Gdk: {DragAction},
        Gtk: {Settings: {get_default: () => ({gtk_enable_animations: true})}},
        Gio: {
            Cancellable: class {
                cancel() { this.cancelled = true; }
                is_cancelled() { return this.cancelled; }
            },
            File: {new_for_uri: uri => ({get_basename: () => uri.split('/').pop()})},
            FileMonitorFlags: {WATCH_MOVES: 1}, FileQueryInfoFlags: {NOFOLLOW_SYMLINKS: 1},
            FileMonitorEvent: {CREATED: 1, MOVED_IN: 2, RENAMED: 3, CHANGES_DONE_HINT: 4},
        },
        GLib: {timeout_add_seconds: () => 1, source_remove() {}},
        DBusUtils: {RemoteFileOperations: {
            MoveURIsRemote: transfer('move'), CopyURIsRemote: transfer('copy'),
        }},
    });
    const files = ['file:///src/a', 'file:///src/b'];
    const played = [];
    function entry(name) {
        return {
            get_basename: () => name,
            query_info_async(_attrs, _flags, _priority, _cancel, cb) { cb(this, null); },
            query_info_finish: () => ({get_icon: () => ({to_string: () => name})}),
        };
    }
    const start = action => context.transferToFolder({filelist: files, action}, directory,
        icon => played.push(icon));
    start(DragAction.MOVE);
    report(null, entry('unrelated'), null, 1);
    report(null, entry('.tmp'), entry('b'), 3);
    assert.deepEqual(played, []);
    reply(null, null);
    report(null, entry('a'), null, 2);
    assert.deepEqual(played, ['b']);
    assert.deepEqual(operation, ['move', ...files, 'file:///dest']);

    start(DragAction.COPY);
    reply(null, null);
    report(null, entry('a'), null, 4);
    assert.deepEqual(played, ['b', 'a']);
    assert.deepEqual(operation, ['copy', ...files, 'file:///dest']);

    start(DragAction.COPY);
    reply(null, new Error('transfer rejected'));
    report(null, entry('a'), null, 1);
    assert.deepEqual(played, ['b', 'a']);
    assert.equal(cancelled, 3);
});

test('Wayland release stops dock picking even when selection ownership persists', () => {
    const signals = {}, timers = new Map(), picks = [], actions = [];
    let id = 0;
    const signalSource = {
        connect(name, cb) { signals[name] = cb; return name; },
        disconnect(name) { delete signals[name]; },
    };
    const dock = {_trashIcon: {}, get_parent: () => true};
    const context = loadSource('../dockBin', {
        Gio: {DBus: {}, DBusActionGroup: {get: () => ({
            list_actions() {}, activate_action: name => actions.push(name),
        })}},
        GLib: {
            Variant: class {},
            timeout_add(_, ms, cb) { timers.set(++id, {ms, cb}); return id; },
            source_remove(key) { timers.delete(key); },
        },
        watchEmpty: () => () => {},
        global: {backend: {get_dnd: () => signalSource}, display: {get_selection: () => signalSource}},
        Shell: {util_set_hidden_from_pick: (_, value) => picks.push(value)},
        Meta: {SelectionType: {SELECTION_DND: 1}},
        Main: {overview: {d2dl: {docks: [dock]}}},
    });
    const targets = vm.runInContext('new DockFileTargets()', context);
    const begin = () => signals['owner-changed'](null, 1, {get_mimetypes: () => ['text/uri-list']});
    begin();
    targets.chrome = [dock];
    targets.target = {};
    signals['dnd-leave']();
    assert.deepEqual(picks, [false]);
    assert.deepEqual([...timers.values()].map(t => t.ms), [350]);
    assert.equal(actions.length, 0);
    begin();
    assert.deepEqual(actions, ['dock-file-target']);
    assert.deepEqual([...timers.values()].map(t => t.ms), [16]);
    targets.destroy();
    assert.equal(timers.size, 0);
    assert.deepEqual(signals, {});
});

test('dragging over a wrapped filename and right-clicking keeps both trash targets', () => {
    const {DesktopManager, context} = setup();
    context.imports.signals = {addSignalMethods() {}};
    context.Gtk.EventSequenceState = {CLAIMED: 1};
    context.Gdk.Rectangle = class {
        constructor(props) { Object.assign(this, props); }
        intersect(r) {
            return [r.x < this.x + this.width && r.x + r.width > this.x &&
                r.y < this.y + this.height && r.y + r.height > this.y];
        }
    };
    const {desktopIconItem: Icon} = loadSource('desktopIconItem', {...context});
    const manager = Object.create(DesktopManager.prototype);
    const calls = [];
    context.DBusUtils = {RemoteFileOperations: {TrashURIsRemote: files => calls.push([...files])}};
    manager._desktops = [];
    manager._desktopMenu = {hideDesktopMenu() {}};
    manager._fileItemMenu = {showMenu() { assert.equal(manager.getNumberOfSelectedItems(), 2); }};
    const icon = (name, y, labelHeight) => Object.assign(new Icon(manager), {
        file: {get_uri: () => 'file:///' + name},
        _x1: 2, _y1: y, width: 112, height: 96,
        _containerRectangle: new context.Gdk.Rectangle({x: 2, y, width: 112, height: 96}),
        _grid: {coordinatesLocalToGlobal: (x, top) => [x, top + 100]},
        container: {get_allocated_height: () => 110},
        _setSelectedStatus() {},
        _label: {compute_bounds: () => [true, {
            get_x: () => 16, get_y: () => y - 100 + 70,
            get_width: () => 88, get_height: () => labelHeight,
        }]},
    });
    const first = icon('first', 402, 36);
    const second = icon('second', 502, 36);
    const short = icon('short', 402, 18);
    manager._fileList = [first, second];
    manager._startRubberband(230, 620);
    manager.onMotion(43, 499);
    assert.equal(short.checkIntersects(manager.selectionRectangle), false);
    assert.equal(first.checkIntersects({x: 107, y: 499, width: 20, height: 50}), false);
    manager.onReleaseMainButton();
    second._doButtonThreePressed({set_state() {}}, 1, 50, 42);
    manager.doTrash();
    assert.deepEqual(calls, [['file:///first', 'file:///second']]);
});

test('Firefox drops replace stale Home and keyboard selections for both trash actions', () => {
    const {DesktopManager, context} = setup();
    const manager = Object.create(DesktopManager.prototype);
    const calls = [];
    context.DBusUtils = {RemoteFileOperations: {TrashURIsRemote: files => calls.push([...files])}};
    const icon = (uri, isSpecial = false) => ({
        uri, isSpecial, isSelected: false, isKeyboardSelected: false,
        file: {get_uri: () => uri}, removeFromGrid() {},
        setSelected() { this.isSelected = true; },
        unsetSelected() { this.isSelected = false; },
    });
    const home = 'file:///home/test';
    const old = home + '/Desktop/old.txt';
    const png = home + '/Desktop/intelligence2.png';
    manager._fileList = [icon(home, true), icon(old)];
    manager._fileList[0].setSelected();
    manager._fileList[1].isKeyboardSelected = true;
    manager._placeAllFilesOnGrids = () => {};
    manager._fileItemMenu = {refreshedIcons() {}};
    const draw = drop => {
        const image = icon(png);
        image.dropCoordinates = drop;
        manager._drawDesktop([icon(home, true), icon(old), image]);
        return image;
    };
    for (const drop of [[220, 230], null]) {
        const image = draw(drop);
        assert.equal(image.isSelected, true);
        manager.selected(image, context.Enums.Selection.RIGHT_BUTTON);
        assert.equal(manager.checkIfSpecialFilesAreSelected(), false);
        assert.deepEqual(Array.from(manager.prepareDrag(image), item => item.uri), [png]);
        manager.doTrash();
        assert.deepEqual(calls.pop(), [png]);
    }
    // A routine refresh must still preserve deliberate multi-selection.
    manager._fileList[1].setSelected();
    const image = draw(null);
    assert.deepEqual(Array.from(manager.prepareDrag(image), item => item.uri), [png, old]);
});
