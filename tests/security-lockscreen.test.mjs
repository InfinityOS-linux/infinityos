import {dgettextFor} from './gettext.mjs';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';

const source = readFileSync(
    new URL('../root/usr/share/gnome-shell/extensions/infinity-security@infinityos.org/extension.js', import.meta.url),
    'utf8'
).replace(/^import .*;\n/gm, '').replace('export default class', 'class');

function createHarness({mode = 'unlock-dialog', lang = 'en_US.UTF-8', state = null, asyncEase = false} = {}) {
    let currentState = state;
    let stateFileExists = state !== null;
    const notifications = [];
    const commands = [];
    const timers = new Map();
    const uiChildren = [];
    const dbusCalls = [];
    const stageListeners = new Map();
    const easeCalls = [];
    let nextId = 1;

    class MockTransition {
        constructor(props = {}) {
            this.property_name = props.property_name;
        }
        set_from(v) { this.from = v; }
        set_to(v) { this.to = v; }
        set_duration(v) { this.duration = v; }
        set_progress_mode(v) { this.mode = v; }
        set_repeat_count(v) { this.repeatCount = v; }
    }

    class MockActor {
        constructor(props = {}) {
            Object.assign(this, props);
            this.children = [];
            this.transitions = new Map();
            this.classes = new Set((props.style_class ?? '').split(/\s+/).filter(Boolean));
            this.x = props.x ?? 0;
            this.y = props.y ?? 0;
            this.width = props.width ?? 72;
            this.height = props.height ?? 54;
            this.opacity = props.opacity ?? 255;
            this.translation_y = 0;
            this.scale_x = 1;
            this.scale_y = 1;
            this.rotation_angle_z = 0;
        }
        add_child(child) { child._parent = this; this.children.push(child); }
        get_parent() { return this._parent; }
        set_child(child) { this.child = child; }
        add_style_class_name(cls) { this.classes.add(cls); }
        remove_style_class_name(cls) { this.classes.delete(cls); }
        get_preferred_width() { return [this.width, this.width]; }
        get_preferred_height() { return [this.height, this.height]; }
        set_position(x, y) { this.x = x; this.y = y; }
        set_size(w, h) { this.width = w; this.height = h; }
        set_width(w) { this.width = w; }
        add_transition(name, tr) { this.transitions.set(name, tr); }
        get_transition(name) { return this.transitions.get(name) ?? null; }
        remove_transition(name) { this.transitions.delete(name); }
        remove_all_transitions() { this.transitions.clear(); }
        ease(params) {
            easeCalls.push({actor: this, params});
            if (!asyncEase) {
                for (const k of ['opacity', 'translation_x', 'translation_y', 'scale_x', 'scale_y']) {
                    if (k in params)
                        this[k] = params[k];
                }
                params.onComplete?.();
            } else {
                this._pendingEase = params;
            }
        }
        finishEase() {
            const p = this._pendingEase;
            if (!p)
                return;
            this._pendingEase = null;
            for (const k of ['opacity', 'translation_x', 'translation_y', 'scale_x', 'scale_y']) {
                if (k in p)
                    this[k] = p[k];
            }
            p.onComplete?.();
        }
        connect() { return nextId++; }
        disconnect() {}
        destroy() { this.destroyed = true; }
    }

    const Main = {
        sessionMode: {currentMode: mode, connect: () => nextId++, disconnect() {}},
        screenShield: {active: false, locked: false, connect: () => nextId++, disconnect() {}},
        layoutManager: {
            primaryMonitor: {x: 0, y: 0, width: 1920, height: 1080},
            uiGroup: {
                add_child: child => { child._parent = Main.layoutManager.uiGroup; uiChildren.push(child); },
                set_child_below_sibling() {},
            },
            screenShieldGroup: {add_child() {}},
            connect: () => nextId++,
            disconnect() {},
        },
        notify: (title, body) => notifications.push({title, body}),
    };

    const Meta = {IdleMonitorWatchFlags: {UNINHIBITABLE: 1, START_NOW: 2}};
    const idleWatches = new Map();
    const wakeWatches = new Map();
    const idleMonitor = {
        add_idle_watch_full(ms, cb, flags) {
            assert.equal(ms, 6000);
            assert.equal(flags, Meta.IdleMonitorWatchFlags.UNINHIBITABLE | Meta.IdleMonitorWatchFlags.START_NOW);
            const id = nextId++;
            idleWatches.set(id, cb);
            return id;
        },
        add_user_active_watch(cb) {
            const id = nextId++;
            wakeWatches.set(id, cb);
            return id;
        },
        remove_watch(id) { idleWatches.delete(id); wakeWatches.delete(id); },
    };
    const global = {
        backend: {get_core_idle_monitor: () => idleMonitor},
        stage: {
            width: 1920,
            height: 1080,
            connect(sig, cb) {
                const id = nextId++;
                stageListeners.set(id, {sig, cb});
                return id;
            },
            disconnect(id) { stageListeners.delete(id); },
        },
    };

    const GLib = {
        PRIORITY_DEFAULT: 0,
        SOURCE_CONTINUE: true,
        SOURCE_REMOVE: false,
        FileTest: {EXISTS: 1},
        Variant: class { constructor(sig, val) { this.sig = sig; this.val = val; } },
        VariantType: class { constructor(sig) { this.sig = sig; } },
        get_user_cache_dir: () => '/tmp/cache',
        build_filenamev: parts => parts.join('/'),
        mkdir_with_parents() {},
        dgettext: dgettextFor(lang),
        getenv: () => null,
        file_test: p => p.endsWith('state.json') ? stateFileExists : false,
        file_get_contents: () => currentState
            ? [true, Buffer.from(JSON.stringify(currentState))]
            : [false, new Uint8Array()],
        timeout_add(_prio, ms, cb) {
            const id = nextId++;
            timers.set(id, {ms, cb});
            return id;
        },
        timeout_add_seconds(_prio, sec, cb) {
            const id = nextId++;
            timers.set(id, {ms: sec * 1000, cb, poll: true});
            return id;
        },
        Source: {remove: id => timers.delete(id)},
    };

    const Gio = {
        FileMonitorFlags: {NONE: 0},
        SubprocessFlags: {NONE: 0, STDOUT_SILENCE: 1, STDERR_SILENCE: 2},
        DBusCallFlags: {NONE: 0},
        DBus: {
            session: {
                call(_bus, _path, _iface, method, params, _replyType, _flags, _timeout, _cancel, cb) {
                    dbusCalls.push({method, params});
                    if (method === 'Inhibit')
                        cb?.(this, {cookie: 42});
                },
                call_finish: () => ({deepUnpack: () => [42]}),
            },
        },
        icon_new_for_string: p => ({path: p}),
        File: {new_for_path: () => ({monitor_directory: () => ({connect: () => nextId++, disconnect() {}, cancel() {}})})},
        Subprocess: {new(argv) { commands.push(Array.from(argv)); }},
    };

    const Clutter = {
        Orientation: {VERTICAL: 1},
        ActorAlign: {CENTER: 2, END: 3},
        AnimationMode: {LINEAR: 0, EASE_OUT_QUAD: 1, EASE_OUT_CUBIC: 2, EASE_IN_CUBIC: 3, EASE_IN_OUT_SINE: 4},
        EventType: {MOTION: 1, BUTTON_PRESS: 2, KEY_PRESS: 3, TOUCH_BEGIN: 4, TOUCH_UPDATE: 5, SCROLL: 6},
        EVENT_PROPAGATE: false,
        BinLayout: class {},
        PropertyTransition: MockTransition,
    };
    const Graphene = {Point: class { constructor(p) { Object.assign(this, p); } }};
    const St = {BoxLayout: MockActor, Widget: MockActor, Icon: MockActor, Bin: MockActor, Label: MockActor};

    const ext = vm.runInNewContext(`${source}\nnew InfinitySecurityExtension()`, {
        Extension: class { constructor() { this.path = '/ext'; } },
        Clutter, Gio, GLib, Graphene, Meta, St, Main, global, TextDecoder, TextEncoder, console,
    });
    ext.path = '/ext';
    ext.enable();

    return {
        ext, Main, Clutter, timers, notifications, commands, uiChildren, dbusCalls, stageListeners, easeCalls,
        setState(next, exists = next !== null) {
            currentState = next;
            stateFileExists = exists;
            ext._refreshState();
        },
        idleWatches, wakeWatches,
        becomeIdle() { for (const cb of idleWatches.values()) cb(); },
        becomeActive() {
            for (const [id, cb] of wakeWatches) {
                wakeWatches.delete(id);
                cb();
            }
        },
    };
}

