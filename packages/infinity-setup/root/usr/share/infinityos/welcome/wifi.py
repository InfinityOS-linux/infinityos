"""First-login Wi-Fi page. NetworkManager owns the profiles and secrets."""
from dataclasses import dataclass
from pathlib import Path
import time

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("NM", "1.0")
from gi.repository import Gio, GLib, Gtk, NM, Pango

from welcome_i18n import tr

SEC = getattr(NM, "80211ApSecurityFlags")
PRIVACY = getattr(NM, "80211ApFlags").PRIVACY


@dataclass
class Network:
    name: str
    strength: int
    security: str
    device: object = None
    ap: object = None
    connected: bool = False


def security(ap):
    flags = ap.get_rsn_flags() | ap.get_wpa_flags()
    if flags & (SEC.KEY_MGMT_802_1X | SEC.KEY_MGMT_EAP_SUITE_B_192):
        return "settings"
    if flags & SEC.KEY_MGMT_PSK:
        return "wpa-psk"
    if flags & SEC.KEY_MGMT_SAE:
        return "sae"
    if flags or ap.get_flags() & PRIVACY:
        return "settings"
    return "open"


def nearby(devices):
    unique = {}
    for device in devices:
        active = device.get_active_access_point() if device.get_state() == NM.DeviceState.ACTIVATED else None
        for ap in device.get_access_points():
            ssid = ap.get_ssid()
            if not ssid or not ssid.get_size():
                continue
            raw = bytes(ssid.get_data())
            name = NM.utils_ssid_to_utf8(raw)
            if not name:
                continue
            key = raw, security(ap)
            network = Network(name, ap.get_strength(), key[1], device, ap, active == ap)
            old = unique.get(key)
            if not old or (network.connected, network.strength) > (old.connected, old.strength):
                unique[key] = network
    return sorted(unique.values(), key=lambda n: (not n.connected, -n.strength, n.name))


def profile(network, password):
    connection = NM.SimpleConnection.new()
    general = NM.SettingConnection.new()
    general.props.id = network.name
    general.props.uuid = GLib.uuid_string_random()
    general.props.type = NM.SETTING_WIRELESS_SETTING_NAME
    general.add_permission("user", GLib.get_user_name(), None)
    connection.add_setting(general)
    radio = NM.SettingWireless.new()
    radio.props.ssid = network.ap.get_ssid()
    radio.props.mode = "infrastructure"
    connection.add_setting(radio)
    if network.security != "open":
        if network.security not in ("wpa-psk", "sae"):
            raise ValueError("Unsupported Wi-Fi security")
        auth = NM.SettingWirelessSecurity.new()
        auth.props.key_mgmt = network.security
        auth.props.psk = password
        # Keep the profile user-restricted and let NetworkManager store the
        # key. A locked GNOME keyring would otherwise prompt for the PSK twice.
        auth.props.psk_flags = NM.SettingSecretFlags.NONE
        connection.add_setting(auth)
    return connection


def text(message, style="muted"):
    label = Gtk.Label(label=tr(message), xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR)
    label.add_css_class(style)
    return label


def button(title, callback):
    widget = Gtk.Button(label=tr(title))
    widget.add_css_class("textlink")
    widget.connect("clicked", callback)
    return widget


def column(gap=8):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=gap)


