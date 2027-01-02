#!/usr/bin/python3
"""Infinity OS desktop controls."""

import argparse
import sys
import subprocess
import threading
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk

from config_design_widgets import banner, icon, section
from config_design import DesignPage, TouchpadPage, DESIGN_CSS
from diagnostics import write_report
from launcher_i18n import tr
from launcher_surface import CONTENT_INSET, Surface, STYLE, banner_style, caption
from config_ai_i18n import tr as ai_tr
from config_ai_page import AiPage
from config_ai_models_page import ModelsPage
from config_proton_page import ProtonPage
from config_overclocking_page import OverclockingPage
from config_overclocking_i18n import tr as oc_tr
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
window.infinity-window box.infinity-nav separator.config-divider {
    background: rgba(222,207,250,.22); min-height: 1px; border: 0;
}
window.infinity-window.light-mode box.infinity-nav separator.config-divider {
    background: rgba(55,30,87,.19);
}
window.infinity-window box.infinity-nav label.crystal-caption { margin-top: 3px; }
window.infinity-window:not(.light-mode) box.oc-page scale,
window.infinity-window:not(.light-mode) box.oc-page scale label,
window.infinity-window:not(.light-mode) box.oc-page spinbutton,
window.infinity-window:not(.light-mode) box.oc-page spinbutton text,
window.infinity-window:not(.light-mode) box.oc-page button { color: #f3eef8; }
window.infinity-window:not(.light-mode) box.oc-page spinbutton,
window.infinity-window:not(.light-mode) box.oc-page button:not(.config-primary) { background: #373246; }
window.infinity-window:not(.light-mode) box.oc-page button:disabled,
window.infinity-window:not(.light-mode) box.oc-page spinbutton:disabled {
    background: #302d3b; color: #c1b9d1; opacity: 1;
}
window.infinity-window.light-mode box.oc-page button:disabled {
    background: #e6deef; color: #60546e; opacity: 1;
}
window.infinity-window box.oc-page button label,
window.infinity-window box.oc-page button image { color: inherit; }
window.infinity-window.light-mode box.oc-page scale label { color: #51445f; }
window.infinity-window box.oc-page button.config-primary:not(:disabled) { color: #fff; }
window.infinity-window box.oc-page button:disabled label { opacity: 1; }
window.infinity-window:not(.light-mode) box.oc-page dropdown popover contents { background: #302d3b; color: #f3eef8; }
window.infinity-window:not(.light-mode) box.oc-page dropdown,
window.infinity-window:not(.light-mode) box.oc-page dropdown label,
window.infinity-window:not(.light-mode) box.oc-page dropdown arrow { color: #f3eef8; }
window.infinity-window.light-mode box.oc-page dropdown label { color: #362844; }
window.infinity-window.light-mode box.oc-page dropdown popover contents { background: #f8f5fb; }
window.infinity-window box.oc-page dropdown row:selected label { color: #ffffff; }
window.infinity-window box.oc-page dropdown row:selected { background: #684493; }
window.infinity-window box.oc-page spinbutton:disabled,
window.infinity-window box.oc-page scale:disabled, window.infinity-window box.oc-page label:disabled { opacity: 1; }
window.infinity-window:not(.light-mode) box.oc-page scale:disabled label,
window.infinity-window:not(.light-mode) box.oc-page spinbutton:disabled text { color: #c1b9d1; }
/* Orchis uses -15px margins for its 32px thumb. Give our 20px thumb
   matching margins so GTK always allocates a 6px track. */
box.oc-page scale.horizontal { padding: 10px 18px 0; }
box.oc-page scale.horizontal > trough,
box.oc-page scale.horizontal > trough > highlight {
    min-height: 6px; border: none; border-radius: 3px; box-shadow: none;
}
box.oc-page scale.horizontal > trough { background: #817a93; }
box.oc-page scale.horizontal > trough > highlight { background: #c4a0ff; }
box.oc-page scale.horizontal > trough > slider {
    min-width: 16px; min-height: 16px; margin: -7px;
    background: #f3ebff; border: 2px solid #9970da; border-radius: 50%; box-shadow: none;
}
box.oc-page scale.horizontal > marks.bottom { margin: 9px 0 0; }
box.oc-page scale.horizontal > marks indicator { min-height: 4px; background: #938aa6; }
box.oc-page scale label { font-size: 12px; }
window.light-mode box.oc-page scale.horizontal > trough { background: #9489a5; }
window.light-mode box.oc-page scale.horizontal > trough > highlight { background: #684493; }
window.light-mode box.oc-page scale.horizontal > trough > slider { background: white; border-color: #684493; }
box.oc-page scale.horizontal:focus-visible > trough > slider,
box.oc-page scale.horizontal:hover > trough > slider { box-shadow: 0 0 0 4px rgba(166,126,228,.32); }
box.oc-page scale.horizontal:disabled > trough { opacity: .58; }
box.oc-page .oc-chart { color: #c6a9fa; }
window.light-mode box.oc-page .oc-chart { color: #694195; }
label.snapshot-ok, label.snapshot-warning { padding: 4px 9px; border-radius: 12px; font-size: 12px; font-weight: 700; }
label.snapshot-ok { color: #a7f3cb; background: rgba(57,188,112,.16); }
label.snapshot-warning { color: #ffcd8b; background: rgba(255,154,82,.16); }
window.light-mode label.snapshot-ok { color: #146343; }
window.light-mode label.snapshot-warning { color: #87450a; }
window.infinity-window { background: transparent; }
window.infinity-window image.config-icon { color: #b6a6d9; }
window.infinity-window.light-mode image.config-icon { color: #40368D; }
window.infinity-window label.config-badge { font-size: 12px; font-weight: 600; color: #c9b9f4; background: rgba(157,133,204,.16); padding: 3px 9px; border-radius: 12px; }
window.infinity-window.light-mode label.config-badge { color: #593585; }
window.infinity-window progressbar.config-meter trough, window.infinity-window progressbar.config-meter progress { min-height: 6px; border-radius: 3px; }
window.infinity-window progressbar.config-meter progress { background: #aa91dd; }
window.infinity-window progressbar.config-meter.low progress { background: #e6a674; }
window.infinity-window button.config-primary { background: #71599e; color: white; font-weight: 600; }
window.infinity-window button.config-primary:hover { background: #8269af; }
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
box.infinity-footer { border-top: 1px solid #392d49; padding-top: 12px; }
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
window.infinity-window.light-mode button.infinity-tab:checked { background: #40368D; border-color: #40368D; }
window.infinity-window.light-mode button.infinity-tab:checked label,
window.infinity-window.light-mode button.infinity-tab:checked image { color: #ffffff; }
window.infinity-window.light-mode button.infinity-close { background: #eee8f5; border-color: #d8cce4; color: #453651; }
window.infinity-window.light-mode button.infinity-close image { color: #453651; }
window.infinity-window.light-mode button.infinity-close:hover { background: #e3d8ef; color: #291f36; }
window.infinity-window.light-mode button.infinity-tab:focus-visible,
window.infinity-window.light-mode button.infinity-action:focus-visible,
window.infinity-window.light-mode button.infinity-close:focus-visible { outline: 2px solid #40368D; }
window.infinity-window.light-mode box.infinity-row,
window.infinity-window.light-mode button.infinity-action { background: #f8f5fb; border-color: #e0d6ea; color: #291f36; }
window.infinity-window.light-mode button.infinity-action image { color: #291f36; }
window.infinity-window.light-mode button.infinity-action:hover { background: #f0e9f7; border-color: #baa4cf; }
window.infinity-window.light-mode box.config-tools button:not(.config-primary),
window.infinity-window.light-mode box.config-tools spinbutton,
window.infinity-window.light-mode menubutton.config-menu > button {
    background: #e6deef;
    color: #38294b;
    box-shadow: none;
}
window.infinity-window.light-mode box.config-tools button:not(.config-primary):hover,
window.infinity-window.light-mode menubutton.config-menu > button:hover { background: #dbd0e9; }
window.infinity-window.light-mode box.config-tools button.link { background: transparent; color: #694195; }
window.infinity-window.light-mode box.config-tools spinbutton text,
window.infinity-window.light-mode box.config-tools spinbutton button,
window.infinity-window.light-mode box.config-tools dropdown > button label,
window.infinity-window.light-mode box.config-tools dropdown > button arrow { color: #38294b; }
window.infinity-window.light-mode progressbar.config-meter trough { background: #dbd1e6; }
window.infinity-window.light-mode progressbar.config-meter progress { background: #7956ab; }
window.infinity-window.light-mode progressbar.config-meter.low progress { background: #b86131; }
window.infinity-window.light-mode box.infinity-footer { border-color: #e0d6ea; }
window.infinity-window box.models-page button.infinity-tab { min-height: 34px; padding: 0 12px; }
window.infinity-window.light-mode box.config-tools.models-page button.infinity-tab:checked {
    background: #684493; border-color: #815da8; color: #fff;
}
window.infinity-window.light-mode box.models-page .model-search {
    background: #f2eef7; border: 1px solid #d6cce2; border-radius: 10px;
}
window.infinity-window.light-mode box.models-page .model-search,
window.infinity-window.light-mode box.models-page .model-search text,
window.infinity-window.light-mode box.models-page .model-search image { color: #30233e; }
window.infinity-window.light-mode box.models-page .model-search placeholder { color: #635675; opacity: 1; }
window.infinity-window box.models-page .model-search:focus-within { outline: 2px solid #9574bd; }
window.infinity-window box.models-page switch:checked { background: #8358ad; }
window.infinity-window box.models-page switch:checked slider { background: #fff; }
window.infinity-window box.models-page box.model-choices {
    padding: 3px; border-radius: 11px; background: rgba(9,8,17,.42); border: 1px solid rgba(200,177,244,.12);
}
window.infinity-window box.models-page box.model-choices button {
    background: transparent; color: #c6bcd6; border: 1px solid transparent; border-radius: 8px;
    min-height: 28px; min-width: 48px; padding: 0 11px; font-size: 13px; font-weight: 600; box-shadow: none;
}
window.infinity-window box.models-page box.model-choices button:hover { background: rgba(188,152,246,.13); color: #fff; }
window.infinity-window box.models-page box.model-choices button:checked {
    color: #fff; background: #684f95; border-color: #926eb9;
}
window.infinity-window box.models-page box.model-choices button:focus-visible { outline: 2px solid #d5b9ff; outline-offset: -2px; }
window.infinity-window.light-mode box.models-page box.model-choices { background: #e9e3f0; border-color: #ded4e9; }
window.infinity-window.light-mode box.models-page box.model-choices button { color: #49365e; background: transparent; }
window.infinity-window.light-mode box.models-page box.model-choices button:hover { background: #d7c9e6; }
window.infinity-window.light-mode box.models-page box.model-choices button:checked {
    color: #fff; background: #684493; border-color: #684493;
}
window.infinity-window.light-mode box.models-page box.model-choices button:focus-visible { outline-color: #aa85d6; }
window.infinity-window box.models-page button.infinity-tab spinner { min-width: 14px; min-height: 14px; }
window.infinity-window box.models-page button.infinity-tab label.config-badge { padding: 2px 7px; }
window.infinity-window box.models-page button.config-primary:disabled { opacity: .48; }
window.infinity-window button.infinity-tab:checked spinner { color: white; }

"""


def label(text, style=None):
    widget = Gtk.Label(label=tr(text))
    widget.set_xalign(0)
    if style:
        widget.add_css_class(style)
    return widget


def nav_section(nav, title):
    if nav.get_first_child() is not None:
        divider = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL,
                                margin_start=10, margin_end=10, margin_top=7)
        divider.add_css_class("config-divider")
        nav.append(divider)
    caption(nav, title)
    nav.get_last_child().set_margin_top(2)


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
        # Existing launchers use the stable stack IDs "AI" and "Local Models".
        parsed.tab = {"Local models": "Local Models", "Online models": "AI",
                      "Online Models": "AI"}.get(parsed.tab, parsed.tab)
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
        css.load_from_data(
            CSS + DESIGN_CSS + (PanelBackdrop.CSS if PanelBackdrop else b"") + STYLE
            + banner_style(__file__, "ai", "#242133", "#4e4169", width=348)
            + banner_style(__file__, "proton", "#192134", "#364969", width=348)
            + banner_style(__file__, "overclocking", "#201936", "#5a4489", width=300)
            + banner_style(__file__, "tweaks", "#1a2331", "#394956", width=348)
            + banner_style(__file__, "security", "#102753", "#185892")
            + banner_style(__file__, "backups", "#3d2334", "#974735"))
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
        card.set_size_request(min(1040, max(400, geometry.width - 48)),
                              min(704, max(360, geometry.height - 48)))
        card.add_css_class("infinity-card")
        overlay.add_overlay(card)
        self.window.set_child(overlay)

        compact = geometry.width < 980
        if compact:
            self.window.add_css_class("compact")
        self.surface = Surface(card, "InfinityConfig", "infinity-config", compact, tr("Close InfinityConfig"))
        card = self.surface.body
        nav = self.surface.nav
        if self.surface.menu:
            self.surface.menu.add_css_class("config-menu")
        self.heading = label("Design", "infinity-setting-name")
        self.surface.controls.append(self.heading)
        nav_section(nav, "Desktop")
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
            if name == "Tweaks":
                nav_section(nav, "Tools")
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
                self.design = DesignPage(compact=geometry.width < 760 or 980 <= geometry.width < 1030)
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
                page.append(section(tr("Maintenance")))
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
        footer.set_margin_start(CONTENT_INSET)
        footer.set_margin_end(CONTENT_INSET)
        footer.set_margin_bottom(16)
        self.status = label("Changes apply immediately.", "infinity-muted")
        self.status.set_wrap(True)
        footer.append(self.status)
        card.append(footer)
        self.proton_page = ProtonPage(self, nav, group)
        self.overclocking = OverclockingPage(self, nav, group, compact=geometry.width < 720)
        nav_section(nav, "AI")
        self.models_page = ModelsPage(self, nav, group, compact=geometry.width < 850)
        self.ai_page = AiPage(self, nav, group)
        nav_section(nav, "System")
        self.backups_page = BackupsPage(self, nav, group)
        self.security_page = SecurityPage(self, nav, group)
        self.tabs.update({
            "Proton": self.proton_page.tab,
            "Overclocking": self.overclocking.tab,
            "AI": self.ai_page.tab,
            "Local Models": self.models_page.tab,
            "Backups": self.backups_page.tab,
            "Security": self.security_page.tab,
        })
        for tab in self.tabs.values():
            tab.get_child().set_halign(Gtk.Align.START)
            tab.get_child().set_spacing(12)
        self.window.connect("close-request", self._close_requested)
        self.window.present()

    def _close_requested(self, *_args):
        oc = getattr(self, 'overclocking', None)
        if oc and oc.busy:
            oc.notice.set_text(oc_tr('Finish the GPU trial before leaving.'))
            return True
        if self.tweaks.busy:
            self.status.set_text(tr("Wait for the current tweak to finish."))
            return True
        if self.backups_page.busy:
            self.status.set_text(backups_tr("Wait for the current backup operation to finish."))
            return True
        models = getattr(self, "models_page", None)
        if models and models.busy:
            models.tab.set_active(True)
            self.status.set_text(ai_tr('Wait for the current AI operation to finish.'))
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
        if oc:
            oc.close()
        if models:
            models.close()
        self.ai_page.close()
        return False

    def _sync_color_scheme(self, *_args):
        if self.color_settings.get_string("color-scheme") == "prefer-dark":
            self.window.remove_css_class("light-mode")
        else:
            self.window.add_css_class("light-mode")

    def _select_tab(self, button, name):
        if button.get_active():
            oc = getattr(self, 'overclocking', None)
            if oc and oc.busy and name != 'Overclocking':
                oc.tab.set_active(True)
                return
            self.stack.set_visible_child_name(name)
            self.surface.dismiss_menu()
            self.heading.set_text(button.get_child().get_last_child().get_text())
            if hasattr(self, "status"):
                self.status.set_visible(name not in ("Touchpad", "Overclocking"))
                self.status.get_parent().set_visible(name != "Overclocking")
                hints = {
                    "Local Models": "Model settings apply to new sessions.",
                    "AI": "Model settings apply to new sessions.",
                    "Proton": "Install custom versions for native Steam and Flatpak.",
                    "Tweaks": "Some changes require administrator authentication.",
                }
                defaults = [tr(value) for value in (*hints.values(), "Changes apply immediately.")]
                if self.status.get_text() in defaults:
                    self.status.set_text(tr(hints.get(name, "Changes apply immediately.")))

    def _page(self, name, description):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        for side in ("start", "end", "top", "bottom"):
            getattr(page, "set_margin_" + side)(24)
        page.append(banner("tweaks", tr(name), tr(description)))
        return page

    def _add_shortcut(self, page, title, description, icon_name, command):
        button = Gtk.Button()
        content = Gtk.Box(spacing=14, margin_top=5, margin_bottom=5)
        content.append(icon(icon_name))
        details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, hexpand=True)
        for value, style in ((title, "infinity-setting-name"), (description, "infinity-muted")):
            line = label(value, style)
            line.set_wrap(True)
            details.append(line)
        content.append(details)
        content.append(Gtk.Image.new_from_icon_name("go-next-symbolic"))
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
