import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';

const source = readFileSync(
    new URL('../root/usr/share/gnome-shell/extensions/infinity-security@infinityos.org/extension.js', import.meta.url),
    'utf8'
).replace(/^import .*;\n/gm, '').replace('export default class', 'class');

function createHarness({mode = 'unlock-dialog', lang = 'en_US.UTF-8', state = null} = {}) {
    let currentState = state;
    const notifications = [];
    const timers = new Map();
    const shieldChildren = [];
    let nextTimer = 1;

    class MockActor {
        constructor(props = {}) {
            Object.assign(this, props);
            this.children = [];
            this.classes = new Set((props.style_class ?? '').split(/\s+/).filter(Boolean));
            this.x = 0;
            this.y = 0;
            this.width = 72;
            this.height = 54;
            this.rotation_angle_z = 0;
        }
        add_child(child) { this.children.push(child); }
        set_child(child) { this.child = child; }
        add_style_class_name(cls) { this.classes.add(cls); }
        remove_style_class_name(cls) { this.classes.delete(cls); }
        get_preferred_width() { return [this.width, this.width]; }
        get_preferred_height() { return [this.height, this.height]; }
        set_position(x, y) { this.x = x; this.y = y; }
        connect() { return 1; }
        disconnect() {}
        destroy() { this.destroyed = true; }
    }

    const Main = {
        sessionMode: {currentMode: mode, connect: () => 1, disconnect() {}},
        screenShield: {active: false, locked: false, connect: () => 1, disconnect() {}},
        layoutManager: {
            primaryMonitor: {x: 0, y: 0, width: 1920, height: 1080},
            screenShieldGroup: {add_child: child => shieldChildren.push(child)},
            connect: () => 1,
            disconnect() {},
        },
        notify: (title, body) => notifications.push({title, body}),
    };

    const GLib = {
        PRIORITY_DEFAULT: 0,
        SOURCE_CONTINUE: true,
        SOURCE_REMOVE: false,
        FileTest: {EXISTS: 1},
        get_user_cache_dir: () => '/tmp/cache',
        build_filenamev: parts => parts.join('/'),
        mkdir_with_parents() {},
        get_language_names: () => [lang],
        getenv: () => null,
        file_test: () => false,
        file_get_contents: () => currentState
            ? [true, Buffer.from(JSON.stringify(currentState))]
            : [false, new Uint8Array()],
        timeout_add(_prio, _ms, cb) {
            const id = nextTimer++;
            timers.set(id, cb);
            return id;
        },
        Source: {remove: id => timers.delete(id)},
    };

    const Gio = {
        FileMonitorFlags: {NONE: 0},
        SubprocessFlags: {NONE: 0},
        icon_new_for_string: p => ({path: p}),
        File: {new_for_path: () => ({monitor_directory: () => ({connect: () => 1, disconnect() {}, cancel() {}})})},
        Subprocess: {new() {}},
    };

    const Clutter = {
        Orientation: {VERTICAL: 1},
        ActorAlign: {CENTER: 2, END: 3},
        BinLayout: class {},
    };
    const Graphene = {Point: class { constructor(p) { Object.assign(this, p); } }};
    const St = {BoxLayout: MockActor, Widget: MockActor, Icon: MockActor, Bin: MockActor, Label: MockActor};

    const ext = vm.runInNewContext(`${source}\nnew InfinitySecurityExtension()`, {
        Extension: class { constructor() { this.path = '/ext'; } },
        Clutter, Gio, GLib, Graphene, St, Main, TextDecoder, TextEncoder, console,
    });
    ext.path = '/ext';
    ext.enable();

    return {
        ext, Main, timers, notifications, shieldChildren,
        setState(next) { currentState = next; ext._refreshState(); },
    };
}

test('lockscreen shows white shield and Secured at bottom-right and hides in user session', () => {
    const {ext, Main, shieldChildren} = createHarness({mode: 'unlock-dialog'});
    assert.equal(shieldChildren.length, 1);
    assert.equal(ext._widget.visible, true);
    assert.equal(ext._label.text, 'Secured');
    assert.equal(ext._spinnerBadge.visible, false);
    assert.equal(ext._widget.x, 1920 - 72 - 28);
    assert.equal(ext._widget.y, 1080 - 54 - 24);

    Main.sessionMode.currentMode = 'user';
    ext._onSessionStateChanged();
    assert.equal(ext._widget.visible, false);
    ext.disable();
});

test('scanning state displays Scanning label and animates small spinner until paused or unlocked', () => {
    const {ext, Main, timers, setState} = createHarness({
        mode: 'unlock-dialog',
        state: {status: 'scanning', lockscreen_scanning: true, paused: false, threats_count: 0},
    });
    assert.equal(ext._label.text, 'Scanning');
    assert.equal(ext._spinnerBadge.visible, true);
    assert.equal(timers.size, 1);

    const tick = [...timers.values()][0];
    tick();
    assert.equal(ext._spinnerIcon.rotation_angle_z, 24);

    // Pausing or unlocking stops spinner and restores clean Secured display
    setState({status: 'secured', lockscreen_scanning: true, paused: true, threats_count: 0});
    assert.equal(ext._label.text, 'Secured');
    assert.equal(ext._spinnerBadge.visible, false);
    assert.equal(timers.size, 0);
    assert.equal(ext._spinnerIcon.rotation_angle_z, 0);

    // Re-enter scanning, then unlock directly without state file changing first
    setState({status: 'scanning', lockscreen_scanning: true, paused: false, threats_count: 0});
    assert.equal(ext._spinnerBadge.visible, true);

    Main.sessionMode.currentMode = 'user';
    ext._onSessionStateChanged();
    assert.equal(ext._widget.visible, false);
    assert.equal(ext._spinnerBadge.visible, false);
    assert.equal(timers.size, 0);
    ext.disable();
});

test('threat detection shows privacy-safe Threat found on lockscreen and notifies once upon unlock', () => {
    const {ext, Main, notifications} = createHarness({
        mode: 'unlock-dialog',
        lang: 'pl_PL.UTF-8',
        state: {status: 'threat_found', lockscreen_scanning: false, paused: false, threats_count: 2},
    });
    assert.equal(ext._label.text, 'Wykryto zagrożenie');
    assert.ok(ext._shieldIcon.classes.has('infinity-lockscreen-shield-alert'));
    assert.equal(notifications.length, 0);

    Main.sessionMode.currentMode = 'user';
    ext._onSessionStateChanged();
    assert.equal(notifications.length, 1);
    assert.equal(notifications[0].title, 'Alert bezpieczeństwa');
    ext.disable();
});
