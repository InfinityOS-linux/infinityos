import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';

const source = readFileSync(new URL('../root/usr/share/gnome-shell/extensions/dash2dock-animated@infinityos.org/autohide.js', import.meta.url), 'utf8');
const launcherMethod = source.slice(source.indexOf('  _launcherOpen() {'), source.indexOf('\n\n  _installerOpen() {'));
const installerMethod = source.slice(source.indexOf('  _installerOpen() {'), source.indexOf('\n\n  _track(window) {'));
const checkMethod = source.slice(source.indexOf('  _checkHide() {'), source.lastIndexOf('\n};'));
const checkHide = new Function(`return ({${checkMethod}})._checkHide`)();

test('InfinityApps and InfinityConfig never force the dock off', () => {
  for (const id of ['org.infinityos.Setup', 'org.infinityos.Config']) {
    const actor = {visible: true, get_meta_window: () => ({
      showing_on_its_workspace: () => true, get_gtk_application_id: () => id, get_wm_class: () => id,
    })};
    const open = new Function('Shell', 'global', source.slice(source.indexOf('const LAUNCHER_APP_IDS'), source.indexOf('const IS_LIVE_SESSION')) +
      `return ({${launcherMethod}})._launcherOpen`)({
      WindowTracker: {get_default: () => ({get_window_app: () => ({get_id: () => id + '.desktop'})})},
    }, {get_window_actors: () => [actor]});
    const dock = {visible: true};
    checkHide.call({_installerOpen: () => false, _launcherOpen: open, dock});
    assert.equal(dock.visible, true);
  }
});

test('returning to the Live desktop redraws the dock even while the installer actor remains', () => {
  const installerWindow = {
    minimized: false, showing_on_its_workspace: () => true, get_wm_class: () => 'liveinst',
  };
  const guest = {
    display: {focus_window: installerWindow},
    get_window_actors: () => [{visible: true, get_meta_window: () => installerWindow}],
  };
  const installerOpen = new Function('IS_LIVE_SESSION', 'Shell', 'global', `return ({${installerMethod}})._installerOpen`)(true, {
    WindowTracker: {get_default: () => ({get_window_app: () => ({get_id: () => 'liveinst.desktop'})})},
  }, guest);
  let redraws = 0;
  const dock = {visible: true, _beginAnimation: () => { redraws++; }};
  let shown = false;
  const autohider = {_installerOpen: installerOpen, _launcherOpen: () => false, _enabled: true,
    _checkOverlap: () => false, dock, show: () => { shown = true; }};
  checkHide.call(autohider);
  assert.equal(dock.visible, false);
  guest.display.focus_window = null;
  checkHide.call(autohider);
  assert.equal(dock.visible, true);
  assert.equal(shown, true);
  assert.equal(redraws, 1);
});

test('monitor teardown removes only its own window signals and cancels pending autohide', () => {
  const load = new Function(source.slice(source.indexOf('export let AutoHide = class {'))
    .replace('export let AutoHide', 'let AutoHide') + '\nreturn AutoHide;')();
  const owners = new Set();
  const window = {
    connectObject(...args) { owners.add(args.at(-1)); },
    disconnectObject(owner) { owners.delete(owner); },
  };
  const monitorA = new load();
  const monitorB = new load();
  monitorB.dock = {extension: {checkHide() {}}};
  monitorB._track(window);
  monitorA._untrack(window);
  monitorB._track(window);
  assert.deepEqual([...owners], [monitorB]);

  let canceled;
  monitorB._enabled = true;
  monitorB.show = () => {};
  monitorB._debounceCheckSeq = {};
  const pending = monitorB._debounceCheckSeq;
  monitorB.extension = {_loTimer: {cancel: value => { canceled = value; }}};
  monitorB.destroy();
  assert.equal(canceled, pending);
  assert.equal(owners.size, 0);
  monitorB._installerOpen = () => { assert.fail('destroyed dock must not inspect or change visibility'); };
  monitorB._checkHide();
});

test('Welcome can close before Shell removes its actor or clears fullscreen', () => {
  const window = {showing_on_its_workspace: () => true,
    get_gtk_application_id: () => 'org.infinityos.Welcome'};
  const guest = {get_window_actors: () => [{visible: true, get_meta_window: () => window}]};
  const open = new Function('Shell', 'LAUNCHER_APP_IDS', 'global', `return ({${launcherMethod}})._launcherOpen`)(
    {WindowTracker: {get_default: () => ({get_window_app: () => null})}}, new Set(), guest);
  const events = [];
  const dock = {visible: true, _monitor: {inFullscreen: true},
    dash: {_queueRedisplay: () => events.push('queue')}, _beginAnimation: () => events.push('animate')};
  const state = {dock, extension: {_unmanagedWindows: new WeakSet()},
    _installerOpen: () => false, _launcherOpen: open, show: () => events.push('show')};
  checkHide.call(state);
  assert.equal(dock.visible, false);
  state.extension._unmanagedWindows.add(window);
  checkHide.call(state);
  assert.equal(dock.visible, false);
  dock._monitor.inFullscreen = false;
  checkHide.call(state);
  checkHide.call(state);
  assert.equal(dock.visible, true);
  assert.deepEqual(events, ['queue', 'animate', 'show']);
  // Shell can also hide the dock independently without a matching hide signal.
  dock.visible = false;
  checkHide.call(state);
  assert.equal(dock.visible, true);
  assert.equal(events.length, 6);
});
