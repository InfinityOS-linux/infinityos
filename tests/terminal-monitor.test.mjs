import assert from 'node:assert/strict';
import test from 'node:test';
import {appendSample, defaultMetrics, formatMetric, dropPosition, resolveMetric, uniqueMetrics, toggleMetric, dropMetric, Stopwatch, Countdown, networkCounters, networkRate} from
    '../packages/infinity-terminal/root/usr/share/gnome-shell/extensions/ghostty@infinityos.org/monitor-model.mjs';

test('selected GPU identity is preserved across enumeration and disconnection', () => {
    const a = {id: 'nvidia:GPU-a:temp', label: 'GPU Temp A', value: 54, unit: '°C'};
    const b = {id: 'nvidia:GPU-b:temp', label: 'GPU Temp B', value: 48, unit: '°C'};
    assert.equal(resolveMetric(a.id, [b, a]), a);
    assert.equal(resolveMetric(a.id, [b]).value, null);
    assert.equal(formatMetric(resolveMetric(a.id, [b])), 'N/A');
    assert.equal(resolveMetric('auto:gpu-temp', [b, a]), b);
});

test('temperatures, memory, zero and unknown values format without inventing data', () => {
    assert.equal(formatMetric({value: 0, unit: '°C'}, true), '32 °F');
    assert.equal(formatMetric({value: 12, maximum: 32, unit: 'GiB'}), '12.0 / 32.0 GiB');
    assert.equal(formatMetric({value: null, unit: 'W'}), 'N/A');
    assert.equal(formatMetric({value: NaN, unit: 'W'}), 'N/A');
    assert.equal(resolveMetric('cpu:tdp', [], 105).value, 105);
    assert.equal(resolveMetric('cpu:tdp', [], 0).value, null);
});

test('history is bounded and missing readings create gaps', () => {
    assert.deepEqual(appendSample([1, 2, 3], null, 3), [2, 3, null]);
    assert.deepEqual(appendSample([1, null], 0, 3), [1, null, 0]);
});

test('drag targets include adjacent tiles, both edges and gaps in a scrolled row', () => {
    const cells = [{id: 'a', left: -20, right: 80}, {id: 'b', left: 88, right: 268}, {id: 'c', left: 276, right: 420}];
    assert.deepEqual(dropPosition(cells, 'a', 100), {id: 'b', after: true, edge: 268});
    assert.deepEqual(dropPosition(cells, 'c', 255), {id: 'b', after: false, edge: 88});
    assert.deepEqual(dropPosition(cells, 'c', 82), {id: 'b', after: false, edge: 88});
    assert.deepEqual(dropPosition(cells, 'b', -23), {id: 'a', after: false, edge: -20});
    assert.deepEqual(dropPosition(cells, 'b', 500), {id: 'c', after: true, edge: 420});
    assert.equal(dropPosition(cells, 'a', 81), null);
    assert.equal(dropPosition(cells, 'b', 165), null);
    assert.equal(dropPosition(cells, 'missing', 80), null);
    assert.ok(defaultMetrics.includes('memory:used'));
});

