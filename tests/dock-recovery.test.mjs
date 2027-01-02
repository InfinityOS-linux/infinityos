import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';

const base = '../root/usr/share/gnome-shell/extensions/dash2dock-animated@infinityos.org/';
const source = name => readFileSync(new URL(base + name + '.js', import.meta.url), 'utf8');
const dock = source('dock');
const timer = source('timer');
const Timer = new Function('GLib', 'console', timer.slice(timer.indexOf('export const Timer'))
  .replace('export const Timer =', 'return'))({timeout_add: () => 1}, {error() {}});

test('one destroyed actor cannot stop other monitors, future ticks or a pending show', () => {
  const clock = new Timer('test');
  clock.initialize(10);
  let frames = 0, calls = 0, shows = 0;
  clock.runLoop(() => { if (!calls++) throw Error('disposed actor'); }, 10);
  clock.runLoop(() => { frames++; }, 10);
  clock.runDebounced(() => { throw Error('invalid texture'); }, 10);
  clock.runDebounced(() => { shows++; }, 20);
  for (let tick = 0; tick < 3; tick++) assert.equal(clock.onUpdate(), true);
  assert.deepEqual([frames, calls, shows, clock._subscribers.length], [3, 3, 1, 2]);
});

function fixture() {
  const calls = [];
  const items = [];
  const favorites = [];
  const method = dock.slice(dock.indexOf('    checkPresentation() {'), dock.indexOf('    _isWithinDash(p) {'));
  const check = new Function('Fav', 'excludeFromDock', 'return ({' + method + '}).checkPresentation')(
    {getAppFavorites: () => ({getFavorites: () => favorites})}, app => app.excluded);
  const state = {
    visible: true, opacity: 255, renderArea: {opacity: 255}, extension: {}, _monitor: {},
    get_stage: () => true, _boxChildren: [], animator: {disable() {}, enable() {}},
    dash: {_box: {get_children: () => items}, _queueRedisplay: () => calls.push('queue')},
    _beginAnimation: () => calls.push('animate'), recreateDash: () => calls.push('recreate'),
    autohider: {_checkHide() { calls.push('check'); }},
  };
  return {state, items, favorites, calls, check: () => check.call(state)};
}

test('healthy idle and intentionally empty docks do no work, including filtered favorites', () => {
  const {check, calls, favorites, items, state} = fixture();
  check();
  favorites.push({excluded: true});
  check();
  const icon = {};
  items.push({child: {app: {}}, _icon: icon,
    _renderer: {_icon: icon, opacity: 255, visible: true, gicon: {}}});
  state._boxChildren = [...items];
  check();
  assert.deepEqual(calls, []);
});

test('stacked icons recover on both dock orientations, without treating a slide as a failure', () => {
  for (const vertical of [false, true]) {
    const {check, state, calls} = fixture();
    state.isVertical = () => vertical;
    const axis = vertical ? 'y' : 'x';
    const icons = state.animator._renderers = [
      {visible: true, x: 0, y: 0}, {visible: true, x: 0, y: 0},
      {visible: false, x: 50, y: 50},
    ];
    icons[1][axis] = 60;
    check();
    assert.deepEqual(calls, []);
    icons[1][axis] = 0;
    check();
    assert.deepEqual(calls, ['queue', 'animate']);
    icons[1][axis] = 60;
    check();
    assert.equal(state._repairAttempts, 0);
    icons[1].visible = false;
    check();
    assert.deepEqual(calls, ['queue', 'animate']);
  }
});

test('same-length launcher replacement, missing paint, failed frame and lost favorites self-heal', () => {
  for (const reason of ['swap', 'missing', 'texture', 'detached', 'failed', 'empty', 'transparent']) {
    const {check, calls, favorites, items, state} = fixture();
    if (reason === 'swap') {
      items.push({});
      state._boxChildren = [{}];
    }
    if (reason === 'missing') {
      items.push({child: {app: {}}, _icon: {}, _renderer: {visible: false}});
      state._boxChildren = [...items];
    }
    if (reason === 'detached' || reason === 'texture') {
      const icon = {};
      items.push({child: {app: {}}, _icon: icon,
        _renderer: {_icon: icon, opacity: 255, visible: true, gicon: {}, [reason === 'texture' ? 'get_first_child' : 'get_parent']: () => null}});
      state._boxChildren = [...items];
    }
    if (reason === 'failed') state._failedFrame = true;
    if (reason === 'empty') favorites.push({});
    if (reason === 'transparent') state.renderArea.opacity = 0;
    check();
    assert.deepEqual(calls, ['queue', 'animate'], reason);
    assert.equal(state.renderArea.opacity, 255);
    if (reason !== 'transparent') {
      check();
      check();
      assert.deepEqual(calls, ['queue', 'animate', 'recreate']);
    }
  }
});

test('recovery waits for setup, fullscreen, drag, overview and teardown', () => {
  const {check, state, calls} = fixture();
  state.visible = false;
  state._monitor.inFullscreen = true;
  check();
  state._monitor.inFullscreen = false;
  state._dragging = true;
  check();
  state._dragging = false;
  state.extension._inOverview = true;
  check();
  state.extension._inOverview = false;
  check();
  state._undocking = true;
  check();
  assert.deepEqual(calls, ['check']);
});

test('a failed animation pauses only its own timer, discards the scan and can restart', () => {
  const {check, state} = fixture();
  const method = dock.slice(dock.indexOf('    animate(dt = 15) {'), dock.indexOf('    checkPresentation() {'));
  const animate = new Function('console', 'return ({' + method + '}).animate')({error() {}});
  let frames = 0;
  const timer = state.extension._hiTimer = new Timer('test');
  timer.initialize(10);
  state._icons = [{}];
  state._fast_forward = 20;
  state.animator.animate = () => { if (!frames++) throw Error('stale actor'); };
  state._animationSeq = timer.runLoop(() => animate.call(state), 10);
  state._beginAnimation = () => timer.runLoop(state._animationSeq);
  state.autohider._setupHidden = true;
  state.visible = false;
  timer.onUpdate();
  assert.equal(frames, 0);
  state.autohider._setupHidden = false;
  state.visible = true;
  timer.onUpdate();
  timer.onUpdate();
  assert.equal(frames, 1);
  assert.equal(state._icons, null);
  assert.equal(state._failedFrame, true);
  check();
  timer.onUpdate();
  assert.equal(frames, 2);
  assert.equal(state._failedFrame, false);
});
