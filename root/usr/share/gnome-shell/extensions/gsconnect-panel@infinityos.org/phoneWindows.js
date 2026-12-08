// SPDX-License-Identifier: GPL-3.0-or-later
import Blur from 'gi://Blur';
import Clutter from 'gi://Clutter';
import Meta from 'gi://Meta';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const APP = 'org.gnome.Shell.Extensions.GSConnect';
const WINDOW_TYPES = [Meta.WindowType.NORMAL, Meta.WindowType.DIALOG, Meta.WindowType.MODAL_DIALOG];

export class PhoneWindows {
    constructor() {
        this.windows = new Map();
        this.onMap = global.window_manager.connect_after('map', (_wm, actor) => this.attach(actor, true));
        for (const actor of global.get_window_actors())
            this.attach(actor, false);
    }

    attach(actor, animate) {
        const win = actor.meta_window;
        const id = win?.get_gtk_application_id() ?? win?.get_wm_class();
        if (![APP, APP + '.Preferences', 'gsconnect', 'gsconnect-preferences'].includes(id) ||
            !WINDOW_TYPES.includes(win.get_window_type()) || this.windows.has(actor))
            return;

        const backdrop = new St.Widget({name: 'infinity-phone-glass', reactive: false});
        const effect = new Blur.BlurEffect({mode: Blur.BlurMode.BACKGROUND, brightness: 0.94});
        backdrop.add_effect(effect);
        actor.insert_child_at_index(backdrop, 0);
        const context = St.ThemeContext.get_for_stage(global.stage);
        const resize = () => {
            const frame = win.get_frame_rect();
            const buffer = win.get_buffer_rect();
            backdrop.set_position(frame.x - buffer.x, frame.y - buffer.y);
            backdrop.set_size(frame.width, frame.height);
            effect.radius = 36 * context.scale_factor;
            effect.corner_radius = win.is_maximized() || win.fullscreen ? 0 : 24 * context.scale_factor;
        };
        const ids = [
            [win, win.connect('size-changed', resize)],
            [context, context.connect('notify::scale-factor', resize)],
            [actor, actor.connect('destroy', () => this.detach(actor))],
        ];
        this.windows.set(actor, {backdrop, ids});
        resize();

        const monitor = Main.layoutManager.monitors[win.get_monitor()];
        if (animate && monitor && !win.is_maximized() && !win.fullscreen && St.Settings.get().enable_animations) {
            const offset = Math.max(0, monitor.y + monitor.height - win.get_frame_rect().y);
            actor.translation_y = offset;
            actor.ease({translation_y: 0, duration: 280, mode: Clutter.AnimationMode.EASE_OUT_CUBIC});
        }
    }

    detach(actor) {
        const {backdrop, ids} = this.windows.get(actor);
        for (const [object, id] of ids)
            object.disconnect(id);
        actor.remove_transition('translation-y');
        actor.translation_y = 0;
        backdrop.destroy();
        this.windows.delete(actor);
    }

    destroy() {
        global.window_manager.disconnect(this.onMap);
        for (const actor of this.windows.keys())
            this.detach(actor);
    }
}
