import Atk from 'gi://Atk';
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import St from 'gi://St';
import Shell from 'gi://Shell';

import {Extension, InjectionManager} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as MessageTray from 'resource:///org/gnome/shell/ui/messageTray.js';
import * as NotificationDaemon from 'resource:///org/gnome/shell/ui/notificationDaemon.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import {PanelBackdrop} from './panel-backdrop.js';

export default class InfinityUpdater extends Extension {
    enable() {
        this._configureUpdateNotifications();
        this._pendingWindows = new Map();
        this._anchors = new Map();
        this._windowCreatedId = global.display.connect('window-created', (_display, window) => this._watchDrawer(window));
        this._drawerBackdrop = new PanelBackdrop();
        for (const actor of global.get_window_actors()) {
            const window = actor.meta_window;
            if (window && !window.minimized) {
                if (this._isUpdater(window)) {
                    this._placeDrawer(window);
                    this._drawerBackdrop.attach(window);
                } else
                    this._attachAppBackdrop(window);
            }
        }
        this._destroyId = global.window_manager.connect('destroy', (_wm, actor) => {
            this._cancelOpening(actor.meta_window);
            this._closingWindows?.delete(actor.meta_window);
            this._drawerBackdrop.detach(actor.meta_window);
        });
        this._focusId = global.display.connect('notify::focus-window',
            () => this._onFocusChanged());
        this._outsideClickId = global.stage.connect('captured-event',
            (_stage, event) => this._onCapturedEvent(event));
        this._mapId = global.window_manager.connect('map', (_wm, actor) => {
            if (this._isUpdater(actor.meta_window))
                this._showDrawer(actor.meta_window);
            else
                this._attachAppBackdrop(actor.meta_window);
        });
        this._unminimizeId = global.window_manager.connect('unminimize', (_wm, actor) => {
            if (this._isUpdater(actor.meta_window))
                this._showDrawer(actor.meta_window);
            else
                this._attachAppBackdrop(actor.meta_window);
        });
        this._monitorsId = Main.layoutManager.connect('monitors-changed', () => {
            for (const [window, anchor] of this._anchors) {
                anchor.monitor = window.get_monitor();
                this._queuePlacement(window);
            }
        });
        this._workareasId = global.display.connect('workareas-changed', () => {
            for (const window of this._anchors.keys())
                this._queuePlacement(window);
        });
        this._bootId = new TextDecoder().decode(GLib.file_get_contents('/proc/sys/kernel/random/boot_id')[1]).trim();
        this._directory = GLib.build_filenamev([GLib.get_user_cache_dir(), 'infinityos']);
        this._stateFile = GLib.build_filenamev([this._directory, 'updates.json']);
        GLib.mkdir_with_parents(this._directory, 0o700);

        this._indicator = new PanelMenu.Button(0.0, 'InfinityUpdater', true);
        this._indicator.accessible_role = Atk.Role.PUSH_BUTTON;
        const content = new St.BoxLayout({style_class: 'panel-status-menu-box'});
        this._icon = new St.Icon({
            icon_name: 'infinity-update-available-symbolic',
            style_class: 'system-status-icon',
        });
        content.add_child(this._icon);
        this._badge = new St.Label({
            style_class: 'infinity-updater-badge',
            y_align: Clutter.ActorAlign.CENTER,
            visible: false,
        });
        content.add_child(this._badge);
        this._indicator.add_child(content);
        const open = () => {
            const window = global.get_window_actors().map(actor => actor.meta_window)
                .find(window => this._isUpdater(window));
            if (window) {
                this._toggleDrawer(window);
                return;
            }
            try {
                Shell.AppSystem.get_default().lookup_app('org.infinityos.Updater.desktop').activate();
            } catch (error) {
                console.warn(`Could not open InfinityUpdater: ${error}`);
            }
        };
        const click = new Clutter.ClickGesture();
        click.set_recognize_on_press(true);
        click.connect('recognize', open);
        this._indicator.add_action(click);
        this._indicator.connect('key-press-event', (_actor, event) => {
            const key = event.get_key_symbol();
            if (key === Clutter.KEY_Return || key === Clutter.KEY_space) {
                open();
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });
        // Keep updates beside system controls, after media and application icons.
        const rightChildren = Main.panel._rightBox.get_children();
        const quickIndex = rightChildren.indexOf(Main.panel.statusArea.quickSettings?.container);
        Main.panel.addToStatusArea('infinity-updater', this._indicator,
            quickIndex >= 0 ? quickIndex : rightChildren.length, 'right');

        const directory = Gio.File.new_for_path(this._directory);
        this._monitor = directory.monitor_directory(Gio.FileMonitorFlags.NONE, null);
        this._monitorId = this._monitor.connect('changed', () => this._refresh());
        this._refresh();
        this._fallbackId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 900, () => {
            this._refresh();
            return GLib.SOURCE_CONTINUE;
        });
        try {
            Gio.Subprocess.new(['systemctl', '--user', 'start', 'infinity-updater.timer'],
                Gio.SubprocessFlags.NONE);
            Gio.Subprocess.new(['systemctl', '--user', 'start', 'infinity-updater.service'],
                Gio.SubprocessFlags.NONE);
        } catch (error) {
            console.warn(`Could not start Infinity OS update checks: ${error}`);
        }
    }

