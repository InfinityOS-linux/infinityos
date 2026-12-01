import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Graphene from 'gi://Graphene';
import Shell from 'gi://Shell';
import St from 'gi://St';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const MARGIN_RIGHT = 28;
const MARGIN_BOTTOM = 24;
const SPINNER_INTERVAL_MS = 50;
const SPINNER_STEP_DEG = 24;

export default class InfinitySecurityExtension extends Extension {
    enable() {
        this._wasLocked = false;
        this._notifiedThreatCount = 0;
        this._spinnerAngle = 0;
        this._spinnerTimerId = 0;

        this._securityDir = GLib.build_filenamev([GLib.get_user_cache_dir(), 'infinityos', 'security']);
        this._statePath = GLib.build_filenamev([this._securityDir, 'state.json']);
        GLib.mkdir_with_parents(this._securityDir, 0o700);

        this._shieldGIcon = Gio.icon_new_for_string(`${this.path}/icons/infinity-shield-symbolic.svg`);
        this._alertGIcon = Gio.icon_new_for_string(`${this.path}/icons/infinity-shield-alert-symbolic.svg`);
        this._spinnerGIcon = Gio.icon_new_for_string(`${this.path}/icons/infinity-shield-spinner-symbolic.svg`);

        this._buildActor();

        const dirFile = Gio.File.new_for_path(this._securityDir);
        this._fileMonitor = dirFile.monitor_directory(Gio.FileMonitorFlags.NONE, null);
        this._fileMonitorId = this._fileMonitor.connect('changed', () => this._refreshState());

        this._sessionModeId = Main.sessionMode.connect('updated', () => this._onSessionStateChanged());
        this._monitorsChangedId = Main.layoutManager.connect('monitors-changed', () => this._reposition());
        if (Main.screenShield)
            this._shieldActiveId = Main.screenShield.connect('active-changed', () => this._onSessionStateChanged());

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

    _buildActor() {
        this._widget = new St.BoxLayout({
            style_class: 'infinity-lockscreen-security',
            orientation: Clutter.Orientation.VERTICAL,
            x_align: Clutter.ActorAlign.CENTER,
            reactive: false,
            can_focus: false,
            visible: false,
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

        if (Main.layoutManager?.screenShieldGroup)
            Main.layoutManager.screenShieldGroup.add_child(this._widget);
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
        if (Main.screenShield?.active || Main.screenShield?.locked)
            return true;
        if (typeof Main.screenShield?.isLocked === 'function' && Main.screenShield.isLocked())
            return true;
        return false;
    }

    _onSessionStateChanged() {
        const locked = this._isLockscreenActive();
        if (this._widget)
            this._widget.visible = locked;
        if (locked)
            this._reposition();

        if (locked !== this._wasLocked) {
            this._wasLocked = locked;
            this._notifyMonitor(locked ? 'lock' : 'unlock');
            if (!locked) {
                this._stopSpinner();
                this._maybeNotifyUnlockedThreats();
            } else {
                this._refreshState();
            }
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
                    // Monitor daemon handles D-Bus signals independently if socket is busy
                }
            });
        } catch (_err) {
            // Ignore transient socket errors
        }
    }

    _readState() {
        try {
            const [ok, bytes] = GLib.file_get_contents(this._statePath);
            if (!ok)
                return null;
            return JSON.parse(new TextDecoder().decode(bytes));
        } catch (_err) {
            return null;
        }
    }

    _refreshState() {
        const state = this._readState() ?? {};
        const scanning = Boolean((state.lockscreen_scanning || state.manual_scanning) && !state.paused);
        const threats = Number(state.threats_count ?? 0);
        this._latestThreatsCount = threats;

        if (!this._widget || !this._label || !this._shieldIcon || !this._spinnerBadge)
            return;

        if (scanning && this._isLockscreenActive()) {
            this._shieldIcon.gicon = this._shieldGIcon;
            this._shieldIcon.remove_style_class_name('infinity-lockscreen-shield-alert');
            this._label.text = this._tr('Scanning');
            this._spinnerBadge.visible = true;
            this._startSpinner();
        } else if (threats > 0) {
            this._stopSpinner();
            this._spinnerBadge.visible = false;
            this._shieldIcon.gicon = this._alertGIcon;
            this._shieldIcon.add_style_class_name('infinity-lockscreen-shield-alert');
            this._label.text = this._tr('Threat found');
        } else {
            this._stopSpinner();
            this._spinnerBadge.visible = false;
            this._shieldIcon.gicon = this._shieldGIcon;
            this._shieldIcon.remove_style_class_name('infinity-lockscreen-shield-alert');
            this._label.text = this._tr('Secured');
        }
        this._reposition();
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
        if (this._spinnerTimerId)
            return;
        this._spinnerTimerId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, SPINNER_INTERVAL_MS, () => {
            if (!this._spinnerIcon || !this._spinnerBadge?.visible) {
                this._spinnerTimerId = 0;
                return GLib.SOURCE_REMOVE;
            }
            this._spinnerAngle = (this._spinnerAngle + SPINNER_STEP_DEG) % 360;
            this._spinnerIcon.rotation_angle_z = this._spinnerAngle;
            return GLib.SOURCE_CONTINUE;
        });
    }

    _stopSpinner() {
        if (this._spinnerTimerId) {
            GLib.Source.remove(this._spinnerTimerId);
            this._spinnerTimerId = 0;
        }
        this._spinnerAngle = 0;
        if (this._spinnerBadge)
            this._spinnerBadge.visible = false;
        if (this._spinnerIcon)
            this._spinnerIcon.rotation_angle_z = 0;
    }

    _reposition() {
        if (!this._widget)
            return;
        const monitor = Main.layoutManager?.primaryMonitor;
        if (!monitor)
            return;
        const [, natWidth] = this._widget.get_preferred_width(-1);
        const [, natHeight] = this._widget.get_preferred_height(natWidth);
        const width = Math.max(natWidth || 0, this._widget.width || 64);
        const height = Math.max(natHeight || 0, this._widget.height || 52);
        const x = monitor.x + monitor.width - width - MARGIN_RIGHT;
        const y = monitor.y + monitor.height - height - MARGIN_BOTTOM;
        if (this._widget.x !== x || this._widget.y !== y)
            this._widget.set_position(x, y);
    }

    disable() {
        this._stopSpinner();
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
        if (this._widget) {
            if (this._allocId) {
                this._widget.disconnect(this._allocId);
                this._allocId = 0;
            }
            this._widget.destroy();
            this._widget = null;
        }
        this._shieldIcon = null;
        this._spinnerBadge = null;
        this._spinnerIcon = null;
        this._label = null;
    }
}
