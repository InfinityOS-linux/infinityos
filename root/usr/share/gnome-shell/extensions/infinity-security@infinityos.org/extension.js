import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Graphene from 'gi://Graphene';
import St from 'gi://St';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const MARGIN_RIGHT = 0;           // The 140px slot already centres the shield ~70px from the edge
const MARGIN_BOTTOM = 24;
const SPINNER_DURATION_MS = 950;
const SPINNER_FALLBACK_INTERVAL_MS = 50;
const SPINNER_FALLBACK_STEP_DEG = 24;

const ANIMATE_IN_MS = 360;
const ANIMATE_OUT_MS = 260;
const WIDGET_SLOT_WIDTH = 140;        // Fits "Skanowanie (100%)" / "Wykryto zagrożenie" without moving the shield

const DIM_IDLE_DELAY_MS = 6000;
const DIM_SLOW_DURATION_MS = 18000;
const DIM_UNDIM_DURATION_MS = 280;
const DIM_VEIL_MAX_OPACITY = 185;     // ~72% dark veil so display stays gently lit without glare
const DIM_WIDGET_OPACITY = 165;       // Keep Scanning (XX%) softly readable while dimmed
const SESSION_INHIBIT_FLAGS = 4 | 8;  // GSM_INHIBIT_SUSPEND (4) | GSM_INHIBIT_IDLE (8)

export default class InfinitySecurityExtension extends Extension {
    enable() {
        this._wasLocked = false;
        this._notifiedThreatCount = 0;
        this._lastState = null;
        this._spinnerAngle = 0;
        this._spinnerTimerId = 0;
        this._spinnerRunning = false;
        this._lockPollId = 0;

        this._dimIdleTimerId = 0;
        this._stageCaptureId = 0;
        this._stageSizeId = 0;
        this._dimActive = false;
        this._isDimmed = false;

        this._inhibitorCookie = 0;
        this._inhibitPending = false;
        this._wantInhibit = false;

        this._securityDir = GLib.build_filenamev([GLib.get_user_cache_dir(), 'infinityos', 'security']);
        this._statePath = GLib.build_filenamev([this._securityDir, 'state.json']);
        GLib.mkdir_with_parents(this._securityDir, 0o700);

        this._shieldGIcon = Gio.icon_new_for_string(`${this.path}/icons/infinity-shield-symbolic.svg`);
        this._alertGIcon = Gio.icon_new_for_string(`${this.path}/icons/infinity-shield-alert-symbolic.svg`);
        this._spinnerGIcon = Gio.icon_new_for_string(`${this.path}/icons/infinity-shield-spinner-symbolic.svg`);

        this._buildActor();
        this._bindThemeContrast();

        const dirFile = Gio.File.new_for_path(this._securityDir);
        this._fileMonitor = dirFile.monitor_directory(Gio.FileMonitorFlags.NONE, null);
        this._fileMonitorId = this._fileMonitor.connect('changed', (_mon, file, otherFile) => {
            const name = file?.get_basename?.();
            const other = otherFile?.get_basename?.();
            if (!name || name === 'state.json' || other === 'state.json')
                this._refreshState();
        });

        this._sessionModeId = Main.sessionMode.connect('updated', () => this._onSessionStateChanged());
        this._monitorsChangedId = Main.layoutManager.connect('monitors-changed', () => this._reposition());
        if (Main.screenShield) {
            this._shieldActiveId = Main.screenShield.connect('active-changed', () => this._onSessionStateChanged());
            this._shieldLockId = Main.screenShield.connect('locked-changed', () => this._onSessionStateChanged());
        }

        try {
            const flags = (Gio.SubprocessFlags.STDOUT_SILENCE ?? 0) | (Gio.SubprocessFlags.STDERR_SILENCE ?? 0);
            Gio.Subprocess.new(
                ['systemctl', '--user', 'start', 'infinity-security-monitor.service'],
                flags
            );
        } catch (error) {
            console.warn(`Could not start Infinity OS security monitor: ${error}`);
        }

        this._refreshState();
        this._onSessionStateChanged();
    }

