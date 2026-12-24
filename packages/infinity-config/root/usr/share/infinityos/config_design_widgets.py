"""Shared page furniture for InfinityConfig."""
from gi.repository import Gtk, Pango


def copy(value, style='infinity-muted'):
    widget = Gtk.Label(label=value, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR)
    widget.add_css_class(style)
    return widget


def banner(kind, title, description):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
    box.add_css_class('crystal-banner')
    box.add_css_class(kind)
    box.set_vexpand(False)
    for value, style, align in ((title, 'crystal-heading', Gtk.Align.END),
                                (description, 'crystal-description', Gtk.Align.START)):
        line = copy(value, style)
        line.set_vexpand(True)
        line.set_valign(align)
        box.append(line)
    return box


def section(title, action=None):
    row = Gtk.Box(spacing=10, margin_top=4, margin_start=4)
    name = copy(title.upper(), 'crystal-caption')
    name.set_hexpand(True)
    row.append(name)
    if action:
        row.append(action)
    return row


def icon(name):
    image = Gtk.Image.new_from_icon_name(name)
    image.set_pixel_size(21)
    image.set_valign(Gtk.Align.START)
    image.set_margin_top(1)
    image.add_css_class('config-icon')
    return image


def row_title(name, symbol, detail=None):
    row = Gtk.Box(spacing=10, hexpand=True)
    row.append(icon(symbol))
    titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, hexpand=True)
    titles.append(copy(name, 'infinity-setting-name'))
    if detail is not None:
        titles.append(detail)
    row.append(titles)
    return row
