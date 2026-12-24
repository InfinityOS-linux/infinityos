import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';
import {metricTone, paintInstrumentScale, paintSectionDivider} from
    '../packages/infinity-terminal/root/usr/share/gnome-shell/extensions/ghostty@infinityos.org/widget-surface.mjs';
import {appendSample, formatMetric, resolveMetric} from
    '../packages/infinity-terminal/root/usr/share/gnome-shell/extensions/ghostty@infinityos.org/monitor-model.mjs';

function recordCairo() {
    const calls = [];
    const cr = new Proxy({}, {get: (_, name) => (...args) => calls.push([name, ...args])});
    return {cr, calls};
}

for (const light of [false, true]) {
    for (const scale of [1, 1.25, 2]) {
        test(`continuous strip meters: light=${light}, scale=${scale}`, () => {
            const render = (options, width = 104) => {
                const {cr, calls} = recordCairo();
                paintInstrumentScale(cr, width * scale, 8 * scale, {light, scale, ...options});
                for (const call of calls)
                    for (const value of call.slice(1)) assert(Number.isFinite(value));
                return calls;
            };
            assert.equal(render({}, 0).length, 0);
            const bar = render({ratio: 0.5, tone: 'amber'});
            assert.equal(bar.filter(c => c[0] === 'fill').length, 2);
            assert.equal(bar.filter(c => c[0] === 'stroke').length, 0);
            assert.deepEqual(render({ratio: 5}), render({ratio: 1}));
            assert.deepEqual(render({ratio: NaN}), render({ratio: 0}));
            const network = render({mode: 'network', ratio: 0.7, upload: 0.3});
            assert.equal(network.filter(c => c[0] === 'fill').length, 4);
            const idle = render({mode: 'network', ratio: 0, upload: 0});
            assert.equal(idle.filter(c => c[0] === 'fill').length, 2);
            const spark = render({mode: 'sparkline', history: [32, 48, null, 55, 62]});
            assert.equal(spark.filter(c => c[0] === 'fill').length, 3, 'two separated areas and a live dot');
            assert.equal(spark.filter(c => c[0] === 'arc').length, 1);
        });
    }
}

test('metricTone maps capacity and thermal thresholds to strip colors', () => {
    assert.equal(metricTone({value: null, unit: 'W'}), 'muted');
    assert.equal(metricTone({id: 'memory:used', value: 8, maximum: 32}), 'blue');
    assert.equal(metricTone({id: 'memory:used', value: 29, maximum: 32}), 'amber');
    assert.equal(metricTone({value: 8, maximum: 32, unit: 'GiB'}), 'accent');
    assert.equal(metricTone({value: 27, maximum: 32, unit: 'GiB'}), 'amber');
    assert.equal(metricTone({value: 30.5, maximum: 32, unit: 'GiB'}), 'red');
    assert.equal(metricTone({value: 62, unit: '°C'}), 'accent');
    assert.equal(metricTone({value: 78, unit: '°C'}), 'amber');
    assert.equal(metricTone({id: 'memory:used', value: 8, maximum: 32}), 'blue');
    assert.equal(metricTone({id: 'memory:used', value: 29, maximum: 32}), 'amber');
    assert.equal(metricTone({value: 89, unit: '°C'}), 'red');
});

test('section divider paints strictly along the bottom pixel row of the widget strip, never centered', () => {
    const empty = recordCairo();
    paintSectionDivider(empty.cr, 0, 82, {light: false});
    assert.equal(empty.calls.length, 0);

    for (const light of [false, true]) {
        for (const scale of [1, 1.25, 2]) {
            const {cr, calls} = recordCairo();
            const width = 1920 * scale;
            const height = 82 * scale;
            paintSectionDivider(cr, width, height, {light, scale});
            const rect = calls.find(call => call[0] === 'rectangle');
            const thickness = Math.max(1, Math.round(scale));
            assert.deepEqual(rect, ['rectangle', 0, height - thickness, width, thickness]);
            assert(rect[2] > height * 0.9, 'divider must sit below the widgets at the bottom edge of the strip');
        }
    }
});

