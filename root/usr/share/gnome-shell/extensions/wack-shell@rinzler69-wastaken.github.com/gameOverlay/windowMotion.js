// SPDX-License-Identifier: GPL-3.0-or-later
import Cairo from 'cairo';
import Clutter from 'gi://Clutter';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

// Paint a single premultiplied texture, then scale it on the compositor.
// Its inner 80% matches the static backdrop. No per-frame Cairo repaint.
function paintWave(area) {
    const cr = area.get_context();
    try {
        const [width, height] = area.get_surface_size();
        const cx = width / 2, cy = height / 2;
        const ink = new Cairo.RadialGradient(cx, cy, 0, cx, cy, cx);
        for (const [at, red, green, blue, alpha] of [
            // Dusk Violet, from the deep #40368D band through the #9991E3 rim.
            [0, 2, 2, 9, .79], [.80, 2, 2, 9, .79], [.87, 11, 12, 31, .79],
            [.905, 34, 30, 82, .74], [.929, 64, 54, 141, .82],
            [.939, 153, 145, 227, .90], [.942, 224, 222, 255, .92],
            [.945, 153, 145, 227, .80], [.951, 113, 104, 199, .46],
            [.97, 81, 72, 163, .16], [1, 64, 54, 141, 0],
        ]) ink.addColorStopRGBA(at, red / 255, green / 255, blue / 255, alpha);
        cr.setSource(ink);
        cr.paint();
    } finally { cr.$dispose(); }
}

export function motionEnabled() {
    const settings = St.Settings.get();
    return settings.enable_animations && settings.reduced_motion !== St.ReducedMotion.REDUCE;
}

// Keep one live page. In particular, never retain a snapshot of the OBS password
// or wait for an outgoing animation before releasing voice and media resources.
export function revealTab(page, direction) {
    page.remove_all_transitions();
    page.opacity = 255;
    page.translation_x = 0;
    if (!motionEnabled()) return;
    const rtl = page.get_text_direction() === Clutter.TextDirection.RTL;
    page.translation_x = (rtl ? -1 : 1) * direction * 14 * St.ThemeContext.get_for_stage(global.stage).scale_factor;
    page.opacity = 72;
    page.ease({opacity: 255, translation_x: 0, duration: 165, mode: Clutter.AnimationMode.EASE_OUT_CUBIC});
}

function inert(actor) {
    if (actor.reactive) actor.reactive = false;
    for (const child of actor.get_children()) inert(child);
}

const clamp = x => Math.min(1, Math.max(0, x));

// The main window and mini HUD intentionally use separate position settings.
export class WindowMotion {
    constructor(root, shade, layer, handle, monitor, prefs, save) {
        this.root = root;
        this.shade = shade;
        this.layer = layer;
        this.monitor = monitor;
        this.prefs = prefs;
        this.save = save;
        root.clip_to_allocation = true;
        handle.connect('button-press-event', (_actor, event) => {
            if (event.get_button() !== 1) return Clutter.EVENT_PROPAGATE;
            this._settle();
            const [x, y] = event.get_coords();
            this.drag = [x - layer.x, y - layer.y];
            return Clutter.EVENT_STOP;
        });
        root.connect('captured-event', (_actor, event) => {
            if (!this.drag) return Clutter.EVENT_PROPAGATE;
            const type = event.type();
            if (type === Clutter.EventType.BUTTON_RELEASE && event.get_button() === 1) {
                this._commit();
                return Clutter.EVENT_STOP;
            }
            if (type !== Clutter.EventType.MOTION) return Clutter.EVENT_PROPAGATE;
            if (!(event.get_state() & Clutter.ModifierType.BUTTON1_MASK)) {
                this._commit();
                return Clutter.EVENT_PROPAGATE;
            }
            const [x, y] = event.get_coords();
            if (this.dx > 0) prefs.panelX = clamp((x - this.drag[0] - this.pad) / this.dx);
            if (this.dy > 0) prefs.panelY = clamp((y - this.drag[1] - this.pad) / this.dy);
            this._place();
            return Clutter.EVENT_STOP;
        });
    }

    _commit() {
        if (!this.drag) return;
        this.drag = null;
        this.save();
    }

    layout(width, height, factor) {
        const {width: sw, height: sh} = this.monitor;
        this.pad = Math.min(18, Math.round(Math.min(sw, sh) * .018));
        this.width = width * factor;
        this.height = height * factor;
        this.dx = Math.max(0, sw - this.width - 2 * this.pad);
        this.dy = Math.max(0, sh - this.height - 2 * this.pad);
        this.layer.set_size(width, height);
        this.layer.set_scale(factor, factor);
        this._place();
    }

    _place() {
        const {panelX, panelY} = this.prefs;
        const x = panelX < 0 ? Math.min(this.pad + this.dx, this.monitor.width * .024, 48)
            : this.pad + this.dx * clamp(panelX);
        const y = this.pad + this.dy * clamp(panelY);
        this.layer.set_position(Math.round(x), Math.round(y));
    }

    _settle() {
        this.shade.opacity = 255;
        this.wave?.destroy();
        this.wave = null;
        this.layer.remove_all_transitions();
        this.layer.opacity = 255;
    }

    _animate(open, done) {
        const {width, height} = this.monitor;
        const x = this.layer.x + this.width / 2, y = this.layer.y + this.height / 2;
        const radius = Math.hypot(Math.max(x, width - x), Math.max(y, height - y));
        const size = 1024;
        const full = radius / (.4 * size);
        if (!this.wave) {
            this.wave = new St.DrawingArea({width: size, height: size});
            this.wave.set_pivot_point(.5, .5);
            this.wave.connect('repaint', paintWave);
            this.root.insert_child_below(this.wave, this.layer);
            this.shade.opacity = 0;
            const start = open ? .001 : full;
            this.wave.set_scale(start, start);
        }
        // Reverse from the current radius if the shortcut is pressed mid-wave.
        const wave = this.wave;
        const duration = open ? 840 : Math.max(50, Math.round(560 * Math.min(1, wave.scale_x / full)));
        wave.remove_all_transitions();
        wave.set_position(x - size / 2, y - size / 2);
        const end = open ? full : .001;
        this.layer.remove_all_transitions();
        if (open) this.layer.opacity = 0;
        this.layer.ease({opacity: open ? 255 : 0, duration: open ? 270 : Math.min(duration, 190),
            delay: open ? 25 : Math.max(0, duration - 190),
            mode: open ? Clutter.AnimationMode.EASE_OUT_QUAD : Clutter.AnimationMode.EASE_IN_QUAD});
        wave.ease({scale_x: end, scale_y: end, duration,
            mode: Clutter.AnimationMode.LINEAR, onComplete: done});
    }

    show() {
        if (motionEnabled()) this._animate(true, () => this._settle());
    }

    pin() {
        this._commit();
        // Pinning is possible while the opening wave is still expanding.
        this.wave?.remove_all_transitions();
        this._settle();
        this.shade.hide();
        this.root.reactive = this.root.can_focus = false;
        for (const actor of this.root.get_children())
            if (actor !== this.layer) actor.hide();
    }

    hide(done) {
        this._commit();
        // Let the game receive input immediately, even during the exit animation.
        Main.layoutManager.removeChrome(this.root);
        inert(this.root);
        Main.uiGroup.insert_child_below(this.root, Main.layoutManager.screenShieldGroup);
        this._animate(false, done);
    }
}
