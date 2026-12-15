import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';

const extension = '../root/usr/share/gnome-shell/extensions/wack-shell@rinzler69-wastaken.github.com/';
const source = readFileSync(new URL(extension + 'castMenu.js', import.meta.url), 'utf8')
    .replace(/^import .*;\n/gm, '').replace('export default class', 'class');
const layout = readFileSync(new URL(extension + 'trayLayout.js', import.meta.url), 'utf8')
    .replace(/^export /gm, '');
const caffeine = readFileSync(new URL('../vendor/gnome-shell/fedora-45/usr/share/gnome-shell/extensions/caffeine@patapon.info/extension.js', import.meta.url), 'utf8');

function fixture(installed = true) {
    const calls = [];
    const errors = [];
    const notices = [];
    let quickSettingsClosed = 0;
    let added;
    let toggle;

    class Section {
        removeAll() { this.items = []; }
        addMenuItem(item) { this.items.push(item); }
        addAction(text, activate, icon) {
            this.items.push({text, icon, action: () => { activate(); this.itemActivated(); }});
        }
    }

    class Toggle {
        constructor(properties) {
            Object.assign(this, properties);
            toggle = this;
            this.signals = {};
            this.menu = {
                setHeader(_icon, title) { this.title = title; },
                addMenuItem: body => { this.body = body; },
                connect: (_signal, handler) => { this.stateChanged = handler; },
                isOpen: false,
                open: () => {
                    if (!this.menu.isOpen) {
                        this.menu.isOpen = true;
                        this.stateChanged(null, true);
                    }
                },
                close: () => {
                    this.menu.isOpen = false;
                    this.stateChanged(null, false);
                },
            };
            this._menuButton = {connect: (_signal, handler) => {
                this.pressArrow = () => { this.menu.open(); handler(); };
            }};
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
        Main: {
            panel: {
                statusArea: {quickSettings: {menu: {addItem: (...args) => { added = args; }}}},
                closeQuickSettings: () => { quickSettingsClosed++; toggle.menu.close(); },
            },
            sessionMode,
            notify: (...args) => notices.push(args),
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
                    communicate_utf8_finish(result) { return [true, typeof result === 'string' ? result : JSON.stringify(result), '']; },
                    get_successful() { return this.success ?? true; },
                    wait_async(_cancel, cb) { this.complete = cb; },
                    wait_finish() { return true; },
                    wait_check_async(_cancel, cb) { this.complete = cb; },
                    wait_check_finish() { return true; },
                    send_signal(signal) { this.signal = signal; },
                };
                calls.push(process);
                return process;
            },
        }},
    };
    const menu = vm.runInNewContext(source + '\nnew CastMenu({gettext: string => string})', context);
    return {menu, calls, errors, notices, added, sessionMode, closed: () => quickSettingsClosed};
}

test('Cast uses one column and opens only on demand', () => {
    const {menu, calls, added} = fixture();
    assert.equal(menu.item.title, 'Sharecast');
    assert.equal(added[0], menu.item);
    assert.equal(added[1], 1);
    assert.equal(calls.length, 0);
    menu.item.signals.clicked();
    assert.equal(menu.item.menu.isOpen, true);
    assert.deepEqual(calls.map(call => call.argv.at(-1)), ['wfd', 'dlna', 'cast']);
    assert.equal(menu.item.body.items[0].text, 'Looking for displays…');
    assert.equal(fixture(false).menu.item, null);
});

test('The arrow lists protocol options, rescans all devices and launches settings without a tray', () => {
    const protocols = {'Cast via Miracast': 'wfd', 'Cast via DLNA/UPnP': 'dlna', 'Cast via Chromecast': 'cast'};
    for (const [label, protocol] of Object.entries(protocols)) {
        const {menu: {item}, calls} = fixture();
        item.pressArrow();
        assert.deepEqual(item.body.items.map(row => row.text), ['Share online', ...Object.keys(protocols), 'Rescan Devices', 'Settings']);
        assert.equal(calls.length, 0);
        item.body.items.find(row => row.text === label).action();
        assert.equal(item.menu.isOpen, true);
        assert.deepEqual(calls[0].argv.slice(-4), ['--desktop', '--discover-json', '--protocol', protocol]);
        calls[0].complete(calls[0], [{id: 'device', name: 'TV'}]);
        assert.deepEqual(item.body.items.map(row => row.text), ['TV', 'Search again']);
    }

    const {menu: {item}, calls} = fixture();
    item.pressArrow();
    item.body.items.find(row => row.text === 'Rescan Devices').action();
    assert.deepEqual(calls.map(call => call.argv.at(-1)), ['wfd', 'dlna', 'cast']);
    item.menu.close();
    item.pressArrow();
    calls[0].complete(calls[0], [{id: 'device', name: 'TV'}]);
    assert.deepEqual(item.body.items.map(row => row.text), ['Share online', ...Object.keys(protocols), 'Rescan Devices', 'Settings']);
    item.body.items.find(row => row.text === 'Settings').action();
    assert.deepEqual(calls[3].argv, ['/usr/bin/fluxcast', '--settings']);
    assert.equal(item.menu.isOpen, false);
    item.pressArrow();
    item.body.items.find(row => row.text === 'Settings').action();
    assert.equal(calls.length, 4);
});

