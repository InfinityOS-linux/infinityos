// SPDX-License-Identifier: GPL-3.0-or-later
import GioUnix from 'gi://GioUnix';
import GLib from 'gi://GLib';
import {Slider} from 'resource:///org/gnome/shell/ui/slider.js';
import {adjacent, oneLine} from './audio.mjs';
import {request, Worker} from './backend.js';
import {add, box, button, center, text, toggle} from './widgets.js';

const desktops = {
    Vesktop: ['dev.vencord.Vesktop.desktop', 'vesktop.desktop'],
    Discord: ['discord.desktop', 'com.discordapp.Discord.desktop'],
};

function enable(actor, enabled) {
    actor.can_focus = actor.reactive = Boolean(enabled);
    actor.opacity = enabled ? 255 : 115;
}

function label(actor, title) {
    actor.label = actor.accessible_name = title;
}

function missing(stream) {
    return stream?.ambiguous ? 'Multiple streams' : 'No stream found';
}

export class VoicePage {
    constructor(page, directory, pid, blocks, preferred, remember, layout, close, sessions, shortcuts, media = true) {
        this._directory = directory;
        this._pid = pid;
        this._sessions = sessions;
        this._include = {music: false};
        this._media = media;
        this._layout = layout;
        this._blocks = blocks;
        this._remember = remember;
        this._client = preferred;
        this._data = {streams: {}};
        this._pending = new Map();
        this._picks = new Map();
        this._buttons = {};
        this._apps = {};
        this._store = GioUnix.DesktopAppInfo.new('org.infinityos.Setup.desktop');
        const clients = box(page, 'igo-nav');
        for (const name of Object.keys(desktops)) {
            this._apps[name] = this._desktop(name);
            this._buttons[name] = button(clients, name, () => {
                if (this._busy || this._client === name) return;
                this._cancelLevels();
                this._confirm = null;
                this._profile.visible = false;
                this._saved = null;
                this._client = name;
                this._remember(name);
                this._feedback.text = '';
                this._sync();
            }, 'igo-tab', true);
        }

        const card = box(page, 'igo-card igo-voice-card', true);
        const header = box(card, 'igo-inline');
        this._title = text(header, 'Voice chat', 'igo-section', true);
        this._open = button(header, 'Open', () => {
            if (!this._app) return;
            try {
                this._app.launch([], global.create_app_launch_context(0, -1));
                close();
            } catch {
                this._feedback.text = 'Could not open the application.';
                this._sync();
            }
        }, 'igo-small');
        this._actions = box(card, 'igo-inline');
        button(this._actions, 'Toggle mute', () => this._shortcut('toggleMute'), 'igo-button', true);
        button(this._actions, 'Toggle deafen', () => this._shortcut('toggleDeafen'), 'igo-button', true);
        this._leave = button(this._actions, 'Leave', () => {
            this._confirm = this._data.socket;
            this._sync();
            this._cancel.grab_key_focus();
        }, 'igo-button igo-voice-danger', true);
        this._question = box(card, 'igo-inline');
        text(this._question, 'Leave this call?', '', true);
        this._cancel = button(this._question, 'Cancel', () => {
            this._confirm = null;
            this._sync();
            this._leave.grab_key_focus();
        });
        button(this._question, 'Leave call', () => {
            const token = this._confirm;
            this._confirm = null;
            if (token && token === this._data.socket) this._shortcut('disconnectFromVoiceChannel');
            this._sync();
            this._leave.grab_key_focus();
        }, 'igo-button igo-voice-danger');
        this._hint = text(card, '', 'igo-muted');
        this._feedback = text(card, '', 'igo-note');

        const input = box(page, 'igo-card igo-voice-card', true);
        const row = box(input, 'igo-inline');
        text(row, 'Local microphone', 'igo-section', true);
        this._mic = button(row, 'Block input', () => this._mute(this._client + 'Mic'), 'igo-small');
        this._micState = text(input, '', 'igo-muted');
        this._scope = text(input, 'Applies to this stream only. Rejoining can reset it.', 'igo-muted');
        const talk = box(input, 'igo-inline');
        talk.visible = Boolean(shortcuts);
        this._talkState = text(talk, '', 'igo-muted', true);
        this._talk = button(talk, 'Push-to-talk', () => {
            if (sessions.talk) sessions.stop('talk');
            else if (!sessions.shortcut) shortcuts();
            else sessions.start('talk', this._client, this._stream(this._client + 'Mic')?.token);
        }, 'igo-small');
        this._warning = box(input, 'igo-inline');
        this._warningText = text(this._warning, '', 'igo-note', true);
        button(this._warning, 'Dismiss', () => {
            this._blocks.dismiss(this._client);
            this._sync();
        }, 'igo-small');

        const mix = box(page, 'igo-card igo-voice-card', true);
        const playback = box(mix, 'igo-inline');
        text(playback, 'Playback mix', 'igo-section', true);
        this._profileButton = button(playback, 'Profile', () => {
            this._profile.visible = !this._profile.visible;
            if (this._profile.visible) this._mix('read');
            else this._sync();
        }, 'igo-small');
        this._duck = button(playback, 'Auto mix', () => {
            if (sessions.duck) sessions.stop('duck');
            else sessions.start('duck', this._client, this._stream(this._client)?.token, pid,
                this._stream('Game')?.token);
        }, 'igo-small');
        this._game = this._level(mix, 'Game');
        this._chat = this._level(mix, 'Chat');
        this._route = box(mix, 'igo-inline');
        text(this._route, 'Chat output', 'igo-muted');
        this._destination = text(this._route, '', '', true);
        this._nextOutput = button(this._route, 'Next output', () => {
            const stream = this._stream(this._client);
            if (!stream?.outputs) return;
            this._preview = adjacent(stream.outputs.map(o => o.id), this._preview, 1);
            this._sync();
        }, 'igo-small');
        this._move = button(this._route, 'Move chat', () => {
            const stream = this._stream(this._client);
            if (!stream?.output || this._sessions.duck) return;
            this._send({op: 'output', slot: this._client, token: stream.token,
                from: stream.output, value: this._preview});
        }, 'igo-small');
        this._profile = box(mix, 'igo-hero-text', true, {visible: false});
        this._mixInfo = text(this._profile, '', 'igo-muted');
        this._musicRow = box(this._profile, 'igo-inline');
        this._musicToggle = toggle(this._musicRow, 'Include music', this._include, 'music', () => this._sync());
        this._musicLabel = text(this._musicRow, '', 'igo-muted', true);
        const controls = box(this._profile, 'igo-inline');
        this._storeMix = button(controls, 'Save mix', () => this._mix('save'), 'igo-small', true);
        this._applyMix = button(controls, 'Apply mix', () => this._mix('apply'), 'igo-small', true);
        this._undo = button(controls, 'Undo', () => this._mix('undo'), 'igo-small', true);
        this._forget = button(controls, 'Clear mix', () => this._mix('forget'), 'igo-small', true);
        this._mixState = text(mix, '', 'igo-muted');
        text(mix, 'Chat playback includes alerts and shared streams.', 'igo-muted');
        this._sync();
        try {
            this._worker = new Worker(directory, ['voice', pid], data => {
                if (this._closed) return;
                this._data = data;
                const unblock = data.reply && !data.error && this._busy?.op === 'mute' &&
                    this._busy.slot.endsWith('Mic') && !this._busy.value;
                this._blocks.observe(data.streams, unblock ? this._busy.token : null);
                if (!this._client) {
                    const vesktop = data.socket || data.streams.Vesktop || data.streams.VesktopMic;
                    const discord = data.streams.Discord || data.streams.DiscordMic;
                    this._client = !vesktop && (discord || (!this._apps.Vesktop && this._apps.Discord))
                        ? 'Discord' : 'Vesktop';
                }
                if (data.reply) {
                    this._busy = null;
                    this._feedback.text = data.error || data.message || '';
                }
                this._sync();
                this._flush();
            }, () => this._failed());
        } catch { this._failed(); }
    }

