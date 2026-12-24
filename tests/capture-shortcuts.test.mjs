import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';

const share = new URL('../root/usr/share/', import.meta.url);
const wack = new URL('gnome-shell/extensions/wack-shell@rinzler69-wastaken.github.com/', share);
const source = readFileSync(new URL('captureShortcuts.js', wack), 'utf8')
    .replace(/^import .*;\n/gm, '').replace('export class', 'class');
const area = 'infinity-capture-area';
const stop = 'infinity-stop-recording';

test('new defaults retain native GNOME screenshot and recording keys', () => {
    const defaults = readFileSync(new URL('infinityos/gnome-defaults', share), 'utf8')
        .split('[org/gnome/shell/keybindings]\n')[1].split('\n\n')[0];
    assert.match(defaults, /^screenshot=\['<Shift>Print', '<Super><Shift>3'\]$/m);
    assert.match(defaults, /^show-screen-recording-ui=\['<Ctrl><Shift><Alt>R', '<Super><Shift>5'\]$/m);
    const schema = readFileSync(new URL('schemas/org.gnome.shell.extensions.wack-shell.gschema.xml', wack), 'utf8')
        .replaceAll('&lt;', '<').replaceAll('&gt;', '>');
    assert.ok(schema.split('name="infinity-game-overlay"')[1].split('</key>')[0].includes('<Control><Shift>g'));
    assert.ok(schema.split('name="' + area + '"')[1].split('</key>')[0].includes('<Super><Shift>4'));
    assert.ok(schema.split('name="' + stop + '"')[1].split('</key>')[0].includes('<Super><Control>Escape'));
});

class Signals {
    handlers = new Map();
    connectObject(name, fn, owner) { this.handlers.set(name, {fn, owner}); }
    disconnectObject(owner) {
        for (const [name, handler] of this.handlers)
            if (owner === handler.owner) this.handlers.delete(name);
    }
    emit(name) { this.handlers.get(name)?.fn(); }
}

function fixture() {
    const bindings = new Map();
    const images = [];
    const window = Object.assign(new Signals(), {checked: true});
    const ui = Object.assign(new Signals(), {
        _windowButton: Object.assign(new Signals(), {reactive: true}),
        _shotButton: {checked: true},
        _windowSelectors: [{windows: () => [window]}],
        async open() { this.visible = true; },
        close() { this.visible = false; this.emit('closed'); },
        async _onCaptureButtonClicked() { images.push('window'); },
        recording(active) {
            this.screencast_in_progress = active;
            this.emit('notify::screencast-in-progress');
        },
        async stopScreencast() { this.recording(false); },
    });
    const Main = {
        screenshotUI: ui, layoutManager: new Signals(), sessionMode: new Signals(),
        wm: {
            addKeybinding(name, _settings, _flags, modes, handler) {
                assert.equal(bindings.has(name), false);
                assert.equal(modes & 28, 0, 'must exclude login, lock and unlock');
                bindings.set(name, handler);
            },
            removeKeybinding(name) { bindings.delete(name); },
        },
    };
    class SelectArea {
        _startX = -1;
        _rubberband = {visible: true};
        _grabHelper = {isActorGrabbed: () => true, ungrab: () => this.finish(null)};
        add_action_full(_name, phase, keys) {
            assert.equal(phase, 'capture');
            this.press = key => { keys.key = key; keys.handle(); };
        }
        selectAsync() { return new Promise(resolve => { this.finish = resolve; }); }
        hide() {}
    }
    const Shell = {
        ActionMode: {ALL: 63, NORMAL: 1, OVERVIEW: 2, LOGIN_SCREEN: 4, LOCK_SCREEN: 8, UNLOCK_SCREEN: 16},
        Screenshot: class {
            async screenshot_stage_to_content() { return [{get_texture: () => 'stage'}, 2]; }
        },
    };
    const Capture = vm.runInNewContext(source + '\nCaptureShortcuts', {
        Main, Shell, SelectArea, Meta: {KeyBindingFlags: {}},
        Clutter: {
            KEY_space: 32, KEY_Escape: 27, EventPhase: {CAPTURE: 'capture'},
            KeyController: class {
                connect(_name, handler) { this.handle = handler; }
                get_key() { return [0, this.key]; }
            },
        },
        captureScreenshot: (_texture, geometry) => images.push([...geometry]),
        logError(error) { throw error; },
    });
    return {controller: new Capture({}), bindings, images, Main, ui, window};
}

test('region uses physical pixels, ignores repeats and never saves empty clicks or cancelled drags', async () => {
    const {controller, bindings, images, Main} = fixture();
    const rect = {x: 4, y: 7, width: 23, height: 45};
    const run = bindings.get(area);
    const first = run();
    const selector = controller._request.selector;
    await run();
    selector.finish(rect);
    await first;
    const second = run();
    controller._request.selector._rubberband.visible = false;
    controller._request.selector.finish(rect);
    await second;
    const third = run();
    Main.layoutManager.emit('monitors-changed');
    await third;
    const fourth = run();
    controller._request.selector.finish(rect);
    await Promise.resolve();
    Main.sessionMode.isLocked = true;
    Main.sessionMode.emit('updated');
    await fourth;
    await run();
    assert.equal(controller._request, null);
    assert.deepEqual(images, [[8, 14, 46, 90]]);
});

test('one-click capture ends after one window, changing modes or closing the picker', async () => {
    for (const action of ['click', 'mode', 'close']) {
        const {controller, bindings, ui, window, images} = fixture();
        const pending = bindings.get(area)();
        controller._request.selector.press(32);
        await pending;
        assert.ok(ui._windowButton.checked);
        if (action === 'mode') ui._windowButton.emit('notify::checked');
        if (action === 'close') ui.emit('closed');
        window.emit('clicked');
        window.emit('clicked');
        assert.deepEqual(images, action === 'click' ? ['window'] : []);
        assert.equal(window.handlers.size, 0);
    }
});

test('stop only binds during a recording and disabling releases all grabs', async () => {
    const {controller, bindings, ui} = fixture();
    assert.equal(bindings.has(stop), false);
    ui.recording(true);
    ui.recording(true);
    await bindings.get(stop)();
    assert.equal(bindings.has(stop), false);
    const pending = bindings.get(area)();
    controller.destroy();
    await pending;
    ui.recording(true);
    assert.equal(bindings.size, 0);
    assert.equal(controller._request, null);
});

test('Escape during the selection fade cancels even with a completed rectangle', async () => {
    const {controller, bindings, images} = fixture();
    const pending = bindings.get(area)();
    const selector = controller._request.selector;
    selector._startX = 12;
    selector.press(27);
    selector.finish({x: 12, y: 8, width: 80, height: 45});
    await pending;
    assert.deepEqual(images, []);
    assert.equal(controller._request, null);
});

test('Space with no capturable windows closes the picker without switching tools', async () => {
    const {controller, bindings, images, ui} = fixture();
    ui._windowButton.reactive = false;
    const pending = bindings.get(area)();
    controller._request.selector.press(32);
    await pending;
    assert.equal(ui.visible, false);
    assert.deepEqual(images, []);
    assert.equal(controller._request, null);
});

test('the game overlay shares the stop shortcut with the native recorder', () => {
    const {controller, bindings, ui} = fixture();
    let stopped = 0;
    controller.setGameStop(() => stopped++);
    bindings.get(stop)();
    assert.equal(stopped, 1);
    ui.recording(true);
    controller.setGameStop(null);
    bindings.get(stop)();
    assert.equal(stopped, 1);
    assert.equal(ui.screencast_in_progress, false);
    assert.equal(bindings.has(stop), false);
});
