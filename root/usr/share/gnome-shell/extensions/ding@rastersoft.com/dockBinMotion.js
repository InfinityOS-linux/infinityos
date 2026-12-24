// SPDX-License-Identifier: GPL-3.0-or-later
import Clutter from 'gi://Clutter';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {RECYCLE_MS, DROP_MS, HOVER_MS, drawBin} from './binMotion.js';

// Docks reuse their St.Icon renderers by index. Attach motion to the Bin
// item, follow magnification and release its renderer before it is reused.
export class DockBinMotion {
    constructor(item, actor, finished) {
        this.item = item;
        this.actor = actor;
        this.finished = finished;
        this.opacity = actor.opacity;
        this.open = 0;
        this.area = new St.DrawingArea({reactive: false, width: 128, height: 176});
        this.area.connect('repaint', area => {
            const cr = area.get_context();
            try {
                cr.scale(2, 2);
                cr.translate(0, 24);
                drawBin(cr, this.full, this.open, this.drop, this.recycle);
            } finally {
                cr.$dispose();
            }
        });
        this.area.connect('destroy', () => this._finish());
        actor.get_parent().add_child(this.area);
        this.destroyId = item.connect('destroy', () => {
            this.destroyId = 0;
            this.destroy();
        });
        item._binMotion = this;
        this.sync();
    }

    sync() {
        // Closing the confirmation dialog can remove a Files icon and
        // change the Bin's index while the recycling arrows are still playing.
        const actor = this.item._renderer;
        if (!actor?.visible || Main.sessionMode.isLocked ||
            !St.Settings.get().enable_animations || St.Settings.get().reduced_motion === St.ReducedMotion.REDUCE) {
            this.destroy();
            return;
        }
        this.actor = actor;
        const parent = actor.get_parent();
        if (!parent || !this.area.get_parent()) {
            this.destroy();
            return;
        }
        const size = actor.width * actor.scale_x;
        this.area.set_scale(size / 128, size / 128);
        this.area.set_position(actor.x + actor.translation_x, actor.y + actor.translation_y - size * .375);
        if (actor.opacity)
            this.opacity = actor.opacity;
        this.area.opacity = this.opacity;
        actor.opacity = 0;
    }

    play(mode, full) {
        if (this.mode === mode && (mode === 'enter' || mode === 'leave'))
            return;
        this.timeline?.stop();
        this.mode = mode;
        this.full = full;
        const from = this.open;
        const duration = mode === 'recycle' ? RECYCLE_MS : mode === 'drop' ? DROP_MS : HOVER_MS;
        this.timeline = new Clutter.Timeline({actor: this.area, duration});
        const draw = ms => {
            const remaining = (1 - ms / duration) ** 3;
            this.open = mode === 'enter' ? 1 - (1 - from) * remaining : from * remaining;
            this.recycle = mode === 'recycle' ? ms : null;
            this.drop = mode === 'drop' ? ms : null;
            this.area.queue_repaint();
        };
        this.timeline.connect('new-frame', (_, ms) => draw(ms));
        this.timeline.connect('completed', () => {
            if (mode !== 'enter')
                this.destroy();
        });
        draw(0);
        this.timeline.start();
    }

    destroy() {
        this.area?.destroy();
    }

    _finish() {
        this.timeline?.stop();
        this.area = null;
        delete this.item._binMotion;
        if (this.destroyId) {
            this.item.disconnect(this.destroyId);
            const actor = this.item._renderer;
            if (actor && actor._icon === this.item._icon && !actor.opacity)
                actor.opacity = this.opacity;
        }
        this.finished();
    }
}
