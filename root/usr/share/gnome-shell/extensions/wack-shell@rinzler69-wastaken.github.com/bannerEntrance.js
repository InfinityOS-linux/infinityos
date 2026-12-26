// SPDX-License-Identifier: GPL-3.0-or-later
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Urgency} from 'resource:///org/gnome/shell/ui/messageTray.js';

const PHONE_APP = 'org.gnome.Shell.Extensions.GSConnect';

// Keep Shell's native banner, actions and single popup blur. Identify phone
// messages by application ID so a sender's title cannot restyle another app.
export class BannerEntrance {
    constructor(bin = Main.messageTray._bannerBin) {
        this.bin = bin;
        this.bin.connectObject('child-added', (_bin, banner) => this._track(banner), this);
        for (const banner of this.bin.get_children())
            this._track(banner);
    }

    _track(banner) {
        const notification = banner.notification;
        if (!notification || !banner.has_style_class_name?.('notification-banner'))
            return;

        this._clear();
        this.banner = banner;
        this.notification = notification;
        const source = notification.source;
        if (source._appId === PHONE_APP || source.app?.get_id() === PHONE_APP + '.desktop')
            banner.add_style_class_name('infinity-phone-banner');

        const updateUrgency = () => {
            if (notification.urgency === Urgency.CRITICAL)
                banner.add_style_class_name('infinity-urgent');
            else
                banner.remove_style_class_name('infinity-urgent');
        };
        notification.connectObject('notify::urgency', updateUrgency, this);
        banner.connectObject('destroy', () => this._clear(), this);
        updateUrgency();
    }

    _clear() {
        this.notification?.disconnectObject(this);
        this.banner?.disconnectObject(this);
        this.banner?.remove_style_class_name('infinity-urgent');
        this.banner?.remove_style_class_name('infinity-phone-banner');
        this.notification = null;
        this.banner = null;
    }

    destroy() {
        this.bin.disconnectObject(this);
        this._clear();
    }
}
