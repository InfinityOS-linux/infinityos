#!/usr/bin/python3
"""InfinityApps application chooser."""

import os
import re
import sys
import threading
from functools import lru_cache
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, Gio, GLib, Gtk
try:
    from gi.repository import Pango
except ImportError:
    Pango = None

from launcher_backend import (APPS, CRAFT_SUITE, active_local_model, matches_local_model, available, deactivate_local_model,
                              install, progress_reporting, privileged_transaction, installed, installed_flatpaks, catalog_state, selected_ai, downloaded_local_models,
                              open_lutris_installer, removable, uninstall)
import launcher_shared as shared
from launcher_i18n import tr
from launcher_surface import CONTENT_INSET, Surface, STYLE, banner_style, caption
from launcher_tv import enabled as tv_enabled, set_enabled as set_tv_enabled

try:
    from panel_backdrop import PanelBackdrop
except ImportError:
    PanelBackdrop = None


ICON_DIR = Path("/usr/share/infinityos/launcher-icons")
SECTIONS = (
    ("System", "preferences-system-symbolic", "Everyday essentials"),
    ("Systems", "computer-symbolic", "Run Windows and Android alongside InfinityOS"),
    ("Multimedia", "applications-multimedia-symbolic", "Streaming, music and video"),
    ("Gaming", "applications-games-symbolic", "Games, launchers and friends"),
    ("TV Mode", "video-display-symbolic",
     "Selecting a TV boot entry signs in to your account automatically."),
    ("Creative", "applications-graphics-symbolic", "Tools for making things"),
    ("Office", "applications-office-symbolic", "Documents and productivity"),
    ("Code", "applications-development-symbolic", "Build your workspace"),
    ("AI", "utilities-terminal-symbolic", "Assistants and command-line tools"),
)
TV_MODES = {
    "esde": ("EmulationStation (ES-DE)", "input-gaming-symbolic",
             "Browse your own ROMs in /emulation/roms; place BIOS files in /emulation/bios."),
    "steam": ("Steam Big Picture", "applications-games-symbolic",
              "Start Steam fullscreen without the GNOME desktop."),
}

CSS = b"""
window.infinity-window label.transfer-percent { font-weight: 700; font-variant-numeric: tabular-nums; color: #c8baff; }
window.infinity-window.light-mode label.transfer-percent { color: #58416e; }
window.infinity-window label.transfer-details { font-size: 12px; font-variant-numeric: tabular-nums; }
window.infinity-window box.catalog-results label.infinity-muted { font-size: 13px; }
window.infinity-window button.infinity-link { min-width: 22px; min-height: 22px; padding: 2px; }

window.infinity-window { background: transparent; }
box.infinity-shade { background: rgba(5, 7, 11, 0.50); }
box.infinity-card { background: rgba(10, 9, 14, 0.92); border: 1px solid rgba(255, 255, 255, 0.14); border-radius: 22px; box-shadow: 0 24px 72px rgba(0, 0, 0, 0.58); color: #f2f4f8; }
box.infinity-nav { background: rgba(8, 10, 14, 0.72); border: 1px solid rgba(255, 255, 255, 0.09); border-radius: 12px; padding: 3px; }
button.infinity-tab { background: transparent; border: 1px solid transparent; border-radius: 9px; color: #adb3c2; min-height: 30px; padding: 0 7px; font-size: 12.5px; font-weight: 600; box-shadow: none; }
button.infinity-tab label, button.infinity-tab image { color: #adb3c2; }
button.infinity-tab:hover { background: rgba(255, 255, 255, 0.08); color: #f6f7fb; }
button.infinity-tab:hover label, button.infinity-tab:hover image { color: #f6f7fb; }
button.infinity-tab:checked { background: rgba(64, 54, 141, 0.85); border-color: rgba(153, 145, 227, 0.55); color: #ffffff; box-shadow: 0 2px 10px rgba(0, 0, 0, 0.28); }
button.infinity-tab:checked label, button.infinity-tab:checked image { color: #ffffff; }
button.infinity-tab:focus-visible { outline: 2px solid #c3a2ef; outline-offset: -2px; }
window.infinity-window.shell-backdrop box.infinity-shade { background: rgba(5, 7, 11, 0.34); }
window.infinity-window.shell-backdrop box.infinity-card { background: rgba(9, 8, 13, 0.66); border-color: rgba(255, 255, 255, 0.14); box-shadow: 0 24px 70px rgba(0, 0, 0, 0.48); }
window.infinity-window.shell-backdrop box.infinity-nav { background: rgba(7, 9, 13, 0.52); border-color: rgba(255, 255, 255, 0.10); }
separator.infinity-top-divider { background: rgba(255, 255, 255, 0.10); min-height: 1px; }
window.infinity-window.light-mode separator.infinity-top-divider { background: #e0d6ea; }
label.infinity-page-title { color: #f5f7fb; font-size: 19px; font-weight: 700; }
box.infinity-row { background: rgba(8, 8, 8, 0.64); border: 1px solid rgba(255, 255, 255, 0.09); border-radius: 13px; padding: 12px 14px; }
box.infinity-row:hover { background: rgba(16, 16, 16, 0.64); border-color: rgba(255, 255, 255, 0.15); }
label.infinity-section { color: #C2BEF6; font-size: 11px; font-weight: 700; letter-spacing: 1px; }
label.infinity-app-name { color: #f5f7fb; font-weight: 700; }
label.infinity-app-status { color: #AEA8F2; font-size: 11px; font-weight: 600; }
label.infinity-app-status.pending-install { color: #8ce0b3; }
label.infinity-app-status.pending-remove { color: #ffb4bc; }
window.infinity-window switch { min-width: 48px; min-height: 26px; border-radius: 999px; background: rgba(255, 255, 255, 0.14); border: 1px solid rgba(255, 255, 255, 0.18); transition: all 150ms ease; }
window.infinity-window switch:hover { background: rgba(255, 255, 255, 0.22); border-color: rgba(255, 255, 255, 0.28); }
window.infinity-window switch:checked { background: #7d61ba; border-color: #a98ee6; }
window.infinity-window switch:checked:hover { background: #8c70ca; }
window.infinity-window switch:disabled { opacity: 0.42; }
window.infinity-window switch slider { min-width: 20px; min-height: 20px; margin: 2px; border-radius: 999px; background: #f4f5f8; box-shadow: 0 1px 4px rgba(0, 0, 0, 0.42); }
window.infinity-window.light-mode switch { background: rgba(41, 31, 54, 0.16); border-color: rgba(41, 31, 54, 0.22); }
window.infinity-window.light-mode switch:checked { background: #40368D; border-color: #40368D; }
button.infinity-save { background: #5146A1; border: 1px solid #9991E3; color: white; border-radius: 10px; min-width: 124px; min-height: 40px; font-weight: 700; }
button.infinity-save label { color: white; }
button.infinity-save:hover { background: #6259AF; }
button.infinity-save:disabled { background: rgba(255, 255, 255, 0.07); border-color: rgba(255, 255, 255, 0.08); color: #8c92a4; }
button.infinity-save:disabled label { color: #8c92a4; }
button.infinity-secondary { background: rgba(255, 255, 255, 0.07); border: 1px solid rgba(255, 255, 255, 0.14); border-radius: 10px; color: #e9ecf4; min-height: 40px; padding: 0 14px; font-weight: 600; }
button.infinity-secondary label { color: #e9ecf4; }
button.infinity-secondary:hover { background: rgba(255, 255, 255, 0.13); border-color: rgba(255, 255, 255, 0.24); }
button.infinity-close { background: rgba(255, 255, 255, 0.07); border: 1px solid rgba(255, 255, 255, 0.12); border-radius: 11px; color: #d9deeb; min-width: 38px; min-height: 38px; padding: 0; }
button.infinity-close image { color: #d9deeb; }
button.infinity-close:hover { background: rgba(255, 255, 255, 0.15); color: white; }
box.infinity-footer { background: transparent; border-top: 1px solid rgba(255, 255, 255, 0.09); padding-top: 12px; }
label.infinity-muted { color: #a7adbd; }
progressbar.infinity-install-progress trough { min-height: 6px; background: rgba(255, 255, 255, 0.08); border-radius: 3px; }
progressbar.infinity-install-progress progress { min-height: 6px; background: #9991E3; border-radius: 3px; }
button.infinity-link { color: #C2BEF6; }
button.infinity-link label { color: #C2BEF6; }
window.infinity-window.light-mode box.infinity-shade { background: rgba(32, 24, 45, 0.28); }
window.infinity-window.light-mode box.infinity-card { background: #ffffff; border-color: #d5c6e6; color: #291f36; box-shadow: 0 24px 72px rgba(30, 19, 44, 0.22); }
window.infinity-window.light-mode label.infinity-page-title,
window.infinity-window.light-mode label.infinity-app-name { color: #291f36; }
window.infinity-window.light-mode label.infinity-muted { color: #5c5269; }
window.infinity-window.light-mode box.infinity-nav { background: #f2edf8; border-color: #ddd1e9; }
window.infinity-window.light-mode entry.search { background: #f2edf8; border: 1px solid #ddd1e9; color: #291f36; }
window.infinity-window.light-mode entry.search image,
window.infinity-window.light-mode entry.search placeholder { color: #645972; opacity: 1; }
window.infinity-window.light-mode button.infinity-tab,
window.infinity-window.light-mode button.infinity-tab label,
window.infinity-window.light-mode button.infinity-tab image { color: #51445f; }
window.infinity-window.light-mode button.infinity-tab:hover { background: #e5d9f2; }
window.infinity-window.light-mode button.infinity-tab:checked { background: #40368D; border-color: #40368D; }
window.infinity-window.light-mode button.infinity-tab:checked label,
window.infinity-window.light-mode button.infinity-tab:checked image { color: #ffffff; }
window.infinity-window.light-mode box.infinity-row { background: #f8f5fb; border-color: #e0d6ea; }
window.infinity-window.light-mode box.infinity-row:hover { background: #f0e9f7; border-color: #baa4cf; }
window.infinity-window.light-mode label.infinity-section,
window.infinity-window.light-mode label.infinity-app-status { color: #654287; }
window.infinity-window.light-mode button.infinity-save { background: #40368D; border-color: #40368D; }
window.infinity-window.light-mode button.infinity-save:hover { background: #4d356e; }
window.infinity-window.light-mode button.infinity-save:disabled { background: #d8cce4; border-color: #d8cce4; color: #554866; }
window.infinity-window.light-mode button.infinity-save:disabled label { color: #554866; }
window.infinity-window.light-mode button.infinity-secondary { background: #f2edf8; border-color: #d8cce4; color: #3c2e4d; }
window.infinity-window.light-mode button.infinity-secondary label { color: #3c2e4d; }
window.infinity-window.light-mode button.infinity-secondary:hover { background: #e5d9f2; }
window.infinity-window.light-mode button.infinity-close { background: #eee8f5; border-color: #d8cce4; color: #453651; }
window.infinity-window.light-mode button.infinity-close image { color: #453651; }
window.infinity-window.light-mode button.infinity-close:hover { background: #e3d8ef; color: #291f36; }
window.infinity-window.light-mode button.infinity-tab:focus-visible,
window.infinity-window.light-mode button.infinity-save:focus-visible,
window.infinity-window.light-mode button.infinity-close:focus-visible { outline: 2px solid #40368D; }
window.infinity-window.light-mode box.infinity-footer { border-color: #e0d6ea; }
window.infinity-window.light-mode progressbar.infinity-install-progress trough { background: #e4d9ed; }
window.infinity-window.light-mode progressbar.infinity-install-progress progress { background: #40368D; }
window.infinity-window.light-mode button.infinity-link,
window.infinity-window.light-mode button.infinity-link label { color: #58347d; }
box.infinity-modal-scrim { background: rgba(4, 6, 10, 0.54); }
box.infinity-modal-scrim.light-mode { background: rgba(28, 20, 40, 0.28); }
box.infinity-review { background: rgba(16, 18, 26, 0.94); color: #f2f4f8; border: 1px solid rgba(255, 255, 255, 0.14); border-radius: 20px; box-shadow: 0 24px 64px rgba(0, 0, 0, 0.58); }
box.infinity-review label { color: #f2f4f8; }
box.infinity-review .review-header-icon { color: #d3c2f0; background: rgba(125, 97, 186, 0.25); border-radius: 12px; padding: 10px; }
box.infinity-review label.review-title { font-size: 23px; font-weight: 700; }
box.infinity-review .review-group { background: rgba(255, 255, 255, 0.05); border: 1px solid rgba(255, 255, 255, 0.09); border-radius: 12px; }
box.infinity-review .review-group-icon,
box.infinity-review label.review-group-title { color: #d3c2f0; font-weight: 700; }
box.infinity-review label.review-count { color: #d3c2f0; background: rgba(125, 97, 186, 0.25); border-radius: 9px; min-width: 26px; padding: 2px 4px; font-weight: 700; }
box.infinity-review .review-removal .review-group-icon,
box.infinity-review .review-removal label.review-group-title { color: #ffb9be; }
box.infinity-review .review-row { border-top: 1px solid rgba(255, 255, 255, 0.08); padding: 8px 12px; }
box.infinity-review .review-note { color: #b8becd; background: rgba(255, 255, 255, 0.045); border-radius: 10px; padding: 10px 12px; }
box.infinity-review .dialog-action-box { border-top: 1px solid rgba(255, 255, 255, 0.09); padding: 12px 18px; }
box.infinity-review button.review-back { min-width: 96px; min-height: 40px; padding: 0 16px; border-radius: 10px; background: rgba(255, 255, 255, 0.07); border: 1px solid rgba(255, 255, 255, 0.14); color: #e9ecf4; font-weight: 600; box-shadow: none; background-image: none; }
box.infinity-review button.review-back:hover { background: rgba(255, 255, 255, 0.14); border-color: rgba(255, 255, 255, 0.24); }
box.infinity-review button.review-back label { color: #e9ecf4; }
box.infinity-review button.review-confirm { min-width: 116px; min-height: 40px; padding: 0 18px; border-radius: 10px; background: #5146A1; border: 1px solid #9991E3; color: white; font-weight: 700; box-shadow: none; background-image: none; }
box.infinity-review button.review-confirm:hover { background: #6259AF; }
box.infinity-review button.review-confirm label { color: white; }
box.infinity-review .error-header-icon { color: #ffb9be; background: rgba(255, 110, 125, 0.16); border-radius: 12px; padding: 10px; }
box.infinity-review .error-log { padding: 12px 14px; font-family: monospace; font-size: 12px; }
box.infinity-review.light-mode { background: #ffffff; color: #291f36; border-color: #d5c6e6; box-shadow: 0 24px 64px rgba(30, 19, 44, 0.24); }
box.infinity-review.light-mode label { color: #291f36; }
box.infinity-review.light-mode .review-header-icon,
box.infinity-review.light-mode label.review-count { color: #603d84; background: #ece1f6; }
box.infinity-review.light-mode .error-header-icon { color: #8e3549; background: #f8e2e6; }
box.infinity-review.light-mode .review-group { background: #f8f5fb; border-color: #e0d6ea; }
box.infinity-review.light-mode .review-group-icon,
box.infinity-review.light-mode label.review-group-title { color: #603d84; }
box.infinity-review.light-mode .review-removal .review-group-icon,
box.infinity-review.light-mode .review-removal label.review-group-title { color: #8e3549; }
box.infinity-review.light-mode .review-row,
box.infinity-review.light-mode .dialog-action-box { border-color: #e0d6ea; }
box.infinity-review.light-mode .review-note { color: #51445f; background: #f0eaf7; }
box.infinity-review.light-mode button.review-back { background: #f2edf8; border-color: #d8cce4; color: #3c2e4d; }
box.infinity-review.light-mode button.review-back:hover { background: #e5d9f2; }
box.infinity-review.light-mode button.review-back label { color: #3c2e4d; }
box.infinity-review.light-mode button.review-confirm { background: #40368D; border-color: #40368D; }
box.infinity-review.light-mode button.review-confirm:hover { background: #4d356e; }
box.infinity-review.light-mode button.review-confirm label { color: white; }
"""


