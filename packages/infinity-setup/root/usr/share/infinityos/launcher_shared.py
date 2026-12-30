"""Desktop integration and state shared by InfinityApps and Welcome."""
import grp
import logging
import os
import pwd
import subprocess
import threading
from pathlib import Path

from gi.repository import Gio, GLib

GOOGLE_PLAY = "Google Play"
PHONE = "Connect your phone"
KINDS = {PHONE: "gsconnect", "Android": "droidloom", GOOGLE_PLAY: "droidloom-gapps", "Windows": "winboat-rpm"}

TV_MODES = {"Emulators": "esde", "Steam": "steam"}
MAIL_CLIENTS = {"GNOME Evolution": "org.gnome.Evolution", "Mozilla Thunderbird": "org.mozilla.thunderbird"}
PHONE_LOGIN = "Sign out and back in to load the updated phone controls."
PHONE_EXTENSION_ERROR = "The phone extension could not start. Check its status in Extensions."
RAZER_LOGIN = "Sign out and back in to use your new Razer device permissions."
WINBOAT_DOCKER = ("WinBoat needs Docker Engine and Compose. Setup starts Docker now and at boot, "
                  "and adds your account to the docker group. This grants root-level access. "
                  "Sign out and back in once to activate new permissions.")
WINBOAT_LOGIN = "Sign out and back in before opening WinBoat to activate Docker access."
TV_BOOT = "Restart and select TV Mode from the boot menu."
BUS_INTERFACE = "org.infinityos.Setup"
BUS_PATH = "/org/infinityos/Setup"


def catalog():
    import launcher_backend as backend
    by_kind = {app.kind: app for app in backend.APPS if app.kind in KINDS.values()}
    by_source = {app.source: app for app in backend.APPS}
    apps = {name: by_kind[kind] for name, kind in KINDS.items()}
    apps.update({name: by_source[source] for name, source in MAIL_CLIENTS.items()})
    return backend, apps


def offer_android_driver(window):
    """Offer a separate, opt-in driver transaction before applying app changes."""
    from launcher_android import nvidia_setup_needed
    if not nvidia_setup_needed():
        return False

    from gi.repository import Gtk
    from launcher_i18n import tr

    def finished(dialog, message):
        dialog.destroy()
        Gtk.AlertDialog(message=tr("NVIDIA graphics"), detail=tr(message)).show(window)
        return False

    def prepare(dialog):
        try:
            result = subprocess.run(["pkexec", "/usr/libexec/infinityos-install-nvidia", "--droidloom"],
                                    text=True, errors="replace", stderr=subprocess.PIPE, stdout=subprocess.DEVNULL)
            message = ("Driver prepared. Restart your computer, then select Android in InfinityApps or retry desktop setup."
                       if result.returncode == 0 else
                       result.stderr.strip().splitlines()[-1] if result.stderr.strip() else
                       "Driver setup was cancelled or failed.")
        except OSError as exc:
            message = str(exc)
        GLib.idle_add(finished, dialog, message)

    def respond(alert, result):
        try:
            if alert.choose_finish(result) != 1:
                return
        except GLib.Error:
            return
        dialog = Gtk.Window(transient_for=window, modal=True, deletable=False, resizable=False,
                            title=tr("NVIDIA graphics"))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14,
                      margin_top=26, margin_bottom=26, margin_start=32, margin_end=32)
        box.append(Gtk.Spinner(spinning=True, height_request=32))
        box.append(Gtk.Label(label=tr("Preparing the driver and boot files. This can take several minutes."),
                             max_width_chars=42, wrap=True))
        dialog.set_child(box)
        dialog.present()
        threading.Thread(target=prepare, args=(dialog,), daemon=True).start()

    alert = Gtk.AlertDialog(
        message=tr("Install the NVIDIA driver first?"),
        detail=tr("NVIDIA graphics detected. Droidloom needs driver 555 or newer. Install the proprietary driver "
                  "from RPM Fusion and rebuild the boot files? Restart afterwards and select Android again. "
                  "Your app changes have not been applied."),
        buttons=[tr("Cancel"), tr("Install driver")], cancel_button=0, default_button=0)
    alert.choose(window, None, respond)
    return True


def phone_settings(display):
    entry = Gio.DesktopAppInfo.new("org.infinityos.AndroidPhoneConnect.desktop")
    if not entry or not entry.launch([], display.get_app_launch_context()):
        raise RuntimeError("Phone settings could not open.")


