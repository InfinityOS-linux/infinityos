import sys
import threading
import subprocess
from pathlib import Path
from history import read_history, record_operation
from datetime import datetime

from checker import check_updates, read_state, save_state, offline_status, state_path, refresh_state
from i18n import tr, update_count
from pending import package_key
from progress import run_update_command
import flatpak_updates
import beta

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from launcher_backend import privileged_transaction, progress_reporting, run_privileged
from github_update import install_github_update
import managed_tools


def save_grid_folders(Gio, GLib):
    """Keep the signed-in user's active folder IDs across an offline update."""
    try:
        schema = Gio.SettingsSchemaSource.get_default().lookup('org.gnome.desktop.app-folders', True)
        if not schema:
            return
        folders = Gio.Settings.new_full(schema, None, None).get_strv('folder-children')
        path = Path(GLib.get_user_state_dir()) / 'infinityos' / 'grid-folders-before-update'
        path.parent.mkdir(parents=True, exist_ok=True)
        GLib.file_set_contents(str(path), '\n'.join(folders).encode())
    except (OSError, GLib.Error) as error:
        print(f'Could not save app grid folder IDs: {error}', file=sys.stderr)


def pending_rpm_names(before, after):
    requested = {item['name'] for item in before if item['kind'] == 'RPM'}
    return sorted(requested & {item['name'] for item in after if item['kind'] == 'RPM' and not item.get('deferred')})


STYLE = b'''
window.infinity-updater, window.infinity-updater.csd,
window.infinity-updater > decoration, window.infinity-updater > box, .hero, .footer { border-radius: 0; }

window.infinity-updater { background: #121116; color: #f4f0fa; }
window.infinity-updater.csd { box-shadow: -12px 0 28px 0 rgba(0, 0, 0, 0.32); }
window.infinity-updater.csd.light-mode { box-shadow: -10px 0 26px 0 rgba(27, 17, 43, 0.20); }
window.infinity-updater > .titlebar { min-height: 0; padding: 0; margin: 0; border: 0; }
.infinity-results, .infinity-results viewport { background: #121116; }
.hero { background: #121116; border-bottom: 1px solid #3b3152; padding: 20px; }
.hero-title { font-size: 24px; font-weight: 800; color: #ffffff; }
.hero-subtitle { color: #b9adcf; }
.pill { background: #392d58; color: #e4d4ff; border-radius: 999px; padding: 5px 13px; font-weight: 700; }
.update-card { background: #19171e; border: 1px solid #3a304d; border-radius: 13px; padding: 13px 16px; }
.update-name { font-weight: 700; color: #ffffff; }
.muted { color: #b4a9c7; }
window.infinity-updater button.primary { background: #675084; background-image: none; color: #ffffff; border-radius: 9px; padding: 9px 18px; font-weight: 700; }
window.infinity-updater button.primary label { color: #ffffff; }
window.infinity-updater button.primary:hover { background: #7b619b; }
button.secondary { background: #322941; color: #f4edff; border-radius: 9px; padding: 9px 16px; }
button.secondary label { color: #f4edff; }
.footer { background: #121116; border-top: 1px solid #3b3152; padding: 17px 24px; }
.update-progress trough { min-height: 5px; background: #322941; border-radius: 999px; }
.update-progress progress { min-height: 5px; background: #9991E3; border-radius: 999px; }
@keyframes infinity-updater-spin { to { transform: rotate(1turn); } }
window.infinity-updater spinner {
  -gtk-icon-source: none;
  border: 4px solid #3b3152;
  border-top-color: #9991E3;
  border-radius: 50%;
}
window.infinity-updater spinner:checked { animation: infinity-updater-spin 900ms linear infinite; }
.state-title { font-size: 22px; font-weight: 700; color: #ffffff; }
.state-icon { color: #9991E3; }
window.infinity-updater.light-mode { background: #faf7ff; color: #241b31; }
window.infinity-updater.light-mode .infinity-results,
window.infinity-updater.light-mode .infinity-results viewport { background: #faf7ff; }
window.infinity-updater.light-mode .hero { background: #faf7ff; border-color: #d7c9e7; }
window.infinity-updater.light-mode .hero-title,
window.infinity-updater.light-mode .state-title { color: #241b31; }
window.infinity-updater.light-mode .hero-subtitle,
window.infinity-updater.light-mode .muted { color: #574c67; }
window.infinity-updater.light-mode .pill { background: #e5d9f3; color: #41275c; }
window.infinity-updater.light-mode .update-card { background: #ffffff; border-color: #d7c9e7; }
window.infinity-updater.light-mode .update-name { color: #241b31; }
window.infinity-updater.light-mode button.primary { background: #e8def8; background-image: none; color: #241833; }
window.infinity-updater.light-mode button.primary label { color: #241833; }
window.infinity-updater.light-mode button.primary:hover { background: #ddd0ef; }
window.infinity-updater.light-mode button.primary:disabled { background: #d8cce4; color: #554866; }
window.infinity-updater.light-mode button.primary:disabled label { color: #554866; }
window.infinity-updater.light-mode button.secondary { background: #e8e0f0; color: #2b203d; }
window.infinity-updater.light-mode button.secondary label { color: #2b203d; }
window.infinity-updater.light-mode button.secondary:hover { background: #ded2ea; }
window.infinity-updater.light-mode button.secondary:disabled { background: #e8e2ef; color: #665b72; }
window.infinity-updater.light-mode button.secondary:disabled label { color: #665b72; }
window.infinity-updater.light-mode button.primary:focus-visible,
window.infinity-updater.light-mode button.secondary:focus-visible { outline: 2px solid #40368D; }
window.infinity-updater.light-mode .footer { background: #faf7ff; border-color: #d7c9e7; }
window.infinity-updater.light-mode .update-progress trough { background: #ddd1e9; }
window.infinity-updater.light-mode .update-progress progress { background: #40368D; }
window.infinity-updater.light-mode spinner { border-color: #d7c9e7; border-top-color: #40368D; }
window.infinity-updater.light-mode .state-icon { color: #40368D; }
window.infinity-updater button.restart { background: #675084; background-image: none; color: #ffffff; border-radius: 9px; padding: 9px 16px; font-weight: 700; }
window.infinity-updater button.restart label { color: #ffffff; }
window.infinity-updater button.restart:hover { background: #7b619b; }
window.infinity-updater button.restart:disabled,
window.infinity-updater button.primary:disabled { background: #71677d; color: #ece6f4; }
window.infinity-updater button.restart:disabled label,
window.infinity-updater button.primary:disabled label { color: #ece6f4; }
window.infinity-updater button.restart:focus-visible { outline: 2px solid #bfa1e5; }
window.infinity-updater.light-mode button.restart { background: #e8def8; background-image: none; color: #241833; }
window.infinity-updater.light-mode button.restart label { color: #241833; }
window.infinity-updater.light-mode button.restart:hover { background: #ddd0ef; }
window.infinity-updater.light-mode button.restart:disabled { background: #d8cce4; color: #554866; }
window.infinity-updater.light-mode button.restart:disabled label { color: #554866; }
window.infinity-updater.light-mode button.restart:focus-visible { outline: 2px solid #40368D; }
@keyframes infinity-action-glow {
  0%, 100% { box-shadow: 0 0 3px 0 rgba(173, 130, 233, 0.18); }
  50% { box-shadow: 0 0 10px 2px rgba(173, 130, 233, 0.38); }
}
window.infinity-updater.motion-enabled button.restart:not(:disabled) {
  animation: infinity-action-glow 2800ms ease-in-out infinite;
}
window.infinity-updater button.restart:disabled { animation: none; box-shadow: none; }
window.infinity-updater .update-actions button { padding: 9px 12px; }

/* The Shell renders the panel-matched blur below this transparent GTK surface.
   A missing/disabled Shell extension retains the opaque defaults above. */
window.infinity-updater.shell-backdrop,
window.infinity-updater.shell-backdrop > box,
window.infinity-updater.shell-backdrop .hero,
window.infinity-updater.shell-backdrop stack,
window.infinity-updater.shell-backdrop .infinity-results,
window.infinity-updater.shell-backdrop .infinity-results viewport {
  background: transparent;
  background-image: none;
}
/* A transparent drawer must not retain GTK's window shadow or Orchis button
   effects. Their offscreen bounds can appear as dark rectangles over the
   compositor backdrop when only a hovered control is repainted. */
window.infinity-updater.shell-backdrop,
window.infinity-updater.shell-backdrop.csd,
window.infinity-updater.shell-backdrop > decoration,
window.infinity-updater.shell-backdrop > .titlebar {
  box-shadow: none;
  border: 0;
  outline: none;
}
window.infinity-updater.shell-backdrop > decoration,
window.infinity-updater.shell-backdrop > .titlebar {
  background: transparent;
}
window.infinity-updater.shell-backdrop button {
  background-image: none;
  box-shadow: none;
  text-shadow: none;
  filter: none;
  border: 2px solid transparent;
  outline: none;
  border-radius: 9px;
  transition: background-color 120ms ease-in-out;
  animation: none;
}
window.infinity-updater.shell-backdrop.motion-enabled button.restart:not(:disabled) {
  animation: none;
  box-shadow: none;
}
window.infinity-updater.shell-backdrop button:focus-visible {
  outline: none;
  border-color: #bfa1e5;
}
window.infinity-updater.shell-backdrop.light-mode button:focus-visible {
  outline: none;
  border-color: #40368D;
}
window.infinity-updater.shell-backdrop button.primary { padding: 7px 16px; }
window.infinity-updater.shell-backdrop button.secondary,
window.infinity-updater.shell-backdrop button.restart { padding: 7px 14px; }
window.infinity-updater.shell-backdrop .update-actions button { padding: 7px 10px; }
window.infinity-updater.shell-backdrop button.secondary:hover {
  background-color: #40334f;
}
window.infinity-updater.shell-backdrop.light-mode button.secondary:hover {
  background-color: #ded2ea;
}
window.infinity-updater.shell-backdrop .footer {
  background: rgba(0, 0, 0, 0.14);
  box-shadow: none;
  border-color: rgba(184, 166, 217, 0.20);
}
window.infinity-updater.shell-backdrop .update-card {
  background: rgba(255, 255, 255, 0.055);
  border-color: rgba(184, 166, 217, 0.18);
}
window.infinity-updater.shell-backdrop.light-mode .footer {
  background: rgba(0, 0, 0, 0.07);
  border-color: rgba(70, 40, 100, 0.16);
}
window.infinity-updater.shell-backdrop.light-mode .update-card {
  background: rgba(255, 255, 255, 0.48);
  border-color: rgba(70, 40, 100, 0.16);
}

'''


