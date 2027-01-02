// SPDX-License-Identifier: GPL-3.0-or-later
import Cairo from 'cairo';
import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Rsvg from 'gi://Rsvg?version=2.0';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {artwork, connectionCard} from './controller.js';

const tr = text => GLib.dgettext('infinityos-shell', text);

function drawing(parent, x, y, width, height, paint) {
    const area = new St.DrawingArea({x, y, width, height, reactive: false});
    area.connect('repaint', actor => {
        const cr = actor.get_context();
        try {
            paint(cr, ...actor.get_surface_size());
        } finally {
            cr.$dispose();
        }
    });
    parent.add_child(area);
    return area;
}

function image(parent, x, y, width, height, svg) {
    const handle = Rsvg.Handle.new_from_data(new TextEncoder().encode(svg));
    return drawing(parent, x, y, width, height, (cr, w, h) =>
        handle.render_document(cr, new Rsvg.Rectangle({x: 0, y: 0, width: w, height: h})));
}

function fade(cr, width, height) {
    const shade = new Cairo.LinearGradient(0, 0, 0, height);
    shade.addColorStopRGBA(0, .04, .03, .10, 0);
    shade.addColorStopRGBA(.49, .03, .02, .08, .89);
    shade.addColorStopRGBA(1, .015, .012, .04, .99);
    cr.setSource(shade);
    cr.paint();
}

function marker(parent, target, left, top, unit) {
    const x = left + unit * target.x, y = top + unit * target.y;
    const r = 22 * unit;
    const halo = drawing(parent, x - r * 2, y - r * 2, 4 * r, 4 * r, (cr, w) => {
        const radius = w / 2;
        const glow = new Cairo.RadialGradient(radius, radius, 0, radius, radius, radius);
        glow.addColorStopRGBA(0, .72, .53, 1, 1);
        glow.addColorStopRGBA(.48, .72, .53, 1, .62);
        glow.addColorStopRGBA(1, .72, .53, 1, 0);
        cr.setSource(glow);
        cr.paint();
    });
    const ring = drawing(parent, x - r, y - r, 2 * r, 2 * r, (cr, w) => {
        cr.setSourceRGBA(.84, .74, 1, .98);
        cr.setLineWidth(w * .065);
        cr.arc(w / 2, w / 2, w * .46, 0, Math.PI * 2);
        cr.stroke();
    });
    const cap = image(parent, x - r, y - r, r * 2, r * 2, target.image);
    ring.set_pivot_point(.5, .5);
    cap.set_pivot_point(.5, .5);
    return (visible, motion) => {
        for (const actor of [halo, ring, cap])
            actor.visible = visible;
        if (!visible || !motion) return;
        ring.set_scale(1, 1);
        ring.opacity = 255;
        ring.ease({scale_x: 1.93, scale_y: 1.93, opacity: 0, duration: 1160,
            mode: Clutter.AnimationMode.EASE_OUT_QUAD});
        cap.set_scale(1.19, 1.19);
        cap.ease({scale_x: 1, scale_y: 1, duration: 760,
            mode: Clutter.AnimationMode.EASE_OUT_QUAD});
    };
}

