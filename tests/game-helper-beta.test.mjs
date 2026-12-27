import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import test, {after} from 'node:test';
import {fileURLToPath} from 'node:url';
import vm from 'node:vm';

const repo = fileURLToPath(new URL('../', import.meta.url));
const dir = mkdtempSync(join(tmpdir(), 'gamehelper-'));
after(() => rmSync(dir, {recursive:true, force:true}));
const uuid = 'launcher@infinityos.eu';
const patch = join(repo, 'packages/beta/infinityos-shell-extensions.patch');
const root = existsSync(patch) ? dir : join(repo, 'root');
if (root === dir) {
    for (const file of ['usr/libexec/infinityos-enable-desktop-additions','usr/share/infinityos/gnome-defaults']) {
        mkdirSync(join(dir, file, '..'), {recursive:true});
        cpSync(join(repo, 'root', file), join(dir, file));
    }
    execFileSync('patch', ['-s', '--fuzz=0', '-p4', '-i', patch], {cwd:dir});
}
const extension = join(root, 'usr/share/gnome-shell/extensions', uuid);
const read = file => readFileSync(join(extension, file), 'utf8');

test('GameHelper is enabled and shipped together with its Guide worker', () => {
    assert.equal(JSON.parse(read('metadata.json')).uuid, uuid);
    assert.ok(readFileSync(join(root,'usr/share/infinityos/gnome-defaults'),'utf8').includes(uuid));
    const spec = existsSync(patch) ? patch.replace('.patch','.spec.patch') :
        join(repo, 'packages/infinityos-shell-extensions/infinityos-shell-extensions.spec');
    assert.ok(readFileSync(spec,'utf8').includes('/usr/share/gnome-shell/extensions/' + uuid + '/'));
    assert.match(read('extension.js'), /new SteamFallback/);
    assert.match(read('guide.py'), /SDL_GetGamepadButton/);
});

test('one hold per pad, release before arming, no short taps or repeats', () => {
    execFileSync('python3', ['-I', '-c', `
import runpy, sys
Hold = runpy.run_path(sys.argv[1])['Hold']
a, b = Hold(), Hold()
assert not a.step(True,0) and not a.step(True,2)
assert not a.step(False,3) and not a.step(True,4)
assert not a.step(False,4.7) and not a.step(True,5)
assert not b.step(True,6)
assert not a.step(True,5.74) and a.step(True,5.75)
assert not a.step(True,10)
assert not a.step(False,11) and not a.step(True,12) and a.step(True,13)
`, join(extension,'guide.py')]);
});

function setup() {
    const calls = [], stops = [], windows = [];
    let now = 10000000;
    const sessionMode = {currentMode:'user', connectObject(){}, disconnectObject(){}};
    const global = {display:{connectObject(){},disconnectObject(){}},get_window_actors:()=> windows};
    const GLib = {getenv:()=>null, FileTest:{IS_EXECUTABLE:1}, file_test:()=>true,
        get_monotonic_time:()=>now, timeout_add_seconds:()=>1, Source:{remove(){}}};
    const Gio = {SubprocessFlags:{NONE:0}, Subprocess:{new(args) {
        calls.push([...args]);
        return {get_stdout_pipe(){}, get_stdin_pipe:()=>({close:()=>stops.push(true)})};
    }}, DataInputStream:class { read_line_async(){} }};
    const Main = {sessionMode, actionMode:1, overview:{visible:false}};
    const source = read('fallback.js').replace(/^import .*;$/gm, '').replace(/^export /gm, '');
    const helper = vm.runInNewContext(source + '\nnew SteamFallback("/helper")',
        {global, GLib, Gio, Main, Shell:{ActionMode:{NORMAL:1}}, console});
    return {helper, calls, stops, windows, sessionMode, GLib, Main, advance:()=>now+=3000000};
}

test('standalone Guide opens Steam through the OS HDR wrapper once per hold', () => {
    const {helper,calls,advance} = setup();
    assert.deepEqual(calls.shift(), ['/usr/bin/python3','-I','/helper/guide.py']);
    helper._hold();
    helper._hold();
    assert.deepEqual(calls, [['/usr/libexec/infinityos-steam','-gamepadui','steam://open/bigpicture']]);
    advance();
    helper._hold();
    assert.equal(calls.length, 2);
    helper.destroy();
});

test('normal and debug launchers suppress even queued holds and release the worker', () => {
    for (const title of ['Infinity Launcher','Infinity Launcher (DEBUG)']) {
        const {helper,calls,stops,windows} = setup();
        windows.push({meta_window:{get_title:()=>title}});
        helper._hold();
        helper.sync();
        assert.equal(calls.length,1);
        assert.equal(stops.length,1);
        windows.pop();
        helper.sync();
        assert.equal(calls[1][0],'/usr/bin/python3');
        helper.destroy();
        assert.equal(stops.length,2);
    }
});

test('no activation on lock, absent Steam, TV sessions or modal UI', () => {
    const {helper,calls,sessionMode,GLib,Main} = setup();
    sessionMode.isLocked = true;
    helper._hold();
    sessionMode.isLocked = false;
    Main.actionMode = 0;
    helper._hold();
    Main.actionMode = 1;
    GLib.getenv = () => 'tv';
    helper._hold();
    GLib.getenv = () => null;
    GLib.file_test = path => path !== '/usr/bin/steam';
    helper._hold();
    assert.equal(calls.length,1);
    helper.destroy();
});