    _hostGroup() {
        return Main.layoutManager?.uiGroup ?? Main.layoutManager?.screenShieldGroup ?? null;
    }

    _bindThemeContrast() {
        try {
            if (!Gio.Settings)
                return;
            this._desktopSettings = new Gio.Settings({schema_id: 'org.gnome.desktop.interface'});
            const syncContrast = () => {
                if (!this._widget)
                    return;
                if (this._desktopSettings.get_string('color-scheme') === 'prefer-dark')
                    this._widget.remove_style_class_name('infinity-light-unlock');
                else
                    this._widget.add_style_class_name('infinity-light-unlock');
            };
            this._colorSchemeId = this._desktopSettings.connect('changed::color-scheme', syncContrast);
            syncContrast();
        } catch (_err) {
            this._desktopSettings = null;
        }
    }

    _buildActor() {
        this._widget = new St.BoxLayout({
            style_class: 'infinity-lockscreen-security',
            orientation: Clutter.Orientation.VERTICAL,
            x_align: Clutter.ActorAlign.CENTER,
            pivot_point: new Graphene.Point({x: 0.5, y: 0.5}),
            reactive: false,
            can_focus: false,
            visible: false,
            opacity: 0,
        });

        const iconStack = new St.Widget({
            style_class: 'infinity-lockscreen-shield-stack',
            layout_manager: new Clutter.BinLayout(),
            x_align: Clutter.ActorAlign.CENTER,
        });

        this._shieldIcon = new St.Icon({
            gicon: this._shieldGIcon,
            style_class: 'infinity-lockscreen-shield-icon',
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        });
        iconStack.add_child(this._shieldIcon);

        this._spinnerBadge = new St.Bin({
            style_class: 'infinity-lockscreen-spinner-badge',
            x_align: Clutter.ActorAlign.END,
            y_align: Clutter.ActorAlign.END,
            visible: false,
        });
        this._spinnerIcon = new St.Icon({
            gicon: this._spinnerGIcon,
            style_class: 'infinity-lockscreen-spinner-icon',
            pivot_point: new Graphene.Point({x: 0.5, y: 0.5}),
        });
        this._spinnerBadge.set_child(this._spinnerIcon);
        iconStack.add_child(this._spinnerBadge);

        this._label = new St.Label({
            style_class: 'infinity-lockscreen-security-label',
            text: this._tr('Secured'),
            x_align: Clutter.ActorAlign.CENTER,
        });

        this._widget.add_child(iconStack);
        this._widget.add_child(this._label);
        this._allocId = this._widget.connect('notify::size', () => this._reposition());

        const host = this._hostGroup();
        if (host)
            host.add_child(this._widget);
    }

    _easeActor(actor, params) {
        if (!actor)
            return;
        if (typeof actor.ease === 'function') {
            actor.ease(params);
            return;
        }
        for (const key of ['opacity', 'translation_x', 'translation_y', 'scale_x', 'scale_y']) {
            if (key in params)
                actor[key] = params[key];
        }
        params.onComplete?.();
    }

    _isPolish() {
        const langs = GLib.get_language_names?.() ?? [];
        return (langs[0] ?? '').split(/[_.@-]/)[0] === 'pl';
    }

    _tr(text) {
        if (!this._isPolish())
            return text;
        const map = {
            'Secured': 'Zabezpieczono',
            'Scanning': 'Skanowanie',
            'Threat found': 'Wykryto zagrożenie',
            'Security alert': 'Alert bezpieczeństwa',
            'Threats were detected during lock-screen scan. Open InfinityConfig → Security to review.':
                'Wykryto zagrożenia podczas skanowania na ekranie blokady. Otwórz InfinityConfig → Bezpieczeństwo.',
        };
        return map[text] ?? text;
    }