// Shell chrome, never a focusable window. Everything including the gradient
// is click-through, so pointer motion can reach the original dialog.
export class ControllerHints {
    constructor(win, model) {
        this.window = win;
        this.model = model;
        this._root = new St.Widget({reactive: false, can_focus: false,
            layout_manager: new Clutter.FixedLayout(), clip_to_allocation: true});
        Main.layoutManager.addTopChrome(this._root);
        try {
            this._layout();
            Main.layoutManager.connectObject('monitors-changed', () => this._layout(), this);
            global.display.connectObject('window-entered-monitor', (_display, _index, window) => {
                if (window === this.window) this._layout();
            }, this);
            this._timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 1250, () => {
                this._pulse();
                return GLib.SOURCE_CONTINUE;
            });
        } catch (error) {
            this.destroy();
            throw error;
        }
    }

    _layout() {
        const monitor = Main.layoutManager.monitors[this.window.get_monitor()];
        const root = this._root;
        if (!monitor) {
            root.hide();
            return;
        }
        root.destroy_all_children();
        const {x, y, width, height} = monitor;
        const unit = Math.min(width / 1350, height / 780);
        const h = Math.round(unit * 340);
        root.set_position(x, y + height - h);
        root.set_size(width, h);
        root.show();
        drawing(root, 0, 0, width, h, fade);
        const left = (width - 540 * unit) / 2, top = h - 164 * unit;
        const pad = artwork(this.model);
        image(root, left, top, 540 * unit, 164 * unit, pad.image);
        this._markers = pad.targets.map(target => marker(root, target, left, top, unit));
        this._lines = [tr('Hold for 1s for mouse mode'), tr('Press both to toggle keyboard')].map((text, i) => {
            const row = new St.BoxLayout({opacity: i ? 0 : 255, style: 'spacing: 12px; color: #faf8ff;'});
            row.add_child(new St.Icon({icon_name: i ? 'input-keyboard-symbolic' : 'input-mouse-symbolic',
                icon_size: Math.round(32 * unit), style: 'color: #ccb0ff;'}));
            row.add_child(new St.Label({text, style: `font-family: IBM Plex Sans, sans-serif;
                font-size: ${Math.round(30 * unit)}px; font-weight: 500;`}));
            root.add_child(row);
            const w = Math.min(width * .96, row.get_preferred_width(-1)[1]);
            row.set_position((width - w) / 2, top - unit * 62);
            row.set_width(w);
            return row;
        });
        const close = new St.Label({text: tr('Hold any button to close'),
            style: `color: #ded8eb; font-size: ${Math.round(18 * unit)}px;`});
        root.add_child(close);
        const max = left - unit * 70;
        const size = Math.min(max, close.get_preferred_width(-1)[1]);
        close.set_width(size);
        const offset = width - size - 40 * unit;
        close.set_position(offset, h - 58 * unit);
        const radius = 11 * unit;
        this._dot = drawing(root, offset - 32 * unit, h - 57 * unit, radius * 2, radius * 2,
            (cr, w) => {
                cr.setSourceRGBA(.84, .75, 1, 1);
                cr.arc(w / 2, w / 2, .44 * w, 0, Math.PI * 2);
                cr.setLineWidth(.09 * w);
                cr.stroke();
                cr.arc(w / 2, w / 2, .11 * w, 0, Math.PI * 2);
                cr.fill();
            });
        this._dot.set_pivot_point(.5, .5);
        this._beat = 0;
        this._pulse();
        if (this._motion) {
            root.opacity = 0;
            root.translation_y = 120 * unit;
            root.ease({opacity: 255, translation_y: 0, duration: 420,
                mode: Clutter.AnimationMode.EASE_OUT_CUBIC});
        }
    }

    _pulse() {
        if (!this._root.visible) return;
        const settings = St.Settings.get();
        this._motion = settings.enable_animations && settings.reduced_motion !== St.ReducedMotion.REDUCE;
        const keyboard = this._beat >= 3;
        for (const [i, line] of this._lines.entries()) {
            const opacity = Boolean(i) === keyboard ? 255 : 0;
            if (this._beat % 3 === 0)
                line.ease({opacity, duration: this._motion ? 180 : 0});
        }
        this._markers[0](true, this._motion);
        this._markers[1](keyboard, this._motion);
        this._beat = (this._beat + 1) % 6;
    }

    holding(pressed) {
        if (!this._dot) return;
        this._dot.remove_all_transitions();
        this._dot.set_scale(1, 1);
        if (pressed && this._motion)
            this._dot.ease({scale_x: 1.7, scale_y: 1.7, duration: 1000,
                mode: Clutter.AnimationMode.LINEAR});
    }

    destroy() {
        if (this._timer) GLib.Source.remove(this._timer);
        this._timer = 0;
        Main.layoutManager.disconnectObject(this);
        global.display.disconnectObject(this);
        Main.layoutManager.removeChrome(this._root);
        this._root.destroy();
    }
}

// A single, non-interactive toast. Its lifetime is independent of pointer hints.
export class ConnectionNotice {
    show(model) {
        const svg = connectionCard(model, text => GLib.markup_escape_text(tr(text), -1));
        const monitor = Main.layoutManager.currentMonitor;
        if (!svg || !monitor) return;
        this.destroy();
        const scale = Math.min(1, (monitor.width - 32) / 532);
        const width = Math.round(532 * scale), height = Math.round(138 * scale);
        const root = new St.Widget({width, height, reactive: false, can_focus: false,
            layout_manager: new Clutter.FixedLayout()});
        image(root, 0, 0, width, height, svg);
        this._root = root;
        root.set_position(monitor.x + monitor.width - width - 16, monitor.y + 52);
        Main.layoutManager.addTopChrome(root);
        Main.layoutManager.connectObject('monitors-changed', () => this.destroy(), this);
        const settings = St.Settings.get();
        const motion = settings.enable_animations && settings.reduced_motion !== St.ReducedMotion.REDUCE;
        if (motion) {
            root.opacity = 0;
            root.translation_y = -18;
            root.ease({opacity: 255, translation_y: 0, duration: 330,
                mode: Clutter.AnimationMode.EASE_OUT_CUBIC});
        }
        this._timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 6500, () => {
            this._timer = 0;
            if (motion) root.ease({opacity: 0, duration: 240,
                onComplete: () => { if (root === this._root) this.destroy(); }});
            else this.destroy();
            return GLib.SOURCE_REMOVE;
        });
    }

    destroy() {
        if (!this._root) return;
        if (this._timer) GLib.Source.remove(this._timer);
        this._timer = 0;
        Main.layoutManager.disconnectObject(this);
        Main.layoutManager.removeChrome(this._root);
        this._root.destroy();
        this._root = null;
    }
}