def network_is_offline(monitor, gio):
    """Only call a connection offline when GIO has a definite answer."""
    return (not monitor.get_network_available() or
            monitor.get_connectivity() in (gio.NetworkConnectivity.LOCAL,
                                           gio.NetworkConnectivity.LIMITED,
                                           gio.NetworkConnectivity.PORTAL))


OFFLINE_FAILURE_PHASES = {
    'clock': 'The offline clock could not be corrected. Check the date and time, then retry the update.',
    'prepare': 'The saved RPM transaction could not be read.',
    'backup': 'A complete Btrfs backup could not be created.',
    'transaction': 'DNF could not complete the system package installation.',
    'file_conflict': 'An RPM file conflicts with a file owned by another package.',
    'rpmdb_changed': 'Installed packages changed after download. InfinityUpdater can prepare a fresh transaction.',
    'finalize': 'Package installation finished, but update finalization failed.',
}


def update_rows(updates, offline):
    """Show failed builds separately and keep downloaded versions visible."""
    queued = offline.get('packages', []) if offline.get('pending') else []
    holds = {package_key(item): item['phase'] for item in offline.get('held_packages', [])}
    unqualified = {(name, version): phase for (name, _arch, version), phase in holds.items()}
    rows = []
    for item in updates:
        ready = False
        phase = None
        if item['kind'] == 'RPM':
            name, arch, version = package_key(item)
            phase = holds.get((name, arch, version)) if arch else unqualified.get((name, version))
            ready = not phase and any(p['name'] == name and (not arch or p['arch'] == arch)
                                      and p['version'] == version for p in queued)
        rows.append({**item, 'pending': ready,
                     **({'deferred': True, 'offline_failure': phase, 'problem': tr(OFFLINE_FAILURE_PHASES.get(
                         phase, 'The last offline update failed.'))} if phase else {}),
                     **({'deferred': False} if ready else {})})
    names = {(item['name'], item.get('arch')) for item in updates if item['kind'] == 'RPM'}
    rows.extend({**item, 'pending': True} for item in queued
                if (item['name'], item['arch']) not in names and (item['name'], None) not in names
                and package_key(item) not in holds)
    return rows


def is_app_update(item):
    return item['kind'].startswith(('Flatpak ', 'InfinityApps '))


def update_sections(rows):
    system, apps = [], []
    for item in rows:
        section = apps if is_app_update(item) else system
        section.append(item)
    return [(title, items) for title, items in (('System', system), ('Applications', apps)) if items]


def restart_ready(offline):
    return bool(offline.get('pending'))


