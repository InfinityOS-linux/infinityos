import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';
import {WIDGET_RADIUS, metricTone, paintInstrumentScale, paintSectionDivider, paintWidgetCapsule} from
    '../packages/infinity-terminal/root/usr/share/gnome-shell/extensions/ghostty@infinityos.org/widget-surface.mjs';
import {appendSample, formatMetric, resolveMetric} from
    '../packages/infinity-terminal/root/usr/share/gnome-shell/extensions/ghostty@infinityos.org/monitor-model.mjs';

function recordCairo() {
    const calls = [];
    const cr = new Proxy({}, {get: (_, name) => (...args) => calls.push([name, ...args])});
    return {cr, calls};
}

for (const light of [false, true]) {
    for (const active of [false, true]) {
        for (const scale of [1, 1.25, 2]) {
            test(`dock-shaped widget capsule outline & surface: light=${light}, active=${active}, scale=${scale}`, () => {
                const {cr, calls} = recordCairo();
                paintWidgetCapsule(cr, 134 * scale, 60 * scale, {radius: WIDGET_RADIUS, light, active, scale});
                const strokes = calls.flatMap((call, i) => call[0] === 'stroke' ? [i] : []);
                assert.equal(strokes.length, 3, 'expected shadow, continuous perimeter outline, and isolated upper highlight');
                // Four rounded capsule corners per contour (shadow, surface clip, outline, top highlight).
                assert.equal(calls.filter(call => call[0] === 'arc').length, 16);
                const topClip = calls.filter(call => call[0] === 'rectangle').at(-1);
                assert(topClip[4] < 30 * scale, 'upper specular highlight must not touch lower corners');
                for (const call of calls)
                    for (const value of call.slice(1)) assert(Number.isFinite(value));
            });
        }
    }
}

test('capsule palette distinguishes dark mode and light mode surfaces and ignores empty sizes', () => {
    const empty = recordCairo();
    paintWidgetCapsule(empty.cr, 0, 0, {light: false});
    assert.equal(empty.calls.length, 0);

    const dark = recordCairo();
    const light = recordCairo();
    paintWidgetCapsule(dark.cr, 134, 60, {light: false});
    paintWidgetCapsule(light.cr, 134, 60, {light: true});
    const darkSurface = dark.calls[dark.calls.findIndex(call => call[0] === 'paint') - 1];
    const lightSurface = light.calls[light.calls.findIndex(call => call[0] === 'paint') - 1];
    assert(darkSurface[1] < 0.25, 'dark mode widget surface must be dark');
    assert(lightSurface[1] > 0.90, 'light mode widget surface must be light ceramic');
});

test('Braun instrument scales draw graduation ticks, bounded bars, needles, and gap-safe sparklines', () => {
    const empty = recordCairo();
    paintInstrumentScale(empty.cr, 0, 14, {mode: 'bar', ratio: 0.5});
    assert.equal(empty.calls.length, 0);

    for (const light of [false, true]) {
        const bar = recordCairo();
        paintInstrumentScale(bar.cr, 104, 13, {mode: 'bar', ratio: 0.5, tone: 'amber', light});
        // 11 graduation ticks + 1 needle stroke = 12 strokes; track + active fill = 2 fills.
        assert.equal(bar.calls.filter(call => call[0] === 'stroke').length, 12);
        assert.equal(bar.calls.filter(call => call[0] === 'fill').length, 2);

        const horizon = recordCairo();
        paintInstrumentScale(horizon.cr, 104, 13, {mode: 'ticks', tone: 'accent', light});
        assert.equal(horizon.calls.filter(call => call[0] === 'fill').length, 2);

        const spark = recordCairo();
        paintInstrumentScale(spark.cr, 104, 13, {mode: 'sparkline', history: [32, 48, null, 55, 62], tone: 'accent', light});
        assert(spark.calls.some(call => call[0] === 'lineTo'));
        assert(spark.calls.some(call => call[0] === 'arc'), 'sparkline ends with a live Braun indicator dot');
    }
});

