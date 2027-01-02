"""Local Models in InfinityConfig. One background transfer, serialized library changes."""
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


class Choices(Gtk.Box):
    """A keyboard-navigable single choice for two or three short labels."""
    def __init__(self, title, labels, selected, changed=None):
        super().__init__(homogeneous=True, spacing=2, valign=Gtk.Align.CENTER)
        self.add_css_class('model-choices')
        self.update_property([Gtk.AccessibleProperty.LABEL], [tr(title)])
        self.buttons = []
        for label in labels:
            option = Gtk.ToggleButton(label=tr(label))
            if self.buttons:
                option.set_group(self.buttons[0])
            self.buttons.append(option)
            self.append(option)
        self.set_selected(selected)
        if changed:
            for index, option in enumerate(self.buttons):
                option.connect('toggled', lambda widget, i=index: changed(self, i) if widget.get_active() else None)

    def set_selected(self, index):
        self.buttons[index].set_active(True)

    def get_selected(self):
        return next(i for i, button in enumerate(self.buttons) if button.get_active())


def background(work, finish):
    def worker():
        try:
            result = work()
        except Exception as exc:
            GLib.idle_add(finish, None, exc)
        else:
            GLib.idle_add(finish, result, None)
    threading.Thread(target=worker, daemon=True).start()