test('lockscreen animates shield in on lock and animates disappear on unlock', () => {
    const {ext, Main} = createHarness({mode: 'user', asyncEase: true});
    assert.equal(ext._widget.visible, false);

    // Lock screen -> starts entrance animation
    Main.sessionMode.currentMode = 'unlock-dialog';
    ext._onSessionStateChanged();
    assert.equal(ext._widget.visible, true);
    assert.equal(ext._widget._pendingEase.opacity, 255);
    assert.equal(ext._widget._pendingEase.translation_y, 0);
    ext._widget.finishEase();
    assert.equal(ext._widget.opacity, 255);
    assert.equal(ext._label.text, 'Scan pending');
    assert.equal(ext._widget.x, 1920 - 140);
    assert.equal(ext._widget.width, 140);
    assert.equal(ext._widget.y, 1080 - 54 - 24);

    // Unlock -> plays disappear animation before hiding actor (even if screenShield.active is still true during curtain lift)
    Main.sessionMode.currentMode = 'user';
    Main.screenShield.active = true;
    Main.screenShield.locked = false;
    ext._onSessionStateChanged();
    assert.equal(ext._widget.visible, true); // Still visible during 260ms fade-out
    assert.equal(ext._widget._pendingEase.opacity, 0);
    assert.equal(ext._widget._pendingEase.translation_y, 10);
    ext._widget.finishEase();
    assert.equal(ext._widget.visible, false);
    assert.equal(ext._widget.opacity, 0);
    Main.screenShield.active = false;
    ext.disable();
});

