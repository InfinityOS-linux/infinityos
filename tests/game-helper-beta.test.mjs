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

function setup(apps = {}) {
    const calls = [], stops = [], windows = [], osds = [], timers = new Map();
    let now = 10000000;
    const sessionMode = {currentMode:'user', connectObject(){}, disconnectObject(){}};
    const global = {display:{connectObject(){},disconnectObject(){},get_current_monitor:()=>2},get_window_actors:()=> windows};
    const GLib = {dgettext: (_, text) => text, getenv:()=>null, FileTest:{IS_EXECUTABLE:1}, file_test:()=>true,
        get_monotonic_time:()=>now, timeout_add_seconds:()=>1, Source:{remove:id=>timers.delete(id)},
        timeout_add(_, ms, callback){
            timers.set(2, () => {
                const repeat = callback();
                if (!repeat) timers.delete(2);
                return repeat;
            });
            return 2;
        }, SOURCE_REMOVE:false, SOURCE_CONTINUE:true};
    GLib.path_get_basename = path => path.split('/').pop();
    global.create_app_launch_context = () => 'context';
    const GioUnix = {DesktopAppInfo:{new(id) {
        if (!apps[id]) return null;
        return {get_executable:()=>apps[id],get_icon:()=>id,launch:(_,context)=>calls.push([id,context])};
    }}};
    const Gio = {SubprocessFlags:{NONE:0}, Subprocess:{new(args) {
        calls.push([...args]);
        return {get_stdout_pipe(){}, get_stdin_pipe:()=>({close:()=>stops.push(true)})};
    }}, DataInputStream:class { read_line_async(){} }};
    const Main = {sessionMode, actionMode:1, overview:{visible:false},activateWindow:win=>calls.push(win)};
    Main.osdWindowManager = {showOne:(...args)=>osds.push(args)};
    const source = read('fallback.js').replace(/^import .*;$/gm, '').replace(/^export /gm, '');
    const helper = vm.runInNewContext(source + '\nnew SteamFallback("/helper")',
        {global, GLib, Gio, GioUnix, Main, Meta:{WindowType:{NORMAL:0}}, Shell:{ActionMode:{NORMAL:1}}, console});
    return {helper, calls, stops, windows, sessionMode, GLib, Main, global, osds, timers, advance:()=>now+=3000000};
}

test('Guide never starts Steam when the launcher is unavailable', () => {
    const {helper,calls,osds} = setup();
    helper._hold();
    assert.deepEqual(calls, []);
    assert.deepEqual(osds, []);
    helper.destroy();
});

test('Guide prefers the installed beta over debug builds, even without Steam', () => {
    const debug = 'eu.infinityos.InfinityLauncher.Debug.desktop';
    const installed = 'eu.infinityos.InfinityLauncher.desktop';
    const apps = {[debug]:'/usr/bin/bash', [installed]:'infinity-launcher'};
    const {helper,calls,GLib,advance,sessionMode} = setup(apps);
    GLib.file_test = () => false;
    calls.shift();
    sessionMode.isLocked = true;
    helper._hold();
    sessionMode.isLocked = false;
    helper._hold();
    advance();
    helper._hold();
    assert.deepEqual(calls, [[installed,'context']]);
    delete apps[installed];
    for (let i=0; i<5; i++) advance();
    helper._hold();
    assert.deepEqual(calls[1], [debug,'context']);
    helper.destroy();
});

test('legacy InfinityApps setup aliases never count as a game launcher', () => {
    const {helper,calls} = setup({'org.infinityos.Launcher.desktop':'/usr/bin/infinity-setup',
        'infinity-launcher.desktop':'infinity-setup'});
    helper._hold();
    assert.deepEqual(calls, []);
    helper.destroy();
});

test('Guide brings an existing launcher forward even when SDL cannot see the button', () => {
    for (const title of ['Infinity Launcher','Infinity Launcher (DEBUG)']) {
        const {helper,calls,stops,windows} = setup();
        const win = {get_title:()=>title};
        windows.push({meta_window:win});
        helper.sync();
        helper._hold();
        helper._hold();
        assert.equal(calls[1],win);
        assert.equal(calls.length,2);
        assert.equal(stops.length,0);
        helper.destroy();
        assert.equal(stops.length,1);
    }
});

