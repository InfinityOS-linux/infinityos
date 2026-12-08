"""Install GSConnect for the signed-in user and allow pairing on the current LAN."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

UUID = "gsconnect@andyholmes.github.io"
PANEL_UUID = "gsconnect-panel@infinityos.org"
APP_ID = "org.gnome.Shell.Extensions.GSConnect"
HELPER = "/usr/share/infinityos/launcher_phone.py"
RULES = Path("/var/lib/infinityos/phone-connect-firewall.json")


def shell_settings():
    from gi.repository import Gio
    return Gio.Settings.new("org.gnome.shell")


def enabled(home):
    if not (home / ".local/state/infinityos/phone-connect-ready").is_file():
        return False
    settings = shell_settings()
    return (not settings.get_boolean("disable-user-extensions")
            and {UUID, PANEL_UUID}.issubset(settings.get_strv("enabled-extensions"))
            and {UUID, PANEL_UUID}.isdisjoint(settings.get_strv("disabled-extensions")))


def set_enabled(settings, enable, uuid=UUID):
    from gi.repository import Gio
    for key in ("disabled-extensions", "enabled-extensions"):
        current = settings.get_strv(key)
        include = enable == (key == "enabled-extensions")
        if (uuid in current) != include:
            updated = [*current, uuid] if include else [item for item in current if item != uuid]
            if not settings.set_strv(key, updated):
                raise RuntimeError(f"GNOME could not save {key}.")
    Gio.Settings.sync()


def configure(home, run):
    settings = shell_settings()
    if settings.get_boolean("disable-user-extensions"):
        raise RuntimeError("Turn on GNOME extensions in the Extensions app, then try pairing your phone again.")
    run(["pkexec", "/usr/bin/python3", HELPER, "--enable-firewall"])
    # The RPM installs a D-Bus service that can run before Shell discovers the
    # newly installed extension on the next login.
    run(["gdbus", "call", "--session", "--dest", "org.freedesktop.DBus",
         "--object-path", "/org/freedesktop/DBus", "--method",
         "org.freedesktop.DBus.StartServiceByName", APP_ID, "0"])
    run(["gsettings", "set", APP_ID, "show-indicators", "true"])
    set_enabled(settings, True, PANEL_UUID)
    set_enabled(settings, True)
    marker = home / ".local/state/infinityos/phone-connect-ready"
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.touch()


def remove(home, run):
    run(["pkexec", "/usr/bin/python3", HELPER, "--remove-firewall"])
    run(["pkexec", "rpm", "-e", "--", "gnome-shell-extension-gsconnect"])
    set_enabled(shell_settings(), False)
    (home / ".local/state/infinityos/phone-connect-ready").unlink(missing_ok=True)


def output(*args):
    return subprocess.check_output(args, text=True, timeout=20).strip()


def lan_zones():
    devices = output("nmcli", "-t", "--escape", "no", "-f", "TYPE,DEVICE", "connection", "show", "--active")
    zones = set()
    for line in devices.splitlines():
        kind, _, device = line.partition(":")
        if kind in {"802-11-wireless", "802-3-ethernet", "wifi", "ethernet", "bond", "vlan"} and device:
            zone = output("firewall-cmd", "--get-zone-of-interface=" + device)
            if zone and zone != "no zone":
                zones.add(zone)
    if not zones:
        raise RuntimeError("Connect this computer to the local network you will use with your phone, then retry.")
    return sorted(zones)


def firewall(enable, state=RULES):
    # firewalld can be intentionally disabled. Never start or reload it here.
    active = shutil.which("firewall-cmd") and subprocess.run(
        ["systemctl", "is-active", "--quiet", "firewalld.service"]).returncode == 0
    rules = json.loads(state.read_text()) if state.exists() else []
    if enable and not active:
        return
    if not enable and not rules:
        return
    if not active:
        # firewalld dropped its runtime rules when it stopped.
        rules = [item for item in rules if item[1]]
    zones = lan_zones() if enable else []
    entries = [(zone, permanent) for zone in zones for permanent in (True, False)] if enable else list(rules)
    for zone, permanent in entries:
        base = ["firewall-cmd"] if active else ["firewall-offline-cmd"]
        if active and permanent:
            base.append("--permanent")
        base.append("--zone=" + zone)
        query = subprocess.run([*base, "--query-service=kdeconnect"], capture_output=True, text=True)
        if query.returncode not in (0, 1):
            raise RuntimeError(query.stderr.strip() or "Could not read the phone pairing firewall rule.")
        entry = [zone, permanent]
        if enable and query.returncode == 1:
            if entry not in rules:
                rules.append(entry)
                save_rules(state, rules)
            subprocess.run([*base, "--add-service=kdeconnect"], check=True)
        elif not enable:
            if query.returncode == 0:
                subprocess.run([*base, "--remove-service=kdeconnect"], check=True)
            rules.remove(entry)
            save_rules(state, rules)
    if not rules:
        state.unlink(missing_ok=True)


def save_rules(state, rules):
    state.parent.mkdir(parents=True, exist_ok=True)
    temp = state.with_suffix(".tmp")
    temp.write_text(json.dumps(rules))
    temp.replace(state)


if __name__ == "__main__":
    import fcntl
    import os
    if os.geteuid() != 0 or sys.argv[1:] not in (["--enable-firewall"], ["--remove-firewall"]):
        sys.exit("Run the firewall operation through InfinityApps.")
    RULES.parent.mkdir(parents=True, exist_ok=True)
    with RULES.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            firewall(sys.argv[1] == "--enable-firewall")
        except (OSError, RuntimeError, subprocess.SubprocessError) as error:
            sys.exit(str(error))