    _mix(action) {
        if (this._mixing || this._busy) return;
        const client = this._client;
        const command = {action, media: this._media, music: this._saved?.music,
            player: this._saved?.player, includeMusic: this._include.music && this._media,
            undo: this._saved?.undo, game: this._saved?.game, saved: this._saved?.saved,
            Game: this._stream('Game')?.token, [client]: this._stream(client)?.token};
        if (action === 'read') this._saved = null;
        this._mixing = true;
        this._feedback.text = '';
        this._sync();
        request(this._directory, ['mix', this._pid, client, JSON.stringify(command)], data => {
            if (this._closed) return;
            this._mixing = false;
            if (data.game && client === this._client) {
                this._saved = {...data, player: data.player ?? this._saved?.player};
                if (action === 'read' || action === 'forget')
                    this._musicToggle.checked = this._include.music = Boolean(data.music && this._media);
            }
            this._feedback.text = data.error || data.message || '';
            this._sync();
        });
    }

    _syncProfile(client) {
        const {game, saved} = this._saved ?? {};
        const ready = !this._mixing && !this._busy && !this._pending.size;
        const available = ready && game && !this._sessions.duck &&
            this._stream('Game')?.token && this._stream(client)?.token;
        enable(this._profileButton, !this._mixing && client && !this._busy);
        const {player, music, undo} = this._saved ?? {};
        const include = this._include.music && this._media;
        this._musicRow.visible = this._media;
        enable(this._musicToggle, ready && (player || include));
        const name = music?.app ?? player?.app;
        const percent = value => Math.round(value * 100) + '%';
        this._musicLabel.text = !name ? 'Play one music app to include it.' :
            name.slice(0, 20) + (player ? '  ' + percent(player.level) : '  unavailable') +
            (music ? '   ·   Saved ' + percent(music.level) : '');
        enable(this._storeMix, available && (!include || player));
        enable(this._applyMix, available && saved && (!include || (music && player)));
        this._undo.visible = Boolean(undo);
        enable(this._undo, ready && undo && !this._sessions.duck);
        enable(this._forget, saved && ready);
        if (!this._profile.visible) return;
        const gameLabel = game?.length > 24 ? game.slice(0, 23) + '…' : game;
        const values = saved ? 'Game ' + saved[0] + '%   ·   ' + client + ' ' + saved[1] + '%' :
            'No saved mix for ' + client;
        this._mixInfo.text = this._mixing ? 'Checking profile…' : !game ? 'Profile unavailable' :
            this._sessions.duck ? 'Stop auto mix to save or apply a profile.' : gameLabel + '   ·   ' + values;
    }