test('no activation on lock, TV sessions or modal UI', () => {
    const {helper,calls,sessionMode,GLib,Main} = setup({'eu.infinityos.InfinityLauncher.desktop':'infinity-launcher'});
    sessionMode.isLocked = true;
    helper._hold();
    sessionMode.isLocked = false;
    Main.actionMode = 0;
    helper._hold();
    Main.actionMode = 1;
    GLib.getenv = () => 'tv';
    helper._hold();
    assert.equal(calls.length,1);
    helper.destroy();
});

test('mouse requires neutral, consumes a View hold once and supports a keyboard chord', () => {
    execFileSync('python3', ['-I', '-c', `
import runpy, sys
module = runpy.run_path(sys.argv[1])
Pointer, view, x = [module[key] for key in ('Pointer', 'VIEW', 'X')]
neutral = (0,0,0,0)
p = Pointer('manual')
def step(t, buttons=(), axes=neutral, pad=1):
    return p.step(pad, set(buttons), axes, t)
assert step(0, [0]) == [] and step(.1, [0]) == []
assert step(.2) == [] and step(.3, [0]) == []
assert step(.4, [view]) == [] and step(1.39, [view]) == []
assert step(1.4 + .001, [view]) == ['on'] and step(3, [view]) == []
assert step(3.1) == [] and step(3.2, [0]) == ['left'] and step(3.3, [0]) == []
assert step(3.4, [1]) == ['right'] and step(3.5, [x]) == ['keyboard']
assert step(3.6, [x]) == [] and step(3.7) == []
assert step(3.8, axes=(.1,.1,.1,0)) == []
fast = step(3.83, axes=(1,0,0,0))
slow = step(3.86, axes=(1,0,0,1))
assert 0 < float(slow[0].split()[1]) < float(fast[0].split()[1])
assert step(4, axes=(0,0,-1,0)) == ['scroll 0 -1']
assert step(4.01, axes=(0,0,-1,0)) == []
assert step(5, [view]) == [] and step(6, [view]) == ['off']
assert step(6.1) == [] and step(6.2, [x]) == []
assert step(6.3, [view]) == [] and step(6.4, [view,x]) == ['keyboard']
assert step(7.5, [view]) == [] and p.active
assert step(8, [0], pad=2) == []
p = Pointer('auto')
assert step(0,axes=(1,0,0,0)) == [] and step(.1) == []
assert step(.2,[0]) == ['on','left']
`, join(extension,'guide.py')]);
});

function inputContext() {
    const calls = [];
    const win = (id, title, type = 0, parent = null) => ({
        get_wm_class:()=>id, get_title:()=>title, get_window_type:()=>type,
        get_transient_for:()=>parent, get_monitor:()=>1,
        is_fullscreen:()=>false, is_monitor_sized:()=>false,
    });
    const global = {display:{focus_window:null}};
    const Main = {actionMode:1, overview:{visible:false}, sessionMode:{currentMode:'user'},
        layoutManager:{}, keyboard:{keyboardActor:null, visible:false}};
    class Keyboard {
        connect() {}
        open() { this.visible=true; calls.push('open'); }
        close() { this.visible=false; calls.push('close'); }
    }
    class ControllerHints {
        constructor(window, model) {
            this.model = model;
            calls.push(['show',model,window.get_monitor()]);
        }
        holding(value) { calls.push(['holding',value]); }
        destroy() { calls.push('hide'); }
    }
    const source = read('pointer.js').replace(/^import .*;$/gm, '').replace(/^export /gm, '');
    const pointer = vm.runInNewContext(source + '\nnew PadPointer()',
        {global, Main, GLib:{getenv:()=>null}, Keyboard, ControllerHints,
            Meta:{WindowType:{NORMAL:0,DIALOG:1,MODAL_DIALOG:2}},
            Shell:{ActionMode:{NORMAL:1,OVERVIEW:2},WindowTracker:{get_default:()=>({get_window_app:()=>null})}}});
    const focus = (w, running=true) => { global.display.focus_window = w; pointer.sync(running); return pointer.mode; };
    return {Main, pointer, win, focus, calls};
}

