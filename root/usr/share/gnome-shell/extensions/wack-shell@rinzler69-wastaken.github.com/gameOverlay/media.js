// SPDX-License-Identifier: GPL-3.0-or-later
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import St from 'gi://St';
import {Slider} from 'resource:///org/gnome/shell/ui/slider.js';
import {MprisManager} from '../../media-controller@infinityos.org/mpris.js';
import {SoundOutputs} from '../../media-controller@infinityos.org/soundOutputs.js';
import {artCacheDir} from '../../media-controller@infinityos.org/paths.js';
import {adjacent, controls, oneLine, outputChoice} from './audio.mjs';
import {formattedTime} from './history.mjs';
import {add, box, button, center, text} from './widgets.js';

function enable(actor, enabled) {
    actor.can_focus = actor.reactive = Boolean(enabled);
    actor.opacity = enabled ? 255 : 110;
}

function clock(us) {
    const time = formattedTime(us / 1e6);
    return time.startsWith('00:') ? time.slice(3) : time;
}

function arrows(parent, topic, move) {
    const row = box(parent, 'igo-inline');
    for (const [direction, name, icon] of [[-1, 'Previous ', 'go-previous'], [1, 'Next ', 'go-next']]) {
        const control = add(row, new St.Button({style_class: 'igo-step', can_focus: true,
            accessible_name: name + topic, y_align: center}));
        add(control, new St.Icon({icon_name: icon + '-symbolic', style_class: 'igo-arrow'}));
        control.connect('clicked', () => move(direction));
    }
    return row;
}

