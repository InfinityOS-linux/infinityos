import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';

import {Extension, InjectionManager} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as Workspace from 'resource:///org/gnome/shell/ui/workspace.js';
import {TerminalPullHandle} from './pull-handle.js';
import {PanelBackdrop} from './panel-backdrop.js';
import {HardwareMonitor} from './hardware-monitor.js';
import {clampTerminalHeight, isFullHeight} from './resize.mjs';

const APP_ID = 'com.infinityos.GhosTTY';
const KEYBINDING = 'infinity-terminal-toggle';
const SWIPE_DISTANCE = 8;
const RESIZE_EDGE = 10;
export default class InfinityTerminal extends Extension {
    enable() {
        this._settings = this.getSettings();
        this._settings.set_boolean('pinned', false);
        this._window = null;
        this._pendingShow = false;
        this._firstFrame = null;
        this._closingWindow = null;
        this._sliding = false;
        this._sourceId = 0;
        this._placementId = 0;
        this._geometryIds = [];
        this._pendingWindows = new Map();
        this._resize = null;
        this._resizeCursor = false;
        this._lastEdgePress = null;
        this._resizeGrab = null;
        this._resizeTick = 0;
        this._resizeHandle = new St.Widget({reactive: true, visible: false,
            accessible_name: 'Resize InfinityTerminal', can_focus: false});
        Main.layoutManager.addChrome(this._resizeHandle);
        this._drawerBackdrop = new PanelBackdrop({exportReadiness: false});
        this._hardware = new HardwareMonitor(this, () => {
            if (this._window && !this._window.minimized && !this._firstFrame)
                this._place(this._window);
        }, () => this._syncResizeHandle());
        this._fullHeight = false;
        this._pullHandle = new TerminalPullHandle(this);
        this._hideRequestId = this._settings.connect('changed::hide-request', () => {
            this._pendingShow = false;
            const window = this._findWindow();
            if (window && !window.minimized)
                this._hide(window);
        });
        this._toggleRequestId = this._connectRequest('toggle-request', () => this._toggle());
        this._showRequestId = this._connectRequest('show-request', () => this._showTerminal());
        const getRunning = Shell.AppSystem.prototype.get_running;
        this._getRunning = getRunning;
        this._filteredRunning = function () {
            return getRunning.call(this).filter(app =>
                !app.get_windows().some(window =>
                    window.get_gtk_application_id?.() === APP_ID ||
                    window.get_wm_class?.() === APP_ID));
        };
        Shell.AppSystem.prototype.get_running = this._filteredRunning;
        const isOverviewWindow = Workspace.Workspace.prototype._isOverviewWindow;
        this._isOverviewWindow = isOverviewWindow;
        this._filteredOverviewWindow = function (window) {
            return isOverviewWindow.call(this, window) &&
                !(window.get_gtk_application_id?.() === APP_ID ||
                    window.get_wm_class?.() === APP_ID);
        };
        Workspace.Workspace.prototype._isOverviewWindow = this._filteredOverviewWindow;
        Main.wm.addKeybinding(KEYBINDING, this._settings,
            Meta.KeyBindingFlags.NONE, Shell.ActionMode.ALL, () => this._toggle());
        this._touchpadSettings = new Gio.Settings({schema_id: 'org.gnome.desktop.peripherals.touchpad'});
        this._gesture = null;
        this._overviewHiddenId = 0;
        this._overviewShowingId = Main.overview.connect('showing', () => this._hideForOverview());
        this._sessionModeId = Main.sessionMode.connect('updated', () => this._syncResizeHandle());
        this._shieldId = Main.layoutManager.screenShieldGroup.connect('notify::visible',
            () => this._syncResizeHandle());
        this._gestureEventId = global.stage.connect('captured-event',
            (_stage, event) => this._handleGesture(event));
        this._resizeEventId = global.stage.connect('captured-event',
            (_stage, event) => this._handleResize(event));
        this._workspaceSwipe = Main.wm._workspaceAnimation?._swipeTracker;
        this._workspaceTouchpad = this._workspaceSwipe?._touchpadGesture;
        this._workspaceUpdateId = this._workspaceTouchpad
            ? GObject.signal_handler_find(this._workspaceTouchpad, {signalId: 'update'})
            : 0;
        if (this._workspaceUpdateId) {
            this._workspaceTouchpad.block_signal_handler(this._workspaceUpdateId);
            this._reversedWorkspaceUpdateId = this._workspaceTouchpad.connect('update',
                (gesture, time, delta, distance) => {
                    // Keep natural scrolling in apps, but map a physical right swipe
                    // to the next workspace independently of that preference.
                    const direction = this._touchpadSettings.get_boolean('natural-scroll') ? -1 : 1;
                    this._workspaceSwipe._updateTouchpadGesture(gesture, time,
                        delta * direction, distance);
                });
        }
        this._outsideClickId = global.stage.connect('captured-event', (_stage, event) => {
            const source = global.stage.get_event_actor(event);
            if (this._settings.get_boolean('pinned') || event.type() !== Clutter.EventType.BUTTON_PRESS ||
                this._pullHandle?.contains(source) || this._hardware.contains(source))
                return Clutter.EVENT_PROPAGATE;

            const window = this._findWindow();
            if (!window || window.minimized)
                return Clutter.EVENT_PROPAGATE;

            if (global.display.focus_window && window.is_ancestor_of_transient?.(global.display.focus_window))
                return Clutter.EVENT_PROPAGATE;
            const [x, y] = event.get_coords();
            const rect = window.get_frame_rect();
            if (x < rect.x || x >= rect.x + rect.width ||
                y < rect.y || y >= rect.y + rect.height)
                this._hide(window);

            return Clutter.EVENT_PROPAGATE;
        });
        this._focusId = global.display.connect('notify::focus-window', () => {
            const window = this._findWindow();
            if (!this._firstFrame && !this._hardware.menuOpen && !this._settings.get_boolean('pinned') && window && !window.minimized &&
                global.display.focus_window && global.display.focus_window !== window &&
                !window.is_ancestor_of_transient?.(global.display.focus_window))
                this._hide(window);
        });
        this._windowCreatedId = global.display.connect('window-created', (_display, window) => {
            const actor = window.get_compositor_private();
            let hasFrame = false;
            const clear = () => {
                for (const [object, id] of this._pendingWindows.get(window) ?? [])
                    object.disconnect(id);
                this._pendingWindows.delete(window);
            };
            const check = () => {
                if (!this._isGhosTTY(window))
                    return;
                clear();
                this._track(window, true, !!actor && !hasFrame);
            };
            // Wayland sets the application ID after window-created.
            const signals = [
                [window, window.connect('notify::gtk-application-id', check)],
                [window, window.connect('notify::wm-class', check)],
                [window, window.connect('unmanaged', clear)],
            ];
            if (actor) {
                signals.push([actor, actor.connect('first-frame', () => { hasFrame = true; })]);
                // The actor can be destroyed before Meta.Window emits unmanaged.
                signals.push([actor, actor.connect('destroy', clear)]);
            }
            this._pendingWindows.set(window, signals);
            check();
        });

        const existing = this._findWindow();
        if (existing)
            this._track(existing, true);
        this._installAppActivation();
    }