test('recognized prompts use mouse mode, games and the launcher do not', () => {
    const {Main, win, focus} = inputContext();
    const game = win('steam_app_42','Game');
    assert.equal(focus(game),'off');
    assert.equal(focus(win('steam','Steam Sign In')),'auto');
    assert.equal(focus(win('Example.exe','Setup')),'auto');
    assert.equal(focus(win('Dialog','Confirm',2,game)),'auto');
    assert.equal(focus(win('browser','Login')),'manual');
    assert.equal(focus(win('godot','Infinity Launcher (DEBUG)')),'off');
    assert.equal(focus({...win('steam','Steam Sign In'), is_fullscreen:()=>true}),'off');
    Main.sessionMode.isLocked = true;
    assert.equal(focus(win('steam','Sign In')),'off');
});

test('Unity configuration gets a guide before Play, never over the game', () => {
    const {pointer, calls, focus, win} = inputContext();
    const title = '8 Bit Bayonetta Configuration';
    const picker = win('steam_app_567090', title);
    assert.equal(focus(picker, false), 'manual');
    assert.equal(pointer.wantsHints, false);
    assert.equal(focus(picker), 'auto');
    const before = pointer.epoch;
    pointer.handle(before + ' pad steam');
    assert.deepEqual(calls, [['show', 'steam', 1]]);
    picker.get_title = () => '8 Bit Bayonetta';
    assert.equal(focus(picker), 'off');
    pointer.handle(before + ' keyboard');
    assert.deepEqual(calls, [['show', 'steam', 1], 'hide']);
    assert.equal(focus(win('8BB.exe', title)), 'auto');
    assert.equal(focus(win('steam_app_567090', 'Graphics', 1)), 'auto');
    assert.equal(focus({...win('steam_app_567090', title), is_monitor_sized:()=>true}), 'off');
    assert.equal(focus({...win('steam_app_567090', title), is_fullscreen:()=>true}), 'off');
    assert.equal(focus(win('gamescope', title)), 'off');
});

test('keyboard uses the focused monitor and stale actions cannot reach another window', () => {
    const {Main, pointer, win, focus, calls} = inputContext();
    focus(win('steam','Sign In'));
    const epoch = pointer.epoch;
    pointer.handle(epoch+' keyboard');
    assert.equal(Main.layoutManager.keyboardIndex,1);
    assert.deepEqual(calls,['open']);
    focus(win('steam_app_42','Game'));
    assert.deepEqual(calls,['open','close']);
    pointer.handle(epoch+' keyboard');
    focus(win('browser','Other field'));
    pointer.handle(epoch+' keyboard');
    Main.overview.visible=true;
    pointer.handle(pointer.epoch+' keyboard');
    assert.deepEqual(calls,['open','close']);
});

test('controller guide follows the physical layout and waits for a new press', () => {
    execFileSync('python3', ['-I', '-c', `
import runpy, sys
m = runpy.run_path(sys.argv[1])
model, Pointer = m['pad_model'], m['Pointer']
assert model(0x28de,0x1304,12,'Wireless Controller') == 'steam'
assert model(0x28de,0x1102,0,'Steam Controller') == 'original'
assert model(0,0,6,'Wireless Controller') == 'ps5'
assert model(0,0,5,'Wireless Controller') == 'ps4'
assert model(0,0,7,'Pro Controller') == 'switch'
assert model(0,0,3,'') == 'xbox'
assert model(0,0,0,'Other') == 'generic'
neutral = (0,0,0,0)
p = Pointer('manual', True)
assert p.select(1,'steam') == ['pad steam']
assert p.select(1,'steam') == []
assert p.step(1,{0},neutral,0) == p.step(1,{0},neutral,2) == []
assert p.step(1,set(),neutral,3) == p.step(2,set(),neutral,3) == []
assert p.step(2,{7},neutral,4,'ps5') == ['pad ps5','holding']
assert p.step(2,set(),neutral,4.6,'ps5') == ['released']
assert p.step(2,{9},neutral,4.7,'ps5') == ['holding']
assert p.step(2,{9},neutral,5.6,'ps5') == []
assert p.step(2,{9},neutral,5.8,'ps5') == ['dismiss']
assert not p.hints and not p.active
assert p.select(1,'steam') == []
`, join(extension,'guide.py')]);
});

