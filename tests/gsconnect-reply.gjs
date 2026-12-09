// Exercise GSConnect's installed reply and chooser dialogs with in-process devices.
import Cairo from 'cairo';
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

async function checkHeaderSeam(dialog) {
    // Check the actual client pixels at the join between GTK's separate CSD
    // header and body. A second pair of rounded corners cuts out the body here.
    const seam = await new Promise((resolve, reject) => {
        const id = dialog.connect_after('draw', () => {
            dialog.disconnect(id);
            try {
                const header = dialog.get_titlebar().get_allocation();
                const surface = new Cairo.ImageSurface(Cairo.Format.ARGB32,
                    dialog.get_allocated_width(), dialog.get_allocated_height());
                dialog.draw(new Cairo.Context(surface));
                resolve(Gdk.pixbuf_get_from_surface(surface, header.x,
                    header.y + header.height + 1, header.width, 1));
            } catch (error) {
                reject(error);
            }
            return false;
        });
        dialog.queue_draw();
    });
    const pixels = seam.get_pixels();
    const alphaAt = x => pixels[x * seam.n_channels + 3];
    const centerAlpha = alphaAt(Math.floor(seam.width / 2));
    if (!seam.has_alpha || centerAlpha === 0 ||
        [2, seam.width - 3].some(x => alphaAt(x) < centerAlpha - 12))
        throw Error('The dialog body has exposed corners below its titlebar');
}

await checkHeaderSeam(dialog);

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

const {DeviceChooser} = await import(dir + '/service/ui/service.js');
app.settings = new Gio.Settings({schema_id: 'org.gnome.Shell.Extensions.GSConnect'});
app.manager = {devices: new Map()};
const choose = () => new DeviceChooser({title: 'Share a photo', action_name: 'share', action_target: null});
const empty = choose();
if (empty.get_widget_for_response(Gtk.ResponseType.OK).sensitive)
    throw Error('The empty chooser enabled Select');
empty.response(Gtk.ResponseType.CANCEL);

let selected;
for (const name of ['Pixel', 'iPhone']) {
    const phone = new Gio.SimpleActionGroup();
    Object.assign(phone, {id: name, name, icon_name: 'smartphone-symbolic'});
    const share = new Gio.SimpleAction({name: 'share'});
    share.connect('activate', () => { selected = name; });
    phone.add_action(share);
    app.manager.devices.set(name, phone);
}
const chooser = choose();
await checkHeaderSeam(chooser);
const scroller = descendants(chooser).find(widget => widget instanceof Gtk.ScrolledWindow);
if (!chooser.get_style_context().has_class('phone-chooser') || scroller?.shadow_type !== Gtk.ShadowType.NONE)
    throw Error('Expected the frameless InfinityOS device chooser');
const row = chooser.device_list.get_row_at_index(1);
chooser.device_list.select_row(row);
const target = row.device.name;
chooser.get_widget_for_response(Gtk.ResponseType.OK).clicked();
if (selected !== target)
    throw Error('The chooser did not dispatch to the selected device');
