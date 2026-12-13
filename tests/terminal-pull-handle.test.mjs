import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';
const source = readFileSync(new URL('../packages/infinity-terminal/root/usr/share/gnome-shell/extensions/ghostty@infinityos.org/pull-handle.js', import.meta.url), 'utf8').replace(/^import .*;\n/gm, '').replace('export class', 'class');
function fixture() {
    let fullscreen = false, toggle = 0, shown = 0, hidden = 0, grabs = 0, dismissed = 0;
    const signal = {connect() { return 1; }, disconnect() {}, connectObject() {}, disconnectObject() {}};
    const drawing = [];
    const cr = new Proxy({}, {get: (_, key) => (...args) => drawing.push([key, ...args])});
    const actor = {translation_y: 0, remove_all_transitions() {}, ease(values) { this.translation_y = values.translation_y; values.onComplete?.(); }};
    const window = {minimized: true, activate() {this.activated=true;}, get_frame_rect: () => ({y:30, height:500}), get_compositor_private: () => actor};
    const terminal = {_findWindow: () => window, _toggle() {toggle++;},
        _showTerminal(options) {terminal.showOptions = options; shown++; window.minimized = false;}, _hide() {hidden++;},
        _monitor: () => ({height:1000,y:0}), _topInset: () => 30, _settings: {set_double(k,v) {terminal.savedHeight=v*1000;}}, _place() {}, _offscreenOffset: () => -500, _syncResizeHandle() {}};
    const Main = {panel: {...signal, statusArea: {dateMenu: {...signal, get_transformed_position: () => [662, 0], get_transformed_size: () => [100, 32]}},
        get_transformed_position: () => [0, -52], get_transformed_size: () => [1500, 32], get_theme_node: () => ({get_background_color: () => ({red: 11, green: 9, blue: 18, alpha: 255})})},
        layoutManager: {...signal, primaryMonitor: {index: 0, x:0, y: 0,width:1500}, addTopChrome() {}, removeChrome() {}}, overview: {...signal, visible: false}, sessionMode: {...signal, isLocked: false}};
    const context = {
        GObject: {registerClass: klass => klass},
        Mtk: {Region: {create() {return {rows: [], is_empty() {return this.rows.length === 0;}, union_rectangle(rect) {this.rows.push(rect);}};}},
            Rectangle: class {constructor(rect) {Object.assign(this, rect);}}},
        Cairo: {ImageSurface: {createFromPNG: path => ({path, getWidth: () => 3000})}},
        Gio: {Settings: class {constructor(){Object.assign(this, signal);} get_string(){return terminal.scheme || 'prefer-dark';}}}, GLib: {PRIORITY_DEFAULT: 0, timeout_add: () => 1, Source: {remove() {}}}, Main, Atk: {Role: {PUSH_BUTTON: 1}}, console,
        St: {DrawingArea: class {constructor() {Object.assign(this, signal); this.visible = true; this.mapped = true;}
            get_transformed_position() {return [this.x + this.width * (1 - this.scale_x) / 2, this.y];}
            get_transformed_size() {return [this.width * this.scale_x, this.height * this.scale_y];}
            set_cursor_type(value) {this.cursor=value;} contains(a) {return a === this;} set_pivot_point() {} ease(values) {Object.assign(this, values);} set_size(w,h) {this.width=w;this.height=h;} set_position(x,y) {this.x=x;this.y=y;} queue_repaint() {} get_context() {return cr;} get_surface_size() {return [180,18];} hide() {this.visible=false;} destroy() {this.destroyed=true;}}, ThemeContext: {get_for_stage: () => ({scale_factor: 1})}, Settings: {get: () => ({enable_animations: true})}},
        Clutter: {Effect: class {}, CursorType: {GRAB: 17, GRABBING: 18}, EventType: {BUTTON_PRESS: 1, BUTTON_RELEASE: 2, MOTION: 3, KEY_PRESS: 4}, ModifierType: {BUTTON1_MASK: 1}, KEY_Escape: 27, KEY_Return: 13, KEY_space: 32, EVENT_STOP: true, EVENT_PROPAGATE: false, AnimationMode: {EASE_OUT_CUBIC: 1}},
        global: {get_current_time: () => 1, get_window_actors: () => terminal.windows || [], display: {...signal, get_monitor_in_fullscreen: () => fullscreen}, stage: {...signal, get_size: () => [1500, 1000], set_key_focus() {}, get_event_actor: () => handle.actor, grab() {grabs++;return {dismiss() {dismissed++;}};}}}, terminal};
    context.St.Widget = context.St.DrawingArea;
    const handle = vm.runInNewContext(`${source}\nnew TerminalPullHandle(terminal)`,context);
    const event = (type,y,held=1,key=0) => handle.event({type:()=>type,get_coords:()=>[750,y],get_button:()=>1,get_state:()=>held,get_key_symbol:()=>key});
    return {handle,terminal,actor,window,drawing,Main,event,global:context.global,get toggle(){return toggle;},get shown(){return shown;},get hidden(){return hidden;},get balanced(){return grabs===dismissed;},fullscreen(value){fullscreen=value;handle.sync();}};
}

