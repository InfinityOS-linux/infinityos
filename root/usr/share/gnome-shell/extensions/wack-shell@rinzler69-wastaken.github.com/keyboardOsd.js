// SPDX-License-Identifier: GPL-3.0-or-later
import Clutter from 'gi://Clutter';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {InjectionManager} from 'resource:///org/gnome/shell/extensions/extension.js';

// Keep Shell's own window, bar animation, monitor selection and timeout. Its
// osd-window class is also the target of InfinityOS's existing popup blur.
export class KeyboardOsd {
    constructor() {
        this._active = new Map();
        this._hooks = new InjectionManager();
        const manager = Main.osdWindowManager;
        if (!manager?._showOsdWindow) return;
        this._hooks.overrideMethod(manager, '_showOsdWindow', original =>
            (index, icon, label, level, maxLevel) => {
                const osd = manager._osdWindows[index];
                const name = icon?.get_names?.()[0] ?? '';
                const muted = name.startsWith('audio-volume-muted');
                const supported = name.startsWith('audio-volume-') ||
                    name.startsWith('display-brightness') || name.startsWith('keyboard-brightness');
                if (!osd?._hbox || !supported || (!muted && !Number.isFinite(level))) {
                    this._restore(osd);
                    return original.call(manager, index, icon, label, level, maxLevel);
                }

                const value = muted ? 0 : Math.max(0, level);
                const result = original.call(manager, index, icon, null, value, maxLevel);
                // Position after Shell and V-Shell have applied their defaults.
                this._place(osd, index, value, label);
                return result;
            });
    }

    _place(osd, index, value, label) {
        let state = this._active.get(osd);
        if (!state) {
            const percent = new St.Label({style_class: 'infinity-osd-value',
                y_align: Clutter.ActorAlign.CENTER});
            state = {percent, x: osd.x_align, y: osd.y_align,
                dx: osd.translation_x, dy: osd.translation_y};
            this._active.set(osd, state);
            osd._hbox.add_style_class_name('infinity-osd');
            osd._hbox.add_child(percent);
            osd.connectObject('hide', () => this._restore(osd),
                'destroy', () => this._active.delete(osd), this);
        }
        state.percent.text = `${Math.round(value * 100)}%`;
        state.percent.accessible_name = label ? `${label} ${state.percent.text}` : state.percent.text;
        const margin = 16 * St.ThemeContext.get_for_stage(global.stage).scale_factor;
        const monitor = Main.layoutManager.monitors[index];
        const workArea = Main.layoutManager.getWorkAreaForMonitor(index);
        osd.x_align = Clutter.ActorAlign.END;
        osd.y_align = Clutter.ActorAlign.START;
        osd.translation_x = -margin;
        osd.translation_y = margin + Math.max(0, workArea.y - monitor.y);
    }

    _restore(osd) {
        const state = this._active.get(osd);
        if (!state) return;
        this._active.delete(osd);
        osd.disconnectObject(this);
        state.percent.destroy();
        osd._hbox.remove_style_class_name('infinity-osd');
        osd.x_align = state.x;
        osd.y_align = state.y;
        osd.translation_x = state.dx;
        osd.translation_y = state.dy;
    }

    destroy() {
        this._hooks.clear();
        for (const osd of this._active.keys()) this._restore(osd);
    }
}