    _isLockscreenActive() {
        const mode = Main.sessionMode?.currentMode;
        if (mode === 'unlock-dialog' || mode === 'greeter' || mode === 'gdm')
            return true;
        if (Main.sessionMode?.isLocked)
            return true;
        if (Main.screenShield?.locked)
            return true;
        if (typeof Main.screenShield?.isLocked === 'function' && Main.screenShield.isLocked())
            return true;
        return false;
    }

    _animateInWidget() {
        if (!this._widget)
            return;
        this._animatingOut = false;
        this._widget.remove_all_transitions?.();
        const wasHidden = !this._widget.visible || this._widget.opacity === 0;
        this._widget.visible = true;
        this._reposition();
        if (wasHidden) {
            this._widget.opacity = 0;
            this._widget.translation_y = 12;
            this._widget.scale_x = 0.92;
            this._widget.scale_y = 0.92;
        }
        this._easeActor(this._widget, {
            opacity: this._isDimmed ? DIM_WIDGET_OPACITY : 255,
            translation_y: 0,
            scale_x: 1,
            scale_y: 1,
            duration: ANIMATE_IN_MS,
            mode: Clutter.AnimationMode?.EASE_OUT_CUBIC ?? 1,
        });
    }

    _animateOutWidget() {
        if (!this._widget)
            return;
        this._widget.remove_all_transitions?.();
        if (!this._widget.visible) {
            this._animatingOut = false;
            return;
        }
        this._animatingOut = true;
        this._easeActor(this._widget, {
            opacity: 0,
            translation_y: 10,
            scale_x: 0.92,
            scale_y: 0.92,
            duration: ANIMATE_OUT_MS,
            mode: Clutter.AnimationMode?.EASE_IN_CUBIC ?? 2,
            onComplete: () => {
                this._animatingOut = false;
                if (!this._isLockscreenActive() && this._widget) {
                    this._widget.visible = false;
                    this._widget.translation_y = 0;
                    this._widget.scale_x = 1;
                    this._widget.scale_y = 1;
                    this._stopSpinner();
                }
            },
        });
    }

