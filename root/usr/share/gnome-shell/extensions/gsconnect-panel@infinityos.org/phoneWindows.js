// SPDX-License-Identifier: GPL-3.0-or-later
import Blur from 'gi://Blur';
import Clutter from 'gi://Clutter';
import Graphene from 'gi://Graphene';
import Meta from 'gi://Meta';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const APP = 'org.gnome.Shell.Extensions.GSConnect';
const APP_IDS = new Set([APP, APP + '.Preferences', 'gsconnect', 'gsconnect-preferences']);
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
        if (!win || !(APP_IDS.has(win.get_gtk_application_id()) || APP_IDS.has(win.get_wm_class())) ||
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
        const settings = St.Settings.get();
        if (animate && monitor && !win.is_maximized() && !win.fullscreen &&
            settings.enable_animations && settings.reduced_motion !== St.ReducedMotion.REDUCE &&
            !Main.overview.visible && !actor.transform_set)
            this.slideIn(actor, monitor);
    }

    slideIn(actor, monitor) {
        // GNOME finishes its own map effect by removing every actor transition
        // and resetting translation_y. Keep our transform on its own frame clock.
        const entry = this.windows.get(actor);
        const timeline = new Clutter.Timeline({actor, duration: 420});
        const distance = Math.max(0, monitor.y + monitor.height - actor.meta_window.get_buffer_rect().y);
        const move = progress => {
            const transform = new Graphene.Matrix();
            transform.init_translate(new Graphene.Point3D({x: 0, y: distance * (1 - progress), z: 0}));
            actor.set_transform(transform);
        };
        entry.timeline = timeline;
        move(0);
        timeline.set_progress_mode(Clutter.AnimationMode.EASE_OUT_CUBIC);
        timeline.connect('new-frame', () => move(timeline.get_progress()));
        timeline.connect('completed', () => {
            actor.set_transform(null);
            entry.timeline = null;
        });
        timeline.start();
    }

    detach(actor) {
        const {backdrop, ids, timeline} = this.windows.get(actor);
        for (const [object, id] of ids)
            object.disconnect(id);
        if (timeline) {
            timeline.stop();
            actor.set_transform(null);
        }
        backdrop.destroy();
        this.windows.delete(actor);
    }

    destroy() {
        global.window_manager.disconnect(this.onMap);
        for (const actor of this.windows.keys())
            this.detach(actor);
    }
}
