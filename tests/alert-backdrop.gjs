// Exercise both presentations of Files' confirmation without invoking a file operation.
import Adw from 'gi://Adw?version=1';
import Gdk from 'gi://Gdk?version=4.0';
import GLib from 'gi://GLib';
import Gtk from 'gi://Gtk?version=4.0';

const [path, mode, presentation] = ARGV;
Adw.init();
Adw.StyleManager.get_default().color_scheme = Adw.ColorScheme[`FORCE_${mode}`];
const css = new Gtk.CssProvider({prefers_color_scheme: Gtk.InterfaceColorScheme[mode]});
css.connect('parsing-error', (_provider, _section, error) => { throw error; });
css.load_from_path(path);
Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_USER);

const parent = presentation === 'sheet' ? new Adw.Window({default_width: 800, default_height: 500}) : null;
parent?.present();
const alert = new Adw.AlertDialog({heading: 'Empty Bin?', body: 'All items in the Bin will be permanently deleted.'});
alert.add_css_class('infinity-empty-bin');
alert.add_response('cancel', 'Cancel');
alert.add_response('empty', 'Empty Bin');
alert.set_close_response('cancel');
alert.set_response_appearance('empty', Adw.ResponseAppearance.DESTRUCTIVE);
alert.present(parent);
await new Promise(resolve => GLib.timeout_add(GLib.PRIORITY_DEFAULT, 600, () => {
    resolve();
    return GLib.SOURCE_REMOVE;
}));
if (!alert.get_mapped() || (parent && alert.get_root() !== parent))
    throw new Error(`Alert did not open as a ${presentation}`);
alert.get_root().destroy();
