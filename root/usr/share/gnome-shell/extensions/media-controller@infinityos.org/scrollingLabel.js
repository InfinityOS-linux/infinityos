// SPDX-License-Identifier: GPL-2.0-or-later
import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Pango from 'gi://Pango';
import St from 'gi://St';

const PAUSE_MS = 1200;

export const ScrollingLabel = GObject.registerClass(
class ScrollingLabel extends St.ScrollView {
    _init(styleClass) {
        super._init({
            style_class: 'mc-title-viewport',
            y_align: Clutter.ActorAlign.CENTER,
            enable_mouse_scrolling: false,
            enable_touch_scrolling: false,
        });
        this._label = new St.Label({style_class: styleClass});
        this._label.clutter_text.single_line_mode = true;
        const content = new St.BoxLayout();
        content.add_child(this._label);
        this.set_child(content);
        this._speed = 30;
        this._pause = 0;
        const settings = St.Settings.get();
        settings.connectObject('notify::enable-animations', () => this._configure(),
            'notify::reduced-motion', () => this._configure(), this);
        this.hadjustment.connect('changed', () => this._restart());
        this.connect('notify::mapped', () => this._restart());
        this.connect('destroy', () => this._stop());
    }

    setWidth(width) {
        if (width !== this._width) {
            this._width = width;
            this.set_style(`width: ${width}px;`);
        }
    }

    setText(text) {
        if (this._label.text !== text) {
            this._label.text = text;
            this.accessible_name = text;
            this._restart();
        }
    }

    setScrolling(enabled, speed, rightToLeft) {
        if (enabled === this._enabled && speed === this._speed && rightToLeft === this._rightToLeft)
            return;
        this._enabled = enabled;
        this._speed = speed;
        this._rightToLeft = rightToLeft;
        this._configure();
    }

    _configure() {
        const settings = St.Settings.get();
        this._animate = this._enabled && settings.enable_animations &&
            settings.reduced_motion !== St.ReducedMotion.REDUCE;
        this._label.clutter_text.ellipsize = this._animate ? Pango.EllipsizeMode.NONE : Pango.EllipsizeMode.END;
        this.set_policy(this._animate ? St.PolicyType.EXTERNAL : St.PolicyType.NEVER, St.PolicyType.NEVER);
        this._restart();
    }

    _stop() {
        if (this._pause)
            GLib.Source.remove(this._pause);
        this._pause = 0;
        this.hadjustment?.remove_transition('value');
    }

    _restart() {
        this._stop();
        const adj = this.hadjustment;
        if (!adj)
            return;
        const end = adj.upper - adj.page_size;
        if (!this.mapped || !this._animate || end <= adj.lower || adj.page_size === 0) {
            adj.value = adj.lower;
            return;
        }
        adj.value = this._rightToLeft ? adj.lower : end;
        this._pan(this._rightToLeft ? end : adj.lower);
    }

    _pan(target) {
        this._pause = GLib.timeout_add(GLib.PRIORITY_DEFAULT, PAUSE_MS, () => {
            this._pause = 0;
            const adj = this.hadjustment;
            const scale = St.ThemeContext.get_for_stage(global.stage).scale_factor;
            adj.ease(target, {
                duration: Math.max(1, Math.abs(target - adj.value) * 1000 / (this._speed * scale)),
                mode: Clutter.AnimationMode.LINEAR,
                onComplete: () => this._pan(target === adj.lower ? adj.upper - adj.page_size : adj.lower),
            });
            return GLib.SOURCE_REMOVE;
        });
    }
});
