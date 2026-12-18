// SPDX-License-Identifier: GPL-3.0-or-later
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {PopupSwitchMenuItem} from 'resource:///org/gnome/shell/ui/popupMenu.js';

const center = Clutter.ActorAlign.CENTER;
const polish = GLib.get_language_names()[0].startsWith('pl');
const tr = (en, pl) => polish ? pl : en;

function label(text, style) {
    return new St.Label({text, style_class: style, y_align: center});
}

// GNOME 51 owns the list, action buttons, source ordering, focus and dismissal.
// Keep its cover and header in their original positions in the group layout.
class NotificationGroup {
    constructor(group, refresh) {
        this.group = group;
        this.rows = new Map();
        this.sourceIcon = new St.Icon({gicon: group.source.icon, style_class: 'message-source-icon',
            icon_size: 20, y_align: center});
        group._headerBox.insert_child_at_index(this.sourceIcon, 0);
        this.badge = new St.Button({style_class: 'infinity-group-count', can_focus: true,
            y_align: center, accessible_name: tr('Expand notifications', 'Rozwiń powiadomienia')});
        const row = new St.BoxLayout();
        this.count = label('', 'infinity-count-label');
        row.add_child(this.count);
        row.add_child(new St.Icon({icon_name: 'pan-down-symbolic', y_align: center}));
        this.badge.child = row;
        this.badge.connect('clicked', () => group.emit('expand-toggle-requested'));
        group.connectObject('child-added', refresh, 'child-removed', refresh,
            'notify::first-child', refresh, 'notify::expanded', refresh, this);
        // Detach the badge before its notification's header is destroyed.
        this._detach = () => {
            const parent = this.badge.get_parent();
            if (!parent) return;
            parent.disconnectObject(this);
            parent.expandButton.show();
            parent.remove_child(this.badge);
        };
    }

    sync(active) {
        const {group} = this;
        const items = group.get_children().filter(item => item.child?._header);
        const first = items[0]?.child;
        const expanded = active === group && items.length > 1;
        const header = items.length > 1 && !expanded ? first._header : null;
        if (header !== this.badge.get_parent()) {
            this._detach();
            if (header) {
                header.expandButton.hide();
                header.insert_child_below(this.badge, header.closeButton);
                header.connectObject('destroy', this._detach, this);
            }
        }
        this.count.text = String(items.length);
        this.badge.accessible_name = tr('Expand notifications', 'Rozwiń powiadomienia') + ' · ' + items.length;
        if (expanded) group.add_style_class_name('infinity-expanded');
        else group.remove_style_class_name('infinity-expanded');
        items.forEach((item, index) => {
            // Shell skips hidden wrappers when measuring a collapsed group,
            // removing the two rear edges while preserving each notification.
            item.visible = index === 0 || expanded;
            const message = item.child;
            if (expanded && index === items.length - 1) message.add_style_class_name('infinity-last');
            else message.remove_style_class_name('infinity-last');
            this._row(message, !!active, expanded);
        });
        return items.length;
    }

    // When the source is already shown in the group heading, put the
    // notification title next to its timestamp. Neighbouring groups keep
    // their app icon and title while Shell dims them behind the active group.
    _row(message, compact, expanded) {
        const header = message._header;
        const time = header.timeLabel;
        const content = time.get_parent();
        if (!this.rows.has(message)) {
            const title = label('', 'infinity-message-title');
            message.titleLabel.bind_property('text', title, 'text', GObject.BindingFlags.SYNC_CREATE);
            content.insert_child_below(title, time);
            this.rows.set(message, title);
            message.connectObject('destroy', () => this.rows.delete(message), this);
            time.x_expand = true;
            time.x_align = Clutter.ActorAlign.END;
        }
        const summary = compact && !message.expanded;
        header.get_first_child().visible = !expanded;
        content.get_first_child().visible = !summary;
        this.rows.get(message).visible = summary;
        message.titleLabel.visible = !summary;
        message.titleLabel.get_parent().get_parent().visible = !summary || expanded;
    }

    destroy() {
        this.group.disconnectObject(this);
        for (const [message, title] of this.rows) {
            message.disconnectObject(this);
            this._row(message, false, false);
            const time = message._header.timeLabel;
            time.x_expand = false;
            time.x_align = Clutter.ActorAlign.FILL;
            title.destroy();
        }
        this.rows.clear();
        this.sourceIcon.destroy();
        this._detach();
        this.badge.destroy();
        this.group.remove_style_class_name('infinity-expanded');
        for (const item of this.group.get_children()) {
            if (!item.child?._header) continue;
            item.show();
            item.child.remove_style_class_name('infinity-last');
        }
    }
}