test('monitor cells use GNOME 51 BoxLayout orientation', async () => {
    const {readFileSync} = await import('node:fs');
    const vm = await import('node:vm');
    const source = readFileSync(new URL('../packages/infinity-terminal/root/usr/share/gnome-shell/extensions/ghostty@infinityos.org/hardware-monitor.js', import.meta.url), 'utf8')
        .replace(/^import .*;\n/gm, '').replace('export class', 'class');
    class Actor {
        constructor(properties = {}) {
            if ('vertical' in properties) throw Error('No property vertical on StBoxLayout');
            Object.assign(this, properties);
        }
        add_child(child) { (this.children ??= []).push(child); } set_child(child) { this.child = child; } connect() {} destroy_all_children() {}
    }
    const prototype = vm.runInNewContext(`${source}\nHardwareMonitor.prototype`, {
        GLib: {get_language_names: () => ['en']}, global: {stage: {}},
        DND: {makeDraggable: () => ({connect() {}})},
        Clutter: {Orientation: {VERTICAL: 1}, ActorAlign: {START: 0, FILL: 1}},
        St: {Widget: Actor, Icon: Actor, BoxLayout: Actor, ScrollView: Actor, Button: Actor, Label: Actor, DrawingArea: Actor,
            PolicyType: {AUTOMATIC: 1, NEVER: 2, EXTERNAL: 3}, ThemeContext: {get_for_stage: () => ({scale_factor: 1})}},
    });
    const monitor = Object.create(prototype);
    monitor.actor = new Actor();
    monitor._settings = {get_strv: () => ['auto:cpu-temp']};
    monitor._update = () => {};
    monitor._rebuild();
    assert.equal(monitor._cells.length, 1);
    assert.equal(monitor.actor.children[0].hscrollbar_policy, 3);
    const cell = monitor._cells[0];
    const [header, graph] = cell.actor.child.children;
    assert.equal(graph, cell.graph);
    assert.equal(header.children[0], cell.icon);
    assert.deepEqual(header.children[1].children, [cell.label, cell.value]);
    assert.equal(monitor._cells[0].label.y_expand, false);
});

test('opening a Shell menu keeps terminal visible; switching apps still hides it', async () => {
    const {readFileSync} = await import('node:fs');
    const vm = await import('node:vm');
    const source = readFileSync(new URL('../packages/infinity-terminal/root/usr/share/gnome-shell/extensions/ghostty@infinityos.org/extension.js', import.meta.url), 'utf8');
    const start = source.indexOf('() => {', source.indexOf('this._focusId ='));
    const end = source.indexOf('\n        });', start);
    const global = {display: {focus_window: null}};
    const callback = vm.runInNewContext(`(function () ${source.slice(start + 6, end)}\n})`, {global});
    let hidden = 0;
    const window = {minimized: false};
    const controller = {_hardware: {menuOpen: false}, _settings: {get_boolean: () => false},
        _findWindow: () => window, _hide() {hidden++;}};
    callback.call(controller);
    assert.equal(hidden, 0);
    global.display.focus_window = window;
    callback.call(controller);
    assert.equal(hidden, 0);
    const dialog = {};
    window.is_ancestor_of_transient = focus => focus === dialog;
    global.display.focus_window = dialog;
    callback.call(controller);
    assert.equal(hidden, 0);
    global.display.focus_window = {};
    callback.call(controller);
    assert.equal(hidden, 1);
});

test('monitor hides missing readings without forgetting selections and restores recovered sensors', async () => {
    const {readFileSync} = await import('node:fs');
    const vm = await import('node:vm');
    const source = readFileSync(new URL('../packages/infinity-terminal/root/usr/share/gnome-shell/extensions/ghostty@infinityos.org/hardware-monitor.js', import.meta.url), 'utf8')
        .replace(/^import .*;\n/gm, '').replace('export class', 'class');
    const prototype = vm.runInNewContext(`${source}\nHardwareMonitor.prototype`, {
        GLib: {get_language_names: () => ['en']}, resolveMetric, formatMetric, appendSample, metricTone: () => 'accent',
    });
    let hide = true;
    const monitor = Object.create(prototype);
    monitor._settings = {get_int: () => 0, get_boolean: key => key === 'monitor-hide-unavailable' && hide};
    monitor._metrics = [];
    monitor._emptyButton = {};
    monitor._setIcon = () => {};
    monitor._cells = [{id: 'cpu:clock', separator: {}, actor: {}, value: {}, label: {}, graph: {queue_repaint() {}}}];
    monitor._update(false);
    assert.equal(monitor._cells[0].actor.visible, false);
    assert.equal(monitor._emptyButton.visible, true);
    hide = false;
    monitor._update(false);
    assert.equal(monitor._cells[0].actor.visible, true);
    hide = true;
    monitor._metrics = [{id: 'cpu:clock', label: 'CPU Clock', value: 2, unit: 'GHz'}];
    monitor._update(false);
    assert.equal(monitor._cells[0].actor.visible, true);
    assert.equal(monitor._emptyButton.visible, false);
});