test('scanning shows Scanning (5%) without moving the shield, continuous spinner, and resists transient null reads', () => {
    const {ext, setState} = createHarness({
        mode: 'unlock-dialog',
        state: {status: 'scanning', lockscreen_scanning: true, paused: false, percent: 5, threats_count: 0},
    });
    assert.equal(ext._label.text, 'Scanning (5%)');
    assert.equal(ext._spinnerBadge.visible, true);
    // The widget occupies a fixed slot so the shield never jumps when the label grows.
    const anchor = {x: ext._widget.x, width: ext._widget.width};
    assert.equal(anchor.width, 140);
    assert.equal(anchor.x, 1920 - 140);
    const spin = ext._spinnerIcon.get_transition('infinity-spin');
    assert.ok(spin);
    assert.equal(spin.repeatCount, -1);

    // Simulate transient empty read mid-atomic-rename while state.json still exists
    setState(null, true);
    assert.equal(ext._label.text, 'Scanning (5%)');
    assert.equal(ext._spinnerBadge.visible, true);
    assert.ok(ext._spinnerIcon.get_transition('infinity-spin'));

    // Progress updates to 42%
    setState({status: 'scanning', lockscreen_scanning: true, paused: false, percent: 42, threats_count: 0});
    assert.equal(ext._label.text, 'Scanning (42%)');
    ext._widget.width = 96; // label natural width change must not shift the slot
    ext._reposition();
    setState({status: 'secured', lockscreen_scanning: false, paused: false, percent: 100, threats_count: 0});
    assert.equal(ext._label.text, 'Secured');
    assert.deepEqual({x: ext._widget.x, width: ext._widget.width}, anchor);
    ext.disable();
});

test('lockscreen scan inhibits sleep, wakes on compositor activity and releases its watches on finish', () => {
    const {ext, dbusCalls, becomeIdle, becomeActive, idleWatches, wakeWatches, setState} = createHarness({
        mode: 'unlock-dialog',
        state: {status: 'scanning', lockscreen_scanning: true, paused: false, percent: 12, threats_count: 0},
    });

    // SessionManager.Inhibit called with flags 12 (SUSPEND | IDLE) and signature '(susu)'
    assert.equal(dbusCalls.length, 1);
    assert.equal(dbusCalls[0].method, 'Inhibit');
    assert.equal(dbusCalls[0].params.sig, '(susu)');
    assert.equal(dbusCalls[0].params.val[3], 12);
    assert.ok(ext._dimVeil);
    assert.equal(ext._dimVeil.opacity, 0);

    assert.equal(idleWatches.size, 1);
    becomeIdle();
    assert.equal(ext._dimVeil.opacity, 185);
    assert.equal(ext._widget.opacity, 165);
    assert.equal(wakeWatches.size, 1);

    becomeActive();
    assert.equal(ext._dimVeil.opacity, 0);
    assert.equal(ext._widget.opacity, 255);
    assert.equal(wakeWatches.size, 0);
    becomeIdle();
    assert.equal(wakeWatches.size, 1);

    // Scan finishes (100% -> Secured) -> releases sleep inhibitor so PC can sleep!
    setState({status: 'secured', lockscreen_scanning: false, paused: false, percent: 100, threats_count: 0});
    assert.equal(ext._label.text, 'Secured');
    assert.equal(ext._spinnerBadge.visible, false);
    assert.equal(dbusCalls.at(-1).method, 'Uninhibit');
    assert.equal(ext._dimVeil, null);
    assert.equal(idleWatches.size, 0);
    assert.equal(wakeWatches.size, 0);
    ext.disable();
});

