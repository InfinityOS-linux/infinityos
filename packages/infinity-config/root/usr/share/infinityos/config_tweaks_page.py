"""Optional tweaks run off the GTK thread with explicit completion feedback."""

import threading
from gi.repository import GLib, Gtk
import config_tweaks as backend
from launcher_i18n import tr


class TweaksControls:
    ACTION_LABELS = {"displaylink": "Install", "mirrors": "Optimize"}

    def __init__(self, owner, page):
        self.owner = owner
        self.busy = True
        self.enabled = {}
        self.buttons = {}
        for action, title, description in (
            ("displaylink", "Install DisplayLink driver", "Use DisplayLink USB docks and monitors. Secure Boot may require enrolling a signing key."),
            ("cec", "Enable CEC Synchronization", "Put a compatible TV to sleep and wake it with the computer. Requires HDMI-CEC hardware or a USB adapter."),
            ("surround", "Setup Virtual Headphone Surround", "Create a virtual 7.1 output for stereo headphones. Applies after signing out. Do not combine with EasyEffects or JamesDSP."),
            ("mirrors", "Optimize mirrors", "Check connections to RPM mirrors and prefer faster ones when downloading updates."),
        ):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
            row.add_css_class("infinity-row")
            details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
            for text, style in ((title, "infinity-setting-name"), (description, "infinity-muted")):
                label = Gtk.Label(label=tr(text), xalign=0, wrap=True)
                label.add_css_class(style)
                details.append(label)
            row.append(details)
            button = Gtk.Button(label=tr(self.ACTION_LABELS.get(action, "Enable")), valign=Gtk.Align.CENTER)
            button.add_css_class("infinity-action")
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
