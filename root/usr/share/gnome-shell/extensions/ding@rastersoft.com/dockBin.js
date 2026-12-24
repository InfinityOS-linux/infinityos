// SPDX-License-Identifier: GPL-3.0-or-later
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Graphene from 'gi://Graphene';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';
import {watchEmpty} from './binMotion.js';
import {DockBinMotion} from './dockBinMotion.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

function targetAt(x, y, margin = 0, kind = null) {
    if (Main.overview.visible || Main.sessionMode.isLocked)
        return null;
    let nearest = null;
    let distance = Infinity;
    for (const dock of Main.overview.d2dl?.docks ?? []) {
        for (const [key, uri] of [['_trashIcon', 'trash:///'],
            ['_downloadsIcon', dock.extension.services._downloadsDir?.get_uri()]]) {
            const actor = dock[key]?._renderer;
            if (!uri || !actor?.is_mapped() || !actor.visible || (kind && kind !== key))
                continue;
            const [left, top] = actor.get_transformed_position();
            const [w, h] = actor.get_transformed_size();
            const dx = Math.max(left - x, 0, x - left - w);
            const dy = Math.max(top - y, 0, y - top - h);
            const gap = Math.hypot(dx, dy);
            if (w > 0 && h > 0 && gap <= margin && gap < distance) {
                nearest = {dock, key, uri, actor, left, top, size: Math.min(w, h)};
                distance = gap;
            }
        }
    }
    return nearest;
}

export class DockFileTargets {
    constructor() {
        this.app = Gio.DBusActionGroup.get(Gio.DBus.session, 'com.rastersoft.ding', '/com/rastersoft/ding');
        this.app.list_actions();
        this.motions = new Map();
        this.stopWatching = watchEmpty(() => {
            for (const dock of Main.overview.d2dl?.docks ?? [])
                this._animateBin(dock, 'recycle');
        });
        // On Wayland the selection owner can outlive a completed drag,
        // sometimes until the next drag. Stop picking on the actual release.
        this.dnd = global.backend.get_dnd();
        this.leaveId = this.dnd.connect('dnd-leave', () => this._endDrag());
        this.selection = global.display.get_selection();
        this.ownerChanged = this.selection.connect('owner-changed', (_, type, owner) => {
            if (type !== Meta.SelectionType.SELECTION_DND)
                return;
            if (!owner) {
                this._endDrag();
                return;
            }
            if (this.timer)
                GLib.source_remove(this.timer);
            this.timer = 0;
            this._close();
            if (!owner.get_mimetypes().includes('text/uri-list') ||
                !Main.overview.d2dl?.docks.some(dock => dock._trashIcon || dock._downloadsIcon))
                return;
            this.timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 16, () => {
                this._track();
                return GLib.SOURCE_CONTINUE;
            });
        });
    }

    _endDrag() {
        if (this.timer)
            GLib.source_remove(this.timer);
        this.timer = 0;
        this._hover(null);
        this._restorePicking();
        // GTK may still be reading the file list. Return input to the dock
        // immediately, but allow that read to finish before unmapping GTK.
        if (this.target && !this.closeTimer) {
            this.closeTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 350, () => {
                this.closeTimer = 0;
                this._close();
                return GLib.SOURCE_REMOVE;
            });
        }
    }

    _animateBin(dock, mode) {
        const item = dock._trashIcon;
        const actor = item?._renderer;
        let motion = this.motions.get(dock);
        const settings = St.Settings.get();
        if (!settings.enable_animations || settings.reduced_motion === St.ReducedMotion.REDUCE ||
            Main.sessionMode.isLocked || !actor?.is_mapped() || !actor.visible || settings.gtk_icon_theme !== 'InfinityIcons') {
            motion?.destroy();
            return;
        }
        if (motion && motion.item !== item) {
            motion.destroy();
            motion = null;
        }
        if (mode === 'leave' && motion?.mode !== 'enter')
            return;
        if (!motion) {
            motion = new DockBinMotion(item, actor, () => this.motions.delete(dock));
            this.motions.set(dock, motion);
        }
        // The monitor may already report 'full' by the time the drop arrives.
        const full = mode === 'drop' ? motion.full ?? dock.extension.services.trashFull :
            dock.extension.services.trashFull;
        motion.play(mode, full);
    }

    _hover(dock) {
        if (this.hoverDock === dock)
            return;
        if (this.hoverDock)
            this._animateBin(this.hoverDock, 'leave');
        this.hoverDock = dock;
        if (dock)
            this._animateBin(dock, 'enter');
    }

    _track() {
        const [x, y] = global.get_pointer();
        const targetIcon = targetAt(x, y, 72);
        if (!targetIcon || !this.app.has_action('dock-file-target')) {
            this._close();
            return;
        }
        if (this.target?.actor !== targetIcon.actor) {
            this._close();
            const [left, top, size] = [targetIcon.left, targetIcon.top, targetIcon.size].map(Math.round);
            this.target = {actor: targetIcon.actor, title: `File drop ${left},${top}@!T`, left, top, size};
            this.app.activate_action('dock-file-target', new GLib.Variant('(iiis)', [left, top, size, targetIcon.uri]));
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
            targetAt(x, y)?.actor === targetIcon.actor;
        this._hover(inside && targetIcon.key === '_trashIcon' ? targetIcon.dock : null);
        if (inside && !this.chrome) {
            this.chrome = [targetIcon.dock, targetIcon.dock.struts, targetIcon.dock.dwell].filter(Boolean);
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
        if (this.closeTimer)
            GLib.source_remove(this.closeTimer);
        this.closeTimer = 0;
        this._hover(null);
        if (!this.target)
            return;
        this._restorePicking();
        this.target = null;
        this.app.activate_action('dock-file-target', new GLib.Variant('(iiis)', [0, 0, 0, '']));
    }

    feedbackAt(x, y, key) {
        const target = targetAt(x, y, 72, key);
        if (!target)
            return null;
        const {actor, dock} = target;
        if (key === '_trashIcon')
            this._animateBin(dock, 'drop');
        function geometry() {
            if (dock[key]?._renderer !== actor || !actor.is_mapped())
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
        this.dnd.disconnect(this.leaveId);
        this.stopWatching();
        this.selection.disconnect(this.ownerChanged);
        if (this.timer)
            GLib.source_remove(this.timer);
        this._close();
        for (const motion of this.motions.values())
            motion.destroy();
    }
}