def session_notices(installed_apps):
    notices = {}
    for app in installed_apps:
        if app.kind == "gsconnect":
            # An RPM installed after Shell starts is discovered at next login.
            from launcher_phone import PANEL_UUID, UUID
            try:
                bus = Gio.bus_get_sync(Gio.BusType.SESSION)
                extensions = bus.call_sync("org.gnome.Shell.Extensions", "/org/gnome/Shell/Extensions",
                                           "org.gnome.Shell.Extensions", "ListExtensions",
                                           None, None, Gio.DBusCallFlags.NONE, 2500, None).unpack()[0]
            except GLib.Error as error:
                logging.warning("Could not check the GNOME session: %s", error)
                continue
            gsconnect = extensions.get(UUID, {})
            panel = extensions.get(PANEL_UUID, {})
            # ListExtensions describes the running Shell, which can still be
            # using the previous version after DNF installs the new phone controls on disk.
            states = [extension.get("state") for extension in (gsconnect, panel)]
            if any(state in (3, 4) for state in states):  # ERROR or OUT_OF_DATE
                notices[app] = PHONE_EXTENSION_ERROR
            elif states != [1, 1] or panel.get("version", 0) < 3:
                notices[app] = PHONE_LOGIN
        elif app.kind == "winboat-rpm":
            try:
                gid = grp.getgrnam("docker").gr_gid
            except KeyError:
                continue
            user = pwd.getpwuid(os.getuid())
            if gid not in {*os.getgroups(), os.getgid()} and gid in os.getgrouplist(user.pw_name, user.pw_gid):
                notices[app] = WINBOAT_LOGIN
        elif app.source == "openrazer-meta":
            try:
                group = grp.getgrnam("plugdev")
            except KeyError:
                continue
            if group.gr_gid not in {*os.getgroups(), os.getgid()}:
                if pwd.getpwuid(os.getuid()).pw_name in group.gr_mem:
                    notices[app] = RAZER_LOGIN
    return notices


def read_state():
    import launcher_tv
    backend, apps = catalog()
    tracked = set(apps.values())
    tracked.update(app for app in backend.APPS if app.source in ("openrazer-meta", "com.valvesoftware.Steam", "docker-ce"))
    flatpaks = backend.installed_flatpaks()
    states = {app: backend.available(app) and backend.installed(app, flatpak_ids=flatpaks) for app in tracked}
    modes = {mode: launcher_tv.enabled(mode) for mode in TV_MODES.values()}
    notices = session_notices(app for app, active in states.items() if active)
    return states, modes, notices


def notify_changed():
    try:
        Gio.bus_get_sync(Gio.BusType.SESSION).emit_signal(None, BUS_PATH, BUS_INTERFACE, "CatalogChanged", None)
    except GLib.Error as error:
        logging.warning("Could not notify the other installer: %s", error)


class CatalogWatch:
    """Re-read actual state on focus or after either installer applies a transaction."""
    def __init__(self, window, update):
        self.update = update
        self.generation = 0
        self.running = False
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.subscription = self.bus.signal_subscribe(None, BUS_INTERFACE, "CatalogChanged", BUS_PATH,
                                                     None, Gio.DBusSignalFlags.NONE, self.refresh)
        window.connect("notify::is-active", lambda w, _p: self.refresh() if w.is_active() else None)
        window.connect("destroy", self.close)
        self.refresh()

    def close(self, *_):
        self.bus.signal_unsubscribe(self.subscription)
        self.update = None

    def refresh(self, *_):
        self.generation += 1
        if not self.running and self.update:
            self.running = True
            threading.Thread(target=self._read, args=(self.generation,), daemon=True).start()

    def _read(self, generation):
        try:
            state = read_state()
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, GLib.Error) as error:
            logging.warning("Could not refresh shared installations: %s", error)
            state = None
        GLib.idle_add(self._ready, generation, state)

    def _ready(self, generation, state):
        self.running = False
        if self.update and generation != self.generation:
            self.refresh()
        elif self.update and state is not None:
            self.update(*state)
        return False


def dock_launcher(app):
    if app.kind == "droidloom-gapps":
        from launcher_android import PLAY_STORE_DESKTOP, desktop_path, sync_play_store_launcher
        if not desktop_path().with_name(PLAY_STORE_DESKTOP).is_file():
            sync_play_store_launcher(Path.home(), True)
        return PLAY_STORE_DESKTOP
    # Use the desktop ID shipped by the installed WinBoat RPM.
    files = subprocess.run(["rpm", "-ql", app.package], capture_output=True,
                           text=True, check=True, timeout=15).stdout.splitlines()
    directory = Path("/usr/share/applications")
    for path in map(Path, files):
        if path.suffix == ".desktop" and path.is_relative_to(directory) and path.is_file():
            info = Gio.DesktopAppInfo.new_from_filename(str(path))
            if info and (path.stem.casefold() == "winboat" or info.get_name().casefold() == "winboat"):
                return "-".join(path.relative_to(directory).parts)
    raise RuntimeError("WinBoat is installed, but its desktop launcher could not be found.")


def pin_launchers(desktop_ids, index=1):
    source = Gio.SettingsSchemaSource.get_default()
    schema = source.lookup("org.gnome.shell", True) if source else None
    if not schema:
        raise RuntimeError("GNOME Shell dock settings are unavailable.")
    settings = Gio.Settings.new_full(schema, None, None)
    current = settings.get_strv("favorite-apps")
    others = [entry for entry in current if entry not in desktop_ids]
    updated = others[:index] + desktop_ids + others[index:]
    if current != updated:
        if not settings.set_strv("favorite-apps", updated):
            raise RuntimeError("GNOME could not save the selected dock icons.")
        Gio.Settings.sync()