test('hold to close cannot turn into a pointer click and shortcuts take precedence', () => {
    execFileSync('python3', ['-I', '-c', `
import runpy, sys
m = runpy.run_path(sys.argv[1])
Pointer, view, x = m['Pointer'], m['VIEW'], m['X']
def press(t, *buttons):
    return p.step(1, set(buttons), (0,0,0,0), t, 'steam')
def start(mode='auto'):
    global p
    p = Pointer(mode,True)
    p.select(1,'steam')
    assert press(0) == []
for button in m['BUTTONS']:
    if button == view:
        continue
    start()
    assert press(1,button) == ['holding']
    assert press(1.95,button) == []
    assert press(2,button) == ['dismiss']
    assert press(2.1,button) == press(2.2) == []
    assert press(3,0) == ['on','left']
    start()
    assert press(1,button) == ['holding'] and press(2) == ['dismiss']
for button, event in [(0,'left'), (1,'right'), (x,'keyboard')]:
    start()
    assert press(1,button) == ['holding']
    assert press(1.2) == ['released','dismiss',event]
for mode in ('auto', 'manual'):
    start(mode)
    assert press(1, view) == ['holding']
    assert press(2, view) == ['dismiss','on']
    assert press(3, view) == [] and p.active
    assert press(4) == press(5, view) == []
    assert press(6, view) == ['off']
    for first in (view, x):
        start(mode)
        assert press(1,first) == ['holding']
        assert press(1.1,view,x) == ['dismiss','keyboard']
        assert press(2.3,view) == [] and p.active
`, join(extension,'guide.py')]);
});

test('dismissal is local to the focused window and lost pads leave no guide', () => {
    const {pointer, calls, focus, win, Main} = inputContext();
    const steam = win('steamwebhelper','Steam');
    focus(steam);
    const old = pointer.epoch;
    const event = text => pointer.handle(pointer.epoch+' '+text);
    assert.ok(pointer.wantsHints);
    event('pad steam');
    event('pad steam');
    event('holding');
    event('released');
    event('unplug');
    assert.deepEqual(calls, [['show','steam',1], ['holding',true], ['holding',false], 'hide']);
    event('pad ps5');
    event('dismiss');
    event('pad ps5');
    assert.equal(pointer.wantsHints,false);
    const dialog = win('steam','Sign in',1,steam);
    focus(dialog);
    pointer.handle(old+' pad xbox');
    assert.equal(calls.length,6);
    assert.ok(pointer.wantsHints);
    event('pad xbox');
    assert.deepEqual(calls.at(-1),['show','xbox',1]);
    focus(steam);
    assert.equal(calls.at(-1),'hide');
    assert.equal(pointer.wantsHints,false);
    focus(dialog);
    event('pad steam');
    Main.sessionMode.isLocked = true;
    pointer.sync();
    event('pad steam');
    assert.equal(calls.at(-1),'hide');
    assert.equal(pointer.mode,'off');
    assert.match(read('hints.js'), /addTopChrome/);
    assert.match(read('hints.js'), /reactive: false, can_focus: false/);
});

test('each controller picture places two distinct highlights on the visible half', () => {
    const art = vm.runInNewContext(read('controller.js').replace(/^export /gm, '')+'\nartwork');
    for (const model of ['steam','original','deck','xbox','ps4','ps5','switch','generic']) {
        const {targets, image} = art(model);
        assert.equal(targets.length,2);
        assert.ok(targets[0].x < targets[1].x);
        assert.ok(targets.every(t=>t.x>20 && t.x<520 && t.y>20 && t.y<=144));
        assert.match(image, /viewBox="0 0 540 164"/);
        if (model === 'switch') assert.match(targets[1].image, />Y<\/text>/);
        if (model === 'steam') assert.match(targets[1].image, />X<\/text>/);
    }
});

