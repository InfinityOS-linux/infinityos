"""Shared navigation and illustration styles for InfinityApps and InfinityConfig."""
from pathlib import Path

from gi.repository import Gtk
from launcher_i18n import tr


CONTENT_INSET = 24

STYLE = b"""
window.infinity-window box.infinity-card { background: #1d1b28; border-color: rgba(255,255,255,.16); border-radius: 20px; }
window.infinity-window.shell-backdrop box.infinity-shade { background: rgba(7,5,14,.08); }
window.infinity-window.shell-backdrop box.infinity-card { background: rgba(27,24,49,.31); }
window.infinity-window.light-mode box.infinity-card { background: #f3eff8; border-color: rgba(52,25,85,.15); }
window.infinity-window.shell-backdrop.light-mode box.infinity-card { background: rgba(250,246,255,.71); }
window.infinity-window box.crystal-body { background: rgba(28,27,36,.94); border-left: 1px solid rgba(255,255,255,.12); }
window.infinity-window.light-mode box.crystal-body { background: rgba(252,250,255,.96); border-color: rgba(55,30,87,.12); }
window.infinity-window box.crystal-body box.infinity-row { background: rgba(255,255,255,.057); border-color: rgba(255,255,255,.055); padding: 12px 14px; border-radius: 12px; }
window.infinity-window box.crystal-body box.infinity-row:hover { background: rgba(255,255,255,.084); }
window.infinity-window.light-mode box.crystal-body box.infinity-row { background: #f2eef8; border-color: #e6deed; }
window.infinity-window box.infinity-card box.infinity-nav { padding: 0; background: transparent; border: 0; }
window.infinity-window box.infinity-nav button.infinity-tab { min-height: 36px; padding: 0 10px; border-radius: 10px; font-size: 14px; }
window.infinity-window box.infinity-nav button.infinity-tab:not(:checked) label,
window.infinity-window box.infinity-nav button.infinity-tab:not(:checked) image { color: #f6f2ff; }
window.infinity-window box.infinity-nav button.infinity-tab:hover { background: rgba(255,255,255,.11); }
window.infinity-window box.infinity-nav button.infinity-tab:checked { background: rgba(181,110,220,.34); border-color: rgba(232,181,255,.32); box-shadow: none; }
window.infinity-window.light-mode box.infinity-nav button.infinity-tab:not(:checked) label,
window.infinity-window.light-mode box.infinity-nav button.infinity-tab:not(:checked) image { color: #30233e; }
window.infinity-window.light-mode box.infinity-nav button.infinity-tab:checked { background: #684493; }
window.infinity-window label.crystal-brand { font-size: 17px; font-weight: 800; color: white; }
window.infinity-window label.crystal-caption { font-size: 12px; font-weight: 700; color: #d3cee4; }
window.infinity-window.light-mode label.crystal-brand, window.infinity-window.light-mode label.crystal-caption { color: #362844; }
window.infinity-window box.crystal-banner { border: 1px solid rgba(255,255,255,.10); border-radius: 12px; }
window.infinity-window box.crystal-banner label { color: #f7f3ff; }
window.infinity-window box.crystal-banner label.crystal-heading { font-size: 23px; font-weight: 800; color: white; }
window.infinity-window box.infinity-card button.infinity-close { min-width: 32px; min-height: 32px; border-radius: 18px; padding: 0; }
"""


def banner_style(source, name, start, end, *, width=210):
    uri = Path(source).resolve().with_name(f"crystal-{name}.svg").as_uri()
    return f"""
    box.crystal-banner.{name} {{
        background-image: url("{uri}"), linear-gradient(110deg, {start}, {end});
        background-repeat: no-repeat;
        background-position: right center, center;
        background-size: {width}px 112px, cover;
        padding: 12px 202px 12px 21px;
        min-height: 86px;
    }}
    window.compact box.crystal-banner.{name} {{
        background-size: {width * 73 // 112}px 73px, cover;
        padding: 9px 132px 9px 14px;
        min-height: 60px;
    }}
    """.encode()


def caption(nav, title):
    widget = Gtk.Label(label=tr(title), xalign=0, margin_start=10, margin_top=12, margin_bottom=3)
    widget.add_css_class("crystal-caption")
    nav.append(widget)


class Surface:
    def __init__(self, card, title, icon, compact, close_tip):
        card.set_orientation(Gtk.Orientation.HORIZONTAL)
        card.set_overflow(Gtk.Overflow.HIDDEN)
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        self.body.add_css_class("crystal-body")
        self.toolbar = Gtk.Box(spacing=10, margin_start=CONTENT_INSET, margin_end=CONTENT_INSET,
                               margin_top=16, margin_bottom=12)
        self.body.append(self.toolbar)
        self.nav = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        self.nav.add_css_class("infinity-nav")
        self.nav.set_hexpand(False)
        scroll = Gtk.ScrolledWindow(vexpand=True, child=self.nav)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, width_request=188,
                          margin_start=12, margin_end=12, margin_top=16, margin_bottom=16)
        brand = Gtk.Box(spacing=10, margin_start=10, margin_bottom=8)
        brand.append(Gtk.Image(icon_name=icon, pixel_size=30))
        name = Gtk.Label(label=title)
        name.add_css_class("crystal-brand")
        brand.append(name)
        sidebar.set_hexpand(False)
        sidebar.append(brand)
        sidebar.append(scroll)
        self.menu = None
        if compact:
            scroll.set_min_content_height(280)
            self.menu = Gtk.MenuButton(icon_name="open-menu-symbolic", tooltip_text=title,
                                       popover=Gtk.Popover(child=sidebar))
            self.toolbar.append(self.menu)
        else:
            card.append(sidebar)
        card.append(self.body)
        self.controls = Gtk.Box(spacing=8, hexpand=True)
        self.toolbar.append(self.controls)
        close = Gtk.Button(icon_name="window-close-symbolic", tooltip_text=close_tip, valign=Gtk.Align.CENTER)
        close.add_css_class("infinity-close")
        close.connect("clicked", lambda button: button.get_root().close())
        self.toolbar.append(close)

    def dismiss_menu(self):
        if self.menu:
            self.menu.popdown()