test('one framed row over a darkened shelf, with a transparent light-mode tint', () => {
    const css = readFileSync(new URL(
        '../packages/infinity-terminal/root/usr/share/gnome-shell/extensions/ghostty@infinityos.org/stylesheet.css',
        import.meta.url), 'utf8');
    assert.match(css, /\.infinity-monitor-row\s*\{[^}]*spacing:\s*0;[^}]*border:\s*1px solid/);
    assert.match(css, /\.infinity-monitor-content\s*\{[^}]*background-color:\s*rgba\(3, 3, 8,/);
    assert.match(css, /\.infinity-monitor\.light \.infinity-monitor-content\s*\{[^}]*background-color:\s*transparent/);
    assert.match(css, /\.infinity-monitor-separator\s*\{[^}]*width:\s*1px/);
    assert.match(css, /\.infinity-monitor-cell\s*\{[^}]*background-color:\s*transparent/);
    assert.doesNotMatch(css, /\.infinity-monitor-divider\s*\{[^}]*height:/);
    for (const tone of ['blue', 'amber', 'green', 'red'])
        assert.ok(css.includes('.infinity-monitor.light .infinity-widget-icon.tone-' + tone));
});

test('strip keeps independent playback actions, theme switching and separators between visible sensors', () => {
    const source = readFileSync(new URL(
        '../packages/infinity-terminal/root/usr/share/gnome-shell/extensions/ghostty@infinityos.org/hardware-monitor.js',
        import.meta.url), 'utf8').replace(/^import .*;\n/gm, '').replace('export class', 'class');

    class Actor {
        constructor(properties = {}) {
            this.classes = new Set((properties.style_class ?? '').split(/\s+/).filter(Boolean));
            this.repaints = 0;
            this.visible = properties.visible ?? true;
            Object.assign(this, properties);
        }
        add_child(child) { child.parent = this; (this.children ??= []).push(child); }
        get_parent() { return this.parent; }
        set_child(child) { this.child = child; }
        connect() { return 1; }
        destroy() { this.destroyed = true; }
        add_style_class_name(name) { this.classes.add(name); }
        remove_style_class_name(name) { this.classes.delete(name); }
        set_style_class_name(names) {
            this.style_class = names;
            this.classes = new Set(names.split(/\s+/).filter(Boolean));
        }
        set_style(style) { this.style = style; }
        queue_repaint() { this.repaints++; }
    }

    const prototype = vm.runInNewContext(`${source}\nHardwareMonitor.prototype`, {
        GLib: {get_language_names: () => ['en']},
        global: {stage: {}}, Gio: {icon_new_for_string: path => path},
        DND: {makeDraggable: () => ({connect() {}})},
        Clutter: {
            BinLayout: class {},
            Orientation: {VERTICAL: 1},
            ActorAlign: {START: 0, FILL: 1, CENTER: 2, END: 3},
        },
        St: {
            Widget: Actor, BoxLayout: Actor, ScrollView: Actor, Button: Actor,
            Label: Actor, DrawingArea: Actor, Icon: Actor,
            PolicyType: {AUTOMATIC: 1, NEVER: 2, EXTERNAL: 3},
            ThemeContext: {get_for_stage: () => ({scale_factor: 1})},
        },
        metricTone, paintInstrumentScale, paintSectionDivider,
        resolveMetric, formatMetric, appendSample,
        widgetChoices: [{id: 'widget:stopwatch', label: 'Stopwatch', icon: 'preferences-system-time-symbolic'}],
    });

    let scheme = 'prefer-dark';
    const monitor = Object.create(prototype);
    monitor._extension = {path: '/fixture'};
    monitor.actor = new Actor({style_class: 'infinity-monitor'});
    monitor._menu = {actor: new Actor({style_class: 'infinity-monitor-menu'})};
    monitor._colorSettings = {get_string: () => scheme};
    monitor._metrics = [{id: 'memory:used', label: 'RAM', group: 'System', value: 12, maximum: 16, unit: 'GiB'}];
    monitor._history = new Map();
    monitor._widgets = {
        select() {},
        refreshNetwork() {},
        controls: () => [['toggle', 'Start', 'media-playback-start-symbolic'], ['lap', 'Lap', 'bookmark-new-symbolic', false]],
        read: () => ({id: 'widget:stopwatch', label: 'Stopwatch', icon: 'preferences-system-time-symbolic',
            text: '00:12:34', detail: 'Running', scale: {mode: 'bar', ratio: 0.57, tone: 'amber', active: true}}),
    };
    monitor._settings = {
        get_strv: () => ['memory:used', 'widget:stopwatch'],
        get_int: () => 2,
        get_boolean: key => key === 'monitor-graphs' || key === 'monitor-hide-unavailable',
    };

    monitor._rebuild();
    assert.equal(monitor._cells.length, 2);
    assert.equal(monitor.actor.children[0], monitor._scroll);
    assert.equal(monitor.actor.children[1], monitor._divider);
    assert.equal(monitor._divider.style_class, 'infinity-monitor-divider');
    assert.equal(monitor._divider.x_expand, true);
    assert.equal(monitor._divider.y_expand, true, 'full-size DrawingArea avoids Clutter.BinLayout vertical centering');
    assert.ok(monitor._cells[0].shell && monitor._cells[0].icon);
    assert.ok(monitor._cells[1].shell && monitor._cells[1].icon);
    const watch = monitor._cells[1];
    assert.equal(watch.buttons.length, 2);
    assert.equal(watch.buttons[0].child.icon_name, 'media-playback-start-symbolic');
    assert.equal(watch.buttons[1].reactive, false);
    assert.notEqual(watch.buttons[0].parent, watch.actor);
    assert.ok(watch.icon.classes.has('tone-amber'));
    assert.equal(watch.icon.gicon, '/fixture/icons/stopwatch-symbolic.svg');
    assert.equal(monitor._cells[0].separator.visible, false);
    assert.equal(watch.separator.visible, true);

    monitor._syncTheme();
    assert.equal(monitor._light, false);
    assert.equal(monitor.actor.classes.has('light'), false);

    scheme = 'prefer-light';
    monitor._syncTheme();
    assert.equal(monitor._light, true);
    assert.equal(monitor.actor.classes.has('light'), true);
    assert.equal(monitor._menu.actor.classes.has('light'), true);
    assert(monitor._divider.repaints >= 2, 'switching color-scheme repaints bottom section divider');
    assert(monitor._cells.every(cell => cell.graph.repaints >= 2),
        'switching system color-scheme repaints each meter');

    scheme = 'default';
    monitor._syncTheme();
    assert.equal(monitor._light, true);

    scheme = 'prefer-dark';
    monitor._syncTheme();
    assert.equal(monitor._light, false);
    assert.equal(monitor.actor.classes.has('light'), false);

    // Hiding unavailable sensors hides the outer segment and moves the leading edge.
    monitor._metrics = [];
    monitor._update(false);
    assert.equal(monitor._cells[0].actor.visible, false);
    assert.equal(monitor._cells[0].shell.visible, false);
    assert.equal(watch.separator.visible, false);
    monitor._metrics = [{id: 'disk:/', label: 'Disk Used · /', value: 395.4, maximum: 474.4, unit: 'GiB'}];
    const disk = monitor._cells[0];
    disk.id = 'disk:/';
    monitor._update(false);
    assert.equal(disk.value.text, '83%');
    assert.equal(disk.reading, '395.4 / 474.4 GiB');
    assert.ok(disk.actor.accessible_name.includes(disk.reading));
    assert.equal(watch.separator.visible, true);

    // UPower can supply a theme name without the symbolic suffix.
    const battery = monitor._createCell('widget:battery', 126, monitor._row);
    const read = monitor._widgets.read;
    monitor._widgets.read = id => id === battery.id
        ? {id, label: 'Battery', text: '80%', detail: 'Charging', icon: 'battery-good-charging'}
        : read(id);
    monitor._update(false);
    assert.equal(battery.icon.icon_name, 'battery-good-charging');
    assert.equal(battery.icon.gicon, undefined);
});
