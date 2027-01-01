// SPDX-License-Identifier: GPL-3.0-or-later
import Clutter from 'gi://Clutter';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {InjectionManager} from 'resource:///org/gnome/shell/extensions/extension.js';
import {WackBlurEffect} from './panelBlur.js';

const ICONS = ['system-log-out-symbolic', 'system-shutdown-symbolic',
    'system-reboot-symbolic', 'system-reboot-symbolic'];

// Shell reuses this dialog. Observe its existing countdown and leave its
// confirmation, inhibitors, pending updates and keyboard handling untouched.
export class SessionBadge {
    constructor(dialog = Main.endSessionDialog) {
        this.dialog = dialog;
        // The card itself is a native popup blur target. Soften the rest
        // of the current monitor only while the session overlay is mapped.
        this.backdrop = new WackBlurEffect({unscaled_radius: 6, brightness: 1});
        dialog.backgroundStack.add_effect(this.backdrop);
        const message = dialog._messageDialogContent;
        this.badge = new St.Widget({style_class: 'infinity-session-badge',
            layout_manager: new Clutter.BinLayout(), x_align: Clutter.ActorAlign.CENTER});
        this.ring = new St.DrawingArea({x_expand: true, y_expand: true});
        this.icon = new St.Icon({style_class: 'infinity-session-icon',
            x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER});
        this.badge.add_child(this.ring);
        this.badge.add_child(this.icon);
        this.ring.connect('repaint', area => {
            const cr = area.get_context();
            try {
                const [w, h] = area.get_surface_size();
                const radius = Math.min(w, h) / 2;
                const color = area.get_theme_node().get_foreground_color();
                cr.setSourceRGBA(color.red / 255, color.green / 255, color.blue / 255, color.alpha / 255);
                cr.setLineWidth(radius * 0.075);
                cr.arc(w / 2, h / 2, radius * 0.96, -Math.PI / 2, Math.PI * (2 * this.fraction - 0.5));
                cr.stroke();
            } finally {
                cr.$dispose();
            }
        });
        message.insert_child_at_index(this.badge, 0);
        // Shell rounds the description to ten-second intervals. Read the
        // live value after each native tick, even when the text didn't change.
        this.hooks = new InjectionManager();
        this.hooks.overrideMethod(dialog, '_sync', original => (...args) => {
            const result = original.apply(dialog, args);
            this.sync();
            return result;
        });
        dialog.connectObject('opened', () => this.sync(), this);
        this.sync();
    }

    sync() {
        const d = this.dialog;
        this.backdrop.enabled = Main.uiGroup.has_style_class_name('bms-popup-surface-dark') ||
            Main.uiGroup.has_style_class_name('bms-popup-surface-light');
        const ramdrive = d.dialogLayout._dialog.has_style_class_name('infinity-ramdrive-dialog');
        if (!ramdrive) {
            for (const action of d.buttonLayout.get_children().slice(1))
                action.add_style_class_name('infinity-session-action');
        }
        this.icon.icon_name = ramdrive ? 'folder-symbolic' : ICONS[d._type] ?? 'system-shutdown-symbolic';
        this.fraction = d._totalSecondsToStayOpen > 0
            ? Math.min(1, Math.max(0, d._secondsLeft / d._totalSecondsToStayOpen)) : 0;
        this.ring.visible = !ramdrive && this.fraction > 0;
        if (!this.ring.visible) return;
        this.ring.queue_repaint();

        // Leave translations, named user sessions and update warnings intact.
        const message = d._messageDialogContent;
        const match = /^The system will (power off|restart) automatically in \d+ seconds?$/.exec(message.description);
        if (match) {
            const seconds = Math.ceil(d._secondsLeft);
            message._description.clutter_text.set_markup(
                'InfinityOS will ' + match[1] + '\nautomatically in <b>' +
                seconds + (seconds === 1 ? ' second' : ' seconds') + '</b>.');
        }
    }

    destroy() {
        this.hooks.clear();
        this.dialog.backgroundStack.remove_effect(this.backdrop);
        this.dialog.disconnectObject(this);
        for (const action of this.dialog.buttonLayout.get_children())
            action.remove_style_class_name('infinity-session-action');
        const message = this.dialog._messageDialogContent;
        this.badge.destroy();
        if (message.description) message._description.text = message.description;
    }
}