    _installAppActivation() {
        this._appLaunchId = 0;
        this._appActivation = new InjectionManager();
        const terminal = this;
        for (const method of ['activate', 'activate_full', 'open_new_window']) {
            if (typeof Shell.App.prototype[method] !== 'function') continue;
            this._appActivation.overrideMethod(Shell.App.prototype, method, original =>
                function (...args) {
                    if (this.get_id() === `${APP_ID}.desktop`) {
                        terminal._launchFromApp();
                        return;
                    }
                    return original.apply(this, args);
                });
        }
    }

    _launchFromApp() {
        if (this._appLaunchId) return;
        // Shell.App normally restores its existing window directly. Wait for
        // overview dismissal and use our drawer path so widgets and animation
        // are restored together, including for the already running service.
        if (Main.overview.visible) {
            this._appLaunchId = Main.overview.connect('hidden', () => {
                Main.overview.disconnect(this._appLaunchId);
                this._appLaunchId = 0;
                this._showTerminal();
            });
            Main.overview.hide();
        } else {
            this._showTerminal();
        }
    }

    _removeAppActivation() {
        this._appActivation?.clear();
        this._appActivation = null;
        if (this._appLaunchId) Main.overview.disconnect(this._appLaunchId);
        this._appLaunchId = 0;
    }

