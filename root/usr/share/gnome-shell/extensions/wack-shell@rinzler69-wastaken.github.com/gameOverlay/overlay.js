// SPDX-License-Identifier: GPL-3.0-or-later
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {MicBlocks} from './audio.mjs';
import {GameShortcuts, unbound} from './shortcuts.js';
import {ObsReplay, sharePage, sharing} from './integrations.js';
import {Controller} from './controller.js';
import {ClipsPage} from './clips.js';
import {VoiceSessions} from './voiceSessions.js';
import {VoicePage} from './voice.js';
import {motionEnabled, revealTab, WindowMotion} from './windowMotion.js';
import {WindowHistory, formattedTime, series, value} from './history.mjs';
import {add, box, button, center, chart, glass, option, scale, section, text, toggle} from './widgets.js';
import {DIRECTORY, Worker, request, displayMode} from './backend.js';

const TITLE = 'Infinity GameHub';
const KEY = 'infinity-game-overlay';
const PREFS = 'game-overlay-options';
const now = () => GLib.get_monotonic_time() / 1000;
const tabs = [['Performance', 'power-profile-performance'], ['Recording', 'camera-video'],
    ['LSFG', 'view-restore'], ['HUD', 'video-display'], ['Voice', 'audio-headset'], ['Media', 'audio-x-generic']];
const components = [...tabs.map(([name]) => name), 'Clips', 'Shortcuts', 'Sharecast', 'OBS'];
const micClients = [['off', 'Off'], ['Vesktop', 'Vesktop'], ['Discord', 'Discord']];
const defaults = {
    ...Object.fromEntries(components.map(name => ['show' + name, true])),
    vertical: false, compact: false, shareStatus: false, micStatus: 'off', gameOnly: false,
    ...unbound, replay: 0, autoMarks: false, pad: false, controller: false,
    panelX: -1, panelY: .5, position: 'tl', opacity: 80, fps: true, ms: true, gpu: true, cpu: true, vram: false,
    source: 'window', size: 'native', fpsLimit: 60, encoder: '', bitrate: 45,
    container: 'mkv', desktop: true, mic: false, range: 60,
};
const numbers = (values, suffix = '') => values.map(v => [v, v + suffix]);
const positions = [['tl', 'Top left'], ['tc', 'Top center'], ['tr', 'Top right'],
    ['bl', 'Bottom left'], ['bc', 'Bottom center'], ['br', 'Bottom right']];
const fields = [['fps', 'Window FPS'], ['ms', 'Frame time'], ['gpu', 'GPU'], ['cpu', 'CPU'], ['vram', 'VRAM'],
    ['pad', 'Gamepad']];
const sizes = [['native', 'Native'], ['uw1440', '3440 × 1440'], ['uw1080', '2560 × 1080'],
    ['1440p', '2560 × 1440'], ['1080p', '1920 × 1080'], ['720p', '1280 × 720']];

const replays = [[0, 'Off'], ...numbers([30, 60, 120], ' seconds')];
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
    for (const [key, choices] of Object.entries({micStatus: micClients, replay: replays, position: positions, source: sources, size: sizes, container: containers})) {
        if (!choices.some(([id]) => prefs[key] === id)) prefs[key] = defaults[key];
    }
    for (const [key, choices] of Object.entries({range: [30, 60, 300], fpsLimit: rates, bitrate: bitrates, opacity: opacities})) {
        if (!choices.includes(prefs[key])) prefs[key] = defaults[key];
    }
    for (const k of ['panelX', 'panelY']) {
        if (!Number.isFinite(prefs[k]) || prefs[k] < 0 || prefs[k] > 1) prefs[k] = defaults[k];
    }
    if (!hasReading(prefs)) prefs.fps = true;
    return prefs;
}

function hasReading(prefs) {
    return fields.some(([key]) => prefs[key]) || (prefs.showVoice && prefs.micStatus !== 'off') ||
        (prefs.showSharecast && prefs.shareStatus);
}

function chrome(actor) {
    Main.layoutManager.addTopChrome(actor);
    Main.uiGroup.set_child_below_sibling(actor, Main.layoutManager.screenShieldGroup);
    return actor;
}

// A pin is no longer modal. Keep it above both window groups, but below
// Shell dialogs, and let even newly added reactive children pass input through.
function pinAboveGames(actor) {
    Shell.util_set_hidden_from_pick(actor, true);
    Main.layoutManager.untrackChrome(actor);
    Main.uiGroup.set_child_above_sibling(actor, global.top_window_group);

    // popModal releases Shell's own unredirect inhibitor. Hold one only
    // while this pin is mapped so a fullscreen surface cannot bypass it.
    let held = false;
    const sync = mapped => {
        if (mapped === held) return;
        held = mapped;
        if (held) global.compositor.disable_unredirect();
        else global.compositor.enable_unredirect();
    };
    actor.connect('notify::mapped', () => sync(actor.mapped));
    actor.connect('destroy', () => sync(false));
    sync(actor.mapped);
}

function reading(label, sample, key) {
    if (key === 'pad') {
        const pads = sample.pads ?? [];
        const low = pads.filter(pad => pad.low && !pad.charging);
        const group = low.length ? low : pads;
        const pad = group.length ? group[Math.floor(now() / 3000) % group.length] : null;
        const prefix = pads.length > 1 ? '#' + (pads.indexOf(pad) + 1) + '  ' : '';
        label.text = pad ? prefix + pad.label + (pad.charging ? '  ⚡' : '') : '—';
        label.set_style_class_name(low.length ? 'igo-peach' : 'igo-hardware');
    } else {
        label.text = detail(sample, key);
    }
}

