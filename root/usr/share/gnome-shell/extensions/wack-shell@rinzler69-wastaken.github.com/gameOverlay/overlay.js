// SPDX-License-Identifier: GPL-3.0-or-later
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {WindowMotion} from './windowMotion.js';
import {WindowHistory, formattedTime, series, value} from './history.mjs';
import {add, box, button, center, chart, glass, option, scale, section, text, toggle} from './widgets.js';
import {DIRECTORY, Worker, request, displayMode} from './backend.js';

const TITLE = 'Infinity GameHub';
const KEY = 'infinity-game-overlay';
const PREFS = 'game-overlay-options';
const now = () => GLib.get_monotonic_time() / 1000;
const defaults = {
    panelX: -1, panelY: .5, position: 'tl', opacity: 80, fps: true, ms: true, gpu: true, cpu: true, vram: false,
    source: 'window', size: 'native', fpsLimit: 60, encoder: '', bitrate: 45,
    container: 'mkv', desktop: true, mic: false, range: 60,
};
const numbers = (values, suffix = '') => values.map(v => [v, v + suffix]);
const positions = [['tl', 'Top left'], ['tc', 'Top center'], ['tr', 'Top right'],
    ['bl', 'Bottom left'], ['bc', 'Bottom center'], ['br', 'Bottom right']];
const fields = [['fps', 'Window FPS'], ['ms', 'Frame time'], ['gpu', 'GPU'], ['cpu', 'CPU'], ['vram', 'VRAM']];
const sizes = [['native', 'Native'], ['uw1440', '3440 × 1440'], ['uw1080', '2560 × 1080'],
    ['1440p', '2560 × 1440'], ['1080p', '1920 × 1080'], ['720p', '1280 × 720']];

const rates = [30, 60, 120, 144];
const bitrates = [5, 10, 15, 20, 30, 45, 60, 80, 100, 120];
const opacities = [35, 50, 65, 80, 90, 100];
const sources = [['window', 'Game window'], ['display', 'Entire display']];
const containers = [['mkv', 'MKV'], ['mp4', 'MP4']];

function load(settings) {
    const prefs = {...defaults};
    try {
        const saved = JSON.parse(settings.get_string(PREFS));
        for (const [k, v] of Object.entries(defaults)) {
            if (typeof saved[k] === typeof v) prefs[k] = saved[k];
        }
    } catch { /* Invalid preferences revert to defaults. */ }
    for (const [key, choices] of Object.entries({position: positions, source: sources, size: sizes, container: containers})) {
        if (!choices.some(([id]) => prefs[key] === id)) prefs[key] = defaults[key];
    }
    for (const [key, choices] of Object.entries({range: [30, 60, 300], fpsLimit: rates, bitrate: bitrates, opacity: opacities})) {
        if (!choices.includes(prefs[key])) prefs[key] = defaults[key];
    }
    for (const k of ['panelX', 'panelY']) {
        if (!Number.isFinite(prefs[k]) || prefs[k] < 0 || prefs[k] > 1) prefs[k] = defaults[k];
    }
    if (!fields.some(([key]) => prefs[key])) prefs.fps = true;
    return prefs;
}

function chrome(actor) {
    Main.layoutManager.addTopChrome(actor);
    Main.uiGroup.set_child_below_sibling(actor, Main.layoutManager.screenShieldGroup);
    return actor;
}

function detail(sample, key) {
    if (key === 'gpu' || key === 'cpu')
        return value(sample[key], '%') + '  ·  ' + value(sample[key + 'Temp'], '°C');
    return value(sample[key], key === 'ms' ? 'ms' : key === 'vram' ? 'GiB' : '');
}