    disable() {
        Main.sessionMode.disconnect(this._sessionModeId);
        Main.layoutManager.screenShieldGroup.disconnect(this._shieldId);
        this._removeAppActivation();
        this._pullHandle?.destroy();
        this._pullHandle = null;
        this._closingWindow = null;
        if (Workspace.Workspace.prototype._isOverviewWindow === this._filteredOverviewWindow)
            Workspace.Workspace.prototype._isOverviewWindow = this._isOverviewWindow;
        if (Shell.AppSystem.prototype.get_running === this._filteredRunning)
            Shell.AppSystem.prototype.get_running = this._getRunning;
        Main.wm.removeKeybinding(KEYBINDING);
        if (this._overviewHiddenId)
            Main.overview.disconnect(this._overviewHiddenId);
        this._overviewHiddenId = 0;
        Main.overview.disconnect(this._overviewShowingId);
        global.stage.disconnect(this._gestureEventId);
        global.stage.disconnect(this._resizeEventId);
        this._finishResize(false);
        Main.layoutManager.removeChrome(this._resizeHandle);
        this._resizeHandle.destroy();
        this._resizeHandle = null;
        this._setResizeCursor(false);
        if (this._reversedWorkspaceUpdateId)
            this._workspaceTouchpad.disconnect(this._reversedWorkspaceUpdateId);
        if (this._workspaceUpdateId)
            this._workspaceTouchpad.unblock_signal_handler(this._workspaceUpdateId);
        this._workspaceSwipe = null;
        this._workspaceTouchpad = null;
        this._touchpadSettings = null;
        this._gesture = null;
        this._settings.disconnect(this._hideRequestId);
        this._settings.disconnect(this._toggleRequestId);
        this._settings.disconnect(this._showRequestId);
        global.stage.disconnect(this._outsideClickId);
        global.display.disconnect(this._focusId);
        global.display.disconnect(this._windowCreatedId);
        for (const signals of this._pendingWindows.values()) {
            for (const [object, id] of signals)
                object.disconnect(id);
        }
        this._pendingWindows.clear();
        this._clearFirstFrame();
        if (this._unmanagedId && this._window)
            this._window.disconnect(this._unmanagedId);
        if (this._minimizedId && this._window)
            this._window.disconnect(this._minimizedId);
        for (const id of this._geometryIds)
            this._window?.disconnect(id);
        this._geometryIds = [];
        if (this._window) {
            const actor = this._window.get_compositor_private();
            if (actor) {
                actor.remove_all_transitions();
                actor.translation_y = 0;
                actor.opacity = 255;
            }
        }
        if (this._sourceId)
            GLib.Source.remove(this._sourceId);
        if (this._placementId)
            GLib.Source.remove(this._placementId);
        this._drawerBackdrop.destroy();
        this._drawerBackdrop = null;
        this._hardware.destroy();
        this._hardware = null;
        this._window = null;
        this._settings = null;
    }

    _isGhosTTY(window) {
        // Confirmation dialogs share the app ID but must never replace the drawer.
        return !window?.get_transient_for?.() && (window?.get_gtk_application_id?.() === APP_ID ||
            window?.get_wm_class?.() === APP_ID);
    }

    _setResizeCursor(active) {
        if (this._resizeCursor === active)
            return;
        this._resizeCursor = active;
        this._resizeHandle?.set_cursor_type(active
            ? Clutter.CursorType.NS_RESIZE
            : Clutter.CursorType.DEFAULT);
    }

    _syncResizeHandle() {
        if (!this._resizeHandle)
            return;
        // A closing window can still be returned by get_window_actors().
        const window = this._window;
        const actor = window?.get_compositor_private() ?? null;
        const visible = !!(actor?.mapped && actor.opacity > 0 &&
            !window.minimized && window.showing_on_its_workspace() &&
            !this._firstFrame && !Main.overview.visible && !Main.sessionMode.isLocked &&
            !Main.sessionMode.isGreeter && !Main.layoutManager.screenShieldGroup.visible);
        const rect = visible ? window.get_frame_rect() : null;
        this._resizeHandle.visible = visible && !this._sliding;
        this._hardware?.sync(rect, visible, actor, visible && window === this._closingWindow);
        // Keep the blur under the client until the closing slide actually ends.
        if (visible)
            this._drawerBackdrop?.attach(window, null, this._hardware);
        else if (window)
            this._drawerBackdrop?.detach(window);
        if (rect) {
            this._resizeHandle.set_position(rect.x, rect.y + rect.height - RESIZE_EDGE);
            this._resizeHandle.set_size(rect.width, RESIZE_EDGE);
        }
        this._pullHandle?.sync();
    }

