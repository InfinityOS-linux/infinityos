import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';

const source = readFileSync(new URL('../root/usr/share/gnome-shell/extensions/wack-shell@rinzler69-wastaken.github.com/ramdriveRestart.js', import.meta.url), 'utf8')
    .replace(/^import .*;\n/gm, '').replace('export default class', 'class');

function fixture(type = 2, occupied = true, run = async () => {}) {
    const signals = new Map(), confirmations = [], actions = [];
    const dialogClasses = new Set();
    let id = 0;
    const layout = {add_style_class_name: name => dialogClasses.add(name),
        remove_style_class_name: name => dialogClasses.delete(name)};
    const dialog = {_type: type, dialogLayout: {_dialog: layout, add_action() {}, remove_action() {}},
        _altCapture: {}, _messageDialogContent: {},
        _updateButtons() {actions.push('normal buttons');}, _sync() {},
        _startTimer() {actions.push('timer');}, _stopTimer() {actions.push('stopped');},
        _stopAltCapture() {}, clearButtons() {},
        addButton(info) {
            return {reactive: true, can_focus: true, ...info,
                add_style_class_name(name) {this.styleClass = name;}};
        },
        setInitialKeyFocus(button) {this.focus = button;},
        async _confirm(signal) {confirmations.push(signal);},
        open() {}, cancel() {this.emit('closed');},
        connect(signal, callback) {signals.set(++id, [signal, callback]); return id;},
        disconnect(key) {signals.delete(key);},
        emit(signal) {for (const [name, callback] of signals.values()) if (name === signal) callback();},
    };
    const original = dialog._confirm;
    class InjectionManager {
        changes = [];
        overrideMethod(object, name, create) {const method = object[name]; this.changes.push([object, name, method]); object[name] = create(method);}
        clear() {for (const [object, name, method] of this.changes.reverse()) object[name] = method;}
    }
    const Class = vm.runInNewContext(`${source}\nRamdriveRestart`, {
        InjectionManager, GLib: {get_language_names: () => ['en_US']},
        Clutter: {KEY_Escape: 27, EVENT_PROPAGATE: 0, EVENT_STOP: 1,
            KeyController: class {connect() {return 1;} disconnect() {} }},
    });
    const controller = new Class(dialog, () => occupied, run);
    return {dialog, controller, confirmations, actions, signals, original, dialogClasses,
        empty: () => {occupied = false;}, fill: () => {occupied = true;}};
}

test('restart has two styled choices and no countdown or automatic confirm', async () => {
    const f = fixture();
    f.dialog._updateButtons(); f.dialog._sync(); f.dialog._startTimer();
    assert.equal(f.controller.buttons.map(button => button.label).join('|'), 'Remove & Restart|Save files');
    assert.deepEqual([...f.dialogClasses], ['infinity-ramdrive-dialog']);
    assert.deepEqual([...f.controller.buttons].map(button => button.styleClass), ['ramdrive-remove', 'ramdrive-save']);
    assert.equal(f.dialog._messageDialogContent.title, 'Files in RAMDrive');
    assert.equal(f.dialog.focus.label, 'Save files');
    assert.equal(f.actions.includes('timer'), false);
    await f.dialog._confirm('ConfirmedReboot');
    assert.deepEqual(f.confirmations, []);
});

for (const [type, signal, button] of [
    [1, 'ConfirmedShutdown', 'Remove & Power Off'],
    [3, 'ConfirmedReboot', 'Remove & Restart'],
]) {
    for (const action of ['clear', 'save']) {
        test(`${action} finishes before GNOME receives ${signal}`, async () => {
            let release;
            const calls = [];
            const f = fixture(type, true, command => {
                calls.push(command);
                return new Promise(resolve => {release = resolve;});
            });
            f.dialog._updateButtons(); f.dialog._sync(); f.dialog._startTimer();
            assert.deepEqual([...f.controller.buttons].map(choice => choice.label), [button, 'Save files']);
            assert.equal(f.actions.includes('timer'), false);
            assert.match(f.dialog._messageDialogContent.description, type === 1 ? /powering off/ : /restarting/);
            const work = f.controller.prepare(action);
            await f.controller.prepare(action);
            await f.dialog._confirm(signal);
            assert.deepEqual(calls, [action]);
            assert.equal(f.controller.buttons.every(button => !button.reactive), true);
            assert.deepEqual(f.confirmations, []);
            f.empty(); release(); await work;
            assert.deepEqual(f.confirmations, [signal]);
        });
    }
}

test('power off catches files that appeared after opening an empty RAMDrive dialog', async () => {
    const f = fixture(1, false);
    f.dialog._updateButtons();
    f.dialog._startTimer();
    assert.equal(f.controller.active, false);
    f.fill();
    await f.dialog._confirm('ConfirmedShutdown');
    assert.equal(f.controller.buttons[0].label, 'Remove & Power Off');
    assert.deepEqual(f.confirmations, []);
});

test('save failure or remaining files stops power off and leaves choices usable', async () => {
    for (const run of [async () => {throw new Error('disk full');}, async () => {}]) {
        const f = fixture(1, true, run);
        f.dialog._updateButtons();
        await f.controller.prepare('save');
        assert.deepEqual(f.confirmations, []);
        assert.equal(f.controller.buttons.every(button => button.reactive), true);
        assert.match(f.dialog._messageDialogContent.description, /^Power off stopped\./);
    }
});

test('cancel or extension disable during saving cannot later restart the system', async () => {
    for (const destroy of [false, true]) {
        let release;
        const f = fixture(2, true, () => new Promise(resolve => {release = resolve;}));
        f.dialog._updateButtons();
        const work = f.controller.prepare('save');
        if (destroy) f.controller.destroy(); else f.dialog.cancel();
        f.empty(); release(); await work;
        assert.deepEqual(f.confirmations, []);
        assert.equal(f.dialogClasses.size, 0);
        if (destroy) {assert.equal(f.signals.size, 0); assert.equal(f.dialog._confirm, f.original);}
    }
});

test('empty RAMDrive and other shutdown types retain the normal dialog', async () => {
    for (const [type, occupied] of [[2, false], [0, true], [1, false]]) {
        const f = fixture(type, occupied);
        f.dialog._updateButtons(); f.dialog._startTimer();
        assert.equal(f.controller.active, false);
        assert.equal(f.actions.includes('normal buttons'), true);
        assert.equal(f.actions.includes('timer'), true);
    }
});