    _simplifyInstalledNotification(notification) {
        if (notification.source?._appId !== 'org.gnome.Software')
            return false;
        const data = notification.serialize().deepUnpack();
        const completed = notification.id === 'updates-installed' ||
            (notification.id === 'offline-updates' &&
             data['default-action']?.unpack() === 'app.set-mode' &&
             data['default-action-target']?.unpack() === 'updated');
        if (!completed)
            return false;
        const polish = GLib.get_language_names()[0].split(/[_.@-]/)[0] === 'pl';
        notification.set({
            title: polish ? 'Aktualizacje zostały zainstalowane.' : 'Updates installed.',
            body: '',
        });
        notification.clearActions();
        if (!this._simplifiedNotifications.has(notification)) {
            this._simplifiedNotifications.add(notification);
            this._notificationOverrides.overrideMethod(notification, 'activate', () => function () {
                return MessageTray.Notification.prototype.activate.call(this);
            });
        }
        return true;
    }

    _offlineResult() {
        const path = '/var/lib/infinityos/offline-update-result.json';
        try {
            const [ok, bytes] = GLib.file_get_contents(path);
            const result = ok ? JSON.parse(new TextDecoder().decode(bytes)) : {};
            if (result.status !== 'success')
                return result;
            const info = Gio.File.new_for_path(path).query_info(
                'time::modified,time::modified-usec', Gio.FileQueryInfoFlags.NONE, null);
            const installedAt = info.get_attribute_uint64('time::modified') * 1000 +
                info.get_attribute_uint32('time::modified-usec') / 1000;
            return {...result, installedAt};
        } catch (_error) {
            // Missing or unreadable results are not evidence of installation.
            return {};
        }
    }

    _clearInstalledReminder(source) {
        const reminder = source.notifications.find(n => n.id === 'updates-downloaded');
        if (!reminder || GLib.file_test('/system-update', GLib.FileTest.IS_SYMLINK))
            return;

        const result = this._offlineResult();
        // Shell may update the display time when restoring a notification.
        const posted = reminder.serialize().lookup_value('timestamp', null)?.unpack();
        if (result.status === 'success' && posted > 0 && posted * 1000 <= result.installedAt)
            source.removeNotification(reminder.id);
    }

    _configureUpdateNotifications() {
        this._notificationOverrides = new InjectionManager();
        this._simplifiedNotifications = new WeakSet();
        const extension = this;
        this._notificationOverrides.overrideMethod(
            NotificationDaemon.GtkNotificationDaemonAppSource.prototype, 'addNotification',
            original => function (notification) {
                extension._simplifyInstalledNotification(notification);
                return original.call(this, notification);
            });
        for (const source of Main.messageTray.getSources()) {
            // Shell restores GTK notifications before extensions start, even
            // when the user restarted outside the updater. Remove the saved
            // reminder independently of this boot's first update check.
            if (source._appId === 'org.infinityos.Updater') {
                this._clearInstalledReminder(source);
            } else if (source._appId === 'org.gnome.Software') {
                for (const notification of source.notifications)
                    this._simplifyInstalledNotification(notification);
            }
        }
    }