test('sensor menu follows click coordinates and marks displayed, hidden and unselected sources', async () => {
    const {readFileSync} = await import('node:fs');
    const vm = await import('node:vm');
    const source = readFileSync(new URL('../packages/infinity-terminal/root/usr/share/gnome-shell/extensions/ghostty@infinityos.org/hardware-monitor.js', import.meta.url), 'utf8')
        .replace(/^import .*;\n/gm, '').replace('export class', 'class');
    const items = [];
    const shield = {};
    const stack = [shield];
    class Item {
        constructor(label) { this.label = label; this.menu = {addMenuItem() {}, addAction: (text, run) => Object.assign(new Item(text), {run})}; items.push(this); }
        connect() {} add_style_class_name() {} setOrnament(value) { this.ornament = value; }
    }
    const prototype = vm.runInNewContext(`${source}\nHardwareMonitor.prototype`, {
        GLib: {get_language_names: () => ['en']}, global: {get_pointer: () => [900, 120, 0]},
        Main: {layoutManager: {screenShieldGroup: shield}, uiGroup: {set_child_below_sibling(actor, sibling) {
            stack.splice(stack.indexOf(actor), 1);
            stack.splice(stack.indexOf(sibling), 0, actor);
        }}},
        PopupMenu: {PopupMenuItem: Item, PopupSubMenuMenuItem: Item, PopupSeparatorMenuItem: Item,
            PopupSwitchMenuItem: Item, Ornament: {CHECK: 'check', DOT: 'dot', NONE: 'none'}},
        resolveMetric, formatMetric, uniqueMetrics, toggleMetric, dropMetric, widgetChoices: [], addAppAction() {},
    });
    const monitor = Object.create(prototype);
    const ram = {id: 'memory:used', label: 'RAM', group: 'System', value: 2, unit: 'GiB'};
    const gpu = {id: 'nvidia:GPU-a:temp', label: 'GPU Temp', group: 'GPU', value: null, unit: '°C'};
    const disk = {id: 'disk:/', label: 'Disk', group: 'Disks', value: 6, unit: 'GiB'};
    monitor._metrics = [ram, gpu, disk];
    monitor._cells = [{id: 'memory:used', metric: ram, actor: {visible: true}},
        {id: 'auto:gpu-temp', metric: gpu, actor: {visible: false}}];
    monitor._settings = {get_strv: () => ['memory:used', 'auto:gpu-temp'], get_int: () => 0, get_boolean: () => true};
    monitor._menuAnchor = {set_position(x, y) { this.position = [x, y]; }};
    monitor._menu = {actor: {}, close() {}, removeAll() {}, addMenuItem() {}, open() {
        if (stack.includes(this.actor)) stack.splice(stack.indexOf(this.actor), 1);
        stack.push(this.actor);
    }};
    monitor._openMenu(-1, [300, 80]);
    assert.deepEqual(monitor._menuAnchor.position, [300, 80]);
    assert.equal(items.find(item => item.label.startsWith('RAM (')).ornament, 'check');
    const selectedGpu = items.find(item => item.label.startsWith('GPU Temp ('));
    assert.equal(selectedGpu.ornament, 'dot');
    assert.ok(selectedGpu.label.endsWith('hidden'));
    assert.equal(items.find(item => item.label.startsWith('Disk (')).ornament, 'none');
    assert.equal(stack[0], monitor._menu.actor);
    assert.equal(stack[1], shield);
    monitor._openMenu(-1);
    assert.deepEqual(monitor._menuAnchor.position, [900, 120]);

    monitor._cells.push({id: disk.id, metric: disk, actor: {visible: true}});
    const top = [];
    let saved;
    monitor._settings.get_strv = () => monitor._cells.map(cell => cell.id);
    monitor._settings.set_strv = (_key, ids) => { saved = ids; };
    monitor._menu.addMenuItem = item => top.push(item.label);
    monitor._menu.addAction = label => top.push(label);
    monitor._openMenu(0, [180, 90]);
    assert.deepEqual(top.filter(Boolean), ['Add widget', 'Add monitor', 'Move', 'Settings', 'Remove · RAM']);
    items.find(item => item.label === 'Move right').run();
    assert.deepEqual(Array.from(saved), ['auto:gpu-temp', disk.id, ram.id], 'move skips hidden sensors');

    items.length = 0;
    monitor._anchor = () => [180, 90];
    monitor._cells[0].value = {text: '2 GiB'};
    monitor._openTile(monitor._cells[0]);
    items.find(item => item.label?.startsWith('GPU Temp (')).run();
    assert.deepEqual(Array.from(saved), ['auto:gpu-temp', ram.id, disk.id], 'changing to a selected sensor preserves both tiles');
});