def label(text, style=None):
    widget = Gtk.Label(label=text)
    widget.set_xalign(0)
    if style:
        widget.add_css_class(style)
    return widget


class _ModalOverlay:
    """In-window modal sheet inside InfinityApps's Gtk.Overlay so Shell blur stays intact."""

    def __init__(self, app, title, default_width=550):
        self.app = app
        self.title = title
        self._responses = {}
        self._response_handlers = []
        self._escape_response = Gtk.ResponseType.CLOSE
        self._initial_focus = None
        self._key_controller = None

        self.scrim = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.scrim.add_css_class("infinity-modal-scrim")
        self.scrim.set_hexpand(True)
        self.scrim.set_vexpand(True)
        self.scrim.set_halign(Gtk.Align.FILL)
        self.scrim.set_valign(Gtk.Align.FILL)

        width = default_width
        if getattr(app, "window", None) is not None and app.window.get_display() is not None:
            monitors = app.window.get_display().get_monitors()
            if monitors.get_n_items() > 0:
                width = min(default_width, max(360, monitors.get_item(0).get_geometry().width - 64))

        self.panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.panel.add_css_class("infinity-review")
        self.panel.set_halign(Gtk.Align.CENTER)
        self.panel.set_valign(Gtk.Align.CENTER)
        self.panel.set_vexpand(True)
        self.panel.set_size_request(width, -1)
        if getattr(app, "window", None) is not None and app.window.has_css_class("light-mode"):
            self.add_css_class("light-mode")

        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.panel.append(self.content)

        self.action_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        self.action_box.add_css_class("dialog-action-box")
        self.action_box.set_halign(Gtk.Align.FILL)
        self.action_box.set_hexpand(True)
        self.left_actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.left_actions.set_halign(Gtk.Align.START)
        self.left_actions.set_visible(False)
        self.spacer = Gtk.Box()
        self.spacer.set_hexpand(True)
        self.right_actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.right_actions.set_halign(Gtk.Align.END)
        self.action_box.append(self.left_actions)
        self.action_box.append(self.spacer)
        self.action_box.append(self.right_actions)
        self.panel.append(self.action_box)
        self.scrim.append(self.panel)

    def has_css_class(self, name):
        return self.panel.has_css_class(name)

    def add_css_class(self, name):
        self.scrim.add_css_class(name)
        self.panel.add_css_class(name)

    def remove_css_class(self, name):
        self.scrim.remove_css_class(name)
        self.panel.remove_css_class(name)

    def get_content_area(self):
        return self.content

    def get_resizable(self):
        return False

    def add_button(self, text, response_id):
        button = Gtk.Button(label=text)
        button.set_valign(Gtk.Align.CENTER)
        button.connect("clicked", lambda _widget: self.response(response_id))
        if response_id == Gtk.ResponseType.CANCEL:
            button.add_css_class("review-back")
            self.left_actions.set_visible(True)
            self.left_actions.append(button)
            self._escape_response = response_id
        else:
            if response_id == Gtk.ResponseType.CLOSE:
                self._escape_response = response_id
            self.right_actions.append(button)
        self._responses[response_id] = button
        return button

    def get_widget_for_response(self, response_id):
        return self._responses.get(response_id)

    def set_focus(self, widget):
        self._initial_focus = widget

    def connect(self, signal_name, callback, *args):
        if signal_name != "response":
            return self.panel.connect(signal_name, callback, *args)
        self._response_handlers.append((callback, args))
        return len(self._response_handlers)

    def response(self, response_id):
        for callback, args in list(self._response_handlers):
            callback(self, response_id, *args)

    def present(self):
        if getattr(self.app, "active_modal", None) is not None and self.app.active_modal is not self:
            self.app.active_modal.destroy()
        self.app.active_modal = self
        if getattr(self.app, "card", None) is not None:
            self.app.card.set_sensitive(False)
        if getattr(self.app, "overlay", None) is not None and self.scrim.get_parent() is None:
            self.app.overlay.add_overlay(self.scrim)
        if getattr(self.app, "window", None) is not None and hasattr(Gtk, "EventControllerKey"):
            controller = Gtk.EventControllerKey()
            if hasattr(Gtk, "PropagationPhase"):
                controller.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
            controller.connect(
                "key-pressed",
                lambda _ctrl, keyval, _keycode, _state: (
                    (self.response(self._escape_response) or True) if keyval == 0xFF1B else False
                ),
            )
            self.app.window.add_controller(controller)
            self._key_controller = controller
        if self._initial_focus is not None:
            self._initial_focus.grab_focus()

    def destroy(self):
        if self._key_controller is not None and getattr(self.app, "window", None) is not None:
            self.app.window.remove_controller(self._key_controller)
            self._key_controller = None
        if getattr(self.app, "overlay", None) is not None and self.scrim.get_parent() is self.app.overlay:
            self.app.overlay.remove_overlay(self.scrim)
        if getattr(self.app, "active_modal", None) is self:
            self.app.active_modal = None
            if getattr(self.app, "card", None) is not None:
                self.app.card.set_sensitive(True)


