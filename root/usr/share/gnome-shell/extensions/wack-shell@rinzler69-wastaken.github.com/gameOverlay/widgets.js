// SPDX-License-Identifier: GPL-3.0-or-later
import Clutter from 'gi://Clutter';
import St from 'gi://St';
import Blur from 'gi://Blur';

export const center = Clutter.ActorAlign.CENTER;
export const scale = () => St.ThemeContext.get_for_stage(global.stage).scale_factor;

export function add(parent, child) {
    parent.add_child(child);
    return child;
}

export function box(parent, style, vertical = false, extra = {}) {
    return add(parent, new St.BoxLayout({
        style_class: style,
        orientation: vertical ? Clutter.Orientation.VERTICAL : Clutter.Orientation.HORIZONTAL,
        ...extra,
    }));
}

export function text(parent, title, style = '', expand = false) {
    return add(parent, new St.Label({text: title, style_class: style, y_align: center, x_expand: expand}));
}

export function button(parent, title, clicked, style = 'igo-button', expand = false, icon = null) {
    const actor = add(parent, new St.Button({style_class: style, can_focus: true,
        y_align: center, x_expand: expand, accessible_name: title}));
    if (icon) {
        const row = box(actor, 'igo-inline', false, {x_align: center});
        add(row, new St.Icon({icon_name: icon + '-symbolic', style_class: 'igo-icon', y_align: center}));
        text(row, title);
    } else {
        actor.label = title;
    }
    actor.connect('clicked', clicked);
    return actor;
}

export function glass(parent, radius) {
    const bg = add(parent, new St.Widget({x_expand: true, y_expand: true}));
    bg.add_effect(new Blur.BlurEffect({mode: Blur.BlurMode.BACKGROUND,
        brightness: 0.78, radius: 54 * scale(), corner_radius: radius * scale()}));
}

export function section(parent, title) {
    text(parent, title, 'igo-section');
    return box(parent, 'igo-card', true);
}

// Step through longer lists in either direction without requiring another
// input grab. The same arrows are accessible to keyboard users.
export function option(parent, title, entries, state, key, changed) {
    const row = box(parent, 'igo-row');
    text(row, title, '', true);
    let index = Math.max(0, entries.findIndex(([v]) => v === state[key]));
    const move = direction => {
        index = (index + direction + entries.length) % entries.length;
        state[key] = entries[index][0];
        selected.text = entries[index][1];
        changed();
    };
    const arrow = (direction, label, icon) => {
        const control = add(row, new St.Button({style_class: 'igo-step', can_focus: true,
            accessible_name: label + title, y_align: center}));
        add(control, new St.Icon({icon_name: icon, style_class: 'igo-arrow', x_align: center, y_align: center}));
        control.connect('clicked', () => move(direction));
    };
    arrow(-1, 'Previous ', 'go-previous-symbolic');
    const selected = text(row, entries[index][1], 'igo-choice');
    arrow(1, 'Next ', 'go-next-symbolic');
    return row;
}

export function toggle(parent, title, state, key, changed) {
    const row = box(parent, 'igo-row');
    text(row, title, '', true);
    const control = add(row, new St.Button({style_class: 'igo-toggle', can_focus: true,
        toggle_mode: true, checked: state[key], accessible_name: title, y_align: center}));
    const knob = add(control, new St.Widget({style_class: 'igo-knob', y_align: center}));
    const sync = () => {
        knob.translation_x = (control.checked ? 9 : -9) * scale();
    };
    sync();
    control.connect('clicked', () => {
        state[key] = control.checked;
        sync();
        changed();
    });
    return control;
}

const ink = [[.82, .68, 1], [1, .73, .55], [.52, .85, 1], [.54, .93, .76]];

export function chart(parent, index, motion) {
    const actor = add(parent, new St.DrawingArea({style_class: 'igo-chart', x_expand: true, reactive: true}));
    actor.connect('motion-event', (_a, event) => {
        const [x] = event.get_coords();
        const [left] = actor.get_transformed_position();
        const [width] = actor.get_transformed_size();
        motion(Math.min(1, Math.max(0, (x - left) / width)));
        return Clutter.EVENT_PROPAGATE;
    });
    actor.connect('leave-event', () => { motion(null); return Clutter.EVENT_PROPAGATE; });
    let values = [], cursor = null, color = index;
    actor.connect('repaint', area => {
        const cr = area.get_context();
        try {
            const [w, h] = area.get_surface_size();
            const unit = scale();
            cr.setLineWidth(unit);
            cr.setSourceRGBA(1, 1, 1, .13);
            for (let i = 0; i <= 4; i++) {
                cr.moveTo(i * w / 4, 0);
                cr.lineTo(i * w / 4, h);
                cr.moveTo(0, i * h / 4);
                cr.lineTo(w, i * h / 4);
            }
            cr.stroke();
            const valid = values.filter(Number.isFinite);
            if (!valid.length) return;
            const bottom = Math.max(0, Math.min(...valid) * .9);
            const top = Math.max(bottom + 1, Math.max(...valid) * 1.05);
            const x = i => w * i / Math.max(1, values.length - 1);
            const y = v => h - h * (v - bottom) / (top - bottom);
            const rgb = ink[color];
            cr.setLineWidth(1.9 * unit);
            let start = 0;
            while (start < values.length) {
                if (!Number.isFinite(values[start])) { start++; continue; }
                let end = start;
                cr.moveTo(x(start), y(values[start]));
                while (Number.isFinite(values[end + 1])) {
                    end++;
                    cr.lineTo(x(end), y(values[end]));
                }
                cr.setSourceRGBA(...rgb, 1);
                cr.strokePreserve();
                cr.lineTo(x(end), h);
                cr.lineTo(x(start), h);
                cr.closePath();
                cr.setSourceRGBA(...rgb, .13);
                cr.fill();
                start = end + 1;
            }
            const i = cursor ?? values.length - 1;
            if (cursor !== null) {
                cr.setSourceRGBA(1, 1, 1, .7);
                cr.moveTo(x(i), 0);
                cr.lineTo(x(i), h);
                cr.stroke();
            }
            if (Number.isFinite(values[i])) {
                cr.setSourceRGBA(...rgb, 1);
                cr.arc(x(i), y(values[i]), unit * 3, 0, Math.PI * 2);
                cr.fill();
            }
        } finally { cr.$dispose(); }
    });
    return (series, point, frames) => {
        values = series;
        cursor = point;
        color = index + (frames ? 0 : 2);
        actor.queue_repaint();
    };
}
