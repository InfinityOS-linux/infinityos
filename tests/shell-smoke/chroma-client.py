"""Map the shared client-side window under each launcher application ID."""
import os
from pathlib import Path
import sys

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

sys.path.insert(0, os.environ["INFINITY_SMOKE_APP_DIR"])
from launcher_window import ChromaWindow, WINDOW_STYLE
from launcher_surface import Surface, STYLE

app_id, report_file = sys.argv[1:]
report = Path(report_file)
app = Gtk.Application(application_id=app_id)


def activate(app):
    window = ChromaWindow(application=app, title=app_id, width=900, compact_width=950)
    provider = Gtk.CssProvider()
    provider.load_from_data(WINDOW_STYLE + STYLE)
    Gtk.StyleContext.add_provider_for_display(window.get_display(), provider, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)
    window.surface = Surface(window.card, app_id, 'infinity-config', False, 'Close')

    def observe():
        temporary = report.with_suffix(".tmp")
        temporary.write_text(str(window._alpha))
        temporary.replace(report)
        return GLib.SOURCE_CONTINUE

    GLib.timeout_add(100, observe)
    window.present()


app.connect("activate", activate)
raise SystemExit(app.run([sys.argv[0]]))
