"""Recovery snapshot management through the shared privileged helper."""
import json
import subprocess
import threading

from gi.repository import GLib, Gtk
from config_backups_i18n import tr


def label(text):
    return Gtk.Label(label=text, xalign=0, wrap=True, selectable=True)


class BackupsPage:
    def __init__(self, app, nav, group):
        self.app = app
        self.busy = False
        self.alive = True
        self.started = False
        self.tab = Gtk.ToggleButton(hexpand=True)
        content = Gtk.Box(spacing=8)
        content.set_halign(Gtk.Align.CENTER)
        content.append(Gtk.Image.new_from_icon_name('document-revert-symbolic'))
        content.append(Gtk.Label(label=tr('Backups')))
        self.tab.set_child(content)
        self.tab.add_css_class('infinity-tab')
        self.tab.set_group(group)
        self.tab.connect('toggled', app._select_tab, 'Backups')
        nav.append(self.tab)
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        for side in ('start', 'end', 'top', 'bottom'):
            getattr(self.body, 'set_margin_' + side)(24)
        scroll = Gtk.ScrolledWindow(vexpand=True, min_content_height=280)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_child(self.body)
        app.stack.add_named(scroll, 'Backups')
        banner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        banner.add_css_class('crystal-banner')
        banner.add_css_class('backups')
        title = label(tr('System snapshots'))
        title.add_css_class('crystal-heading')
        title.set_vexpand(True)
        title.set_valign(Gtk.Align.END)
        banner.append(title)
        self.latest = label(tr('Loading snapshots…'))
        self.latest.set_vexpand(True)
        self.latest.set_valign(Gtk.Align.START)
        banner.append(self.latest)
        self.body.append(banner)
        tips = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        tips.add_css_class('infinity-row')
        for message in (
            'Create or restore backups by restarting and choosing Backups in the boot menu. Updates create a backup after restart.',
            'Snapshots on this disk do not protect against disk failure.',
            'Administrator authentication is required to view or delete system snapshots.',
        ):
            tips.append(label(tr(message)))
        self.body.append(tips)
        actions = Gtk.Box(spacing=8)
        heading = label(tr('Snapshot history'))
        heading.add_css_class('infinity-setting-name')
        heading.set_hexpand(True)
        actions.append(heading)
        self.refresh = Gtk.Button(icon_name='view-refresh-symbolic', tooltip_text=tr('Refresh'))
        self.refresh.connect('clicked', lambda _: self.load())
        actions.append(self.refresh)
        self.body.append(actions)
        self.rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.body.append(self.rows)
        app.stack.connect('notify::visible-child-name', self.selected)

    def selected(self, *_args):
        if self.app.stack.get_visible_child_name() == 'Backups' and not self.started:
            self.started = True
            self.load()

    def load(self, number=None):
        if self.busy or not self.alive:
            return
        self.busy = True
        self.body.set_sensitive(False)
        self.app.status.set_text(tr('Deleting snapshot…' if number is not None else 'Loading snapshots…'))
        def worker():
            result, error = None, None
            try:
                command = ['pkexec', '/usr/libexec/infinityos-backups-manage']
                command += ['list'] if number is None else ['delete', number]
                process = subprocess.run(command, check=True, capture_output=True, text=True)
                result = json.loads(process.stdout)
            except (OSError, ValueError, subprocess.CalledProcessError) as exc:
                error = exc.stderr.strip() if isinstance(exc, subprocess.CalledProcessError) and exc.stderr else str(exc)
            GLib.idle_add(self.finish, result, error, number is not None)
        threading.Thread(target=worker, daemon=True).start()

    def finish(self, result, error, deleted):
        self.busy = False
        if not self.alive:
            return False
        self.body.set_sensitive(True)
        while self.rows.get_first_child():
            self.rows.remove(self.rows.get_first_child())
        self.latest.set_text(tr('Snapshot status unavailable'))
        if error is not None:
            message = tr('Operation failed or authentication was cancelled. Refresh to check the current state and retry.')
            self.rows.append(label(message))
            details = Gtk.Expander(label=tr('Error details'))
            details.set_child(label(error))
            self.rows.append(details)
            self.app.status.set_text(message)
            return False
        self.app.status.set_text(tr('Snapshot deleted.' if deleted else 'Snapshots refreshed.'))
        if not result['ready']:
            self.rows.append(label(tr('Backups are not initialized. Install InfinityOS on Btrfs to use system snapshots.')))
        elif not result['snapshots']:
            self.rows.append(label(tr('No snapshots yet.')))
        complete = next((record for record in result['snapshots'] if record['complete']), None)
        if complete:
            self.latest.set_text(tr('Last complete backup: {date}').format(date=complete['date']))
        elif result['ready']:
            self.latest.set_text(tr('No complete backup'))
        if result.get('automatic_limit'):
            self.latest.set_text(self.latest.get_text() + '\n' +
                                 tr('Free space: {free:.1f} GiB. Automatic backup limit: {limit}. Manual backups are kept.').format(
                                     free=result['free_bytes'] / 1024**3, limit=result['automatic_limit']))
        for record in result['snapshots']:
            row = Gtk.Box(spacing=12)
            row.add_css_class('infinity-row')
            details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, hexpand=True)
            name = label(f"#{record['number']}   {record['date']}")
            name.add_css_class('infinity-setting-name')
            details.append(name)
            details.append(label(record['description']))
            info = label(tr('System + /var; /home is preserved during restoration.' if record['complete'] else
                            'Incomplete or older backup; cannot restore system + /var.'))
            info.add_css_class('infinity-muted')
            details.append(info)
            row.append(details)
            status = label(tr('Complete' if record['complete'] else 'Incomplete'))
            status.add_css_class('snapshot-ok' if record['complete'] else 'snapshot-warning')
            status.set_valign(Gtk.Align.CENTER)
            row.append(status)
            menu = Gtk.MenuButton(icon_name='view-more-symbolic', valign=Gtk.Align.CENTER,
                                  tooltip_text=tr('Snapshot actions'))
            menu.add_css_class('flat')
            remove = Gtk.Button(label=tr('Delete'))
            remove.add_css_class('destructive-action')
            menu.set_popover(Gtk.Popover(child=remove))
            remove.connect('clicked', self._request_delete, menu, record)
            row.append(menu)
            self.rows.append(row)
        return False

    def _request_delete(self, button, menu, record):
        menu.popdown()
        self.confirm_delete(record)

    def confirm_delete(self, record):
        dialog = Gtk.MessageDialog(transient_for=self.app.window, modal=True,
                                   text=tr('Delete snapshot #{number}?').format(number=record['number']),
                                   secondary_text=tr('This permanently deletes this recovery point and its /var copy. Current system files and /home are kept.'))
        dialog.add_button(tr('Cancel'), Gtk.ResponseType.CANCEL)
        dialog.add_button(tr('Delete'), Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)
        def response(dialog, answer):
            dialog.destroy()
            if answer == Gtk.ResponseType.OK:
                self.load(record['number'])
        dialog.connect('response', response)
        dialog.present()