test('Cast reports incomplete discovery when a protocol fails and the others find no displays', () => {
    const {menu: {item}, calls} = fixture();
    item.signals.clicked();
    calls[0].success = false;
    calls.forEach(call => call.complete(call, []));
    assert.deepEqual(item.body.items.map(row => row.text), ['Could not search all casting protocols', 'Search again']);
});

test('Cast and Don’t Sleep share the first tile row when both are available', () => {
    const topItems = vm.runInNewContext(layout + '\ntopItems');
    const quick = {
        _system: {quickSettingsItems: ['power']},
        _volumeOutput: {quickSettingsItems: ['output']},
        _volumeInput: {quickSettingsItems: ['input']},
    };
    const dontSleepClass = caffeine.match(/add_style_class_name\('(infinity-dont-sleep-toggle)'\)/)[1];
    const dontSleep = {visible: true, has_style_class_name: name => name === dontSleepClass};
    const cast = {visible: true};
    const controls = ['power', 'output', 'input', 'tray'];
    assert.deepEqual([...topItems(quick, 'tray', cast, [])], [...controls, cast]);
    assert.deepEqual([...topItems(quick, 'tray', cast, [dontSleep])], [...controls, dontSleep, cast]);
    assert.deepEqual([...topItems(quick, 'tray', null, [dontSleep])], controls);
});

test('Cast selects the exact receiver with desktop defaults and stops the running session', () => {
    const {menu, calls, errors, sessionMode, closed} = fixture();
    const item = menu.item;
    item.signals.clicked();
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
    assert.deepEqual(cast.argv.slice(1), ['--desktop', '--protocol', 'cast', '--device-id=receiver-two']);
    assert.equal(closed(), 1);
    item.signals.clicked();
    item.body.items.find(row => row.text === 'Stop casting').action();
    assert.equal(cast.signal, 15);
    cast.success = false;
    cast.complete(cast);
    assert.deepEqual(errors, []);
    menu.destroy();
    assert.equal(item.destroyed, true);
});

test('Share online uses a single host process and stops on lock', () => {
    const {menu, calls, sessionMode, errors} = fixture();
    const item = menu.item;
    item.pressArrow();
    const row = item.body.items[0];
    assert.equal(item.title, 'Sharecast');
    assert.equal(item.menu.title, 'Sharecast');
    assert.equal(item.menuButtonAccessibleName, 'Sharecast options');
    assert.equal(row.text, 'Share online');
    assert.deepEqual(item.body.items.slice(1).map(r => r.text),
        ['Cast via Miracast', 'Cast via DLNA/UPnP', 'Cast via Chromecast', 'Rescan Devices', 'Settings']);
    assert.equal(row.icon, 'send-to-symbolic');
    row.action();
    row.action();
    assert.equal(calls.length, 1);
    assert.deepEqual(calls[0].argv, ['/usr/bin/python3', '-IB', '/usr/libexec/infinityos-share.py']);
    assert.equal(item.menu.isOpen, false);
    item.pressArrow();
    assert.deepEqual(item.body.items.map(r => r.text), ['Infinity Share', 'Stop Sharing']);
    sessionMode.isLocked = true;
    sessionMode.updated();
    assert.equal(calls[0].signal, 15);
    calls[0].complete(calls[0]);
    row.action();
    assert.equal(calls.length, 1);
    sessionMode.isLocked = false;
    sessionMode.updated();
    row.action();
    item.signals.clicked();
    item.body.items.at(-1).action();
    assert.equal(calls[1].signal, 15);
    calls[1].complete(calls[1]);
    assert.equal(item.body.items[0].text, 'Share online');
    assert.deepEqual(errors, []);
    menu.destroy();
});

test('A finished share restores the open menu and reports why it ended', () => {
    const {menu: {item}, calls, notices, errors} = fixture();
    item.pressArrow();
    item.body.items[0].action();
    item.pressArrow();
    calls[0].complete(calls[0], 'Sharecast ended: The video source ended.\n');
    assert.deepEqual(notices, [['Sharecast', 'The video source ended.']]);
    assert.deepEqual(errors, []);
    assert.equal(item.body.items[0].text, 'Share online');
    item.body.items[0].action();
    assert.equal(calls.length, 2);
});