function detail(sample, key) {
    if (key === 'gpu' || key === 'cpu')
        return value(sample[key], '%') + '  ·  ' + value(sample[key + 'Temp'], '°C');
    return value(sample[key], key === 'ms' ? 'ms' : key === 'vram' ? 'GiB' : '');
}

export class GameOverlay {
    constructor(settings, shortcuts = null, directory = DIRECTORY, cast = null) {
        this._settings = settings;
        this._directory = directory;
        this._shortcuts = shortcuts;
        this._prefs = load(settings);
        this._cast = cast;
        this._obs = new ObsReplay(directory, () => {
            if (this._panel && ['Recording', 'OBS'].includes(this._tab)) this._select(this._tab);
        });
        this._tab = this._home();
        this._blocks = new MicBlocks();
        this._history = new WindowHistory();
        this._sensors = {};
        this._mode = 0;
        this._session = now();
        this._recordTime = 0;
        Main.wm.addKeybinding(KEY, settings, Meta.KeyBindingFlags.IGNORE_AUTOREPEAT,
            Shell.ActionMode.NORMAL, () => this.toggle());
        this._bindings = new GameShortcuts(this._prefs, key => this._activate(key),
            () => this._sessions.release());
        this._sessions = new VoiceSessions(directory, this._bindings, msg => this._feedback(msg),
            () => this._voice?.refresh(), kind => {
                if (this._prefs.autoMarks && this._prefs.replay && this._state === 'recording')
                    this._recorder?.send(kind);
            });
        Main.sessionMode.connectObject('updated', () => {
            if (Main.sessionMode.isLocked || Main.sessionMode.isGreeter) this._reset();
        }, this);
        Main.layoutManager.screenShieldGroup.connectObject('notify::visible', shield => {
            if (shield.visible) this._reset();
        }, this);
        Main.layoutManager.connectObject('monitors-changed', () => this._monitorsChanged(), this);
        Main.overview.connectObject('showing', () => {
            this._sessions.release();
            if (this._floating) this._root.hide();
            else this.close(false);
            this._hud?.hide();
            this._watchMic(false);
        }, this);
        Main.overview.connectObject('hidden', () => {
            if (this._floating) this._root.show();
            if (!this._panel && this._hud) {
                this._hud.show();
                this._watchMic(true);
            }
        }, this);
    }

    _monitorsChanged() {
        // A game can switch resolution without changing the target window.
        if (!this._floating && !(this._pinned && !this._panel)) return this._reset();
        const index = this._window?.get_monitor() ?? this._monitor.index;
        const m = Main.layoutManager.monitors[index] ?? Main.layoutManager.primaryMonitor;
        if (!m) return this._reset();
        this._setMonitor(m);
        if (!this._floating) return this._syncHud();
        this._root.set_position(m.x, m.y);
        this._root.set_size(m.width, m.height);
        this._motion.monitor = m;
        this._layout();
    }

    _setMonitor(m) {
        this._monitor = m;
        this._display = null;
        displayMode(m, mode => {
            if (this._monitor === m && !this._dead) this._display = mode;
        });
    }

    _reset() {
        this._obs.disconnect();
        this._sessions.reset();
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
        this._sessions.destroy();
        this._bindings.destroy();
        Main.wm.removeKeybinding(KEY);
        for (const obj of [Main.layoutManager, Main.layoutManager.screenShieldGroup, Main.sessionMode, Main.overview])
            obj.disconnectObject(this);
    }

    _retire() {
        if (this._timer) GLib.Source.remove(this._timer);
        this._timer = 0;
        this._stopSensors();
        this._retryAt = this._retryDelay = 0;
        this._actor?.disconnectObject(this);
        this._actor = this._window = null;
        this._history = new WindowHistory();
    }

    _stopSensors() {
        const worker = this._worker;
        this._worker = null;
        worker?.stopSensor();
        this._sensors = {};
    }

    _ensureSensors(time) {
        // The helper normally reports every second. A driver can stall without
        // closing stdout. Use the existing sample timer for recovery and backoff.
        if (this._worker && time - this._lastReport > 8000)
            this._stopSensors();
        if (this._worker || time < this._retryAt) return;
        this._retryDelay = Math.min(30000, (this._retryDelay || 500) * 2);
        this._retryAt = time + this._retryDelay;
        this._lastReport = time;
        try {
            const worker = new Worker(this._directory, ['sensors'], data => {
                if (this._worker !== worker) return;
                this._sensors = data;
                this._lastReport = now();
                this._retryDelay = this._retryAt = 0;
            }, () => {
                if (this._worker !== worker) return;
                this._worker = null;
                this._sensors = {};
            });
            this._worker = worker;
        } catch { /* Timing and recording still work without the sensors. */ }
    }

