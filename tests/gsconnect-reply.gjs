// Exercise GSConnect's installed reply dialog with an in-process phone and plugin.
import Gtk from 'gi://Gtk?version=3.0';
import Gdk from 'gi://Gdk?version=3.0';
import GObject from 'gi://GObject';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

const dir = 'file:///usr/share/gnome-shell/extensions/gsconnect@andyholmes.github.io';
const app = new Gtk.Application({application_id: 'org.gnome.Shell.Extensions.GSConnect',
    flags: Gio.ApplicationFlags.NON_UNIQUE});
app.register(null);
const {setup, setupGettext} = await import(dir + '/utils/setup.js');
setup(GLib.filename_from_uri(dir)[0]);
setupGettext();
const css = new Gtk.CssProvider();
css.load_from_resource('/org/gnome/Shell/Extensions/GSConnect/application.css');
Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION);
const {default: Reply} = await import(dir + '/service/ui/notification.js');
const Device = GObject.registerClass({Properties: {
    connected: GObject.ParamSpec.boolean('connected', 'Connected', 'Connected', GObject.ParamFlags.READWRITE, true),
}}, class extends GObject.Object {});
const {default: NotificationPlugin} = await import(dir + '/service/plugins/notification.js');
const device = new Device();
device.name = 'Example phone';
const plugin = new GObject.Object();
let packet;
device.sendPacket = value => { packet = value; };
plugin.device = device;
plugin.replyNotification = NotificationPlugin.prototype.replyNotification;
plugin.replyNotification('sample', '', {appName: 'Messenger', title: 'Example sender', text: 'Example message'});
const dialog = app.get_windows().find(window => window instanceof Reply);
if (!dialog || dialog.get_style_context().get_background_color(Gtk.StateFlags.NORMAL).alpha >= 1)
    throw Error('Expected the GSConnect action to open a translucent reply dialog');

function descendants(widget) {
    return [widget, ...(widget.get_children?.() ?? []).flatMap(descendants)];
}
const send = descendants(dialog).find(widget => widget instanceof Gtk.Button &&
    widget.get_style_context().has_class('suggested-action') && widget.visible);
if (!dialog.get_style_context().has_class('phone-reply') || !send || send.sensitive)
    throw Error('Expected the InfinityOS composer with Send initially disabled');
dialog.entry.buffer.text = '  ';
if (send.sensitive)
    throw Error('Whitespace enabled Send');
dialog.entry.buffer.text = 'Draft';
if (!send.sensitive)
    throw Error('Draft cannot be sent');
device.connected = false;
if (send.sensitive || !dialog.infobar.reveal_child || dialog.entry.buffer.text !== 'Draft')
    throw Error('Disconnect did not preserve the draft and disable Send');
Gtk.accel_groups_activate(dialog, Gdk.KEY_Return, Gdk.ModifierType.CONTROL_MASK);
if (packet)
    throw Error('Ctrl+Enter sent a reply while the device was offline');
device.connected = true;
if (!send.sensitive || dialog.infobar.reveal_child)
    throw Error('Reconnect did not restore Send');
send.clicked();
if (packet?.type !== 'kdeconnect.notification.reply' || packet.body.requestReplyId !== 'sample' ||
    packet.body.message !== 'Draft')
    throw Error('Footer action did not dispatch the reply to its originating notification');

plugin.replyNotification('second', '', {appName: 'Messenger', title: 'Another sender', text: 'Example'});
const next = app.get_windows().find(window => window instanceof Reply);
next.entry.buffer.text = 'Keyboard reply';
if (!Gtk.accel_groups_activate(next, Gdk.KEY_Return, Gdk.ModifierType.CONTROL_MASK) ||
    packet.body.requestReplyId !== 'second' || packet.body.message !== 'Keyboard reply')
    throw Error('Ctrl+Enter did not submit the second reply to its own conversation');