test('GameHelper shares the kernel Steam pad without changing other HID drivers', () => {
    execFileSync('python3', ['-I', '-c', `
import runpy, sys
configure = runpy.run_path(sys.argv[1])['configure_input']
env = {'SDL_JOYSTICK_HIDAPI_STEAM':'1','SDL_JOYSTICK_HIDAPI_PS5':'1'}
configure(env, True)
assert env['SDL_JOYSTICK_HIDAPI_STEAM'] == '0'
assert env['SDL_JOYSTICK_HIDAPI_PS5'] == '1'
assert 'SDL_JOYSTICK_HIDAPI' not in env
assert env['SDL_GAMECONTROLLER_ALLOW_STEAM_VIRTUAL_GAMEPAD'] == '1'
env = {}
configure(env, False)
assert 'SDL_JOYSTICK_HIDAPI_STEAM' not in env
`, join(extension,'guide.py')]);
});

test('closing a background launcher hides hints without losing shortcuts or accepting stale events', () => {
    const {pointer, calls, focus, win} = inputContext();
    const dialog = win('steam','Steam Sign In',1);
    assert.equal(focus(dialog,false),'manual');
    pointer.handle(pointer.epoch+' pad steam');
    assert.deepEqual(calls,[]);
    pointer.handle(pointer.epoch+' keyboard');
    assert.deepEqual(calls,['open']);
    assert.equal(focus(dialog,true),'auto');
    const before = pointer.epoch;
    pointer.handle(before+' pad steam');
    assert.deepEqual(calls.at(-1),['show','steam',1]);
    assert.equal(focus(dialog,false),'manual');
    assert.equal(calls.at(-1),'hide');
    pointer.handle(before+' pad steam');
    pointer.handle(pointer.epoch+' pad steam');
    assert.equal(calls.at(-1),'hide');
    pointer.handle(pointer.epoch+' keyboard');
    assert.equal(calls.at(-1),'open');
    assert.equal(focus(win('editor','File'),false),'manual');
    assert.equal(pointer.wantsHints,false);
});

test('both Steam report formats deliver Guide holds, View and X without a virtual pad', () => {
    execFileSync('python3', ['-I', '-c', `
import runpy, sys, os, time
m=runpy.run_path(sys.argv[1])
for size, report in [(54,0x42),(46,0x45)]:
    sample=m['steam_sample']
    data=bytearray(size)
    data[0]=report
    assert sample(data[:-1]) is None
    hold=m['Hold']()
    assert not hold.step(5 in sample(data)[0],0)
    data[4]=1
    assert sample(data)[0]=={5}
    assert not hold.step(5 in sample(data)[0],1)
    assert hold.step(5 in sample(data)[0],1.75)
    assert not hold.step(5 in sample(data)[0],2.7)
    p=m['Pointer']('manual',False)
    p.step(1,set(),(0,0,0,0),0)
    data[4]=0
    data[3]=0x40
    assert p.step(1,*sample(data),1)==[]
    assert p.step(1,*sample(data),2)==['on']
    data[2]=4
    assert p.step(1,*sample(data),2.1)==['keyboard']
    data[0]=0x43
    assert sample(data) is None
reader=m['SteamReports']()
r,w=os.pipe2(os.O_NONBLOCK)
reader.open['test']=r
os.write(w,bytes([0x42])+bytes(53))
reader.poll(0)
assert 'test' in reader.live
reader.poll(.26)
assert not reader.live
reader.sync(set())
os.close(w)
`,join(extension,'guide.py')]);
});

function steam(title = 'Steam', extra = {}) {
    return {get_title:()=>title, get_wm_class:()=>'steam', get_transient_for:()=>null,
        get_window_type:()=>0, can_minimize:()=>true, minimized:false,
        minimize(){ this.minimized = true; }, ...extra};
}

test('Guide keeps the Steam library behind the startup OSD until Infinity maps', () => {
    const debug = 'eu.infinityos.InfinityLauncher.Debug.desktop';
    const {helper,calls,global,osds,timers,windows,advance} = setup({[debug]:'launcher'});
    const library = global.display.focus_window = steam();
    helper.sync();
    assert.equal(library.minimized,false);
    helper._hold();
    helper._hold();
    assert.equal(library.minimized,true);
    assert.deepEqual(calls.slice(1),[[debug,'context']]);
    assert.deepEqual(osds,[[2,debug,'Infinity Launcher is starting…',null,null]]);
    const big = steam('Steam Big Picture Mode');
    helper.sync(big);
    assert.equal(big.minimized,true);
    for (const other of [steam('Steam Sign In'),steam('Steam',{get_window_type:()=>1}),
        steam('Steam',{get_transient_for:()=>library}),steam('Steam',{get_wm_class:()=>'steam_app_1'})]) {
        helper.sync(other);
        assert.equal(other.minimized,false);
    }
    assert.equal(timers.get(2)(),true);
    assert.equal(osds.length,2);
    advance();
    library.minimized=false;
    helper.sync();
    assert.equal(library.minimized,true);
    windows.push({meta_window:{get_title:()=>'Infinity Launcher (DEBUG)'}});
    helper.sync();
    assert.equal(timers.size,0);
    advance();
    library.minimized=false;
    helper.sync();
    assert.equal(library.minimized,false);
    helper.destroy();
});