def release_blocker(state, rows, beta_active, restart):
    if not (state.get('release') or {}).get('supported'):
        return tr('This release changes the Fedora base and needs a dedicated migration path.')
    if restart:
        return tr('Restart to finish the pending update first.')
    if beta_active:
        return tr('Turn off Beta Updates and restore stable packages before upgrading Infinity OS.')
    # The privileged helper repeats this query against the OS channel alone.
    # A failed third-party repository or a held application is not a blocker.
    if any(row['kind'] == 'RPM' and row.get('source') == 'infinityos' and
           row.get('name') == 'infinity-updater' for row in rows):
        return tr('Update InfinityUpdater and restart before upgrading Infinity OS.')
    return None


def install_commands(updates):
    updates = [item for item in updates if not item.get('deferred')]
    kinds = {item['kind'] for item in updates}
    commands = []
    if 'RPM' in kinds:
        commands.append(('System packages', ['pkexec', '/usr/libexec/infinityos-upgrade-system']))
    if 'InfinityApps Viewer' in kinds:
        commands.append(('Proview', ['pkexec', managed_tools.PROVIEW, '--update']))
    if 'InfinityApps Android' in kinds:
        commands.append(('Droidloom', ['pkexec', '/usr/bin/python3',
                                       '/usr/share/infinityos/launcher_android.py', '--update']))
    for item in updates:
        if item['kind'] == 'InfinityApps CLI' and item['source'] in managed_tools.CLI:
            commands.append((managed_tools.CLI[item['source']][1], [
                '/usr/bin/python3', '/usr/share/infinityos/updater/managed_tools.py',
                item['source'], item['version']]))
        if item['kind'] in ('InfinityApps RPM', 'InfinityApps AppImage'):
            commands.append((item['name'], ['python3',
                '/usr/share/infinityos/updater/github_update.py', item['source']]))
    for item in updates:
        if item['kind'] in ('Flatpak system', 'Flatpak user'):
            scope = item['kind'].split()[1]
            # Fedora's OCI authenticator needs the caller's session bus. Even
            # for --system, Flatpak delegates deployment to its system helper.
            commands.append((item['ref'], ['flatpak', 'update', '--' + scope, '--noninteractive',
                                           '--assumeyes', item['ref']]))
    if 'Firmware' in kinds:
        commands.append(('Device firmware', ['pkexec', '/usr/bin/fwupdmgr', 'update',
                                             '--assume-yes', '--no-reboot-check']))
    return commands


def apply_command(label, args, report):
    if args[:2] == ['python3', '/usr/share/infinityos/updater/github_update.py']:
        try:
            report(label, 'Preparing', None, None)
            with progress_reporting(lambda line: report(label, line[-100:], None, None)):
                install_github_update(args[2])
            return subprocess.CompletedProcess(args, 0, '', '')
        except Exception as error:
            return subprocess.CompletedProcess(args, 1, '', str(error))
    return run_update_command(label, args, report, privileged=run_privileged)


def apply_flatpak(item, scope, label, args, report):
    ref = item['ref']
    path = flatpak_updates.failure_path(scope, ref)
    try:
        before = flatpak_updates.plan(scope, ref)
        if not before:
            path.unlink(missing_ok=True)
            return subprocess.CompletedProcess(args, 0, '', '')
        fingerprint = flatpak_updates.signature(before, item['source'])
        result = apply_command(label, args, report)
        if result.returncode:
            message = result.stderr.strip() or result.stdout.strip() or tr('Flatpak installation failed.')
        else:
            remaining = flatpak_updates.plan(scope, ref)
            if not set(before).intersection(remaining):
                path.unlink(missing_ok=True)
                return result
            fingerprint = flatpak_updates.signature(remaining, item['source'])
            message = tr('Flatpak finished, but the same update is still pending. No restart is needed.')
        flatpak_updates.remember_failure(path, fingerprint, message)
    except Exception as error:
        message = str(error)
    return subprocess.CompletedProcess(args, 1, '', message)


