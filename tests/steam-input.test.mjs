import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';

const source = readFileSync(new URL('../root/usr/share/gnome-shell/extensions/wack-shell@rinzler69-wastaken.github.com/steamInput.js', import.meta.url), 'utf8')
  .replace(/^import .*;\n/gm, '').replace(/^export /gm, '');

function fixture(id = '1091500') {
  const calls = [], queue = [];
  const command = `/steam/steam-launch-wrapper -- /steam/reaper SteamLaunch AppId=${id} -- proton waitforexitandrun game.exe`;
  const files = {
    '/proc/12/comm': 'gamescope-wl\n',
    '/proc/12/status': 'Name:\tgamescope-wl\nPPid:\t11\nUid:\t1000\n',
    '/proc/11/cmdline': ['/usr/bin/python3', '-I', '/usr/libexec/infinityos-steam-hdr', command, ''].join('\0'),
    '/proc/12/cmdline': ['/usr/bin/gamescope', '--backend', 'wayland', '--hdr-enabled', '-f',
      '--', '/bin/sh', '-c', command, ''].join('\0'),
  };
  const GLib = {
    get_home_dir: () => '/home/test',
    file_get_contents(name) {
      if (!(name in files)) throw new Error('gone');
      return [true, Buffer.from(files[name])];
    },
    shell_parse_argv: cmd => [true, cmd.split(' ')],
  };
  const Gio = {SubprocessFlags: {NONE: 0}, Subprocess: {new(args) {
    assert.match(args[0], /\/steam-runtime-steam-remote$/);
    assert.equal(args[1], '-silent');
    calls.push(args[2]);
    return {wait_check_async(_, cb) { queue.push(() => cb({wait_check_finish() {}}, {})); }};
  }}};
  const signals = { connectObject(_, f) { this.notify = f; }, disconnectObject() { delete this.notify; } };
  const display = {...signals, focus_window: null};
  const sessionMode = {...signals, currentMode: 'user'};
  const context = {GLib, Gio, Main: {sessionMode}, Meta: {WindowClientType: {WAYLAND: 0}},
    TextDecoder, global: {display}, console};
  const {gameId, SteamInput} = vm.runInNewContext(`${source}\n({gameId, SteamInput})`, context);
  const win = {get_pid: () => 12, get_client_type: () => 0};
  return {gameId, win, display, sessionMode, files, calls, queue, input: new SteamInput()};
}

test('match the Wayland HDR launcher, excluding other Gamescope sessions and invalid IDs', () => {
  const {gameId, win, files} = fixture();
  assert.equal(gameId(win), '1091500');
  assert.equal(gameId({...win, get_client_type: () => 1}), '0');
  assert.equal(gameId(null), '0');
  for (const id of ['0', '1/2', '-1', '4294967296', '123x'])
    assert.equal(fixture(id).gameId(win), '0');
  files['/proc/11/cmdline'] = files['/proc/11/cmdline'].replace('steam-hdr', 'other');
  assert.equal(gameId(win), '0');
  delete files['/proc/12/comm'];
  assert.equal(gameId(win), '0');
});

test('release on Alt+Tab, lock and teardown, including a pending profile switch', () => {
  const {win, display, sessionMode, calls, queue, input} = fixture();
  const game = 'steam://forceinputappid/1091500', reset = 'steam://forceinputappid/0';
  assert.deepEqual(calls, []);
  display.focus_window = win;
  display.notify();
  display.notify();
  display.focus_window = null;
  display.notify();
  assert.deepEqual(calls, [game]);
  queue.shift()();
  queue.shift()();
  assert.deepEqual(calls, [game, reset]);
  display.focus_window = win;
  display.notify();
  queue.shift()();
  sessionMode.currentMode = 'unlock-dialog';
  sessionMode.notify();
  queue.shift()();
  sessionMode.currentMode = 'user';
  sessionMode.notify();
  input.destroy();
  while (queue.length) queue.shift()();
  assert.deepEqual(calls, [game, reset, game, reset, game, reset]);
  assert.equal(display.notify, undefined);
});