test('late and rebuilt native panel backdrops reconnect without changing handle height', () => {
 const f=fixture();
 let refreshed=0, repainted=0;
 const create=()=>({widgets:{panel:f.Main.panel},
  terminalSurface:{set_clip() {},queue_redraw(){repainted++;}},is_dtp_panel:false});
 const native=create();
 const blur={actors_list:[native],refreshTerminalHandle(){refreshed++;}};
 f.global.blur_my_shell={_panel_blur:blur};
 f.handle.sync();
 assert.equal(refreshed,1);
 assert.equal(repainted,1);
 // Retry until the asynchronous BMS allocation actually attaches its effect.
 f.handle.sync(); assert.equal(refreshed,2);
 native.terminalClip={handle:f.handle};
 for(let i=0;i<10;i++) f.handle.sync();
 assert.equal(refreshed,2);
 assert.equal(repainted,2, 'idle verification must not redraw the blur');
 blur.actors_list=[create()];
 f.handle.sync(); assert.equal(refreshed,3);
 assert.equal(repainted,3);
});

test('native clip paints through the GNOME 51 GJS API without PaintContext.get_stage_view', () => {
 const f=fixture();
 f.Main.panel.get_transformed_position=()=>[0,0];
 const calls=[];
 const framebuffer={push_region_clip(region){calls.push(region.rows);},pop_clip(){calls.push('pop');}};
 const view={layout:{x:0,y:0},get_scale:()=>1,get_framebuffer:()=>framebuffer};
 f.Main.panel.peek_stage_views=()=>[view];
 const clip=f.handle.createBackdropClip();
 clip.get_actor=()=>({continue_paint(){calls.push('paint');}});
 clip.vfunc_paint(null,{get_framebuffer:()=>framebuffer},0);
 assert(calls[0].some(row=>row.y>32), 'blur includes the handle');
 assert.deepEqual(calls.slice(1),['paint','pop']);
});
test('unmapped or offscreen panel never paints an unclipped rectangle', () => {
 const f=fixture(), fb={};
 const clip=f.handle.createBackdropClip();
 clip.get_actor=()=>({continue_paint(){assert.fail('unexpected blur paint');}});
 const paint=()=>clip.vfunc_paint(null,{get_framebuffer:()=>fb},0);
 f.Main.panel.peek_stage_views=()=>[];
 paint();
 f.Main.panel.peek_stage_views=()=>[{layout:{x:0,y:0},get_scale:()=>1,get_framebuffer:()=>({})}];
 paint();
 f.Main.panel.peek_stage_views=()=>[{layout:{x:0,y:0},get_scale:()=>1,get_framebuffer:()=>fb}];
 f.handle.actor.mapped=false;
 paint();
 delete f.Main.panel.statusArea.dateMenu;
 f.handle.sync();
});

test('partial repaint bounds track compact size and omit the panel overlap', () => {
 const f=fixture(), bounds=[];
 const surface={set_clip(...args){bounds.push(args);},queue_redraw(){}};
 f.handle.nativeBackdrop={terminalSurface:surface};
 for (const scale of [1,.75,.5,1]) {
   f.handle.actor.scale_x=f.handle.actor.scale_y=scale;
   f.handle.repaintBackdrop();
 }
 assert.deepEqual(bounds,[[0,0,180,15],[22.5,0,135,12],[45,0,90,8],[0,0,180,15]]);
});

