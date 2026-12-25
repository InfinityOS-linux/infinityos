// SPDX-License-Identifier: GPL-3.0-or-later
import GLib from 'gi://GLib';
import St from 'gi://St';
import {Worker} from './backend.js';
import {add, box, button, section, text} from './widgets.js';

export function sharing(status) {
    if (!status) return 'Off';
    if (status.stopping) return 'Stopping…';
    if (!status.online) return 'Wireless display';
    if (status.viewers === null) return 'Starting…';
    return status.viewers === 1 ? '1 viewer' : status.viewers + ' viewers';
}

export function sharePage(page, cast, close, refresh) {
    const group = section(page, 'Sharecast');
    group.add_style_class_name('igo-voice-card');
    if (!cast) {
        text(group, 'Sharecast is unavailable in this session.', 'igo-muted');
        return null;
    }
    const session = cast.gameStatus;
    const label = text(group, '', 'igo-row');
    if (session) {
        const stop = button(group, 'Stop sharing', () => cast.stopSession(session.id), 'igo-primary igo-stop');
        stop.can_focus = stop.reactive = !session.stopping;
    } else {
        button(group, 'Share online', () => {
            close();
            cast.shareOnline();
        });
        button(group, 'Wireless display', () => {
            close();
            cast.showReceivers();
        });
    }
    text(page, 'Choose a screen and approve each viewer in Infinity Share.', 'igo-muted');
    text(page, 'Check audio sharing before inviting viewers to a voice chat.', 'igo-note');
    return () => {
        const current = cast.gameStatus;
        if (current?.id !== session?.id || current?.stopping !== session?.stopping) {
            refresh();
            return;
        }
        label.text = !current ? 'Ready to share' :
            (current.online ? 'Infinity Share   ·   ' : '') + sharing(current);
    };
}

export class ObsReplay {
    constructor(directory, refresh) {
        this._directory = directory;
        this._refresh = refresh;
    }

    disconnect() {
        this._worker?.send('stop');
        this._worker = null;
        this._active = this._busy = this._manual = this._queued = false;
        this._note = '';
    }

    _connect(password) {
        if (this._worker || !password || password.length > 256) return;
        this._manual = this._busy = true;
        this._note = '';
        try {
            const worker = new Worker(this._directory, ['obs'], data => {
                if (this._worker !== worker) return;
                const changed = this._active !== data.active || this._manual || data.error;
                this._manual = false;
                this._busy = false;
                this._active = data.active === true;
                if (changed) this._note = data.error || (data.saved ? 'OBS accepted the save request.' : '');
                this._checked = GLib.get_monotonic_time();
                if (this._queued) {
                    this._queued = false;
                    if (this._active) this._command('save');
                    this._refresh();
                } else if (changed) this._refresh();
            }, () => {
                if (this._worker !== worker) return;
                this._worker = null;
                this._active = this._busy = this._manual = this._queued = false;
                this._note ||= 'OBS disconnected.';
                this._refresh();
            });
            this._worker = worker;
            worker.send(JSON.stringify({password}));
        } catch {
            this.disconnect();
            this._note = 'Could not start OBS integration.';
        }
        this._refresh();
    }

    _command(command) {
        if (!this._worker) return;
        if (this._busy) {
            if (command === 'save' && !this._manual) this._queued = true;
            return;
        }
        this._manual = command === 'save';
        this._worker.send(command);
        this._busy = true;
    }

    page(page, recording = false) {
        if (recording && !this._worker) return null;
        const card = section(page, 'OBS replay buffer');
        card.add_style_class_name('igo-voice-card');
        if (!this._worker) {
            text(card, 'Local OBS   ·   WebSocket port 4455   ·   Authentication required', 'igo-muted');
            const entry = add(card, new St.Entry({hint_text: 'OBS password', can_focus: true,
                accessible_name: 'OBS password', style_class: 'igo-row'}));
            entry.clutter_text.set_password_char('•');
            const connect = () => {
                const password = entry.get_text();
                entry.set_text('');
                this._connect(password);
            };
            entry.clutter_text.connect('activate', connect);
            button(card, 'Connect to OBS', connect);
            text(page, 'Password is never saved. Locking the screen disconnects OBS.', 'igo-muted');
        } else {
            if (GLib.get_monotonic_time() - this._checked > 5000000 && !this._busy) {
                this._command('status');
                this._manual = true;
            }
            const row = box(card, 'igo-inline');
            text(row, this._busy && this._manual ? 'Checking OBS…' : this._active ? 'Buffer active' : 'Buffer off', 'igo-muted', true);
            if (this._active && !this._manual && !this._queued) {
                button(row, 'Save OBS replay', () => {
                    this._command('save');
                    this._refresh();
                }, 'igo-small');
            }
            if (!recording) button(row, 'Disconnect OBS', () => {
                this.disconnect();
                this._refresh();
            }, 'igo-small');
        }
        if (this._note) text(card, this._note, 'igo-note');
        return () => {
            if (GLib.get_monotonic_time() - this._checked > 5000000) this._command('status');
        };
    }
}
