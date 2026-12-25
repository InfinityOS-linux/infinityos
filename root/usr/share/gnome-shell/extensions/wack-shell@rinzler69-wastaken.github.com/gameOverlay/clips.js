// SPDX-License-Identifier: GPL-3.0-or-later
import Cogl from 'gi://Cogl';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {request} from './backend.js';
import {formattedTime} from './history.mjs';
import {add, box, button, center, scale, text} from './widgets.js';

export class ClipsPage {
    constructor(page, directory, layout, close, feedback) {
        this._directory = directory;
        this._layout = layout;
        this._close = close;
        this._feedback = feedback;
        const top = box(page, 'igo-inline');
        this._title = text(top, 'Saved clips', 'igo-section', true);
        this._reload = button(top, 'Refresh', () => this.load(0), 'igo-small');
        this._folder = button(top, 'Open folder', () => this._launch(this._uri), 'igo-small');
        this._folder.hide();
        this._list = box(page, 'igo-page', true);
        this.load(0);
    }

    load(page) {
        if (this._loading) {
            this._refreshPending = true;
            return;
        }
        this._loading = true;
        this._reload.reactive = false;
        const generation = this._generation = {};
        this._list.destroy_all_children();
        text(this._list, 'Loading local clips…', 'igo-muted');
        request(this._directory, ['clips', page], data => {
            if (generation !== this._generation) return;
            this._loading = false;
            this._reload.reactive = true;
            if (this._refreshPending) {
                this._refreshPending = false;
                this.load(0);
                return;
            }
            this._list.destroy_all_children();
            this._index = data.page;
            this._uri = data.folder;
            this._folder.visible = Boolean(data.folder);
            this._title.text = 'Saved clips' + (data.count ? '   ·   ' + data.count : '');
            if (data.error || !data.count) {
                const help = box(this._list, 'igo-card igo-voice-card', true);
                text(help, data.error || 'No saved clips yet', 'igo-hardware');
                text(help, data.error ? 'Try refreshing the gallery.' :
                    'Save a replay or finish a recording to see it here.', 'igo-muted');
            } else {
                for (const clip of data.items) this._row(clip);
                if (data.pages > 1) {
                    const nav = box(this._list, 'igo-inline');
                    if (data.page > 0)
                        button(nav, '‹  Newer', () => this.load(data.page - 1), 'igo-small');
                    text(nav, 'Page ' + (data.page + 1) + ' of ' + data.pages, 'igo-muted', true);
                    if (data.page + 1 < data.pages)
                        button(nav, 'Older  ›', () => this.load(data.page + 1), 'igo-small');
                }
            }
            this._layout();
        });
    }

    _row(clip) {
        const row = box(this._list, 'igo-card igo-inline');
        const thumb = box(row, '', false, {width: 144 * scale(), height: 94 * scale(), y_align: center});
        if (clip.image) {
            const content = St.ImageContent.new_with_preferred_size(256, 144);
            content.set_bytes(global.stage.get_context().get_backend().get_cogl_context(),
                new GLib.Bytes(GLib.base64_decode(clip.image)), Cogl.PixelFormat.RGB_888, 256, 144, 256 * 3);
            add(thumb, new St.Widget({content, width: 144 * scale(), height: 81 * scale(), y_align: center}));
        } else {
            add(thumb, new St.Icon({icon_name: 'video-x-generic-symbolic', icon_size: 34,
                x_expand: true, x_align: center, y_align: center}));
        }
        const info = box(row, 'igo-hero-text', true, {x_expand: true, y_align: center});
        text(info, clip.kind + '    ' + clip.clock, 'igo-hardware');
        text(info, [clip.date, clip.format, GLib.format_size(clip.size)].join('   ·   '), 'igo-muted');
        if (clip.seconds !== undefined)
            text(info, formattedTime(clip.seconds), 'igo-purple');
        const controls = box(row, 'igo-hero-text', true, {y_align: center});
        this._play(controls, clip);
        if (clip.marks?.length) {
            const count = clip.marks.length;
            button(controls, count + (count === 1 ? ' mark' : ' marks'), () => this._marks(clip, 0), 'igo-small');
        }
    }

    _marks(clip, offset) {
        this._generation = {};
        this._list.destroy_all_children();
        const header = box(this._list, 'igo-inline');
        button(header, '‹  Back', () => this.load(this._index), 'igo-small');
        text(header, clip.date + '    ' + clip.clock, 'igo-hardware', true);
        this._play(header, clip);
        const marks = box(this._list, 'igo-card', true);
        for (const [seconds, title] of clip.marks.slice(offset, offset + 8)) {
            const row = box(marks, 'igo-row');
            text(row, formattedTime(seconds), 'igo-purple');
            text(row, title, 'igo-hardware', true);
        }
        const nav = box(this._list, 'igo-inline');
        if (offset > 0) button(nav, 'Earlier', () => this._marks(clip, offset - 8), 'igo-small');
        if (offset + 8 < clip.marks.length)
            button(nav, 'Later', () => this._marks(clip, offset + 8), 'igo-small');
        text(this._list, 'Use the chapter menu in your player to jump to a bookmark.', 'igo-muted');
        this._layout();
    }

    _play(row, clip) {
        const play = button(row, 'Play', () => {
            if (!play.reactive) return;
            play.reactive = false;
            const generation = this._generation;
            request(this._directory, ['clips', 'open', clip.name, clip.token], data => {
                if (generation !== this._generation) return;
                play.reactive = true;
                if (data.uri) this._launch(data.uri);
                else this._feedback(data.error);
            });
        }, 'igo-small', false, 'media-playback-start');
        play.accessible_name = 'Play ' + clip.kind + ' ' + clip.date + ' ' + clip.clock;
    }

    _launch(uri) {
        if (!uri) return;
        this._close();
        Gio.AppInfo.launch_default_for_uri_async(uri, global.create_app_launch_context(0, -1), null,
            (_app, result) => {
                try { Gio.AppInfo.launch_default_for_uri_finish(result); }
                catch { Main.notify('Infinity GameHub', 'Could not open this clip or folder.'); }
            });
    }

    destroy() {
        this._generation = null;
    }
}
