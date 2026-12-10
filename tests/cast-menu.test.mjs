import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';

const extension = '../root/usr/share/gnome-shell/extensions/wack-shell@rinzler69-wastaken.github.com/';
const source = readFileSync(new URL(extension + 'castMenu.js', import.meta.url), 'utf8')
    .replace(/^import .*;\n/gm, '').replace('export default class', 'class');
const layout = readFileSync(new URL(extension + 'trayLayout.js', import.meta.url), 'utf8')
    .replace(/^export /gm, '');

function fixture(installed = true) {
    const calls = [];
    const errors = [];
    let quickSettingsClosed = 0;
    let added;

    class Section {
        removeAll() { this.items = []; }
        addMenuItem(item) { this.items.push(item); }
        addAction(text, action) { this.items.push({text, action}); }
    }

    class Toggle {
        constructor(properties) {
            Object.assign(this, properties);
            this.signals = {};
            this.menu = {
                setHeader() {},
                addMenuItem: body => { this.body = body; },
                connect: (_signal, handler) => { this.stateChanged = handler; },
                open: () => this.stateChanged(null, true),
            };
        }
        add_style_class_name() {}
        connect(signal, handler) { this.signals[signal] = handler; }
        destroy() { this.destroyed = true; }
    }

    const sessionMode = {
        isLocked: false,
        connectObject(_signal, callback) { this.updated = callback; },
        disconnectObject() {},
    };
    const context = {
        console,
        GLib: {FileTest: {IS_EXECUTABLE: 1}, file_test: () => installed},
        Meta: {is_wayland_compositor: () => true},
        Main: {
            panel: {
                statusArea: {quickSettings: {menu: {addItem: (...args) => { added = args; }}}},
                closeQuickSettings: () => quickSettingsClosed++,
            },
            sessionMode,
            notifyError: (...args) => errors.push(args),
        },
        QuickMenuToggle: Toggle,
        PopupMenu: {PopupMenuSection: Section, PopupMenuItem: class {
            constructor(text) { this.text = text; }
        }},
        Gio: {SubprocessFlags: {NONE: 0, STDOUT_PIPE: 4, STDERR_PIPE: 16}, Subprocess: {
            new(argv) {
                const process = {
                    argv: [...argv],
                    communicate_utf8_async(_input, _cancel, cb) { this.complete = cb; },
                    communicate_utf8_finish(result) { return [true, JSON.stringify(result), '']; },
                    get_successful() { return this.success ?? true; },
                    wait_async(_cancel, cb) { this.complete = cb; },
                    wait_finish() { return true; },
                    send_signal(signal) { this.signal = signal; },
                };
                calls.push(process);
                return process;
            },
        }},
    };
    const menu = vm.runInNewContext(source + '\nnew CastMenu({gettext: string => string})', context);
    return {menu, calls, errors, added, sessionMode, closed: () => quickSettingsClosed};
}

test('Cast sits under the system and volume controls and opens only on demand', () => {
    const {menu, calls, added} = fixture();
    assert.equal(menu.item.title, 'Cast');
    assert.equal(added[0], menu.item);
    assert.equal(added[1], 2);
    const topItems = vm.runInNewContext(layout + '\ntopItems');
    const quick = {
        _system: {quickSettingsItems: ['power']},
        _volumeOutput: {quickSettingsItems: ['output']},
        _volumeInput: {quickSettingsItems: ['input']},
    };
    assert.deepEqual([...topItems(quick, 'tray', menu.item)], ['power', 'output', 'input', menu.item, 'tray']);
    assert.equal(calls.length, 0);
    menu.item.signals.clicked();
    assert.deepEqual(calls.map(call => call.argv.at(-1)), ['wfd', 'dlna', 'cast']);
    assert.equal(fixture(false).menu.item, null);
});

test('Cast selects the exact receiver, requests the portal and stops the running session', () => {
    const {menu, calls, errors, sessionMode, closed} = fixture();
    const item = menu.item;
    item.menu.open();
    calls[0].complete(calls[0], []);
    calls[1].complete(calls[1], [{id: 'uuid:receiver-one', name: 'Living room'}]);
    calls[2].complete(calls[2], [{id: 'receiver-two', name: 'Living room'}]);
    sessionMode.isLocked = true;
    sessionMode.updated();
    item.body.items.find(row => row.text === 'Living room (Chromecast)').action();
    assert.equal(calls.length, 3);
    sessionMode.isLocked = false;
    sessionMode.updated();
    item.body.items.find(row => row.text === 'Living room (Chromecast)').action();
    const cast = calls[3];
    assert.deepEqual(cast.argv.slice(1), ['--protocol', 'cast', '--device-id=receiver-two',
        '--capture-backend', 'portal', '--transport', 'hls']);
    assert.equal(closed(), 1);
    item.body.items.find(row => row.text === 'Stop casting').action();
    assert.equal(cast.signal, 15);
    cast.success = false;
    cast.complete(cast);
    assert.deepEqual(errors, []);
    menu.destroy();
    assert.equal(item.destroyed, true);
});
