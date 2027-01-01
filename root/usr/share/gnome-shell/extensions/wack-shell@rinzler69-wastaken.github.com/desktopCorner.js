// SPDX-License-Identifier: GPL-3.0-or-later
import Gio from 'gi://Gio';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {PressureBarrier} from 'resource:///org/gnome/shell/ui/layout.js';

const TYPES = new Set([Meta.WindowType.NORMAL, Meta.WindowType.DIALOG,
    Meta.WindowType.MODAL_DIALOG, Meta.WindowType.UTILITY]);

// Store IDs, never Meta.Window objects that might have been unmanaged. Only
// restore windows hidden by this gesture, on the workspace where it happened.
export class DesktopCorner {
    constructor() {
        this._hidden = new WeakMap();
        this._settings = new Gio.Settings({schema_id: 'org.gnome.desktop.interface'});
        this._settings.connectObject('changed::enable-hot-corners', () => this._sync(), this);
        Main.layoutManager.connectObject(
            'monitors-changed', () => this._sync(),
            'hot-corners-changed', () => this._sync(), this);
        Main.layoutManager.panelBox.connectObject('notify::allocation', () => this._sync(), this);
        Main.sessionMode.connectObject('updated', () => this._sync(), this);
        this._sync();
    }

    _clear() {
        this._pressure?.destroy();
        this._pressure = null;
        for (const barrier of this._edges ?? [])
            barrier.destroy();
        this._edges = [];
    }

    _sync() {
        this._clear();
        const monitor = Main.layoutManager.primaryMonitor;
        if (!monitor || !this._settings.get_boolean('enable-hot-corners') ||
            !Main.sessionMode.hasWindows || Main.sessionMode.isLocked)
            return;

        // Separate from V-Shell's top-left overview. Merely crossing the
        // volume/power indicators must not minimize anything.
        const x = monitor.x + monitor.width;
        const y = monitor.y;
        // Respect an explicitly relocated overview corner.
        if (Main.layoutManager.hotCorners.some(corner => corner?._x === x && corner._y === y))
            return;
        const size = 12 * St.ThemeContext.get_for_stage(global.stage).scale_factor;
        this._pressure = new PressureBarrier(75, 750, Shell.ActionMode.NORMAL);
        this._pressure.connect('trigger', () => {
            if (!Main.overview.visible && !monitor.inFullscreen && !Main.modalCount)
                this.toggle();
        });
        // Mutter delivers hits to only one of two overlapping barriers. Reuse
        // Shell's panel edge, which it replaces whenever panel allocation changes.
        const panelEdge = Main.layoutManager._rightPanelBarrier;
        this._pressure.setEventFilter(event => event.y > y + size);
        const edge = props => {
            const barrier = new Meta.Barrier({backend: global.backend, ...props});
            this._edges.push(barrier);
            return barrier;
        };
        this._pressure.addBarrier(edge({x1: x - size, y1: y, x2: x, y2: y,
            directions: Meta.BarrierDirection.POSITIVE_Y}));
        this._pressure.addBarrier(panelEdge ?? edge({x1: x, y1: y, x2: x, y2: y + size,
            directions: Meta.BarrierDirection.NEGATIVE_X}));
    }

    toggle() {
        if (!Main.sessionMode.hasWindows || Main.sessionMode.isLocked)
            return;
        const workspace = global.workspace_manager.get_active_workspace();
        const windows = global.display.sort_windows_by_stacking(workspace.list_windows())
            .filter(win => TYPES.has(win.get_window_type()) && !win.is_skip_taskbar());
        const visible = windows.filter(win => !win.minimized && win.can_minimize());
        const previous = this._hidden.get(workspace);
        if (previous && !visible.length) {
            this._hidden.delete(workspace);
            const live = new Map(windows.map(win => [win.get_stable_sequence(), win]));
            let top = null;
            for (const id of previous) {
                const win = live.get(id);
                if (win?.minimized) {
                    win.unminimize();
                    top = win;
                }
            }
            // Unminimizing alone leaves keyboard focus on the desktop.
            if (top)
                Main.activateWindow(top);
            return;
        }

        if (visible.length) {
            const hidden = new Set(windows.filter(win => win.minimized &&
                previous?.has(win.get_stable_sequence())).map(win => win.get_stable_sequence()));
            for (const win of visible) {
                hidden.add(win.get_stable_sequence());
                win.minimize();
            }
            this._hidden.set(workspace, hidden);
        }
    }

    destroy() {
        this._settings.disconnectObject(this);
        Main.layoutManager.disconnectObject(this);
        Main.layoutManager.panelBox.disconnectObject(this);
        Main.sessionMode.disconnectObject(this);
        this._clear();
    }
}