test('selection toggles off aliases and legacy duplicates without losing other devices', () => {
    const metrics = [{id: 'gpu:a', label: 'GPU Temp A'}, {id: 'gpu:b', label: 'GPU Temp B'}];
    assert.deepEqual(toggleMetric(['auto:gpu-temp', 'gpu:a', 'gpu:b'], 'gpu:a', metrics), ['gpu:b']);
    assert.deepEqual(toggleMetric(['gpu:b'], 'gpu:a', metrics), ['gpu:b', 'gpu:a']);
    assert.deepEqual(uniqueMetrics(['auto:gpu-temp', 'gpu:a', 'gpu:b', 'gpu:b'], metrics), ['auto:gpu-temp', 'gpu:b']);
    assert.deepEqual(toggleMetric(['widget:weather'], 'widget:weather', []), []);
});

test('drop inserts before or after target, preserving hidden sensors and widgets', () => {
    const ids = ['cpu', 'hidden', 'widget:weather', 'ram'];
    assert.deepEqual(dropMetric(ids, 'ram', 'cpu', false), ['ram', 'cpu', 'hidden', 'widget:weather']);
    assert.deepEqual(dropMetric(ids, 'cpu', 'widget:weather', true), ['hidden', 'widget:weather', 'cpu', 'ram']);
    assert.deepEqual(dropMetric(ids, 'cpu', 'cpu', true), ids);
    assert.deepEqual(dropMetric(ids, 'missing', 'ram', true), ids);
});

test('stopwatch keeps monotonic elapsed time across hidden intervals, pause and reset', () => {
    let now = 0;
    const watch = new Stopwatch(() => now);
    watch.toggle(); now = 3661;
    assert.equal(watch.text, '01:01:01');
    watch.toggle(); now = 4000;
    assert.equal(watch.text, '01:01:01');
    watch.toggle(); now += 2;
    assert.equal(watch.text, '01:01:03');
    watch.reset();
    assert.equal(watch.text, '00:00:00');
    assert.equal(watch.running, false);
});