class ModelsPage:
    def __init__(self, app, nav, group, compact=False):
        self.app, self.compact = app, compact
        self.alive, self.working, self.editing = True, False, False
        self.transfer = self.pending_import = None
        self.partial_digests = set()
        self.timer, self.generation, self.polling = 0, 0, False
        self.items, self.current = [], None
        self.memory = self.file_view = self.snapshot = None
        self.storage = ('', None)
        self.tab = Gtk.ToggleButton(hexpand=True)
        self.tab.set_group(group)
        self.tab.add_css_class('infinity-tab')
        title = Gtk.Box(spacing=8)
        self.nav_icon = Gtk.Image.new_from_icon_name('computer-symbolic')
        self.nav_spinner = Gtk.Spinner(visible=False)
        title.append(self.nav_icon)
        title.append(self.nav_spinner)
        title.append(Gtk.Label(label=tr('Local models')))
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
        app.stack.add_named(page, 'Local Models')
        self.views = Gtk.Box(spacing=4)
        self.mine, self.center = Gtk.ToggleButton(), Gtk.ToggleButton()
        self.center.set_group(self.mine)
        self.mine.set_active(True)
        self.spinner = Gtk.Spinner(visible=False)
        self.activity = Gtk.Label(visible=False)
        self.new = Gtk.Label(label=tr('New'), visible=False, valign=Gtk.Align.CENTER)
        self.new.add_css_class('config-badge')
        for tab, text, badges in ((self.mine, 'My Models', [self.new]),
                                  (self.center, 'Download Center', [self.spinner, self.activity])):
            box = Gtk.Box(spacing=7)
            box.append(Gtk.Label(label=tr(text)))
            for badge in badges:
                box.append(badge)
            tab.set_child(box)
            tab.add_css_class('infinity-tab')
            tab.connect('toggled', self.opened)
            self.views.append(tab)
        page.append(self.views)
        self.feedback = column()
        self.feedback.set_visible(False)
        page.append(self.feedback)
        # Keep each view mounted so switching preserves searches, edits and scroll.
        self.body, self.catalog = column(9), column(9)
        self.transfer_panel = column()
        self.transfer_panel.set_visible(False)
        self.scroller = Gtk.ScrolledWindow(vexpand=True)
        self.center_scroll = Gtk.ScrolledWindow(vexpand=True, visible=False)
        for scroller, child in ((self.scroller, self.body), (self.center_scroll, self.catalog)):
            scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            scroller.set_child(child)
        page.append(self.scroller)
        page.append(self.transfer_panel)
        page.append(self.center_scroll)

    @property
    def busy(self):
        # The window close guard must still protect a background transfer.
        return self.working or self.transfer is not None

    def close(self):
        self.alive = False
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0

    def opened(self, tab):
        if tab is self.tab:
            if not tab.get_active():
                if self.timer:
                    GLib.source_remove(self.timer)
                    self.timer = 0
                return
            self.timer = GLib.timeout_add_seconds(4, self.poll)
            if self.memory is None:
                self.refresh()
            else:
                self.poll()
            return
        if not tab.get_active():
            return
        mine = tab is self.mine
        self.scroller.set_visible(mine)
        self.center_scroll.set_visible(not mine)
        self.transfer_panel.set_visible(not mine and self.transfer_panel.get_first_child() is not None)
        if mine:
            self.new.set_visible(False)
            self.poll()
        elif self.transfer is None:
            self.activity.set_visible(False)

    def status(self, value):
        clear(self.feedback)
        self.feedback.set_visible(bool(value))
        if value:
            self.feedback.append(copy(value))

    def job(self, work, done, message='Working…', error=None, on_error=None):
        if self.working:
            return
        self.generation += 1
        self.working = True
        self.body.set_sensitive(False)
        self.catalog.set_sensitive(False)
        if message:
            self.status(tr(message))
            if self.mine.get_active():
                self.scroller.get_vadjustment().set_value(0)

        def finish(result, exc):
            if not self.alive:
                return
            self.working = False
            self.body.set_sensitive(True)
            self.catalog.set_sensitive(True)
            if message:
                self.status('')
            if exc and on_error:
                on_error(exc)
            elif exc:
                reason = error or 'Operation failed. Check the provider or local service and try again.'
                if isinstance(exc, engines.UnsupportedModel):
                    reason = 'llama.cpp needs a readable single-file text GGUF. Choose another model or use Ollama.'
                if isinstance(exc, engines.MissingRunner):
                    reason = 'llama-server is missing. Update the local runtime or install llama-server.'
                if isinstance(exc, OSError) and exc.errno == 28:
                    reason = 'Not enough free disk space.'
                self.status(tr(reason))
            else:
                done(result)
            if self.pending_import and not self.working:
                self.begin_import()
        background(work, finish)

    @staticmethod
    def read_inventory():
        try:
            items = models.inventory()
        except (OSError, KeyError, ValueError, RuntimeError):
            items = None
        return items, engines.selected(), models.pinned(), active_local_model()

    def render_inventory(self, snapshot):
        self.snapshot = snapshot
        items = snapshot[0]
        self.items = items or []
        if not self.editing:
            self.current = next((i for i in self.items if i['active']), None)
            clear(self.body)
            self.show_mine(items is None)
        if self.catalog.get_first_child() is None:
            self.show_center()
        else:
            self.update_downloads()

    def poll(self):
        # Refresh quietly. A response from before a mutation must not win.
        if not self.alive:
            return False
        if not self.tab.get_active() or self.working or self.polling or self.memory is None:
            return True
        self.polling = True
        generation = self.generation

        def finish(snapshot, exc):
            self.polling = False
            if (self.alive and not exc and generation == self.generation
                    and snapshot != self.snapshot and self.tab.get_active()):
                self.render_inventory(snapshot)
        background(self.read_inventory, finish)
        return True

    def refresh(self, message=''):
        def read():
            cleanup.try_cleanup()
            return self.read_inventory(), models.storage(), self.memory or hub.memory()

        def render(data):
            snapshot, self.storage, self.memory = data
            self.editing = False
            self.render_inventory(snapshot)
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

        def changed(widget, index):
            choice = list(engines.ENGINES)[index]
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

        picker = Choices('Inference engine', engines.ENGINES.values(),
                         list(engines.ENGINES).index(current), changed)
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
        self.body.append(section(tr('Active model')))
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
        self.import_button = button('Import GGUF…', self.import_file)
        self.import_button.set_sensitive(self.transfer is None)
        self.body.append(section(tr('Other downloads' if self.current else 'Downloads'), self.import_button))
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
            self.move_button = button('Change…', self.move)
            self.move_button.set_sensitive(self.transfer is None)
            self.body.append(self.row(tr('Model storage'), detail, [self.move_button],
                                      'drive-harddisk-symbolic'))

    def show_permissions(self):
        self.editing = True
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
            selector = Choices(labels[key], ('Ask', 'Allow', 'Deny'), permissions.ACTIONS.index(rules[key]))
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
                            'Could not remove this model. Close sessions using it and try again.')
        dialog.choose(self.app.window, None, respond)

    def settings(self):
        item = self.current
        if engines.selected() == 'llamacpp':
            self.job(lambda: engines.settings(engines.weights(item['name'])), self.show_settings, 'Loading…')
        else:
            self.job(lambda: model_parameters(item['name']), self.show_settings, 'Loading…')

    def show_settings(self, data):
        self.editing = True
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
            gpu = Choices('GPU offload', ('Automatic', 'CPU only', 'All layers'),
                          engines.GPU_MODES.index(data['gpu']))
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
        clear(self.catalog)
        folder = hub.folder()
        actions = [button('Change…', self.change_folder)]
        if folder:
            actions.insert(0, button('Reset', lambda: self.save_folder('')))
        detail = (folder + ' · ' + tr('Keep GGUF files after import.') if folder
                  else tr('Temporary cache. Files are cleared after import.'))
        self.catalog.append(self.row(tr('Download folder'), detail, actions, 'folder-download-symbolic'))
        self.partials = column()
        self.catalog.append(self.partials)
        row = Gtk.Box(spacing=8)
        self.query = Gtk.SearchEntry(placeholder_text=tr('Search Hugging Face'), hexpand=True)
        self.query.add_css_class('model-search')
        self.query.connect('stop-search', lambda _: self.query.set_text(''))
        self.query.connect('search-changed', self.reset_search)
        self.query.connect('activate', lambda _: self.search())
        row.append(self.query)
        row.append(button('Search', self.search))
        self.catalog.append(row)
        ram, gpu = self.memory
        detail = f'{ram:.1f} GiB RAM' + (f' · {gpu:.1f} GiB VRAM' if gpu else '')
        self.catalog.append(copy(detail + ' · ' + tr('Memory estimates depend on context size.')))
        self.setup_hint = copy(tr('First use sets up Ollama and OpenCode. Administrator authentication may be required.'))
        self.catalog.append(self.setup_hint)
        self.results = column()
        self.catalog.append(self.results)
        self.repositories(hub.search(''))
        self.update_downloads()

    def update_downloads(self):
        self.setup_hint.set_visible(not self.items)
        clear(self.partials)
        self.partial_digests.clear()
        for item in hub.paused():
            if self.transfer and item.digest == self.transfer.digest:
                continue
            self.partial_digests.add(item.digest)
            resume = button('Resume', lambda f=item: self.start(f))
            resume.set_sensitive(self.transfer is None)
            self.partials.append(self.row(item.name,
                f'{item.offset / item.size:.0%} · {GLib.format_size(item.size)} · {item.path.parent}',
                [resume, button('Discard', lambda f=item: self.discard(f))]))
        self.partials.set_visible(self.partials.get_first_child() is not None)
        if self.file_view:
            self.show_files(*self.file_view)

    def reset_search(self, entry):
        if entry is self.query and not self.working and not entry.get_text().strip():
            self.repositories(hub.search(''))

    def search(self):
        query = self.query.get_text()
        self.job(lambda: hub.search(query), self.repositories, 'Loading…',
                 'Could not reach Hugging Face. Check your connection and try again.')

    def repositories(self, repos):
        self.file_view = None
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
        self.file_view = (repo, items)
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
            if item.digest in self.partial_digests or (self.transfer and item.digest == self.transfer.digest):
                continue
            if models.downloaded(item, self.items):
                actions = [button('My Models', lambda: self.mine.set_active(True))]
                detail += ' · ' + tr('Downloaded')
            else:
                download = primary('Resume' if item.offset else 'Download', lambda f=item: self.start(f))
                download.set_sensitive(self.transfer is None)
                actions = [download]
            self.results.append(self.row(item.name, detail, actions, 'text-x-generic-symbolic'))

    def discard(self, item):
        try:
            item.discard()
        except OSError:
            self.status(tr('Download folder unavailable. Reconnect the drive or choose another folder.'))
            return
        self.update_downloads()

    def activity_changed(self, active):
        for spinner in (self.spinner, self.nav_spinner):
            spinner.set_visible(active)
            spinner.set_spinning(active)
        self.nav_icon.set_visible(not active)
        self.activity.set_visible(active)
        for action in (getattr(self, 'import_button', None), getattr(self, 'move_button', None)):
            if action:
                action.set_sensitive(not active)
        self.update_downloads()

    def start(self, item):
        if self.busy:
            return
        self.transfer = item
        self.stop = threading.Event()
        self.cancelled = False
        self.activity.set_tooltip_text(item.name)
        self.activity.set_text(f'{item.offset / item.size:.0%}')
        self.activity_changed(True)
        clear(self.transfer_panel)
        self.transfer_panel.set_visible(self.center.get_active())
        box = card()
        self.transfer_panel.append(box)
        self.progress = Gtk.ProgressBar()
        self.progress.add_css_class('config-meter')
        self.progress.set_fraction(item.offset / item.size)
        self.details = copy(tr('Connecting…'))

        def pause(cancel=False):
            self.cancelled = cancel
            self.stop.set()
            self.pause.set_sensitive(False)
            self.cancel.set_sensitive(False)
            self.details.set_text(tr('Cancelling…' if cancel else 'Pausing…'))

        self.pause = button('Pause', pause)
        self.cancel = button('Cancel', lambda: pause(True))
        row = Gtk.Box(spacing=8)
        labels = column(3)
        labels.set_hexpand(True)
        labels.append(copy(item.name, 'infinity-setting-name'))
        labels.append(self.details)
        row.append(labels)
        row.append(self.pause)
        row.append(self.cancel)
        box.append(row)
        box.append(self.progress)

        def report(done, total, speed):
            def render():
                if not self.alive or self.transfer is not item or self.stop.is_set():
                    return
                self.progress.set_fraction(done / total)
                self.activity.set_text(f'{done / total:.0%}' if speed else tr('Verifying…'))
                text = f'{done / total:.1%} · {GLib.format_size(done)} / {GLib.format_size(total)}'
                if speed:
                    seconds = int((total - done) / speed)
                    eta = f'{seconds // 3600:d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}'
                    text += f' · {GLib.format_size(int(speed))}/s · ' + tr('{time} left').format(time=eta)
                else:
                    text += ' · ' + tr('Verifying…')
                self.details.set_text(text)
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
            hub.download(item, self.stop, report)

        def downloaded(_, exc):
            if not self.alive:
                return
            if self.stop.is_set() or isinstance(exc, hub.Paused):
                if self.cancelled and item.manifest.exists():
                    try:
                        item.discard()
                    except OSError as error:
                        self.end_transfer(error)
                        return
                self.end_transfer(hub.Paused())
            elif exc:
                self.end_transfer(exc)
            else:
                # The user may be launching or tuning an existing model.
                # Serialize the Ollama import after that operation.
                self.pause.set_visible(False)
                self.cancel.set_visible(False)
                self.details.set_text(tr('Waiting to import…'))
                self.pending_import = item
                if not self.working:
                    self.begin_import()
        background(transfer, downloaded)

    def begin_import(self):
        item = self.pending_import
        self.pending_import = None
        self.activity.set_text(tr('Importing…'))
        self.details.set_text(tr('Importing into Ollama…'))

        def add():
            models.add(item.path, item)
            return self.read_inventory(), models.storage()

        def complete(result):
            snapshot, self.storage = result
            self.end_transfer()
            self.render_inventory(snapshot)
            self.new.set_visible(self.center.get_active())

        self.job(add, complete, '', on_error=self.end_transfer)

    def end_transfer(self, exc=None):
        self.transfer = None
        self.activity_changed(False)
        clear(self.transfer_panel)
        if exc:
            message = 'Download or import failed. Check your connection and Ollama compatibility.'
            if isinstance(exc, hub.Paused):
                message = 'Download cancelled.' if self.cancelled else 'Paused. You can resume this download later.'
            elif isinstance(exc, (PermissionError, FileNotFoundError)):
                message = 'Download folder unavailable. Reconnect the drive or choose another folder.'
            elif isinstance(exc, OSError) and exc.errno == 28:
                message = 'Not enough free disk space.'
            self.transfer_panel.append(copy(tr(message)))
            if not isinstance(exc, hub.Paused) and not self.center.get_active():
                self.activity.set_text(tr('Failed'))
                self.activity.set_tooltip_text(tr(message))
                self.activity.set_visible(True)
        self.transfer_panel.set_visible(bool(exc) and self.center.get_active())