    _onCapturedEvent(event) {
        // Authentication belongs to Shell, outside the drawer. Interacting
        // with its modal dialog must not minimize the update progress window.
        if (Main.modalCount > 0) return Clutter.EVENT_PROPAGATE;
        if (event.type() !== Clutter.EventType.BUTTON_PRESS &&
            event.type() !== Clutter.EventType.TOUCH_BEGIN)
            return Clutter.EVENT_PROPAGATE;
        const source = global.stage.get_event_actor(event);
        if (source && this._indicator?.contains(source))
            return Clutter.EVENT_PROPAGATE;
        const [x, y] = event.get_coords();
        for (const actor of global.get_window_actors()) {
            const window = actor.meta_window;
            if (!this._isUpdater(window) || window.minimized)
                continue;
            const rect = window.get_frame_rect();
            if (x < rect.x || x >= rect.x + rect.width ||
                y < rect.y || y >= rect.y + rect.height)
                this._hideDrawer(window);
        }
        return Clutter.EVENT_PROPAGATE;
    }

    _onFocusChanged() {
        if (Main.modalCount > 0) return;
        const focused = global.display.focus_window;
        // Wayland client clicks can bypass stage events; shell clicks use the handler above.
        if (!focused)
            return;
        for (const actor of global.get_window_actors()) {
            const window = actor.meta_window;
            if (!this._isUpdater(window) || window.minimized)
                continue;
            let owner = focused;
            while (owner && owner !== window)
                owner = owner.get_transient_for();
            if (!owner)
                this._hideDrawer(window);
        }
    }

    _isUpdater(window) {
        return window && !window.get_transient_for() &&
            (window.get_gtk_application_id() === 'org.infinityos.Updater' ||
             window.get_wm_class() === 'org.infinityos.Updater');
    }

    _attachAppBackdrop(window) {
        if (!window || window.get_transient_for())
            return;
        const app = window.get_gtk_application_id() || window.get_wm_class();
        if (app === 'org.infinityos.Setup')
            this._drawerBackdrop.attach(window, 'SetupReady');
        else if (app === 'org.infinityos.Config')
            this._drawerBackdrop.attach(window, 'ConfigReady');
    }

    _watchDrawer(window) {
        const clear = () => {
            for (const id of this._pendingWindows.get(window) ?? []) window.disconnect(id);
            this._pendingWindows.delete(window);
        };
        const prepare = () => {
            if (!this._isUpdater(window)) return;
            const actor = window.get_compositor_private();
            if (!actor) return;
            clear();
            // Hide before Mutter's map effect, including late Wayland app IDs.
            Main.wm.skipNextEffect(actor);
            actor.opacity = 0;
            actor.translation_x = Main.layoutManager.getWorkAreaForMonitor(window.get_monitor() >= 0 ? window.get_monitor() : Main.layoutManager.primaryIndex).width + 16;
            this._placeDrawer(window);
        };
        this._pendingWindows.set(window, [
            window.connect('notify::gtk-application-id', prepare),
            window.connect('notify::wm-class', prepare),
            window.connect('unmanaged', clear),
        ]);
        prepare();
    }

    _forgetAnchor(window) {
        const anchor = this._anchors.get(window);
        if (anchor.pending)
            global.compositor.get_laters().remove(anchor.pending);
        for (const id of anchor.signals)
            window.disconnect(id);
        this._anchors.delete(window);
    }

    _drawerRect(window) {
        const anchor = this._anchors.get(window);
        if (anchor.monitor < 0)
            anchor.monitor = window.get_monitor();
        const monitor = anchor.monitor;
        const area = Main.layoutManager.getWorkAreaForMonitor(
            monitor >= 0 && monitor < Main.layoutManager.monitors.length ? monitor : Main.layoutManager.primaryIndex);
        const width = Math.min(460, area.width);
        return {x: area.x + area.width - width, y: area.y, width, height: area.height};
    }

    _queuePlacement(window) {
        const anchor = this._anchors.get(window);
        if (anchor.pending || window.minimized)
            return;
        anchor.pending = global.compositor.get_laters().add(Meta.LaterType.BEFORE_REDRAW, () => {
            anchor.pending = 0;
            if (!window.minimized) {
                const target = this._drawerRect(window);
                const frame = window.get_frame_rect();
                if (frame.x !== target.x || frame.y !== target.y ||
                    frame.width !== target.width || frame.height !== target.height)
                    this._placeDrawer(window);
            }
            return false;
        });
    }