test('metricTone maps capacity and thermal thresholds to Braun functional tones', () => {
    assert.equal(metricTone({value: null, unit: 'W'}), 'muted');
    assert.equal(metricTone({value: 8, maximum: 32, unit: 'GiB'}), 'accent');
    assert.equal(metricTone({value: 27, maximum: 32, unit: 'GiB'}), 'amber');
    assert.equal(metricTone({value: 30.5, maximum: 32, unit: 'GiB'}), 'red');
    assert.equal(metricTone({value: 62, unit: '°C'}), 'accent');
    assert.equal(metricTone({value: 78, unit: '°C'}), 'amber');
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

test('stylesheet defines dark mode, light mode, capsule radii, Braun pips, and transparent full-strip divider canvas', () => {
    const css = readFileSync(new URL(
        '../packages/infinity-terminal/root/usr/share/gnome-shell/extensions/ghostty@infinityos.org/stylesheet.css',
        import.meta.url), 'utf8');
    assert.match(css, /\.infinity-monitor-capsule\s*\{[^}]*border-radius:\s*24px/);
    assert.match(css, /\.infinity-monitor-cell\s*\{[^}]*border-radius:\s*24px/);
    assert.match(css, /\.infinity-monitor-divider\s*\{[^}]*background-color:\s*transparent/);
    assert.doesNotMatch(css, /\.infinity-monitor-divider\s*\{[^}]*height:\s*1px/);
    assert.match(css, /\.infinity-monitor\.light\s+\.infinity-monitor-divider\s*\{[^}]*background-color:\s*transparent/);
    assert.match(css, /\.infinity-monitor\.light\s+\.infinity-monitor-value\s*\{/);
    assert.match(css, /\.infinity-monitor\.light\s+\.infinity-monitor-label\s*\{/);
    assert.match(css, /\.infinity-monitor\.light\s+\.infinity-widget-icon\s*\{/);
    for (const tone of ['accent', 'amber', 'green', 'red']) {
        assert.match(css, new RegExp(`\\.infinity-monitor-pip\\.tone-${tone}\\s*\\{`));
        assert.match(css, new RegExp(`\\.infinity-monitor\\.light\\s+\\.infinity-monitor-pip\\.tone-${tone}\\s*\\{`));
    }
});

test('HardwareMonitor builds dock capsules, appends bottom-anchored divider DrawingArea, and syncs dark/light system theme', () => {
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
        global: {stage: {}},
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
        WIDGET_RADIUS, metricTone, paintInstrumentScale, paintSectionDivider, paintWidgetCapsule,
        resolveMetric, formatMetric, appendSample,
        widgetChoices: [{id: 'widget:stopwatch', label: 'Stopwatch', icon: 'preferences-system-time-symbolic'}],
    });

    let scheme = 'prefer-dark';
    const monitor = Object.create(prototype);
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
    assert.ok(monitor._cells[0].shell && monitor._cells[0].canvas);
    assert.ok(monitor._cells[1].shell && monitor._cells[1].canvas);
    const watch = monitor._cells[1];
    assert.equal(watch.buttons.length, 2);
    assert.equal(watch.buttons[0].child.icon_name, 'media-playback-start-symbolic');
    assert.equal(watch.buttons[1].reactive, false);
    assert.notEqual(watch.buttons[0].parent, watch.actor);
    assert.ok(monitor._cells[1].pip.classes.has('tone-amber'));

    monitor._syncTheme();
    assert.equal(monitor._light, false);
    assert.equal(monitor.actor.classes.has('light'), false);

    scheme = 'prefer-light';
    monitor._syncTheme();
    assert.equal(monitor._light, true);
    assert.equal(monitor.actor.classes.has('light'), true);
    assert.equal(monitor._menu.actor.classes.has('light'), true);
    assert(monitor._divider.repaints >= 2, 'switching color-scheme repaints bottom section divider');
    assert(monitor._cells.every(cell => cell.canvas.repaints >= 2 && cell.graph.repaints >= 2),
        'switching system color-scheme repaints both capsule outline and Braun instrument scale');

    scheme = 'default';
    monitor._syncTheme();
    assert.equal(monitor._light, true);

    scheme = 'prefer-dark';
    monitor._syncTheme();
    assert.equal(monitor._light, false);
    assert.equal(monitor.actor.classes.has('light'), false);

    // Hiding unavailable sensors hides the outer capsule shell too.
    monitor._metrics = [];
    monitor._update(false);
    assert.equal(monitor._cells[0].actor.visible, false);
    assert.equal(monitor._cells[0].shell.visible, false);
});