    _finishResize(save = true) {
        const resize = this._resize;
        this._resize = null;
        if (this._resizeTick) {
            GLib.Source.remove(this._resizeTick);
            this._resizeTick = 0;
        }
        // Release input before settings or window calls that might throw.
        const grab = this._resizeGrab;
        this._resizeGrab = null;
        grab?.dismiss();
        this._setResizeCursor(false);
        if (save && resize) {
            const monitor = this._monitor();
            if (monitor)
                this._settings.set_double('height-ratio',
                    (this._fullHeight ? monitor.height - this._topInset()
                        : resize.window.get_frame_rect().height) / monitor.height);
        }
    }

    _handleResize(event) {
        const type = event.type();
        if (this._resize) {
            if (type === Clutter.EventType.BUTTON_RELEASE && event.get_button() === 1) {
                try {
                    this._resizeTo(event.get_coords()[1]);
                } finally {
                    this._finishResize();
                }
                return Clutter.EVENT_STOP;
            }
            if (type === Clutter.EventType.MOTION) {
                if (!(event.get_state() & Clutter.ModifierType.BUTTON1_MASK)) {
                    this._finishResize();
                    return Clutter.EVENT_PROPAGATE;
                }
                return Clutter.EVENT_STOP;
            }
            if (type === Clutter.EventType.KEY_PRESS && event.get_key_symbol() === Clutter.KEY_Escape) {
                this._finishResize();
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        }

        if (type !== Clutter.EventType.MOTION && type !== Clutter.EventType.BUTTON_PRESS)
            return Clutter.EVENT_PROPAGATE;
        const window = this._findWindow();
        const [x, y] = event.get_coords();
        const rect = window && !window.minimized ? window.get_frame_rect() : null;
        const edge = !Main.overview.visible && this._resizeHandle?.visible && rect &&
            x >= rect.x && x < rect.x + rect.width &&
            y >= rect.y + rect.height - RESIZE_EDGE && y < rect.y + rect.height;
        this._setResizeCursor(!!edge);
        if (!edge || type !== Clutter.EventType.BUTTON_PRESS || event.get_button() !== 1)
            return Clutter.EVENT_PROPAGATE;
        const previous = this._lastEdgePress;
        const time = event.get_time();
        this._lastEdgePress = {time, x, y};
        this._resize = {window, offset: rect.y + rect.height - y};
        try {
            this._resizeGrab = global.stage.grab(this._resizeHandle);
            if (previous && time - previous.time >= 0 && time - previous.time < 400 &&
                Math.hypot(x - previous.x, y - previous.y) < 8) {
                const monitor = this._monitor();
                if (monitor)
                    this._resizeTo(monitor.y + monitor.height);
                this._lastEdgePress = null;
                this._finishResize();
            } else {
                // Poll the current pointer once per frame, not every queued motion event.
                this._resizeTick = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 16, () => {
                    const [, pointerY, state] = global.get_pointer();
                    if (!(state & Clutter.ModifierType.BUTTON1_MASK)) {
                        this._resizeTick = 0;
                        this._finishResize();
                        return GLib.SOURCE_REMOVE;
                    }
                    try {
                        this._resizeTo(pointerY);
                    } catch (error) {
                        this._resizeTick = 0;
                        this._finishResize(false);
                        console.error('InfinityTerminal resize failed', error);
                        return GLib.SOURCE_REMOVE;
                    }
                    return this._resize ? GLib.SOURCE_CONTINUE : GLib.SOURCE_REMOVE;
                });
            }
        } catch (error) {
            this._finishResize(false);
            console.error('InfinityTerminal resize failed', error);
        }
        return Clutter.EVENT_STOP;
    }