test('Polish localization formats Skanowanie (5%) and notifies once upon unlock on threats', () => {
    const {ext, Main, notifications, commands, setState} = createHarness({
        mode: 'unlock-dialog',
        lang: 'pl_PL.UTF-8',
        state: {status: 'scanning', lockscreen_scanning: true, paused: false, percent: 5, threats_count: 0},
    });
    assert.equal(ext._label.text, 'Skanowanie (5%)');

    setState({status: 'threat_found', lockscreen_scanning: false, paused: false, percent: 100, threats_count: 2});
    assert.equal(ext._label.text, 'Wykryto zagrożenie');
    assert.ok(ext._shieldIcon.classes.has('infinity-lockscreen-shield-alert'));
    assert.equal(notifications.length, 0);
    const reviews = () => commands.filter(([program]) => program === '/usr/libexec/infinityos-review-threats');
    assert.equal(reviews().length, 0);

    Main.sessionMode.currentMode = 'user';
    ext._onSessionStateChanged();
    assert.equal(notifications.length, 1);
    assert.equal(notifications[0].title, 'Alert bezpieczeństwa');
    ext._onSessionStateChanged();
    assert.equal(reviews().length, 1);
    ext.disable();
});

test('unplugging releases inhibitors, preserves progress and gives alerts priority', () => {
    const {ext, dbusCalls, setState} = createHarness({
        state: {lockscreen_scanning: true, percent: 35, automatic_state: 'running'},
    });
    const waiting = {lockscreen_scanning: true, paused: true, percent: 35, automatic_state: 'power'};
    setState(waiting);
    assert.equal(ext._spinnerBadge.visible, false);
    assert.equal(ext._dimVeil, null);
    assert.equal(dbusCalls.at(-1).method, 'Uninhibit');
    assert.match(ext._label.text, /power.*35%/s);
    setState({...waiting, automatic_state: 'waiting'});
    assert.match(ext._label.text, /Paused.*35%/);
    setState({...waiting, automatic_state: 'retry'});
    assert.equal(ext._label.text, 'Scan incomplete');
    setState({...waiting, threats_count: 1});
    assert.equal(ext._label.text, 'Threat found');
    setState({...waiting, threats_count: 1, paused: false, automatic_state: 'running'});
    assert.equal(ext._label.text, 'Threat found');
    assert.equal(ext._spinnerBadge.visible, true);
    ext.disable();
});

test('manual scanning and waiting for power never block sleep', () => {
    const {ext, dbusCalls, setState} = createHarness({
        lang: 'pl_PL.UTF-8', state: {automatic_state: 'power'},
    });
    assert.match(ext._label.text, /zasilanie/);
    setState({manual_scanning: true, automatic_state: 'power', percent: 12});
    assert.equal(ext._label.text, 'Skanowanie (12%)');
    assert.equal(dbusCalls.length, 0);
    ext.disable();
});

test('only completed coverage can display Secured', () => {
    const {ext, setState} = createHarness();
    assert.equal(ext._label.text, 'Scan pending');
    setState({status: 'pending', threats_count: 0});
    assert.equal(ext._label.text, 'Scan pending');
    setState({status: 'incomplete', automatic_state: 'cooldown'});
    assert.equal(ext._label.text, 'Scan incomplete');
    setState({status: 'secured', automatic_state: 'cooldown'});
    assert.equal(ext._label.text, 'Secured');
    ext.disable();
});
