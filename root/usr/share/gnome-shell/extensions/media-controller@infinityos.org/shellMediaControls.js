// SPDX-License-Identifier: GPL-2.0-or-later
import GLib from 'gi://GLib';

const PHONE_PREFIX = 'org.mpris.MediaPlayer2.GSConnect.';
const RESUME_TIME_MS = 30_000;

// GSConnect advertises resumable Android sessions with CanPlay even when
// stopped. Its protocol reports a pause and a stop identically. Only offer
// resume briefly after playback we actually observed in this session.
class PhoneCard {
    constructor(view, player) {
        this.view = view;
        this.player = player;
        this.timeout = 0;
        this.playing = null;
        player.connectObject('changed', () => this.sync(), this);
        this.sync();
    }

    sync() {
        const {player, view} = this;
        const playing = player.status === 'Playing';
        if (this.playing === playing)
            return; // Position and metadata updates must not extend the timeout.

        const message = view._playerToMessage.get(player);
        const wasPlaying = this.playing;
        this.playing = playing;
        if (playing) {
            this.endResume();
            if (!message)
                view._addPlayer(player);
            else
                message._header.closeButton.hide();
        } else if (wasPlaying && message) {
            message._header.closeButton.show();
            message.connectObject('close', () => this.dismiss(), this);
            this.timeout = GLib.timeout_add(GLib.PRIORITY_DEFAULT, RESUME_TIME_MS, () => {
                this.timeout = 0;
                this.dismiss();
                return GLib.SOURCE_REMOVE;
            });
        } else if (message) {
            view._removePlayer(player);
        }
    }

    endResume() {
        if (this.timeout)
            GLib.Source.remove(this.timeout);
        this.timeout = 0;
        this.view._playerToMessage.get(this.player)?.disconnectObject(this);
    }

    dismiss() {
        this.endResume();
        if (!this.playing && this.view._playerToMessage.has(this.player))
            this.view._removePlayer(this.player);
    }

    destroy() {
        this.endResume();
        this.player.disconnectObject(this);
    }
}

export class ShellMediaControls {
    constructor(messageList) {
        this._messageList = messageList;
        this._hidden = false;
        this._phones = new Map();
        const view = messageList?._messageView;
        if (!view?._mediaSource || !view._playerToMessage)
            return;

        // Route source events through the same filter as existing players.
        // Keep Shell's own add/remove paths for ordering and empty-list state.
        this._view = view;
        view._mediaSource.disconnectObject(view);
        view._mediaSource.connectObject(
            'player-added', (_source, player) => this._add(player),
            'player-removed', (_source, player) => this._remove(player), this);
        for (const player of view._mediaSource.players)
            this._add(player);
    }

    _add(player) {
        if (this._hidden)
            return;
        if (player._busName?.startsWith(PHONE_PREFIX)) {
            if (!this._phones.has(player))
                this._phones.set(player, new PhoneCard(this._view, player));
        } else if (!this._view._playerToMessage.has(player)) {
            this._view._addPlayer(player);
        }
    }

    _remove(player) {
        this._phones.get(player)?.destroy();
        this._phones.delete(player);
        if (this._view._playerToMessage.has(player))
            this._view._removePlayer(player);
    }

    setHidden(hidden) {
        if (hidden === this._hidden)
            return;
        this._hidden = hidden;
        if (this._view) {
            for (const player of this._view._mediaSource.players) {
                if (hidden)
                    this._remove(player);
                else
                    this._add(player);
            }
        } else if (this._messageList?._mediaSection) {
            this._setSectionHidden(this._messageList._mediaSection, hidden);
        }
    }

    _setSectionHidden(section, hidden) {
        if (hidden)
            section._shouldShow = () => false;
        else
            delete section._shouldShow;
        section._sync();
    }

    destroy() {
        if (this._view) {
            this._view._mediaSource.disconnectObject(this);
            this.setHidden(true);
            this._view._setupMpris();
            this._view = null;
        } else {
            this.setHidden(false);
        }
        this._messageList = null;
    }
}