    _desktop(name) {
        for (const id of desktops[name]) {
            const app = GioUnix.DesktopAppInfo.new(id);
            if (app) return app;
        }
        return null;
    }

    _failed() {
        if (this._closed) return;
        this._cancelLevels();
        this._worker = this._busy = null;
        this._data = {streams: {}, offline: true};
        this._feedback.text = 'Voice helper unavailable. Reopen Voice to try again.';
        this._sync();
    }

    _level(parent, title) {
        const row = box(parent, 'igo-row');
        const name = text(row, title, 'igo-voice-label');
        const pick = button(row, 'Choose', () => {
            const slot = name.text;
            const choices = this._data.streams[slot]?.choices;
            if (!choices || this._busy) return;
            const next = adjacent(choices, this._stream(slot), 1);
            this._picks.set(slot, next.token);
            this._pending.delete(slot);
            this._sync();
        }, 'igo-small');
        const slider = add(row, new Slider(0));
        slider.y_align = center;
        slider.add_style_class_name('igo-voice-slider');
        const value = text(row, '', 'igo-purple igo-voice-value');
        const empty = text(row, '', 'igo-muted', true);
        const mute = button(row, 'Silence', () => this._mute(name.text), 'igo-small');
        let dragToken;
        slider.connect('drag-begin', () => { dragToken = this._stream(name.text)?.token; });
        slider.connect('drag-end', () => {
            dragToken = undefined;
            if (!this._closed) this._sync();
        });
        slider.connect('notify::value', () => {
            if (this._syncing || this._closed) return;
            const slot = name.text;
            const stream = this._stream(slot);
            if (!stream?.token || stream.mute || (dragToken && dragToken !== stream.token)) return;
            const percent = Math.round(slider.value * 100);
            value.text = percent + '%';
            this._pending.set(slot, {op: 'volume', slot, token: stream.token, value: percent});
            if (!this._timer) {
                this._timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 80, () => {
                    this._timer = 0;
                    this._flush();
                    return GLib.SOURCE_REMOVE;
                });
            }
        });
        return slot => {
            const stream = this._stream(slot);
            const pending = this._pending.get(slot);
            if (pending && pending.token !== stream?.token) this._pending.delete(slot);
            name.text = slot;
            const choices = this._data.streams[slot]?.choices;
            pick.visible = Boolean(choices);
            if (choices) {
                label(pick, stream ? (choices.indexOf(stream) + 1) + ' / ' + choices.length + ' ›' : 'Choose ›');
                pick.accessible_name = 'Next ' + slot + ' stream';
                enable(pick, !this._mixing && !this._busy);
            }
            slider.accessible_name = slot + ' volume';
            empty.visible = !stream?.token || stream.volume === null;
            empty.text = stream?.token ? 'Volume unavailable' :
                choices ? choices.length + ' playback streams' : missing(stream);
            slider.visible = value.visible = !empty.visible;
            mute.visible = Boolean(stream?.token);
            label(mute, stream?.mute ? 'Restore' : 'Silence');
            mute.accessible_name = mute.label + ' ' + slot + ' playback';
            if (!empty.visible && !this._pending.has(slot) && this._busy?.slot !== slot) {
                slider.value = Math.min(1, stream.volume / 100);
                value.text = stream.mute ? 'Off' : stream.volume + '%';
            }
            enable(slider, !this._mixing && !stream?.mute);
            enable(mute, !this._busy);
        };
    }

    refresh() {
        if (!this._closed) this._sync();
    }

    _sync() {
        this._syncing = true;
        const name = this._client ?? 'Vesktop';
        const {streams, socket, offline} = this._data;
        const native = name === 'Vesktop' && socket;
        if (!native || this._confirm !== socket) this._confirm = null;
        for (const [id, control] of Object.entries(this._buttons)) {
            control.set_style_class_name(id === name ? 'igo-tab igo-active' : 'igo-tab');
            enable(control, !this._busy && !this._mixing);
        }
        const app = this._apps[name];
        this._app = app ?? this._store;
        this._open.visible = Boolean(this._app);
        label(this._open, app ? 'Open ' + name : 'InfinityApps');
        this._title.text = native ? 'Call shortcuts' : name + ' audio';
        this._actions.visible = Boolean(native && !this._confirm);
        this._question.visible = Boolean(this._confirm);
        for (const control of this._actions.get_children()) enable(control, !this._busy);
        this._hint.text = native ? 'Check mute and deafen status in Vesktop.' :
            name === 'Discord' ? 'Local controls leave Discord call settings unchanged.' :
            'Open a compatible Vesktop version for call shortcuts.';
        this._feedback.visible = Boolean(this._feedback.text);
        const mic = streams[name + 'Mic'];
        const warning = this._blocks.warning(name, mic);
        this._warning.visible = Boolean(warning && (this._worker || offline));
        this._warningText.text = warning;
        this._scope.visible = !this._warning.visible;
        this._mic.visible = Boolean(mic?.token);
        const {talk, duck, shortcut} = this._sessions;
        enable(this._mic, !this._busy && talk?.client !== name);
        label(this._talk, talk ? 'Stop push-to-talk' : shortcut ? 'Enable push-to-talk' : 'Set shortcut');
        enable(this._talk, talk ? !talk.stopping : !shortcut || (!this._busy && mic?.token));
        this._talkState.text = talk ? talk.client + '  ·  Hold ' + shortcut + '  ·  30 s max' :
            shortcut ? 'Blocks input until you hold ' + shortcut : 'Push-to-talk  ·  Choose a key first';
        if (talk?.stopping) this._talkState.text = 'Stopping push-to-talk…';
        else if (talk && !talk.ready) this._talkState.text = 'Checking microphone block…';
        label(this._duck, duck ? 'Stop auto mix' : 'Start auto mix');
        enable(this._duck, duck ? !duck.stopping : !this._mixing && !this._busy && this._stream('Game')?.token && this._stream(name)?.token);
        this._mixState.text = duck ? duck.client + '  ·  ' + (duck.lowered ? 'Game volume reduced by 25%' : 'Monitoring playback') :
            'Auto mix lowers the game by 25% when chat plays audio.';
        label(this._mic, mic?.mute ? 'Unblock input' : 'Block input');
        this._micState.text = offline ? 'Audio service unavailable.' : mic?.token ?
            name + (mic.mute ? ' input blocked locally' : ' input stream available') :
            missing(mic) + ' for ' + name;
        this._micState.set_style_class_name(mic?.mute ? 'igo-peach' : 'igo-muted');
        const chat = this._stream(name);
        const outputs = chat?.outputs ?? [];
        this._route.visible = outputs.length > 1;
        if (this._routed !== chat?.token || this._origin !== chat?.output ||
            !outputs.some(o => o.id === this._preview)) {
            this._routed = chat?.token;
            this._origin = this._preview = chat?.output;
        }
        const target = outputs.find(o => o.id === this._preview);
        this._destination.text = oneLine(target?.title);
        enable(this._nextOutput, !duck && !this._busy && !this._mixing);
        enable(this._move, !duck && !this._busy && !this._mixing && target && this._preview !== this._origin);
        this._syncProfile(name);
        this._game('Game');
        this._chat(name);
        this._syncing = false;
        this._layout();
    }

    _send(command) {
        if (!this._worker || this._busy || !command.token) return;
        this._busy = command;
        this._feedback.text = '';
        this._worker.send(JSON.stringify(command));
        this._sync();
    }

    _shortcut(value) {
        if (this._client !== 'Vesktop' || this._busy || !this._data.socket) return;
        const now = GLib.get_monotonic_time();
        if (value === this._lastAction && now - this._lastTime < 500000) return;
        this._lastAction = value;
        this._lastTime = now;
        this._send({op: 'shortcut', value, token: this._data.socket});
    }

    _stream(slot) {
        const group = this._data.streams[slot];
        if (!group?.choices) return group;
        return group.choices.find(stream => stream.token === this._picks.get(slot));
    }

    _mute(slot) {
        const stream = this._stream(slot);
        if (stream?.token) this._send({op: 'mute', slot, token: stream.token, value: !stream.mute});
    }

    _flush() {
        if (this._busy || this._timer || !this._pending.size) return;
        const [slot, command] = this._pending.entries().next().value;
        this._pending.delete(slot);
        this._send(command);
    }

    _cancelLevels() {
        if (this._timer) GLib.Source.remove(this._timer);
        this._timer = 0;
        this._pending.clear();
    }

    destroy() {
        this._closed = true;
        this._cancelLevels();
        this._worker?.send('stop');
        this._worker = null;
    }
}