    _resizeTo(pointerY) {
        const monitor = this._monitor();
        if (!monitor || !this._resize)
            return;
        const [, panelHeight] = Main.panel.get_transformed_size();
        if (pointerY <= monitor.y + panelHeight + 2) {
            const window = this._resize.window;
            this._finishResize(false);
            this._hide(window);
            return;
        }
        const top = monitor.y + this._topInset();
        const height = clampTerminalHeight(monitor.height, this._topInset(),
            pointerY + this._resize.offset - top);
        const full = isFullHeight(monitor.height, this._topInset(), height);
        if (full && !this._hardware?.height) {
            if (!this._fullHeight)
                this._resize.window.maximize();
        } else {
            if (this._fullHeight)
                this._resize.window.unmaximize();
            const rect = this._resize.window.get_frame_rect();
            if (rect.x !== monitor.x || rect.y !== top || rect.width !== monitor.width || rect.height !== height)
                this._resize.window.move_resize_frame(true, monitor.x, top, monitor.width, height);
        }
        this._fullHeight = full;
        this._syncResizeHandle();
    }

    _handleGesture(event) {
        if (event.type() !== Clutter.EventType.TOUCHPAD_SWIPE ||
            event.get_touchpad_gesture_finger_count() !== 3 ||
            !(Main.actionMode & (Shell.ActionMode.NORMAL | Shell.ActionMode.OVERVIEW)))
            return Clutter.EVENT_PROPAGATE;

        const phase = event.get_gesture_phase();
        if (phase === Clutter.TouchpadGesturePhase.BEGIN) {
            const window = this._findWindow();
            this._gesture = {dx: 0, dy: 0, direction: null,
                terminalOpen: this._pendingShow || !!(window && !window.minimized)};
            return Clutter.EVENT_PROPAGATE;
        }
        if (!this._gesture)
            return Clutter.EVENT_PROPAGATE;

        if (phase === Clutter.TouchpadGesturePhase.UPDATE &&
            this._gesture.direction === null) {
            const [dx, dy] = event.get_gesture_motion_delta_unaccelerated();
            this._gesture.dx += dx;
            this._gesture.dy += dy;
            const {dx: totalX, dy: totalY} = this._gesture;
            if (Math.hypot(totalX, totalY) >= SWIPE_DISTANCE)
                this._gesture.direction = Math.abs(totalY) > Math.abs(totalX) * 1.25
                    ? (totalY > 0 ? 'down' : 'up') : 'other';
        }

        const {direction, terminalOpen} = this._gesture;
        const handled = direction === 'down' || (direction === 'up' && terminalOpen);
        if (phase === Clutter.TouchpadGesturePhase.END ||
            phase === Clutter.TouchpadGesturePhase.CANCEL) {
            this._gesture = null;
            if (handled && phase === Clutter.TouchpadGesturePhase.END) {
                if (direction === 'down') {
                    this._finishDownGesture(terminalOpen);
                } else {
                    this._pendingShow = false;
                    const window = this._findWindow();
                    if (window && !window.minimized)
                        this._hide(window);
                    Main.overview.hide();
                }
            }
        }
        return handled ? Clutter.EVENT_STOP : Clutter.EVENT_PROPAGATE;
    }

    _hideForOverview() {
        this._closingWindow = null;
        this._sliding = false;
        if (this._sourceId) {
            GLib.Source.remove(this._sourceId);
            this._sourceId = 0;
        }
        this._finishResize();
        if (this._resizeHandle) this._resizeHandle.visible = false;
        this._hardware?.hide();
        this._pendingShow = false;
        const window = this._findWindow();
        if (!window || window.minimized)
            return;
        const actor = window.get_compositor_private();
        if (actor) {
            actor.remove_all_transitions();
            Main.wm.skipNextEffect(actor);
            actor.opacity = 0;
            actor.translation_y = 0;
        }
        window.minimize();
    }

    _finishDownGesture(terminalOpen = false) {
        if (terminalOpen) {
            this._hideForOverview();
            Main.overview.show();
            return;
        }
        const controls = Main.overview._overview.controls;
        const appGridOpen = Main.overview.visible &&
            (controls.dash?.showAppsButton?.checked ?? controls._stateAdjustment.value > 1.5);
        if (appGridOpen) {
            controls.dash.showAppsButton.checked = false;
        } else if (Main.overview.visible) {
            if (!this._overviewHiddenId)
                this._overviewHiddenId = Main.overview.connect('hidden', () => {
                    Main.overview.disconnect(this._overviewHiddenId);
                    this._overviewHiddenId = 0;
                    this._showTerminal();
                });
            Main.overview.hide();
        } else {
            this._showTerminal();
        }
    }