@lru_cache(maxsize=256)
def catalog_icon(path):
    """Crop transparent margins and let GTK scale the icon for the display."""
    pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), 128, 128, True)
    if pixbuf.get_has_alpha():
        pixels = pixbuf.get_pixels()
        width, height = pixbuf.get_width(), pixbuf.get_height()
        stride, channels = pixbuf.get_rowstride(), pixbuf.get_n_channels()
        visible = [(x, y) for y in range(height) for x in range(width)
                   if pixels[y * stride + x * channels + 3] > 12]
        if visible:
            left = min(x for x, _ in visible)
            top = min(y for _, y in visible)
            pixbuf = pixbuf.new_subpixbuf(left, top,
                                          max(x for x, _ in visible) - left + 1,
                                          max(y for _, y in visible) - top + 1)
    _success, encoded = pixbuf.save_to_bufferv("png", [], [])
    return Gio.BytesIcon.new(GLib.Bytes.new(encoded))


def app_icon_cell(icon):
    icon.set_pixel_size(36)
    icon.set_halign(Gtk.Align.CENTER)
    icon.set_valign(Gtk.Align.CENTER)
    cell = Gtk.Box()
    cell.set_size_request(36, 36)
    cell.set_valign(Gtk.Align.START)
    cell.append(icon)
    return cell


