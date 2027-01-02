import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {dockWindows, excludeFromDock, hasTaskTitle, isPlaceholderSize} from '../root/usr/share/gnome-shell/extensions/dash2dock-animated@infinityos.org/dock-apps.mjs';
const source = readFileSync(new URL('../root/usr/share/gnome-shell/extensions/dash2dock-animated@infinityos.org/dock.js', import.meta.url), 'utf8');
// Exercise the complete method, stopping at the following method declaration.
const start = source.indexOf('    _inspectIcon(c) {');
const end = source.indexOf('\n    }', start) + 6;
const inspect = new Function('excludeFromDock', `return ({${source.slice(start, end)}})._inspectIcon`)(excludeFromDock);
test('Updater is excluded from dock layout and animation icons', () => {
    const icon = {visible: true, child: {app: {get_id: () => 'org.infinityos.Updater.desktop'}},
        hide() { this.visible = false; }};
    assert.equal(inspect.call({}, icon), false);
    assert.equal(icon.visible, false);
});

test('window identity filters the drawer and dialogs behind a generic launcher', () => {
    const drawer = {get_gtk_application_id: () => 'org.infinityos.Updater'};
    const history = {get_transient_for: () => drawer};
    for (const window of [drawer, history, {get_wm_class: () => 'org.infinityos.Updater'}]) {
        const app = {get_id: () => 'window:7', get_windows: () => [window]};
        assert.equal(excludeFromDock(app), true);
        const icon = {child: {app, reactive: true}, hide() { this.visible = false; }};
        assert.equal(inspect.call({}, icon), false);
        assert.equal(icon.child.reactive, false);
    }
});

test('window-backed helpers stay out while real unregistered windows remain usable', () => {
    let windows = [];
    const app = {is_window_backed: () => true, get_windows: () => windows};
    assert.equal(excludeFromDock(app), true);
    windows = [{skip_taskbar: true}, {is_override_redirect: () => true}];
    assert.equal(excludeFromDock(app), true);
    windows.push({minimized: true, get_title: () => 'Document viewer'});
    assert.equal(excludeFromDock(app), false);
    assert.equal(excludeFromDock({get_windows: () => []}), false);
});

test('background script launchers are hidden and cannot keep a dock hit target', () => {
    const helper = {get_wm_class_instance: () => '/usr/libexec/infinityos-check-example'};
    const app = {get_windows: () => [helper], is_window_backed: () => true};
    let closed = false, hiddenLabel = false;
    const icon = {visible: true, child: {app, reactive: true, _menu: {close() { closed = true; }}},
        hideLabel() { hiddenLabel = true; }, hide() { this.visible = false; }};
    assert.equal(inspect.call({}, icon), false);
    assert.equal(icon.visible, false);
    assert.equal(icon.child.reactive, false);
    assert.equal(closed, true);
    assert.equal(hiddenLabel, true);
    assert.deepEqual(dockWindows(app), []);
    assert.equal(excludeFromDock({get_name: () => 'sh', is_window_backed: () => true,
        get_windows: () => [{get_window_type: () => 0}]}), true);
});

test('utility and transient windows are excluded from the dock independently of a minimized real app', () => {
    const dialog = {get_transient_for: () => ({}), get_window_type: () => 4};
    const utility = {get_window_type: () => 7};
    const splash = {get_gtk_application_id: () => 'org.infinityos.SteamBoot'};
    const real = {get_wm_class: () => 'Terminal', get_window_type: () => 0, minimized: true};
    const windows = [dialog, utility, splash];
    const app = {is_window_backed: () => true, get_windows: () => windows};
    assert.equal(excludeFromDock(app), true);
    windows.push(real);
    assert.equal(excludeFromDock(app), false);
    assert.deepEqual(dockWindows(app), [real]);
    const favorite = {get_windows: () => [dialog], is_window_backed: () => false};
    assert.equal(excludeFromDock(favorite), true);
    assert.equal(excludeFromDock(favorite, true), false);
});

test('Shell-tracked sh desktop entries and late shell titles never become clickable', () => {
    const sh = {get_id: () => 'sh.desktop', get_name: () => 'sh',
        is_window_backed: () => false, get_windows: () => []};
    assert.equal(excludeFromDock(sh, true), true);
    assert.equal(excludeFromDock({...sh, get_id: () => 'window:12', get_name: () => 'sh'}), true);
    const terminal = {get_wm_class: () => 'org.gnome.Console', get_title: () => 'sh'};
    assert.equal(excludeFromDock({get_windows: () => [terminal], is_window_backed: () => true}), false);
    const helper = {get_title: () => 'sh'};
    const app = {is_window_backed: () => true, get_windows: () => [helper]};
    const waiter = {child: {app, reactive: true}, hide() { this.visible = false; }};
    assert.equal(inspect.call({}, waiter), false);
    assert.equal(waiter.child.reactive, false);
    assert.equal(waiter._filteredFromDock, true);
    assert.deepEqual(dockWindows(app), []);
});