// Reuse previously cached covers or local files. Opening GameHub never
// fetches a remote URL supplied by a player.
function artwork(url) {
    if (url.startsWith('file:///')) return Gio.File.new_for_uri(url);
    if (!/^https?:\/\//.test(url)) return null;
    const key = GLib.compute_checksum_for_string(GLib.ChecksumType.SHA256, url, -1);
    return artCacheDir().get_child(key);
}

export class MediaPage {
    constructor(page, layout, recording) {
        this._layout = layout;
        const card = box(page, 'igo-card igo-media-card', true);
        const header = box(card, 'igo-inline');
        this._source = text(header, 'Media', 'igo-purple', true);
        this._state = text(header, '', 'igo-muted');
        this._switch = arrows(header, 'player', direction => {
            const next = adjacent(this._manager.controllablePlayers, this._player, direction);
            if (next) this._manager.selectPlayer(next.busName);
        });
        const hero = box(card, 'igo-inline');
        this._icon = add(hero, new St.Icon({style_class: 'igo-cover', y_align: center}));
        const info = box(hero, 'igo-hero-text', true, {x_expand: true, y_align: center});
        this._title = text(info, '', 'igo-track', true);
        this._artist = text(info, '', 'igo-muted', true);
        this._timeline = box(card, 'igo-inline');
        this._elapsed = text(this._timeline, '', 'igo-muted');
        this._progress = add(this._timeline, new Slider(0));
        this._progress.accessible_name = 'Track position';
        this._duration = text(this._timeline, '', 'igo-muted');
        this._progress.connect('drag-begin', () => {
            this._dragTrack = this._track;
        });
        this._progress.connect('notify::value', () => {
            if (this._syncing || !this._player) return;
            if (this._dragTrack === undefined) this._seek();
            else if (this._dragTrack === this._track)
                this._elapsed.text = clock(this._progress.value * this._player.length);
        });
        this._progress.connect('drag-end', () => {
            if (this._dragTrack === this._track) this._seek();
            this._dragTrack = undefined;
            this.refreshPosition();
        });

        const transport = box(card, 'igo-inline');
        this._prev = button(transport, 'Previous', () => this._command('previous'),
            'igo-button', true, 'media-skip-backward');
        this._play = button(transport, 'Play', () => this._command('playPause'), 'igo-primary', true);
        this._next = button(transport, 'Next', () => this._command('next'),
            'igo-button', true, 'media-skip-forward');
        this._volumeRow = box(card, 'igo-row');
        text(this._volumeRow, 'Player volume');
        this._volume = add(this._volumeRow, new Slider(0));
        this._volume.accessible_name = 'Player volume';
        this._percent = text(this._volumeRow, '', 'igo-purple igo-voice-value');
        this._volume.connect('drag-begin', () => { this._dragPlayer = this._player; });
        this._volume.connect('drag-end', () => {
            this._dragPlayer = null;
            this._sync();
        });
        this._volume.connect('notify::value', () => {
            if (this._syncing || !controls(this._player).volume ||
                (this._dragPlayer && this._dragPlayer !== this._player)) return;
            this._player.setVolume(this._volume.value);
            this._percent.text = Math.round(this._volume.value * 100) + '%';
        });

        const output = box(page, 'igo-card igo-media-card', true);
        const top = box(output, 'igo-inline');
        text(top, 'System output', 'igo-section', true);
        this._browse = arrows(top, 'output', direction => {
            this._preview = adjacent(this._sound.outputs, this._choice, direction);
            this._syncOutputs();
        });
        const row = box(output, 'igo-inline');
        this._device = add(row, new St.Icon({style_class: 'igo-media-device', y_align: center}));
        const labels = box(row, 'igo-hero-text', true, {x_expand: true});
        this._deviceName = text(labels, '', 'igo-hardware', true);
        this._origin = text(labels, '', 'igo-muted', true);
        this._apply = button(row, 'Switch', () => {
            const {selected, canApply} = this._outputChoice();
            if (canApply && selected === this._choice)
                this._sound.select(selected.id);
        }, 'igo-button');
        text(output, 'Changes the default output for all apps that follow it.', 'igo-muted');
        if (recording)
            text(output, 'Switching outputs may change what gets recorded.', 'igo-note');

        this._manager = new MprisManager();
        this._manager.connectObject('changed', () => this._sync(),
            'players-changed', () => this._sync(), page);
        this._sound = new SoundOutputs();
        this._sound.connectObject('changed', () => this._syncOutputs(), page);
        this._page = page;
        this._sync();
        this._syncOutputs();
    }

    _command(action) {
        if (controls(this._player)[action]) this._player[action]();
    }

    _seek() {
        if (!controls(this._player).seek) return;
        this._request = null;
        const position = Math.round(this._progress.value * this._player.length);
        this._elapsed.text = clock(position);
        this._player.setPosition(position);
    }

    // One position query at most per overlay tick. Never let a late response
    // rewrite the next track, interrupt a drag or touch a retired page.
    async refreshPosition() {
        const player = this._player;
        if (!player?.length || this._request || this._dragTrack !== undefined) return;
        const request = {};
        this._request = request;
        const position = await player.getPosition();
        if (this._request !== request) return;
        this._request = null;
        if (this._dragTrack !== undefined || !Number.isFinite(position) || position < 0) return;
        this._syncing = true;
        this._elapsed.text = clock(Math.min(position, player.length));
        this._progress.value = Math.min(1, position / player.length);
        this._syncing = false;
        this._timeline.visible = true;
    }

    _cover(player) {
        this._art?.cancel();
        this._art = null;
        this._icon.gicon = player?.appIcon ?? Gio.ThemedIcon.new('audio-x-generic-symbolic');
        const file = artwork(player?.artUrl ?? '');
        if (!file) return;
        const task = new Gio.Cancellable();
        this._art = task;
        file.query_info_async('standard::type,standard::size', Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS,
            GLib.PRIORITY_DEFAULT, task, (source, result) => {
                if (task.is_cancelled()) return;
                try {
                    const info = source.query_info_finish(result);
                    if (info.get_file_type() === Gio.FileType.REGULAR && info.get_size() <= 8 * 1024 * 1024)
                        this._icon.gicon = new Gio.FileIcon({file});
                } catch { /* No local cover. Keep the application icon. */ }
            });
    }

    _sync() {
        const players = this._manager.controllablePlayers;
        const player = players.includes(this._manager.activePlayer) ? this._manager.activePlayer : null;
        const track = JSON.stringify([player?.busName, player?.trackId, player?.title, player?.length]);
        const changed = this._player !== player || this._track !== track;
        this._player = player;
        this._track = track;
        const caps = controls(player);
        this._source.text = oneLine(player?.displayName) || 'Media';
        this._state.text = player?.status ?? '';
        this._state.set_style_class_name(player?.isPlaying ? 'igo-green' : 'igo-muted');
        this._switch.visible = players.length > 1;
        this._title.text = player ? oneLine(player.displayTitle) || 'Untitled' : 'No media playing';
        this._artist.text = player ? oneLine(player.artist || player.album) :
            'Start playback in a music app or browser.';
        this._artist.visible = Boolean(this._artist.text);
        const artKey = JSON.stringify([player?.artUrl, player?.desktopEntry, player?.identity]);
        if (changed || this._artKey !== artKey) {
            this._artKey = artKey;
            this._cover(player);
        }
        if (changed) {
            this._timeline.hide();
            this._request = null;
            this._duration.text = clock(player?.length ?? 0);
            this.refreshPosition();
        }
        enable(this._progress, caps.seek);
        enable(this._prev, caps.previous);
        enable(this._next, caps.next);
        enable(this._play, caps.playPause);
        this._play.label = player?.isPlaying ? 'Pause' : 'Play';
        this._play.accessible_name = this._play.label + ' media';
        this._volumeRow.visible = caps.volume;
        if (caps.volume && !this._dragPlayer) {
            this._syncing = true;
            this._volume.value = Math.max(0, Math.min(1, player.volume));
            this._percent.text = Math.round(player.volume * 100) + '%';
            this._syncing = false;
        }
        this._layout();
    }

    _outputChoice() {
        return outputChoice(this._sound.outputs, this._sound.active, this._preview);
    }

    _syncOutputs() {
        const {selected, canApply} = this._outputChoice();
        this._choice = selected;
        if (selected !== this._preview || selected === this._sound.active) this._preview = null;
        this._browse.visible = this._sound.outputs.length > 1;
        this._device.gicon = selected?.gicon ?? Gio.ThemedIcon.new('audio-speakers-symbolic');
        this._deviceName.text = oneLine(selected?.name) || 'No output found';
        this._origin.text = oneLine(selected?.origin);
        this._origin.visible = Boolean(this._origin.text);
        this._apply.label = this._apply.accessible_name = canApply ? 'Switch' : 'Current';
        this._apply.visible = Boolean(selected);
        enable(this._apply, canApply);
        this._layout();
    }

    destroy() {
        this._player = this._request = null;
        this._art?.cancel();
        this._sound.disconnectObject(this._page);
        this._manager.disconnectObject(this._page);
        this._sound.destroy();
        this._manager.destroy();
    }
}