    _showTerminal({bounce = true} = {}) {
        this._pendingBounce = bounce;
        if (this._firstFrame) {
            this._pendingShow = true;
            return;
        }
        const window = this._findWindow();
        if (!window && this._pendingShow)
            return;
        if (!window || window.minimized || window === this._closingWindow)
            this._toggle({bounce});
        else {
            this._syncResizeHandle();
            window.activate(global.get_current_time());
        }
    }

    _findWindow() {
        if (this._window)
            return this._window;
        return global.get_window_actors()
            .map(actor => actor.meta_window)
            .find(window => this._isGhosTTY(window)) ?? null;
    }

    _connectRequest(key, action) {
        let previous = this._settings.get_int64(key);
        return this._settings.connect(`changed::${key}`, () => {
            const value = this._settings.get_int64(key);
            const requested = value > 0 && value !== previous;
            previous = value;
            if (requested)
                action();
        });
    }

    _monitor() {
        const monitors = Main.layoutManager.monitors ?? [];
        if (this._targetMonitor && monitors.includes(this._targetMonitor))
            return this._targetMonitor;
        return Main.layoutManager.primaryMonitor;
    }

    _topInset() {
        return this._panelHeight() + (this._hardware?.height ?? 0);
    }

    _panelHeight() {
        return this._monitor() === Main.layoutManager.primaryMonitor ? Main.panel.height : 0;
    }

    _selectMonitor() {
        this._targetMonitor = this._settings?.get_boolean?.('use-current-monitor')
            ? Main.layoutManager.currentMonitor : Main.layoutManager.primaryMonitor;
    }

    _spawn() {
        try {
            this._selectMonitor();
            const process = Gio.Subprocess.new(['systemctl', '--user', 'start', 'ghostty.service'], Gio.SubprocessFlags.NONE);
            process.wait_check_async(null, (proc, result) => {
                try {
                    proc.wait_check_finish(result);
                } catch (error) {
                    this._pendingShow = false;
                    Main.notifyError('InfinityTerminal', `${error}`);
                }
            });
        } catch (error) {
            this._pendingShow = false;
            Main.notifyError('InfinityTerminal', `${error}`);
        }
    }

    _clearFirstFrame() {
        if (this._firstFrame) {
            const {actor, id, destroyId, paintId, sourceId} = this._firstFrame;
            if (id) actor.disconnect(id);
            actor.disconnect(destroyId);
            if (paintId) global.stage.disconnect(paintId);
            if (sourceId) GLib.Source.remove(sourceId);
            this._firstFrame = null;
        }
    }

