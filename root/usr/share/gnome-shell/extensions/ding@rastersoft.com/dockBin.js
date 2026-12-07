// SPDX-License-Identifier: GPL-3.0-or-later
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Graphene from 'gi://Graphene';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

function binAt(x, y, margin = 0) {
    if (Main.overview.visible || Main.sessionMode.isLocked)
        return null;
    for (const dock of Main.overview.d2dl?.docks ?? []) {
        const actor = dock._trashIcon?._renderer;
        if (!actor?.is_mapped() || !actor.visible)
            continue;
        const [left, top] = actor.get_transformed_position();
        const [w, h] = actor.get_transformed_size();
        if (w > 0 && h > 0 && x >= left - margin && x < left + w + margin && y >= top - margin && y < top + h + margin)
            return {dock, actor, left, top, size: Math.min(w, h)};
    }
    return null;
}

export class DockBin {
    constructor() {
        this.app = Gio.DBusActionGroup.get(Gio.DBus.session, 'com.rastersoft.ding', '/com/rastersoft/ding');
        this.app.list_actions();
        this.selection = global.display.get_selection();
        this.ownerChanged = this.selection.connect('owner-changed', (_, type, owner) => {
            if (type !== Meta.SelectionType.SELECTION_DND)
                return;
            if (this.timer)
                GLib.source_remove(this.timer);
            this.timer = 0;
            if (!owner) {
                // GTK may still be reading the dropped file list from its source.
                if (this.target) {
                    this.timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 350, () => {
                        this.timer = 0;
                        this._close();
                        return GLib.SOURCE_REMOVE;
                    });
                }
                return;
            }
            this._close();
            if (!owner.get_mimetypes().includes('text/uri-list') ||
                !Main.overview.d2dl?.docks.some(dock => dock._trashIcon))
                return;
            this.timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 16, () => {
                this._track();
                return GLib.SOURCE_CONTINUE;
            });
        });
    }

    _track() {
        const [x, y] = global.get_pointer();
        const bin = binAt(x, y, 72);
        if (!bin || !this.app.has_action('dock-bin-target')) {
            this._close();
            return;
        }
        if (this.target?.actor !== bin.actor) {
            this._close();
            const [left, top, size] = [bin.left, bin.top, bin.size].map(Math.round);
            this.target = {actor: bin.actor, title: `Bin drop ${left},${top}@!T`, left, top, size};
            this.app.activate_action('dock-bin-target', new GLib.Variant('(iii)', [left, top, size]));
        }
        // Only pass picking through the dock when the real GTK window is at
        // the target. Until then the dock shields the window underneath.
        const target = this.target;
        if (!target.window)
            target.window = global.get_window_actors().find(a =>
                a.meta_window.customJS_ding && a.meta_window.title === target.title)?.meta_window;
        const rect = target.window?.get_frame_rect();
        const inside = rect && rect.x === target.left && rect.y === target.top &&
            x >= rect.x && x < rect.x + rect.width && y >= rect.y && y < rect.y + rect.height &&
            binAt(x, y)?.actor === bin.actor;
        if (inside && !this.chrome) {
            this.chrome = [bin.dock, bin.dock.struts, bin.dock.dwell].filter(Boolean);
            for (const actor of this.chrome)
                Shell.util_set_hidden_from_pick(actor, true);
        } else if (!inside) {
            this._restorePicking();
        }
    }

    _restorePicking() {
        for (const actor of this.chrome ?? [])
            if (actor.get_parent())
                Shell.util_set_hidden_from_pick(actor, false);
        this.chrome = null;
    }

    _close() {
        if (!this.target)
            return;
        this._restorePicking();
        this.target = null;
        this.app.activate_action('dock-bin-target', new GLib.Variant('(iii)', [0, 0, 0]));
    }

    feedbackAt(x, y) {
        const target = binAt(x, y);
        if (!target)
            return null;
        const {actor, dock} = target;
        function geometry() {
            if (dock._trashIcon?._renderer !== actor || !actor.is_mapped())
                return null;
            const [left, top] = actor.get_transformed_position();
            const [w, h] = actor.get_transformed_size();
            return [left + w / 2, top + h / 2, Math.min(w, h)];
        }
        function squash(s) {
            if (!geometry())
                return;
            const matrix = new Graphene.Matrix();
            matrix.init_scale(1 + s, 1 - s, 1);
            matrix.translate(new Graphene.Point3D({x: -actor.width * .5 * s, y: actor.height * .91 * s, z: 0}));
            actor.set_child_transform(matrix);
        }
        return {geometry, squash, reset: () => { if (actor.get_parent()) actor.set_child_transform(null); }};
    }

    destroy() {
        this.selection.disconnect(this.ownerChanged);
        if (this.timer)
            GLib.source_remove(this.timer);
        this._close();
    }
}
