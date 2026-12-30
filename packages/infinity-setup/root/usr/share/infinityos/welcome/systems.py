"""Use the InfinityApps catalog installed with InfinityOS."""
import platform
import subprocess
import sys
from pathlib import Path

from gi.repository import Gio

from welcome_i18n import tr

SYSTEM_DIR = Path(__file__).resolve().parents[1]
sys.path.append(str(SYSTEM_DIR))
from welcome_mail import MAIL_CLIENTS, THUNDERBIRD_IDS, configure_thunderbird, verify_mail_accounts
from launcher_shared import GOOGLE_PLAY, PHONE, KINDS, TV_MODES, catalog, dock_launcher, pin_launchers


def apply_choices(selected, preview, report, mail_accounts=()):
    if not selected:
        return
    from launcher_backend import privileged_transaction
    with privileged_transaction():
        _apply_selected(selected, preview, report, mail_accounts)


def _apply_selected(selected, preview, report, mail_accounts):
    backend, apps = catalog() if any(name in KINDS for name in selected) else (None, {})
    if GOOGLE_PLAY in selected:
        if "Android" in selected:
            selected = ("Android", GOOGLE_PLAY, *selected)
        elif not backend.installed(apps["Android"]):
            raise RuntimeError(tr("Android was removed. Select Android again before adding Google Play."))
    dock_ids = []
    for name in dict.fromkeys(selected):
        if name in MAIL_CLIENTS:
            apply_mail(name, mail_accounts, preview, report)
            continue
        if name in TV_MODES:
            apply_tv_mode(name, preview, report)
            continue
        app = apps[name]
        if not backend.available(app):
            raise RuntimeError(tr("{name} is unavailable on this architecture.").format(name=tr(name)))
        # A previous attempt can install the RPM before Docker access is granted.
        if (name != "Windows" or preview) and backend.installed(app):
            if name == PHONE and not preview:
                subprocess.run(["gsettings", "set", "org.gnome.Shell.Extensions.GSConnect",
                                "show-indicators", "true"], check=True)
            report(name, "Already installed")
        elif preview:
            report(name, "Would install")
        else:
            report(name, "Installing…")
            backend.install(app)
            report(name, "Installed")
        if not preview and name in (GOOGLE_PLAY, "Windows"):
            dock_ids.append(dock_launcher(app))
            pin_launchers(dock_ids)


def available_mail_clients(arch=None):
    from launcher_backend import APPS, available
    supported = {app.source for app in APPS if available(app, arch)}
    return tuple(name for name, source in MAIL_CLIENTS.items() if source in supported)


def apply_mail(name, accounts, preview, report):
    import launcher_backend as backend

    if name not in available_mail_clients():
        raise RuntimeError(tr("{name} is unavailable on this architecture.").format(name=name))
    if not accounts:
        raise RuntimeError(tr("Connect a mail account in GNOME Online Accounts first."))
    if preview:
        report(name, "Would install and configure")
        return
    accounts = verify_mail_accounts(accounts)
    app = next(app for app in backend.APPS if app.source == MAIL_CLIENTS[name])
    if not backend.installed(app):
        report(name, "Installing…")
        backend.install(app)
    report(name, "Configuring…")
    ids = THUNDERBIRD_IDS if name == "Mozilla Thunderbird" else (app.source,)
    for app_id in ids:
        location = subprocess.run(["flatpak", "info", "--show-location", app_id],
                                  capture_output=True, text=True, timeout=15)
        if location.returncode:
            continue
        desktop = Path(location.stdout.strip()) / "export/share/applications" / (app_id + ".desktop")
        if desktop.is_file():
            break
    else:
        raise RuntimeError(tr("The installed email launcher could not be found."))
    if name == "Mozilla Thunderbird":
        configure_thunderbird(app_id, accounts)
    pin_launchers([desktop.name], index=2)
    info = Gio.DesktopAppInfo.new_from_filename(str(desktop))
    if not info or not info.launch([], None):
        raise RuntimeError(tr("The email client could not open."))
    report(name, "Finish sign-in in Thunderbird" if name == "Mozilla Thunderbird" else "Connected through GNOME")


def tv_available(name):
    import launcher_tv
    if name == "Emulators":
        return platform.machine() in launcher_tv.ESDE
    from launcher_backend import APPS, available
    return available(next(app for app in APPS if app.source == "com.valvesoftware.Steam"))


def apply_tv_mode(name, preview, report):
    import launcher_tv
    mode = TV_MODES[name]
    if not tv_available(name):
        raise RuntimeError(tr("{name} TV mode is unavailable on this architecture.").format(name=tr(name)))
    if launcher_tv.enabled(mode):
        report(name, "Already enabled")
    elif preview:
        report(name, "Would enable")
    else:
        report(name, "Enabling…")
        launcher_tv.set_enabled(mode, True)
        report(name, "Enabled")
