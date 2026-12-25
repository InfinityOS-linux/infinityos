// SPDX-License-Identifier: GPL-3.0-or-later
import Clutter from 'gi://Clutter';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {box, button, section, text} from './widgets.js';

const actions = [
    ['openVoice', 'Open Voice'],
    ['toggleMute', 'Vesktop mute'],
    ['toggleDeafen', 'Vesktop deafen'],
    ['discordMic', 'Discord local input block'],
    ['talk', 'Push-to-talk'],
    ['markReplay', 'Bookmark replay'],
    ['saveReplay', 'Save replay'],
];
export const unbound = Object.fromEntries(actions.map(([key]) => [key, '']));

function combination(event) {
    const mask = Clutter.ModifierType;
    const mods = event.get_state();
    const key = String.fromCodePoint(event.get_key_symbol() & 0xffff).toLowerCase();
    if (event.get_key_symbol() > 127 || !/^[a-z]$/.test(key) ||
        !(mods & mask.CONTROL_MASK) || mods & (mask.MOD4_MASK | mask.SUPER_MASK | mask.MOD5_MASK))
        return null;
    const shift = Boolean(mods & mask.SHIFT_MASK);
    const alt = Boolean(mods & mask.MOD1_MASK);
    if (shift === alt) return null;
    return (shift ? '<Control><Shift>' : '<Control><Alt>') + key;
}

export class GameShortcuts {
    _ids = new Map();

    constructor(prefs, activate, release) {
        this._prefs = prefs;
        this.sync();
        global.display.connectObject('accelerator-activated', (_display, id) => {
            if (Main.actionMode !== Shell.ActionMode.NORMAL || Main.sessionMode.isLocked ||
                Main.sessionMode.isGreeter) return;
            for (const [key, action] of this._ids) {
                if (action === id) activate(key);
            }
        }, 'accelerator-deactivated', (_display, id) => {
            if (id === this._ids.get('talk')) release();
        }, this);
    }

    _enabled(key) {
        const replay = key === 'markReplay' || key === 'saveReplay';
        return this._prefs.showShortcuts && (replay ? this._prefs.showRecording : this._prefs.showVoice);
    }

    sync() {
        for (const [key] of actions) {
            if (!this._enabled(key)) this._release(key);
            else if (this._prefs[key]) this.bind(key, this._prefs[key]);
        }
    }

    label(key) {
        const combo = this._prefs[key];
        if (!this._ids.has(key)) return '';
        return (combo.includes('Shift') ? 'Ctrl + Shift + ' : 'Ctrl + Alt + ') + combo.at(-1).toUpperCase();
    }

    _release(key) {
        const id = this._ids.get(key);
        if (!id) return;
        Main.wm.allowKeybinding(Meta.external_binding_name_for_action(id), Shell.ActionMode.NONE);
        global.display.ungrab_accelerator(id);
        this._ids.delete(key);
    }

    bind(key, combo) {
        if (!this._enabled(key)) return false;
        if (combo && this._ids.has(key) && combo === this._prefs[key]) return true;
        if (combo && (!/^<Control><(Shift|Alt)>[a-z]$/.test(combo) || combo === '<Control><Shift>g' ||
            actions.some(([other]) => other !== key && this._ids.has(other) && this._prefs[other] === combo)))
            return false;
        // Reserve the new combination before giving up a working shortcut.
        const flags = Meta.KeyBindingFlags.IGNORE_AUTOREPEAT |
            (key === 'talk' ? Meta.KeyBindingFlags.TRIGGER_RELEASE : 0);
        const id = combo ? global.display.grab_accelerator(combo, flags) : 0;
        if (combo && !id) return false;
        this._release(key);
        if (id) {
            Main.wm.allowKeybinding(Meta.external_binding_name_for_action(id), Shell.ActionMode.NORMAL);
            this._ids.set(key, id);
        }
        this._prefs[key] = combo;
        return true;
    }

    page(parent, save, message) {
        if (!this._prefs.showRecording && !this._prefs.showVoice) return;
        const group = section(parent, 'In-game shortcuts');
        this._buttons = new Map();
        for (const [key, title] of actions) {
            if (!this._enabled(key)) continue;
            const row = box(group, 'igo-row');
            text(row, title, '', true);
            const control = button(row, '', () => {
                this._editing = key;
                this._refresh();
                message('');
            }, 'igo-small');
            control.accessible_name = 'Assign ' + title;
            this._buttons.set(key, control);
        }
        this._refresh();
        const guide = section(parent, 'Assign a shortcut');
        text(guide, 'Press Ctrl + Shift or Ctrl + Alt and a letter.', 'igo-row');
        text(guide, 'Backspace clears a shortcut. Esc cancels.', 'igo-row');
        text(parent, 'Shortcuts work with GameHub closed. Avoid keys used by your game.', 'igo-muted');
        text(parent, 'In Steam Input, map a button to the same keyboard shortcut.', 'igo-muted');
        if (this._prefs.showVoice) text(parent, 'Enable push-to-talk on the Voice tab for each new mic stream.', 'igo-muted');
        if (this._prefs.showVoice) text(parent, 'Discord input applies to the current stream. Check it after rejoining.', 'igo-muted');
        this._capture = event => {
            if (!this._editing || event.type() !== Clutter.EventType.KEY_PRESS)
                return Clutter.EVENT_PROPAGATE;
            const symbol = event.get_key_symbol();
            if (symbol !== Clutter.KEY_Escape) {
                const combo = symbol === Clutter.KEY_BackSpace ? '' : combination(event);
                if (combo === null) return Clutter.EVENT_STOP;
                if (!this.bind(this._editing, combo)) {
                    message('Shortcut unavailable. Try another combination.');
                    return Clutter.EVENT_STOP;
                }
                save(this._editing);
            }
            this._editing = null;
            this._refresh();
            message('');
            return Clutter.EVENT_STOP;
        };
    }

    _refresh() {
        for (const [key, button] of this._buttons) {
            const combo = this._prefs[key];
            button.label = key === this._editing ? 'Press keys…' : !combo ? 'Set shortcut' :
                this.label(key) || 'Unavailable';
        }
    }

    capture(event) {
        return this._capture?.(event) ?? Clutter.EVENT_PROPAGATE;
    }

    cancel() {
        if (!this._editing) return false;
        this._editing = null;
        this._refresh();
        return true;
    }

    leave() {
        this._buttons = this._editing = this._capture = null;
    }

    destroy() {
        global.display.disconnectObject(this);
        for (const key of this._ids.keys()) this._release(key);
        this.leave();
    }
}