class WifiPage:
    def __init__(self, wizard):
        self.wizard = wizard
        self.client = None
        self.cancel = Gio.Cancellable()
        self.timer = 0
        self.last = None
        self.selected = self.password = self.pending = None
        self.devices = []
        self.scan_until = 0
        self.failed = False
        self.demo_enabled = True
        self.demo = [Network("Chroma Home", 96, "wpa-psk"), Network("Studio 5G", 69, "sae"),
                     Network("Guest Wi-Fi", 40, "open")]
        intro = Gtk.Box(spacing=10)
        desc = column()
        desc.set_hexpand(True)
        desc.set_valign(Gtk.Align.CENTER)
        desc.append(text("Connect to Wi-Fi", "wizard-title"))
        desc.append(text("Get online to add your accounts and download apps."))
        intro.append(desc)
        art = Gtk.Picture.new_for_filename(str(Path(__file__).with_name("assets") / "wifi.svg"))
        art.set_content_fit(Gtk.ContentFit.CONTAIN)
        art.set_size_request(142, 125)
        art.set_accessible_role(Gtk.AccessibleRole.PRESENTATION)
        intro.append(art)
        wizard.body.append(intro)
        self.body = column()
        wizard.body.append(self.body)
        self.body.append(text("Looking for networks…"))
        if self.wizard.preview:
            self.refresh()
        else:
            NM.Client.new_async(self.cancel, self.ready)
        self.timer = GLib.timeout_add(900, self.refresh)

    def close(self):
        self.cancel.cancel()
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        self.clear_secret()

    def clear_secret(self):
        if self.password:
            self.password.set_text("")
            self.password = None

    def clear(self):
        self.clear_secret()
        while item := self.body.get_first_child():
            self.body.remove(item)

    def ready(self, _source, result):
        try:
            self.client = NM.Client.new_finish(result)
        except GLib.Error:
            self.failed = True
        if not self.cancel.is_cancelled():
            self.refresh()

    def error(self, message):
        self.wizard.show_error(tr(message))

    def settings(self, *_):
        if self.wizard.preview:
            self.error("Network changes are disabled in preview.")
            return
        try:
            Gio.Subprocess.new(["gnome-control-center", "wifi"], Gio.SubprocessFlags.NONE)
        except GLib.Error:
            self.error("Open Wi-Fi from the desktop menu.")

    def toggle(self, switch, enabled):
        if self.wizard.preview:
            self.demo_enabled = enabled
            for net in self.demo:
                net.connected = False
            self.refresh()
        else:
            switch.set_sensitive(False)
            self.client.dbus_set_property(NM.DBUS_PATH, NM.DBUS_INTERFACE, "WirelessEnabled",
                                          GLib.Variant("b", enabled), 6000, self.cancel, self.toggled)
        return True

    def toggled(self, client, result):
        try:
            client.dbus_set_property_finish(result)
        except GLib.Error:
            if not self.cancel.is_cancelled():
                self.error("Could not change Wi-Fi. Check your network settings.")
        if not self.cancel.is_cancelled():
            self.last = None
            self.refresh()

    def scan(self, *_):
        self.wizard.notice.set_visible(False)
        self.scan_until = time.monotonic() + 4
        for device in self.devices:
            device.request_scan_async(self.cancel, self.scanned)
        self.refresh()

    def scanned(self, device, result):
        try:
            device.request_scan_finish(result)
        except GLib.Error:
            # NetworkManager can rate-limit rescans. Cached results remain usable.
            if not self.cancel.is_cancelled() and not self.selected and not device.get_access_points():
                self.error("No fresh scan yet. Try again in a moment.")

    def online(self):
        if self.wizard.preview:
            return any(n.connected for n in self.demo)
        return bool(self.client and self.client.get_primary_connection() and
                    self.client.get_primary_connection().get_state() == NM.ActiveConnectionState.ACTIVATED)

    def action(self):
        if self.pending is not None:
            return "Connecting…"
        if self.selected:
            return "Connect"
        return "Next" if self.online() else "Skip for now"

    def refresh(self):
        if self.cancel.is_cancelled():
            return False
        if self.pending is not None:
            self.check_connection()
            return True
        if self.selected:
            return True
        demo = self.wizard.preview
        if not demo and not self.client and not self.failed:
            return True
        devices = [d for d in self.client.get_devices() if isinstance(d, NM.DeviceWifi) and d.get_managed()
                   and d.get_mode() != getattr(NM, "80211Mode").AP] if self.client else []
        if devices and devices != self.devices and self.client.wireless_get_enabled():
            self.scan_until = time.monotonic() + 4
            for dev in devices:
                dev.request_scan_async(self.cancel, self.scanned)
        self.devices = devices
        enabled = self.demo_enabled if demo else bool(self.client and self.client.wireless_get_enabled())
        allowed = demo or bool(devices and self.client.wireless_hardware_get_enabled())
        nets = self.demo if demo else nearby(devices)
        scanning = self.scan_until > time.monotonic()
        signature = (enabled, allowed, bool(devices), self.online(), scanning,
                     [(n.name, n.security, n.strength // 25, n.connected, n.ap) for n in nets])
        if signature == self.last:
            return True
        self.last = signature
        self.clear()
        self.wizard.footer()
        if self.failed or (not demo and not devices):
            self.body.append(text("Already connected to a network." if self.online() else
                                  "No Wi-Fi adapter found. You can continue offline."))
            self.body.append(button("Network settings", self.settings))
            return True
        bar = Gtk.Box()
        name = text("Wi-Fi", "item")
        name.set_hexpand(True)
        bar.append(name)
        switch = Gtk.Switch(active=enabled, sensitive=allowed, valign=Gtk.Align.CENTER)
        switch.update_property([Gtk.AccessibleProperty.LABEL], ["Wi-Fi"])
        switch.connect("state-set", self.toggle)
        bar.append(switch)
        self.body.append(bar)
        if not allowed:
            self.body.append(text("Wi-Fi is disabled by a hardware switch or airplane mode."))
        elif not enabled:
            self.body.append(text("Wi-Fi is off. Turn it on to see nearby networks."))
        elif not nets:
            self.body.append(text("Looking for networks…" if scanning else "No networks found."))
        else:
            group = column(0)
            group.add_css_class("wifi-list")
            for n in nets:
                group.append(self.row(n))
            scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True,
                                        max_content_height=215, child=group)
            self.body.append(scroll)
        links = Gtk.Box(spacing=12)
        links.append(button("Join another network…", self.settings))
        links.append(Gtk.Box(hexpand=True))
        if enabled and allowed:
            again = button("Scanning…" if scanning else "Rescan", self.scan)
            again.set_sensitive(not scanning)
            links.append(again)
        self.body.append(links)
        return True

    def row(self, n):
        row = Gtk.Box(spacing=12)
        strength = ("weak", "ok", "good", "excellent")[min(n.strength // 25, 3)]
        icon = Gtk.Image(icon_name="network-wireless-signal-" + strength + "-symbolic", pixel_size=21)
        icon.add_css_class("accent")
        row.append(icon)
        row.append(Gtk.Label(label=n.name, xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END,
                             css_classes=["item"]))
        if n.connected:
            row.append(text("Connected", "wifi-connected"))
            row.append(Gtk.Image(icon_name="object-select-symbolic"))
        else:
            if n.security == "open":
                row.append(text("Open", "detail"))
            else:
                row.append(Gtk.Image(icon_name="system-lock-screen-symbolic"))
            row.append(Gtk.Image(icon_name="go-next-symbolic"))
        control = Gtk.Button(child=row, css_classes=["wifi-row"])
        control.connect("clicked", self.choose, n)
        return control

    def choose(self, _button, network):
        if network.connected:
            return
        self.wizard.notice.set_visible(False)
        if network.security == "settings":
            self.settings()
            return
        self.selected = network
        self.clear()
        self.body.append(Gtk.Label(label=network.name, xalign=0, ellipsize=Pango.EllipsizeMode.END,
                                   css_classes=["item"]))
        self.saved = None
        if not self.wizard.preview:
            matches = network.ap.filter_connections(network.device.get_available_connections())
            self.saved = next(iter(matches), None)
        if self.saved:
            self.body.append(text("Use the saved connection for this network."))
        elif network.security == "open":
            self.body.append(text("This network is open. Anyone nearby can join it."))
        else:
            prompt = text("Password", "item")
            self.password = Gtk.PasswordEntry(show_peek_icon=True, activates_default=False)
            self.password.update_property([Gtk.AccessibleProperty.LABEL], [tr("Password")])
            self.password.connect("activate", lambda *_: self.connect())
            self.body.append(prompt)
            self.body.append(self.password)
            if self.wizard.preview:
                self.password.set_text("sampleonly")
                self.password.set_editable(False)
            self.password.grab_focus()
        self.wizard.footer()

    def back(self):
        if not self.selected:
            return False
        self.selected = self.last = None
        self.wizard.notice.set_visible(False)
        self.refresh()
        return True

    def connect(self):
        if not self.selected or self.pending is not None:
            return
        n = self.selected
        secret = self.password.get_text() if self.password else None
        if self.password and ((n.security == "wpa-psk" and not NM.utils_wpa_psk_valid(secret))
                              or (n.security == "sae" and not secret)):
            self.error("Check the Wi-Fi password and try again.")
            return
        self.wizard.notice.set_visible(False)
        self.pending = False
        self.deadline = time.monotonic() + 45
        self.clear()
        self.body.append(Gtk.Spinner(spinning=True, height_request=32))
        self.body.append(text("Connecting…"))
        self.wizard.footer()
        if self.wizard.preview:
            return
        callback = lambda client, result, saved: self.activated(client, result, saved, n)
        if self.saved:
            self.client.activate_connection_async(self.saved, n.device, n.ap.get_path(), self.cancel,
                                                  callback, True)
        else:
            self.client.add_and_activate_connection_async(profile(n, secret), n.device, n.ap.get_path(),
                                                          self.cancel, callback, False)

    def activated(self, client, result, saved, network):
        try:
            connection = (client.activate_connection_finish(result) if saved else
                          client.add_and_activate_connection_finish(result))
        except GLib.Error:
            connection = None
        if self.cancel.is_cancelled() or self.pending is not False or self.selected is not network:
            return
        if not connection:
            self.finish(False)
        else:
            self.pending = connection
            self.check_connection()

    def check_connection(self):
        if self.wizard.preview:
            for n in self.demo:
                n.connected = n is self.selected
            self.finish(True)
        elif self.pending and self.pending.get_state() == NM.ActiveConnectionState.ACTIVATED:
            self.finish(True)
        elif time.monotonic() >= self.deadline or (self.pending and self.pending.get_state() in
                (NM.ActiveConnectionState.DEACTIVATING, NM.ActiveConnectionState.DEACTIVATED)):
            self.finish(False)

    def finish(self, success):
        self.pending = self.selected = self.last = None
        self.refresh()
        if not success:
            self.error("Could not connect. Check the password or open Network settings.")