class InfinityApps(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="org.infinityos.Setup")
        self.window = None
        self.overlay = None
        self.active_modal = None
        self.tabs = {}
        self.rows = {}
        self.switches = {}
        self.initial_active = {}
        self.notes = {}
        self.notice_rows = {}
        self.last_changed = set()
        self.pending_phone_open = False
        self.syncing_shared = False
        self.tv_switches = {}
        self.tv_rows = {}
        self.tv_initial = {}
        self.tv_notes = {}
        self.installer_buttons = []
        self.last_errors = []
        self.error_dialog = None
        self.busy = False
        self.opening_installers = 0
        self.closing = False
        self.close_when_idle = False
        self.close_timeout = 0
        self.progress_source = 0
        self.animation_tick = 0

    def do_activate(self):
        if self.window:
            self.window.present()
            return

        self.window = Gtk.ApplicationWindow(application=self, title="InfinityApps")
        self.window.set_decorated(False)
        self.window.add_css_class("infinity-window")
        if PanelBackdrop:
            PanelBackdrop(self.window, "SetupReady")
        self.color_settings = Gio.Settings.new("org.gnome.desktop.interface")
        self.color_settings.connect("changed::color-scheme", self._sync_color_scheme)
        self._sync_color_scheme()
        self.window.connect("close-request", self._close_requested)
        self.window.maximize()

        css = Gtk.CssProvider()
        css.load_from_data((PanelBackdrop.CSS if PanelBackdrop else b"") + CSS + STYLE
                           + banner_style(__file__, "apps", "#211f32", "#483e63", width=348))
        Gtk.StyleContext.add_provider_for_display(
            self.window.get_display(), css, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)

        overlay = Gtk.Overlay()
        self.overlay = overlay
        self.shade = Gtk.Box()
        self.shade.add_css_class("infinity-shade")
        overlay.set_child(self.shade)
        backdrop = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        backdrop.set_halign(Gtk.Align.CENTER)
        backdrop.set_valign(Gtk.Align.CENTER)
        monitor = self.window.get_display().get_monitors().get_item(0)
        geometry = monitor.get_geometry()
        backdrop.set_size_request(min(1020, geometry.width - 48), min(704, geometry.height - 48))
        backdrop.add_css_class("infinity-card")
        overlay.add_overlay(backdrop)
        self.window.set_child(overlay)
        self.card = backdrop
        if geometry.width < 950:
            self.window.add_css_class("compact")
        self._build_toolbar()
        backdrop = self.surface.body

        self.stack = Gtk.Stack()
        self.stack.set_vexpand(True)
        self.stack.set_size_request(-1, 280)
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(100)
        self.loading_label = label(tr("Reading installed applications…"), "infinity-muted")
        self.loading_label.set_vexpand(True)
        self.loading_label.set_valign(Gtk.Align.CENTER)
        self.loading_label.set_xalign(0.5)
        self.loading_label.set_justify(Gtk.Justification.CENTER)
        self.loading_label.set_wrap(True)
        self.loading_label.set_width_chars(1)
        self.loading_label.set_max_width_chars(72)
        self.loading_label.set_lines(6)
        if Pango:
            self.loading_label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
            self.loading_label.set_ellipsize(Pango.EllipsizeMode.END)
        backdrop.append(self.loading_label)
        self.retry_catalog = Gtk.Button(label=tr("Retry"))
        self.retry_catalog.set_halign(Gtk.Align.CENTER)
        self.retry_catalog.set_margin_bottom(24)
        self.retry_catalog.set_visible(False)
        self.retry_catalog.connect("clicked", lambda _button: self._load_catalog())
        backdrop.append(self.retry_catalog)
        self.shade.set_opacity(0)
        self.card.set_opacity(0)
        self.window.present()
        self._animate(opening=True)
        self._load_catalog()

    def _load_catalog(self):
        self.retry_catalog.set_visible(False)
        self.loading_label.set_text(tr("Reading installed applications…"))
        def work():
            try:
                result = catalog_state()
            except Exception as error:
                GLib.idle_add(self._catalog_ready, None, str(error))
            else:
                GLib.idle_add(self._catalog_ready, result, None)
        threading.Thread(target=work, daemon=True).start()

    def _catalog_ready(self, result, error):
        if self.closing or self.window is None:
            return False
        if error:
            self.loading_label.set_text(tr("Could not read installed applications. Retry.") + "\n" + error)
            self.retry_catalog.set_visible(True)
            return False
        self.flatpak_ids, self.ai_models, self.catalog_status = result
        self.surface.body.remove(self.loading_label)
        self.surface.body.remove(self.retry_catalog)
        self._build_catalog()
        self.catalog_watch = shared.CatalogWatch(self.window, self._shared_state_changed)
        return False

    def _build_toolbar(self):
        self.surface = Surface(self.card, "InfinityApps", "infinity-setup",
                               self.window.has_css_class("compact"), tr("Close"))
        self.navigation = self.surface.nav

    def _tab(self, section, icon, group=None):
        tab = Gtk.ToggleButton(hexpand=True)
        tab.add_css_class("infinity-tab")
        if group:
            tab.set_group(group)
        content = Gtk.Box(spacing=12, halign=Gtk.Align.START)
        graphite = "infinityapps-" + icon.removesuffix("-symbolic")
        theme = Gtk.IconTheme.get_for_display(self.window.get_display())
        if theme.has_icon(graphite):
            content.append(Gtk.Image(icon_name=graphite, pixel_size=20))
        else:
            content.append(Gtk.Image(icon_name=icon, pixel_size=16))
        content.append(Gtk.Label(label=tr(section)))
        tab.set_child(content)
        self.navigation.append(tab)
        return tab

    def _build_catalog(self):
        backdrop = self.surface.body
        self.return_section = "system"
        self.moved_rows = []
        caption(self.navigation, "Library")
        self.installed_tab = self._tab("Installed", "folder-symbolic")
        self.installed_tab.connect("toggled", self._show_installed)
        self.results_tab = self._tab("Search results", "system-search-symbolic", self.installed_tab)
        self.results_tab.set_visible(False)
        caption(self.navigation, "Browse")
        for section, icon, description in SECTIONS:
            title = {"System": "Essentials", "Systems": "Windows & Android"}.get(section, section)
            tab = self._tab(title, icon, self.installed_tab)
            tab.connect("toggled", self._select_tab, section, description)
            self.tabs[section.lower()] = tab
            self.stack.add_named(self._page(section), section.lower())
        self.results = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                               margin_start=CONTENT_INSET, margin_end=CONTENT_INSET, margin_bottom=12)
        self.results.add_css_class("catalog-results")
        self.result_scroll = Gtk.ScrolledWindow(child=self.results)
        self.result_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.stack.add_named(self.result_scroll, "results")
        if self.tv_switches["steam"].get_active():
            self._steam_tv_toggled(self.tv_switches["steam"], None)
        self.search = Gtk.SearchEntry(placeholder_text=tr("Search all applications"),
                                      hexpand=True, valign=Gtk.Align.CENTER)
        self.search.connect("search-changed", self._filter_catalog)
        self.surface.controls.append(self.search)
        banner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5, vexpand=False,
                         margin_start=CONTENT_INSET, margin_end=CONTENT_INSET, margin_bottom=12)
        banner.add_css_class("crystal-banner")
        banner.add_css_class("apps")
        self.page_title = label("", "crystal-heading")
        self.page_title.set_wrap(True)
        self.page_title.set_vexpand(True)
        self.page_title.set_valign(Gtk.Align.END)
        self.page_description = label("")
        self.page_description.set_wrap(True)
        self.page_description.set_vexpand(True)
        self.page_description.set_valign(Gtk.Align.START)
        banner.append(self.page_title)
        banner.append(self.page_description)
        backdrop.append(banner)
        self.tabs["system"].set_active(True)
        self.stack.set_size_request(-1, 280)
        backdrop.append(self.stack)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        footer.add_css_class("infinity-footer")
        footer.set_margin_start(CONTENT_INSET)
        footer.set_margin_end(CONTENT_INSET)
        footer.set_margin_top(12)
        footer.set_margin_bottom(16)
        self.status = label(tr("Your changes take effect when you click Apply."), "infinity-muted")
        self.status.set_single_line_mode(True)
        self.status.set_width_chars(1)
        self.status.set_max_width_chars(44)
        if Pango:
            self.status.set_ellipsize(Pango.EllipsizeMode.END)
        self.status.set_valign(Gtk.Align.CENTER)
        self.status.set_hexpand(True)
        activity = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5, hexpand=True,
                           valign=Gtk.Align.CENTER)
        line = Gtk.Box(spacing=10)
        line.append(self.status)
        self.percent = label("", "transfer-percent")
        self.percent.set_visible(False)
        line.append(self.percent)
        activity.append(line)
        self.progress = Gtk.ProgressBar(visible=False, pulse_step=0.04)
        self.progress.add_css_class("infinity-install-progress")
        activity.append(self.progress)
        self.transfer_details = label("", "infinity-muted")
        self.transfer_details.add_css_class("transfer-details")
        self.transfer_details.set_ellipsize(Pango.EllipsizeMode.END)
        self.transfer_details.set_width_chars(1)
        self.transfer_details.set_max_width_chars(44)
        self.transfer_details.set_visible(False)
        activity.append(self.transfer_details)
        footer.append(activity)
        self.details_button = Gtk.Button(label=tr("View details"))
        self.details_button.add_css_class("infinity-secondary")
        self.details_button.set_valign(Gtk.Align.CENTER)
        self.details_button.set_visible(False)
        self.details_button.connect("clicked", lambda _button: self._show_error_dialog(self.last_errors))
        self.save_button = Gtk.Button(label=tr("Apply"))
        self.save_button.add_css_class("infinity-save")
        self.save_button.set_valign(Gtk.Align.CENTER)
        self.save_button.connect("clicked", self._save)
        self.stop_button = Gtk.Button(label=tr("Stop after current operation"))
        self.stop_button.add_css_class("infinity-secondary")
        self.stop_button.set_valign(Gtk.Align.CENTER)
        self.stop_button.set_visible(False)
        self.stop_button.connect("clicked", self._request_stop)
        footer.append(self.details_button)
        footer.append(self.stop_button)
        footer.append(self.save_button)
        self.session_notice = label("", "infinity-muted")
        self.session_notice.set_wrap(True)
        self.session_notice.set_margin_start(CONTENT_INSET)
        self.session_notice.set_margin_end(CONTENT_INSET)
        self.session_notice.set_visible(False)
        backdrop.append(self.session_notice)
        backdrop.append(footer)
        for switch in (*self.switches.values(), *self.tv_switches.values()):
            switch.connect("notify::active", self._selection_changed)
        self._selection_changed()
        self.window.present()
        self.ai_selection = (selected_ai(), active_local_model(), self.ai_models)
        self.window.connect("notify::is-active", self._refresh_ai)

    def _refresh_ai(self, *_args):
        if self.closing or self.busy or self.window is None or not self.window.is_active():
            return
        if getattr(self, 'refreshing_ai', False):
            return
        self.refreshing_ai = True
        def work():
            try:
                models = downloaded_local_models()
            except (OSError, ValueError, KeyError, RuntimeError):
                models = None
            GLib.idle_add(self._apply_ai_refresh, models)
        threading.Thread(target=work, daemon=True).start()

    def _apply_ai_refresh(self, models):
        self.refreshing_ai = False
        if self.closing or self.window is None or self.busy:
            return False
        if models is None:
            models = self.ai_models
        selection = (selected_ai(), active_local_model(), models)
        if selection == self.ai_selection:
            return
        self._restore_rows()
        visible = self.stack.get_visible_child_name()
        old = self.stack.get_child_by_name("ai")
        pending = {}
        for app in list(self.switches):
            if app.category == "AI":
                if app.kind != "local-model" or selection[1] == self.ai_selection[1]:
                    selected = self.switches[app].get_active()
                    if selected != self.initial_active[app]:
                        pending[app] = selected
                del self.switches[app], self.initial_active[app], self.notes[app]
                if hasattr(self, "rows"):
                    self.rows.pop(app, None)
        self.ai_models = models
        self.stack.remove(old)
        self.stack.add_named(self._page("AI"), "ai")
        for app, switch in self.switches.items():
            if app.category == "AI":
                switch.connect("notify::active", self._selection_changed)
        for app, selected in pending.items():
            if app in self.switches:
                self.switches[app].set_active(selected)
        self.stack.set_visible_child_name(visible)
        if visible == "results":
            self._filter_catalog()
        self._selection_changed()
        if selection[1] != self.ai_selection[1]:
            self.status.set_text(tr("AI changed in InfinityConfig. Review your selection again."))
        self.ai_selection = selection
        return False

    def _sync_color_scheme(self, *_args):
        dark = self.color_settings.get_string("color-scheme") == "prefer-dark"
        if dark:
            self.window.remove_css_class("light-mode")
        else:
            self.window.add_css_class("light-mode")
        if getattr(self, "active_modal", None) is not None:
            if dark:
                self.active_modal.remove_css_class("light-mode")
            else:
                self.active_modal.add_css_class("light-mode")

    def _select_tab(self, button, section, description):
        if button.get_active():
            self.surface.dismiss_menu()
            self.return_section = section.lower()
            self.search.set_text("")
            self.results_tab.set_visible(False)
            self._restore_rows()
            self.page_title.set_text(button.get_child().get_last_child().get_text())
            self.page_description.set_text(tr(description))
            self.stack.set_visible_child_name(section.lower())

    def _app_icon(self, app):
        icon_name = app.source if app.kind == "flatpak" else app.icon
        for suffix in (".png", ".svg"):
            private_icon = ICON_DIR / f"{icon_name}{suffix}"
            if private_icon.is_file():
                try:
                    return Gtk.Image.new_from_gicon(catalog_icon(private_icon))
                except GLib.Error:
                    continue
        if not Gtk.IconTheme.get_for_display(self.window.get_display()).has_icon(icon_name):
            icon_name = app.icon
        return Gtk.Image.new_from_icon_name(icon_name)

    def _page(self, section):
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_overlay_scrolling(False)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                       margin_start=CONTENT_INSET, margin_end=CONTENT_INSET, margin_bottom=12)
        # Keep the scrollbar inside the same gutter as the header and footer.
        bar = scroller.get_vscrollbar()
        bar.connect("map", lambda widget: body.set_margin_end(
            max(4, CONTENT_INSET - widget.measure(Gtk.Orientation.HORIZONTAL, -1)[1])))
        bar.connect("unmap", lambda _widget: body.set_margin_end(CONTENT_INSET))
        scroller.set_child(body)
        if section == "Office":
            self._add_craft_suite(body)
        previous_group = None
        selected_model = active_local_model() if section == "AI" else None
        droidloom_row = None
        droidloom_right = None
        for app in (item for item in APPS if item.category == section):
            if app.kind == "droidloom-gapps" and droidloom_right is not None:
                supported = available(app)
                already = supported and self.catalog_status.get(app, False)
                switch = Gtk.Switch()
                switch.set_valign(Gtk.Align.CENTER)
                switch.set_active(already)
                self.initial_active[app] = already
                switch.set_sensitive(supported and (not already or removable(app, known_installed=already)))
                status = label("", "infinity-app-status")
                status.set_single_line_mode(True)
                status.set_valign(Gtk.Align.CENTER)
                status.set_visible(False)
                if already:
                    status.set_text(tr("Installed"))
                    status.set_visible(True)
                elif not supported:
                    status.set_text(tr("Only available on x64 computers"))
                    status.set_visible(True)
                gapps_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                gapps_box.set_halign(Gtk.Align.END)
                gapps_box.set_margin_top(6)
                gapps_box.append(status)
                gapps_box.append(label(tr("Add Google Play apps and services"), "infinity-muted"))
                gapps_box.append(switch)
                droidloom_right.append(gapps_box)
                self.rows[app] = droidloom_row
                self.switches[app] = switch
                self.notes[app] = status
                switch.connect("notify::active", self._droidloom_gapps_toggled)
                switch.connect("notify::active", self._app_switch_changed, app)
                continue

            if app.group != previous_group:
                if previous_group:
                    body.append(Gtk.Separator())
                group = label(tr(app.group).upper(), "infinity-section")
                group.set_margin_top(10)
                group.set_margin_bottom(3)
                body.append(group)
                previous_group = app.group

            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
            row.add_css_class("infinity-row")
            self.rows[app] = row
            row.append(app_icon_cell(self._app_icon(app)))
            details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            details.set_hexpand(True)
            details.set_valign(Gtk.Align.START)
            details.append(label(tr(app.name), "infinity-app-name"))
            note = label(tr(app.description), "infinity-muted")
            note.set_wrap(True)
            note.set_max_width_chars(68)
            details.append(note)
            status = label("", "infinity-app-status")
            status.set_single_line_mode(True)
            status.set_width_chars(1)
            status.set_max_width_chars(60)
            if Pango:
                status.set_ellipsize(Pango.EllipsizeMode.END)
            status.set_visible(False)
            details.append(status)
            if app.kind in ("gsconnect", "winboat-rpm") or app.source == "openrazer-meta":
                extra = label("", "infinity-muted")
                extra.set_wrap(True)
                extra.set_visible(False)
                details.append(extra)
                self.notice_rows[app] = extra
            if app.kind == "droidloom":
                droidloom_row = row
                droidloom_right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
                droidloom_right.set_hexpand(True)
                top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
                top_row.append(details)
                droidloom_right.append(top_row)
                row.append(droidloom_right)
                control_host = top_row
            else:
                row.append(details)
                control_host = row
            if app.website:
                title = tr("View source and releases" if app.website.startswith("https://github.com/storytold/")
                           else "Official website")
                link = Gtk.LinkButton(uri=app.website, valign=Gtk.Align.CENTER)
                link.set_child(Gtk.Image(icon_name="insert-link-symbolic"))
                link.set_tooltip_text(title)
                link.update_property([Gtk.AccessibleProperty.LABEL], [title])
                link.add_css_class("infinity-link")
                control_host.append(link)
            if app.kind == "lutris-installer":
                button = Gtk.Button(label=tr("Open installer"))
                button.set_valign(Gtk.Align.CENTER)
                button.set_sensitive(available(app))
                button.connect("clicked", self._open_lutris_installer, app, status)
                self.installer_buttons.append((button, app))
                if not available(app):
                    status.set_text(tr("Only available on x64 computers"))
                    status.set_visible(True)
                row.append(button)
                body.append(row)
                continue
            switch = Gtk.Switch()
            switch.set_valign(Gtk.Align.CENTER)
            supported = available(app)
            already = supported and self.catalog_status.get(app, False)
            initial = already
            if app.kind == "local-model":
                initial = matches_local_model(app, selected_model)
                already = initial or any(matches_local_model(app, name) for name in self.ai_models)
                self.catalog_status[app] = already
                switch.update_property([Gtk.AccessibleProperty.LABEL], [tr(app.name)])
            switch.set_active(initial)
            self.initial_active[app] = initial
            if app.kind == "winboat-rpm":
                self.docker_button = Gtk.Button(label=tr("Set up Docker"), visible=already,
                                               halign=Gtk.Align.START)
                self.docker_button.connect("clicked", self._setup_docker, app)
                self.installer_buttons.append((self.docker_button, app))
                details.append(self.docker_button)
            switch.set_sensitive(supported and (app.kind == "local-model" or
                                                not already or removable(app, known_installed=already)))
            if app.kind == "local-model":
                status.set_text(tr("Active local model") if initial else
                                tr("Downloaded; inactive") if already else tr("Not downloaded"))
                status.set_visible(True)
            elif already:
                status.set_text(tr("Installed"))
                status.set_visible(True)
            elif not supported:
                status.set_text(tr("Only available on x64 computers"))
                status.set_visible(True)
            self.switches[app] = switch
            self.notes[app] = status
            if app.source == "com.valvesoftware.Steam":
                switch.connect("notify::active", self._steam_toggled)
            elif app.kind == "droidloom":
                switch.connect("notify::active", self._droidloom_toggled)
            elif app.kind == "droidloom-gapps":
                switch.connect("notify::active", self._droidloom_gapps_toggled)
            if app.kind == "local-model":
                switch.connect("notify::active", self._local_model_toggled, app)
            else:
                switch.connect("notify::active", self._app_switch_changed, app)
            control_host.append(switch)
            body.append(row)
        if section == "Office":
            for app, switch in self.switches.items():
                if app.source in CRAFT_SUITE:
                    switch.connect("notify::active", self._sync_craft_suite)
            self._sync_craft_suite()
        if section == "TV Mode":
            for mode, (name, icon_name, description) in TV_MODES.items():
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
                row.add_css_class("infinity-row")
                icon = Gtk.Image.new_from_icon_name(icon_name)
                row.append(app_icon_cell(icon))
                details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
                details.set_hexpand(True)
                details.set_valign(Gtk.Align.START)
                details.append(label(tr(name), "infinity-app-name"))
                note = label(tr(description), "infinity-muted")
                note.set_wrap(True)
                note.set_max_width_chars(68)
                details.append(note)
                extra = label(tr(shared.TV_BOOT), "infinity-muted")
                extra.set_wrap(True)
                extra.set_visible(tv_enabled(mode))
                details.append(extra)
                self.notice_rows[mode] = extra
                status = label(tr("Enabled") if tv_enabled(mode) else "", "infinity-app-status")
                status.set_single_line_mode(True)
                status.set_width_chars(1)
                status.set_max_width_chars(60)
                if Pango:
                    status.set_ellipsize(Pango.EllipsizeMode.END)
                details.append(status)
                row.append(details)
                switch = Gtk.Switch()
                switch.set_valign(Gtk.Align.CENTER)
                active = tv_enabled(mode)
                switch.set_active(active)
                self.tv_initial[mode] = active
                self.tv_rows[mode] = row
                self.tv_switches[mode] = switch
                self.tv_notes[mode] = status
                if mode == "steam":
                    switch.connect("notify::active", self._steam_tv_toggled)
                row.append(switch)
                body.append(row)
        return scroller

    def _shared_state_changed(self, states, modes, notices):
        if self.busy or self.closing:
            return
        self.syncing_shared = True
        try:
            for app, active in states.items():
                if app not in self.switches or self.initial_active[app] == active:
                    continue
                switch = self.switches[app]
                self._installed(app, active)
                switch.set_active(active)
                self._app_switch_changed(switch, None, app)
                switch.set_sensitive(available(app) and (not active or removable(app, known_installed=True)))
            for mode, active in modes.items():
                if self.tv_initial.get(mode) != active:
                    self._tv_applied(mode, active)
                    self.tv_switches[mode].set_active(active)
        finally:
            self.syncing_shared = False
        messages = dict(notices)
        messages.update({mode: shared.TV_BOOT for mode, active in modes.items() if active})
        for item, row in self.notice_rows.items():
            message = messages.get(item)
            row.set_text(tr(message) if message else "")
            row.set_visible(bool(message))
        recent = list(dict.fromkeys(tr(message) for item, message in messages.items()
                                    if item in self.last_changed))
        self.session_notice.set_text("\n".join(recent))
        self.session_notice.set_visible(bool(recent))
        if self.installed_tab.get_active():
            self._filter_catalog()
        self._selection_changed()

    def _app_switch_changed(self, switch, _property, app):
        note = self.notes.get(app)
        if note is None or app not in self.initial_active:
            return
        note.remove_css_class("pending-install")
        note.remove_css_class("pending-remove")
        active = switch.get_active()
        initial = self.initial_active[app]
        if app.kind == "winboat-rpm":
            self.docker_button.set_visible(active and initial)
        if active != initial:
            if active:
                note.set_text(tr("Will install"))
                note.add_css_class("pending-install")
            else:
                note.set_text(tr("Will remove"))
                note.add_css_class("pending-remove")
            note.set_visible(True)
        elif initial:
            note.set_text(tr("Installed"))
            note.set_visible(True)
        else:
            note.set_text("")
            note.set_visible(False)

    def _steam_toggled(self, switch, _property):
        if getattr(self, "syncing_shared", False):
            return
        if not switch.get_active() and "steam" in self.tv_switches:
            self.tv_switches["steam"].set_active(False)

    def _steam_tv_toggled(self, switch, _property):
        if getattr(self, "syncing_shared", False):
            return
        if switch.get_active():
            for app, steam_switch in self.switches.items():
                if app.source == "com.valvesoftware.Steam":
                    steam_switch.set_active(True)
                    break

    def _droidloom_toggled(self, switch, _property):
        if getattr(self, "syncing_shared", False):
            return
        if not switch.get_active():
            for app, gapps_switch in self.switches.items():
                if app.kind == "droidloom-gapps" and gapps_switch.get_sensitive():
                    gapps_switch.set_active(False)
                    break

    def _droidloom_gapps_toggled(self, switch, _property):
        if getattr(self, "syncing_shared", False):
            return
        if switch.get_active():
            for app, droidloom_switch in self.switches.items():
                if app.kind == "droidloom" and droidloom_switch.get_sensitive():
                    droidloom_switch.set_active(True)
                    break

    def _local_model_toggled(self, switch, _property, app):
        active = switch.get_active()
        if active:
            for other, widget in self.switches.items():
                if other.kind == "local-model" and other != app and widget.get_active():
                    widget.set_active(False)
        note = self.notes[app]
        downloaded = self.catalog_status[app]
        pending = active != self.initial_active[app]
        note.remove_css_class("pending-install")
        if pending:
            note.add_css_class("pending-install")
            if active:
                message = "Will activate" if downloaded else "Will download and activate"
            else:
                message = "Will deactivate · Files stay on this device"
        else:
            message = "Active local model" if active else "Downloaded; inactive" if downloaded else "Not downloaded"
        note.set_text(tr(message))

    def _open_lutris_installer(self, button, app, note):
        if self.close_when_idle:
            return
        self.opening_installers += 1
        self.save_button.set_sensitive(False)
        button.set_sensitive(False)
        note.set_text(tr("Opening installer in Lutris…"))
        note.set_visible(True)

        def open_installer():
            try:
                open_lutris_installer(app)
            except Exception as exc:
                message = f"{tr('Could not open installer:')} {exc}"
            else:
                message = tr("Finish installation in Lutris.")
            GLib.idle_add(self._installer_opened, button, note, message)

        threading.Thread(target=open_installer, daemon=True).start()

    def _installer_opened(self, button, note, message):
        note.set_text(message)
        button.set_sensitive(True)
        self.opening_installers -= 1
        if not self.opening_installers and not self.busy:
            if self.close_when_idle:
                self._begin_close()
            else:
                self._update_apply_button(retry=bool(self.last_errors))
        return False

    def _add_craft_suite(self, body):
        self.syncing_suite = False
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        row.add_css_class("infinity-row")
        self.suite_row = row
        row.append(app_icon_cell(Gtk.Image.new_from_icon_name("x-office-document-symbolic")))
        details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, hexpand=True)
        details.append(label("CraftSuite", "infinity-app-name"))
        description = label(tr("Install the complete CraftSuite office suite."), "infinity-muted")
        description.set_wrap(True)
        description.set_max_width_chars(68)
        details.append(description)
        row.append(details)
        self.suite_switch = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.suite_switch.connect("notify::active", self._craft_suite_toggled)
        row.append(self.suite_switch)
        body.append(row)

    def _craft_suite_toggled(self, switch, *_args):
        if self.syncing_suite:
            return
        self.syncing_suite = True
        for app, member in self.switches.items():
            if app.source in CRAFT_SUITE and member.get_sensitive():
                member.set_active(switch.get_active())
        self.syncing_suite = False
        self._sync_craft_suite()

    def _sync_craft_suite(self, *_args):
        if self.syncing_suite:
            return
        self.syncing_suite = True
        members = [switch for app, switch in self.switches.items() if app.source in CRAFT_SUITE]
        self.suite_switch.set_active(len(members) == len(CRAFT_SUITE) and all(s.get_active() for s in members))
        self.syncing_suite = False

    def _restore_rows(self):
        # Return the original widgets in reverse removal order so each saved
        # predecessor is back in place, including the shared Android row.
        while self.moved_rows:
            row, parent, previous = self.moved_rows.pop()
            self.results.remove(row)
            parent.insert_child_after(row, previous)
        while child := self.results.get_first_child():
            self.results.remove(child)

    def _show_installed(self, button):
        if button.get_active():
            self.surface.dismiss_menu()
            self.search.set_text("")
            self.return_section = "installed"
            self._filter_catalog()

    def _filter_catalog(self, *_args):
        query = self.search.get_text().casefold().strip()
        self._restore_rows()
        self.results_tab.set_visible(bool(query))
        if query:
            self.results_tab.set_active(True)
        elif self.return_section == "installed":
            if not self.installed_tab.get_active():
                self.installed_tab.set_active(True)
                return
        else:
            self.tabs[self.return_section].set_active(True)
            return

        # Dicts deduplicate composite rows without changing catalog order.
        groups = {name: {} for name, _, _ in SECTIONS}
        if query and query in " ".join(("CraftSuite", tr("Install the complete CraftSuite office suite."),
                                        tr("Office"))).casefold():
            groups["Office"][self.suite_row] = None
        for app, row in self.rows.items():
            if query:
                terms = (app.name, tr(app.name), app.description, tr(app.description), app.category, tr(app.category))
                match = query in " ".join(terms).casefold()
            else:
                source = self.catalog_status if app.kind == "local-model" else self.initial_active
                match = source.get(app, False)
            if match:
                groups[app.category][row] = None
        for mode, row in self.tv_rows.items():
            name, _, description = TV_MODES[mode]
            terms = " ".join((name, tr(name), description, tr(description), "TV Mode", tr("TV Mode")))
            match = query in terms.casefold() if query else self.tv_initial[mode]
            if match:
                groups["TV Mode"][row] = None

        count = 0
        for category, rows in groups.items():
            if not rows:
                continue
            heading = label(self.tabs[category.lower()].get_child().get_last_child().get_text(), "infinity-app-name")
            heading.set_margin_top(6)
            self.results.append(heading)
            for row in rows:
                parent = row.get_parent()
                self.moved_rows.append((row, parent, row.get_prev_sibling()))
                parent.remove(row)
                self.results.append(row)
                count += 1
        self.page_title.set_text(tr("Search results" if query else "Installed"))
        self.page_description.set_text(tr("Matching applications: {count}").format(count=count)
                                       if count else tr("No applications found"))
        self.stack.set_visible_child_name("results")
        self.result_scroll.get_vadjustment().set_value(0)

    def _update_apply_button(self, retry=False):
        changes, modes = self._changes()
        count = len(changes) + len(modes)
        label = "Retry pending changes" if retry else "Review changes"
        self.save_button.set_label(tr(label if count else "Apply"))
        self.save_button.set_sensitive(count > 0 and not self.busy and not self.opening_installers)
        return count

    def _selection_changed(self, *_args):
        if self.busy or not hasattr(self, "save_button"):
            return
        count = self._update_apply_button()
        self.status.set_text(tr("Changes: {count}").format(count=count) if count
                             else tr("Your changes take effect when you click Apply."))

    def _request_stop(self, _button):
        self.stop_requested = True
        self.stop_button.set_sensitive(False)

    def _changes(self):
        changes = [(app, switch.get_active()) for app, switch in self.switches.items()
                   if switch.get_sensitive() and
                   switch.get_active() != self.initial_active[app]]
        tv_changes = [(mode, switch.get_active()) for mode, switch in self.tv_switches.items()
                      if switch.get_active() != self.tv_initial[mode]]
        return changes, tv_changes

    def _setup_docker(self, _button, app):
        if self.busy or self.opening_installers or not self.initial_active[app]:
            return
        dialog = Gtk.AlertDialog(message=tr("Set up Docker for WinBoat?"), detail=tr(shared.WINBOAT_DOCKER),
                                 buttons=[tr("Back"), tr("Set up Docker")], cancel_button=0, default_button=0)

        def respond(alert, result):
            try:
                if alert.choose_finish(result) == 1 and not self.busy and self.initial_active[app]:
                    self._start_install([(app, True)], [])
            except GLib.Error:
                return

        dialog.choose(self.window, None, respond)

    def _save(self, _button):
        if self.busy or self.opening_installers:
            return
        changes, tv_changes = self._changes()
        if not changes and not tv_changes:
            return
        if (any(app.kind == "winboat-rpm" and active for app, active in changes) and
                any(app.source == "docker-ce" and not active for app, active in changes)):
            self.status.set_text(tr("Keep Docker CE selected to install WinBoat."))
            return
        changes.sort(key=lambda change: 0 if change[0].kind == "local-model" and not change[1] else 1)
        dialog = self._review_dialog(changes, tv_changes)

        def respond(window, response):
            window.destroy()
            if response == Gtk.ResponseType.ACCEPT:
                if any(active and item.kind == "droidloom" for item, active in changes):
                    if shared.offer_android_driver(self.window):
                        return
                self._start_install(changes, tv_changes)

        dialog.connect("response", respond)
        dialog.present()

    def _review_dialog(self, changes, tv_changes):
        dialog = _ModalOverlay(self, title=tr("Review changes"), default_width=550)
        content = dialog.get_content_area()
        content.set_spacing(14)
        content.set_margin_start(18)
        content.set_margin_end(18)
        content.set_margin_top(18)
        content.set_margin_bottom(12)

        header = Gtk.Box(spacing=12)
        header_icon = Gtk.Image.new_from_icon_name("view-list-symbolic")
        header_icon.set_pixel_size(22)
        header_icon.add_css_class("review-header-icon")
        header.append(header_icon)
        header.append(label(tr("Review changes"), "review-title"))
        content.append(header)

        installs, removals, enables, disables = [], [], [], []
        activate, deactivate = [], []
        for app, enabled in changes:
            group = installs if enabled else removals
            if app.kind == "local-model" and (not enabled or self.catalog_status.get(app)):
                group = activate if enabled else deactivate
            group.append((tr(app.name), self._app_icon(app)))
        for mode, enabled in tv_changes:
            name, icon, _description = TV_MODES[mode]
            (enables if enabled else disables).append((tr(name), Gtk.Image.new_from_icon_name(icon)))

        summary = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        for title, icon, items, removal in (
                ("To install", "list-add-symbolic", installs, False),
                ("To remove", "list-remove-symbolic", removals, True),
                ("Activate model", "emblem-ok-symbolic", activate, False),
                ("Deactivate model · Keep files", "media-playback-pause-symbolic", deactivate, False),
                ("Enable TV modes", "video-display-symbolic", enables, False),
                ("Disable TV modes", "video-display-symbolic", disables, True)):
            if items:
                summary.append(self._review_group(title, icon, items, removal))
        scroll = Gtk.ScrolledWindow(propagate_natural_height=True, max_content_height=330)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        if any(enabled and app.kind == "winboat-rpm" for app, enabled in changes):
            hint = label(tr(shared.WINBOAT_DOCKER), "review-note")
            hint.set_wrap(True)
            hint.set_width_chars(1)
            summary.prepend(hint)
        scroll.set_child(summary)
        content.append(scroll)

        if any(enabled and (app.source == "com.valvesoftware.Steam" or app.kind == "discord-rpm")
               for app, enabled in changes):
            notice = Gtk.Box(spacing=8)
            notice.add_css_class("review-note")
            notice.append(Gtk.Image.new_from_icon_name("dialog-information-symbolic"))
            message = label(tr("Flatpak data is kept. Games and profiles are not migrated automatically."))
            message.set_wrap(True)
            message.set_width_chars(1)
            message.set_max_width_chars(62)
            notice.append(message)
            content.append(notice)

        if any(enabled and app.kind == "gsconnect" for app, enabled in changes):
            hint = label(tr("If the phone icon does not appear in the top bar, sign out and back in."),
                         "infinity-muted")
            hint.set_wrap(True)
            content.append(hint)

        cancel = dialog.add_button(tr("Back"), Gtk.ResponseType.CANCEL)
        action = dialog.add_button(tr("Install" if installs and not removals and not tv_changes
                                      else "Apply changes"), Gtk.ResponseType.ACCEPT)
        action.add_css_class("review-confirm")
        dialog.set_focus(cancel)
        return dialog

    @staticmethod
    def _review_group(title, icon_name, items, removal):
        group = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        group.add_css_class("review-group")
        if removal:
            group.add_css_class("review-removal")
        heading = Gtk.Box(spacing=8, margin_start=12, margin_end=12, margin_top=8, margin_bottom=8)
        icon = Gtk.Image.new_from_icon_name(icon_name)
        icon.add_css_class("review-group-icon")
        heading.append(icon)
        heading.append(label(tr(title), "review-group-title"))
        count = Gtk.Label(label=str(len(items)), halign=Gtk.Align.END, hexpand=True)
        count.add_css_class("review-count")
        heading.append(count)
        group.append(heading)
        for name, image in items:
            row = Gtk.Box(spacing=10)
            row.add_css_class("review-row")
            image.set_pixel_size(22)
            row.append(image)
            name_label = label(name)
            name_label.set_wrap(True)
            row.append(name_label)
            group.append(row)
        return group

    def _error_dialog(self, errors):
        dialog = _ModalOverlay(self, title=tr("Could not apply changes"), default_width=560)
        content = dialog.get_content_area()
        content.set_spacing(12)
        content.set_margin_start(18)
        content.set_margin_end(18)
        content.set_margin_top(18)
        content.set_margin_bottom(12)

        header = Gtk.Box(spacing=12)
        header_icon = Gtk.Image.new_from_icon_name("dialog-error-symbolic")
        header_icon.set_pixel_size(22)
        header_icon.add_css_class("error-header-icon")
        header.append(header_icon)
        header.append(label(tr("Could not apply changes"), "review-title"))
        content.append(header)

        subtitle = label(tr("Failed selections remain queued so you can retry or uncheck them."),
                         "infinity-muted")
        subtitle.set_wrap(True)
        subtitle.set_width_chars(1)
        subtitle.set_max_width_chars(64)
        content.append(subtitle)

        details_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        details_box.add_css_class("review-group")
        details_label = label("\n\n".join(errors), "error-log")
        details_label.set_wrap(True)
        if Pango:
            details_label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        details_label.set_width_chars(1)
        details_label.set_max_width_chars(64)
        details_label.set_selectable(True)
        details_box.append(details_label)

        scroll = Gtk.ScrolledWindow(propagate_natural_height=True,
                                    min_content_height=72, max_content_height=260)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_child(details_box)
        content.append(scroll)

        close = dialog.add_button(tr("Close"), Gtk.ResponseType.CLOSE)
        close.add_css_class("review-confirm")
        dialog.set_focus(close)
        return dialog

    def _show_error_dialog(self, errors):
        if not errors or self.window is None or self.closing:
            return
        if self.error_dialog is not None:
            self.error_dialog.destroy()
            self.error_dialog = None
        dialog = self._error_dialog(errors)
        self.error_dialog = dialog

        def respond(window, _response):
            if self.error_dialog is window:
                self.error_dialog = None
            window.destroy()

        dialog.connect("response", respond)
        dialog.present()

    def _start_install(self, changes, tv_changes):
        self.last_errors = []
        self.last_changed = {item for item, active in [*changes, *tv_changes] if active}
        self.session_notice.set_visible(False)
        if hasattr(self, "details_button"):
            self.details_button.set_visible(False)
        self.search.set_sensitive(False)
        self.stop_requested = False
        self.stop_button.set_visible(True)
        self.stop_button.set_sensitive(True)
        self.busy = True
        self.suite_switch.set_sensitive(False)
        self.save_button.set_sensitive(False)
        self.save_button.set_visible(False)
        self.progress_known = False
        self.progress.set_fraction(0)
        self.progress.set_visible(True)
        self.progress_source = GLib.timeout_add(80, self._pulse_progress)
        for switch in self.switches.values():
            switch.set_sensitive(False)
        for switch in self.tv_switches.values():
            switch.set_sensitive(False)
        for button, _app in self.installer_buttons:
            button.set_sensitive(False)
        threading.Thread(target=self._install, args=(changes, tv_changes), daemon=True).start()

    def _pulse_progress(self):
        if not self.progress_known:
            self.progress.pulse()
        return True

    def _install(self, changes, tv_changes):
        def report(line):
            GLib.idle_add(self._set_operation_status, self.operation_label, line, 0, 0, self.operation_model)

        last_update = 0

        def download(received, total):
            nonlocal last_update
            now = GLib.get_monotonic_time()
            if received < total and now - last_update < 100_000:
                return
            last_update = now
            GLib.idle_add(self._set_operation_status, self.operation_label, "", received, total,
                          self.operation_model)

        try:
            with progress_reporting(report, download), privileged_transaction():
                errors, steam_tv_installed = self._install_work(changes, tv_changes)
        except Exception as error:
            errors, steam_tv_installed = [str(error)], False
        GLib.idle_add(self._finished, errors, steam_tv_installed)

    def _set_operation_status(self, message, detail="", received=0, total=0, model=None):
        if self.close_when_idle:
            return False
        self.status.set_text(" — ".join(line.strip() for line in message.splitlines() if line.strip()))
        if not hasattr(self, "percent"):
            return False
        fraction = None
        if total > 0:
            received = max(0, min(received, total))
            fraction = received / total
            percent = received * 100 // total
            detail = tr("Downloading · {done} of {total} · {left} left").format(
                done=GLib.format_size(received), total=GLib.format_size(total),
                left=GLib.format_size(total - received))
        else:
            match = re.search(r"(?<![.,\d])(100|[0-9]{1,2}(?:[.,][0-9]+)?)\s*%", detail)
            if match:
                value = float(match[1].replace(",", "."))
                fraction, percent = value / 100, int(value)
                detail = (detail[:match.start()] + detail[match.end():]).strip()
        self.progress_known = fraction is not None
        if self.progress_known:
            self.progress.set_fraction(fraction)
            self.percent.set_text(f"{percent}%")
        self.percent.set_visible(self.progress_known)
        self.transfer_details.set_text(detail)
        self.transfer_details.set_tooltip_text(detail or None)
        self.transfer_details.set_visible(bool(detail))
        if model is not None:
            self.notes[model].set_text(
                tr("Downloading…") if total else tr("Setting up model…"))
        return False

    def _install_work(self, changes, tv_changes):
        errors = []
        early_tv = [(mode, enabled) for mode, enabled in tv_changes
                    if mode == "steam" and not enabled]
        later_tv = [(mode, enabled) for mode, enabled in tv_changes
                    if (mode, enabled) not in early_tv]
        replacing_model = any(app.kind == "local-model" and enabled for app, enabled in changes)
        old_models = [app for app, enabled in changes if app.kind == "local-model" and not enabled]
        # The model installer restores the previous marker if its readiness check fails.
        app_changes = [(app, enabled) for app, enabled in changes
                       if not (replacing_model and app.kind == "local-model" and not enabled)]
        app_changes.sort(key=lambda pair: (
            0 if pair[0].kind == "local-model" and not pair[1] else
            2 if pair[0].kind == "droidloom-gapps" and pair[1] else 1
        ))
        operations = ([("tv", mode, enabled) for mode, enabled in early_tv] +
                      [("app", app, enabled) for app, enabled in app_changes] +
                      [("tv", mode, enabled) for mode, enabled in later_tv])
        total = len(operations)
        steam_tv_selected = ("steam", True) in tv_changes
        steam_tv_installed = False
        steam_tv_disable_failed = False
        dock_ids = []
        steam_install_failed = False
        droidloom_install_failed = False
        for index, (kind, item, enabled) in enumerate(operations, 1):
            if getattr(self, "stop_requested", False):
                errors.append(tr("Queue stopped. Remaining changes can be retried."))
                break
            name = (item.name if kind == "app" else
                    "EmulationStation (ES-DE)" if item == "esde" else "Steam Big Picture")
            self.operation_label = tr("Applying {index}/{total}: {name}…").format(
                index=index, total=total, name=name)
            self.operation_model = item if kind == "app" and item.kind == "local-model" and enabled else None
            GLib.idle_add(self._set_operation_status, self.operation_label, "", 0, 0, self.operation_model)
            if kind == "app" and item.source == "com.valvesoftware.Steam" and \
                    not enabled and steam_tv_disable_failed:
                errors.append(f"{name}: {tr('Could not disable Steam TV Mode; Steam was left installed.')}")
                continue
            if kind == "tv" and item == "steam" and enabled and steam_install_failed:
                continue
            if kind == "app" and item.kind == "droidloom-gapps" and enabled and droidloom_install_failed:
                errors.append(f"{name}: {tr('Droidloom installation did not complete.')}")
                continue
            try:
                if kind == "tv":
                    set_tv_enabled(item, enabled)
                elif enabled:
                    if steam_tv_selected and item.source == "com.valvesoftware.Steam":
                        install(item, defer_system_dependencies=True)
                    else:
                        install(item)
                    if item.kind == "droidloom-gapps" or (item.kind == "winboat-rpm" and not self.initial_active[item]):
                        dock_ids.append(shared.dock_launcher(item))
                        shared.pin_launchers(dock_ids)
                elif item.kind == "local-model":
                    deactivate_local_model()
                else:
                    uninstall(item)
            except Exception as exc:
                errors.append(f"{name}: {tr(str(exc))}")
                if kind == "tv" and item == "steam" and not enabled:
                    steam_tv_disable_failed = True
                if kind == "app" and item.source == "com.valvesoftware.Steam" and enabled:
                    steam_install_failed = True
                if kind == "app" and item.kind == "droidloom" and enabled:
                    droidloom_install_failed = True
            else:
                if kind == "app" and item.kind == "gsconnect":
                    self.pending_phone_open = enabled
                if kind == "app" and item.kind == "local-model" and enabled:
                    for old in old_models:
                        GLib.idle_add(self._installed, old, False)
                GLib.idle_add(self._tv_applied if kind == "tv" else self._installed,
                              item, enabled)
                if kind == "tv" and item == "steam" and enabled:
                    steam_tv_installed = True
        return errors, steam_tv_installed

    def _tv_applied(self, mode, enabled):
        self.tv_notes[mode].set_text(tr("Enabled") if enabled else "")
        self.tv_initial[mode] = enabled
        return False

    def _installed(self, app, enabled):
        status = self.notes[app]
        status.remove_css_class("pending-install")
        status.remove_css_class("pending-remove")
        status.set_text(tr("Active local model") if enabled and app.kind == "local-model"
                        else tr("Downloaded; inactive") if app.kind == "local-model"
                        else tr("Installed") if enabled else "")
        status.set_visible(enabled or app.kind == "local-model")
        self.initial_active[app] = enabled
        if app.kind == "winboat-rpm":
            self.docker_button.set_visible(enabled)
        if hasattr(self, "catalog_status") and (app.kind != "local-model" or enabled):
            # Deactivation keeps the downloaded model on disk.
            self.catalog_status[app] = enabled
        if enabled and app.kind == "local-model" and hasattr(self, "ai_models"):
            self.ai_models = tuple(dict.fromkeys((*self.ai_models, app.source)))
        if app.kind == "local-model" and hasattr(self, "ai_selection"):
            # _installed updated these rows in place. Keep the current scroll
            # position instead of rebuilding the AI page after a download.
            self.ai_selection = (selected_ai(), active_local_model(), self.ai_models)
        return False

    def _finished(self, errors, steam_tv_installed=False):
        self.busy = False
        shared.notify_changed()
        if self.progress_source:
            GLib.source_remove(self.progress_source)
            self.progress_source = 0
        if self.close_when_idle and not self.opening_installers:
            self._begin_close()
            return False
        if hasattr(self, "stop_button"):
            self.stop_button.set_visible(False)
            self.search.set_sensitive(True)
        self.progress.set_visible(False)
        self.save_button.set_visible(True)
        if hasattr(self, "percent"):
            self.percent.set_visible(False)
            self.transfer_details.set_visible(False)
        self.suite_switch.set_sensitive(True)
        for app, switch in self.switches.items():
            if app.kind == "local-model" and switch.get_active() != self.initial_active[app]:
                self._local_model_toggled(switch, None, app)
            switch.set_sensitive(available(app) and
                                 (app.kind == "local-model" or not self.initial_active[app] or removable(app, known_installed=True)))
        for switch in self.tv_switches.values():
            switch.set_sensitive(True)
        for button, app in self.installer_buttons:
            button.set_sensitive(available(app))
        self._update_apply_button(retry=bool(errors))
        if hasattr(self, "installed_tab") and self.installed_tab.get_active():
            self._filter_catalog()
        self.last_errors = list(errors)
        if hasattr(self, "details_button"):
            self.details_button.set_visible(bool(errors))
        if errors:
            summaries = []
            for entry in errors:
                lines = [line.strip() for line in str(entry).splitlines() if line.strip()]
                if not lines:
                    continue
                prefix, sep, first_rest = lines[0].partition(":")
                tail = first_rest.strip() if len(lines) == 1 and sep else lines[-1]
                if sep and not tail.casefold().startswith(prefix.strip().casefold()):
                    summaries.append(f"{prefix.strip()}: {tail}")
                else:
                    summaries.append(tail)
            summary_text = "; ".join(summaries) if summaries else str(errors[0]).strip()
            self.status.set_text(f"{tr('Could not apply changes:')} {summary_text}")
            if getattr(self, "window", None) is not None and hasattr(self, "_show_error_dialog"):
                self._show_error_dialog(self.last_errors)
        else:
            self._complete(steam_tv_installed)
            if getattr(self, "pending_phone_open", False):
                self.pending_phone_open = False
                try:
                    shared.phone_settings(self.window.get_display())
                except (GLib.Error, RuntimeError) as error:
                    self.status.set_text(tr(str(error)))
        return False

    def _complete(self, steam_tv_installed=False):
        self.last_errors = []
        if hasattr(self, "details_button"):
            self.details_button.set_visible(False)
        message = tr("Installation complete.")
        if steam_tv_installed:
            message += " " + tr("TV Mode is installed. Open Steam from the desktop to finish its first update.")
        self.status.set_text(message)

    def _animate(self, opening):
        if self.animation_tick:
            self.window.remove_tick_callback(self.animation_tick)
            self.animation_tick = 0
        if not Gtk.Settings.get_default().get_property("gtk-enable-animations"):
            self.shade.set_opacity(1 if opening else 0)
            self.card.set_opacity(1 if opening else 0)
            if not opening:
                self._finish_close()
            return

        started = None
        shade_start = self.shade.get_opacity()
        card_start = self.card.get_opacity()

        def frame(_widget, clock):
            nonlocal started
            now = clock.get_frame_time()
            if started is None:
                started = now
            elapsed = (now - started) / 1_000_000
            if opening:
                shade_progress = min(elapsed / 0.25, 1)
                card_progress = min(max((elapsed - 0.25) / 0.32, 0), 1)
                self.shade.set_opacity(1 - (1 - shade_progress) ** 3)
                self.card.set_opacity(1 - (1 - card_progress) ** 3)
                complete = card_progress == 1
            else:
                progress = min(elapsed / 0.14, 1)
                self.shade.set_opacity(shade_start * (1 - progress) ** 3)
                self.card.set_opacity(card_start * (1 - progress) ** 3)
                complete = progress == 1
            if not complete:
                return True
            self.animation_tick = 0
            if not opening:
                self._finish_close()
            return False

        self.animation_tick = self.window.add_tick_callback(frame)

    def _begin_close(self):
        if self.closing:
            return
        self.closing = True
        self._animate(opening=False)
        if self.window is not None:
            self.close_timeout = GLib.timeout_add(300, self._close_without_frame)

    def _close_without_frame(self):
        self.close_timeout = 0
        self._finish_close()
        return False

    def _finish_close(self):
        if self.close_timeout:
            GLib.source_remove(self.close_timeout)
            self.close_timeout = 0
        self.animation_tick = 0
        self.window.destroy()
        self.window = None

    def _close_requested(self, _window):
        if getattr(self, "active_modal", None) is not None:
            self.active_modal.destroy()
        if self.busy or self.opening_installers:
            self.close_when_idle = True
            if self.busy:
                self._request_stop(None)
            self.status.set_text(tr("Closing after the current operation…"))
        else:
            self._begin_close()
        return True


if __name__ == "__main__":
    if "--first-run" in sys.argv:
        os.execv("/usr/bin/infinity-welcome", ["infinity-welcome", *sys.argv[1:]])
    raise SystemExit(InfinityApps().run([sys.argv[0]]))
