import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';

const source = readFileSync(new URL('../root/usr/share/gnome-shell/extensions/ding@rastersoft.com/app/dbusUtils.js', import.meta.url), 'utf8')
    .replace(/^import .*;\n/gm, '').replace(/^export /gm, '');

function fixture(proxy) {
    const context = {
        imports: {signals: {addSignalMethods() {}}, gettext: {domain: () => ({gettext: text => text})}},
        console: {error() {}},
        GLib: {idle_add: (_, callback) => callback()},
    };
    const Manager = vm.runInNewContext(source + '\nRemoteFileOperationsManager', context);
    const manager = new Manager(null, {proxy, isAvailable: !!proxy});
    const data = {'parent-handle': 'test-window'};
    let released = 0;
    manager.platformData = async () => ({data, freePlatformData: () => released++});
    return {manager, data, released: () => released};
}

test('desktop file actions pass resolved platform data and release the handle once', async () => {
    const files = ['file:///test'];
    for (const [method, args] of Object.entries({
        CopyURIsRemote: [files, 'file:///copy'],
        MoveURIsRemote: [files, 'file:///move'],
        RenameURIRemote: [files[0], 'new name'],
        TrashURIsRemote: [files],
        DeleteURIsRemote: [files],
        EmptyTrashRemote: [true],
        UndoRemote: [],
        RedoRemote: [],
    })) {
        let request;
        const {manager, data, released} = fixture({
            [method](...params) {
                const reply = params.pop();
                request = params;
                reply([], null);
            },
        });
        let replies = 0;
        await manager[method](...args, (result, error) => {
            assert.equal(error, null);
            assert.equal(released(), 1);
            replies++;
        });
        assert.deepEqual(request, [...args, data], method);
        assert.equal(replies, 1, method);
    }
});

test('missing Files service and failed requests never lose or repeat callbacks', async () => {
    const failure = new Error('test failure');
    for (const proxy of [null, {UndoRemote() { throw failure; }},
        {UndoRemote: (_, callback) => callback(null, failure)}]) {
        const {manager, released} = fixture(proxy);
        assert.equal(manager.isAvailable, !!proxy);
        const errors = [];
        await manager.UndoRemote((_, error) => errors.push(error));
        assert.deepEqual(errors, [proxy ? failure : 'noProxy']);
        assert.equal(released(), proxy ? 1 : 0);
    }
});

test('desktop Empty Trash always asks for confirmation by default', async () => {
    let confirmation;
    const {manager} = fixture({
        EmptyTrashRemote(ask, _, reply) {
            confirmation = ask;
            reply([], null);
        },
    });
    await manager.EmptyTrashRemote();
    assert.equal(confirmation, true);
});