test('symmetric curve stays screen-centered despite stale clock allocation',()=>{
    const f=fixture();assert.equal(f.handle.actor.x,660);assert.equal(f.handle.actor.y,30);f.handle.paint();
    const curves=f.drawing.filter(x=>x[0]==='curveTo');assert.equal(curves.length,4);
    assert.deepEqual(Array.from(curves[0].slice(1)),[32,2,48,17,78,17]);
    assert.deepEqual(Array.from(curves[1].slice(1)),[132,17,148,2,180,2]);
    assert.equal(f.drawing.at(-1)[0],'$dispose');
});
test('click toggles once; drag follows pointer and settles open',()=>{
    const f=fixture();f.event(1,40);f.event(2,40);assert.equal(f.toggle,1);
    f.event(1,40);f.event(3,240);assert.equal(f.shown,1);assert.equal(f.actor.translation_y,-290);
    f.event(2,240);assert.equal(f.actor.translation_y,0);assert.equal(f.terminal.savedHeight,210);assert(f.window.activated);assert.equal(f.toggle,1);assert(f.balanced);
});
test('short pull and Escape cancel; cold-start cancellation clears pending show',()=>{
    const f=fixture();f.event(1,40);f.event(3,60);f.event(2,60);assert.equal(f.hidden,1);
    f.window.minimized=true;f.event(1,40);f.event(3,200);f.terminal._firstFrame={};f.event(4,200,1,27);
    assert.equal(f.terminal._pendingShow,false);assert(f.balanced);
});
test('fullscreen, overview and lock hide the handle and panel lines', () => {
    const f = fixture();
    const chrome = [f.handle.actor, f.handle.panelLine, f.handle.panelLineRight];
    assert(chrome.every(actor => actor.visible));
    f.fullscreen(true);
    assert(chrome.every(actor => !actor.visible));
    f.fullscreen(false);
    assert(chrome.every(actor => actor.visible));
    f.Main.overview.visible = true;
    f.handle.sync();
    assert(chrome.every(actor => !actor.visible));
    f.Main.overview.visible = false;
    f.Main.sessionMode.isLocked = true;
    f.handle.sync();
    assert(chrome.every(actor => !actor.visible));
});
test('destroy releases active pointer grab',()=>{const f=fixture();f.event(1,40);f.event(3,200);f.handle.destroy();assert(f.balanced);});

test('glove cursors switch on press and restore after release, Escape and destroy', () => {
    for (const finish of ['release', 'escape', 'destroy']) {
        const f = fixture();
        assert.equal(f.handle.actor.cursor, 17);
        f.event(1, 40);
        const surface = f.handle.cursorSurface;
        assert.equal(surface.cursor, 18);
        assert.equal(f.handle.actor.cursor, 18);
        f.event(3, 200);
        assert.equal(f.terminal.showOptions.bounce, false);
        if (finish === 'release') f.event(2, 200);
        else if (finish === 'escape') f.event(4, 200, 1, 27);
        else f.handle.destroy();
        assert(surface.destroyed);
        assert.equal(f.handle.cursorSurface, null);
        assert.equal(f.handle.actor.cursor, 17);
    }
});

test('pulling an open terminal into the panel hides it without saving a tiny height',()=>{
 const f=fixture(); f.window.minimized=false; f.event(1,40); f.event(3,20); f.event(2,20);
 assert.equal(f.hidden,1); assert.equal(f.terminal.savedHeight,undefined);
});

test('open terminal smoothly compacts bulge and restores it after minimizing',()=>{
 const f=fixture(); f.window.minimized=false; f.handle.sync();
 assert(f.handle.actor.visible); assert(f.handle.panelLine.visible); assert.equal(f.handle.actor.scale_y,.5); assert.equal(f.handle.actor.duration,180);
 f.window.minimized=true; f.handle.sync(); assert(f.handle.actor.visible); assert.equal(f.handle.actor.scale_y,1);
});
test('light mode uses dark ink and hamburger is raised three pixels',()=>{
 const f=fixture(); f.terminal.scheme='prefer-light'; f.handle.sync(); f.handle.paint();
 assert(f.handle.light); assert.match(f.handle.panelLine.style,/70, 40, 100/);
 assert.deepEqual(f.drawing.filter(x=>x[0]==='moveTo' && x[1]===85).map(x=>x[2]),[3,6,9]);
 assert(f.drawing.some(x=>x[0]==='setSourceRGBA' && x[1]===33/255));
});

