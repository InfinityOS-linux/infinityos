// SPDX-License-Identifier: GPL-3.0-or-later
import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Shell from 'gi://Shell';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Worker} from './backend.js';

// Outlive a single Voice page, but never persist a mic permission or a target.
export class VoiceSessions {
    constructor(directory, bindings, feedback, refresh, bookmark) {
        this._directory = directory;
        this._bindings = bindings;
        this._feedback = feedback;
        this._refresh = refresh;
        this._bookmark = bookmark;
        global.display.connectObject('notify::focus-window', () => this.release(), this);
        this._seat = global.stage.get_context().get_backend().get_default_seat();
        this._seat.connectObject('device-removed', () => this.release(), this);
    }

    get shortcut() {
        return this._bindings.label('talk');
    }

    start(mode, client, token, pid, game) {
        if (this[mode] || !token || (mode === 'talk' && !this.shortcut)) return;
        const session = {client, token};
        const args = ['voice_session', mode, client, token];
        if (mode === 'duck') args.push(pid, game);
        try {
            session.worker = new Worker(this._directory, args, data => {
                if (this._dead) return;
                if (data.error) session.error = data.error;
                if (data.message) this._feedback(data.message);
                session.ready = !data.error;
                if (mode === 'talk' && data.live !== undefined) {
                    if (session.live !== undefined && session.live !== data.live)
                        this._feedback(client + (data.live ? ' input open' : ' input blocked'));
                    if (data.live && !session.live) this._bookmark('talk');
                    session.live = data.live;
                    if (!data.live && session.sent) this.release();
                }
                if (mode === 'duck') {
                    if (data.lowered && !session.lowered) this._bookmark('chat');
                    session.lowered = data.lowered;
                }
                this._refresh();
            }, () => {
                if (this._dead) return;
                if (mode === 'talk') this.release();
                this[mode] = null;
                if (session.error || !session.stopping)
                    this._feedback(session.error || 'Voice control stopped. Check your audio.');
                this._refresh();
            });
            this[mode] = session;
            this._refresh();
        } catch {
            this._feedback('Voice control unavailable.');
        }
    }

    press() {
        const session = this.talk;
        if (!session?.ready || session.stopping) {
            this._feedback('Enable push-to-talk in Voice first.');
            return;
        }
        if (this._timer) return;
        session.sent = true;
        session.worker.send('press');
        let ticks = 0;
        // Mutter can omit deactivation when a modifier is released first.
        const mask = Clutter.ModifierType;
        const required = mask.CONTROL_MASK | (this.shortcut.includes('Shift') ? mask.SHIFT_MASK : mask.MOD1_MASK);
        const keys = mask.CONTROL_MASK | mask.SHIFT_MASK | mask.MOD1_MASK | mask.MOD4_MASK | mask.SUPER_MASK;
        this._timer = GLib.timeout_add(GLib.PRIORITY_HIGH, 50, () => {
            if (Main.actionMode !== Shell.ActionMode.NORMAL || (global.get_pointer()[2] & keys) !== required) {
                this.release();
                return GLib.SOURCE_REMOVE;
            }
            if (++ticks % 4 === 0) session.worker.send('hold');
            return GLib.SOURCE_CONTINUE;
        });
    }

    release() {
        if (this._timer) GLib.Source.remove(this._timer);
        this._timer = 0;
        if (!this.talk?.sent) return;
        this.talk.sent = false;
        this.talk.worker.send('release');
    }

    stop(mode) {
        const session = this[mode];
        if (!session || session.stopping) return;
        if (mode === 'talk') this.release();
        session.stopping = true;
        session.worker.send('stop');
        if (!this._dead) this._refresh();
    }

    reset() {
        this.stop('talk');
        this.stop('duck');
    }

    destroy() {
        this._dead = true;
        this.reset();
        global.display.disconnectObject(this);
        this._seat.disconnectObject(this);
    }
}
