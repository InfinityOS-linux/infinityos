// SPDX-License-Identifier: GPL-3.0-or-later
import GLib from 'gi://GLib';
import Shell from 'gi://Shell';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Slider} from 'resource:///org/gnome/shell/ui/slider.js';
import {Worker} from './backend.js';

const directions = {up: St.DirectionType.UP, down: St.DirectionType.DOWN,
    left: St.DirectionType.LEFT, right: St.DirectionType.RIGHT};

export class Controller {
    constructor(directory, panel, hint, actions) {
        this._panel = panel;
        this._hint = hint;
        this._actions = actions;
        this._worker = new Worker(directory, ['controller'], data => {
            if (!this._worker) return;
            if (data.key) this.input(data.key);
            else this._connected(data.connected);
        }, () => {
            if (this._worker) this._connected(false, 'Controller support unavailable. Check SDL3.');
        });
    }

    _connected(connected, message = '') {
        this._panel[connected ? 'add_style_class_name' : 'remove_style_class_name']('igo-pad');
        this._editing = null;
        this._hint.visible = Boolean(connected || message);
        this._hint.text = message || 'D-pad  Move     A  Select     B  Back     LB / RB  Tabs' + (this._actions.clips ? '     Y  Clips' : '');
        this._actions.layout();
    }

    input(key) {
        if (!this._panel.mapped || Main.actionMode !== Shell.ActionMode.POPUP ||
            Main.sessionMode.isLocked || Main.sessionMode.isGreeter) return;
        let focus = global.stage.key_focus;
        if (focus && !this._actions.root.contains(focus)) return;
        if (!focus || !this._panel.contains(focus) || !focus.mapped || !focus.reactive) focus = null;
        if (this._editing && focus !== this._editing) this._adjust(null);
        if (this._editing && ['left', 'right'].includes(key)) {
            focus.value = Math.max(0, Math.min(1, focus.value + (key === 'left' ? -.05 : .05)));
            return;
        }
        if (this._editing) {
            this._adjust(null);
            if (key === 'accept' || key === 'back') return;
        }
        if (key === 'back') {
            this._actions.back();
        } else if (['next', 'previous', 'clips'].includes(key)) {
            this._actions.tab(key);
        } else if (!focus) {
            this._actions.focus();
        } else if (Object.hasOwn(directions, key)) {
            if (!this._panel.navigate_focus(focus, directions[key], false))
                this._panel.navigate_focus(focus, ['up', 'left'].includes(key)
                    ? St.DirectionType.TAB_BACKWARD : St.DirectionType.TAB_FORWARD, true);
        } else if (key === 'accept') {
            if (focus instanceof Slider) {
                this._adjust(focus);
            } else if (focus instanceof St.Button && focus.can_focus) {
                const name = focus.accessible_name;
                if (focus.toggle_mode) focus.checked = !focus.checked;
                focus.emit('clicked', 1);
                // An option can rebuild the entire page after stepping.
                if (this._worker && name && !global.stage.key_focus) this._restoreFocus(name);
            }
        }
    }

    _adjust(actor) {
        this._editing = actor;
        this._hint.text = actor ? 'Left / Right  Adjust by 5%     A or B  Done' :
            'D-pad  Move     A  Select     B  Back     LB / RB  Tabs' + (this._actions.clips ? '     Y  Clips' : '');
    }

    _restoreFocus(name) {
        const find = actor => {
            if (!actor.visible) return null;
            if (actor.reactive && actor.can_focus && actor.accessible_name === name) return actor;
            for (const child of actor.get_children()) {
                const match = find(child);
                if (match) return match;
            }
            return null;
        };
        GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
            if (this._worker && !global.stage.key_focus && Main.actionMode === Shell.ActionMode.POPUP)
                find(this._panel)?.grab_key_focus();
            return GLib.SOURCE_REMOVE;
        });
    }

    destroy() {
        this._worker?.send('stop');
        this._worker = this._editing = null;
        this._panel.remove_style_class_name('igo-pad');
        this._hint.hide();
    }
}
