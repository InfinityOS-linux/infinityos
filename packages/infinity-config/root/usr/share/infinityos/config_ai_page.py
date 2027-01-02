"""Online model providers in InfinityConfig."""
from datetime import datetime
from pathlib import Path
import subprocess
import threading
import math

from gi.repository import GLib, Gtk, Pango
from config_ai import selected_ai, provider_status, provider_command
from config_design_widgets import banner, copy, row_title, section
from config_ai_i18n import tr
import config_ai_access as access


def mapping(value):
    return value if isinstance(value, dict) else {}


def text(value):
    widget = Gtk.Label(label=value, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, selectable=True)
    return widget


def button(title, callback):
    widget = Gtk.Button(label=tr(title))
    widget.connect('clicked', lambda _button: callback())
    return widget


class AiPage:
    def __init__(self, app, nav, group):
        self.app = app
        self.selection = None
        self.alive = True
        self.busy = False
        self.generation = 0
        self.tab = Gtk.ToggleButton(hexpand=True)
        tab_content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        tab_content.set_halign(Gtk.Align.CENTER)
        tab_content.append(Gtk.Image.new_from_icon_name('network-server-symbolic'))
        tab_content.append(Gtk.Label(label=tr('Online models')))
        self.tab.set_child(tab_content)
        self.tab.add_css_class('infinity-tab')
        self.tab.set_group(group)
        self.tab.connect('toggled', app._select_tab, 'AI')
        nav.append(self.tab)
        self.page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.page.add_css_class('config-tools')
        for side in ('start', 'end', 'top', 'bottom'):
            getattr(self.page, 'set_margin_' + side)(24)
        scroller = Gtk.ScrolledWindow(vexpand=True, min_content_height=280)
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_child(self.page)
        app.stack.add_named(scroller, 'AI')
        self.poll()
        self.timer = GLib.timeout_add_seconds(2, self.poll)

    def close(self, *_args):
        self.alive = False
        GLib.source_remove(self.timer)
        self.generation += 1
        return False

    def poll(self):
        try:
            selection = tuple(provider for provider in selected_ai() if provider != 'local')
        except OSError:
            if self.selection is None and not self.page.get_first_child():
                self.page.append(copy(tr('Could not check installed providers.')))
            return True
        if selection != self.selection and not self.busy:
            self.selection = selection
            self.refresh()
        return True

    def job(self, work, done, error=None):
        if self.busy:
            return
        self.busy = True
        self.page.set_sensitive(False)
        self.app.status.set_text(tr('Working…'))
        generation = self.generation

        def finish(result, failed):
            self.busy = False
            if generation != self.generation:
                return False
            self.page.set_sensitive(True)
            self.app.status.set_text(tr(error or 'Operation failed. Check the provider or local service and try again.') if failed
                                     else tr('Saved. New settings apply to new AI sessions.'))
            if not failed:
                done(result)
            return False

        def worker():
            try:
                result = work()
            except Exception:
                GLib.idle_add(finish, None, True)
            else:
                GLib.idle_add(finish, result, False)
        threading.Thread(target=worker, daemon=True).start()

    def open_apps(self):
        try:
            subprocess.Popen(['infinity-setup'], start_new_session=True)
        except OSError:
            self.app.status.set_text(tr('Could not open InfinityApps.'))

    def refresh(self):
        if self.busy:
            return
        self.generation += 1
        generation = self.generation
        while self.page.get_first_child():
            self.page.remove(self.page.get_first_child())
        self.page.append(banner('ai', tr('Online models'), tr('Provider usage')))
        if not self.selection:
            self.page.append(copy(tr('Install Codex or Claude in InfinityApps to manage online models here.')))
            launch = button('Open InfinityApps', self.open_apps)
            launch.set_halign(Gtk.Align.START)
            launch.add_css_class('config-primary')
            self.page.append(launch)
            return
        self.page.append(section(tr('Accounts'), button('Refresh', self.refresh)))
        for provider in self.selection:
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9)
            card.add_css_class('infinity-row')
            status = text(tr('Loading…'))
            card.append(row_title(provider.capitalize(), 'avatar-default-symbolic', status))
            self.page.append(card)
            threading.Thread(target=self.load, args=(provider, card, status, generation), daemon=True).start()

    def load(self, provider, card, status, generation):
        try:
            data = provider_status(provider)
        except Exception:
            data = None

        if provider == 'codex':
            try:
                folders = access.read_folders()
                available = access.folder_status(folders)
            except (OSError, ValueError, RecursionError):
                folders = None

        def render():
            if generation != self.generation:
                return False
            self.account_controls(card, status, provider, data)
            if provider == 'codex':
                if folders is None:
                    card.append(copy(tr('Could not read Codex folder settings.')))
                else:
                    self.codex_folders(card, folders, available)
            return False
        GLib.idle_add(render)

    def terminal(self, command):
        try:
            subprocess.Popen(['infinity-terminal', '-e', *command], start_new_session=True)
        except OSError:
            self.app.status.set_text(tr('Operation failed. Check the provider or local service and try again.'))

    def account_controls(self, card, status, provider, data):
        account = mapping(mapping(data).get('account'))
        header = card.get_first_child()
        if not isinstance(data, dict):
            status.set_text(tr('Status unavailable. Check the connection and refresh.'))
        elif account:
            identity = account.get('email') or account.get('type') or provider
            status.set_text(identity if isinstance(identity, str) else provider)
            if isinstance(account.get('planType'), str) and account['planType']:
                badge = Gtk.Label(label=account['planType'].capitalize(), max_width_chars=18,
                                  ellipsize=Pango.EllipsizeMode.END, tooltip_text=account['planType'])
                badge.add_css_class('config-badge')
                badge.set_valign(Gtk.Align.CENTER)
                header.append(badge)
        else:
            status.set_text(tr('Not signed in'))
        status.add_css_class('infinity-muted')
        auth = (button('Sign out', lambda: self.logout(provider)) if account else
                button('Sign in', lambda: self.terminal(provider_command(provider, 'login'))))
        auth.set_valign(Gtk.Align.CENTER)
        header.append(auth)
        if account:
            self.usage(card, provider, data)

        actions = Gtk.Box(spacing=8)
        url = 'https://chatgpt.com/codex/settings/usage' if provider == 'codex' else 'https://claude.ai/settings/usage'
        link = Gtk.LinkButton(uri=url, label=tr('Provider usage'), hexpand=True, halign=Gtk.Align.START)
        actions.append(link)
        command = ('/usr/libexec/infinityos/codex-launch' if provider == 'codex'
                   else str(Path.home() / f'.local/bin/{provider}'))
        choose = button('Choose model in terminal', lambda: self.terminal([command]))
        choose.set_tooltip_text(tr('Use /model in the provider terminal to select its model.'))
        actions.append(choose)
        card.append(actions)

    def codex_folders(self, card, folders, available):
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)

        def render():
            while rows.get_first_child():
                rows.remove(rows.get_first_child())
            if not folders:
                rows.append(copy(tr('No additional folders.')))
            for name in folders:
                row = Gtk.Box(spacing=8)
                label = text(name)
                label.set_hexpand(True)
                row.append(label)
                if not available[name]:
                    row.append(copy(tr('Unavailable or read-only')))
                row.append(button('Remove', lambda path=name: remove(path)))
                rows.append(row)

        def remove(name):
            del folders[name]
            render()
            self.app.status.set_text(tr('Unsaved changes.'))

        def add(name):
            def added(checked):
                path, fsid = checked
                folders[path] = fsid
                available[path] = True
                render()
                self.app.status.set_text(tr('Unsaved changes.'))
            self.job(lambda: access.check_folder(name), added, 'Choose a writable folder other than /.')

        def choose():
            self.chooser('Choose a folder or mounted drive for Codex', Gtk.FileChooserAction.SELECT_FOLDER, add)

        def save():
            def saved(confirmed):
                self.app.status.set_text(tr('Saved. The Codex tab loaded the folder settings.' if confirmed else
                                            'Saved. Could not confirm that Codex restarted. Try again.'))
            self.job(lambda: access.save_and_restart(folders), saved, 'Could not save Codex folder settings.')

        card.append(Gtk.Separator())
        heading = row_title(tr('Filesystem access'), 'drive-harddisk-symbolic',
                            copy(tr('Allow Codex to edit files in these folders and their subfolders.')))
        heading.append(button('Add folder…', choose))
        card.append(heading)
        card.append(rows)
        render()
        card.append(copy(tr('Restarting InfinityTerminal closes all tabs and stops running commands.')))
        apply = button('Save and restart InfinityTerminal', save)
        apply.set_halign(Gtk.Align.END)
        apply.add_css_class('config-primary')
        card.append(apply)

    def usage(self, card, provider, data):
        limits = mapping(data.get('limits'))
        buckets = mapping(limits.get('rateLimitsByLimitId')) or {provider: limits.get('rateLimits')}
        details = []
        has_meter = False
        durations = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)
        for name, bucket in buckets.items():
            if not isinstance(bucket, dict):
                continue
            for key in ('primary', 'secondary'):
                window = bucket.get(key)
                if not isinstance(window, dict):
                    continue
                used = window.get('usedPercent')
                if type(used) is not int and (type(used) is not float or not math.isfinite(used)):
                    continue
                left = min(100, max(0, 100 - used))
                mins = window.get('windowDurationMins')
                if type(mins) is int and mins > 0:
                    period = (tr('1 day') if mins == 1440 else
                              tr('{n} days').format(n=mins // 1440) if mins % 1440 == 0 else
                              tr('{n} h').format(n=mins // 60) if mins % 60 == 0 else
                              tr('{n} min').format(n=mins))
                else:
                    period = tr('Primary limit' if key == 'primary' else 'Secondary limit')
                if name.lower() != provider:
                    period = f'{name} · {period}'
                row = Gtk.Box(spacing=12)
                period_label = copy(period)
                durations.add_widget(period_label)
                row.append(period_label)
                meter = Gtk.ProgressBar(hexpand=True, valign=Gtk.Align.CENTER, fraction=left / 100)
                meter.add_css_class('config-meter')
                if left < 15:
                    meter.add_css_class('low')
                row.append(meter)
                row.append(copy(tr('{left}% remaining').format(left=f'{round(left, 1):g}'), 'crystal-caption'))
                if window.get('resetsAt'):
                    try:
                        when = datetime.fromtimestamp(window['resetsAt']).strftime('%x %H:%M')
                    except (ValueError, TypeError, OSError, OverflowError):
                        pass
                    else:
                        row.append(copy(tr('Resets: {time}').format(time=when)))
                card.append(row)
                has_meter = True
            credits = mapping(bucket.get('credits'))
            if credits.get('unlimited'):
                details.append(tr('Unlimited credits'))
            elif credits.get('balance') is not None:
                details.append(tr('Credits: {balance}').format(balance=credits['balance']))
        tokens = mapping(mapping(data.get('usage')).get('summary')).get('lifetimeTokens')
        if tokens is not None:
            details.append(tr('Total tokens used: {tokens}').format(tokens=tokens))
        if details:
            card.append(copy('  ·  '.join(details)))
        elif not has_meter:
            card.append(copy(tr('Usage unavailable through the provider CLI.')))

    def logout(self, provider):
        dialog = Gtk.MessageDialog(transient_for=self.app.window, modal=True,
                                   text=tr('Sign out of {provider}?').format(provider=provider.capitalize()),
                                   secondary_text=tr('Other sessions using this account may also be signed out.'))
        dialog.add_button(tr('Cancel'), Gtk.ResponseType.CANCEL)
        dialog.add_button(tr('Sign out'), Gtk.ResponseType.OK)
        def response(dialog, answer):
            dialog.destroy()
            if answer == Gtk.ResponseType.OK:
                self.job(lambda: subprocess.run(provider_command(provider, 'logout'), check=True,
                                                capture_output=True, timeout=20), lambda _: self.refresh())
        dialog.connect('response', response)
        dialog.present()

    def chooser(self, title, action, callback):
        dialog = Gtk.FileChooserNative(title=tr(title), transient_for=self.app.window,
                                       action=action, accept_label=tr('Choose'), cancel_label=tr('Cancel'))
        if action == Gtk.FileChooserAction.OPEN:
            file_filter = Gtk.FileFilter()
            file_filter.set_name('GGUF')
            file_filter.add_pattern('*.gguf')
            dialog.add_filter(file_filter)
        def response(dialog, answer):
            selected = dialog.get_file()
            dialog.destroy()
            if answer == Gtk.ResponseType.ACCEPT and selected and selected.get_path():
                callback(selected.get_path())
        dialog.connect('response', response)
        dialog.show()
