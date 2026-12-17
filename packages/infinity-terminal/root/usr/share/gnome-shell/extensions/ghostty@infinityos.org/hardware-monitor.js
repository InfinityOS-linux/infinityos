import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Shell from 'gi://Shell';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as DND from 'resource:///org/gnome/shell/ui/dnd.js';
import {addAppAction, MonitorWidgets, widgetChoices} from './monitor-widgets.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import {appendSample, defaultMetrics, formatMetric, dropPosition, resolveMetric, toggleMetric, dropMetric} from './monitor-model.mjs';
import {WIDGET_RADIUS, metricTone, paintInstrumentScale, paintSectionDivider, paintWidgetCapsule} from './widget-surface.mjs';

const pl = GLib.get_language_names()[0].startsWith('pl');
const tr = (en, polish) => pl ? polish : en;

export class HardwareMonitor {
    constructor(extension, changed, mappedChanged = () => {}) {
        this._extension = extension;
        this._settings = extension.getSettings();
        this._mappedChanged = mappedChanged;
        this._metrics = [];
        this._history = new Map();
        this._cells = [];
        this._alive = true;
        this._widgets = new MonitorWidgets(() => { if (this._alive) this._updateWidgets(); }, this._settings);
        this.actor = new St.Widget({layout_manager: new Clutter.BinLayout(), reactive: true, visible: false,
            style_class: 'infinity-monitor', accessible_name: tr('Hardware monitors', 'Wskaźniki sprzętowe')});
        // Shell uses PickMode.ALL during DND, including our full-size decorative divider.
        // Resolve drops once on the parent, including gaps and the buttons inside tiles.
        this.actor._delegate = {
            handleDragOver: source => source?.monitor === this ? DND.DragMotionResult.MOVE_DROP : DND.DragMotionResult.CONTINUE,
            acceptDrop: (source, _clone, x) => this._acceptDrop(source, x),
        };
        this._colorSettings = new Gio.Settings({schema_id: 'org.gnome.desktop.interface'});
        this._colorId = this._colorSettings.connect('changed::color-scheme', () => this._syncTheme());
        this._syncTheme();
        Main.layoutManager.addChrome(this.actor);
        Main.uiGroup.set_child_below_sibling(this.actor, Main.layoutManager.screenShieldGroup);
        this._menuAnchor = new St.Widget({width: 1, height: 1, opacity: 0, reactive: false});
        Main.layoutManager.addChrome(this._menuAnchor);
        this._menu = new PopupMenu.PopupMenu(this._menuAnchor, 0, St.Side.TOP);
        Main.uiGroup.add_child(this._menu.actor);
        this._menu.actor.hide();
        this._menu.actor.add_style_class_name('infinity-monitor-menu');
        if (this._light) this._menu.actor.add_style_class_name('light');
        this._menu.actor.set_style(this._menuStyle());
        this._manager = new PopupMenu.PopupMenuManager(this.actor);
        this._manager.addMenu(this._menu);
        this._settingsId = this._settings.connect('changed', (_settings, key) => {
            if (!key.startsWith('monitor-')) return;
            if (key === 'monitor-enabled') {
                changed();
                return;
            }
            if (key === 'monitor-metrics' && this._reorder()) return;
            if (key === 'monitor-interface') this._widgets.pauseNetwork();
            if (key === 'monitor-interval' || key === 'monitor-history' || key === 'monitor-metrics')
                this._history.clear();
            if (key === 'monitor-metrics') this._rebuild();
            else this._update(false);
            if (key === 'monitor-metrics' || key === 'monitor-interval') this._restart();
        });
        const contextClick = new Clutter.ClickGesture({recognize_on_press: true});
        contextClick.connect('may-recognize', gesture => gesture.get_point_event(0).get_button() === 3);
        contextClick.connect('recognize', gesture => {
            const source = global.stage.get_event_actor(gesture.get_point_event(0));
            const index = this._cells.findIndex(cell =>
                cell.shell === source || cell.shell.contains(source));
            this._openMenu(index, gesture.get_point_event(0).get_coords());
        });
        this.actor.add_action_full('hardware-context-menu', Clutter.EventPhase.CAPTURE, contextClick);
        this._rebuild();
    }

