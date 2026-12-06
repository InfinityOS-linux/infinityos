"""Use the InfinityApps catalog installed with InfinityOS."""
import platform
import subprocess
import sys
from pathlib import Path

from gi.repository import Gio

from welcome_i18n import tr
from welcome_mail import MAIL_CLIENTS, THUNDERBIRD_IDS, configure_thunderbird, verify_mail_accounts

SYSTEM_DIR = Path("/usr/share/infinityos")
sys.path.append(str(SYSTEM_DIR))
GOOGLE_PLAY = "Google Play"
KINDS = {"Android": "droidloom", GOOGLE_PLAY: "droidloom-gapps", "Windows": "winboat-rpm"}

TV_MODES = {"Emulators": "esde", "Steam": "steam"}


def catalog():
    import launcher_backend as backend
    by_kind = {app.kind: app for app in backend.APPS if app.kind in KINDS.values()}
    return backend, {name: by_kind[kind] for name, kind in KINDS.items()}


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


def apply_choices(selected, preview, report, mail_accounts=()):
    if not selected:
        return
    from launcher_backend import privileged_transaction
    with privileged_transaction():
        _apply_selected(selected, preview, report, mail_accounts)


def _apply_selected(selected, preview, report, mail_accounts):
    if GOOGLE_PLAY in selected:
        selected = ("Android", GOOGLE_PLAY, *selected)
    backend, apps = catalog() if any(name in KINDS for name in selected) else (None, {})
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
        if backend.installed(app):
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


def apply_mail(name, accounts, preview, report):
    import launcher_backend as backend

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
