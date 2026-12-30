"""Local Models in InfinityConfig. Only one transfer or mutation at a time."""
from pathlib import Path
import threading

from gi.repository import GLib, Gtk

import config_ai_download as hub
import config_ai_cleanup as cleanup
import config_ai_models as models
import launcher_permissions as permissions
import launcher_engines as engines
from config_ai import model_parameters
from config_ai_i18n import tr
from config_ai_page import AiPage, button
from config_design_widgets import copy, row_title, section
from launcher_backend import active_local_model, ollama_binary
from launcher_surface import CONTENT_INSET


def column(spacing=8):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)


def card():
    box = column()
    box.add_css_class('infinity-row')
    return box


def primary(title, callback):
    widget = button(title, callback)
    widget.add_css_class('config-primary')
    return widget


def clear(box):
    while child := box.get_first_child():
        box.remove(child)


class ModelsPage:
    def __init__(self, app, nav, group, compact=False):
        self.app, self.compact = app, compact
        self.alive, self.busy = True, False
        self.items, self.current = [], None
        self.memory = None
        self.tab = Gtk.ToggleButton(hexpand=True)
        self.tab.set_group(group)
        self.tab.add_css_class('infinity-tab')
        title = Gtk.Box(spacing=8)
        title.append(Gtk.Image.new_from_icon_name('computer-symbolic'))
        title.append(Gtk.Label(label=tr('Local Models')))
        self.tab.set_child(title)
        nav.append(self.tab)
        self.tab.connect('toggled', app._select_tab, 'Local Models')
        self.tab.connect('toggled', self.opened)
        page = column(10)
        page.add_css_class('config-tools')
        page.add_css_class('models-page')
        for side in ('start', 'end'):
            getattr(page, 'set_margin_' + side)(CONTENT_INSET)
        page.set_margin_bottom(12)
        scroller = self.scroller = Gtk.ScrolledWindow(vexpand=True)
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_child(page)
        app.stack.add_named(scroller, 'Local Models')
        self.views = Gtk.Box(spacing=4)
        self.mine, self.center = [Gtk.ToggleButton(label=tr(t)) for t in ('My Models', 'Download Center')]
        self.center.set_group(self.mine)
        self.mine.set_active(True)
        for tab in (self.mine, self.center):
            tab.add_css_class('infinity-tab')
            tab.connect('toggled', self.opened)
            self.views.append(tab)
        page.append(self.views)
        self.feedback = column()
        self.feedback.set_visible(False)
        page.append(self.feedback)
        self.body = column(9)
        page.append(self.body)

    def opened(self, tab):
        if tab.get_active() and not self.busy:
            self.refresh()

    def status(self, value):
        clear(self.feedback)
        self.feedback.set_visible(bool(value))
        if value:
            self.feedback.append(copy(value))

    def job(self, work, done, message='Working…', error=None, transfer=False, refresh_center=False):
        if self.busy:
            return
        self.busy = True
        self.views.set_sensitive(False)
        self.body.set_sensitive(False)
        self.status(tr(message))
        self.scroller.get_vadjustment().set_value(0)
        if transfer:
            self.stop = threading.Event()
            self.cancelled = False
            self.progress = Gtk.ProgressBar()
            self.progress.add_css_class('config-meter')
            self.details = copy('')
            def pause(cancel=False):
                self.cancelled = cancel
                self.stop.set()
                self.cancel.set_sensitive(False)
                self.pause.set_sensitive(False)
                self.pause.set_label(tr('Pausing…'))
            self.pause = button('Pause', pause)
            self.cancel = button('Cancel', lambda: pause(True))
            row = Gtk.Box(spacing=12)
            self.details.set_hexpand(True)
            row.append(self.details)
            row.append(self.pause)
            row.append(self.cancel)
            self.feedback.append(row)
            self.feedback.append(self.progress)

        def finish(result=None, failure=None):
            self.busy = False
            if not self.alive:
                return False
            self.views.set_sensitive(True)
            self.body.set_sensitive(True)
            self.status('')
            if failure:
                if transfer or refresh_center:
                    self.show_center()
                self.status(tr(failure))
            else:
                done(result)
            return False

        def worker():
            try:
                result = work()
            except hub.Paused:
                GLib.idle_add(finish, None, 'Download cancelled.' if self.cancelled else 'Paused. You can resume this download later.')
            except Exception as exc:
                reason = error or 'Operation failed. Check the provider or local service and try again.'
                if isinstance(exc, engines.UnsupportedModel):
                    reason = 'llama.cpp needs a readable single-file text GGUF. Choose another model or use Ollama.'
                if isinstance(exc, engines.MissingRunner):
                    reason = 'llama-server is missing. Update the local runtime or install llama-server.'
                if transfer and isinstance(exc, (PermissionError, FileNotFoundError)):
                    reason = 'Download folder unavailable. Reconnect the drive or choose another folder.'
                if isinstance(exc, OSError) and exc.errno == 28:
                    reason = 'Not enough free disk space.'
                GLib.idle_add(finish, None, reason)
            else:
                GLib.idle_add(finish, result)
        threading.Thread(target=worker, daemon=True).start()

    def refresh(self, message=''):
        clear(self.body)

        def read():
            items = None
            try:
                cleanup.try_cleanup()
                items = models.inventory()
            except (OSError, KeyError, ValueError, RuntimeError):
                pass
            return items, models.storage(), self.memory or hub.memory()

        def render(data):
            items, self.storage, self.memory = data
            self.items = items or []
            self.current = next((i for i in self.items if i['active']), None)
            if self.center.get_active():
                self.show_center()
            else:
                self.show_mine(items is None)
            self.status(tr(message))
        self.job(read, render, 'Loading…')

    def row(self, title, detail, actions, icon='infinity-ai'):
        box = card()
        row = row_title(title, icon, copy(detail))
        box.append(row)
        tools = Gtk.Box(spacing=6, valign=Gtk.Align.CENTER, halign=Gtk.Align.END)
        for action in actions:
            tools.append(action)
        (box if self.compact else row).append(tools)
        return box

    def change(self, work, message='Saved. New settings apply to new AI sessions.', error=None):
        self.job(work, lambda _: self.refresh(message), error=error)

    def engine_row(self):
        current = engines.selected()
        picker = Gtk.DropDown.new_from_strings(list(engines.ENGINES.values()))
        picker.set_selected(list(engines.ENGINES).index(current))
        picker.update_property([Gtk.AccessibleProperty.LABEL], [tr('Inference engine')])
        def changed(widget, _):
            choice = list(engines.ENGINES)[widget.get_selected()]
            if choice == current:
                return
            # Keep displaying the committed engine until the probe succeeds.
            widget.set_selected(list(engines.ENGINES).index(current))
            if choice == 'llamacpp':
                try:
                    engines.runner()
                except engines.MissingRunner:
                    self.offer_runtime()
                    return
            self.switch_engine(choice)
        picker.connect('notify::selected', changed)
        self.body.append(self.row(tr('Inference engine'),
                                  tr('Both engines share your models. Each keeps its own settings.'),
                                  [picker], 'computer-symbolic'))
        return current

    def switch_engine(self, choice):
        self.job(lambda: models.switch_engine(choice),
                 lambda _: self.refresh('Engine changed. Open tabs keep their current engine.'),
                 'Checking the engine…', 'Could not load this model with llama.cpp. Check memory and model compatibility.')

    def offer_runtime(self):
        dialog = Gtk.AlertDialog(message=tr('Install llama.cpp support?'),
            detail=tr('Update the Ollama runtime to get llama-server. This may restart Ollama and requires administrator approval.'),
            buttons=[tr('Cancel'), tr('Update runtime')], cancel_button=0, default_button=0)
        def respond(source, result):
            if source.choose_finish(result) == 1 and self.alive:
                self.job(models.update_runtime, lambda _: self.switch_engine('llamacpp'),
                         'Updating the local runtime…')
        dialog.choose(self.app.window, None, respond)

    def show_mine(self, offline):
        engine = self.engine_row()
        self.body.append(section(tr('Active model'), button('Refresh', self.refresh)))
        if self.current:
            item = self.current
            actions = [button('Settings', self.settings), primary('Open in Terminal', lambda m=item: self.launch(m))]
            self.body.append(self.row(item['title'], GLib.format_size(item['size']) + ' · ' + engines.ENGINES[engine], actions))
        else:
            actions = [primary('Find a model', lambda: self.center.set_active(True))]
            detail = 'Choose a download to use in InfinityTerminal.'
            if offline and (ollama_binary() or active_local_model()):
                detail = 'Ollama is unavailable. Start the service to see your downloads.'
                actions.insert(0, button('Repair', lambda: self.change(models.runtime)))
            elif active_local_model():
                detail = 'The selected model is missing. Choose another or deactivate it.'
                actions.insert(0, button('Deactivate', self.deactivate))
            self.body.append(self.row(tr('No active model'), tr(detail), actions))
        self.body.append(section(tr('Other downloads' if self.current else 'Downloads'), button('Import GGUF…', self.import_file)))
        for item in self.items:
            if not item['active']:
                remove = Gtk.Button(icon_name='user-trash-symbolic', tooltip_text=tr('Remove'))
                remove.connect('clicked', lambda _, m=item: self.confirm_remove(m))
                self.body.append(self.row(item['title'], GLib.format_size(item['size']),
                                          [button('Set active', lambda m=item: self.activate(m)),
                                           button('Open in Terminal', lambda m=item: self.launch(m)), remove]))
        self.body.append(section(tr('Launcher')))
        switch = Gtk.Switch(active=models.pinned(), valign=Gtk.Align.CENTER)
        switch.update_property([Gtk.AccessibleProperty.LABEL], [tr('Pin Infinity AI in InfinityTerminal')])
        switch.connect('state-set', self.pin)
        self.body.append(self.row(tr('Pin Infinity AI in InfinityTerminal'),
                                  tr('Start the active model in a pinned tab in new windows.'),
                                  [switch], 'utilities-terminal-symbolic'))
        self.body.append(self.row(tr('OpenCode permissions'),
                                  tr('Choose what OpenCode can do in new local AI tabs.'),
                                  [button('Manage', self.show_permissions)], 'security-high-symbolic'))
        path, free = self.storage
        if path and self.items:
            detail = path
            if free is not None:
                detail += ' · ' + tr('Free space: {size:.1f} GiB').format(size=free / 1024**3)
            self.body.append(self.row(tr('Model storage'), detail, [button('Change…', self.move)],
                                      'drive-harddisk-symbolic'))

    def show_permissions(self):
        clear(self.body)
        self.status('')
        self.scroller.get_vadjustment().set_value(0)
        self.body.append(section(tr('OpenCode permissions'), button('Cancel', self.refresh)))
        self.body.append(copy(tr('Saved rules apply to all local models, including new EDIT tabs.')))
        labels = {'edit': 'Edit files', 'bash': 'Run shell commands',
                  'external_directory': 'Access folders outside the project',
                  'webfetch': 'Fetch web pages', 'websearch': 'Search the web'}
        rules = permissions.read()
        selectors = {}
        box = card()
        for key in permissions.TOOLS:
            row = Gtk.Box(spacing=10)
            label = copy(tr(labels[key]))
            label.set_hexpand(True)
            selector = Gtk.DropDown.new_from_strings([tr('Ask'), tr('Allow'), tr('Deny')])
            selector.set_selected(permissions.ACTIONS.index(rules[key]))
            selector.update_property([Gtk.AccessibleProperty.LABEL], [tr(labels[key])])
            selectors[key] = selector
            row.append(label)
            row.append(selector)
            box.append(row)
        self.body.append(box)
        self.body.append(copy(tr('Shell commands can change files and access the network independently of other tool permissions.')))

        def ask_all():
            for selector in selectors.values():
                selector.set_selected(permissions.ACTIONS.index('ask'))

        def save():
            values = {key: permissions.ACTIONS[selector.get_selected()] for key, selector in selectors.items()}
            self.change(lambda: permissions.save(values), error='Could not save launcher settings.')

        controls = Gtk.Box(spacing=8)
        controls.append(button('Ask for everything', ask_all))
        controls.append(primary('Save permissions', save))
        self.body.append(controls)

    def pin(self, widget, active):
        try:
            models.pin(active)
        except OSError:
            self.status(tr('Could not save launcher settings.'))
            widget.set_active(widget.get_state())
            return True
        return False

    def launch(self, item):
        self.job(lambda: models.launch(item), lambda _: None, 'Loading…',
                 error='Could not open this model in InfinityTerminal. Check the engine and OpenCode.')

    def deactivate(self):
        self.change(models.deactivate, 'Deactivated. Downloaded files are kept.')

    def activate(self, item):
        self.change(lambda: models.activate(item), error='Could not start this model. Check the engine and OpenCode.')

    def confirm_remove(self, item):
        dialog = Gtk.AlertDialog(message=tr('Remove {name}?').format(name=item['title']),
                                 detail=tr('This removes the model and its saved variants from Ollama for all users.'),
                                 buttons=[tr('Cancel'), tr('Remove')], cancel_button=0, default_button=0)
        def respond(source, result):
            if source.choose_finish(result) == 1 and self.alive:
                self.change(lambda: models.remove(item), 'Model removed.',
                            'Could not remove this model. Close sessions using it and refresh.')
        dialog.choose(self.app.window, None, respond)

    def settings(self):
        item = self.current
        if engines.selected() == 'llamacpp':
            self.job(lambda: engines.settings(engines.weights(item['name'])), self.show_settings, 'Loading…')
        else:
            self.job(lambda: model_parameters(item['name']), self.show_settings, 'Loading…')

    def show_settings(self, data):
        clear(self.body)
        llama = 'gpu' in data
        title = self.current['title'] + (' · llama.cpp' if llama else ' · Ollama')
        self.body.append(section(title, button('Cancel', self.refresh)))
        box = card()
        self.body.append(box)
        spins = []
        for title, key, low, high, step in (
            ('Context (tokens)', 'context', 512, 262144, 512),
            ('Maximum response (tokens)', 'output', 1, 262144, 256),
            ('Temperature', 'temperature', 0, 2, .1),
        ):
            row = Gtk.Box(spacing=10)
            label = copy(tr(title))
            label.set_hexpand(True)
            spin = Gtk.SpinButton.new_with_range(low, high, step)
            spin.set_value(data[key])
            spin.set_width_chars(8)
            spin.update_property([Gtk.AccessibleProperty.LABEL], [tr(title)])
            row.append(label)
            row.append(spin)
            box.append(row)
            spins.append(spin)
        cost = copy('')
        def update(*_args):
            context = spins[0].get_value_as_int()
            if context < 8192:
                cost.set_text(tr('Small contexts may not fit OpenCode instructions. Try 8192 tokens or more if supported.'))
            else:
                cost.set_text(tr('Context budget: {factor:.1f}× 4096 tokens. Actual RAM use depends on the model and cache.').format(factor=context / 4096))
        spins[0].connect('value-changed', update)
        update()
        box.append(cost)

        if llama:
            self.body.append(section(tr('Hardware')))
            hardware = card()
            self.body.append(hardware)
            threads = Gtk.SpinButton.new_with_range(0, 1024, 1)
            threads.set_width_chars(8)
            threads.set_value(data['threads'])
            gpu = Gtk.DropDown.new_from_strings([tr('Automatic'), tr('CPU only'), tr('All layers')])
            gpu.set_selected(engines.GPU_MODES.index(data['gpu']))
            for label, control in [('CPU threads (0 = automatic)', threads), ('GPU offload', gpu)]:
                row = Gtk.Box(spacing=10)
                text = copy(tr(label))
                text.set_hexpand(True)
                control.update_property([Gtk.AccessibleProperty.LABEL], [tr(label)])
                row.append(text)
                row.append(control)
                hardware.append(row)
            self.body.append(copy(tr('llama.cpp uses the GGUF chat template. GPU support depends on the installed runtime.')))

        def apply():
            context, output = (c.get_value_as_int() for c in spins[:2])
            temperature = spins[2].get_value()
            if output > context:
                self.status(tr('Response length must not exceed context size.'))
                return
            if llama:
                options = dict(context=context, output=output, temperature=temperature,
                               threads=threads.get_value_as_int(), gpu=engines.GPU_MODES[gpu.get_selected()])
                self.job(lambda: models.tune_llama(self.current, options),
                         lambda _: self.refresh('Saved. New settings apply to new AI sessions.'),
                         'Checking the engine…',
                         'Could not load this model with llama.cpp. Check memory and model compatibility.')
            else:
                self.change(lambda: models.tune(self.current, context, output, temperature))
        controls = Gtk.Box(spacing=8)
        controls.append(button('Deactivate', self.deactivate))
        controls.append(primary('Apply model settings', apply))
        self.body.append(controls)

    def import_file(self):
        AiPage.chooser(self, 'Choose a GGUF model', Gtk.FileChooserAction.OPEN,
                       lambda path: self.change(lambda: models.add(path), 'Imported. Select Set active to use it.'))

    def move(self):
        def choose(source, result):
            if source.choose_finish(result) == 1:
                AiPage.chooser(self, 'Choose an empty folder accessible to the Ollama service.',
                               Gtk.FileChooserAction.SELECT_FOLDER, lambda path: self.change(
                                   lambda: models.move_storage(path),
                                   'Model storage changed. Your active model and settings are unchanged.',
                                   'Could not change storage. Check disk space, folder permissions and Ollama.'))
        dialog = Gtk.AlertDialog(message=tr('Copy models to another folder…'),
                                 detail=tr('Finish any prompts first. Copying all models restarts Ollama and interrupts requests. The originals are kept. Administrator authentication is required.'),
                                 buttons=[tr('Cancel'), tr('Choose')], cancel_button=0)
        dialog.choose(self.app.window, None, choose)

    def change_folder(self):
        AiPage.chooser(self, 'Choose a download folder', Gtk.FileChooserAction.SELECT_FOLDER,
                       self.save_folder)

    def save_folder(self, location):
        try:
            hub.set_folder(location)
        except (ValueError, OSError):
            self.status(tr('Choose a writable local folder.'))
            return
        self.status(tr('Folder saved. Paused downloads keep their original folder.'))
        self.show_center()

    def show_center(self):
        clear(self.body)
        folder = hub.folder()
        actions = [button('Change…', self.change_folder)]
        if folder:
            actions.insert(0, button('Reset', lambda: self.save_folder('')))
        detail = (folder + ' · ' + tr('Keep GGUF files after import.') if folder
                  else tr('Temporary cache. Files are cleared after import.'))
        self.body.append(self.row(tr('Download folder'), detail, actions, 'folder-download-symbolic'))
        for item in hub.paused():
            self.body.append(self.row(item.name, f'{item.offset / item.size:.0%} · {GLib.format_size(item.size)} · {item.path.parent}',
                [button('Resume', lambda f=item: self.start(f)), button('Discard', lambda f=item: self.discard(f))]))
        row = Gtk.Box(spacing=8)
        self.query = Gtk.SearchEntry(placeholder_text=tr('Search Hugging Face'), hexpand=True)
        self.query.add_css_class('model-search')
        self.query.connect('stop-search', lambda _: self.query.set_text(''))
        self.query.connect('search-changed', self.reset_search)
        self.query.connect('activate', lambda _: self.search())
        row.append(self.query)
        row.append(button('Search', self.search))
        self.body.append(row)
        ram, gpu = self.memory
        detail = f'{ram:.1f} GiB RAM' + (f' · {gpu:.1f} GiB VRAM' if gpu else '')
        self.body.append(copy(detail + ' · ' + tr('Memory estimates depend on context size.')))
        if not self.items:
            self.body.append(copy(tr('First use sets up Ollama and OpenCode. Administrator authentication may be required.')))
        self.results = column()
        self.body.append(self.results)
        self.repositories(hub.search(''))

    def reset_search(self, entry):
        if not self.busy and not entry.get_text().strip():
            self.repositories(hub.search(''))

    def search(self):
        query = self.query.get_text()
        self.job(lambda: hub.search(query), self.repositories, 'Loading…',
                 'Could not reach Hugging Face. Check your connection and try again.')

    def repositories(self, repos):
        clear(self.results)
        self.results.append(section(tr('Hugging Face results' if self.query.get_text().strip() else 'Featured models')))
        if not repos:
            self.results.append(copy(tr('No public GGUF models found.')))
        for repo in repos:
            detail = repo.split('/')[0] + ' · GGUF'
            ram = hub.RAM_GIB.get(repo)
            if ram:
                detail += f' · {ram} GiB RAM'
                if max(self.memory) < ram * .9:
                    detail += ' · ' + tr('Above device memory estimate')
            self.results.append(self.row(repo.split('/')[1], detail,
                                         [button('View files', lambda r=repo: self.browse(r))]))

    def browse(self, repo):
        self.job(lambda: hub.files(repo), lambda items: self.show_files(repo, items), 'Loading…',
                 'Could not reach Hugging Face. Check your connection and try again.')

    def show_files(self, repo, items):
        clear(self.results)
        self.results.append(section(repo, button('Back', self.search)))
        best = hub.recommended(items, self.memory)
        if not items:
            self.results.append(copy(tr('No supported single-file GGUF downloads.')))
        if best:
            items = [best] + [i for i in items if i != best]
        self.results.append(copy(tr('Ollama must support the model architecture. Allow space for both the download and import.')))
        for item in items:
            detail = GLib.format_size(item.size)
            if item == best:
                detail += ' · ' + tr('Recommended for this device')
            if models.downloaded(item, self.items):
                actions = [button('My Models', lambda: self.mine.set_active(True))]
                detail += ' · ' + tr('Downloaded')
            else:
                actions = [primary('Resume' if item.offset else 'Download', lambda f=item: self.start(f))]
            self.results.append(self.row(item.name, detail, actions, 'text-x-generic-symbolic'))

    def discard(self, item):
        try:
            item.discard()
        except OSError:
            self.status(tr('Download folder unavailable. Reconnect the drive or choose another folder.'))
            return
        self.show_center()

    def start(self, item):
        # The transfer and import use the same path even after a folder change.
        def report(done, total, speed):
            def render():
                self.progress.set_fraction(done / total)
                text = f'{done / total:.1%} · {GLib.format_size(done)} / {GLib.format_size(total)}'
                if speed:
                    seconds = int((total - done) / speed)
                    eta = f'{seconds // 3600:d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}'
                    text += f' · {GLib.format_size(int(speed))}/s · ' + tr('{time} left').format(time=eta)
                else:
                    text += ' · ' + tr('Verifying…')
                self.details.set_text(text)
                return False
            GLib.idle_add(render)

        def transfer():
            path, free = models.storage()
            item.prepare()
            if free is not None:
                need = item.size
                if Path(path).stat().st_dev == item.path.parent.stat().st_dev:
                    need += item.size - item.offset
                if need > free:
                    raise OSError(28, 'Not enough space')
            try:
                hub.download(item, self.stop, report)
            except Exception:
                if self.cancelled:
                    item.discard()
                    raise hub.Paused()
                raise

        def downloaded(_):
            # Handle any final Pause/Cancel click on the GTK thread before
            # starting the irreversible import and removing the transfer UI.
            if self.stop.is_set():
                if self.cancelled:
                    self.discard(item)
                else:
                    self.show_center()
                    self.status(tr('Paused. You can resume this download later.'))
                return
            self.job(lambda: models.add(item.path, item), lambda _: self.mine.set_active(True),
                     'Importing into Ollama…', failure, refresh_center=True)

        failure = 'Download or import failed. Check your connection and Ollama compatibility.'
        self.job(transfer, downloaded, item.name, failure, transfer=True)