    _syncTheme() {
        this._light = this._colorSettings.get_string('color-scheme') !== 'prefer-dark';
        if (this._light)
            this.actor.add_style_class_name('light');
        else this.actor.remove_style_class_name('light');
        if (this._menu) {
            this._menu.actor.set_style(this._menuStyle());
            if (this._light) this._menu.actor.add_style_class_name('light');
            else this._menu.actor.remove_style_class_name('light');
        }
        this._divider?.queue_repaint();
        this._cells.forEach(cell => {
            cell.canvas?.queue_repaint();
            cell.graph?.queue_repaint();
        });
    }

    get height() { return this._settings.get_boolean('monitor-enabled')
        ? 82 * St.ThemeContext.get_for_stage(global.stage).scale_factor : 0; }
    get menuOpen() { return this._menu.isOpen || this._dragging; }
    contains(actor) { return actor && (this.actor.contains(actor) || this._menu.actor.contains(actor)); }

    sync(rect, visible, windowActor = null, closing = false) {
        if (closing || !visible) this._clearDrag();
        if (closing && !this._closing) this._menu.close({animate: false});
        this._closing = closing;
        if (this._windowActor !== windowActor) {
            this._unfollow();
            this._windowActor = windowActor;
            if (windowActor) {
                this._translationId = windowActor.connect('notify::translation-y', () => {
                    this.actor.translation_y = windowActor.translation_y;
                });
                // Show Desktop may unmap the actor without changing Window.minimized.
                this._mappedId = windowActor.connect('notify::mapped', this._mappedChanged);
                this._destroyActorId = windowActor.connect('destroy', () => {
                    this._unfollow();
                    this.hide();
                });
            }
        }
        this.actor.translation_y = windowActor?.translation_y ?? 0;
        const show = !!visible && this.height > 0;
        if (show) {
            this.actor.set_position(rect.x, rect.y - this.height);
            this.actor.set_size(rect.width, this.height);
        }
        if (show === this.actor.visible) return;
        this.actor.visible = show;
        if (!show) {
            this._menu.close({animate: false});
            this._history.clear();
        }
        this._restart();
    }

    hide() { this.sync(null, false); }

    _unfollow() {
        if (this._windowActor) {
            this._windowActor.disconnect(this._translationId);
            this._windowActor.disconnect(this._mappedId);
            this._windowActor.disconnect(this._destroyActorId);
        }
        this._windowActor = null;
    }