    _track(win) {
        // Frame timing belongs to the focused window. CPU/GPU measurements
        // belong to the machine and stay live while the minibar is pinned.
        if (this._timer && win === this._window) return;
        this._actor?.disconnectObject(this);
        this._history = new WindowHistory();
        this._window = win;
        this._actor = win?.get_compositor_private();
        this._actor?.connectObject('damaged', () => this._history.frame(now()), 'destroy', () => {
            this._actor = this._window = null;
            this._pinned = false;
            this.close(false);
            if (this._recorder && this._prefs.source === 'window') this._recorder.send('stop');
        }, this);
        this._session = now();
        if (this._timer) return;
        this._ensureSensors(this._session);
        this._timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 1000, () => {
            const time = now();
            this._ensureSensors(time);
            this._history.sample(time, this._sensors);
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
            Main.sessionMode.isGreeter || Main.layoutManager.screenShieldGroup.visible || Main.overview.visible) return;
        this._sessions.release();
        this._endExit();
        const win = global.display.focus_window;
        const index = win?.get_monitor() ?? global.display.get_current_monitor();
        const m = Main.layoutManager.monitors[index] ?? Main.layoutManager.primaryMonitor;
        if (!m) return;
        this._setMonitor(m);
        this._track(win);
        this._watchMic(false);
        if (!this._recorder) this._caps = null;
        this._hud?.hide();
        this._profile = null;
        this._root = chrome(new St.Widget({reactive: true, can_focus: true,
            x: m.x, y: m.y, width: m.width, height: m.height}));
        this._root.connect('captured-event', (_root, event) => this._bindings.capture(event));
        this._root.connect('key-press-event', (_root, event) => {
            const key = event.get_key_symbol();
            const modifiers = Clutter.ModifierType.CONTROL_MASK | Clutter.ModifierType.SHIFT_MASK;
            if (key === Clutter.KEY_Escape ||
                ([Clutter.KEY_G, Clutter.KEY_g].includes(key) && (event.get_state() & modifiers) === modifiers)) {
                this.close();
                return Clutter.EVENT_STOP;
            }
            if (this._tab === 'OBS' && global.stage.key_focus instanceof Clutter.Text)
                return Clutter.EVENT_PROPAGATE;
            if (key >= Clutter.KEY_1 && key <= Clutter.KEY_6) {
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
        add(handle, new St.Icon({icon_name: 'infinity-gamehub', icon_size: 36, y_align: center}));
        text(handle, TITLE, 'igo-title', true);
        add(handle, new St.Icon({icon_name: 'list-drag-handle-symbolic', style_class: 'igo-icon',
            opacity: 160, y_align: center, x_expand: true}));
        this._clock = text(handle, '', 'igo-muted');
        this._motion = new WindowMotion(this._root, shade, layer, handle, m, this._prefs, () => this._save());
        this._clipsButton = button(header, 'Clips', () => this._select('Clips'), 'igo-small');
        this._keysButton = button(header, 'Shortcuts', () => this._select('Shortcuts'), 'igo-small');
        this._keysButton.set_child(new St.Icon({icon_name: 'input-keyboard-symbolic', style_class: 'igo-icon'}));
        this._keysButton.accessible_name = 'Shortcuts';
        this._tabTip(this._keysButton, 'Shortcuts');
        this._options = button(header, 'Options', () => this._select('Options'), 'igo-small');
        button(header, '×', () => this.close(), 'igo-close').accessible_name = 'Close';
        const nav = box(this._panel, 'igo-nav');
        this._tabs = {};
        this._nav = nav;
        for (const [title, icon] of tabs) {
            const tab = button(nav, title, () => this._select(title), 'igo-tab', true, icon);
            this._tabs[title] = tab;
            if (m.width < 960 * scale()) {
                tab.get_child().get_last_child().hide();
                this._tabTip(tab, title);
            }
        }
        const recordingTab = this._tabs.Recording.get_child();
        this._camera = recordingTab.get_first_child();
        this._recordDot = new St.Widget({style_class: 'igo-record-dot', y_align: center, visible: false});
        recordingTab.insert_child_at_index(this._recordDot, 0);
        this._page = box(this._panel, 'igo-page', true, {y_expand: true});
        this._notice = text(this._panel, '', 'igo-note');
        this._notice.hide();
        this._padHint = text(this._panel, '', 'igo-muted');
        this._padHint.hide();
        const footer = box(this._panel, 'igo-footer');
        this._record = button(footer, 'Start recording', () => this._recordClick(), 'igo-primary', true);
        this._pause = button(footer, 'Pause', () => {
            if (this._prefs.replay) this._activate('saveReplay');
            else this._recorder?.send('pause');
        });
        this._footer = footer;
        this._pinFull = button(footer, 'Pin', () => this._pinPanel(), 'igo-button', true, 'view-pin');
        this._pin = button(footer, this._pinned ? 'Unpin Minibar' : 'Pin Minibar', () => {
            this._pinned = !this._pinned;
            this.close();
        }, 'igo-button', true, 'view-restore');
        this._pinHint = text(this._panel, 'Pinned  ·  Ctrl+Shift+G to close', 'igo-muted');
        this._pinHint.hide();
        this._layout = () => {
            const {width, height} = this._monitor;
            const w = Math.max(604 * scale(), footer.get_preferred_width(-1)[0] + 52 * scale());
            // Reserve room for the recording controls before their probe returns.
            // Still grow for large text, extra controls or a status message.
            const h = Math.max(860 * scale(), this._panel.get_preferred_height(w)[1]);
            const factor = Math.min(1, (height - 44) / h, (width - 44) / w);
            this._motion.layout(w, h, factor);
        };
        this._visibility();
        this._select(this._enabled(this._tab) ? this._tab : this._home());
        this._grab = Main.pushModal(this._root, {actionMode: Shell.ActionMode.POPUP});
        this._root.grab_key_focus();
        this._refresh();
        this._motion.show();
        // Start read-only work after the opening frame, never at Shell startup.
        this._warmup = GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
            this._warmup = 0;
            if (this._enabled('Recording') && !this._recorder) this._probe();
            if (this._enabled('LSFG') && !this._profile) this._loadProfile(this._window?.get_pid() ?? 0);
            if (this._enabled('Media')) this._prepareMedia();
            return GLib.SOURCE_REMOVE;
        });
        if (this._prefs.controller && this._prefs.showShortcuts) this._syncController();
    }

    _tabTip(control, title) {
        const tip = add(this._root, new St.Label({text: title, style_class: 'igo-tip', visible: false}));
        const sync = () => {
            if (this._floating || !control.mapped || (!control.hover && !control.has_key_focus())) {
                tip.hide();
                return;
            }
            const [x, y] = control.get_transformed_position();
            const [width, height] = control.get_transformed_size();
            const [left, top] = this._root.get_transformed_position();
            const w = tip.get_preferred_width(-1)[1];
            tip.set_position(Math.max(0, Math.min(this._root.width - w, x - left + (width - w) / 2)),
                y - top + height + 3);
            tip.show();
        };
        control.connect('notify::hover', sync);
        control.connect('key-focus-in', sync);
        control.connect('key-focus-out', sync);
        control.connect('notify::visible', () => tip.hide());
    }

    _syncController() {
        const hadHint = this._padHint.visible;
        this._controller?.destroy();
        this._controller = null;
        this._padHint.hide();
        if (this._prefs.controller && this._prefs.showShortcuts) {
            const focus = () => (this._tabs[this._tab] ?? this._options).grab_key_focus();
            try {
                this._controller = new Controller(this._directory, this._panel, this._padHint, {
                    clips: this._prefs.showClips, root: this._root, layout: this._layout, focus,
                    back: () => {
                        if (this._bindings.cancel()) return;
                        if (!this._tabs[this._tab]) {
                            const back = ['Customize', 'Mini', 'OBS', 'Sharecast'].includes(this._tab)
                                ? 'Options' : this._home();
                            if (this._tab === back) return this.close();
                            this._select(back);
                            focus();
                        } else this.close();
                    },
                    tab: key => {
                        const tabs = Object.keys(this._tabs).filter(name => this._enabled(name));
                        if (key === 'clips' ? !this._prefs.showClips : !tabs.length) return;
                        const current = tabs.indexOf(this._lastTab ?? 'Performance');
                        const next = (current + (key === 'next' ? 1 : -1) + tabs.length) % tabs.length;
                        this._select(key === 'clips' ? 'Clips' : tabs[next]);
                        if (key === 'clips')
                            this._page.navigate_focus(null, St.DirectionType.TAB_FORWARD, false);
                        else focus();
                    },
                });
            } catch { this._message('Could not start controller support.'); }
        }
        if (hadHint) this._layout();
    }

    _pinPanel() {
        if (!this._grab || this._floating) return;
        this._floating = true;
        this._pinned = false;
        this._controller?.destroy();
        this._controller = null;
        this._bindings.cancel();
        this._footer.hide();
        this._pinHint.show();
        this._motion.pin();
        pinAboveGames(this._root);
        Main.popModal(this._grab);
        this._grab = null;
    }

    _endExit() {
        this._closing?.destroy();
        this._closing = null;
    }

    close(animate = true) {
        if (this._warmup) GLib.Source.remove(this._warmup);
        this._warmup = 0;
        this._pendingDirection = null;
        this._loading = this._probing = null;
        this._controller?.destroy();
        this._controller = null;
        this._retirePage();
        if (this._grab) Main.popModal(this._grab);
        this._grab = null;
        this._endExit();
        if (animate && !this._floating && this._motion && motionEnabled()) {
            this._closing = this._root;
            this._motion.hide(() => this._endExit());
        } else this._root?.destroy();
        this._floating = false;
        this._motion = null;
        this._root = this._panel = this._page = null;
        this._draw = this._layout = null;
        this._syncHud();
        if (!this._pinned && !this._recorder) this._retire();
    }

    _save() {
        this._settings.set_string(PREFS, JSON.stringify(this._prefs));
        if (['HUD', 'Mini'].includes(this._tab)) this._draw?.();
    }

    _message(title) {
        if (!this._panel) return;
        this._notice.text = title;
        this._notice.visible = Boolean(title);
        this._layout();
    }

    _feedback(message) {
        if (this._dead || Main.sessionMode.isLocked || Main.sessionMode.isGreeter) return;
        if (this._panel) this._message(message);
        else Main.osdWindowManager.showAll(Gio.ThemedIcon.new('input-gaming-symbolic'), message, null, -1);
    }

    _activate(key) {
        if (key === 'openVoice') {
            if (this._prefs.showVoice && !this._panel) {
                this._tab = 'Voice';
                this.open();
            }
            return;
        }
        if (key === 'talk') {
            this._sessions.press();
            return;
        }
        if (key === 'discordMic' && this._sessions.talk?.client === 'Discord') {
            this._feedback('Turn off Discord push-to-talk first.');
            return;
        }
        if (key === 'saveReplay' || key === 'markReplay') {
            if (this._state !== 'recording' || !this._prefs.replay) {
                this._feedback('Start replay in GameHub first.');
            } else if (key === 'markReplay') {
                this._recorder.send('mark');
            } else if (!this._clipping) {
                this._clipping = true;
                this._recorder.send('clip');
                this._refresh();
            }
            return;
        }
        if (this._quick) return;
        this._quick = true;
        request(this._directory, ['voice', 'quick', key], data => {
            this._quick = false;
            if (this._dead) return;
            if (data.streams) this._blocks.observe(data.streams, data.streams.DiscordMic?.token);
            this._feedback(data.error || data.message);
        });
    }

    _retirePage() {
        this._bindings.leave();
        this._clips?.destroy();
        this._clips = null;
        this._voice?.destroy();
        this._voice = null;
        this._media?.destroy();
        this._media = null;
        this._loadingMedia = null;
    }

    // Import only the optional module. Player and mixer connections belong
    // exclusively to the visible Media page.
    async _prepareMedia() {
        if (this._MediaPage || this._importingMedia || this._mediaError) return;
        this._importingMedia = true;
        try {
            this._MediaPage = (await import('./media.js')).MediaPage;
        } catch (error) {
            this._mediaError = error;
        } finally {
            this._importingMedia = false;
        }
        if (this._loadingMedia) this._select('Media');
    }

    _openMedia() {
        if (!this._MediaPage && !this._mediaError) {
            this._loadingMedia = text(this._page, 'Loading media controls…', 'igo-muted');
            this._prepareMedia();
            return;
        }
        try {
            if (this._mediaError) throw this._mediaError;
            this._media = new this._MediaPage(this._page, this._layout,
                Boolean(this._recorder && this._prefs.desktop && !this._prefs.gameOnly));
            this._draw = () => this._media.refreshPosition();
        } catch (error) {
            this._page.destroy_all_children();
            text(this._page, 'Media controls unavailable. Check the shell extensions package.', 'igo-note');
            console.warn('GameHub media controls:', error.message);
        }
    }

    _enabled(name) {
        if (name === 'Mini') return this._prefs.showHUD;
        return this._prefs['show' + name] !== false;
    }

    _home() {
        if (this._lastTab && this._enabled(this._lastTab)) return this._lastTab;
        return tabs.find(([name]) => this._enabled(name))?.[0] ?? 'Options';
    }

    _visibility() {
        for (const [key, tab] of Object.entries(this._tabs)) tab.visible = this._enabled(key);
        this._nav.visible = Object.values(this._tabs).some(tab => tab.visible);
        this._keysButton.visible = this._prefs.showShortcuts;
        this._clipsButton.visible = this._prefs.showClips;
        this._pin.visible = this._prefs.showHUD;
    }

    _optionsPage() {
        const card = section(this._page, 'Options');
        card.add_style_class_name('igo-voice-card');
        button(card, 'Customize', () => this._select('Customize'), 'igo-button', true, 'preferences-system');
        if (this._prefs.showHUD)
            button(card, 'Pinned mini GameHub', () => this._select('Mini'), 'igo-button', true, 'view-pin');
        if (!this._prefs.showSharecast && !this._prefs.showOBS) return;
        const tools = section(this._page, 'Integrations');
        tools.add_style_class_name('igo-voice-card');
        if (this._prefs.showSharecast) {
            button(tools, 'Sharecast', () => this._select('Sharecast'), 'igo-button', true, 'network-transmit');
            const status = text(tools, '', 'igo-muted');
            this._draw = () => {
                status.text = 'Infinity Share and wireless displays   ·   ' + sharing(this._cast?.gameStatus);
            };
        }
        if (this._prefs.showOBS)
            button(tools, 'OBS replay buffer', () => this._select('OBS'), 'igo-button', true, 'media-record');
    }

    _customize() {
        const row = box(this._page, 'igo-inline');
        button(row, '‹ Options', () => this._select('Options'), 'igo-small');
        text(row, 'Customize', 'igo-section', true);
        const mini = button(row, 'Pinned mini GameHub', () => this._select('Mini'), 'igo-small');
        mini.visible = this._prefs.showHUD;
        const list = section(this._page, 'Visible components');
        for (const name of components) {
            const control = toggle(list, {HUD: 'HUD and pinned mini', OBS: 'OBS replay buffer'}[name] ?? name,
                this._prefs, 'show' + name, () => {
                    if (!this._prefs.showVoice) this._sessions.reset();
                    if (!this._prefs.showShortcuts) this._sessions.stop('talk');
                    if (!this._prefs.showHUD) this._pinned = false;
                    if (!this._prefs.showOBS) this._obs.disconnect();
                    if (!hasReading(this._prefs)) this._prefs.fps = true;
                    mini.visible = this._prefs.showHUD;
                    this._visibility();
                    this._bindings.sync();
                    this._save();
                    if (['Clips', 'Shortcuts'].includes(name)) this._syncController();
                    this._refresh();
                    this._layout();
                });
            if (name === 'Recording' && this._recorder) {
                control.can_focus = control.reactive = false;
                control.opacity = 110;
                text(list, 'Stop capture to hide Recording.', 'igo-note');
            }
        }
        text(this._page, 'Hidden actions keep their assigned keys. Sharecast sessions continue.', 'igo-muted');
    }

    _select(name) {
        if (!this._enabled(name)) return;
        const previous = this._tab;
        this._retirePage();
        this._tab = name;
        if (this._tabs[name]) this._lastTab = name;
        this._page.destroy_all_children();
        this._draw = null;
        this._notice.hide();
        for (const [key, btn] of Object.entries(this._tabs))
            btn.set_style_class_name(key === name ? 'igo-tab igo-active' : 'igo-tab');
        if (name === 'Options') this._optionsPage();
        if (name === 'Customize') this._customize();
        if (name === 'Mini') {
            button(this._page, '‹ Customize', () => this._select('Customize'), 'igo-small');
            this._hudSettings();
        }
        if (name === 'Sharecast')
            this._draw = sharePage(this._page, this._cast, () => this.close(false), () => this._select(name));
        if (name === 'OBS') this._draw = this._obs.page(this._page);
        if (name === 'Clips')
            this._clips = new ClipsPage(this._page, this._directory, this._layout,
                () => this.close(), title => this._message(title));
        if (name === 'Shortcuts') {
            const controller = box(this._page, 'igo-card', true);
            toggle(controller, 'Gamepad navigation', this._prefs, 'controller', () => {
                this._save();
                this._syncController();
            });
            text(controller, 'Only while open. Your game may also receive these inputs.', 'igo-muted');
            this._bindings.page(this._page, key => {
                if (key === 'talk') this._sessions.stop('talk');
                this._save();
            }, title => this._message(title));
        }
        if (name === 'Performance') this._performance();
        if (name === 'Recording') this._recording();
        if (name === 'LSFG') this._lsfg();
        if (name === 'HUD') this._hudSettings();
        if (name === 'Media') this._openMedia();
        if (name === 'Voice') {
            this._voice = new VoicePage(this._page, this._directory, this._window?.get_pid() ?? 0,
                this._blocks, this._voiceClient, client => { this._voiceClient = client; }, this._layout, () => this.close(),
                this._sessions, this._prefs.showShortcuts ? () => this._select('Shortcuts') : null, this._prefs.showMedia);
            if (this._recorder && this._prefs.desktop && !this._prefs.gameOnly)
                text(this._page, 'Desktop audio may include voice chat.', 'igo-note');
        }
        this._refresh();
        this._layout();
        if (previous !== name && this._grab) {
            const order = [...Object.keys(this._tabs), 'Clips', 'Shortcuts', 'Options', 'Customize', 'Mini', 'Sharecast', 'OBS'];
            this._pendingDirection = order.indexOf(name) < order.indexOf(previous) ? -1 : 1;
        }
        // An early click or reopening on the last tab can beat warmup.
        // Show a loading hint only for slow checks, then reveal real controls once.
        const waiting = (name === 'Recording' && !this._caps) ||
            (name === 'LSFG' && !this._profile) || this._loadingMedia;
        if (waiting && motionEnabled()) {
            this._pendingDirection ??= 0;
            this._page.remove_all_transitions();
            this._page.translation_x = 0;
            this._page.opacity = 0;
            this._page.ease({opacity: 255, delay: 150, duration: 100});
        } else if (this._pendingDirection != null) {
            revealTab(this._page, this._pendingDirection);
            this._pendingDirection = null;
        }
    }

    _refresh() {
        const time = now();
        if (this._panel) {
            this._options.set_style_class_name(this._prefs.showSharecast && this._cast?.gameStatus
                ? 'igo-small igo-active' : 'igo-small');
            this._clock.text = formattedTime((time - this._session) / 1000);
            this._draw?.();
            const active = this._state === 'recording';
            const paused = this._state === 'paused';
            this._recordDot.visible = active || paused;
            this._camera.visible = !this._recordDot.visible;
            this._recordDot.set_style_class_name(paused ? 'igo-record-dot igo-paused' : 'igo-record-dot');
            this._tabs.Recording.accessible_name = active && this._prefs.replay ? 'Replay active' :
                active ? 'Recording in progress' :
                paused ? 'Recording paused' : 'Recording';
            // Keep stop and pause reachable from any tab during capture.
            this._record.visible = Boolean(this._recorder) || (this._tab === 'Recording' &&
                Boolean(this._caps?.encoders?.[this._prefs.encoder]));
            this._footer.visible = !this._floating && (this._nav.visible || this._record.visible || active || paused);
            this._record.reactive = this._record.can_focus = Boolean(this._recorder ||
                !this._prefs.gameOnly || this._caps?.gameToken);
            this._record.opacity = this._record.reactive ? 255 : 120;
            this._record.label = this._recordLabel();
            this._record.accessible_name = this._recorder ? this._record.label :
                this._prefs.replay ? 'Start replay' : 'Start recording';
            this._record.set_style_class_name(this._recorder ? 'igo-primary igo-stop' : 'igo-primary');
            this._pause.visible = active || paused;
            this._pause.label = this._pause.accessible_name = this._prefs.replay ?
                (this._clipping ? 'Saving…' : 'Save clip') : paused ? 'Resume' : 'Pause';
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
        const root = this._root;
        this._probing = root;
        const pid = this._window?.get_pid() ?? 0;
        request(this._directory, ['record', 'probe', pid], info => {
            if (this._dead || this._root !== root) return;
            this._probing = null;
            if (pid !== (this._window?.get_pid() ?? 0)) {
                if (this._panel && this._tab === 'Recording') this._probe();
                return;
            }
            this._caps = info;
            if (this._tab === 'Recording') this._select('Recording');
        });
    }

    _recording() {
        if (!this._caps) {
            text(this._page, 'Checking recording encoders…', 'igo-section');
            this._probe();
            return;
        }
        if (this._prefs.showOBS) this._draw = this._obs.page(this._page, true);
        const {encoders, error, free, folder} = this._caps;
        if (error || !Object.keys(encoders).length) {
            text(this._page, error || 'No supported video encoder was found.', 'igo-section');
            return;
        }
        const prefs = this._prefs;
        if (!Object.hasOwn(encoders, prefs.encoder)) prefs.encoder = Object.keys(encoders)[0];
        if (prefs.encoder.includes('av1')) prefs.container = 'mkv';
        const video = section(this._page, 'Video capture');
        const choices = [
            ['Instant replay', 'replay', replays],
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
            if (key === 'container' && (prefs.replay || prefs.encoder.includes('av1'))) {
                const row = box(video, 'igo-row');
                text(row, label, '', true);
                text(row, prefs.replay ? 'MKV for replay' : 'MKV for AV1', 'igo-muted');
            } else {
                option(video, label, list, prefs, key, sync);
            }
        }
        const audio = section(this._page, 'Audio sources   ·   Separate tracks');
        const isolated = toggle(audio, 'Game audio only', prefs, 'gameOnly', sync);
        if (!this._caps.gameToken) {
            isolated.reactive = isolated.can_focus = prefs.gameOnly;
            isolated.opacity = isolated.reactive ? 255 : 120;
            text(audio, 'Reopen over a game with one active playback stream.', 'igo-muted');
        }
        if (!prefs.gameOnly) {
            toggle(audio, 'Desktop audio', prefs, 'desktop', () => this._save());
            toggle(audio, 'Microphone', prefs, 'mic', () => this._save());
        } else {
            text(audio, 'Excludes other apps and the mic. In-game chat may still be audible.', 'igo-note');
        }
        if (prefs.replay && prefs.showVoice)
            toggle(audio, 'Bookmark push-to-talk and auto mix activity', prefs, 'autoMarks', () => this._save());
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
        const estimate = prefs.replay ? Math.round(prefs.bitrate * prefs.replay / 8) + ' MB buffer' :
            (prefs.bitrate * .45).toFixed(1) + ' GB / hour';
        const hint = prefs.replay ? 'Stop discards unsaved replay' : 'Select the source in GNOME';
        text(this._page, '≈ ' + estimate + '   ·   ' + Math.floor(free / 1e9) + ' GB free   ·   ' + hint, 'igo-muted');
    }

    _recordLabel() {
        if (this._state === 'selecting') return 'Cancel selection';
        if (this._state === 'saving') return this._prefs.replay ? 'Stopping…' : 'Saving…';
        if (!this._recorder) return this._prefs.replay ? '◉   Start replay' : '◉   Start recording';
        const elapsed = this._recordTime + (this._state === 'recording' ? now() - this._since : 0);
        return '■   Stop   ' + formattedTime(Math.min(elapsed / 1000, this._prefs.replay || Infinity));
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
        const {replay, fpsLimit, source, size, encoder, bitrate, container, desktop, mic} = this._prefs;
        const {gameOnly} = this._prefs;
        const {gamePid, gameToken} = this._caps;
        if (gameOnly && (!gameToken || gamePid !== this._window?.get_pid())) {
            this._message('Reopen GameHub over the game to check its audio.');
            return;
        }
        const options = {replay, fps: fpsLimit, source, size, encoder, bitrate, gameOnly, gamePid, gameToken,
            desktop: !gameOnly && desktop, mic: !gameOnly && mic,
            container: replay ? 'mkv' : container, autoMarks: this._prefs.autoMarks};
        this._clipping = false;
        this._recordTime = 0;
        this._state = 'selecting';
        let outcome;
        try {
            this._recorder = new Worker(this._directory, ['record', JSON.stringify(options)], data => {
                if (this._dead) return;
                if (data.bookmarked) {
                    this._feedback('Replay marked. Save a clip to keep it.');
                    return;
                }
                if (data.clip || data.clipError) {
                    this._clipping = false;
                    if (data.clip) this._clips?.load(0);
                    this._feedback(data.clipError || 'Replay saved in InfinityOS');
                    this._refresh();
                    return;
                }
                if (this._state === 'recording') this._recordTime += now() - this._since;
                this._since = now();
                this._state = data.state;
                if (data.path || data.error || data.state === 'stopped') outcome = data;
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
                if (outcome?.state === 'stopped') return;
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
        const pair = parent => {
            const row = box(parent, 'igo-inline');
            return [0, 1].map(() => box(row, '', true, {x_expand: true, width: 248 * scale()}));
        };
        const [direction, size] = pair(layout);
        toggle(direction, 'Vertical layout', this._prefs, 'vertical', () => this._save());
        toggle(size, 'Compact size', this._prefs, 'compact', () => this._save());
        const metrics = section(this._page, 'Visible metrics');
        const update = () => {
            const empty = !hasReading(this._prefs);
            if (empty) this._prefs.fps = true;
            this._save();
            this._select(this._tab);
            if (empty) this._message('Keep at least one metric visible. Window FPS restored.');
        };
        const columns = pair(metrics);
        fields.forEach(([key, title], index) => {
            toggle(columns[index % 2], title, this._prefs, key, update);
        });
        if (this._prefs.showVoice)
            option(metrics, 'Local mic status', micClients, this._prefs, 'micStatus', update);
        if (this._prefs.showSharecast)
            toggle(metrics, 'Sharing and viewers', this._prefs, 'shareStatus', update);
        const preview = box(this._page, 'igo-card igo-screen');
        preview.visible = fields.some(([key]) => this._prefs[key]);
        const labels = fields.map(([key, title]) => {
            const col = box(preview, 'igo-chip', true, {x_expand: true});
            text(col, title, 'igo-muted');
            return [key, col, text(col, '—', 'igo-hardware')];
        });
        this._draw = () => {
            for (const [key, col, label] of labels) {
                col.visible = this._prefs[key];
                reading(label, this._history.samples.at(-1) ?? this._sensors, key);
            }
        };
        if (this._prefs.pad)
            text(this._page, 'Gamepad charge comes from UPower. Low batteries take priority.', 'igo-muted');
        text(this._page, 'Ctrl + Shift + G opens the panel. Esc returns to your game.', 'igo-muted');
    }

    _watchMic(visible) {
        this._micWorker?.send('stop');
        this._micWorker = this._micState = null;
        const client = this._prefs.micStatus;
        if (!visible || !this._pinned || !this._prefs.showVoice || client === 'off' ||
            Main.overview.visible || Main.sessionMode.isLocked || Main.sessionMode.isGreeter) return;
        try {
            const worker = new Worker(this._directory, ['voice', 0], data => {
                if (this._micWorker !== worker) return;
                const mic = data.streams?.[client + 'Mic'];
                this._micState = mic?.token ? {mute: mic.mute, time: now()} : null;
                this._paintHud();
            }, () => {
                if (this._micWorker === worker) this._micWorker = this._micState = null;
            });
            this._micWorker = worker;
        } catch { /* Leave unverified state blank. */ }
    }

    _syncHud() {
        this._watchMic(false);
        this._hud?.destroy();
        this._hud = null;
        if (this._dead || this._panel || (!this._recorder && !this._pinned) ||
            Main.sessionMode.isLocked || Main.sessionMode.isGreeter || Main.layoutManager.screenShieldGroup.visible) return;
        const m = this._monitor;
        const hud = chrome(new St.Widget({layout_manager: new Clutter.BinLayout()}));
        this._hud = hud;
        glass(hud, 17);
        const vertical = this._prefs.vertical && this._pinned;
        const strip = box(hud, 'igo-hud', vertical, {x_expand: true, y_expand: true,
            style: 'background-color: rgba(15, 14, 28, ' + this._prefs.opacity / 100 + ');',
        });
        this._readings = [];
        const column = (key, caption, style) => {
            const cell = box(strip, 'igo-cell', true, {x_expand: true, y_expand: vertical, y_align: center});
            if (this._readings.length && !vertical) cell.add_style_class_name('igo-divider');
            text(cell, caption, style);
            this._readings.push([key, text(cell, '—', 'igo-hardware')]);
        };
        if (this._pinned) {
            for (const [key, title] of fields) {
                if (this._prefs[key]) column(key, title, {gpu: 'igo-blue', cpu: 'igo-green'}[key] ?? 'igo-purple');
            }
            if (this._prefs.showVoice && this._prefs.micStatus !== 'off')
                column('mic', this._prefs.micStatus + ' mic', 'igo-green');
            if (this._prefs.showSharecast && this._prefs.shareStatus)
                column('share', 'Sharecast', 'igo-peach');
        }
        if (this._recorder) column('record', this._prefs.replay ? '●  Replay' : '●  Capture', 'igo-red');
        this._paintHud();
        const pos = this._prefs.position;
        const margin = 24 * scale();
        const n = this._readings.length;
        const w = (vertical ? 164 : n * 157) * scale();
        const h = (vertical ? 16 + n * 52 : 68) * scale();
        const factor = Math.min(this._prefs.compact && this._pinned ? .8 : 1,
            (m.width - margin * 2) / w, (m.height - margin * 2) / h);
        const width = Math.ceil(w * factor);
        const height = Math.ceil(h * factor);
        hud.set_size(w, h);
        hud.set_scale(factor, factor);
        if (Main.overview.visible) hud.hide();
        pinAboveGames(hud);
        this._watchMic(hud.visible);
        hud.set_position(m.x + Math.round(pos[1] === 'c' ? (m.width - width) / 2 :
            pos[1] === 'l' ? margin : m.width - margin - width),
        m.y + (pos[0] === 't' ? margin : m.height - margin - height));
    }

    _paintHud() {
        const sample = this._history.samples.at(-1) ?? this._sensors;
        for (const [key, label] of this._readings) {
            if (key === 'record' && this._state === 'selecting') {
                label.text = this._prefs.source === 'window' ? 'Pick window' : 'Pick display';
                continue;
            }
            if (key === 'record')
                label.text = this._recordLabel().replace('■   Stop   ', this._state === 'paused' ? 'Paused ' : '');
            else if (key === 'mic')
                label.text = !this._micState || now() - this._micState.time > 7500 ? '—' :
                    this._micState.mute ? 'Blocked' : 'Not blocked';
            else if (key === 'share') label.text = sharing(this._cast?.gameStatus);
            else reading(label, sample, key);
        }
    }
}
