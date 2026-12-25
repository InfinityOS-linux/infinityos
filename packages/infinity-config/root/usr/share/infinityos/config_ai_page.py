"""Conditional AI page for InfinityConfig."""
from datetime import datetime
from pathlib import Path
import subprocess
import threading
import shutil
import math

from gi.repository import GLib, Gtk, Pango
from config_ai import (active_local_model, downloaded_local_models, selected_ai, provider_status,
                       provider_command, local_status, model_parameters, select_local, import_model)
from config_design_widgets import banner, copy, row_title, section
from config_ai_i18n import tr
import config_ai_access as access

STORAGE = '/usr/libexec/infinity-ai-storage'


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
        self.local_model = None
        self.has_downloads = False
        self.checking_downloads = False
        self.alive = True
        self.busy = False
        self.generation = 0
        self.tab = Gtk.ToggleButton(hexpand=True)
        tab_content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        tab_content.set_halign(Gtk.Align.CENTER)
        tab_content.append(Gtk.Image.new_from_icon_name('utilities-terminal-symbolic'))
        tab_content.append(Gtk.Label(label='AI'))
        self.tab.set_child(tab_content)
        self.tab.add_css_class('infinity-tab')
        self.tab.set_group(group)
        self.tab.connect('toggled', app._select_tab, 'AI')
        self.group = group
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

    def poll(self, check_downloads=True):
        try:
            selection = selected_ai()
            local_model = active_local_model() if 'local' in selection else None
        except OSError:
            return True
        if 'local' not in selection:
            if check_downloads and not self.checking_downloads:
                self.checking_downloads = True
                threading.Thread(target=self._check_downloads, daemon=True).start()
            if self.has_downloads:
                selection = (*selection, 'local')
        self.tab.set_visible(bool(selection))
        if not selection and self.tab.get_active():
            self.group.set_active(True)
        if (selection != self.selection or local_model != self.local_model) and not self.busy:
            self.selection = selection
            self.local_model = local_model
            self.refresh()
        return True

    def _check_downloads(self):
        try:
            available = bool(downloaded_local_models())
        except (OSError, ValueError, KeyError, RuntimeError):
            available = None
        GLib.idle_add(self._download_status, available)

    def _download_status(self, available):
        self.checking_downloads = False
        if self.alive and available is not None and available != self.has_downloads:
            self.has_downloads = available
            self.poll(check_downloads=False)
        return False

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

    def refresh(self, imported=None):
        if self.busy:
            return
        self.generation += 1
        generation = self.generation
        while self.page.get_first_child():
            self.page.remove(self.page.get_first_child())
        self.page.append(banner('ai', tr('Accounts and local models'),
                                tr('Check usage and choose how your models run.')))
        heading = 'Accounts' if any(p != 'local' for p in self.selection) else 'Local model'
        self.page.append(section(tr(heading), button('Refresh', self.refresh)))
        for provider in self.selection:
            if provider == 'local' and heading == 'Accounts':
                self.page.append(section(tr('Local model')))
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9)
            card.add_css_class('infinity-row')
            status = text(tr('Loading…'))
            if provider == 'local':
                card.append(status)
            else:
                card.append(row_title(provider.capitalize(), 'avatar-default-symbolic', status))
            self.page.append(card)
            threading.Thread(target=self.load, args=(provider, card, status, generation, imported), daemon=True).start()

    def load(self, provider, card, status, generation, imported):
        try:
            data = local_status() if provider == 'local' else provider_status(provider)
            if provider == 'local':
                try:
                    data['storage'] = subprocess.run([STORAGE, '--show'], check=True, capture_output=True,
                                                     text=True, timeout=10).stdout.strip()
                except (OSError, subprocess.SubprocessError):
                    data['storage'] = tr('Storage unavailable')
                try:
                    data['free_gib'] = shutil.disk_usage(data['storage']).free / (1024 ** 3)
                except OSError:
                    data['free_gib'] = None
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
            if provider == 'local':
                if data is None:
                    status.set_text(tr('Status unavailable. Check the connection and refresh.'))
                else:
                    card.remove(status)
                    self.local_controls(card, data, imported)
            else:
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

    def local_controls(self, card, data, imported):
        names = list(dict.fromkeys([data['model'], *data['models']]))
        dropdown = Gtk.DropDown.new_from_strings(names)
        active = data.get('active', data['model'])
        detail = (tr('Active model · {model}').format(model=active) if active else
                  tr('Downloaded models are available. Apply settings to select one.'))
        header = row_title('Ollama', 'computer-symbolic', copy(detail))
        header.append(button('Import GGUF…', self.choose_model))
        card.append(header)
        row = Gtk.Box(spacing=12)
        row.append(copy(tr('Model')))
        dropdown.set_hexpand(True)
        row.append(dropdown)
        card.append(row)
        controls = []
        fields = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        card.append(fields)
        for title, key, low, high, step in (
            ('Context (tokens)', 'context', 512, 262144, 512),
            ('Maximum response (tokens)', 'output', 1, 262144, 256),
            ('Temperature', 'temperature', 0, 2, 0.1),
        ):
            row = Gtk.Box(spacing=10)
            caption = copy(tr(title))
            caption.set_hexpand(True)
            row.append(caption)
            spin = Gtk.SpinButton.new_with_range(low, high, step)
            spin.set_value(data[key])
            spin.set_width_chars(8)
            row.append(spin)
            fields.append(row)
            controls.append(spin)
        def apply():
            context, output = (c.get_value_as_int() for c in controls[:2])
            if output > context:
                self.app.status.set_text(tr('Response length must not exceed context size.'))
                return
            model = names[dropdown.get_selected()]
            temperature = controls[2].get_value()
            self.job(lambda: select_local(model, context, output, temperature), lambda _: self.refresh())
        context_cost = copy('')
        def update_cost(*_args):
            context_cost.set_text(tr('Context budget: {factor:.1f}× 4096 tokens. Actual RAM use depends on the model and cache.').format(factor=controls[0].get_value() / 4096))
        controls[0].connect('value-changed', update_cost)
        update_cost()
        fields.append(context_cost)
        submit = button('Apply model settings', apply)
        submit.add_css_class('config-primary')
        submit.set_halign(Gtk.Align.END)
        card.append(submit)

        # A previous model lookup may finish after a second selection or a refresh.
        request = 0
        def changed(*_args):
            nonlocal request
            request += 1
            token, generation = request, self.generation
            model = names[dropdown.get_selected()]
            fields.set_sensitive(False)
            submit.set_sensitive(False)
            context_cost.set_text(tr('Loading…'))

            def loaded(values):
                if token != request or generation != self.generation:
                    return False
                if values is None:
                    context_cost.set_text(tr('Status unavailable. Check the connection and refresh.'))
                    return False
                for field, key in zip(controls, ('context', 'output', 'temperature')):
                    field.set_value(values[key])
                update_cost()
                fields.set_sensitive(True)
                submit.set_sensitive(True)
                return False

            def fetch():
                try:
                    values = model_parameters(model)
                except Exception:
                    values = None
                GLib.idle_add(loaded, values)
            threading.Thread(target=fetch, daemon=True).start()

        dropdown.connect('notify::selected', changed)
        if imported in names:
            dropdown.set_selected(names.index(imported))
        card.append(Gtk.Separator())
        storage = row_title(tr('Model storage'), 'drive-harddisk-symbolic', copy(data['storage']))
        if data.get('free_gib') is not None:
            storage.append(copy(tr('Free space: {size:.1f} GiB').format(size=data['free_gib'])))
        card.append(storage)
        card.append(copy(tr('Copies all models and restarts Ollama. Old files are kept. Administrator authentication is required.')))
        move = button('Copy models to another folder…', self.choose_storage)
        move.set_halign(Gtk.Align.END)
        card.append(move)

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

    def choose_model(self):
        self.chooser('Choose a GGUF model', Gtk.FileChooserAction.OPEN,
                     lambda path: self.job(lambda: import_model(path), self.refresh))

    def choose_storage(self):
        self.chooser('Choose an empty folder accessible to the Ollama service.', Gtk.FileChooserAction.SELECT_FOLDER,
                     lambda path: self.job(lambda: subprocess.run(['pkexec', STORAGE, path], check=True,
                                                                  capture_output=True, timeout=3700), lambda _: self.refresh()))
