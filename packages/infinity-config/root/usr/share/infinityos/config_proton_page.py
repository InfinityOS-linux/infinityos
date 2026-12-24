"""Proton manager UI; downloads never block the GTK thread."""
import threading

from gi.repository import Gio, GLib, Gtk
import config_proton as backend
from config_design_widgets import banner, copy, row_title, section
from config_proton_i18n import tr


def label(message):
    return Gtk.Label(label=message, xalign=0, wrap=True, selectable=True)


def button(message, action):
    widget = Gtk.Button(label=tr(message))
    widget.connect('clicked', lambda _: action())
    return widget


class ProtonPage:
    def __init__(self, app, nav, group):
        self.app = app
        self.busy = False
        self.alive = True
        self.started = False
        self.generation = 0
        self.catalog = {}
        tab = Gtk.ToggleButton(hexpand=True)
        self.tab = tab
        tab_content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        tab_content.set_halign(Gtk.Align.CENTER)
        tab_content.append(Gtk.Image.new_from_icon_name('input-gaming-symbolic'))
        tab_content.append(Gtk.Label(label='Proton'))
        tab.set_child(tab_content)
        tab.add_css_class('infinity-tab')
        tab.set_group(group)
        tab.connect('toggled', app._select_tab, 'Proton')
        nav.append(tab)
        self.progress = Gtk.ProgressBar(show_text=True, visible=False, margin_start=24, margin_end=24)
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, valign=Gtk.Align.START)
        self.body.add_css_class('config-tools')
        for side in ('start', 'end', 'top', 'bottom'):
            getattr(self.body, 'set_margin_' + side)(24)
        scroll = Gtk.ScrolledWindow(vexpand=True, min_content_height=280)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_child(self.body)
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        page.append(self.progress)
        page.append(scroll)
        app.stack.add_named(page, 'Proton')
        app.stack.connect('notify::visible-child-name', self.selected)

    def selected(self, *_args):
        if self.app.stack.get_visible_child_name() == 'Proton' and not self.started:
            self.started = True
            self.refresh()

    def close(self, *_args):
        if self.busy:
            self.app.status.set_text(tr('Wait for the current Proton operation to finish.'))
            return True
        self.alive = False
        return False

    def open_uri(self, uri):
        try:
            Gio.AppInfo.launch_default_for_uri(uri, None)
        except GLib.Error:
            self.app.status.set_text(tr('Operation failed. Check the connection, available disk space and folder permissions.'))

    def refresh(self, fetch=True):
        if self.busy or not self.alive:
            return
        self.generation += 1
        generation = self.generation
        while self.body.get_first_child():
            self.body.remove(self.body.get_first_child())
        self.progress.set_visible(False)
        self.body.append(banner('proton', tr('Proton Manager'),
                                tr('Restart Steam after changes. Updates keep older versions used by your games.')))
        self.refresh_button = button('Refresh', self.refresh)
        self.body.append(section(tr('Installed versions'), self.refresh_button))
        try:
            self.rows = backend.installed()
        except (OSError, ValueError):
            self.rows = []
            self.body.append(label(tr('Operation failed. Check the connection, available disk space and folder permissions.')))
        else:
            if not self.rows:
                self.body.append(copy(tr('No downloaded versions.')))
        for record in self.rows:
            card = self.card()
            steam = record['steam']
            paths = record['paths']
            if steam:
                detail = tr('Managed by Steam')
            else:
                locations = dict.fromkeys('Flatpak' if 'com.valvesoftware.Steam' in path.parts
                                          else tr('Native Steam') for path in paths)
                detail = '  ·  '.join(locations)
            name = row_title(record['name'], 'input-gaming-symbolic', copy(detail))
            name.set_tooltip_text('\n'.join(str(p) for p in paths))
            card.append(name)
            folder = Gtk.Button(icon_name='folder-open-symbolic', tooltip_text=tr('Open folder'),
                                valign=Gtk.Align.CENTER)
            folder.connect('clicked', lambda _, row=record: self.open_uri(row['paths'][0].as_uri()))
            card.append(folder)
            if steam:
                manage = button('Manage in Steam', lambda: self.open_uri('steam://open/games'))
            else:
                manage = button('Remove', lambda row=record: self.confirm_remove(row))
            manage.set_valign(Gtk.Align.CENTER)
            card.append(manage)
        self.body.append(section(tr('Available releases')))
        pending = set(backend.PROVIDERS) if fetch else set()
        self.refresh_button.set_sensitive(not pending)
        for provider, repo in backend.PROVIDERS.items():
            card = self.card()
            state = copy(tr('Loading releases…'))
            card.append(row_title(provider, 'folder-download-symbolic', state))
            link = Gtk.LinkButton(uri=f'https://github.com/{repo}/releases',
                                  tooltip_text=tr('Official releases'), valign=Gtk.Align.CENTER)
            link.set_child(Gtk.Image.new_from_icon_name('web-browser-symbolic'))
            card.append(link)
            if not fetch:
                self.release_controls(card, state, self.catalog.get(provider))
                continue

            def load(provider=provider, card=card, state=state):
                try:
                    releases = backend.releases(provider)
                except Exception:
                    releases = None
                def finish():
                    if not self.alive or generation != self.generation:
                        return False
                    self.catalog[provider] = releases
                    self.release_controls(card, state, releases)
                    pending.discard(provider)
                    self.refresh_button.set_sensitive(not pending)
                    return False
                GLib.idle_add(finish)
            threading.Thread(target=load, daemon=True).start()

    def card(self):
        card = Gtk.Box(spacing=10)
        card.add_css_class('infinity-row')
        self.body.append(card)
        return card

    def release_controls(self, card, state, releases):
        if not releases:
            state.set_text(tr('Release list unavailable. Check your connection and refresh.') if releases is None
                           else tr('No verified release for this architecture.'))
            return
        dropdown = Gtk.DropDown.new_from_strings([item['tag'] for item in releases])
        dropdown.set_valign(Gtk.Align.CENTER)
        card.append(dropdown)
        action = button('Install', lambda: self.install(releases[dropdown.get_selected()]))
        action.set_valign(Gtk.Align.CENTER)
        action.set_size_request(104, -1)
        card.append(action)
        roots = backend.tool_roots()

        def selection(*_args):
            asset = releases[dropdown.get_selected()]
            same_provider = [row for row in self.rows if (row['metadata'] or {}).get('provider') == asset['provider']]
            match = next((row for row in same_provider if row['metadata'].get('digest') == asset['digest']), None)
            current = bool(match and roots and set(roots) <= {path.parent for path in match['paths']})
            if current:
                title = 'Installed'
            elif match:
                title = 'Complete install'
            elif same_provider and dropdown.get_selected() == 0:
                title = 'Update'
            else:
                title = 'Install'
            info = [asset.get('arch')]
            if asset.get('size'):
                info.append(f"{asset['size'] / 2**20:.0f} MiB")
            state.set_text('  ·  '.join(filter(None, info)))
            action.set_label(tr(title))
            action.set_sensitive(not current)
            if current:
                action.remove_css_class('config-primary')
            else:
                action.add_css_class('config-primary')
        dropdown.connect('notify::selected', selection)
        selection()

    def job(self, work, message):
        if self.busy:
            return
        self.busy = True
        self.body.set_sensitive(False)
        self.progress.set_fraction(0)
        self.progress.set_visible(True)
        self.progress.set_text(tr(message))
        def finish(failed):
            self.busy = False
            self.body.set_sensitive(True)
            self.refresh(fetch=not self.refresh_button.get_sensitive())
            self.app.status.set_text(tr('Operation failed. Check the connection, available disk space and folder permissions.') if failed
                                     else tr('Done. Restart Steam to refresh its compatibility tools.'))
            return False
        def worker():
            try:
                work()
            except Exception:
                GLib.idle_add(finish, True)
            else:
                GLib.idle_add(finish, False)
        threading.Thread(target=worker, daemon=True).start()

    def install(self, asset):
        def progress(done, total):
            def update():
                if self.busy:
                    self.progress.set_fraction(done / total)
                    self.progress.set_text(tr('Downloading: {percent}%').format(percent=int(done * 100 / total)) if done < total else tr('Installing…'))
                return False
            GLib.idle_add(update)
        self.job(lambda: backend.install(asset, progress=progress), 'Installing…')

    def confirm_remove(self, record):
        dialog = Gtk.MessageDialog(transient_for=self.app.window, modal=True,
                                   text=tr('Remove {name}?').format(name=record['name']),
                                   secondary_text=tr('Removes this version from native Steam and Flatpak where listed. Games using it will need another version. Game saves and prefixes are kept.'))
        dialog.add_button(tr('Cancel'), Gtk.ResponseType.CANCEL)
        dialog.add_button(tr('Remove'), Gtk.ResponseType.OK)
        def response(dialog, answer):
            dialog.destroy()
            if answer == Gtk.ResponseType.OK:
                self.job(lambda: backend.remove(record), 'Removing…')
        dialog.connect('response', response)
        dialog.present()