test('weather shares Shell settings, handles removal and throttles refreshes', async () => {
    const {readFileSync} = await import('node:fs');
    const vm = await import('node:vm');
    let now = 0, requests = 0, disconnected = false; const alarms = new Map(); const notices = []; let nextAlarm = 0;
    const client = {available: true, hasLocation: true, loading: false,
        connect: () => 12, disconnect(id) { disconnected = id === 12; }, update() { requests++; },
        info: {is_valid: () => true, get_temp: () => '72 °F', get_symbolic_icon_name: () => 'weather-clear-symbolic',
            get_location: () => ({get_name: () => 'Warsaw'})}};
    const source = readFileSync(new URL('../packages/infinity-terminal/root/usr/share/gnome-shell/extensions/ghostty@infinityos.org/monitor-widgets.js', import.meta.url), 'utf8')
        .replace(/^import .*;\n/gm, '').replaceAll('export ', '');
    const Widgets = vm.runInNewContext(`${source}\nMonitorWidgets`, {Stopwatch, Countdown, networkCounters, networkRate,
        Gio: {Cancellable: class { cancel() {} }},
        GLib: {get_language_names: () => ['en'], get_monotonic_time: () => now * 1000000,
            timeout_add(_priority, _ms, callback) { alarms.set(++nextAlarm, callback); return nextAlarm; },
            Source: {remove(id) { alarms.delete(id); }}},
        Main: {notify: (...args) => notices.push(args), panel: {statusArea: {dateMenu: {_weatherItem: {_weatherClient: client}}}}}});
    const widgets = new Widgets(() => {});
    assert.equal(widgets.read('widget:weather').text, '72 °F');
    assert.equal(widgets.read('widget:weather').detail, 'Warsaw');
    assert.equal(widgets.read('widget:weather').hasTemperature, true);
    assert.equal(widgets.read('widget:weather').scale, undefined);
    widgets._rate = {rx: 2097152, tx: 512};
    assert.equal(widgets.read('widget:network').text, '↓2.0 ↑<0.1');
    assert.equal(widgets.read('widget:network').detail, 'MiB/s');
    const throughput = widgets.read('widget:network').scale;
    assert.equal(throughput.mode, 'network');
    assert.ok(throughput.ratio > throughput.upload);
    assert.ok(Math.abs(throughput.ratio + throughput.upload - 1) < 1e-8);
    widgets._rate = {rx: 0, tx: 0};
    const idle = widgets.read('widget:network').scale;
    assert.equal(idle.ratio, 0);
    assert.equal(idle.upload, 0);
    widgets.refreshWeather(); widgets.refreshWeather();
    assert.equal(requests, 1);
    now = 600; widgets.refreshWeather(); assert.equal(requests, 2);
    client.hasLocation = false;
    assert.equal(widgets.read('widget:weather').hasTemperature, false);
    assert.match(widgets.read('widget:weather').detail, /Choose a location/);
    client.available = false;
    assert.match(widgets.read('widget:weather').detail, /not installed/);
    widgets.refreshWeather(); assert.equal(requests, 2);
    widgets.select(['widget:timer']); widgets.command('widget:timer', 'toggle');
    assert.equal(alarms.size, 1);
    widgets.command('widget:timer', 'extend', 1);
    assert.equal(alarms.size, 1, 'extending a running timer replaces its alarm');
    widgets.select([]);
    assert.equal(alarms.size, 0, 'removing the tile cancels its alarm');
    widgets.select(['widget:timer']); widgets.command('widget:timer', 'toggle');
    const onTimeout = alarms.get(nextAlarm);
    alarms.delete(nextAlarm);
    now += 300; onTimeout();
    assert.equal(notices.length, 1); assert.equal(widgets.timers['widget:timer'].running, false);
    assert.equal(widgets.read('widget:timer').detail, 'Finished');
    widgets._battery = {get_cached_property: name => ({deepUnpack: () => ({IsPresent: true, Percentage: 65,
        State: 2, TimeToEmpty: 5400, IconName: 'battery-good-symbolic'})[name]})};
    assert.equal(widgets.read('widget:battery').text, '65%');
    assert.equal(widgets.read('widget:battery').detail, '1h 30m');
    widgets._battery = {get_cached_property: name => name === 'IsPresent' ? {deepUnpack: () => true} : null};
    assert.equal(widgets.read('widget:battery').text, '—');
    widgets._battery = {get_cached_property: name => ({deepUnpack: () =>
        ({IsPresent: true, Percentage: 100, State: 4})[name]})};
    assert.equal(widgets.read('widget:battery').detail, 'Fully charged');
    widgets._battery = null;
    assert.equal(widgets.read('widget:battery').text, '—');
    widgets._battery = {get_cached_property: name => name === 'IsPresent' ? {deepUnpack: () => false} : null};
    assert.equal(widgets.read('widget:battery').text, 'No battery');
    widgets.destroy(); assert.equal(disconnected, true);
});