    _restart() {
        if (this._timer) GLib.Source.remove(this._timer);
        this._timer = 0;
        if (this._widgetTimer) GLib.Source.remove(this._widgetTimer);
        this._widgetTimer = 0;
        if (!this.actor.visible) {
            this._widgets?.pauseNetwork();
            this._stopSampling();
            return;
        }
        this._updateWidgets();
        if (this._cells.some(cell => cell.id.startsWith('widget:'))) {
            const ticking = this._cells.some(cell => ['widget:stopwatch', 'widget:timer', 'widget:pomodoro', 'widget:clock', 'widget:network'].includes(cell.id));
            this._widgetTimer = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, ticking ? 1 : 60, () => {
                this._updateWidgets();
                return GLib.SOURCE_CONTINUE;
            });
        }
        this._sample();
        if (!this._cells.some(cell => !cell.id.startsWith('widget:'))) return;
        this._timer = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT,
            this._settings.get_int('monitor-interval'), () => {
                this._sample();
                return GLib.SOURCE_CONTINUE;
            });
    }

    _sample() {
        if (this._process || !this._alive || !this.actor.visible) return;
        try {
            const process = Gio.Subprocess.new(['python3', `${this._extension.path}/hardware-snapshot.py`],
                Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE);
            this._process = process;
            const timeout = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 4, () => {
                this._timeout = 0;
                process.force_exit();
                return GLib.SOURCE_REMOVE;
            });
            this._timeout = timeout;
            process.communicate_utf8_async(null, null, (proc, result) => {
                const current = this._process === process;
                if (current) {
                    if (this._timeout) GLib.Source.remove(this._timeout);
                    this._timeout = 0;
                    this._process = null;
                }
                let metrics = [];
                try {
                    const [, output] = proc.communicate_utf8_finish(result);
                    if (current && proc.get_successful()) metrics = JSON.parse(output);
                } catch (_error) { /* Unavailable sensors remain N/A. */ }
                if (!current || !this._alive || !this.actor.visible) return;
                this._metrics = Array.isArray(metrics) ? metrics : [];
                this._update();
            });
        } catch (_error) {
            this._metrics = [];
            this._update();
        }
    }

    _stopSampling() {
        if (this._timeout) GLib.Source.remove(this._timeout);
        this._timeout = 0;
        const process = this._process;
        this._process = null;
        process?.force_exit();
    }

    _createCapsule(width, row, timed = false) {
        const shell = St.Widget && Clutter.BinLayout
            ? new St.Widget({layout_manager: new Clutter.BinLayout(), style_class: 'infinity-monitor-capsule', x_expand: false, y_expand: true})
            : new St.BoxLayout({style_class: 'infinity-monitor-capsule', x_expand: false, y_expand: true});
        const canvas = new St.DrawingArea({style_class: 'infinity-monitor-capsule-canvas', x_expand: true, y_expand: true, reactive: false});
        const actor = new St.Button({style_class: 'infinity-monitor-cell', width, x_expand: false, y_expand: true, can_focus: true, track_hover: true});
        canvas.connect('repaint', () => this._paintCapsule(canvas, actor));
        actor.connect('notify::hover', () => canvas.queue_repaint());
        actor.connect('style-changed', () => canvas.queue_repaint());
        actor.connect('notify::visible', () => { shell.visible = actor.visible; });
        shell.add_child(canvas);
        if (timed) {
            // Sibling buttons keep playback clicks out of the draggable main button.
            const content = new St.BoxLayout({y_expand: true});
            actor.add_style_class_name('timed');
            content.add_child(actor);
            shell.add_child(content);
        } else {
            shell.add_child(actor);
        }
        row.add_child(shell);
        return {shell, canvas, actor};
    }

    _paintCapsule(canvas, actor) {
        const cr = canvas.get_context();
        try {
            const [width, height] = canvas.get_surface_size();
            const scale = St.ThemeContext.get_for_stage(global.stage).scale_factor;
            const active = Boolean(actor.hover || actor.has_style_pseudo_class?.('focus') || actor.has_style_pseudo_class?.('active'));
            paintWidgetCapsule(cr, width, height, {radius: WIDGET_RADIUS, light: Boolean(this._light), active, scale});
        } finally { cr.$dispose(); }
    }

    _setPipTone(pip, tone) {
        if (!pip) return;
        const next = `infinity-monitor-pip tone-${tone || 'muted'}`;
        if (typeof pip.set_style_class_name === 'function') pip.set_style_class_name(next);
        else pip.style_class = next;
    }

    _paintDivider(divider) {
        const cr = divider.get_context();
        try {
            const [width, height] = divider.get_surface_size();
            const scale = St.ThemeContext.get_for_stage(global.stage).scale_factor;
            paintSectionDivider(cr, width, height, {light: Boolean(this._light), scale});
        } finally { cr.$dispose(); }
    }

    _reorder() {
        const ids = this._settings.get_strv('monitor-metrics');
        const byId = new Map(this._cells.map(cell => [cell.id, cell]));
        if (ids.length !== byId.size || new Set(ids).size !== ids.length || !ids.every(id => byId.has(id)))
            return false;
        // Keep the scroll offset, current readings and active timers when only the order changed.
        this._cells = ids.map(id => byId.get(id));
        this._cells.forEach((cell, index) => this._row.set_child_at_index(cell.shell, index));
        this._update(false);
        return true;
    }

    _rebuild() {
        this._clearDrag();
        this._menuCell = null;
        this._refreshDetails = null;
        this._widgets?.select(this._settings.get_strv('monitor-metrics'));
        this._scroll?.destroy();
        this._divider?.destroy();
        this._cells = [];
        const scale = St.ThemeContext.get_for_stage(global.stage).scale_factor;
        const widths = {'widget:stopwatch': 168, 'widget:pomodoro': 168, 'widget:timer': 152,
            'widget:network': 166, 'widget:battery': 134, 'widget:clock': 136};
        const scroll = new St.ScrollView({style_class: 'infinity-monitor-content', x_expand: true, y_expand: true,
            hscrollbar_policy: St.PolicyType.EXTERNAL, vscrollbar_policy: St.PolicyType.NEVER});
        const row = new St.BoxLayout({style_class: 'infinity-monitor-row', x_expand: false, x_align: Clutter.ActorAlign.CENTER});
        this._row = row;
        scroll.set_child(row);
        scroll.connect('scroll-event', (_scroll, event) => {
            const adjustment = scroll.hadjustment;
            if (adjustment.upper <= adjustment.page_size) return Clutter.EVENT_PROPAGATE;
            const direction = event.get_scroll_direction();
            if (direction === Clutter.ScrollDirection.UP || direction === Clutter.ScrollDirection.DOWN) {
                adjustment.value += (direction === Clutter.ScrollDirection.UP ? -1 : 1) * 90 * scale;
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });
        this._scroll = scroll;
        this.actor.add_child(scroll);
        for (const id of new Set(this._settings.get_strv('monitor-metrics'))) {
            if (id.startsWith('widget:')) {
                if (!widgetChoices.some(choice => choice.id === id)) continue;
                this._addWidget(id, (widths[id] ?? 144) * scale, row);
                continue;
            }
            const {shell, canvas, actor} = this._createCapsule(144 * scale, row);
            const box = new St.BoxLayout({style_class: 'infinity-monitor-body', orientation: Clutter.Orientation.VERTICAL,
                y_align: Clutter.ActorAlign.CENTER, x_expand: true, x_align: Clutter.ActorAlign.FILL});
            const header = new St.BoxLayout({style_class: 'infinity-monitor-header', x_expand: true, y_align: Clutter.ActorAlign.CENTER});
            const value = new St.Label({style_class: 'infinity-monitor-value', text: 'N/A', x_expand: true, y_align: Clutter.ActorAlign.CENTER});
            const pip = new St.BoxLayout({style_class: 'infinity-monitor-pip tone-muted', x_expand: false, y_expand: false, y_align: Clutter.ActorAlign.CENTER});
            header.add_child(value); header.add_child(pip);
            const graph = new St.DrawingArea({style_class: 'infinity-monitor-graph', x_expand: true, y_expand: false});
            const label = new St.Label({style_class: 'infinity-monitor-label', y_expand: false});
            box.add_child(header); box.add_child(graph); box.add_child(label);
            actor.set_child(box);
            const cell = {id, shell, canvas, actor, value, pip, graph, label};
            graph.connect('repaint', () => this._paint(cell));
            actor.connect('clicked', () => this._openTile(cell));
            this._cells.push(cell);
            this._enableDrag(cell);
        }
        {
            const button = new St.Button({style_class: 'infinity-monitor-empty',
                label: tr('Add widgets…', 'Dodaj widgety…'), y_align: Clutter.ActorAlign.CENTER, can_focus: true});
            button.connect('clicked', () => this._openMenu(-1));
            row.add_child(button);
            this._emptyButton = button;
        }
        const divider = new St.DrawingArea({style_class: 'infinity-monitor-divider',
            x_expand: true, y_expand: true, reactive: false});
        divider.connect('repaint', () => this._paintDivider(divider));
        this._divider = divider;
        this.actor.add_child(divider);
        this._update(false);
    }

    _update(record = true) {
        const recorded = new Set();
        const displayed = new Set();
        for (const cell of this._cells) {
            if (cell.id.startsWith('widget:')) continue;
            const metric = resolveMetric(cell.id, this._metrics, this._settings.get_int('monitor-cpu-tdp'));
            // Auto sources must never join histories from different devices.
            const key = metric.id;
            if (record && !recorded.has(key)) this._history.set(key, appendSample(this._history.get(key) ?? [], metric.value,
                Math.ceil(this._settings.get_int('monitor-history') / this._settings.get_int('monitor-interval'))));
            recorded.add(key);
            cell.metric = metric;
            const visible = !displayed.has(key) && (!this._settings.get_boolean('monitor-hide-unavailable') || Number.isFinite(metric.value));
            cell.actor.visible = visible;
            if (cell.shell) cell.shell.visible = visible;
            displayed.add(key);
            cell.value.text = formatMetric(metric, this._settings.get_boolean('monitor-fahrenheit'));
            cell.label.text = metric.label.toUpperCase();
            cell.actor.accessible_name = `${metric.group ?? ''} ${metric.label}: ${cell.value.text}`;
            this._setPipTone(cell.pip, typeof metricTone === 'function'
                ? metricTone(metric) : (Number.isFinite(metric.value) ? 'accent' : 'muted'));
            cell.graph.visible = this._settings.get_boolean('monitor-graphs');
            cell.graph.queue_repaint();
        }
        this._updateWidgets();
        this._emptyButton.visible = !this._cells.some(cell => cell.actor.visible);
    }

    _paint(cell) {
        const cr = cell.graph.get_context();
        try {
            if (!(this._settings?.get_boolean?.('monitor-graphs') ?? true)) return;
            const [width, height] = cell.graph.get_surface_size();
            const scale = St.ThemeContext.get_for_stage(global.stage).scale_factor;
            if (cell.id.startsWith('widget:')) {
                if (cell.scale)
                    paintInstrumentScale(cr, width, height, {...cell.scale, light: Boolean(this._light), scale});
                return;
            }
            const metric = cell.metric;
            const tone = typeof metricTone === 'function' ? metricTone(metric) : 'accent';
            if (metric?.maximum > 0 && Number.isFinite(metric.value)) {
                paintInstrumentScale(cr, width, height, {
                    mode: 'bar', ratio: metric.value / metric.maximum, tone,
                    light: Boolean(this._light), scale,
                });
                return;
            }
            paintInstrumentScale(cr, width, height, {
                mode: 'sparkline', history: this._history.get(metric?.id) ?? [], tone,
                light: Boolean(this._light), scale,
            });
        } finally { cr.$dispose(); }
    }

    _anchor(cell) {
        const [x, y] = cell.shell.get_transformed_position();
        const [width, height] = cell.shell.get_transformed_size();
        return [x + width / 2, y + height];
    }

    _prepareMenu([x, y]) {
        this._menu.close({animate: false});
        this._menuAnchor.set_position(Math.round(x), Math.round(y));
        this._menu.removeAll();
        this._menuCell = null;
        this._refreshDetails = null;
    }

    _showMenu() {
        this._menu.open();
        // PopupMenu.open() raises its actor even when it was already below the shield.
        Main.uiGroup.set_child_below_sibling(this._menu.actor, Main.layoutManager.screenShieldGroup);
    }

    _sources(title, select) {
        const ids = this._settings.get_strv('monitor-metrics');
        const fahrenheit = this._settings.get_boolean('monitor-fahrenheit');
        const parent = new PopupMenu.PopupSubMenuMenuItem(title);
        this._menu.addMenuItem(parent);
        const groups = new Set();
        const selectedMetrics = ids.filter(id => !id.startsWith('widget:')).map(id => resolveMetric(id, this._metrics));
        const tdp = resolveMetric('cpu:tdp', [], this._settings.get_int('monitor-cpu-tdp'));
        const available = new Map([...this._metrics, ...selectedMetrics, tdp].map(metric => [metric.id, metric]));
        for (const metric of available.values()) {
            if (!groups.has(metric.group)) {
                parent.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem(metric.group));
                groups.add(metric.group);
            }
            const selected = this._cells.filter(cell => cell.metric?.id === metric.id);
            const displayed = selected.some(cell => cell.actor.visible);
            const hidden = selected.length && !displayed ? tr(' · hidden', ' · ukryty') : '';
            const item = parent.menu.addAction(`${metric.label} (${formatMetric(metric, fahrenheit)})${hidden}`, () => select(metric.id));
            item.setOrnament(displayed ? PopupMenu.Ornament.CHECK
                : selected.length ? PopupMenu.Ornament.DOT : PopupMenu.Ornament.NONE);
        }
    }

    _openTile(cell) {
        if (this._closing || this._dragging) return;
        this._prepareMenu(this._anchor(cell));
        const metric = cell.metric;
        this._menuCell = cell;
        this._heading = new PopupMenu.PopupMenuItem(`${metric.label}  ·  ${cell.value.text}`, {reactive: false, can_focus: false});
        this._heading.add_style_class_name('infinity-widget-heading');
        this._menu.addMenuItem(this._heading);
        if (cell.id.startsWith('widget:')) {
            this._refreshDetails = this._widgets.populateMenu(this._menu, cell.id);
            this._refreshDetails?.(metric);
            if (cell.id === 'widget:clock')
                this._menu.addAction(tr('Custom time zone…', 'Własna strefa czasowa…'), () => this._extension.openPreferences());
        } else {
            if (metric.group)
                this._menu.addMenuItem(new PopupMenu.PopupMenuItem(metric.group, {reactive: false, can_focus: false}));
            this._sources(tr('Change sensor / device', 'Zmień czujnik / urządzenie'), id => {
                const ids = this._settings.get_strv('monitor-metrics');
                const index = ids.indexOf(cell.id);
                if (index < 0) return;
                // Choosing an existing source swaps the two positions, including automatic aliases.
                const other = ids.findIndex(candidate => resolveMetric(candidate, this._metrics).id === id);
                if (other === index) return;
                if (other >= 0) [ids[index], ids[other]] = [ids[other], ids[index]];
                else ids[index] = id;
                this._settings.set_strv('monitor-metrics', ids);
            });
            if (cell.id === 'cpu:tdp')
                this._menu.addAction(tr('Set CPU TDP…', 'Ustaw TDP CPU…'), () => this._extension.openPreferences());
            addAppAction(this._menu, tr('Open System Monitor', 'Otwórz Monitor systemu'), 'org.gnome.SystemMonitor.desktop');
        }
        this._showMenu();
    }

    _openMenu(index, coordinates = null) {
        if (this._closing || this._dragging) return;
        const cell = this._cells[index];
        this._prepareMenu(coordinates ?? (cell ? this._anchor(cell) : global.get_pointer()));
        const ids = this._settings.get_strv('monitor-metrics');
        const save = next => this._settings.set_strv('monitor-metrics', next);
        const widgets = new PopupMenu.PopupSubMenuMenuItem(tr('Add widget', 'Dodaj widget'));
        this._menu.addMenuItem(widgets);
        for (const choice of widgetChoices) {
            const item = new PopupMenu.PopupImageMenuItem(choice.label, choice.icon);
            item.setOrnament(ids.includes(choice.id) ? PopupMenu.Ornament.CHECK : PopupMenu.Ornament.NONE);
            item.connect('activate', () => save(toggleMetric(ids, choice.id, this._metrics)));
            widgets.menu.addMenuItem(item);
        }
        this._sources(tr('Add monitor', 'Dodaj wskaźnik'), id => save(toggleMetric(ids, id, this._metrics)));
        const visible = this._cells.filter(c => c.actor.visible);
        if (cell && visible.length > 1) {
            const move = new PopupMenu.PopupSubMenuMenuItem(tr('Move', 'Przenieś'));
            this._menu.addMenuItem(move);
            const i = visible.indexOf(cell);
            for (const [label, target, after] of [
                [tr('Move left', 'Przesuń w lewo'), visible[i - 1], false],
                [tr('Move right', 'Przesuń w prawo'), visible[i + 1], true],
            ]) {
                if (target) move.menu.addAction(label, () => save(dropMetric(ids, cell.id, target.id, after)));
            }
        }
        const settings = new PopupMenu.PopupSubMenuMenuItem(tr('Settings', 'Ustawienia'));
        this._menu.addMenuItem(settings);
        for (const [label, key] of [[tr('Hide unavailable sensors', 'Ukryj niedostępne czujniki'), 'monitor-hide-unavailable'],
            [tr('Show graphs', 'Pokaż wykresy'), 'monitor-graphs'], ['Fahrenheit (°F)', 'monitor-fahrenheit']]) {
            const item = new PopupMenu.PopupSwitchMenuItem(label, this._settings.get_boolean(key));
            item.connect('toggled', (_item, state) => this._settings.set_boolean(key, state));
            settings.menu.addMenuItem(item);
        }
        settings.menu.addAction(tr('Widget preferences…', 'Preferencje widgetów…'), () => this._extension.openPreferences());
        settings.menu.addAction(tr('Restore default layout', 'Przywróć domyślny układ'), () => save(defaultMetrics));
        if (cell) {
            this._menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
            this._menu.addAction(tr('Remove', 'Usuń') + ' · ' + cell.metric.label, () => save(ids.filter(id => id !== cell.id)));
        }
        this._showMenu();
    }

    _menuStyle() {
        return `max-height: 650px; background-color: transparent; border: none; box-shadow: none; color: ${this._light ? '#211b2b' : '#f4f0fa'};`;
    }

    _addWidget(id, width, row) {
        const timed = ['widget:stopwatch', 'widget:timer', 'widget:pomodoro'].includes(id);
        const scale = St.ThemeContext.get_for_stage(global.stage).scale_factor;
        const {shell, canvas, actor} = this._createCapsule(timed ? width - 63 * scale : width, row, timed);
        const box = new St.BoxLayout({style_class: 'infinity-monitor-body', orientation: Clutter.Orientation.VERTICAL,
            y_align: Clutter.ActorAlign.CENTER, x_expand: true, x_align: Clutter.ActorAlign.FILL});
        const top = new St.BoxLayout({style_class: 'infinity-widget-top', x_expand: true, y_align: Clutter.ActorAlign.CENTER});
        const icon = new St.Icon({style_class: 'infinity-widget-icon', y_align: Clutter.ActorAlign.CENTER});
        const value = new St.Label({style_class: 'infinity-monitor-value', x_expand: true, y_align: Clutter.ActorAlign.CENTER});
        const pip = new St.BoxLayout({style_class: 'infinity-monitor-pip tone-muted', x_expand: false, y_expand: false, y_align: Clutter.ActorAlign.CENTER});
        const graph = new St.DrawingArea({style_class: 'infinity-monitor-graph', x_expand: true, y_expand: false});
        const label = new St.Label({style_class: 'infinity-monitor-label', y_expand: false});
        if (id === 'widget:weather') actor.add_style_class_name('weather');
        // Reserve room for AM/PM alongside seconds in 12-hour mode.
        if (id === 'widget:weather' || id === 'widget:clock') pip.visible = false;
        top.add_child(icon); top.add_child(value); top.add_child(pip);
        box.add_child(top); box.add_child(graph); box.add_child(label);
        actor.set_child(box);
        const cell = {id, shell, canvas, actor, value, pip, graph, label, icon};
        if (timed) {
            pip.visible = false;
            const controls = new St.BoxLayout({style_class: 'infinity-widget-controls', y_align: Clutter.ActorAlign.CENTER});
            actor.get_parent().add_child(controls);
            cell.buttons = this._widgets.controls(id).map(([command], index) => {
                const button = new St.Button({can_focus: true, track_hover: true, child: new St.Icon(),
                    style_class: 'infinity-widget-button' + (index === 0 ? ' primary' : '')});
                button.connect('clicked', () => this._widgets.command(id, command));
                controls.add_child(button);
                return button;
            });
        }
        graph.connect('repaint', () => this._paint(cell));
        this._cells.push(cell);
        actor.connect('clicked', () => this._openTile(cell));
        this._enableDrag(cell);
    }

    _updateWidgets() {
        if (!this._widgets) return;
        if (this.actor.visible) this._widgets.refreshNetwork();
        const showGraphs = this._settings?.get_boolean?.('monitor-graphs') ?? true;
        for (const cell of this._cells) {
            if (!cell.id.startsWith('widget:')) continue;
            const widget = this._widgets.read(cell.id);
            cell.metric = {...widget, group: tr('Widgets', 'Widgety')};
            cell.scale = widget.scale;
            cell.value.text = widget.text;
            if (cell.buttons) {
                cell.label.text = widget.detail;
                this._widgets.controls(cell.id).forEach(([, label, icon, enabled = true], index) => {
                    const button = cell.buttons[index];
                    if (button.child.icon_name !== icon) button.child.icon_name = icon;
                    button.accessible_name = `${widget.label} · ${label}`;
                    button.reactive = button.can_focus = enabled;
                    button.opacity = enabled ? 255 : 95;
                });
            } else if (cell.id === 'widget:network') {
                const name = this._settings.get_string('monitor-interface');
                cell.label.text = `${name || widget.label} · ${widget.detail}`;
            } else {
                cell.label.text = widget.caption ?? widget.detail;
            }
            if (cell.id === 'widget:weather') {
                if (widget.hasTemperature) cell.value.add_style_class_name('temperature');
                else cell.value.remove_style_class_name('temperature');
            }
            cell.icon.icon_name = widget.icon;
            cell.actor.accessible_name = `${widget.label}: ${widget.text}. ${widget.detail}`;
            this._setPipTone(cell.pip, cell.scale?.tone ?? widget.tone);
            if (cell.graph) {
                cell.graph.visible = Boolean(showGraphs && cell.scale);
                if (cell.graph.visible) cell.graph.queue_repaint();
            }
            if (cell.id === 'widget:weather' && this.actor.visible) this._widgets.refreshWeather();
        }
        if (this._menuCell && this._menu.isOpen) {
            this._heading.label.text = `${this._menuCell.metric.label}  ·  ${this._menuCell.value.text}`;
            this._refreshDetails?.(this._menuCell.metric);
        }
    }

    _position(source, x) {
        const [origin] = this.actor.get_transformed_position();
        const cells = this._cells.filter(c => c.shell.visible).map(c => {
            const left = c.shell.get_transformed_position()[0] - origin;
            return {id: c.id, left, right: left + c.shell.get_transformed_size()[0]};
        });
        return dropPosition(cells, source.id, x);
    }

    _acceptDrop(source, x) {
        if (source?.monitor !== this || this._closing || !this.actor.visible) return false;
        const position = this._position(source, x);
        if (!position) return true;
        // DND must finish with the old actors before changing their order.
        if (this._dropIdle) GLib.Source.remove(this._dropIdle);
        this._dropIdle = GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
            this._dropIdle = 0;
            if (!this._alive) return GLib.SOURCE_REMOVE;
            const ids = this._settings.get_strv('monitor-metrics');
            const next = dropMetric(ids, source.id, position.id, position.after);
            if (next !== ids) this._settings.set_strv('monitor-metrics', next);
            return GLib.SOURCE_REMOVE;
        });
        return true;
    }

    _preview(source, stageX, stageY) {
        const [left, top] = this.actor.get_transformed_position();
        const x = stageX - left;
        const inside = x >= 0 && x < this.actor.width && stageY >= top && stageY < top + this.actor.height;
        const scale = St.ThemeContext.get_for_stage(global.stage).scale_factor;
        const mark = () => {
            const position = inside ? this._position(source, x) : null;
            this._marker.visible = Boolean(position);
            if (position) {
                const edge = position.edge + (position.after ? 2 : -5) * scale;
                this._marker.translation_x = Math.max(0, Math.min(this.actor.width - 3 * scale, edge));
            }
        };
        mark();
        const step = !inside ? 0 : x < 36 * scale ? -1 : x > this.actor.width - 36 * scale ? 1 : 0;
        if (this._edgeScroll) GLib.Source.remove(this._edgeScroll);
        this._edgeScroll = 0;
        const adjustment = this._scroll.hadjustment;
        if (step && adjustment.upper > adjustment.page_size) {
            this._edgeScroll = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 35, () => {
                const before = adjustment.value;
                adjustment.value += step * 12 * scale;
                mark();
                if (before !== adjustment.value) return GLib.SOURCE_CONTINUE;
                this._edgeScroll = 0;
                return GLib.SOURCE_REMOVE;
            });
        }
    }

    _clearDrag() {
        if (this._edgeScroll) GLib.Source.remove(this._edgeScroll);
        this._edgeScroll = 0;
        if (this._dragMonitor) DND.removeDragMonitor(this._dragMonitor);
        this._dragMonitor = null;
        this._marker?.destroy();
        this._marker = null;
        if (this._dragging) Shell.util_set_hidden_from_pick(Main.messageTray, false);
        this._dragging = false;
    }

    _enableDrag(cell) {
        cell.actor.connect('key-press-event', (_actor, event) => {
            const key = event.get_key_symbol();
            if (key !== Clutter.KEY_Menu && !(key === Clutter.KEY_F10 && (event.get_state() & Clutter.ModifierType.SHIFT_MASK)))
                return Clutter.EVENT_PROPAGATE;
            this._openMenu(this._cells.indexOf(cell));
            return Clutter.EVENT_STOP;
        });
        cell.actor._delegate = {
            monitor: this, id: cell.id,
            getDragActor: () => new Clutter.Clone({source: cell.shell, width: cell.shell.width, height: cell.shell.height}),
            getDragActorSource: () => cell.shell,
        };
        const drag = DND.makeDraggable(cell.actor, {restoreOnSuccess: false, dragActorOpacity: 200});
        drag.connect('drag-begin', () => {
            // Match GNOME overview drags. A visible banner's transparent tray
            // covers the monitor and otherwise wins PickMode.ALL during drops.
            Shell.util_set_hidden_from_pick(Main.messageTray, true);
            this._dragging = true;
            this._menu.close();
            this._marker = new St.Widget({style_class: 'infinity-drop-marker', visible: false,
                x_expand: true, x_align: Clutter.ActorAlign.START, y_align: Clutter.ActorAlign.CENTER});
            this.actor.add_child(this._marker);
            this._dragMonitor = {dragMotion: event => {
                this._preview(event.source, event.x, event.y);
                return DND.DragMotionResult.CONTINUE;
            }};
            DND.addDragMonitor(this._dragMonitor);
        });
        drag.connect('drag-end', () => this._clearDrag());
    }

    destroy() {
        this._alive = false;
        this._clearDrag();
        this._widgets.destroy();
        if (this._widgetTimer) GLib.Source.remove(this._widgetTimer);
        if (this._dropIdle) GLib.Source.remove(this._dropIdle);
        this._colorSettings.disconnect(this._colorId);
        this._unfollow();
        if (this._timer) GLib.Source.remove(this._timer);
        this._stopSampling();
        this._settings.disconnect(this._settingsId);
        this._menu.destroy();
        Main.layoutManager.removeChrome(this._menuAnchor);
        this._menuAnchor.destroy();
        Main.layoutManager.removeChrome(this.actor);
        this.actor.destroy();
    }
}
