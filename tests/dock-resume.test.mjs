import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';

const base = '../root/usr/share/gnome-shell/extensions/dash2dock-animated@infinityos.org/';
const source = readFileSync(new URL(base + 'extension.js', import.meta.url), 'utf8');
const body = source.slice(source.indexOf('export default class')).replace('export default', 'return');

function fixture() {
  let next = 0;
  const pending = new Map();
  const GLib = {
    timeout_add(_priority, _delay, fn) { pending.set(++next, fn); return next; },
    Source: {remove(id) { pending.delete(id); }},
  };
  const events = () => ({
    connectObject(...args) {
      for (let i = 0; i < args.length - 1; i += 2) this[args[i]] = args[i + 1];
    },
    disconnectObject() {},
  });
  const sessionMode = Object.assign(events(), {currentMode: 'user'});
  const monitor = {index: 0, x: 0, y: 0, width: 1920, height: 1080};
  const layoutManager = Object.assign(events(), {monitors: [monitor], primaryIndex: 0});
  const login = events();
  const Main = {layoutManager, sessionMode, overview: events(), messageTray: events(), extensionManager: events()};
  const global = {infinityosDockEntrancePlayed: true, display: events(), stage: events(), get_window_actors: () => []};
  const singleton = {get_default: events, get_for_stage: events};
  const Ext = new Function('Extension', 'Main', 'GLib', 'LoginManager', 'global', 'Shell', 'St', 'Fav',
    'SERVICES_UPDATE_INTERVAL', body)(class {}, Main, GLib, {getLoginManager: () => login}, global,
      {AppSystem: singleton, WindowTracker: singleton}, {TextureCache: singleton, ThemeContext: singleton},
      {getAppFavorites: events}, 2500);
  const ext = new Ext();
  const timer = {runLoop() {}, runOnce(fn) { GLib.timeout_add(0, 0, fn); }};
  Object.assign(ext, {
    docks: [], services: {}, _config: {}, multi_monitor_preference: 1,
    _loTimer: timer, _timer: timer, _updateWidgetStyle() {},
    createDock(index = layoutManager.primaryIndex, config = null) {
      const dock = {
        _monitorIndex: index, _config: config, attached: true, visible: true,
        get_stage() { return this.attached ? global.stage : null; },
        layout() { this._monitor = layoutManager.monitors[index]; },
        _beginAnimation() { assert.ok(this.attached); }, _debounceEndAnimation() {},
        autohider: {destroy() {}, _debounceCheckHide() {}},
        undock() { this.attached = false; }, cancelAnimations() {}, destroyDash() {}, destroy() {},
        _onRestacked() { assert.ok(this.attached, 'restack reached detached dock'); },
      };
      dock.layout();
      this.docks.push(dock);
      this.listeners = [this.services, ...this.docks];
      this.dock = dock;
      return dock;
    },
  });
  ext._addEvents();
  ext.startUp();
  function flush() {
    for (let i = 0; pending.size; i++) {
      assert.ok(i < 12, 'unbounded retries');
      for (const [id, fn] of [...pending]) if (pending.delete(id)) fn();
    }
  }
  flush();
  function monitors(...list) {
    layoutManager.monitors = list;
    layoutManager.primaryIndex = list.length ? 0 : -1;
    layoutManager['monitors-changed']();
  }
  return {ext, monitor, monitors, sessionMode, login, flush, pending};
}

test('a transient zero-output state keeps the dock attached and refreshes the replaced monitor', () => {
  const {ext, monitor, monitors, flush} = fixture();
  const original = ext.dock;
  monitors();
  ext._onRestacked();
  flush();
  assert.ok(original.attached);
  const replacement = {...monitor, width: 2560};
  monitors(replacement);
  flush();
  assert.equal(ext.dock, original);
  assert.equal(original._monitor, replacement);
});

test('one rebuild per monitor burst with no events reaching retired docks', () => {
  const {ext, monitor, monitors, pending, flush} = fixture();
  const second = {...monitor, index: 1, x: 1920};
  monitors(monitor, second);
  monitors(monitor, second);
  monitors(monitor, second);
  assert.equal(pending.size, 1);
  flush();
  assert.deepEqual(ext.docks.map(d => d._monitorIndex), [0, 1]);
  ext.destroyDocks();
  ext._onRestacked();
});

test('resume while locked waits for unlock and repairs a detached dock without monitor changes', () => {
  const {ext, sessionMode, login, flush} = fixture();
  const original = ext.dock;
  original.attached = false;
  login['prepare-for-sleep'](login, true);
  sessionMode.currentMode = 'unlock-dialog';
  login['prepare-for-sleep'](login, false);
  flush();
  assert.equal(ext.dock, original);
  sessionMode.currentMode = 'user';
  sessionMode.updated();
  flush();
  assert.ok(ext.dock.attached);
  assert.notEqual(ext.dock, original);
});

test('suspending or removing events cancels a queued reconfiguration', () => {
  const {ext, monitor, monitors, login, pending} = fixture();
  monitors(monitor);
  login['prepare-for-sleep'](login, true);
  assert.equal(pending.size, 0);
  login['prepare-for-sleep'](login, false);
  assert.equal(pending.size, 1);
  ext._removeEvents();
  assert.equal(pending.size, 0);
});

test('wake clears stale fullscreen visibility but respects fullscreen and InfinityApps', () => {
  const {ext, monitor, login, flush} = fixture();
  const dock = ext.dock;
  dock.visible = false;
  dock.autohider._installerOpen = () => false;
  let launcher = false;
  dock.autohider._launcherOpen = () => launcher;
  for (const [fullscreen, open, expected] of [[true, false, false], [false, true, false], [false, false, true]]) {
    monitor.inFullscreen = fullscreen;
    launcher = open;
    login['prepare-for-sleep'](login, false);
    flush();
    assert.equal(dock.visible, expected);
  }
});

test('one dock follows a changed preferred monitor, configured docks keep their positions', () => {
  const {ext, monitor, monitors, flush} = fixture();
  ext.multi_monitor_preference = 0;
  ext.preferred_monitor = 1;
  const second = {...monitor, index: 1, x: 1920};
  monitors(monitor, second);
  flush();
  assert.deepEqual(ext.docks.map(d => d._monitorIndex), [1]);
  ext.multi_monitor_preference = 1;
  ext._config.docks = [{monitor: second}, {monitor}];
  monitors(monitor, second);
  flush();
  assert.deepEqual(ext.docks.map(d => d._monitorIndex), [1, 0]);
  monitors(monitor);
  flush();
  assert.deepEqual(ext.docks.map(d => d._monitorIndex), [0]);
});

test('teardown never starts a fresh icon layout on a detached container', () => {
  const dock = readFileSync(new URL(base + 'dock.js', import.meta.url), 'utf8');
  const method = dock.slice(dock.indexOf('    destroyDash() {'), dock.indexOf('\n    recreateDash()'));
  const destroy = new Function('return ({' + method + '}).destroyDash')();
  const state = {
    _icons: null, dash: {destroy() {}}, _destroyList() {},
    _findIcons() { assert.fail('requested layout after removeChrome'); },
  };
  destroy.call(state);
  assert.equal(state.dash, null);
});
