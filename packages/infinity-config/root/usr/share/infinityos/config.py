#!/usr/bin/python3
"""Infinity OS desktop controls."""

import argparse
import sys
import subprocess
import threading
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk

from config_design import DesignPage, TouchpadPage, DESIGN_CSS
from diagnostics import write_report
from launcher_i18n import tr
from config_ai_i18n import tr as ai_tr
from config_ai_page import AiPage
from config_proton_page import ProtonPage
from config_backups_page import BackupsPage
from config_security_page import SecurityPage
from config_security import has_unseen_threats
from config_tweaks_page import TweaksControls
from config_backups_i18n import tr as backups_tr

try:
    from panel_backdrop import PanelBackdrop
except ImportError:
    PanelBackdrop = None


CSS = b"""
window.infinity-window { background: transparent; }
box.infinity-shade { background: rgba(6, 4, 11, 0.76); }
box.infinity-card { background: #121116; border: 1px solid #715b94; border-radius: 22px; box-shadow: 0 0 64px 8px rgba(100,83,148,0.28), 0 24px 72px rgba(0,0,0,0.65); color: #f3eef8; }
label.infinity-eyebrow { color: #bb9ce5; font-size: 11px; font-weight: 700; letter-spacing: 2px; }
label.infinity-title { color: #f8f5fc; font-size: 29px; font-weight: 700; }
label.infinity-subtitle { color: #ada1bd; font-size: 13px; }
box.infinity-nav { background: #19171e; border: 1px solid #3c304e; border-radius: 14px; padding: 5px; }
button.infinity-tab { background: transparent; border: 1px solid transparent; border-radius: 10px; color: #b8abc9; min-height: 42px; padding: 0 8px; font-size: 13px; font-weight: 600; box-shadow: none; }
button.infinity-tab label, button.infinity-tab image { color: #b8abc9; }
button.infinity-tab:hover { background: #332940; color: #f4ecff; }
button.infinity-tab:hover label, button.infinity-tab:hover image { color: #f4ecff; }
button.infinity-tab:checked { background: #66518f; border-color: #9275bd; color: #fff; box-shadow: 0 2px 9px rgba(0,0,0,0.25); }
button.infinity-tab:checked label, button.infinity-tab:checked image { color: #fff; }
button.infinity-tab:focus-visible { outline: 2px solid #c3a2ef; outline-offset: -2px; }
button.infinity-close { background: #251d30; border: 1px solid #40334f; border-radius: 20px; color: #d6c9e6; min-width: 34px; min-height: 34px; }
button.infinity-close image { color: #d6c9e6; }
button.infinity-close:hover { background: #403250; color: white; }
label.infinity-page-title { color: #f0eaf6; font-size: 19px; font-weight: 700; }
box.infinity-row { background: #211b2b; border: 1px solid #3d314e; border-radius: 12px; padding: 20px; }
label.infinity-setting-name { color: #f3eef8; font-size: 16px; font-weight: 700; }
label.infinity-value { color: #d7b6ff; font-size: 17px; font-weight: 700; }
label.infinity-muted { color: #a99db8; font-size: 13px; }
button.infinity-action { background: #211b2b; border: 1px solid #3d314e; border-radius: 12px; padding: 14px 18px; color: #f3eef8; box-shadow: none; }
button.infinity-action image { color: #f3eef8; }
button.infinity-action:hover { background: #352942; border-color: #8c6db5; }
button.infinity-action:focus-visible { outline: 2px solid #c3a2ef; }
box.infinity-footer { border-top: 1px solid #392d49; padding-top: 16px; }
window.infinity-window.light-mode box.infinity-shade { background: rgba(32, 24, 45, 0.28); }
window.infinity-window.light-mode box.infinity-card { background: #ffffff; border-color: #d5c6e6; color: #291f36; box-shadow: 0 24px 72px rgba(30, 19, 44, 0.22); }
window.infinity-window.light-mode label.infinity-eyebrow,
window.infinity-window.light-mode label.infinity-value { color: #654287; }
window.infinity-window.light-mode label.infinity-title,
window.infinity-window.light-mode label.infinity-page-title,
window.infinity-window.light-mode label.infinity-setting-name { color: #291f36; }
window.infinity-window.light-mode label.infinity-subtitle,
window.infinity-window.light-mode label.infinity-muted { color: #5c5269; }
window.infinity-window.light-mode box.infinity-nav { background: #f2edf8; border-color: #ddd1e9; }
window.infinity-window.light-mode button.infinity-tab,
window.infinity-window.light-mode button.infinity-tab label,
window.infinity-window.light-mode button.infinity-tab image { color: #51445f; }
window.infinity-window.light-mode button.infinity-tab:hover { background: #e5d9f2; }
window.infinity-window.light-mode button.infinity-tab:checked { background: #604583; border-color: #604583; }
window.infinity-window.light-mode button.infinity-tab:checked label,
window.infinity-window.light-mode button.infinity-tab:checked image { color: #ffffff; }
window.infinity-window.light-mode button.infinity-close { background: #eee8f5; border-color: #d8cce4; color: #453651; }
window.infinity-window.light-mode button.infinity-close image { color: #453651; }
window.infinity-window.light-mode button.infinity-close:hover { background: #e3d8ef; color: #291f36; }
window.infinity-window.light-mode button.infinity-tab:focus-visible,
window.infinity-window.light-mode button.infinity-action:focus-visible,
window.infinity-window.light-mode button.infinity-close:focus-visible { outline: 2px solid #604583; }
window.infinity-window.light-mode box.infinity-row,
window.infinity-window.light-mode button.infinity-action { background: #f8f5fb; border-color: #e0d6ea; color: #291f36; }
window.infinity-window.light-mode button.infinity-action image { color: #291f36; }
window.infinity-window.light-mode button.infinity-action:hover { background: #f0e9f7; border-color: #baa4cf; }
window.infinity-window.light-mode box.infinity-footer { border-color: #e0d6ea; }
"""