test('a window touching the panel compacts the handle and moving it away restores size',()=>{
 const f=fixture(); let top=32;
 f.terminal.windows=[{meta_window:{minimized:false,showing_on_its_workspace:()=>true,get_monitor:()=>0,can_close:()=>true,get_frame_rect:()=>({x:0,y:top,width:1500,height:800})}}];
 f.handle.sync(); assert.equal(f.handle.actor.scale_y,.5);
 top=100; f.handle.sync(); assert.equal(f.handle.actor.scale_y,1);
});


test('title-bar maximization compacts with a panel gap and restores on unmaximize',()=>{
 const f=fixture();
 const callbacks=new Map();
 const candidate={minimized:false,showing_on_its_workspace:()=>true,get_monitor:()=>0,
  can_close:()=>true,maximized_vertically:false,
  get_frame_rect:()=>({x:0,y:48,width:1500,height:800}),
  connect(signal,callback){callbacks.set(signal,callback);return signal;},disconnect(){}};
 f.terminal.windows=[{meta_window:candidate}];
 f.handle.sync(); assert.equal(f.handle.actor.scale_y,1);
 candidate.maximized_vertically=true; callbacks.get('notify::maximized-vertically')();
 assert.equal(f.handle.actor.scale_y,.5);
 candidate.minimized=true; callbacks.get('notify::minimized')();
 assert.equal(f.handle.actor.scale_y,1);
 candidate.minimized=false; candidate.maximized_vertically=false;
 callbacks.get('notify::maximized-vertically')();
 assert.equal(f.handle.actor.scale_y,1);
});


test('clock correction is stable and follows text-width and allocation changes', () => {
 const f=fixture(), clock=f.Main.panel.statusArea.dateMenu;
 let base=660, width=100;
 clock.translation_x=0;
 clock._clockDisplay={get_transformed_position:()=>[base+clock.translation_x,0],get_transformed_size:()=>[width,32]};
 f.handle.sync(); assert.equal(base+clock.translation_x+width/2,750);
 const translation=clock.translation_x;
 f.handle.sync(); assert.equal(clock.translation_x,translation);
 width=140; base=690; f.handle.sync();
 assert.equal(base+clock.translation_x+width/2,750);
 assert.equal(f.handle.actor.x+f.handle.actor.width/2,750);
 f.handle.destroy(); assert.equal(clock.translation_x,0);
});

test('native panel blur extends through the contour and follows compact mode', () => {
 const f=fixture();
 f.Main.panel.get_transformed_position=()=>[0,0];
 const framebuffer={};
 const view={layout:{x:0,y:0}, get_scale:()=>1, get_framebuffer:()=>framebuffer};
 const region=()=>f.handle.backdropRegion(view, framebuffer).rows;
 const rows=region();
 assert.ok(rows.every(row=>row.x>=660 && row.x+row.width<=840 && row.height===1));
 assert.equal(rows[0].y,32);
 assert.ok(rows[0].width>rows.at(-1).width);
 assert.equal(rows.at(-1).x+rows.at(-1).width/2,750);
 assert.equal(rows.at(-1).y,46);
 f.window.minimized=false;
 f.handle.sync();
 assert.ok(region().length<rows.length);
 assert.equal(f.handle.panelLine.width,705);
 assert.equal(f.handle.panelLineRight.x,795);
 f.fullscreen(true);
 assert.equal(region().length,0);
});

test('static vibrancy uses the panel strip at the same stage coordinates and reapplies its tint', () => {
 const f=fixture();
 f.Main.panel.get_transformed_position=()=>[0,0];
 const tint={name:'wackPanelProximityOverlay',visible:true,opacity:128,
     get_theme_node:()=>({get_background_color:()=>({red:30,green:25,blue:42,alpha:128})})};
 f.Main.panel.get_children=()=>[
     {name:'wackPanelBackdrop',visible:true,opacity:255,_infinityPanelStrip:{path:'/panel.png',width:1500}},
     tint,
 ];
 f.handle.paint();
 assert(f.drawing.some(call=>call[0]==='translate' && call[1]===-660 && call[2]===-30));
 assert(f.drawing.some(call=>call[0]==='rectangle' && call[2]===2));
 assert(f.drawing.some(call=>call[0]==='setSourceSurface' && call[1].path==='/panel.png'));
 assert(f.drawing.some(call=>call[0]==='setSourceRGBA' && call[1]===30/255 && call[4]===(128/255)**2));
});