export class GameOverlay {
    constructor(settings, shortcuts = null, directory = DIRECTORY) {
        this._settings = settings;
        this._directory = directory;
        this._shortcuts = shortcuts;
        this._prefs = load(settings);
        this._tab = 'Performance';
        this._history = new WindowHistory();
        this._sensors = {};
        this._mode = 0;
        this._session = now();
        this._recordTime = 0;
        Main.wm.addKeybinding(KEY, settings, Meta.KeyBindingFlags.IGNORE_AUTOREPEAT,
            Shell.ActionMode.NORMAL, () => this.toggle());
        Main.sessionMode.connectObject('updated', () => {
            if (Main.sessionMode.isLocked || Main.sessionMode.isGreeter) this._reset();
        }, this);
        Main.layoutManager.connectObject('monitors-changed', () => this._reset(), this);
        Main.overview.connectObject('showing', () => {
            this.close(false);
            this._hud?.hide();
        }, this);
        Main.overview.connectObject('hidden', () => this._hud?.show(), this);
    }

    _reset() {
        this._pinned = false;
        this.close(false);
        this._recorder?.send('stop');
        this._retire();
        this._hud?.destroy();
        this._hud = null;
    }

    destroy() {
        this._dead = true;
        this._shortcuts?.setGameStop(null);
        this._reset();
        Main.wm.removeKeybinding(KEY);
        for (const obj of [Main.layoutManager, Main.sessionMode, Main.overview])
            obj.disconnectObject(this);
    }

    _retire() {
        if (this._timer) GLib.Source.remove(this._timer);
        this._timer = 0;
        this._worker?.stopSensor();
        this._worker = null;
        this._actor?.disconnectObject(this);
        this._actor = this._window = null;
        this._history = new WindowHistory();
        this._sensors = {};
    }