test('desktop, session helpers and uninitialized surfaces have no running tile or dot', () => {
    const app = window => ({get_id: () => 'window:9', get_windows: () => [window]});
    for (const id of ['com.rastersoft.ding', 'ding.js', 'infinity-updater',
        'infinity-security-monitor', 'gsd-xsettings', 'ibus-extension-gtk3', 'mutter-x11-frames', 'prlcc']) {
        const helper = app({get_window_type: () => 0, get_wm_class: () => id});
        assert.equal(excludeFromDock(helper), true, id);
        assert.deepEqual(dockWindows(helper), [], id);
    }
    for (const title of ['', 'Desktop Icons 1', '/usr/bin/python3', 'worker.py',
        'worker.js', 'gjs -m /tmp/worker.js', 'run']) {
        assert.equal(excludeFromDock(app({get_title: () => title})), true, title);
    }
    assert.equal(excludeFromDock({...app({get_title: () => 'Background'}),
        get_name: () => 'gjs -m /tmp/worker.js'}), true);
    assert.equal(excludeFromDock(app({get_wm_class: () => 'run'})), true);
    const runtime = title => app({get_wm_class: () => 'python3', get_title: () => title});
    assert.equal(excludeFromDock(runtime('python3')), true);
    assert.equal(excludeFromDock(runtime('Photo editor')), false);
    const normal = {get_wm_class: () => 'MyApp', get_title: () => 'run'};
    assert.deepEqual(dockWindows(app(normal)), [normal]);
    assert.deepEqual(dockWindows(app({...normal, get_frame_rect: () => ({width: 1, height: 1})})), []);
    const entry = {get_app_info: () => ({get_nodisplay: () => true, get_icon: () => null})};
    assert.equal(excludeFromDock(entry), true);
    assert.equal(excludeFromDock({get_app_info: () => ({get_nodisplay: () => false, get_icon: () => null})}), false);
});

test('idle dock refreshes on late metadata and restores a real application without pointer input', () => {
    const ext = readFileSync(new URL('../root/usr/share/gnome-shell/extensions/dash2dock-animated@infinityos.org/extension.js', import.meta.url), 'utf8');
    const methods = ext.slice(ext.indexOf('  _queueDockWindowRefresh() {'), ext.indexOf('  _addEvents() {'));
    let idle, title = '', id, width = 300, type = 0, visible;
    const signals = new Map();
    const window = {
        get_title: () => title, get_wm_class: () => id, get_window_type: () => type,
        get_frame_rect: () => ({width, height: width}),
        connectObject(...args) {
            for (let i = 0; i < args.length - 1; i += 2) signals.set(args[i], args[i + 1]);
        },
        disconnectObject() { signals.clear(); },
    };
    const app = {get_id: () => 'window:17', get_windows: () => [window]};
    const GLib = {idle_add(_priority, callback) { assert.equal(idle, undefined); idle = callback; return 42; }};
    const Watcher = new Function('GLib', 'hasTaskTitle', 'isPlaceholderSize',
        'return class {' + methods + '}')(GLib, hasTaskTitle, isPlaceholderSize);
    const watcher = new Watcher();
    watcher._dockWindows = new Set();
    watcher._unmanagedWindows = new WeakSet();
    let hideChecks = 0;
    watcher.checkHide = () => { hideChecks++; };
    watcher._onAppsChanged = () => { visible = !excludeFromDock(app); };
    const flush = () => { const callback = idle; idle = undefined; callback(); };
    watcher._watchDockWindow(window);
    const targets = [];
    watcher._updateWindowTarget = w => targets.push(w);
    for (const minimized of [true, false]) {
        window.minimized = minimized;
        signals.get('notify::minimized')();
    }
    assert.deepEqual(targets, [window, window]);
    assert.equal(hideChecks, 2);
    hideChecks = 0;
    title = 'Editor';
    signals.get('notify::title')();
    signals.get('notify::skip-taskbar')();
    flush();
    assert.equal(visible, true);
    title = 'Other document'; signals.get('notify::title')();
    assert.equal(idle, undefined);
    id = 'com.rastersoft.ding'; signals.get('notify::gtk-application-id')(); flush();
    assert.equal(visible, false);
    id = 'Viewer'; type = 1; signals.get('notify::window-type')(); flush();
    assert.equal(visible, false);
    type = 0; width = 1; signals.get('size-changed')(); flush();
    assert.equal(visible, false);
    width = 350; signals.get('size-changed')(); flush();
    assert.equal(visible, true);
    signals.get('unmanaged')(); flush();
    assert.equal(watcher._dockWindows.size, 0);
    assert.equal(watcher._unmanagedWindows.has(window), true);
    assert.equal(hideChecks, 6);
    assert.equal(signals.size, 0);
});
