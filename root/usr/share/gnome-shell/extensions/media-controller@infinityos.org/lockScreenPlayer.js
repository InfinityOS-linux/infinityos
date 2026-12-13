// SPDX-License-Identifier: GPL-2.0-or-later
import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import St from 'gi://St';
import {gettext as _} from 'resource:///org/gnome/shell/extensions/extension.js';

const CENTER = Clutter.ActorAlign.CENTER;

function device(player) {
    return player._busName?.startsWith('org.mpris.MediaPlayer2.GSConnect.') ? 'phone' : 'pc';
}

function trackText(value) {
    return GLib.markup_escape_text(value.replace(/\s+/gu, ' ').trim(), -1);
}

// Use the unlock dialog's MPRIS players. Leave the date menu and other
// notifications alone, and never raise apps or open a player menu while locked.
export class LockScreenPlayer {
    static attach(dialog) {
        const box = dialog?._notificationsBox;
        const clock = dialog?._clock;
        if (!box?._mediaSource || !(box._players instanceof Map) ||
            !box._notificationBox || !box._updateVisibility ||
            !clock?._hint || !clock._date || !clock._time)
            return null;
        return new LockScreenPlayer(dialog);
    }

    constructor(dialog) {
        this.dialog = dialog;
        this._box = dialog._notificationsBox;
        this._clock = dialog._clock;
        this._dateIndex = this._clock.get_children().indexOf(this._clock._date);
        this._entries = new Map();
        this._selected = null;
        this.actor = new St.BoxLayout({
            orientation: Clutter.Orientation.VERTICAL, x_align: CENTER,
            style_class: 'mc-lock-player', visible: false,
        });
        this._title = new St.Label({style_class: 'mc-lock-track', x_align: CENTER});
        this._title.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        this.actor.add_child(this._title);

        const controls = new St.BoxLayout({style_class: 'mc-lock-controls', x_align: CENTER});
        this.actor.add_child(controls);
        const control = (label, icon, action) => {
            const button = new St.Button({
                style_class: 'mc-lock-button', accessible_name: label, can_focus: true,
                child: new St.Icon({icon_name: icon, icon_size: 17}),
            });
            button.connect('clicked', () => {
                if (button.reactive && this._player)
                    this._player[action]();
            });
            controls.add_child(button);
            return button;
        };
        this._prev = control(_('Previous'), 'media-skip-backward-symbolic', 'previous');
        this._play = control(_('Play'), 'media-playback-start-symbolic', 'playPause');
        this._play.add_style_class_name('mc-lock-play');
        this._next = control(_('Next'), 'media-skip-forward-symbolic', 'next');

        this._devices = new St.BoxLayout({style_class: 'mc-lock-devices', x_align: CENTER});
        this.actor.add_child(this._devices);
        const polish = GLib.get_language_names()[0].startsWith('pl');
        this._pc = this._deviceButton('pc', polish ? 'Ten komputer' : _('This PC'), 'computer-symbolic');
        this._phone = this._deviceButton('phone', polish ? 'Telefon' : _('Phone'), 'phone-symbolic');

        this._clock.insert_child_below(this.actor, this._clock._hint);
        this.actor.connect('destroy', () => {
            this.dialog = null;
            this._entries.clear();
            this._player = null;
        });
        this._box._mediaSource.connectObject(
            'player-added', (_source, player) => this._add(player),
            'player-removed', (_source, player) => this._remove(player),
            this.actor);
        for (const player of this._box._players.keys())
            this._add(player);
    }

    _deviceButton(key, label, icon) {
        const row = new St.BoxLayout({style_class: 'mc-lock-device-label'});
        row.add_child(new St.Icon({icon_name: icon, icon_size: 15}));
        row.add_child(new St.Label({text: label, y_align: CENTER}));
        const button = new St.Button({
            child: row, accessible_name: label, can_focus: true, style_class: 'mc-lock-device',
        });
        button.connect('clicked', () => {
            this._selected = key;
            this._sync();
        });
        this._devices.add_child(button);
        return button;
    }

    _add(player) {
        const message = this._box._players.get(player);
        if (!message || this._entries.has(player))
            return;

        // Shell updates message.visible for per-app notification privacy.
        // A hidden slot preserves both that signal and Shell's insertion indices.
        const slot = new St.Bin({visible: false});
        this._box._notificationBox.replace_child(message, slot);
        slot.child = message;
        this._entries.set(player, {message, slot, status: player.status});
        player.connectObject('changed', () => this._changed(player), slot);
        message.connectObject('notify::visible', () => this._sync(), slot);
        this._box._updateVisibility();
        this._sync();
    }

    _remove(player) {
        const entry = this._entries.get(player);
        if (!entry)
            return;
        // The native handler already destroyed the message.
        this._entries.delete(player);
        entry.slot.destroy();
        this._sync();
    }

    _changed(player) {
        const entry = this._entries.get(player);
        if (entry.status !== player.status) {
            entry.status = player.status;
            // Keep the most recently active player last within each device.
            this._entries.delete(player);
            this._entries.set(player, entry);
        }
        this._sync();
    }

    _sync() {
        const choices = new Map();
        for (const [player, {message, status}] of this._entries) {
            if (!message.visible || !['Playing', 'Paused'].includes(status))
                continue;
            const key = device(player);
            if (status === 'Playing' || choices.get(key)?.status !== 'Playing')
                choices.set(key, player);
        }
        if (choices.size < 2)
            this._selected = null;
        const pc = choices.get('pc');
        const phone = choices.get('phone');
        const player = choices.get(this._selected) ??
            (pc?.status === 'Playing' ? pc : phone?.status === 'Playing' ? phone : pc ?? phone);
        this._player = player;
        if (this.actor.visible !== !!player) {
            this.actor.visible = !!player;
            this._clock.set_child_at_index(this._clock._date, player ? 0 : this._dateIndex);
            if (player)
                this._clock.add_style_class_name('mc-lock-active');
            else
                this._clock.remove_style_class_name('mc-lock-active');
        }
        if (!player) {
            this._title.text = '';
            return;
        }

        const title = trackText(player.trackTitle);
        const artist = trackText(player.trackArtists.join(', '));
        const subtitle = artist ? '  ·  ' + artist : '';
        this._title.clutter_text.set_markup('<b>' + title + '</b>' + subtitle);
        const playing = player.status === 'Playing';
        this._play.child.icon_name = playing ? 'media-playback-pause-symbolic' : 'media-playback-start-symbolic';
        this._play.accessible_name = playing ? _('Pause') : _('Play');
        this._prev.reactive = this._prev.can_focus = !!player.canGoPrevious;
        this._next.reactive = this._next.can_focus = !!player.canGoNext;
        this._devices.visible = choices.size === 2;
        this._pc.checked = player === pc;
        this._phone.checked = player === phone;
    }

    destroy() {
        if (!this.dialog)
            return;
        for (const {slot, message} of this._entries.values()) {
            slot.child = null;
            this._box._notificationBox.replace_child(slot, message);
            slot.destroy();
        }
        this._entries.clear();
        this._sync();
        this._box._updateVisibility();
        this.actor.destroy();
    }
}