test('countdown pauses and Pomodoro advances through focus and long breaks', () => {
    let now = 0;
    const timer = new Countdown(() => now);
    timer.reset(1); timer.toggle(); now = 30; timer.toggle(); now = 300;
    assert.equal(timer.text, '0:30');
    timer.toggle(); now += 30;
    assert.equal(timer.finish(), 'done'); assert.equal(timer.running, false);
    assert.equal(timer.finish(), null);
    const pomodoro = new Countdown(() => now, true);
    pomodoro.toggle();
    for (let round = 1; round <= 4; round++) {
        now += 25 * 60; assert.equal(pomodoro.finish(), 'break');
        const duration = round === 4 ? 15 * 60 : 5 * 60;
        assert.equal(pomodoro.seconds, duration);
        now += duration; assert.equal(pomodoro.finish(), 'work');
    }
    pomodoro.reset(); assert.equal(pomodoro.running, false); assert.equal(pomodoro.text, '25:00');
});

test('network rates exclude loopback and handle counter resets', () => {
    const line = (name, rx, tx) => `${name}: ${rx} 0 0 0 0 0 0 0 ${tx} 0 0 0 0 0 0 0`;
    const totals = networkCounters([line('lo', 1000, 1000), line('eth0', 100, 200), line('wlan0', 10, 20)].join('\n'));
    assert.deepEqual(totals, new Map([['eth0', {rx: 100, tx: 200}], ['wlan0', {rx: 10, tx: 20}]]));
    const next = networkCounters([line('eth0', 130, 260), line('wlan0', 20, 40)].join('\n'));
    assert.deepEqual(networkRate(totals, next, 2), {rx: 20, tx: 40});
    assert.deepEqual(networkRate(totals, networkCounters(line('eth0', 0, 0)), 1), {rx: 0, tx: 0});
    assert.deepEqual(networkRate(null, totals, 1), {rx: 0, tx: 0});
});

test('network rates ignore existing counters on a newly connected interface', () => {
    const line = (name, rx, tx) => `${name}: ${rx} 0 0 0 0 0 0 0 ${tx} 0 0 0 0 0 0 0`;
    const previous = networkCounters([line('eth0', 100, 200), line('tun0', 5000, 6000)].join('\n'));
    const next = networkCounters([line('eth0', 120, 240), line('wlan0', 9000, 8000)].join('\n'));
    assert.deepEqual(networkRate(previous, next, 2), {rx: 10, tx: 20});
    const reset = networkCounters([line('eth0', 140, 280), line('wlan0', 1, 1)].join('\n'));
    assert.deepEqual(networkRate(next, reset, 2), {rx: 10, tx: 20});
});

