// SPDX-License-Identifier: GPL-3.0-or-later
import Gdk from 'gi://Gdk?version=4.0';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Graphene from 'gi://Graphene';
import Gsk from 'gi://Gsk?version=4.0';
import Gtk from 'gi://Gtk?version=4.0';

const color = value => {
    const rgba = new Gdk.RGBA();
    rgba.parse(value);
    return rgba;
};

const lining = color('#504e60');
const shadow = color('rgba(20, 13, 46, 0.42)');
const paper = color('#f7f3ff');
const edge = color('#b7a0ec');
const ink = color('#aeafbf');
const axis = new Graphene.Vec3().init(1, 0, 0);
const rect = (x, y, w, h) => new Graphene.Rect().init(x, y, w, h);
const point = (x, y) => new Graphene.Point({x, y});

function panel(snapshot, fill, bounds, radius) {
    snapshot.push_rounded_clip(new Gsk.RoundedRect().init_from_rect(bounds, radius));
    snapshot.append_color(fill, bounds);
    snapshot.pop();
}

// Infinity's 64-unit folder artwork shares a tab and front panel. Reuse the
// actual paintable for the face so each folder keeps its symbol and emblems.
export function drawFolder(snapshot, icon, size, progress, stock = false) {
    // The remaining Kora places use a wider 48-unit drawing. Express both
    // hinges in the same 64-unit space and preserve Kora's individual colors.
    const bottom = stock ? 53 : 56;
    const cover = stock ? rect(3, 16, 58, 37) : rect(5, 21, 54, 35);
    const radius = stock ? 5 : 6;
    snapshot.save();
    snapshot.scale(size / 64, size / 64);
    icon.snapshot(snapshot, 64, 64);
    panel(snapshot, stock ? shadow : lining, cover, radius);

    const lift = 12 * progress + (stock ? 3 : 0);
    snapshot.save();
    snapshot.translate(point(32, 54));
    snapshot.rotate(-5 * progress);
    panel(snapshot, edge, rect(-21, -32 - lift, 42, 31), 3);
    snapshot.restore();
    snapshot.save();
    snapshot.translate(point(32, 51));
    snapshot.rotate(5 * progress);
    panel(snapshot, paper, rect(-20, -31 - lift, 41, 31), 3);
    panel(snapshot, ink, rect(-15, -26 - lift, 12, 1.4), .7);
    panel(snapshot, ink, rect(-15, -23 - lift, 24, 1.4), .7);
    snapshot.restore();

    // Tilt the cover toward the viewer around the bottom edge. Keep its
    // projected width inside the icon cell even at full extension.
    snapshot.translate(point(32, bottom));
    if (stock) {
        snapshot.perspective(370);
        snapshot.rotate_3d(-57 * progress, axis);
    } else {
        snapshot.scale(1 + .052 * progress, 1 - .225 * progress);
    }
    snapshot.translate(point(-32, -bottom));
    snapshot.push_rounded_clip(new Gsk.RoundedRect().init_from_rect(cover, radius));
    icon.snapshot(snapshot, 64, 64);
    snapshot.pop();
    snapshot.restore();
}

// Moving a desktop file can replace every FileItem while Nautilus is still
// working. Carry only short-lived feedback across that rebuild, keyed by URI.
const visible = new Map();
const holds = new Map();

export function holdFolder(uri, milliseconds) {
    if (!uri || !Gtk.Settings.get_default().gtk_enable_animations)
        return;
    if (holds.has(uri))
        GLib.source_remove(holds.get(uri));
    const timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, milliseconds, () => {
        holds.delete(uri);
        visible.get(uri)?._sync();
        return GLib.SOURCE_REMOVE;
    });
    holds.set(uri, timer);
    visible.get(uri)?._sync();
    // A delayed rejection must not close a newer drop on the same folder.
    return () => {
        if (holds.get(uri) !== timer)
            return;
        GLib.source_remove(timer);
        holds.delete(uri);
        visible.get(uri)?._sync();
    };
}

export const FolderPicture = GObject.registerClass(
class InfinityFolderPicture extends Gtk.Picture {
    trackFolder(uri, customIcon) {
        this._uri = uri;
        this.connect('notify::paintable', () => {
            const file = customIcon || this.get_paintable()?.get_file?.()?.get_path();
            if (!file)
                return;
            const name = GLib.path_get_basename(file);
            this._stock = file.includes('/kora/places/') && name.startsWith('folder') &&
                !GLib.file_test('/usr/share/infinityos/folder-icons/' + name, GLib.FileTest.IS_REGULAR);
        });
        this._progress = 0;
        this.connect('map', () => {
            visible.set(uri, this);
            this._progress = holds.has(uri) ? 1 : 0;
        });
        this.connect('unmap', () => {
            if (visible.get(uri) === this)
                visible.delete(uri);
            this._hover = false;
            if (this._tick)
                this.remove_tick_callback(this._tick);
            this._tick = 0;
        });
    }

    setDragHover(active) {
        if (this._hover === active)
            return;
        this._hover = active;
        this._sync();
    }

    _sync() {
        const enabled = this.get_settings().gtk_enable_animations;
        const target = enabled && (this._hover || holds.has(this._uri)) ? 1 : 0;
        if (this._tick)
            this.remove_tick_callback(this._tick);
        this._tick = 0;
        if (!enabled || !this.get_mapped() || this._progress === target) {
            this._progress = target;
            this.queue_draw();
            return;
        }

        const from = this._progress;
        const start = GLib.get_monotonic_time();
        const duration = (target ? 270000 : 295000) * Math.sqrt(Math.abs(target - from));
        this._tick = this.add_tick_callback((_picture, clock) => {
            const t = Math.max(0, Math.min(1, (clock.get_frame_time() - start) / duration));
            this._progress = from + (target - from) * (1 - (1 - t) ** 3);
            this.queue_draw();
            if (t < 1)
                return GLib.SOURCE_CONTINUE;
            this._tick = 0;
            return GLib.SOURCE_REMOVE;
        });
    }

    vfunc_snapshot(snapshot) {
        const icon = this.get_paintable();
        if (!this._progress || !icon || this.get_width() !== this.get_height() ||
            !this.get_settings().gtk_enable_animations) {
            super.vfunc_snapshot(snapshot);
            return;
        }
        drawFolder(snapshot, icon, this.get_width(), this._progress, this._stock);
    }
});