def main():
    if '--check' in sys.argv:
        refresh_state()
        return 0

    import gi
    gi.require_version('Gtk', '4.0')
    gi.require_version('Gdk', '4.0')
    from gi.repository import Gdk, Gio, GLib, Gtk, Pango

    class Updater(Gtk.Application):
        def __init__(self):
            super().__init__(application_id='org.infinityos.Updater')
            self.state = read_state()
            self.busy = False
            self.checking = False
            self.offline = False
            self.network_monitor = Gio.NetworkMonitor.get_default()
            self.state_monitor = None

        def do_startup(self):
            Gtk.Application.do_startup(self)
            action = Gio.SimpleAction.new('restart-downloaded', None)
            action.connect('activate', self.on_restart_downloaded)
            self.add_action(action)

        def notify_downloaded(self):
            if not offline_status().get('pending'):
                return
            notification = Gio.Notification.new(tr('Updates downloaded'))
            notification.set_body(tr('Restart to install the downloaded updates.'))
            notification.set_icon(Gio.ThemedIcon.new('system-reboot-symbolic'))
            notification.add_button(tr('Restart to install'), 'app.restart-downloaded')
            self.send_notification('updates-downloaded', notification)

        def on_restart_downloaded(self, _action, _parameter):
            if self.busy or getattr(self, '_notification_restarting', False):
                return
            if not offline_status().get('pending'):
                self.withdraw_notification('updates-downloaded')
                return
            self._notification_restarting = True
            self.hold()

            def finished(process, result):
                try:
                    process.wait_check_finish(result)
                    self.withdraw_notification('updates-downloaded')
                except GLib.Error:
                    self.send_notification('restart-failed',
                        Gio.Notification.new(tr('Could not restart the system.')))
                finally:
                    self._notification_restarting = False
                    self.release()

            try:
                process = Gio.Subprocess.new(['/usr/bin/systemctl', 'reboot'], Gio.SubprocessFlags.NONE)
                process.wait_check_async(None, finished)
            except GLib.Error:
                self._notification_restarting = False
                self.release()
                self.send_notification('restart-failed',
                    Gio.Notification.new(tr('Could not restart the system.')))

        def do_activate(self):
            if getattr(self, 'window', None):
                self.add_window(self.window)
                self.window.present()
                if not self.busy:
                    self.on_refresh(None, force=False)
                return
            # InfinityOS installs Orchis as user CSS. Keep this drawer and its
            # panel-matched surface consistent above that bundled stylesheet.
            css = Gtk.CssProvider()
            art = Path(__file__).resolve().with_name('crystal-updates.svg').as_uri()
            css.load_from_data(STYLE + f"""
                window.infinity-updater box.update-banner {{
                    background-image: url("{art}"), linear-gradient(110deg, #261e4d, #51429e);
                    background-repeat: no-repeat;
                    background-size: 198px 106px, cover;
                    background-position: right center, center;
                    min-height: 78px;
                    padding: 14px 174px 14px 18px;
                    border: 1px solid rgba(255,255,255,.15);
                    border-radius: 16px;
                }}
                window.infinity-updater box.update-banner label {{ color: #eae6ff; }}
                window.infinity-updater box.update-banner label.hero-title {{ color: white; font-size: 21px; }}
                window.infinity-updater label.updater-title {{ font-weight: 800; font-size: 17px; }}
                window.infinity-updater box.update-card {{ padding: 10px 14px; }}
            """.encode())
            Gtk.StyleContext.add_provider_for_display(
                Gdk.Display.get_default(), css,
                Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)
            self.window = Gtk.ApplicationWindow(application=self, title=tr('InfinityUpdater'))
            # Keep GTK's shadow surface, but no title bar or window controls.
            self.window.set_decorated(False)
            self.window.connect('close-request', self.on_close_request)
            self.window.add_css_class('infinity-updater')
            self.color_settings = Gio.Settings.new('org.gnome.desktop.interface')
            self.color_settings.connect('changed::color-scheme', self._sync_color_scheme)
            self.color_settings.connect('changed::enable-animations', self._sync_color_scheme)
            self._sync_color_scheme()
            self._setup_shell_backdrop()
            self.window.set_default_size(460, 680)

            layout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            self.window.set_child(layout)

            header = Gtk.Box(spacing=10, margin_top=12, margin_bottom=10, margin_start=20, margin_end=16)
            header.append(Gtk.Image(icon_name='org.infinityos.Updater', pixel_size=28))
            brand = Gtk.Label(label=tr('InfinityUpdater'), xalign=0, hexpand=True)
            brand.add_css_class('updater-title')
            header.append(brand)
            gear = Gtk.MenuButton(icon_name='emblem-system-symbolic', halign=Gtk.Align.END)
            gear.add_css_class('flat')
            gear.add_css_class('circular')
            gear.set_tooltip_text(tr('Update settings'))
            gear.update_property([Gtk.AccessibleProperty.LABEL], [tr('Update settings')])
            menu = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6,
                           margin_top=6, margin_bottom=6, margin_start=6, margin_end=6)
            self.beta_toggle = Gtk.CheckButton(label=tr('Beta Updates'))
            self.beta_handler = self.beta_toggle.connect('toggled', self.change_beta)
            menu.append(self.beta_toggle)
            self.beta_info = Gtk.Label(wrap=True, xalign=0, max_width_chars=32)
            self.beta_info.add_css_class('dim-label')
            menu.append(self.beta_info)
            self.beta_menu = Gtk.Popover(child=menu, position=Gtk.PositionType.BOTTOM, halign=Gtk.Align.END)
            gear.set_popover(self.beta_menu)
            header.append(gear)
            layout.append(header)

            hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_start=16, margin_end=16)
            hero.set_vexpand(False)
            hero.add_css_class('update-banner')
            self.summary = Gtk.Label(xalign=0, wrap=True, valign=Gtk.Align.END, vexpand=True)
            self.summary.set_max_width_chars(17)
            self.summary.add_css_class('hero-title')
            hero.append(self.summary)
            self.scope = Gtk.Label(xalign=0, wrap=True, valign=Gtk.Align.START, vexpand=True)
            hero.append(self.scope)
            layout.append(hero)

            self.content = Gtk.Stack(vexpand=True)
            self.content.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
            self.content.set_transition_duration(260)
            scroll = Gtk.ScrolledWindow(vexpand=True)
            scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            scroll.add_css_class('infinity-results')
            self.items = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            self.items.set_margin_top(22)
            self.items.set_margin_bottom(22)
            self.items.set_margin_start(24)
            self.items.set_margin_end(24)
            scroll.set_child(self.items)
            self.content.add_named(scroll, 'results')

            checking = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14,
                               halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
            self.spinner = Gtk.Spinner()
            self.spinner.set_size_request(44, 44)
            self.spinner.set_halign(Gtk.Align.CENTER)
            checking.append(self.spinner)
            checking_title = Gtk.Label(label=tr('Checking for updates…'))
            checking_title.add_css_class('state-title')
            checking.append(checking_title)
            detail = Gtk.Label(label=tr('Checking package repositories and other sources.'))
            detail.add_css_class('muted')
            detail.set_wrap(True)
            detail.set_max_width_chars(36)
            detail.set_justify(Gtk.Justification.CENTER)
            checking.append(detail)
            self.content.add_named(checking, 'checking')

            offline = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14,
                              halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
            icon = Gtk.Image.new_from_icon_name('network-wireless-offline-symbolic')
            icon.set_pixel_size(48)
            icon.add_css_class('state-icon')
            offline.append(icon)
            offline_title = Gtk.Label(label=tr('No internet connection'))
            offline_title.add_css_class('state-title')
            offline.append(offline_title)
            hint = Gtk.Label(label=tr('Connect to the internet and check again.'))
            hint.add_css_class('muted')
            hint.set_wrap(True)
            hint.set_max_width_chars(36)
            hint.set_justify(Gtk.Justification.CENTER)
            offline.append(hint)
            self.content.add_named(offline, 'offline')
            layout.append(self.content)

            footer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            footer.add_css_class('footer')
            self.progress = Gtk.ProgressBar()
            self.progress.add_css_class('update-progress')
            self.progress.set_visible(False)
            footer.append(self.progress)
            self.recovery = Gtk.Label(xalign=0.5, justify=Gtk.Justification.CENTER)
            self.recovery.add_css_class('muted')
            self.recovery.set_wrap(True)
            self.recovery.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
            self.recovery.set_max_width_chars(80)
            self.recovery.set_visible(False)
            footer.append(self.recovery)
            self.status = Gtk.Label(xalign=0.5, hexpand=True, justify=Gtk.Justification.CENTER)
            self.status.add_css_class('muted')
            self.status.set_wrap(True)
            self.status.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
            self.status.set_max_width_chars(80)
            footer.append(self.status)
            self.actions = Gtk.CenterBox()
            actions = self.actions
            actions.add_css_class('update-actions')
            self.refresh = Gtk.Button(icon_name='view-refresh-symbolic')
            self.refresh.set_tooltip_text(tr('Check again'))
            self.refresh.update_property([Gtk.AccessibleProperty.LABEL], [tr('Check again')])
            self.refresh.add_css_class('secondary')
            self.refresh.connect('clicked', self.on_refresh_action)
            actions.set_start_widget(self.refresh)
            self.history_button = Gtk.Button(label=tr('History'))
            history_button = self.history_button
            history_button.set_tooltip_text(tr('History'))
            history_button.update_property([Gtk.AccessibleProperty.LABEL], [tr('History')])
            history_button.add_css_class('secondary')
            history_button.connect('clicked', self.show_history)
            self.apply = Gtk.Button(label=tr('Install updates'))
            self.apply.add_css_class('restart')
            self.apply.connect('clicked', self.on_apply)
            self.apply.connect('notify::visible', self.layout_actions)
            self.layout_actions()
            self.release_apply = Gtk.Button(label=tr('Upgrade Infinity OS'))
            self.release_apply.add_css_class('primary')
            self.release_apply.connect('clicked', self.on_release)
            self.release_apply.set_halign(Gtk.Align.END)
            footer.append(self.release_apply)
            footer.append(actions)
            layout.append(footer)
            self.watch_state()
            self.on_refresh(None, force=False)
            self.window.present()

        def layout_actions(self, *_args):
            install = self.apply.get_visible()
            ready = getattr(self, 'restart_ready', False)
            if getattr(self, '_footer_layout', None) == (install, ready):
                return
            self._footer_layout = (install, ready)
            if ready and install:
                self.history_button.set_icon_name('document-open-recent-symbolic')
            else:
                self.history_button.set_label(tr('History'))
            self.actions.set_start_widget(None)
            self.actions.set_center_widget(None)
            self.actions.set_end_widget(None)
            if ready:
                self.actions.set_start_widget(self.apply if install else self.history_button)
                self.actions.set_center_widget(self.history_button if install else None)
                self.actions.set_end_widget(self.refresh)
            else:
                self.actions.set_start_widget(self.refresh)
                self.actions.set_center_widget(self.history_button if install else None)
                self.actions.set_end_widget(self.apply if install else self.history_button)

        def watch_state(self):
            try:
                directory = state_path().parent
                directory.mkdir(mode=0o700, parents=True, exist_ok=True)
                # Watch the directory because saves atomically replace updates.json.
                self.state_monitor = Gio.File.new_for_path(str(directory)).monitor_directory(
                    Gio.FileMonitorFlags.NONE, None)
                self.state_monitor.connect('changed', self.on_state_changed)
            except (OSError, GLib.Error) as error:
                print(f'Could not watch update results: {error}', file=sys.stderr)

        def on_state_changed(self, _monitor, file, other_file, _event):
            if not any(candidate and candidate.get_basename() == 'updates.json'
                       for candidate in (file, other_file)):
                return
            if self.busy:
                return
            state = read_state()
            if state != self.state:
                self.state = state
                self.offline = False
                self.render()

        def do_shutdown(self):
            cancel = getattr(self, '_shell_proxy_cancel', None)
            if cancel:
                cancel.cancel()
            proxy = getattr(self, '_shell_proxy', None)
            if proxy:
                for signal in self._shell_proxy_signals:
                    proxy.disconnect(signal)
                self._shell_proxy = None
            if self.state_monitor:
                self.state_monitor.cancel()
                self.state_monitor = None
            Gtk.Application.do_shutdown(self)

        def _setup_shell_backdrop(self):
            self._shell_proxy = None
            self._shell_proxy_signals = []
            self._shell_proxy_cancel = Gio.Cancellable()

            def connected(_source, result):
                try:
                    proxy = Gio.DBusProxy.new_for_bus_finish(result)
                except GLib.Error:
                    return
                self._shell_proxy = proxy
                self._shell_proxy_signals.append(self._shell_proxy.connect(
                    'g-properties-changed', self._sync_shell_backdrop))
                self._shell_proxy_signals.append(self._shell_proxy.connect(
                    'notify::g-name-owner', self._sync_shell_backdrop))
                self._sync_shell_backdrop()

            # The Shell confirms that this window has a working backdrop.
            # Extension state alone does not mean the blur is ready to paint.
            Gio.DBusProxy.new_for_bus(
                Gio.BusType.SESSION, Gio.DBusProxyFlags.DO_NOT_AUTO_START, None,
                'org.gnome.Shell', '/org/infinityos/UpdaterBackdrop',
                'org.infinityos.UpdaterBackdrop', self._shell_proxy_cancel, connected)
            self._sync_shell_backdrop()

        def _sync_shell_backdrop(self, *_args):
            active = False
            try:
                if self._shell_proxy and self._shell_proxy.get_name_owner():
                    ready = self._shell_proxy.get_cached_property('Ready')
                    active = ready is not None and ready.unpack() is True
            except GLib.Error:
                pass
            if active:
                self.window.add_css_class('shell-backdrop')
            else:
                self.window.remove_css_class('shell-backdrop')

        def on_close_request(self, window):
            if not self.busy:
                return False
            # The operation's hold keeps the app alive until its completion releases it.
            window.set_visible(False)
            self.remove_window(window)
            return True

        def _sync_color_scheme(self, *_args):
            if self.color_settings.get_boolean('enable-animations'):
                self.window.add_css_class('motion-enabled')
            else:
                self.window.remove_css_class('motion-enabled')
            if self.color_settings.get_string('color-scheme') == 'prefer-dark':
                self.window.remove_css_class('light-mode')
            else:
                self.window.add_css_class('light-mode')

        def update_card(self, item):
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            card.add_css_class('update-card')
            name = Gtk.Label(label=item['name'], xalign=0)
            name.add_css_class('update-name')
            name.set_ellipsize(Pango.EllipsizeMode.END)
            title_row = Gtk.Box(spacing=8)
            name.set_hexpand(True)
            title_row.append(name)
            if item.get('pending'):
                restart = Gtk.Image.new_from_icon_name('system-reboot-symbolic')
                restart.set_tooltip_text(tr('Downloaded — installs after restart'))
                title_row.append(restart)
            card.append(title_row)
            metadata = [item['kind'], item['version'], item['source']]
            if item.get('ref'):
                metadata.append('/'.join(item['ref'].split('/')[2:]))
            detail = Gtk.Label(label='  ·  '.join(filter(None, metadata)), xalign=0)
            detail.add_css_class('muted')
            detail.set_ellipsize(Pango.EllipsizeMode.END)
            card.append(detail)
            return card

        def change_beta(self, toggle):
            enable = toggle.get_active()
            self.beta_menu.popdown()
            self.busy = True
            self.hold()
            self.progress.set_fraction(0)
            self.progress.set_visible(True)
            self.recovery.set_visible(False)
            self.progress_known = False
            self.progress_source = GLib.timeout_add(100, self.pulse_progress)
            self.render()

            def work():
                try:
                    args = ['pkexec', '/usr/libexec/infinityos-upgrade-system',
                            '--beta-on' if enable else '--beta-off']
                    save_grid_folders(Gio, GLib)
                    result = apply_command(tr('Beta Updates'), args, self.report_progress)
                    if result.returncode:
                        raise RuntimeError(result.stderr.strip() or result.stdout.strip()
                                           or tr('Update settings unchanged.'))
                    prepared = offline_status().get('pending', False)
                    notice = (tr('Updates downloaded, restart to update.') if prepared else
                              tr('Beta Updates enabled.') if enable else tr('Beta Updates disabled.'))
                    state = refresh_state(force=True)
                    GLib.idle_add(self.finish_refresh, state, notice, None, prepared)
                except Exception as error:
                    GLib.idle_add(self.finish_error, str(error), offline_status().get('pending', False))
            threading.Thread(target=work, daemon=True).start()

        def render(self):
            offline = offline_status()
            restoring = beta.RESTORING.exists()
            beta_active = beta.REPO.exists() or restoring
            locked = offline.get('pending') or Path('/etc/infinityos-release-pending.json').exists()
            with self.beta_toggle.handler_block(self.beta_handler):
                self.beta_toggle.set_active(beta.REPO.exists() or (restoring and not locked))
            self.beta_toggle.set_sensitive(not self.busy and not locked and not self.offline)
            self.beta_info.set_text(
                tr('Restart to finish the pending update first.') if locked else
                tr('Turn this off again to retry restoring stable packages.') if restoring else
                tr('Get beta system packages alongside regular updates. Turn off to restore stable versions. A restart may be needed.'))
            rows = update_rows(self.state.get('updates', []), offline)
            deferred = [item for item in rows if item.get('deferred') and not item.get('problem')]
            problems = [item for item in rows if item.get('problem')]
            updates = [item for item in rows if not item.get('deferred')]
            failed_offline = offline.get('status') == 'failed'
            self.restart_ready = restart_ready(offline)
            if self.restart_ready:
                self.refresh.set_label(tr('Restart to update'))
            else:
                self.refresh.set_icon_name('view-refresh-symbolic')
            action_name = tr('Restart to update' if self.restart_ready else 'Check again')
            self.refresh.set_tooltip_text(action_name)
            self.refresh.update_property([Gtk.AccessibleProperty.LABEL], [action_name])
            self.refresh.remove_css_class('secondary' if self.restart_ready else 'restart')
            self.refresh.add_css_class('restart' if self.restart_ready else 'secondary')
            self.summary.set_text(tr('System update'))
            self.scope.set_text(tr('Packages • Flatpaks • Firmware'))
            if self.checking:
                self.content.set_visible_child_name('checking')
                self.apply.set_visible(False)
                self.apply.set_sensitive(False)
                self.release_apply.set_visible(False)
                self.refresh.set_sensitive(False)
                return
            if self.offline and not (failed_offline or problems or self.restart_ready):
                self.content.set_visible_child_name('offline')
                self.apply.set_visible(False)
                self.apply.set_sensitive(False)
                self.release_apply.set_visible(False)
                self.refresh.set_sensitive(True)
                self.status.set_text(tr('No internet connection'))
                return
            self.content.set_visible_child_name('results')
            while child := self.items.get_first_child():
                self.items.remove(child)
            errors = self.state.get('errors', [])
            release = self.state.get('release')
            empty_state = not (updates or deferred or problems or errors or release
                               or self.restart_ready or failed_offline)
            self.items.set_valign(Gtk.Align.CENTER if empty_state else Gtk.Align.FILL)
            blocker = release_blocker(self.state, rows, beta_active, self.restart_ready) if release else None
            if release:
                card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
                card.add_css_class('update-card')
                title = Gtk.Label(label=tr('Infinity OS {version} is available').format(
                    version=release['version']), xalign=0.5, wrap=True, justify=Gtk.Justification.CENTER)
                title.add_css_class('update-name')
                card.append(title)
                message = blocker or tr('After restart, system and /var are backed up before updating. /home is preserved.')
                detail = Gtk.Label(label=message, xalign=0.5, wrap=True, justify=Gtk.Justification.CENTER)
                detail.add_css_class('muted')
                card.append(detail)
                self.items.append(card)
            pending = [row for row in updates if row.get('pending')]
            available = [row for row in updates if not row.get('pending')]
            if self.restart_ready:
                self.summary.set_text(tr('Restart to finish'))
                self.scope.set_text(tr('System updates downloaded'))
            elif available:
                self.summary.set_text(update_count(len(available)))
            elif empty_state and self.state.get('checked_at'):
                self.summary.set_text(tr('Up to date'))
            if not updates and not (release or self.restart_ready):
                message = (tr('Could not confirm whether updates are available.') if errors
                           else tr('No updates ready to install.') if deferred or problems or failed_offline
                           else tr('Your system is up to date.') if self.state.get('checked_at')
                           else tr('Check again'))
                empty = Gtk.Label(label=message, xalign=0.5, wrap=True, justify=Gtk.Justification.CENTER)
                empty.set_margin_top(24)
                self.items.append(empty)
            if pending:
                downloaded = Gtk.Expander(label=tr('Downloaded updates ({count})').format(count=len(pending)))
                group = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=8)
                for item in pending:
                    group.append(self.update_card(item))
                downloaded.set_child(group)
                self.items.append(downloaded)
            for title, items in update_sections(available):
                heading = Gtk.Label(label=f'{tr(title)}  ·  {len(items)}', xalign=0, margin_top=4)
                heading.add_css_class('update-name')
                self.items.append(heading)
                for item in items:
                    self.items.append(self.update_card(item))
            if deferred:
                group = Gtk.Expander(label=tr('Waiting for compatibility ({count})').format(count=len(deferred)))
                group.set_margin_top(12)
                held = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
                note = Gtk.Label(label=tr('These packages will be offered automatically when compatible dependencies are available.'),
                                 xalign=0, wrap=True)
                note.add_css_class('muted')
                held.append(note)
                for item in deferred:
                    held.append(self.update_card(item))
                group.set_child(held)
                self.items.append(group)
            if problems:
                group = Gtk.Expander(label=tr('Updates with problems ({count})').format(count=len(problems)))
                group.set_expanded(True)
                held = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
                if any(item.get('offline_failure') for item in problems):
                    note = Gtk.Label(label=tr('Affected RPM builds are skipped. New builds are checked automatically.'),
                                     xalign=0, wrap=True)
                    note.add_css_class('muted')
                    held.append(note)
                for item in problems:
                    card = self.update_card(item)
                    detail = Gtk.Label(label=item['problem'], xalign=0, wrap=True, selectable=True)
                    detail.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
                    card.append(detail)
                    if item.get('retryable'):
                        retry = Gtk.Button(label=tr('Retry this update'), halign=Gtk.Align.START)
                        retry.set_sensitive(not self.busy and not self.offline)
                        retry.connect('clicked', self.on_apply, item)
                        card.append(retry)
                    held.append(card)
                group.set_child(held)
                self.items.append(group)
            if errors:
                warning = Gtk.Label(label=tr('Some sources could not be checked:\n') +
                                    '\n'.join(errors), xalign=0)
                warning.set_wrap(True)
                warning.add_css_class('muted')
                self.items.append(warning)
            if failed_offline:
                message = (tr('The last offline update was interrupted.') if offline.get('interrupted')
                           else tr(OFFLINE_FAILURE_PHASES.get(offline.get('phase'), 'The last offline update failed.')))
                if offline.get('snapshot'):
                    message += '\n' + tr('Recovery backup #{snapshot} is available in the boot menu.').format(
                        snapshot=offline['snapshot'])
                summary = Gtk.Label(label=message, xalign=0, wrap=True)
                summary.add_css_class('muted')
                self.items.append(summary)
                details = Gtk.Expander(label=tr('Error details'))
                log = '\n'.join(filter(None, [offline.get('log'), 'sudo cat /var/lib/infinityos/offline-update.log']))
                text = Gtk.Label(label=log, xalign=0, wrap=True, selectable=True)
                details.set_child(text)
                self.items.append(details)
            installable = not self.offline and bool(available)
            if available and all(is_app_update(row) for row in available):
                self.apply.set_label(tr('Update apps'))
            else:
                self.apply.set_label(tr('Install updates'))
            self.apply.set_visible(installable)
            self.apply.set_sensitive(installable and not self.busy)
            self.release_apply.set_visible(bool(release))
            self.release_apply.set_tooltip_text(blocker)
            self.release_apply.set_sensitive(bool(release) and not blocker and not self.busy and not self.offline)
            self.refresh.set_sensitive(not self.busy)
            self.layout_actions()
            if not self.busy:
                checked_at = self.state.get('checked_at')
                if checked_at:
                    checked_at = datetime.fromisoformat(checked_at).astimezone().strftime('%d %b %Y, %H:%M')
                self.status.set_text(tr('Updates downloaded, restart to update.') if self.restart_ready
                                     else tr('No internet connection') if self.offline
                                     else tr('Last checked: ') + (checked_at or tr('never')))

        def on_refresh_action(self, button):
            if self.busy:
                return
            if not self.restart_ready:
                self.on_refresh(button)
                return
            self.state = read_state()
            offline = offline_status()
            if not restart_ready(offline):
                self.render()
                return
            self.busy = True
            self.hold()
            self.render()

            def work():
                result = run_update_command(tr('Restart to update'),
                                            ['/usr/bin/systemctl', 'reboot'], self.report_progress)
                if result.returncode:
                    message = tr('Could not restart the system.') + '\n' + (result.stderr.strip() or result.stdout.strip())
                    GLib.idle_add(self.finish_error, message)
                else:
                    GLib.idle_add(self.finish_refresh, read_state())

            threading.Thread(target=work, daemon=True).start()

        def on_refresh(self, _button, force=True):
            if self.busy:
                return
            # Activating a drawer that was closed while hidden starts a new GTK
            # instance. A staged transaction can be restarted from local state.
            if not force and restart_ready(offline_status()):
                self.state = read_state()
                self.offline = False
                self.render()
                return
            self.busy = True
            self.checking = True
            self.offline = False
            self.hold()
            self.status.set_text(tr('Checking for updates…'))
            self.render()
            self.spinner.start()

            if network_is_offline(self.network_monitor, Gio):
                self.finish_offline()
                return

            def work():
                try:
                    state = refresh_state(self.report_check, force=force)
                except Exception as error:
                    GLib.idle_add(self.finish_error, str(error))
                else:
                    GLib.idle_add(self.finish_refresh, state)

            threading.Thread(target=work, daemon=True).start()

        def report_check(self, source):
            print('Checking: ' + source, file=sys.stderr, flush=True)
            GLib.idle_add(self.show_check_source, source)

        def show_check_source(self, source):
            if self.checking:
                self.status.set_text(tr('Checking: {source}').format(source=tr(source)))
            return GLib.SOURCE_REMOVE

        def finish_refresh(self, state, notice=None, recovery=None, downloaded=False):
            if self.checking and network_is_offline(self.network_monitor, Gio):
                return self.finish_offline()
            # A background check may have published a newer result while we were busy.
            self.state = read_state()
            self.busy = False
            self.checking = False
            self.offline = False
            self.spinner.stop()
            self.stop_progress()
            self.render()
            if notice:
                self.status.set_text(notice)
            if recovery:
                self.recovery.set_text(recovery)
                self.recovery.set_visible(True)
            if downloaded:
                self.notify_downloaded()
            self.release()
            return GLib.SOURCE_REMOVE

        def finish_error(self, message, downloaded=False):
            if self.checking and network_is_offline(self.network_monitor, Gio):
                return self.finish_offline()
            self.state = read_state()
            self.state['errors'] = [message] + self.state.get('errors', [])
            self.busy = False
            self.checking = False
            self.spinner.stop()
            self.stop_progress()
            self.render()
            if downloaded:
                self.notify_downloaded()
            self.release()
            return GLib.SOURCE_REMOVE

        def finish_offline(self):
            self.state = read_state()
            self.busy = False
            self.checking = False
            self.offline = True
            self.spinner.stop()
            self.stop_progress()
            self.render()
            self.release()
            return GLib.SOURCE_REMOVE

        def show_history(self, _button):
            dialog = Gtk.Window(title=tr('History'), transient_for=self.window, modal=True,
                                default_width=640, default_height=420)
            scroll = Gtk.ScrolledWindow()
            body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14,
                           margin_top=20, margin_bottom=20, margin_start=20, margin_end=20)
            offline = offline_status()
            if offline.get('snapshot'):
                body.append(Gtk.Label(label=tr('Last system operation: {status}; backup #{snapshot}').format(
                    status=tr('Completed' if offline.get('status') == 'success' else 'Failed'),
                    snapshot=offline['snapshot']), xalign=0, wrap=True))
                body.append(Gtk.Label(label=tr('Restore system and /var from Backups in the boot menu. /home is preserved.'),
                                      xalign=0, wrap=True))
            entries = read_history()
            for entry in entries:
                text = entry['time'][:19].replace('T', ' ') + ' UTC · ' + tr(entry['source'])
                text += '\n' + tr(entry['status'])
                if entry.get('detail'):
                    text += '\n' + entry['detail']
                row = Gtk.Label(label=text, xalign=0, wrap=True, selectable=True)
                body.append(row)
            if not entries:
                body.append(Gtk.Label(label=tr('No update history yet.')))
            scroll.set_child(body)
            dialog.set_child(scroll)
            dialog.present()

        def on_apply(self, _button, retry_item=None):
            if getattr(self, 'busy', False):
                return
            rows = update_rows(self.state['updates'], offline_status())
            updates = [item for item in rows
                       if not item.get('pending') and not item.get('deferred')]
            if retry_item is not None:
                updates = [{**item, 'deferred': False} for item in rows
                           if item == retry_item and item.get('retryable')]
            if any(item['kind'].startswith('Flatpak ') and not item.get('ref') for item in updates):
                self.on_refresh(None)
                return
            flatpaks = {(item['kind'], item['ref']): item for item in updates if item.get('ref')}
            commands = install_commands(updates)
            if not commands:
                return
            self.busy = True
            self.hold()
            self.progress.set_fraction(0)
            self.progress.set_visible(True)
            self.recovery.set_visible(False)
            self.progress_known = False
            self.progress_source = GLib.timeout_add(100, self.pulse_progress)
            self.render()

            def work():
                errors = []
                firmware_updated = False
                rpm_noop = False
                completed = 0
                if any(label == 'System packages' for label, _ in commands):
                    # Run as the signed-in user before the offline transaction.
                    save_grid_folders(Gio, GLib)
                    try:
                        from config_ai_cleanup import try_cleanup
                    except ImportError:
                        pass  # Older InfinityConfig or an installation without local AI.
                    else:
                        try_cleanup()
                with privileged_transaction():
                    for label, args in commands:
                        scope = 'system' if '--system' in args else 'user'
                        item = flatpaks.get(('Flatpak ' + scope, args[-1]))
                        if item:
                            result = apply_flatpak(item, scope, label, args, self.report_progress)
                        else:
                            result = apply_command(label, args, self.report_progress)
                        status = 'Failed' if result.returncode else 'Completed'
                        if not result.returncode and label == 'System packages':
                            rpm_noop = not offline_status().get('pending')
                            status = 'No changes' if rpm_noop else 'Downloaded; restart required'
                        try:
                            record_operation(label, status,
                                             (result.stderr.strip() or result.stdout.strip()) if result.returncode else
                                             label if item else ', '.join(row.get('name', '') for row in updates
                                                       if row['kind'] == {'System packages': 'RPM',
                                                           'Device firmware': 'Firmware'}.get(label)
                                                       or row.get('name') == label))
                        except OSError as error:
                            errors.append('History: ' + str(error))
                        if result.returncode:
                            errors.append(label + ': ' + (result.stderr.strip() or
                                                          result.stdout.strip() or 'Update failed'))
                        else:
                            completed += 1
                            if label == 'Device firmware':
                                firmware_updated = True
                prepared = offline_status().get('pending', False)
                if errors and completed == 0 and not flatpaks:
                    # Cancellation/failure is not evidence that updates disappeared.
                    # Keep the published list until a real refresh or successful install.
                    GLib.idle_add(self.finish_error, '\n'.join(errors), prepared)
                    return
                self.report_progress('Remaining updates', 'Checking', None, None)
                try:
                    state = check_updates()
                    if state.get('rpm_check_ok') and not prepared:
                        pending = pending_rpm_names(updates, update_rows(state['updates'], offline_status()))
                        if pending:
                            errors.append(tr('RPM updates waiting for compatible dependencies: {packages}').format(
                                packages=', '.join(pending)))
                    state['errors'] = errors + state['errors']
                    save_state(state)
                except Exception as error:
                    GLib.idle_add(self.finish_error, str(error), prepared)
                else:
                    rows = update_rows(state['updates'], offline_status())
                    notice = (tr('Some updates could not be installed.') if errors else
                              tr('Updates downloaded, restart to update.')
                              if prepared else tr('Firmware updated. Restart may be required.')
                              if firmware_updated else tr('Some packages are waiting for compatible versions.')
                              if any(item.get('deferred') and not item.get('offline_failure') for item in rows)
                              else tr('No changes') if rpm_noop and completed == 1
                              else tr('Updates installed.'))
                    GLib.idle_add(self.finish_refresh, state, notice, None, prepared)
            def guarded_work():
                try:
                    work()
                except Exception as error:
                    # Unexpected helper/IPC failures must be visible in GTK,
                    # not leave an indefinitely busy button and a dead thread.
                    GLib.idle_add(self.finish_error, str(error), offline_status().get('pending', False))

            threading.Thread(target=guarded_work, daemon=True).start()

        def on_release(self, _button):
            release = self.state.get('release')
            if not release or not release.get('supported') or self.busy:
                return
            version = release['version']
            fedora = release['fedora_release']
            self.busy = True
            self.hold()
            self.progress.set_fraction(0)
            self.progress.set_visible(True)
            self.recovery.set_visible(False)
            self.progress_known = False
            self.progress_source = GLib.timeout_add(100, self.pulse_progress)
            self.render()

            def work():
                try:
                    # The privileged release helper repeats the signed-manifest
                    # and updater version checks before switching repositories.
                    self.report_progress('Current system packages', 'Checking', None, None)
                    state = check_updates()
                    offline = offline_status()
                    blocker = release_blocker(state, update_rows(state['updates'], offline),
                                              beta.REPO.exists() or beta.RESTORING.exists(), restart_ready(offline))
                    if state.get('release') != release or blocker:
                        save_state(state)
                        notice = blocker if state.get('release') == release else tr('The available release has changed. Check the update list again.')
                        GLib.idle_add(self.finish_refresh, state, notice)
                        return
                    save_grid_folders(Gio, GLib)
                    installed = run_update_command(f'Infinity OS {version}',
                                                   ['pkexec', '/usr/libexec/infinityos-upgrade-release',
                                                    version, str(fedora)], self.report_progress)
                    if installed.returncode:
                        raise RuntimeError(installed.stderr.strip() or installed.stdout.strip() or
                                           'Release upgrade failed')
                    record_operation(f'Infinity OS {version}', 'Downloaded; restart required')
                    state = check_updates()
                    save_state(state)
                except Exception as error:
                    GLib.idle_add(self.finish_error, str(error), offline_status().get('pending', False))
                else:
                    GLib.idle_add(self.finish_refresh, state,
                                  tr('Infinity OS {version} prepared. Restart to back up and install.').format(
                                      version=version), None, True)

            threading.Thread(target=work, daemon=True).start()

        def report_progress(self, label, phase, current, total):
            GLib.idle_add(self.show_progress, label, phase, current, total)

        def show_progress(self, label, phase, current, total):
            detail = f'{phase} {current}/{total}' if total else phase
            self.status.set_text(f'{detail} · {label}…')
            self.progress_known = total is not None
            self.progress.set_fraction(current / total if total else 0)
            return GLib.SOURCE_REMOVE

        def pulse_progress(self):
            if not self.progress_known:
                self.progress.pulse()
            return GLib.SOURCE_CONTINUE

        def stop_progress(self):
            if getattr(self, 'progress_source', None):
                GLib.source_remove(self.progress_source)
                self.progress_source = None
            self.progress.set_visible(False)

    return Updater().run(sys.argv)