test('reopening the strip samples immediately and ignores a stopped sensor process', async () => {
    const {readFileSync} = await import('node:fs');
    const vm = await import('node:vm');
    const source = readFileSync(new URL('../packages/infinity-terminal/root/usr/share/gnome-shell/extensions/ghostty@infinityos.org/hardware-monitor.js', import.meta.url), 'utf8')
        .replace(/^import .*;\n/gm, '').replace('export class', 'class');
    const processes = [];
    const timers = new Set();
    let nextId = 0;
    const prototype = vm.runInNewContext(`${source}\nHardwareMonitor.prototype`, {
        GLib: {get_language_names: () => ['en'],
            timeout_add_seconds() { timers.add(++nextId); return nextId; },
            Source: {remove(id) { timers.delete(id); }}},
        Gio: {SubprocessFlags: {STDOUT_PIPE: 1, STDERR_SILENCE: 2}, Subprocess: {
            new() {
                const process = {force_exit() { this.stopped = true; },
                    communicate_utf8_async(_input, _cancel, callback) { this.reply = data => callback(this, data); },
                    communicate_utf8_finish(data) { return [true, JSON.stringify(data)]; },
                    get_successful: () => true};
                processes.push(process);
                return process;
            },
        }},
    });
    const readings = [];
    const monitor = Object.assign(Object.create(prototype), {_alive: true, actor: {visible: true},
        _extension: {path: '/fixture'}, _cells: [{id: 'memory:used'}], _settings: {get_int: () => 2},
        _updateWidgets() {}, _update() { readings.push(this._metrics); }});
    monitor._restart();
    monitor.actor.visible = false;
    monitor._restart();
    assert.equal(processes[0].stopped, true);
    monitor.actor.visible = true;
    monitor._restart();
    assert.equal(processes.length, 2);
    const currentTimeout = monitor._timeout;
    processes[0].reply([{value: 5}]);
    assert.equal(monitor._process, processes[1]);
    assert.equal(timers.has(currentTimeout), true);
    assert.deepEqual(readings, []);
    processes[1].reply([{value: 10}]);
    assert.equal(readings[0][0].value, 10);
});

test('drag commits only after DND releases actors, ignores foreign sources', async () => {
    const {readFileSync} = await import('node:fs');
    const vm = await import('node:vm');
    const source = readFileSync(new URL('../packages/infinity-terminal/root/usr/share/gnome-shell/extensions/ghostty@infinityos.org/hardware-monitor.js', import.meta.url), 'utf8')
        .replace(/^import .*;\n/gm, '').replace('export class', 'class');
    let idle, saved, selected = ['a', 'b'];
    const prototype = vm.runInNewContext(`${source}\nHardwareMonitor.prototype`, {
        GLib: {get_language_names: () => ['en'], idle_add(_priority, callback) { idle = callback; return 1; }},
        dropMetric, dropPosition,
    });
    const monitor = Object.assign(Object.create(prototype), {_alive: true,
        actor: {visible: true, get_transformed_position: () => [180, 90]},
        _cells: selected.map((id, i) => ({id, shell: {visible: true, get_transformed_size: () => [100, 60],
            get_transformed_position: () => [180 + 108 * i, 90]}})),
        _settings: {get_strv: () => selected, set_strv(_key, value) { saved = value; }}});
    assert.equal(monitor._acceptDrop({monitor: {}}, 0), false);
    assert.equal(monitor._acceptDrop({monitor, id: 'b'}, 22), true);
    assert.equal(saved, undefined);
    selected = ['a', 'hidden', 'b', 'c'];
    idle();
    assert.deepEqual(saved, ['b', 'a', 'hidden', 'c']);
    monitor.actor.visible = false;
    assert.equal(monitor._acceptDrop({monitor, id: 'b'}, 22), false);
});