export class ClockMenu {
    constructor(dateMenu = Main.panel.statusArea.dateMenu) {
        const list = dateMenu?._messageList;
        if (!list?._scrollView || !list._messageView?.messages || !list._clearButton || !dateMenu._date?._dateLabel)
            return;
        this.dateMenu = dateMenu;
        this.view = list._messageView;
        this.scrollView = list._scrollView;
        this.scrollPolicy = this.scrollView.vscrollbar_policy;
        // Keep the notification viewport scrollable without drawing over cards.
        this.scrollView.vscrollbar_policy = St.PolicyType.EXTERNAL;
        this.scrollView.add_style_class_name('infinity-clock-scroll');
        this.groups = new Map();
        this.box = dateMenu.menu.box;
        this.interface = new Gio.Settings({schema_id: 'org.gnome.desktop.interface'});
        this.interface.connectObject('changed::color-scheme', () => this._theme(), this);
        this.box.add_style_class_name('infinity-clock');
        this._theme();

        const column = list._scrollView.get_parent();
        this.controls = list._clearButton.get_parent();
        this.controlsAlign = this.controls.y_align;
        this.controls.y_align = Clutter.ActorAlign.END;
        this.heading = new St.BoxLayout({style_class: 'infinity-clock-heading'});
        this.heading.add_child(label(tr('Notifications', 'Powiadomienia'), 'infinity-clock-title'));
        this.total = label('', 'infinity-clock-total');
        this.heading.add_child(this.total);
        column.insert_child_at_index(this.heading, 0);
        const clear = list._clearButton;
        this.clearLabel = clear.label;
        this.clearAlign = clear.x_align;
        this.controls.remove_child(clear);
        clear.label = tr('Clear all', 'Wyczyść wszystkie');
        clear.x_align = Clutter.ActorAlign.END;
        this.heading.add_child(clear);

        this.dnd = new PopupSwitchMenuItem(tr('Do Not Disturb', 'Nie przeszkadzać'), false);
        this.dnd.x_expand = true;
        this.dnd.add_style_class_name('infinity-clock-dnd');
        this.dnd.insert_child_at_index(new St.Icon({icon_name: 'notifications-disabled-symbolic',
            y_align: center}), 0);
        this.controls.add_child(this.dnd);
        this.notifications = new Gio.Settings({schema_id: 'org.gnome.desktop.notifications'});
        this.notifications.bind('show-banners', this.dnd, 'state', Gio.SettingsBindFlags.INVERT_BOOLEAN);

        const date = dateMenu._date;
        const calendar = dateMenu._calendar;
        this.monthFormat = calendar._headerFormatWithoutYear;
        calendar._headerFormatWithoutYear = calendar._headerFormat;
        calendar._update();
        this.dateRow = new St.BoxLayout({x_expand: true, style_class: 'infinity-clock-heading'});
        this.dateLabel = label('', 'infinity-clock-title');
        this.dateLabel.x_expand = true;
        this.dateRow.add_child(this.dateLabel);
        this.dateRow.add_child(label(tr('Today', 'Dzisiaj'), 'infinity-clock-today'));
        date._dayLabel.hide();
        date._dateLabel.hide();
        date.child.add_child(this.dateRow);
        dateMenu._calendar.connectObject('selected-date-changed', (_calendar, time) => this._date(time), this);
        dateMenu.menu.connectObject('open-state-changed', (_menu, open) => {
            if (open) {
                this._date(GLib.DateTime.new_now_local());
                this._sync();
            }
        }, this);
        this._date(GLib.DateTime.new_from_unix_local(dateMenu._calendar._selectedDate.getTime() / 1000));
        this.view.connectObject('child-added', () => this._queue(), 'child-removed', () => this._queue(),
            'notify::expanded-group', () => this._sync(), this);
        this._sync();
    }

    _theme() {
        if (this.interface.get_string('color-scheme') === 'prefer-dark')
            this.box.remove_style_class_name('infinity-clock-light');
        else this.box.add_style_class_name('infinity-clock-light');
    }

    _date(time) {
        const text = time.format(polish ? '%A, %-d %b' : '%A, %b %-d');
        this.dateLabel.text = text.charAt(0).toUpperCase() + text.slice(1);
    }

    _queue() {
        if (this.pending) return;
        this.pending = GLib.idle_add(GLib.PRIORITY_DEFAULT, () => {
            this.pending = 0;
            this._sync();
            return GLib.SOURCE_REMOVE;
        });
    }

    _sync() {
        let total = 0;
        for (const group of this.view.messages) {
            if (!group._notificationToMessage) continue; // Leave media players alone.
            if (!this.groups.has(group)) {
                const state = new NotificationGroup(group, () => this._queue());
                this.groups.set(group, state);
                group.connectObject('destroy', () => {
                    this.groups.delete(group);
                    state.destroy();
                    this._queue();
                }, this);
            }
            total += this.groups.get(group).sync(this.view.expandedGroup);
        }
        this.total.text = String(total);
        this.total.visible = total > 0;
    }

    destroy() {
        if (!this.dateMenu) return;
        if (this.pending) GLib.Source.remove(this.pending);
        this.interface.disconnectObject(this);
        this.view.disconnectObject(this);
        this.dateMenu.menu.disconnectObject(this);
        this.dateMenu._calendar.disconnectObject(this);
        for (const [group, state] of this.groups) {
            group.disconnectObject(this);
            state.destroy();
        }
        this.groups.clear();
        this.scrollView.remove_style_class_name('infinity-clock-scroll');
        this.scrollView.vscrollbar_policy = this.scrollPolicy;
        this.dateRow.destroy();
        this.dateMenu._calendar._headerFormatWithoutYear = this.monthFormat;
        this.dateMenu._calendar._update();
        this.dateMenu._date._dayLabel.show();
        this.dateMenu._date._dateLabel.show();
        Gio.Settings.unbind(this.dnd, 'state');
        this.dnd.destroy();
        const clear = this.dateMenu._messageList._clearButton;
        this.heading.remove_child(clear);
        clear.label = this.clearLabel;
        clear.x_align = this.clearAlign;
        this.controls.y_align = this.controlsAlign;
        this.controls.add_child(clear);
        this.heading.destroy();
        this.box.remove_style_class_name('infinity-clock');
        this.box.remove_style_class_name('infinity-clock-light');
    }
}
