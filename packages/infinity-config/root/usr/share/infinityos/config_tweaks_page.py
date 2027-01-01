"""Optional tweaks run off the GTK thread with explicit completion feedback."""

import platform
import threading
from gi.repository import GLib, Gtk
import config_tweaks as backend
from launcher_i18n import tr
from config_design_widgets import copy, icon, section


class TweaksControls:
    ACTION_LABELS = {"displaylink": "Install", "mirrors": "Optimize", "boot": "Scan and add", "nvidia-reset": "Remove"}

    def __init__(self, owner, page):
        self.owner = owner
        self.busy = True
        self.enabled = {}
        self.buttons = {}
        page.add_css_class('config-tools')
        self.states = {}
        page.append(section(tr("Hardware")))
        for action, symbol, title, description in (
            ("displaylink", "video-joined-displays-symbolic", "DisplayLink driver", "Use DisplayLink USB docks and monitors. Secure Boot may require enrolling a signing key."),
            ("nvidia", "weather-clear-night-symbolic", "NVIDIA sleep fix for Lenovo LOQ", "Try this if your LOQ 15ARP9 freezes or shows a black screen after waking on battery or AC power. May increase battery use. Restart after changing this setting."),
            ("nvidia-reset", "edit-undo-symbolic", "Previous NVIDIA sleep setting", "Remove the older S0ix setting added by Infinity Config. This is optional and requires a restart."),
            ("cec", "video-display-symbolic", "HDMI-CEC synchronization", "Put a compatible TV to sleep and wake it with the computer. Requires HDMI-CEC hardware or a USB adapter."),
            ("surround", "audio-headphones-symbolic", "Virtual headphone surround", "Create a virtual 7.1 output for stereo headphones. Applies after signing out. Do not combine with EasyEffects or JamesDSP."),
            ("boot", "drive-harddisk-symbolic", "Missing boot entries", "Find Windows and other EFI loaders on internal drives and add them to the InfinityOS boot menu. Leaves other systems and the firmware boot order unchanged."),
            ("mirrors", "network-server-symbolic", "Optimize mirrors", "Check connections to RPM mirrors and prefer faster ones when downloading updates."),
        ):
            if action == "boot":
                if platform.machine() != "x86_64":
                    continue
                page.append(section(tr("Boot menu")))
            if action == "mirrors":
                page.append(section(tr("Performance")))
            row = Gtk.Box(spacing=14)
            row.add_css_class("infinity-row")
            if action in ("nvidia", "nvidia-reset"):
                row.set_visible(False)
            row.append(icon(symbol))
            details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
            heading = Gtk.Box(spacing=8)
            heading.append(copy(tr(title), "infinity-setting-name"))
            if action not in self.ACTION_LABELS:
                state = copy("", "config-badge")
                state.set_visible(False)
                heading.append(state)
                self.states[action] = state
            details.append(heading)
            details.append(copy(tr(description)))
            row.append(details)
            button = Gtk.Button(label=tr(self.ACTION_LABELS.get(action, "Enable")), valign=Gtk.Align.CENTER)
            button.set_size_request(98, -1)
            button.set_sensitive(False)
            button.connect("clicked", self._clicked, action)
            row.append(button)
            self.buttons[action] = button
            page.append(row)
        threading.Thread(target=self._refresh, daemon=True).start()

    def _refresh(self):
        try:
            state = backend.status()
            message = None
        except Exception as error:
            state, message = {}, str(error)
        GLib.idle_add(self._finished, state, message)

    def _finished(self, state, message):
        self.enabled = state
        self.busy = False
        for action, button in self.buttons.items():
            if action in ("nvidia", "nvidia-reset"):
                button.get_parent().set_visible(action in state)
            if action in self.states:
                self.states[action].set_visible(action in state)
                self.states[action].set_text(tr("On" if state.get(action) else "Off"))
            button.set_sensitive(True)
            button.set_label(tr(self.ACTION_LABELS.get(action, "Disable" if state.get(action) else "Enable")))
        if message:
            self.owner.status.set_text(tr(message))
        return False

    def _clicked(self, _button, action):
        if self.busy:
            return
        self.busy = True
        for button in self.buttons.values():
            button.set_sensitive(False)
        message = "Checking RPM mirrors…" if action == "mirrors" else "Applying tweak. Please wait…"
        if action == "nvidia":
            message = "Updating the boot menu…"
        if action == "nvidia-reset":
            message = "Updating boot images. This may take a few minutes…"
        if action == "boot":
            message = "Looking for EFI loaders…"
        self.owner.status.set_text(tr(message))
        enabled = not self.enabled.get(action, False)
        threading.Thread(target=self._apply, args=(action, enabled), daemon=True).start()

    def _apply(self, action, enabled):
        try:
            message = backend.apply(action, enabled)
        except Exception as error:
            message = str(error)
        try:
            state = backend.status()
        except Exception:
            state = self.enabled
        GLib.idle_add(self._finished, state, message)