    _track(win) {
        if (this._timer && win === this._window) return;
        this._retire();
        this._window = win;
        this._actor = win?.get_compositor_private();
        this._actor?.connectObject('damaged', () => this._history.frame(now()), 'destroy', () => {
            this._actor = this._window = null;
            this._pinned = false;
            this.close(false);
            if (this._recorder && this._prefs.source === 'window') this._recorder.send('stop');
        }, this);
        this._session = now();
        try {
            const worker = new Worker(this._directory, ['sensors'], data => {
                if (this._worker === worker) this._sensors = data;
            }, () => {
                if (this._worker === worker) this._sensors = {};
            });
            this._worker = worker;
        } catch { /* Timing and recording still work without the sensors. */ }
        this._timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 1000, () => {
            this._history.sample(now(), this._sensors);
            this._refresh();
            return GLib.SOURCE_CONTINUE;
        });
    }

    toggle() {
        if (this._panel) this.close();
        else {
            try { this.open(); }
            catch (e) {
                this.close(false);
                console.error(TITLE + ' could not open', e);
            }
        }
    }

    open() {
        if (this._dead || this._panel || Main.sessionMode.isLocked ||
            Main.sessionMode.isGreeter || Main.overview.visible) return;
        this._endExit();
        const win = global.display.focus_window;
        const index = win?.get_monitor() ?? global.display.get_current_monitor();
        this._monitor = Main.layoutManager.monitors[index] ?? Main.layoutManager.primaryMonitor;
        if (!this._monitor) return;
        const m = this._monitor;
        this._display = null;
        displayMode(m, mode => {
            if (this._monitor === m && !this._dead) this._display = mode;
        });
        this._track(win);
        this._hud?.hide();
        this._profile = null;
        this._root = chrome(new St.Widget({reactive: true, can_focus: true,
            x: m.x, y: m.y, width: m.width, height: m.height}));
        this._root.connect('key-press-event', (_root, event) => {
            const key = event.get_key_symbol();
            const modifiers = Clutter.ModifierType.CONTROL_MASK | Clutter.ModifierType.SHIFT_MASK;
            if (key === Clutter.KEY_Escape ||
                ([Clutter.KEY_G, Clutter.KEY_g].includes(key) && (event.get_state() & modifiers) === modifiers)) {
                this.close();
                return Clutter.EVENT_STOP;
            }
            if (key >= Clutter.KEY_1 && key <= Clutter.KEY_4) {
                this._select(Object.keys(this._tabs)[key - Clutter.KEY_1]);
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });
        const shade = add(this._root, new St.Button({width: m.width, height: m.height,
            style_class: 'igo-shade', can_focus: false}));
        shade.connect('clicked', () => this.close());
        const layer = add(this._root, new St.Widget({layout_manager: new Clutter.BinLayout()}));
        glass(layer, 26);
        this._panel = box(layer, 'igo-panel', true, {reactive: true, x_expand: true, y_expand: true});
        const header = box(this._panel, 'igo-header');
        const handle = box(header, 'igo-header', false, {reactive: true, x_expand: true});
        handle.accessible_name = 'Move Infinity GameHub';
        text(handle, '∞', 'igo-brand');
        text(handle, TITLE, 'igo-title', true);
        add(handle, new St.Icon({icon_name: 'list-drag-handle-symbolic', style_class: 'igo-icon',
            opacity: 160, y_align: center, x_expand: true}));
        this._clock = text(handle, '', 'igo-muted');
        this._motion = new WindowMotion(this._root, shade, layer, handle, m, this._prefs, () => this._save());
        button(header, '×', () => this.close(), 'igo-close').accessible_name = 'Close';
        const nav = box(this._panel, 'igo-nav');
        this._tabs = {};
        for (const [title, icon] of [['Performance', 'power-profile-performance'], ['Recording', 'camera-video'],
            ['LSFG', 'view-restore'], ['HUD', 'video-display']]) {
            this._tabs[title] = button(nav, title, () => this._select(title), 'igo-tab', true, icon);
        }
        const recordingTab = this._tabs.Recording.get_child();
        this._camera = recordingTab.get_first_child();
        this._recordDot = new St.Widget({style_class: 'igo-record-dot', y_align: center, visible: false});
        recordingTab.insert_child_at_index(this._recordDot, 0);
        this._page = box(this._panel, 'igo-page', true, {y_expand: true});
        this._notice = text(this._panel, '', 'igo-note');
        this._notice.hide();
        const footer = box(this._panel, 'igo-footer');
        this._record = button(footer, 'Start recording', () => this._recordClick(), 'igo-primary', true);
        this._pause = button(footer, 'Pause', () => this._recorder?.send('pause'));
        button(footer, this._pinned ? 'Unpin HUD' : 'Pin HUD', () => {
            this._pinned = !this._pinned;
            this.close();
        }, 'igo-button', true, 'view-pin');
        this._layout = () => {
            const w = 604 * scale();
            const h = Math.max(792 * scale(), this._panel.get_preferred_height(w)[1]);
            const factor = Math.min(1, (m.height - 44) / h, (m.width - 44) / w);
            this._motion.layout(w, h, factor);
        };
        this._select(this._tab);
        this._grab = Main.pushModal(this._root, {actionMode: Shell.ActionMode.POPUP});
        this._root.grab_key_focus();
        this._refresh();
        this._motion.show();
    }

    _endExit() {
        this._closing?.destroy();
        this._closing = null;
    }

    close(animate = true) {
        if (this._grab) Main.popModal(this._grab);
        this._grab = null;
        this._endExit();
        if (animate && this._motion && St.Settings.get().enable_animations) {
            this._closing = this._root;
            this._motion.hide(() => this._endExit());
        } else this._root?.destroy();
        this._motion = null;
        this._root = this._panel = this._page = null;
        this._draw = this._layout = null;
        this._syncHud();
        if (!this._pinned && !this._recorder) this._retire();
    }

    _save() {
        this._settings.set_string(PREFS, JSON.stringify(this._prefs));
        if (this._tab === 'HUD') this._draw?.();
    }

    _message(title) {
        if (!this._panel) return;
        this._notice.text = title;
        this._notice.visible = Boolean(title);
        this._layout();
    }

    _select(name) {
        this._tab = name;
        this._page.destroy_all_children();
        this._draw = null;
        this._notice.hide();
        for (const [key, btn] of Object.entries(this._tabs))
            btn.set_style_class_name(key === name ? 'igo-tab igo-active' : 'igo-tab');
        if (name === 'Performance') this._performance();
        if (name === 'Recording') this._recording();
        if (name === 'LSFG') this._lsfg();
        if (name === 'HUD') this._hudSettings();
        this._refresh();
        this._layout();
    }

    _refresh() {
        const time = now();
        if (this._panel) {
            this._clock.text = formattedTime((time - this._session) / 1000);
            this._draw?.();
            const active = this._state === 'recording';
            const paused = this._state === 'paused';
            this._recordDot.visible = active || paused;
            this._camera.visible = !this._recordDot.visible;
            this._recordDot.set_style_class_name(paused ? 'igo-record-dot igo-paused' : 'igo-record-dot');
            this._tabs.Recording.accessible_name = active ? 'Recording in progress' :
                paused ? 'Recording paused' : 'Recording';
            // Keep stop and pause reachable from any tab during capture.
            this._record.visible = Boolean(this._recorder) || (this._tab === 'Recording' &&
                Boolean(this._caps?.encoders?.[this._prefs.encoder]));
            this._record.label = this._recordLabel();
            this._record.accessible_name = this._recorder ? this._record.label : 'Start recording';
            this._record.set_style_class_name(this._recorder ? 'igo-primary igo-stop' : 'igo-primary');
            this._pause.visible = active || paused;
            this._pause.label = this._pause.accessible_name = paused ? 'Resume' : 'Pause';
        } else if (this._hud) {
            this._paintHud();
        }
    }

    _performance() {
        const top = box(this._page, 'igo-stats');
        const stats = ['Window FPS', 'Average', '1% low', '0.1% low', 'Frame time'].map((key, i) => {
            const col = box(top, 'igo-stat', true, {x_expand: true, y_align: center});
            text(col, key, 'igo-muted');
            return text(col, '—', i === 0 ? 'igo-fps' : 'igo-number');
        });
        const graph = box(this._page, 'igo-card igo-graph', true);
        const tools = box(graph, 'igo-inline');
        text(tools, '●', 'igo-green');
        text(tools, 'Timeline', 'igo-section', true);
        let cursor = null, view;
        const select = button(tools, series[this._mode][0] + '  ›', () => {
            this._mode = (this._mode + 1) % series.length;
            select.label = series[this._mode][0] + '  ›';
            paint();
        }, 'igo-small');
        const ranges = [30, 60, 300];
        const interval = button(tools, this._prefs.range + ' s  ›', () => {
            this._prefs.range = ranges[(ranges.indexOf(this._prefs.range) + 1) % ranges.length];
            interval.label = this._prefs.range + ' s  ›';
            this._save();
            cursor = null;
            this._draw();
        }, 'igo-small');
        const plots = [0, 1].map(i => {
            const row = box(graph, 'igo-inline');
            const title = text(row, '', 'igo-muted', true);
            const current = text(row, '', 'igo-muted');
            const plot = chart(graph, i, fraction => {
                cursor = fraction === null || !view.samples.length ? null :
                    Math.round(fraction * (view.samples.length - 1));
                if (cursor === null) this._draw?.();
                else paint();
            });
            return {title, current, plot};
        });
        const axis = box(graph, 'igo-inline');
        const left = text(axis, '', 'igo-muted');
        const inspect = text(axis, '', 'igo-axis', true);
        text(axis, 'Now', 'igo-muted');
        const hw = box(this._page, 'igo-card', true);
        const devices = ['gpu', 'cpu'].map((key, i) => {
            const group = box(hw, i ? 'igo-chip igo-border' : 'igo-chip', true);
            const line = box(group, 'igo-inline');
            text(line, key.toUpperCase(), i ? 'igo-green' : 'igo-blue');
            const name = text(line, '', 'igo-hardware', true);
            const usage = text(line, '', i ? 'igo-green' : 'igo-blue');
            const details = text(group, '', 'igo-muted');
            return data => {
                const mem = i ? 'ram' : 'vram';
                name.text = data[key + 'Name'] ?? 'Unavailable';
                usage.text = value(data[key], '%');
                details.text = [value(data[key + 'Temp'], '°C'), value(data[key + 'Clock'], 'MHz'),
                    value(data[key + 'Watts'], 'W'), mem.toUpperCase() + '  ' +
                    value(data[mem], 'GiB') + ' / ' + value(data[mem + 'Total'], 'GiB')].join('     ·     ');
            };
        });
        const screen = box(this._page, 'igo-card igo-screen', true);
        const display = text(screen, '', 'igo-hardware');
        const target = text(screen, '', 'igo-muted');
        const paint = () => {
            const {samples, average, low, rare} = view;
            const first = samples[0], last = samples.at(-1), active = samples[cursor] ?? last ?? this._sensors;
            const values = [value(active.fps), value(average), value(low), value(rare), value(active.ms, 'ms')];
            stats.forEach((s, i) => { s.text = values[i]; });
            const mode = series[this._mode];
            plots.forEach(({title, current, plot}, i) => {
                title.text = mode[3 + i];
                title.set_style_class_name((this._mode ? ['igo-blue', 'igo-green'] : ['igo-purple', 'igo-peach'])[i]);
                current.text = value(active[mode[i + 1]], mode[i + 5]);
                plot(samples.map(s => s[mode[i + 1]]), cursor, this._mode === 0);
            });
            left.text = first ? '−' + Math.round((last.now - first.now) / 1000) + ' s' : '';
            inspect.text = cursor === null ? (active.fps ? 'Hover to inspect' : 'Waiting for window updates')
                : '−' + Math.round((last.now - active.now) / 1000) + ' s   ·   GPU ' +
                    value(active.gpu, '%') + '   ·   CPU ' + value(active.cpu, '%');
            devices.forEach(update => update(active));
            const rect = this._window?.get_buffer_rect();
            const m = this._monitor;
            const app = this._window?.get_wm_class() || 'Desktop';
            const displayInfo = this._display;
            display.text = displayInfo ? [displayInfo.width + ' × ' + displayInfo.height, Math.round(displayInfo.hz * 100) / 100 + ' Hz',
                displayInfo.hdr ? 'HDR' : 'SDR', ...(displayInfo.vrr ? ['VRR'] : [])].join('     ·     ') :
                'Desktop   ·   ' + m.width + ' × ' + m.height;
            target.text = app + (rect ? '   ·   Window ' + rect.width + ' × ' + rect.height : '') +
                '   ·   Estimated from window updates';
        };
        this._draw = () => {
            if (cursor !== null) return;
            view = this._history.view(this._prefs.range);
            paint();
        };
    }

    _probe() {
        if (this._probing || this._caps) return;
        this._probing = true;
        request(this._directory, ['record', 'probe'], info => {
            this._probing = false;
            if (this._dead) return;
            this._caps = info;
            if (!info.error && !Object.hasOwn(info.encoders, this._prefs.encoder))
                this._prefs.encoder = Object.keys(info.encoders)[0] ?? '';
            if (this._prefs.encoder.includes('av1')) this._prefs.container = 'mkv';
            if (this._panel && this._tab === 'Recording') this._select('Recording');
            else if (this._panel) this._refresh();
        });
    }

    _recording() {
        if (!this._caps) {
            text(this._page, 'Checking recording encoders…', 'igo-section');
            this._probe();
            return;
        }
        const {encoders, error, free, folder} = this._caps;
        if (error || !Object.keys(encoders).length) {
            text(this._page, error || 'No supported video encoder was found.', 'igo-section');
            return;
        }
        const prefs = this._prefs;
        const video = section(this._page, 'Video capture');
        const choices = [
            ['Source', 'source', sources],
            ['Resolution', 'size', sizes],
            ['Frame rate', 'fpsLimit', numbers(rates, ' fps')],
            ['Video encoder', 'encoder', Object.entries(encoders)],
            ['Container', 'container', containers],
            ['Bitrate', 'bitrate', numbers(bitrates, ' Mbps')],
        ];
        const sync = () => {
            const av1 = prefs.encoder.includes('av1');
            if (av1) prefs.container = 'mkv';
            this._save();
            this._select('Recording');
        };
        for (const [label, key, list] of choices) {
            if (key === 'container' && prefs.encoder.includes('av1')) {
                const row = box(video, 'igo-row');
                text(row, label, '', true);
                text(row, 'MKV for AV1', 'igo-muted');
            } else {
                option(video, label, list, prefs, key, sync);
            }
        }
        const audio = section(this._page, 'Audio sources   ·   Separate tracks');
        toggle(audio, 'Desktop audio', prefs, 'desktop', () => this._save());
        toggle(audio, 'Microphone', prefs, 'mic', () => this._save());
        for (const group of [video, audio]) {
            if (this._recorder) {
                group.opacity = 165;
                for (const row of group.get_children()) {
                    for (const child of row.get_children()) {
                        if (child instanceof St.Button) child.can_focus = child.reactive = false;
                    }
                }
            }
        }
        text(this._page, folder.replace(GLib.get_home_dir() + '/', '~/'), 'igo-hardware');
        text(this._page, '≈ ' + (prefs.bitrate * .45).toFixed(1) + ' GB / hour   ·   ' +
            Math.floor(free / 1e9) + ' GB free   ·   Select the source in GNOME', 'igo-muted');
    }

    _recordLabel() {
        if (this._state === 'selecting') return 'Cancel selection';
        if (this._state === 'saving') return 'Saving…';
        if (!this._recorder) return '◉   Start recording';
        const elapsed = this._recordTime + (this._state === 'recording' ? now() - this._since : 0);
        return '■   Stop   ' + formattedTime(elapsed / 1000);
    }

    _recordClick() {
        if (this._recorder) {
            this._recorder.send('stop');
            return;
        }
        if (!this._caps) {
            this._select('Recording');
            return;
        }
        if (this._caps.error || !this._prefs.encoder) {
            this._message('No supported encoder. Check Recording settings.');
            return;
        }
        if (Main.screenshotUI.screencast_in_progress) {
            this._message('Stop the GNOME recording first.');
            return;
        }
        const options = {...this._prefs, fps: this._prefs.fpsLimit};
        this._recordTime = 0;
        this._state = 'selecting';
        let outcome;
        try {
            this._recorder = new Worker(this._directory, ['record', JSON.stringify(options)], data => {
                if (this._dead) return;
                if (this._state === 'recording') this._recordTime += now() - this._since;
                this._since = now();
                this._state = data.state;
                if (data.path || data.error) outcome = data;
                this._refresh();
            }, () => {
                this._recorder = this._state = null;
                if (this._dead) return;
                this._shortcuts?.setGameStop(null);
                this._caps = null;
                if (this._panel) this._select(this._tab);
                else this._syncHud();
                if (!this._panel && !this._pinned) this._retire();
                if (Main.sessionMode.isLocked || Main.sessionMode.isGreeter) return;
                if (outcome?.path) Main.notify('Recording saved', outcome.path);
                else Main.notify(TITLE, outcome?.error || 'Recorder stopped unexpectedly.');
            });
            this._shortcuts?.setGameStop(() => this._recorder?.send('stop'));
            this.close(false);
        } catch (e) {
            this._state = null;
            this._message(e.message);
        }
    }

    _lsfg() {
        const banner = box(this._page, 'igo-hero');
        const hero = box(banner, 'igo-hero-text', true, {x_expand: true});
        const stack = add(banner, new St.Widget({width: 144 * scale(), height: 74 * scale(), y_align: center}));
        for (let i = 0; i < 4; i++) {
            add(stack, new St.Widget({style_class: 'igo-plane', opacity: 85 + i * 55,
                x: i * 18 * scale(), y: (12 - i * 3) * scale(),
                width: 78 * scale(), height: 58 * scale()}));
        }
        text(hero, 'FRAME GENERATION', 'igo-purple');
        text(hero, 'Lossless Scaling', 'igo-title');
        const info = this._profile;
        const pid = this._window?.get_pid() ?? 0;
        if (!info) {
            text(this._page, 'Checking Steam and the Vulkan layer…', 'igo-muted');
            this._loadProfile(pid);
            return;
        }
        const retry = () => {
            this._profile = null;
            this._select('LSFG');
        };
        if (info.error) {
            text(this._page, info.error, 'igo-peach');
            button(this._page, 'Check again', retry);
            return;
        }
        if (info.steam) {
            text(hero, info.layer ? 'Vulkan layer detected' : 'Vulkan layer not detected',
                info.layer ? 'igo-green' : 'igo-peach');
        }
        const link = (parent, title, uri, style) => button(parent, title, () => {
            this.close(false);
            Gio.AppInfo.launch_default_for_uri_async(uri, global.create_app_launch_context(0, -1), null,
                (_app, result) => {
                    try { Gio.AppInfo.launch_default_for_uri_finish(result); }
                    catch { Main.notify(TITLE, 'No application can open ' + uri); }
                });
        }, style, true);
        if (!info.steam) {
            const setup = section(this._page, 'Set up frame generation');
            setup.add_style_class_name('igo-setup');
            text(setup, '1    Install your own copy of Lossless Scaling.', 'igo-row');
            const links = box(setup, 'igo-inline');
            link(links, 'Install via Steam', 'steam://install/993090', 'igo-primary');
            link(links, 'Steam Store  ↗', 'https://store.steampowered.com/app/993090/', 'igo-button');
            text(setup, '2    In Steam properties select the lsfg-vk beta branch.', 'igo-row');
            text(setup, info.layer ? '✓   Vulkan layer detected' : '3    Install the lsfg-vk Vulkan layer for your game.', 'igo-row');
            link(setup, 'Linux installation guide  ↗', 'https://lsfg-vk.dev/docs/installation/', 'igo-button');
            button(this._page, 'Check again', retry);
            return;
        }
        const state = info.settings;
        const refresh = () => this._select('LSFG');
        const options = section(this._page, info.game ? 'Game profile   ·   ' + info.game : 'Defaults for new games');
        if (info.game)
            toggle(options, info.layer ? 'Enable on next launch' : 'Enable when the layer is available',
                info, 'enabled', refresh);
        option(options, 'Model', [['lsfg-4.0', 'LSFG 4.0'], ['lsfg-3.1', 'LSFG 3.1']], state, 'model', refresh);
        option(options, 'Multiplier', numbers([2, 3, 4], '×'), state, 'multiplier', refresh);
        option(options, 'Flow scale', Array.from({length: 16}, (_, i) => [(25 + 5*i)/100, (25 + 5*i) + '%']),
            state, 'flow_scale', refresh);
        if (state.model === 'lsfg-3.1') toggle(options, 'Performance mode', state, 'performance_mode', refresh);
        const hdr = section(this._page, 'Color and HDR   ·   Match the game output');
        option(hdr, 'Color space', [['srgb', 'sRGB'], ['scrgb', 'Extended sRGB'], ['hdr10', 'HDR10 / Rec. 2020']],
            state, 'color_space', () => {
                state.transfer_function = {srgb: 'srgb', scrgb: 'linear', hdr10: 'pq'}[state.color_space];
                refresh();
            });
        const functions = {srgb: [['srgb', 'Non-linear']], scrgb: [['linear', 'Linear']],
            hdr10: [['pq', 'PQ'], ['hlg', 'HLG']]};
        option(hdr, 'Transfer function', functions[state.color_space], state, 'transfer_function', refresh);
        if (this._display?.hz > 0) {
            const hz = Math.round(this._display.hz);
            text(this._page, 'Target for ' + hz + ' Hz     ·     ' + Math.round(hz / state.multiplier) +
                ' base FPS   ×   ' + state.multiplier + '   ≈   ' + hz + ' FPS', 'igo-purple');
        }
        const actions = box(this._page, 'igo-inline');
        button(actions, info.game ? 'Save profile' : 'Save defaults',
            () => this._loadProfile(pid, info), 'igo-primary', true);
        if (!info.layer) button(actions, 'Check again', () => this._loadProfile(pid));
        text(this._page, !info.game ? 'Open GameHub over a game to enable frame generation for it.' :
            info.layer ? 'Restart the game after changing the profile.' :
            'You can save this profile now. Frame generation needs the Vulkan layer.', 'igo-muted');
    }

    _loadProfile(pid, update = null) {
        const root = this._root;
        if (this._loading === root) return;
        this._loading = root;
        request(this._directory, ['profiles', pid, ...(update ? [JSON.stringify(update)] : [])], data => {
            if (root !== this._root) return;
            this._loading = null;
            // Refresh detection without discarding unsaved edits to the same profile.
            const current = this._profile;
            if (!update && current?.settings && data.settings && data.game === current.game &&
                data.revision === current.revision) {
                data.settings = current.settings;
                data.enabled = current.enabled;
            }
            this._profile = data;
            if (this._tab !== 'LSFG') return;
            this._select('LSFG');
            if (update && !data.error) this._message(data.game ? 'Profile saved.' : 'Defaults saved.');
        });
    }

    _hudSettings() {
        const layout = section(this._page, 'Pinned HUD');
        option(layout, 'Position', positions, this._prefs, 'position', () => this._save());
        option(layout, 'Glass opacity', numbers(opacities, '%'), this._prefs, 'opacity', () => this._save());
        const metrics = section(this._page, 'Visible metrics');
        for (const [key, title] of fields) {
            toggle(metrics, title, this._prefs, key, () => {
                if (!fields.some(([id]) => this._prefs[id])) {
                    this._prefs[key] = true;
                    this._select('HUD');
                    this._message('Keep at least one metric visible.');
                }
                this._save();
            });
        }
        const preview = box(this._page, 'igo-card igo-screen');
        const labels = fields.map(([key, title]) => {
            const col = box(preview, 'igo-chip', true, {x_expand: true});
            text(col, title, 'igo-muted');
            return [key, col, text(col, '—', 'igo-hardware')];
        });
        this._draw = () => {
            for (const [key, col, label] of labels) {
                col.visible = this._prefs[key];
                label.text = detail(this._history.samples.at(-1) ?? {}, key);
            }
        };
        text(this._page, 'Ctrl + Shift + G opens the panel. Esc returns to your game.', 'igo-muted');
    }

    _syncHud() {
        this._hud?.destroy();
        this._hud = null;
        if (this._dead || this._panel || (!this._recorder && !this._pinned) ||
            Main.sessionMode.isLocked || Main.sessionMode.isGreeter) return;
        const m = this._monitor;
        const hud = chrome(new St.Widget({layout_manager: new Clutter.BinLayout()}));
        this._hud = hud;
        glass(hud, 17);
        const strip = box(hud, 'igo-hud', false, {x_expand: true, y_expand: true,
            style: 'background-color: rgba(15, 14, 28, ' + this._prefs.opacity / 100 + ');',
        });
        this._readings = [];
        const column = (key, caption, style) => {
            const cell = box(strip, 'igo-cell', true, {x_expand: true, y_align: center});
            if (this._readings.length) cell.add_style_class_name('igo-divider');
            text(cell, caption, style);
            this._readings.push([key, text(cell, '—', 'igo-hardware')]);
        };
        if (this._pinned) {
            for (const [key, title] of fields) {
                if (this._prefs[key]) column(key, title, {gpu: 'igo-blue', cpu: 'igo-green'}[key] ?? 'igo-purple');
            }
        }
        if (this._recorder) column('record', '●  Capture', 'igo-red');
        this._paintHud();
        const pos = this._prefs.position;
        const margin = 24 * scale();
        const width = Math.min(m.width - margin * 2, this._readings.length * 157 * scale());
        const height = 68 * scale();
        hud.set_size(width, height);
        hud.set_position(m.x + Math.round(pos[1] === 'c' ? (m.width - width) / 2 :
            pos[1] === 'l' ? margin : m.width - margin - width),
        m.y + (pos[0] === 't' ? margin : m.height - margin - height));
    }

    _paintHud() {
        const sample = this._history.samples.at(-1) ?? {};
        for (const [key, label] of this._readings) {
            if (key === 'record' && this._state === 'selecting') {
                label.text = this._prefs.source === 'window' ? 'Pick window' : 'Pick display';
                continue;
            }
            label.text = key === 'record' ? this._recordLabel().replace('■   Stop   ',
                this._state === 'paused' ? 'Paused ' : '') : detail(sample, key);
        }
    }
}
