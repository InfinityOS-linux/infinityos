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

    class Filter {
        constructor(props) { Object.assign(this, props); }
        connect(_signal, callback) { this.click = callback; }
    }

    class Section {
        removeAll() { this.items = []; }
        addMenuItem(item) { this.items.push(item); }
        addAction(text, activate, icon) {
            const row = {text, icon, label: {}, add_child(child) { this.protocol = child.text; },
                action: () => { activate(); this.itemActivated(); }};
            this.items.push(row);
            return row;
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
            this.pressArrow = () => this.menu.open();
            this.results = () => this.body.items[2].items;
            this.filters = () => this.body.items[1].buttons;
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
        Clutter: {ActorAlign: {CENTER: 1}},
        St: {Button: Filter, Label: Filter},
        PopupMenu: {PopupBaseMenuItem: class {
            buttons = [];
            add_style_class_name() {}
            add_child(button) { this.buttons.push(button); }
        }, PopupMenuSection: Section, PopupMenuItem: class {
            constructor(text) { this.text = text; }
        }},
        Gio: {DataInputStream: class {
            constructor({base_stream}) { this.proc = base_stream; }
            read_line_async(_priority, _cancel, cb) {
                const proc = this.proc;
                proc.line = line => cb(this, line);
                proc.complete = (_, output = '') => {
                    for (const line of output.trim().split('\n')) proc.line(line);
                    proc.line(null);
                    proc.complete(proc);
                };
            }
            read_line_finish_utf8(line) { return [line]; }
        }, SubprocessFlags: {NONE: 0, STDOUT_PIPE: 4, STDERR_PIPE: 16}, Subprocess: {
            new(argv) {
                const process = {
                    argv: [...argv],
                    get_stdout_pipe() { return this; },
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
    assert.equal(menu.item.results()[0].text, 'Looking for displays…');
    assert.equal(fixture(false).menu.item, null);
});

test('The arrow opens the same browser without scanning until requested', () => {
    const {menu: {item}, calls} = fixture();
    item.pressArrow();
    assert.deepEqual(item.filters().map(b => b.label), ['All', 'Miracast', 'DLNA', 'Chromecast']);
    assert.equal(calls.length, 0);
    item.filters()[2].click();
    assert.deepEqual(calls[0].argv.slice(-4), ['--desktop', '--discover-json', '--protocol', 'dlna']);
    item.filters()[0].click();
    assert.deepEqual(calls.map(call => call.argv.at(-1)), ['dlna', 'wfd', 'cast']);
    calls[0].complete(calls[0], [null, {id: 'device', name: 'TV'}, {id: 'device', name: 'TV'}]);
    assert.equal(item.results()[1].accessible_name, 'TV (DLNA)');
    item.filters()[2].click();
    assert.deepEqual(item.results().map(row => row.text), ['TV', 'Search again']);
    assert.equal(item.filters()[2].checked, true);
    assert.equal(calls.length, 3);
    item.menu.close();
    item.pressArrow();
    assert.equal(item.filters()[0].checked, true);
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
    assert.deepEqual(item.results().map(row => row.text), ['Could not search all casting protocols', 'Search again']);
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
    item.results().find(row => row.accessible_name === 'Living room (Chromecast)').action();
    assert.equal(calls.length, 3);
    sessionMode.isLocked = false;
    sessionMode.updated();
    item.results().find(row => row.accessible_name === 'Living room (Chromecast)').action();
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
    assert.equal(item.results()[0].text, 'Search for displays');
    assert.equal(item.body.items.at(-1).text, 'Settings');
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

test('Rescan is scoped to the filter and stale callbacks cannot launch a session', () => {
    const {menu, calls} = fixture();
    const item = menu.item;
    item.signals.clicked();
    calls[0].complete(calls[0], [{name: 'Office', id: 'peer'}]);
    calls[1].complete(calls[1], 'bad');
    calls[2].complete(calls[2], []);
    assert.deepEqual(item.results().map(r => r.text),
        ['Could not search all casting protocols', 'Office', 'Search again']);
    item.filters()[1].click();
    item.results().at(-1).action();
    assert.equal(calls[3].argv.at(-1), 'wfd');
    menu.destroy();
    assert.equal(calls[3].signal, 15);
    calls[3].complete(calls[3], []);
    assert.equal(calls.length, 4);
});

test('Long lists keep settings accessible and route the last Miracast receiver by peer ID', () => {
    const {menu: {item}, calls} = fixture();
    item.signals.clicked();
    calls[0].complete(calls[0], Array.from({length: 7}, (_, i) => ({id: 'p' + i, name: 'TV ' + i})));
    for (const call of calls.slice(1))
        call.complete(call, []);
    assert.equal(item.results()[0].protocol, 'Miracast');
    item.results().at(-2).buttons.at(-1).click();
    assert.equal(item.results()[1].text, 'TV 6');
    assert.equal(item.body.items.at(-1).text, 'Settings');
    item.results()[1].action();
    assert.deepEqual(calls[3].argv.slice(2), ['--protocol', 'wfd', '--wfd-peer=p6']);
});

test('GameHub tracks only live viewer counts and stops only the selected share', () => {
    const {menu, calls} = fixture();
    menu.shareOnline();
    const id = menu.gameStatus.id;
    calls[0].line('Sharecast viewers: 2');
    calls[0].line('Sharecast viewers: 9');
    assert.equal(menu.gameStatus.viewers, 2);
    calls[0].complete(calls[0]);
    assert.equal(menu.gameStatus, null);
    menu.shareOnline();
    menu.stopSession(id);
    assert.equal(calls[1].signal, undefined);
    menu.stopSession(menu.gameStatus.id);
    assert.equal(calls[1].signal, 15);
    assert.equal(menu.gameStatus.stopping, true);
    menu.destroy();
});