    _placeDrawer(window) {
        if (!this._anchors.has(window)) {
            this._anchors.set(window, {monitor: window.get_monitor(), pending: 0, signals: [
                window.connect('position-changed', () => this._queuePlacement(window)),
                window.connect('size-changed', () => this._queuePlacement(window)),
                window.connect('unmanaged', () => this._forgetAnchor(window)),
            ]});
        }
        const target = this._drawerRect(window);
        if (window.fullscreen)
            window.unmake_fullscreen();
        window.unmaximize();
        window.move_resize_frame(false, target.x, target.y, target.width, target.height);
        return target;
    }

    _toggleDrawer(window) {
        if (window.minimized) {
            this._cancelClose(window);
            const actor = window.get_compositor_private();
            if (actor)
                Main.wm.skipNextEffect(actor);
            window.activate(global.get_current_time());
        } else if (this._closingWindows?.has(window)) {
            this._showDrawer(window);
        } else {
            this._hideDrawer(window);
        }
    }

    _cancelOpening(window) {
        const opening = this._openingWindows?.get(window);
        if (!opening) return;
        this._openingWindows.delete(window);
        global.compositor.get_laters().remove(opening.id);
    }

    _showDrawer(window) {
        this._cancelClose(window);
        this._cancelOpening(window);
        const actor = window.get_compositor_private();
        if (!actor) return;
        this._drawerBackdrop?.attach(window);
        const reversing = this._closingWindows?.delete(window);
        Main.wm.skipNextEffect(actor);
        actor.remove_transition('translation-x');
        if (!reversing) actor.opacity = 0;
        const target = this._placeDrawer(window);
        if (!reversing) actor.translation_x = target.width + 16;
        this._openingWindows ??= new Map();
        const opening = {};
        this._openingWindows.set(window, opening);
        // Let placement and GNOME's map/restore handlers finish before our slide.
        opening.id = global.compositor.get_laters().add(Meta.LaterType.BEFORE_REDRAW, () => {
            if (this._openingWindows?.get(window) !== opening) return false;
            if (window.get_compositor_private() !== actor) {
                this._openingWindows.delete(window);
                return false;
            }
            // Wayland resize is asynchronous. A single redraw can still contain
            // the small initial GTK surface, so keep it hidden until configured.
            const target = this._drawerRect(window);
            const frame = window.get_frame_rect();
            const rect = window.get_buffer_rect();
            if (rect.width < target.width || rect.height < target.height || frame.x !== target.x || frame.y !== target.y ||
                frame.width !== target.width || frame.height !== target.height)
                return true;
            this._openingWindows.delete(window);
            actor.remove_transition('translation-x');
            actor.x = rect.x;
            actor.y = rect.y;
            actor.scale_x = actor.scale_y = 1;
            if (!reversing) actor.translation_x = window.get_frame_rect().width + 16;
            actor.opacity = 255;
            const animate = St.Settings.get().enable_animations;
            // Decelerate directly into place, without overshoot or a return tween.
            actor.ease({translation_x: 0, duration: animate ? 420 : 0,
                mode: Clutter.AnimationMode.EASE_OUT_CUBIC});
            return false;
        });
        window.activate(global.get_current_time());
    }

    _hideDrawer(window) {
        this._cancelOpening(window);
        if (window.minimized || this._closingWindows?.has(window))
            return;
        const actor = window.get_compositor_private();
        if (!actor)
            return;
        this._closingWindows ??= new WeakMap();
        const closing = {};
        this._closingWindows.set(window, closing);
        actor.remove_transition('translation-x');
        actor.ease({translation_x: window.get_frame_rect().width + 16, duration: St.Settings.get().enable_animations ? 280 : 0,
            mode: Clutter.AnimationMode.EASE_IN_CUBIC,
            onComplete: () => {
                if (this._closingWindows?.get(window) !== closing)
                    return;
                this._closingWindows.delete(window);
                if (window.get_compositor_private() !== actor) return;
                Main.wm.skipNextEffect(actor);
                window.minimize();
                this._drawerBackdrop?.detach(window);
                actor.translation_x = 0;
                this._scheduleClose(window);
            }});
    }

