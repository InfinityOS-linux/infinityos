// SPDX-License-Identifier: GPL-3.0-or-later
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Graphene from 'gi://Graphene';
import Gtk from 'gi://Gtk?version=4.0';
import {BURN_MS, DROP_MS, HOVER_MS, drawBin, watchEmpty} from '../binMotion.js';

// DING rebuilds the entire grid after a file moves. Keep just the event
// timestamp across rebuilds, never the removed widget or its frame clock.
let current = null;
let effect = null;
const now = () => GLib.get_monotonic_time() / 1000;

function start(burn, full) {
    if (!Gtk.Settings.get_default().gtk_enable_animations)
        return;
    effect = {start: now(), burn, full};
    current?.animate();
}

export function watchDesktopBin(app) {
    const stop = watchEmpty(() => start(true, true));
    app.connect('shutdown', stop);
}

export function droppedInBin(full) {
    start(false, full);
}

export const BinPicture = GObject.registerClass(
class InfinityBinPicture extends Gtk.Picture {
    trackBin() {
        this.set_overflow(Gtk.Overflow.VISIBLE);
        this._open = 0;
        this.connect('map', () => {
            current = this;
            if (effect)
                this.animate();
        });
        this.connect('unmap', () => {
            if (current === this)
                current = null;
            if (this._tick)
                this.remove_tick_callback(this._tick);
            this._tick = 0;
            this._open = 0;
            this._hover = false;
        });
    }

    setDragHover(active) {
        if (this._hover === active)
            return;
        this._hover = active;
        if (active)
            effect = null;
        this.animate();
    }

    animate() {
        if (!this.get_mapped() || !this.get_settings().gtk_enable_animations)
            return;
        if (this._tick)
            this.remove_tick_callback(this._tick);
        const start = now();
        const from = this._open;
        const to = this._hover ? 1 : 0;
        this._tick = this.add_tick_callback(() => {
            const t = Math.min(1, (now() - start) / HOVER_MS);
            this._open = to + (from - to) * (1 - t) ** 3;
            if (effect && now() - effect.start >= (effect.burn ? BURN_MS : DROP_MS))
                effect = null;
            this.queue_draw();
            if (effect || (from !== to && t < 1))
                return GLib.SOURCE_CONTINUE;
            this._tick = 0;
            return GLib.SOURCE_REMOVE;
        });
    }

    vfunc_snapshot(snapshot) {
        const size = this.get_width();
        const settings = this.get_settings();
        if ((!this._open && !effect) || !size || !settings.gtk_enable_animations ||
            settings.gtk_icon_theme_name !== 'kora') {
            super.vfunc_snapshot(snapshot);
            return;
        }
        const rect = new Graphene.Rect().init(0, -size * .375, size, size * 1.375);
        const cr = snapshot.append_cairo(rect);
        try {
            cr.scale(size / 64, size / 64);
            const ms = effect ? now() - effect.start : null;
            drawBin(cr, effect?.full ?? this.full, this._open, effect?.burn ? null : ms,
                effect?.burn ? ms : null);
        } finally {
            cr.$dispose();
        }
    }
});