def label(text, style=None):
    widget = Gtk.Label(label=tr(text))
    widget.set_xalign(0)
    if style:
        widget.add_css_class(style)
    return widget


class InfinityConfig(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="org.infinityos.Config",
                         flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.window = None
        self.tabs = {}

    def do_command_line(self, command_line):
        parser = argparse.ArgumentParser(add_help=False)
        parser.add_argument("--review-threats", action="store_true")
        parser.add_argument("--tab")
        parser.add_argument("--focus", choices=("clamav", "yara"))
        parser.add_argument("--quick-scan", action="store_true")
        parsed, _unknown = parser.parse_known_args(command_line.get_arguments()[1:])
        if parsed.review_threats:
            # Login and unlock can both reach the same running application.
            if not has_unseen_threats():
                return 0
            parsed.tab = "Security"
        self.activate()
        if parsed.focus or parsed.quick_scan or parsed.tab == "Security":
            self.security_page.focus_engine(parsed.focus, quick_scan=parsed.quick_scan)
        elif parsed.tab and parsed.tab in self.tabs:
            self.tabs[parsed.tab].set_active(True)
        return 0

    def do_activate(self):
        if self.window:
            self.window.present()
            return

        self.window = Gtk.ApplicationWindow(application=self, title="InfinityConfig")
        self.window.set_decorated(False)
        self.window.add_css_class("infinity-window")
        if PanelBackdrop:
            PanelBackdrop(self.window, "ConfigReady")
        self.color_settings = Gio.Settings.new("org.gnome.desktop.interface")
        self.color_settings.connect("changed::color-scheme", self._sync_color_scheme)
        self._sync_color_scheme()
        self.window.maximize()
        css = Gtk.CssProvider()
        css.load_from_data(CSS + DESIGN_CSS + (PanelBackdrop.CSS if PanelBackdrop else b""))
        Gtk.StyleContext.add_provider_for_display(
            self.window.get_display(), css, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)

        overlay = Gtk.Overlay()
        shade = Gtk.Box()
        shade.add_css_class("infinity-shade")
        overlay.set_child(shade)
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        card.set_halign(Gtk.Align.CENTER)
        card.set_valign(Gtk.Align.CENTER)
        monitor = self.window.get_display().get_monitors().get_item(0)
        geometry = monitor.get_geometry()
        card.set_size_request(min(900, max(400, geometry.width - 48)),
                              min(650, max(360, geometry.height - 48)))
        card.add_css_class("infinity-card")
        overlay.add_overlay(card)
        self.window.set_child(overlay)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        header.set_margin_start(28)
        header.set_margin_end(22)
        header.set_margin_top(24)
        header.set_margin_bottom(20)
        icon = Gtk.Image.new_from_icon_name("infinity-config")
        icon.set_pixel_size(48)
        header.append(icon)
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        titles.set_hexpand(True)
        titles.append(label("InfinityConfig", "infinity-title"))
        titles.append(label("Adjust your Infinity OS desktop.", "infinity-subtitle"))
        header.append(titles)
        close = Gtk.Button(icon_name="window-close-symbolic")
        close.set_tooltip_text(tr("Close InfinityConfig"))
        close.add_css_class("infinity-close")
        close.set_valign(Gtk.Align.START)
        close.connect("clicked", lambda _button: self.window.close())
        header.append(close)
        card.append(header)

        nav = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        nav.add_css_class("infinity-nav")
        nav.set_margin_start(28)
        nav.set_margin_end(28)
        tab_scroll = Gtk.ScrolledWindow()
        tab_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        tab_scroll.set_child(nav)
        card.append(tab_scroll)
        self.stack = Gtk.Stack()
        self.stack.set_hexpand(True)
        self.stack.set_vexpand(True)
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        card.append(self.stack)

        group = None
        for name, symbol, description in (
            ("Design", "user-desktop-symbolic", "Cursor, dock and scrolling"),
            ("Touchpad", "input-touchpad-symbolic", ""),
            ("Tweaks", "preferences-system-symbolic", "System tools and diagnostics"),
        ):
            button = Gtk.ToggleButton()
            tab_content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            tab_content.set_halign(Gtk.Align.CENTER)
            tab_content.append(Gtk.Image.new_from_icon_name(symbol))
            tab_content.append(Gtk.Label(label=tr(name)))
            button.set_child(tab_content)
            button.set_hexpand(True)
            button.add_css_class("infinity-tab")
            if group:
                button.set_group(group)
            else:
                group = button
            button.connect("toggled", self._select_tab, name)
            self.tabs[name] = button
            nav.append(button)
            if name == "Design":
                self.design = DesignPage(compact=geometry.width < 760)
                self.stack.add_named(self.design, name)
            elif name == "Touchpad":
                self.touchpad = TouchpadPage()
                self.stack.add_named(self.touchpad, name)
            else:
                page = self._page(name, description)
                scroll = Gtk.ScrolledWindow()
                scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
                scroll.set_child(page)
                self.stack.add_named(scroll, name)
                self.tweaks = TweaksControls(self, page)
                self._add_shortcut(page, "Extensions", "Enable or disable GNOME extensions.",
                                   "application-x-addon-symbolic", ["gnome-extensions-app"])
                self._add_shortcut(page, "System settings", "Open GNOME system settings.",
                                   "preferences-system-symbolic", ["gnome-control-center"])
                self._add_shortcut(page, "Updates", "Check packages and device firmware.",
                                   "software-update-available-symbolic", ["infinity-updater"])
                self._add_shortcut(page, "Save diagnostic report",
                                   "Save a private report without logs or personal identifiers.",
                                   "document-save-symbolic", None)
        group.set_active(True)

        footer = Gtk.Box()
        footer.add_css_class("infinity-footer")
        footer.set_margin_start(28)
        footer.set_margin_end(28)
        footer.set_margin_bottom(22)
        self.status = label("Changes apply immediately.", "infinity-muted")
        self.status.set_wrap(True)
        footer.append(self.status)
        card.append(footer)
        self.proton_page = ProtonPage(self, nav, group)
        self.ai_page = AiPage(self, nav, group)
        self.backups_page = BackupsPage(self, nav, group)
        self.security_page = SecurityPage(self, nav, group)
        self.tabs.update({
            "Proton": self.proton_page.tab,
            "AI": self.ai_page.tab,
            "Backups": self.backups_page.tab,
            "Security": self.security_page.tab,
        })
        self.window.connect("close-request", self._close_requested)
        self.window.present()

    def _close_requested(self, *_args):
        if self.tweaks.busy:
            self.status.set_text(tr("Wait for the current tweak to finish."))
            return True
        if self.backups_page.busy:
            self.status.set_text(backups_tr("Wait for the current backup operation to finish."))
            return True
        if self.ai_page.busy:
            self.status.set_text(ai_tr('Wait for the current AI operation to finish.'))
            return True
        # A veto must leave every other tab usable. close() also tears
        # down callbacks on idle pages, so check the busy page first.
        security = getattr(self, "security_page", None)
        if security is not None and security.busy:
            return security.close()
        if self.proton_page.close():
            return True
        if security is not None:
            security.close()
        if design := getattr(self, "design", None):
            design.close()
        if touchpad := getattr(self, "touchpad", None):
            touchpad.close()
        self.backups_page.alive = False
        self.ai_page.close()
        return False

    def _sync_color_scheme(self, *_args):
        if self.color_settings.get_string("color-scheme") == "prefer-dark":
            self.window.remove_css_class("light-mode")
        else:
            self.window.add_css_class("light-mode")

    def _select_tab(self, button, name):
        if button.get_active():
            self.stack.set_visible_child_name(name)
            if hasattr(self, "status"):
                self.status.set_visible(name != "Touchpad")

    def _page(self, name, description):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        page.set_margin_start(28)
        page.set_margin_end(28)
        page.set_margin_top(24)
        page.append(label(name, "infinity-page-title"))
        page.append(label(description, "infinity-muted"))
        return page

    def _add_shortcut(self, page, title, description, icon_name, command):
        button = Gtk.Button()
        button.add_css_class("infinity-action")
        button.set_margin_top(4)
        content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        icon = Gtk.Image.new_from_icon_name(icon_name)
        icon.set_pixel_size(24)
        content.append(icon)
        copy = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        copy.append(label(title, "infinity-setting-name"))
        copy.append(label(description, "infinity-muted"))
        content.append(copy)
        button.set_child(content)
        if command:
            button.connect("clicked", self._launch_tool, command)
        else:
            button.connect("clicked", self._save_diagnostics)
        page.append(button)

    def _launch_tool(self, _button, command):
        try:
            subprocess.Popen(command, start_new_session=True)
        except OSError as error:
            self.status.set_text(tr("Could not open {app}: {error}").format(app=command[0], error=error))

    def _save_diagnostics(self, _button):
        self.status.set_text(tr("Collecting system information…"))

        def work():
            try:
                path = write_report()
            except OSError as error:
                GLib.idle_add(self.status.set_text, tr("Could not save report: {error}").format(error=error))
            else:
                GLib.idle_add(self.status.set_text, tr("Saved private report: {path}").format(path=path))

        threading.Thread(target=work, daemon=True).start()

if __name__ == "__main__":
    raise SystemExit(InfinityConfig().run(sys.argv))