    _track(window, fresh, waitForFrame = false) {
        this._clearFirstFrame();
        if (this._sourceId) {
            GLib.Source.remove(this._sourceId);
            this._sourceId = 0;
        }
        if (this._unmanagedId && this._window)
            this._window.disconnect(this._unmanagedId);
        if (this._minimizedId && this._window)
            this._window.disconnect(this._minimizedId);
        for (const id of this._geometryIds)
            this._window?.disconnect(id);
        if (this._window !== window) {
            if (this._window) this._drawerBackdrop?.detach(this._window);
            this._closingWindow = null;
        }
        this._window = window;
        this._geometryIds = [
            window.connect('position-changed', () => { this._enforcePlacement(window); this._syncResizeHandle(); }),
            window.connect('size-changed', () => { this._enforcePlacement(window); this._syncResizeHandle(); }),
        ];
        if (fresh) {
            const actor = window.get_compositor_private();
            if (actor) {
                actor.remove_all_transitions();
                actor.opacity = 0;
                Main.wm.skipNextEffect(actor);
            }
            if (!this._pendingShow && !waitForFrame)
                window.minimize();
        }
        this._minimizedId = window.connect('notify::minimized', () => {
            // A native restore can bypass _reveal (e.g. a GTK activation).
            if (!window.minimized && !this._sliding && !this._firstFrame) {
                const actor = window.get_compositor_private();
                if (actor) actor.opacity = 255;
            }
            this._syncResizeHandle();
            if (Main.overview.visible)
                Main.overview._overview.controls._workspacesDisplay._updateWorkspacesViews();
        });
        this._unmanagedId = window.connect('unmanaged', () => {
            this._clearFirstFrame();
            if (this._sourceId) {
                GLib.Source.remove(this._sourceId);
                this._sourceId = 0;
            }
            this._window = null;
            this._closingWindow = null;
            this._sliding = false;
            this._finishResize(false);
            this._syncResizeHandle();
            this._unmanagedId = 0;
            this._minimizedId = 0;
            this._geometryIds = [];
        });
        const ready = () => {
            this._clearFirstFrame();
            this._sourceId = 0;
            if (this._pendingShow) {
                this._pendingShow = false;
                this._reveal(window, {bounce: this._pendingBounce ?? true});
            } else if (fresh) {
                this._place(window);
                const actor = window.get_compositor_private();
                if (actor)
                    Main.wm.skipNextEffect(actor);
                window.minimize();
            } else {
                this._place(window);
            }
            return GLib.SOURCE_REMOVE;
        };
        const actor = window.get_compositor_private();
        if (!actor || !fresh) {
            this._sourceId = GLib.idle_add(GLib.PRIORITY_DEFAULT, ready);
            return;
        }

        const pending = {actor, destroyId: actor.connect('destroy', () => this._clearFirstFrame())};
        this._firstFrame = pending;
        const prepare = () => {
            pending.sourceId = 0;
            if (!this._pendingShow) return ready();

            // The first Wayland buffer is often Ghostty's centered 800x600
            // default. Keep the drawer and widgets hidden until the compositor
            // has painted the requested width, even if the pointer is moving.
            this._selectMonitor();
            const placed = () => {
                const monitor = this._monitor();
                const frame = window.get_frame_rect();
                return !monitor?.width || (frame.x === monitor.x && frame.width === monitor.width &&
                    actor.width >= monitor.width);
            };
            if (placed()) return ready();
            this._place(window);
            pending.paintId = global.stage.connect('after-paint', () => {
                if (placed()) ready();
            });
            // A constrained client or a monitor change must not strand the
            // drawer invisibly. The normal reveal path retries placement.
            pending.sourceId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 1000, () => {
                pending.sourceId = 0;
                return ready();
            });
            return GLib.SOURCE_REMOVE;
        };
        if (waitForFrame)
            pending.id = actor.connect('first-frame', prepare);
        else
            pending.sourceId = GLib.idle_add(GLib.PRIORITY_DEFAULT, prepare);
    }

    _enforcePlacement(window) {
        if (window !== this._window || window.minimized || this._firstFrame ||
            this._resize || this._placementId)
            return;
        this._placementId = GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
            this._placementId = 0;
            if (window !== this._window || window.minimized || this._resize || this._firstFrame)
                return GLib.SOURCE_REMOVE;
            const monitor = this._monitor();
            if (!monitor)
                return GLib.SOURCE_REMOVE;
            const rect = window.get_frame_rect();
            if (this._pullHandle?.active) {
                // A late client configure can undo the first placement. Keep
                // the pull's preview height while correcting its width.
                if (rect.x !== monitor.x || rect.width !== monitor.width)
                    this._place(window);
                return GLib.SOURCE_REMOVE;
            }
            const height = clampTerminalHeight(monitor.height, this._topInset(),
                monitor.height * this._settings.get_double('height-ratio'));
            const full = isFullHeight(monitor.height, this._topInset(), height);
            if ((!full || this._hardware?.height || !window.is_maximized()) &&
                (rect.x !== monitor.x || rect.y !== monitor.y + this._topInset() ||
                 rect.width !== monitor.width || rect.height !== height))
                this._place(window);
            return GLib.SOURCE_REMOVE;
        });
    }

    _place(window) {
        const monitor = this._monitor();
        if (!monitor)
            return;
        const y = monitor.y + this._topInset();
        const height = clampTerminalHeight(monitor.height, this._topInset(),
            this._pullHandle?.previewHeight ?? monitor.height * this._settings.get_double('height-ratio'));
        this._fullHeight = isFullHeight(monitor.height, this._topInset(), height);
        const maximize = this._fullHeight && !this._hardware?.height;
        const rect = window.get_frame_rect();
        const maximized = window.maximized_horizontally || window.maximized_vertically;
        if (!maximize || !window.is_maximized() || rect.x !== monitor.x || rect.y !== y) {
            if (maximized) window.unmaximize();
            if (maximized || rect.x !== monitor.x || rect.y !== y ||
                rect.width !== monitor.width || rect.height !== height)
                window.move_resize_frame(true, monitor.x, y, monitor.width, height);
            if (maximize) window.maximize();
        }
        this._syncResizeHandle();
    }

    _toggle({bounce = true} = {}) {
        this._pendingBounce = bounce;
        if (this._firstFrame) {
            this._pendingShow = !this._pendingShow;
            return;
        }
        const window = this._findWindow();
        if (!window) {
            this._pendingShow = !this._pendingShow;
            if (this._pendingShow) this._spawn();
        } else if (window.minimized || window === this._closingWindow) {
            this._reveal(window, {bounce});
        } else {
            this._hide(window);
        }
    }

    _offscreenOffset(window) {
        // Include the hardware strip, panel inset and shadow, not just client height.
        return -window.get_frame_rect().height - this._topInset() - 16;
    }

    _reveal(window, {bounce = true} = {}) {
        const reversing = window === this._closingWindow;
        this._selectMonitor();
        this._closingWindow = null;
        this._sliding = true;
        const actor = window.get_compositor_private();
        if (actor) {
            actor.remove_all_transitions();
            if (!reversing) actor.opacity = 0;
            Main.wm.skipNextEffect(actor);
        }
        window.unminimize();
        this._place(window);
        if (actor) {
            if (!reversing) actor.translation_y = this._offscreenOffset(window);
            actor.opacity = 255;
        }
        this._syncResizeHandle();
        window.activate(global.get_current_time());
        this._sourceId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 25, () => {
            this._sourceId = 0;
            if (window !== this._window || window.minimized)
                return GLib.SOURCE_REMOVE;
            if (this._pullHandle?.active) {
                this._pullHandle.apply();
                return GLib.SOURCE_REMOVE;
            }
            // The panel press must finish before handing keyboard focus to the client.
            global.stage.set_key_focus(null);
            window.activate(global.get_current_time());
            const actor = window.get_compositor_private();
            if (actor) {
                const animate = St.Settings.get().enable_animations;
                const settled = () => {
                    this._sliding = false;
                    this._syncResizeHandle();
                };
                if (!bounce) {
                    actor.ease({translation_y: 0, duration: animate ? 120 : 0,
                        mode: Clutter.AnimationMode.EASE_OUT_CUBIC, onComplete: settled});
                    return GLib.SOURCE_REMOVE;
                }
                actor.ease({translation_y: animate ? 24 : 0, duration: animate ? 420 : 0,
                    mode: Clutter.AnimationMode.EASE_IN_CUBIC,
                    onComplete: () => {
                        if (window !== this._window || window.minimized) return;
                        if (!animate) { settled(); return; }
                        actor.ease({translation_y: 0, duration: 460,
                            mode: Clutter.AnimationMode.EASE_OUT_ELASTIC, onComplete: settled});
                    }});
            }
            return GLib.SOURCE_REMOVE;
        });
    }

    _hide(window) {
        if (window === this._closingWindow)
            return;
        if (this._firstFrame && window === this._window) {
            this._pendingShow = false;
            return;
        }
        this._closingWindow = window;
        this._sliding = true;
        this._finishResize();
        if (this._sourceId) {
            GLib.Source.remove(this._sourceId);
            this._sourceId = 0;
        }
        this._syncResizeHandle();

        const actor = window.get_compositor_private();
        const finish = () => {
            if (this._closingWindow !== window)
                return;
            const currentActor = window.get_compositor_private();
            // Mutter may keep the minimized actor mapped for another frame.
            // Hide it before returning its translation to the resting position.
            if (currentActor) {
                Main.wm.skipNextEffect(currentActor);
                currentActor.opacity = 0;
            }
            window.minimize();
            if (currentActor)
                currentActor.translation_y = 0;
            this._closingWindow = null;
            this._sliding = false;
            this._syncResizeHandle();
        };
        if (!actor) {
            finish();
            return;
        }
        actor.remove_all_transitions();
        actor.ease({
            translation_y: this._offscreenOffset(window),
            duration: St.Settings.get().enable_animations ? 250 : 0,
            mode: Clutter.AnimationMode.EASE_IN_CUBIC,
            onStopped: finish,
        });
    }
}