test('network resume discards stale in-flight samples and starts a fresh baseline', async () => {
    const {readFileSync} = await import('node:fs');
    const vm = await import('node:vm');
    let now = 0, callback, refreshes = 0, readable = true, requests = 0;
    const file = {load_contents_async(_cancel, cb) { requests++; callback = cb; },
        load_contents_finish: () => [readable, new TextEncoder().encode('eth0: 100 0 0 0 0 0 0 0 200 0 0 0 0 0 0 0')]};
    const source = readFileSync(new URL('../packages/infinity-terminal/root/usr/share/gnome-shell/extensions/ghostty@infinityos.org/monitor-widgets.js', import.meta.url), 'utf8')
        .replace(/^import .*;\n/gm, '').replaceAll('export ', '');
    const Widgets = vm.runInNewContext(`${source}\nMonitorWidgets`, {Stopwatch, Countdown, networkCounters, networkRate, TextDecoder,
        GLib: {get_language_names: () => ['en'], get_monotonic_time: () => now * 1000000},
        Gio: {Cancellable: class {}, File: {new_for_path: () => file}}, Main: {panel: {statusArea: {}}}});
    let selected = 'eth0';
    const widgets = new Widgets(() => refreshes++, {get_string: () => selected});
    widgets.select(['widget:network']); widgets.refreshNetwork();
    widgets.pauseNetwork(); now = 3600; callback(file, {});
    assert.equal(refreshes, 0); assert.equal(widgets._rate, null);
    widgets.refreshNetwork(); callback(file, {});
    assert.equal(widgets._rate.rx, 0); assert.equal(widgets._rate.tx, 0);
    now++; readable = false;
    widgets.refreshNetwork(); callback(file, {});
    assert.equal(widgets._rate, null);
    assert.equal(refreshes, 2);
    widgets.refreshNetwork();
    assert.equal(requests, 3, 'a failed read cannot trigger an immediate retry');
    readable = true;
    selected = 'wlan0';
    widgets.pauseNetwork();
    widgets.refreshNetwork(); callback(file, {});
    assert.equal(widgets._rate, null, 'an absent selected interface must not show aggregate traffic');
    assert.ok(widgets._networkCounters.has('eth0'), 'other interfaces remain selectable');
    selected = 'eth0';
    widgets.pauseNetwork();
    widgets.refreshNetwork(); callback(file, {});
    assert.equal(widgets._rate.rx, 0, 'switching interfaces starts a new baseline');
});

test('automatic temperature selection skips broken sensors and converts limits', () => {
    const broken = {id: 'gpu:a', label: 'GPU Temp A', value: null, unit: '°C'};
    const working = {id: 'gpu:b', label: 'GPU Temp B', value: 30, maximum: 100, unit: '°C'};
    assert.equal(resolveMetric('auto:gpu-temp', [broken, working]), working);
    assert.equal(resolveMetric('gpu:a', [broken, working]), broken);
    assert.equal(formatMetric(working, true), '86 / 212 °F');
});

test('laps store the last five splits and exclude time paused', () => {
    let now = 0;
    const watch = new Stopwatch(() => now);
    watch.lap();
    assert.equal(watch.count, 0);
    watch.toggle();
    now = 10; watch.lap(); watch.toggle();
    now = 80; watch.toggle();
    for (let i = 1; i <= 5; i++) { now += i; watch.lap(); }
    assert.equal(watch.laps.length, 5);
    assert.deepEqual(watch.laps[0], {number: 6, split: '00:00:05'});
    assert.deepEqual(watch.laps[4], {number: 2, split: '00:00:01'});
    watch.reset();
    assert.equal(watch.count, 0);
    assert.deepEqual(watch.laps, []);
});

test('extending a timer preserves its running state and its original preset', () => {
    let now = 0;
    const timer = new Countdown(() => now);
    timer.extend(1);
    assert.equal(timer.running, false);
    timer.toggle(); now = 120; timer.extend(5);
    assert.equal(timer.seconds, 540);
    assert.equal(timer.duration, 660);
    now = 360;
    assert.equal(timer.finish(), null);
    timer.reset();
    assert.equal(timer.text, '5:00');
});

test('Pomodoro skips preserve pause and completed rounds, including a custom focus duration', () => {
    let now = 0;
    const t = new Countdown(() => now, true);
    t.reset(45);
    t.skip();
    assert.equal(t.text, '5:00');
    assert.equal(t.running, false);
    t.skip(); t.toggle();
    for (let i = 1; i <= 4; i++) {
        assert.equal(t.text, '45:00');
        now += 45 * 60;
        t.finish();
        assert.equal(t.rounds, i);
        assert.equal(t.longBreak, i === 4);
        now += 13; t.restartPhase();
        assert.equal(t.running, true);
        assert.equal(t.text, i === 4 ? '15:00' : '5:00');
        t.skip();
    }
    t.skip();
    assert.equal(t.text, '5:00');
    assert.equal(t.rounds, 4);
});