test('launcher status is bounded and clears on lock or disable', () => {
    for (const reason of ['timeout','lock','disable']) {
        const {helper,osds,timers,advance,sessionMode} = setup({'eu.infinityos.InfinityLauncher.desktop':'launcher'});
        helper._hold();
        if (reason === 'timeout') {
            for (let i=0; i<5; i++) advance();
            assert.equal(timers.get(2)(),false);
        } else if (reason === 'lock') {
            sessionMode.isLocked=true;
            helper.sync();
            assert.equal(timers.size,0);
        }
        helper.destroy();
        assert.equal(osds.length,1);
        assert.equal(timers.size,0);
    }
});

test('a late Steam library cannot take back a Guide hold or interrupt other windows', () => {
    const {helper,calls,windows,global,advance} = setup();
    const launcher = {get_title:()=>'Infinity Launcher',get_wm_class:()=>'godot'};
    windows.push({meta_window:launcher});
    helper.sync();
    helper._hold();
    global.display.focus_window = steam('Steam Sign In');
    helper.sync();
    assert.equal(calls.length,2);
    const library = steam();
    helper.sync(library);
    assert.equal(library.minimized,true);
    assert.equal(calls.length,2);
    // Mutter can focus the window after processing unminimize.
    global.display.focus_window = library;
    helper.sync();
    assert.equal(calls[2], launcher);
    global.display.focus_window = launcher;
    helper.sync();
    assert.equal(calls.length,3);
    advance();
    global.display.focus_window = steam();
    helper.sync();
    assert.equal(calls.length,3);
    assert.equal(global.display.focus_window.minimized,false);
    helper.destroy();
});

test('hotplug banner is debounced across transient loss and independent of window focus', () => {
    execFileSync('python3', ['-I', '-c', `
import runpy, sys
c = runpy.run_path(sys.argv[1])['Connections']()
assert c.update({1:'xbox'}, 0) == []
assert c.update({1:'xbox'}, 1) == ['xbox']
pads = {1:'xbox','steam':'steam'}
assert c.update(pads, 2) == []
assert c.update(pads, 2.7) == ['steam']
assert c.update({}, 3) == []
assert c.update(pads, 4) == []
assert c.update({}, 7) == []
assert c.update({3:'ps5'}, 8) == []
assert c.update({3:'ps5'}, 9) == ['ps5']
assert c.update({3:'ps5'}, 11) == []
assert c.update({}, 14) == []
assert c.update(pads, 15) == []
assert c.update(pads, 16) == ['xbox','steam']
`, join(extension,'guide.py')]);
});

test('connection notice follows physical labels and never interpolates unknown models', () => {
    const card = vm.runInNewContext(read('controller.js').replace(/^export /gm, '')+'\nconnectionCard');
    for (const [model, view, key, guide] of [['ps5','Create','□','PS'],['ps4','Share','□','PS'],
            ['steam','View','X','Steam'],['xbox','View','X','Xbox'],['switch','−','Y','Home']]) {
        const svg = card(model);
        for (const text of ['Hold 1 s','Mouse mode','Keyboard','Open launcher',view,key,guide])
            assert.ok(svg.includes('>'+text+'</text>'), text);
    }
    assert.equal(card('<script>'),null);
    assert.equal(card('constructor'),null);
});