test('odd-width clock lands on an integer origin and does not oscillate', () => {
 const f=fixture(), clock=f.Main.panel.statusArea.dateMenu;
 for (const scale of [1, 1.25, 2]) {
  let base=660.25;
  clock.translation_x=.5;
  clock.get_parent=()=>({width:1000,get_transformed_size:()=>[1000*scale,32]});
  clock._clockDisplay={get_transformed_position:()=>[base+clock.translation_x*scale,0],get_transformed_size:()=>[101,32]};
  f.handle.sync();
  const origin=base+clock.translation_x*scale;
  assert.equal(origin,700);
  assert.ok(Math.abs(origin+101/2-750)<=.5);
  const translation=clock.translation_x;
  for(let i=0;i<20;i++) f.handle.sync();
  assert.equal(clock.translation_x,translation);
 }
});

test('the first pixel of a pull places the frame bottom at the pointer', () => {
    for (const widgetsHeight of [0, 82, 164]) {
        for (const initiallyOpen of [false, true]) {
            const f = fixture();
            const monitorY = 250;
            f.terminal._monitor = () => ({y: monitorY, height: 1000});
            f.terminal._topInset = () => 32 + widgetsHeight;
            f.window.minimized = !initiallyOpen;
            // Keep the frame stale to simulate a pending Wayland resize.
            const frame = {y: monitorY + f.terminal._topInset() + 3, height: 500};
            f.window.get_frame_rect = () => frame;
            f.handle.sync();
            const pressY = monitorY + (initiallyOpen ? 34 : 43);
            f.event(1, pressY);
            for (const y of [pressY + 1, monitorY + 340, monitorY + 950, monitorY + 260]) {
                f.event(3, y);
                assert.equal(frame.y + frame.height + f.actor.translation_y, y);
            }
            f.event(2, monitorY + 360);
            assert.equal(f.terminal.savedHeight, 360 - f.terminal._topInset());
        }
    }
});

test('release before the first frame uses the same pointer height', () => {
    const f = fixture();
    f.terminal._firstFrame = {};
    f.terminal._topInset = () => 114;
    f.event(1, 42);
    f.event(3, 60);
    f.event(2, 350);
    assert.equal(f.terminal._pendingShow, true);
    assert.equal(f.terminal.savedHeight, 236);
});

test('a large pull previews without changing saved height on Escape', () => {
    for (const minimized of [true, false]) {
        const f = fixture();
        f.window.minimized = minimized;
        f.event(1, 40);
        f.event(3, 780);
        assert.equal(f.handle.previewHeight, 750);
        assert.equal(f.terminal.savedHeight, undefined);
        f.event(4, 780, 1, 27);
        assert.equal(f.handle.previewHeight, undefined);
        assert.equal(f.terminal.savedHeight, undefined);
        assert.equal(f.hidden, minimized ? 1 : 0);
    }
});

test('Snap Assist avoids covering the grip until a dragged window approaches', () => {
    const code = readFileSync(new URL('../root/usr/share/gnome-shell/extensions/tilingshell@ferrarodomenico.com/components/snapassist/snapAssist.js', import.meta.url), 'utf8');
    const start = code.indexOf('  handleOpening(window, currPointerPos, ease = false) {');
    const end = code.indexOf('  handleTileHovering(cursorPos)', start);
    const grip = {visible: true};
    const Main = {panel: {_infinityTerminalPullHandle: {actor: grip}}, layoutManager: {primaryMonitor: {x: 0}}};
    const chooser = vm.runInNewContext(`({${code.slice(start, end)}})`, {Main, global: {windowGroup: {}}});
    Object.assign(chooser, {width: 560, height: 100, x: 470, _container: {x: 0, y: 30},
        _desiredY: -84, _snapAssistantThreshold: 54, get_parent: () => null,
        isBetween: (a, v, b) => a <= v && v <= b,
        open() { this._showing = true; },
        close() { this._showing = this._isEnlarged = false; }});
    chooser.handleOpening({}, {x: 750, y: 500});
    assert.equal(chooser._showing, false);
    chooser.handleOpening({}, {x: 750, y: 40});
    assert.ok(chooser._showing && chooser._isEnlarged);
    chooser.handleOpening({}, {x: 750, y: 500});
    assert.equal(chooser._showing, false);
    grip.visible = false;
    chooser.handleOpening({}, {x: 750, y: 500});
    assert.equal(chooser._showing, true);
});
