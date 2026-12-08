// SPDX-License-Identifier: GPL-3.0-or-later
import Clutter from 'gi://Clutter';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Urgency} from 'resource:///org/gnome/shell/ui/messageTray.js';

// Animate the message itself. Shell retains the container, timeout, dismissal,
// hover/focus handling, and all lock-screen visibility decisions.
export class BannerEntrance {
    constructor() {
        this.bin = Main.messageTray._bannerBin;
        this.bin.connectObject('child-added', (_bin, banner) => {
            if (!banner.has_style_class_name?.('notification-banner'))
                return;
            this.banner = banner;
            banner.connectObject('destroy', () => {
                this.notification.disconnectObject(this);
                this.notification = null;
                this.banner = null;
                this.mappedId = 0;
            }, this);
            const notification = banner.notification;
            const updateUrgency = () => {
                if (notification.urgency === Urgency.CRITICAL)
                    banner.add_style_class_name('infinity-urgent');
                else
                    banner.remove_style_class_name('infinity-urgent');
            };
            this.notification = notification;
            notification.connectObject('notify::urgency', updateUrgency, this);
            updateUrgency();

            const enter = () => {
                if (!banner.mapped)
                    return;
                if (this.mappedId) {
                    banner.disconnect(this.mappedId);
                    this.mappedId = 0;
                }
                if (!St.Settings.get().enable_animations || Main.sessionMode.isLocked)
                    return;
                const monitor = Main.layoutManager.primaryMonitor;
                if (!monitor)
                    return;
                banner.translation_y = monitor.height;
                banner.ease({translation_y: 0, duration: 300, mode: Clutter.AnimationMode.EASE_OUT_CUBIC});
            };
            this.mappedId = banner.mapped ? 0 : banner.connect('notify::mapped', enter);
            enter();
        }, this);
    }

    destroy() {
        this.bin.disconnectObject(this);
        if (this.banner) {
            this.notification.disconnectObject(this);
            if (this.mappedId)
                this.banner.disconnect(this.mappedId);
            this.banner.disconnectObject(this);
            this.banner.remove_style_class_name('infinity-urgent');
            this.banner.remove_transition('translation-y');
            this.banner.translation_y = 0;
        }
    }
}