test('connection notices work across the unlocked session without requiring the launcher', () => {
    const {helper,global,windows,sessionMode} = setup({'eu.infinityos.InfinityLauncher.desktop':'launcher'});
    const shown = [];
    helper._notice = {show:m=>shown.push(m), destroy(){}};
    helper._connected('ps5');
    sessionMode.isLocked = true;
    helper._connected('steam');
    sessionMode.isLocked = false;
    global.display.focus_window = {is_fullscreen:()=>true};
    helper._connected('xbox');
    global.display.focus_window = null;
    windows.push({meta_window:{get_title:()=>'Infinity Launcher'}});
    helper._connected('ps5');
    assert.deepEqual(shown, ['ps5','xbox','ps5']);
    const standalone = setup();
    standalone.helper._notice = helper._notice;
    standalone.helper._connected('steam');
    assert.equal(shown.at(-1),'steam');
    standalone.helper.destroy();
    helper.destroy();
});

test('empty desktop and overview support manual pointing without a tutorial', () => {
    const {pointer, focus, win, Main} = inputContext();
    assert.equal(focus(null, false), 'desktop');
    assert.equal(pointer.wantsHints, false);
    Main.overview.visible = true;
    Main.actionMode = 2;
    assert.equal(focus(win('editor','File')), 'desktop');
    assert.equal(pointer.wantsHints, false);
    Main.sessionMode.isLocked = true;
    assert.equal(focus(null), 'off');
});

test('manual mouse mode follows desktop focus but never carries a click or enters a game', () => {
    execFileSync('python3', ['-I', '-c', `
import runpy,sys
m = runpy.run_path(sys.argv[1])
change = m['next_pointer']
p = change(None, 'manual', False)
zero = (0,0,0,0)
p.step(1, set(), zero, 0)
p.step(1, {m['VIEW']}, zero, 1)
assert p.step(1, {m['VIEW']}, zero, 2.1)==['on']
p = change(p, 'desktop', False)
assert p.active and p.announced and not p.hints
assert p.step(1, {m['A']}, zero, 3)==[]
assert p.step(1, set(), zero, 4)==[]
assert p.step(1, {m['A']}, zero, 5)==['left']
assert change(p, 'off', False) is None
assert not change(change(None,'auto',True),'manual',False).active
`, join(extension,'guide.py')]);
});

test('a live Steam controller uses gamepad bindings on desktop and releases them for games', () => {
    execFileSync('python3', ['-I', '-c', `
import runpy,sys
m = runpy.run_path(sys.argv[1])
desktop=m['SteamDesktop']()
events=[]
desktop.update.__func__.__globals__['steam_client'] = lambda: 'client'
desktop.send=lambda client, app: events.append((client,app)) or True
def sample(t,keys=(),active=True):
    desktop.update(active, {'physical':(None,'steam',set(keys),())}, t)
desktop.update(True, {}, 0)
sample(1,active=False)
assert not events
sample(2)
sample(3)
sample(6)
assert events == [('client',241100)]*2
sample(7,[6])
sample(8,[6])
sample(8.1)
sample(8.4)
assert events == [('client',241100)]*3
sample(9,active=False)
sample(10,active=False)
assert events[-1]==('client',0) and len(events)==4
sample(11)
desktop.update(True, {}, 11.1)
assert events[-1]==('client',241100)
desktop.update(True, {}, 12.2)
assert events[-1]==('client',0)
`,join(extension,'guide.py')]);
});

test('SDL hotplug queue is pumped before enumerating newly connected pads', () => {
    execFileSync('python3', ['-I', '-c', `
import runpy,sys
g=runpy.run_path(sys.argv[1])
class SDL:
    ready=False
    def SDL_PumpEvents(self): self.ready=True
    def SDL_FlushEvents(self, start, end): assert self.ready
    def SDL_GetGamepads(self, count):
        assert self.ready
        count._obj.value=1
        return [13]
    def SDL_OpenGamepad(self, ident): return 7
    def SDL_GetGamepadVendor(self, pad): return 0x28de
    def SDL_GetGamepadProduct(self, pad): return 0x1304
    def SDL_GetGamepadType(self, pad): return 0
    def SDL_GetGamepadName(self, pad): return b'Wireless Steam Controller'
    def SDL_free(self, ids): pass
pads={}
g['discover'](SDL(),pads)
assert pads[13][2]=='steam'
`, join(extension,'guide.py')]);
});
