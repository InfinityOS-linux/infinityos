"""Fullscreen Wayland surface that acknowledges clicks through GameHub."""
import gi

gi.require_version('Gtk', '4.0')
from gi.repository import Gtk

app = Gtk.Application(application_id='org.infinityos.GameSmoke')


def activate(application):
    window = Gtk.ApplicationWindow(application=application, title='Game smoke')
    clicks = Gtk.GestureClick()
    clicks.connect('pressed', lambda *_: window.set_title('Game clicked'))
    window.add_controller(clicks)
    window.fullscreen()
    window.present()


app.connect('activate', activate)
raise SystemExit(app.run())