    _cancelClose(window) {
        const pending = this._closeTimers?.get(window);
        if (!pending)
            return;
        this._closeTimers.delete(window);
        GLib.Source.remove(pending.timer);
        window.disconnect(pending.unmanaged);
    }

    _scheduleClose(window) {
        this._cancelClose(window);
        this._closeTimers ??= new Map();
        const unmanaged = window.connect('unmanaged', () => this._cancelClose(window));
        const timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 5000, () => {
            this._closeTimers.delete(window);
            window.disconnect(unmanaged);
            if (window.minimized)
                window.delete(global.get_current_time());
            return GLib.SOURCE_REMOVE;
        });
        this._closeTimers.set(window, {timer, unmanaged});
    }

    _refresh() {
        let count = 0;
        let release = null;
        try {
            const [ok, contents] = GLib.file_get_contents(this._stateFile);
            const state = ok ? JSON.parse(new TextDecoder().decode(contents)) : null;
            if (state?.boot_id && state.boot_id === this._bootId) {
                let available = Array.isArray(state.updates) ? state.updates.filter(update => !update.deferred) : [];
                release = state.release?.version ?? null;
                // Boot-time updates cannot rewrite every user's cached results.
                try {
                    const result = this._offlineResult();
                    const held = [...(result.held_packages ?? [])];
                    if (result.status === 'running' && !result.release)
                        held.push(...(result.attempted_packages ?? []));
                    const isHeld = update => held.some(pkg => pkg.name === update.name &&
                        (!update.arch || update.arch === pkg.arch) &&
                        update.version?.replace(/^0:/, '') === pkg.version);
                    available = available.filter(update => update.kind !== 'RPM' || !isHeld(update));
                    if (result.status === 'success' && Date.parse(state.checked_at) < result.installedAt) {
                        available = available.filter(update => update.kind !== 'RPM');
                        release = null;
                    }
                } catch (_error) {
                    // Malformed package records do not invalidate the cache.
                }
                count = available.length;
            }
        } catch (_error) {
            // No completed update check yet.
        }
        const total = count + (release ? 1 : 0);
        this._badge.text = total > 99 ? '99+' : String(total);
        this._badge.visible = total > 0;
        this._indicator.visible = total > 0;
        this._indicator.accessible_name = release
            ? `Infinity OS ${release} is available`
            : count > 0 ? `${count} Infinity OS updates available`
                : 'InfinityUpdater, no updates available';
        if (release && this._notifiedVersion !== release) {
            this._notifiedVersion = release;
            Main.notify(`Infinity OS ${release} is available`,
                'Open InfinityUpdater to install current packages, then upgrade the release.');
        }
    }

    disable() {
        global.display.disconnect(this._windowCreatedId);
        for (const [window, ids] of this._pendingWindows) {
            for (const id of ids) window.disconnect(id);
        }
        this._pendingWindows.clear();
        global.window_manager.disconnect(this._destroyId);
        this._drawerBackdrop.destroy();
        this._drawerBackdrop = null;
        for (const window of this._openingWindows?.keys() ?? []) {
            this._cancelOpening(window);
            const actor = window.get_compositor_private();
            if (actor) actor.opacity = 255;
        }
        this._notificationOverrides?.clear();
        this._notificationOverrides = null;
        for (const window of this._closeTimers?.keys() ?? [])
            this._cancelClose(window);
        this._closingWindows = null;
        global.display.disconnect(this._focusId);
        global.stage.disconnect(this._outsideClickId);
        global.window_manager.disconnect(this._mapId);
        global.window_manager.disconnect(this._unminimizeId);
        Main.layoutManager.disconnect(this._monitorsId);
        global.display.disconnect(this._workareasId);
        for (const window of this._anchors.keys())
            this._forgetAnchor(window);
        for (const actor of global.get_window_actors()) {
            if (this._isUpdater(actor.meta_window)) {
                actor.remove_transition('translation-x');
                actor.translation_x = 0;
            }
        }
        if (this._fallbackId)
            GLib.Source.remove(this._fallbackId);
        this._monitor.disconnect(this._monitorId);
        this._monitor.cancel();
        this._indicator.destroy();
        this._indicator = null;
        this._icon = null;
        this._badge = null;
        this._monitor = null;
    }
}