    _startLockPoll() {
        if (this._lockPollId || !GLib.timeout_add_seconds)
            return;
        this._lockPollId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 2, () => {
            if (!this._isLockscreenActive()) {
                this._lockPollId = 0;
                return GLib.SOURCE_REMOVE;
            }
            this._refreshState();
            return GLib.SOURCE_CONTINUE;
        });
    }

    _stopLockPoll() {
        if (this._lockPollId) {
            GLib.Source.remove(this._lockPollId);
            this._lockPollId = 0;
        }
    }

    _onSessionStateChanged() {
        const locked = this._isLockscreenActive();
        if (locked !== this._wasLocked) {
            this._wasLocked = locked;
            this._notifyMonitor(locked ? 'lock' : 'unlock');
            if (locked) {
                this._startLockPoll();
                this._refreshState();
                this._animateInWidget();
            } else {
                this._stopLockPoll();
                this._syncPowerAndDimming(false);
                this._stopSpinner();
                this._animateOutWidget();
                try {
                    Gio.Subprocess.new(['/usr/libexec/infinityos-review-threats'], Gio.SubprocessFlags.NONE);
                } catch (error) {
                    console.warn(`Could not open InfinityOS security review: ${error}`);
                }
                this._maybeNotifyUnlockedThreats();
            }
        } else if (locked) {
            this._reposition();
        }
    }

    _notifyMonitor(command) {
        const runtime = GLib.getenv('XDG_RUNTIME_DIR');
        if (!runtime)
            return;
        const sockPath = GLib.build_filenamev([runtime, 'infinityos-security.sock']);
        if (!GLib.file_test(sockPath, GLib.FileTest.EXISTS))
            return;
        try {
            const address = Gio.UnixSocketAddress.new(sockPath);
            const client = new Gio.SocketClient();
            client.connect_async(address, null, (source, res) => {
                try {
                    const conn = source.connect_finish(res);
                    const out = conn.get_output_stream();
                    const payload = `${JSON.stringify({command})}\n`;
                    out.write_all(new TextEncoder().encode(payload), null);
                    conn.close(null);
                } catch (_err) {
                    // Monitor daemon also listens to ScreenSaver and login1 D-Bus signals
                }
            });
        } catch (_err) {
            // Ignore transient socket errors
        }
    }

    _readState() {
        try {
            const [ok, bytes] = GLib.file_get_contents(this._statePath);
            if (!ok || !bytes || bytes.length === 0)
                return this._lastState;
            const parsed = JSON.parse(new TextDecoder().decode(bytes));
            if (parsed && typeof parsed === 'object') {
                this._lastState = parsed;
                return parsed;
            }
        } catch (_err) {
            if (GLib.file_test?.(this._statePath, GLib.FileTest.EXISTS))
                return this._lastState;
        }
        return this._lastState;
    }

    _computePercent(state) {
        if (Number.isFinite(Number(state.percent)))
            return Math.min(100, Math.max(0, Math.floor(Number(state.percent))));
        const total = Number(state.total_files ?? 0);
        const scanned = Number(state.scanned_files ?? 0);
        if (total > 0)
            return Math.min(100, Math.max(0, Math.floor((scanned * 100) / total)));
        return 0;
    }

    _refreshState() {
        const state = this._readState() ?? {};
        const locked = this._isLockscreenActive();
        const scanning = Boolean((state.lockscreen_scanning || state.manual_scanning) && !state.paused);
        const threats = Number(state.threats_count ?? 0);
        this._latestThreatsCount = threats;

        if (!this._widget || !this._label || !this._shieldIcon || !this._spinnerBadge)
            return;

        if (scanning && locked) {
            const pctStr = String(this._computePercent(state));
            this._shieldIcon.gicon = this._shieldGIcon;
            this._shieldIcon.remove_style_class_name('infinity-lockscreen-shield-alert');
            this._label.text = `${this._tr('Scanning')} (${pctStr}%)`;
            this._spinnerBadge.visible = true;
            this._startSpinner();
            this._syncPowerAndDimming(true);
        } else {
            this._syncPowerAndDimming(false);
            this._stopSpinner();
            if (threats > 0) {
                this._shieldIcon.gicon = this._alertGIcon;
                this._shieldIcon.add_style_class_name('infinity-lockscreen-shield-alert');
                this._label.text = this._tr('Threat found');
            } else {
                this._shieldIcon.gicon = this._shieldGIcon;
                this._shieldIcon.remove_style_class_name('infinity-lockscreen-shield-alert');
                this._label.text = this._tr('Secured');
            }
        }
        if (locked)
            this._reposition();
        else if (this._widget.visible && !this._animatingOut)
            this._animateOutWidget();
    }

    _syncPowerAndDimming(active) {
        this._syncSessionInhibitor(active);
        this._syncSlowDimming(active);
    }

    _syncSessionInhibitor(shouldInhibit) {
        this._wantInhibit = Boolean(shouldInhibit);
        const bus = Gio.DBus?.session;
        if (!bus)
            return;

        if (this._wantInhibit) {
            if (this._inhibitorCookie || this._inhibitPending)
                return;
            this._inhibitPending = true;
            try {
                bus.call(
                    'org.gnome.SessionManager',
                    '/org/gnome/SessionManager',
                    'org.gnome.SessionManager',
                    'Inhibit',
                    new GLib.Variant('(susu)', [
                        'infinity-security',
                        0,
                        'Scanning files during lock screen',
                        SESSION_INHIBIT_FLAGS,
                    ]),
                    new GLib.VariantType('(u)'),
                    Gio.DBusCallFlags.NONE,
                    2000,
                    null,
                    (conn, res) => {
                        this._inhibitPending = false;
                        try {
                            const reply = conn.call_finish(res);
                            const [cookie] = reply.deepUnpack();
                            if (this._wantInhibit && cookie) {
                                this._inhibitorCookie = cookie;
                            } else if (cookie) {
                                conn.call(
                                    'org.gnome.SessionManager',
                                    '/org/gnome/SessionManager',
                                    'org.gnome.SessionManager',
                                    'Uninhibit',
                                    new GLib.Variant('(u)', [cookie]),
                                    null,
                                    Gio.DBusCallFlags.NONE,
                                    2000,
                                    null,
                                    null
                                );
                            }
                        } catch (_err) {
                            // SessionManager unavailable in headless test environments
                        }
                    }
                );
            } catch (_err) {
                this._inhibitPending = false;
            }
        } else if (this._inhibitorCookie) {
            const cookie = this._inhibitorCookie;
            this._inhibitorCookie = 0;
            try {
                bus.call(
                    'org.gnome.SessionManager',
                    '/org/gnome/SessionManager',
                    'org.gnome.SessionManager',
                    'Uninhibit',
                    new GLib.Variant('(u)', [cookie]),
                    null,
                    Gio.DBusCallFlags.NONE,
                    2000,
                    null,
                    null
                );
            } catch (_err) {
                // Ignore teardown D-Bus errors
            }
        }
    }

    _syncSlowDimming(active) {
        if (active === this._dimActive)
            return;
        this._dimActive = active;

        if (active) {
            this._ensureDimVeil();
            if (typeof global !== 'undefined' && global.stage?.connect && !this._stageCaptureId) {
                this._stageCaptureId = global.stage.connect('captured-event', (_stage, event) => {
                    return this._onLockStageEvent(event);
                });
            }
            this._scheduleSlowDim();
        } else {
            this._clearDimTimer();
            this._disconnectStageEvents();
            this._isDimmed = false;
            if (this._dimVeil) {
                const veil = this._dimVeil;
                this._dimVeil = null;
                veil.remove_all_transitions?.();
                this._easeActor(veil, {
                    opacity: 0,
                    duration: 240,
                    mode: Clutter.AnimationMode?.EASE_OUT_QUAD ?? 1,
                    onComplete: () => veil.destroy(),
                });
            }
            if (this._widget && this._isLockscreenActive() && this._widget.visible) {
                this._easeActor(this._widget, {
                    opacity: 255,
                    duration: 240,
                    mode: Clutter.AnimationMode?.EASE_OUT_QUAD ?? 1,
                });
            }
        }
    }

    _ensureDimVeil() {
        if (this._dimVeil)
            return;
        const host = this._hostGroup();
        if (!host)
            return;
        const width = global?.stage?.width ?? Main.layoutManager?.primaryMonitor?.width ?? 1920;
        const height = global?.stage?.height ?? Main.layoutManager?.primaryMonitor?.height ?? 1080;
        this._dimVeil = new St.Widget({
            style_class: 'infinity-lockscreen-dim-veil',
            style: 'background-color: #000000;',
            reactive: false,
            can_focus: false,
            x: 0,
            y: 0,
            width,
            height,
            opacity: 0,
        });
        host.add_child(this._dimVeil);
        if (this._widget && this._widget.get_parent?.() === host && host.set_child_below_sibling)
            host.set_child_below_sibling(this._dimVeil, this._widget);

        if (typeof global !== 'undefined' && global.stage?.connect && !this._stageSizeId) {
            this._stageSizeId = global.stage.connect('notify::size', () => {
                this._dimVeil?.set_size?.(global.stage.width, global.stage.height);
            });
        }
    }

    _onLockStageEvent(event) {
        const type = event?.type?.();
        const E = Clutter.EventType ?? {};
        if (type === E.MOTION || type === E.BUTTON_PRESS || type === E.KEY_PRESS ||
            type === E.TOUCH_BEGIN || type === E.TOUCH_UPDATE || type === E.SCROLL) {
            this._undimAndRestartIdle();
        }
        return Clutter.EVENT_PROPAGATE ?? false;
    }

    _undimAndRestartIdle() {
        if (!this._dimActive)
            return;
        this._clearDimTimer();
        if (this._dimVeil && (this._isDimmed || this._dimVeil.opacity > 0)) {
            this._isDimmed = false;
            this._dimVeil.remove_all_transitions?.();
            this._easeActor(this._dimVeil, {
                opacity: 0,
                duration: DIM_UNDIM_DURATION_MS,
                mode: Clutter.AnimationMode?.EASE_OUT_QUAD ?? 1,
            });
            if (this._widget && this._widget.visible) {
                this._easeActor(this._widget, {
                    opacity: 255,
                    duration: DIM_UNDIM_DURATION_MS,
                    mode: Clutter.AnimationMode?.EASE_OUT_QUAD ?? 1,
                });
            }
        }
        this._scheduleSlowDim();
    }

    _scheduleSlowDim() {
        this._clearDimTimer();
        if (!this._dimActive)
            return;
        this._dimIdleTimerId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, DIM_IDLE_DELAY_MS, () => {
            this._dimIdleTimerId = 0;
            if (!this._dimActive || !this._isLockscreenActive() || !this._dimVeil)
                return GLib.SOURCE_REMOVE;
            this._isDimmed = true;
            this._dimVeil.remove_all_transitions?.();
            this._easeActor(this._dimVeil, {
                opacity: DIM_VEIL_MAX_OPACITY,
                duration: DIM_SLOW_DURATION_MS,
                mode: Clutter.AnimationMode?.EASE_IN_OUT_SINE ?? 1,
            });
            if (this._widget && this._widget.visible) {
                this._easeActor(this._widget, {
                    opacity: DIM_WIDGET_OPACITY,
                    duration: DIM_SLOW_DURATION_MS,
                    mode: Clutter.AnimationMode?.EASE_IN_OUT_SINE ?? 1,
                });
            }
            return GLib.SOURCE_REMOVE;
        });
    }

    _clearDimTimer() {
        if (this._dimIdleTimerId) {
            GLib.Source.remove(this._dimIdleTimerId);
            this._dimIdleTimerId = 0;
        }
    }

    _disconnectStageEvents() {
        if (typeof global !== 'undefined' && global.stage?.disconnect) {
            if (this._stageCaptureId) {
                global.stage.disconnect(this._stageCaptureId);
                this._stageCaptureId = 0;
            }
            if (this._stageSizeId) {
                global.stage.disconnect(this._stageSizeId);
                this._stageSizeId = 0;
            }
        }
    }

    _maybeNotifyUnlockedThreats() {
        const threats = Number(this._latestThreatsCount ?? 0);
        if (threats > 0 && threats !== this._notifiedThreatCount) {
            this._notifiedThreatCount = threats;
            try {
                Main.notify(
                    this._tr('Security alert'),
                    this._tr('Threats were detected during lock-screen scan. Open InfinityConfig → Security to review.')
                );
            } catch (_err) {
                // Ignore if messageTray is unavailable
            }
        } else if (threats === 0) {
            this._notifiedThreatCount = 0;
        }
    }

    _startSpinner() {
        if (this._spinnerRunning || !this._spinnerIcon)
            return;
        this._spinnerRunning = true;

        if (Clutter.PropertyTransition && typeof this._spinnerIcon.add_transition === 'function') {
            this._spinnerIcon.remove_transition?.('infinity-spin');
            this._spinnerIcon.rotation_angle_z = 0;
            const transition = new Clutter.PropertyTransition({
                property_name: 'rotation-angle-z',
            });
            transition.set_from(0);
            transition.set_to(360);
            transition.set_duration(SPINNER_DURATION_MS);
            transition.set_progress_mode(Clutter.AnimationMode?.LINEAR ?? 0);
            transition.set_repeat_count(-1);
            this._spinnerIcon.add_transition('infinity-spin', transition);
            return;
        }

        this._spinnerTimerId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, SPINNER_FALLBACK_INTERVAL_MS, () => {
            if (!this._spinnerIcon || !this._spinnerBadge?.visible) {
                this._spinnerTimerId = 0;
                this._spinnerRunning = false;
                return GLib.SOURCE_REMOVE;
            }
            this._spinnerAngle = (this._spinnerAngle + SPINNER_FALLBACK_STEP_DEG) % 360;
            this._spinnerIcon.rotation_angle_z = this._spinnerAngle;
            this._spinnerIcon.queue_redraw?.();
            return GLib.SOURCE_CONTINUE;
        });
    }

    _stopSpinner() {
        this._spinnerRunning = false;
        if (this._spinnerTimerId) {
            GLib.Source.remove(this._spinnerTimerId);
            this._spinnerTimerId = 0;
        }
        this._spinnerAngle = 0;
        if (this._spinnerBadge)
            this._spinnerBadge.visible = false;
        if (this._spinnerIcon) {
            this._spinnerIcon.remove_transition?.('infinity-spin');
            this._spinnerIcon.remove_all_transitions?.();
            this._spinnerIcon.rotation_angle_z = 0;
        }
    }

    _reposition() {
        if (!this._widget)
            return;
        const monitor = Main.layoutManager?.primaryMonitor;
        if (!monitor)
            return;
        // A fixed slot keeps the shield's centre at the same spot for every label
        // ("Secured", "Scanning (0%)", "Skanowanie (100%)"…); the text centres under it.
        const width = WIDGET_SLOT_WIDTH;
        if (this._widget.width !== width)
            this._widget.set_width(width);
        const [, natHeight] = this._widget.get_preferred_height(width);
        const height = Math.max(natHeight || 0, this._widget.height || 52);
        const x = monitor.x + monitor.width - width - MARGIN_RIGHT;
        const y = monitor.y + monitor.height - height - MARGIN_BOTTOM;
        if (this._widget.x !== x || this._widget.y !== y)
            this._widget.set_position(x, y);
    }

    disable() {
        this._stopLockPoll();
        this._syncPowerAndDimming(false);
        this._stopSpinner();
        if (this._dimVeil) {
            this._dimVeil.destroy();
            this._dimVeil = null;
        }
        if (this._desktopSettings && this._colorSchemeId) {
            this._desktopSettings.disconnect(this._colorSchemeId);
            this._colorSchemeId = 0;
            this._desktopSettings = null;
        }
        if (this._fileMonitor) {
            if (this._fileMonitorId)
                this._fileMonitor.disconnect(this._fileMonitorId);
            this._fileMonitor.cancel();
            this._fileMonitor = null;
            this._fileMonitorId = 0;
        }
        if (this._sessionModeId && Main.sessionMode) {
            Main.sessionMode.disconnect(this._sessionModeId);
            this._sessionModeId = 0;
        }
        if (this._monitorsChangedId && Main.layoutManager) {
            Main.layoutManager.disconnect(this._monitorsChangedId);
            this._monitorsChangedId = 0;
        }
        if (Main.screenShield && this._shieldActiveId) {
            Main.screenShield.disconnect(this._shieldActiveId);
            this._shieldActiveId = 0;
        }
        if (Main.screenShield && this._shieldLockId) {
            Main.screenShield.disconnect(this._shieldLockId);
            this._shieldLockId = 0;
        }
        if (this._widget) {
            if (this._allocId) {
                this._widget.disconnect(this._allocId);
                this._allocId = 0;
            }
            this._widget.remove_all_transitions?.();
            this._widget.destroy();
            this._widget = null;
        }
        this._shieldIcon = null;
        this._spinnerBadge = null;
        this._spinnerIcon = null;
        this._label = null;
    }
}
