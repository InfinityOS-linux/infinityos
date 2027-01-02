"""Common controls for the GTK wizard."""
from gi.repository import Gtk


def box(vertical=True, gap=14):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL,
                   spacing=gap)


def label(text, style='', center=False):
    obj = Gtk.Label(label=text, max_width_chars=41, xalign=.5 if center else 0, wrap=True,
                    justify=Gtk.Justification.CENTER if center else Gtk.Justification.LEFT)
    if style:
        obj.add_css_class(style)
    return obj


def button(text, fn, style=''):
    obj = Gtk.Button(label=text)
    if style:
        obj.add_css_class(style)
    obj.connect('clicked', lambda _: fn())
    return obj


def dropdown(values, value, fn, *, display=str):
    values = list(values)
    obj = Gtk.DropDown.new_from_strings([display(item) for item in values])
    if len(values) > 10:
        # GTK needs an explicit search expression even for a Gtk.StringList.
        obj.set_expression(Gtk.PropertyExpression.new(Gtk.StringObject, None, 'string'))
        obj.set_search_match_mode(Gtk.StringFilterMatchMode.SUBSTRING)
        obj.set_enable_search(True)
    obj.set_selected(values.index(value))
    obj.connect('notify::selected', lambda widget, _: fn(values[widget.get_selected()]))
    return obj
