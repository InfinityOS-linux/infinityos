"""Exercise real GTK controls under Xvfb; never contact provider accounts."""
import importlib.util
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packages/infinity-setup/root/usr/share/infinityos"))
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

DIRECTORY = Path(__file__).resolve().parents[1] / 'packages/infinity-config/root/usr/share/infinityos'
try:
    import gi
    gi.require_version('Gtk', '4.0')
    from gi.repository import Gtk
except (ImportError, ValueError):
    Gtk = None


def descendants(widget):
    child = widget.get_first_child()
    while child:
        yield child
        yield from descendants(child)
        child = child.get_next_sibling()


@unittest.skipUnless(Gtk, 'GTK requires the Fedora test environment')
class AiPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(DIRECTORY))
        import config_ai_page
        cls.ui = config_ai_page
        if not Gtk.init_check():
            raise unittest.SkipTest("GTK tests need a display (use xvfb-run)")

    def test_online_tab_tracks_setup_without_losing_selection(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / '.config/infinityos/local-ai-model'
            marker.parent.mkdir(parents=True)
            marker.write_text('custom:latest')
            window, stack, nav = Gtk.Window(), Gtk.Stack(), Gtk.Box()
            stack.add_named(Gtk.Box(), 'Desktop')
            group = Gtk.ToggleButton()
            group.connect('toggled', lambda b: stack.set_visible_child_name('Desktop') if b.get_active() else None)
            group.set_active(True)
            app = SimpleNamespace(window=window, stack=stack, status=Gtk.Label(),
                                  _select_tab=lambda b, name: stack.set_visible_child_name(name) if b.get_active() else None)
            with patch.object(self.ui, 'selected_ai', return_value=('codex', 'local')) as selected, \
                 patch.object(self.ui.Path, 'home', return_value=Path(directory)), \
                 patch.object(self.ui.AiPage, 'load'):
                page = self.ui.AiPage(app, nav, group)
                self.assertTrue(page.tab.get_visible())
                page.tab.set_active(True)
                self.assertEqual(stack.get_visible_child_name(), 'AI')
                selected.return_value = ("local",)
                marker.unlink()
                page.poll()
                self.assertTrue(page.tab.get_visible())
                self.assertEqual(stack.get_visible_child_name(), 'AI')
                self.assertEqual(page.selection, ())
                launch = page.page.get_last_child()
                self.assertEqual(launch.get_label(), 'Open InfinityApps')
                with patch.object(self.ui.subprocess, 'Popen') as start:
                    launch.emit('clicked')
                    start.assert_called_once_with(['infinity-setup'], start_new_session=True)
                selected.return_value = ('claude',)
                page.poll()
                self.assertEqual(page.selection, ('claude',))
                self.assertIsNone(launch.get_parent())
                page.close()
            window.destroy()

    def test_nav_sections_and_model_labels(self):
        import config
        import config_ai_i18n
        nav = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        for title in ('Desktop', 'Tools', 'AI', 'System'):
            config.nav_section(nav, title)
        children = list(descendants(nav))
        self.assertEqual([type(w) for w in children], [Gtk.Label] + [Gtk.Separator, Gtk.Label] * 3)
        self.assertTrue(all(not w.get_focusable() for w in children))
        with patch.object(config_ai_i18n.locale, 'getlocale', return_value=('pl_PL', 'UTF-8')):
            self.assertEqual(config_ai_i18n.tr('Local models'), 'Modele lokalne')
            self.assertEqual(config_ai_i18n.tr('Online models'), 'Modele online')

    def test_provider_read_error_recovers(self):
        app = SimpleNamespace(stack=Gtk.Stack(), status=Gtk.Label(), _select_tab=lambda *_: None)
        with patch.object(self.ui, 'selected_ai', side_effect=[OSError(), ()]):
            page = self.ui.AiPage(app, Gtk.Box(), Gtk.ToggleButton())
            self.assertEqual(page.page.get_first_child().get_text(), 'Could not check installed providers.')
            page.poll()
            self.assertEqual(page.page.get_last_child().get_label(), 'Open InfinityApps')
            page.close()

    def test_blocked_close_keeps_both_pages_alive(self):
        from config import InfinityConfig
        from config_proton_page import ProtonPage
        stack = Gtk.Stack()
        stack.add_named(Gtk.Box(), 'Desktop')
        app = SimpleNamespace(window=Gtk.Window(), stack=stack, status=Gtk.Label(),
                              _select_tab=lambda *_: None)
        nav, group = Gtk.Box(), Gtk.ToggleButton()
        with patch.object(self.ui, 'selected_ai', return_value=()):
            app.proton_page = ProtonPage(app, nav, group)
            app.ai_page = self.ui.AiPage(app, nav, group)
        app.backups_page = SimpleNamespace(busy=False, alive=True)
        app.tweaks = SimpleNamespace(busy=False)
        app.window.connect('close-request', lambda *_: InfinityConfig._close_requested(app))
        generation = app.ai_page.generation
        for ai_busy, proton_busy in ((True, False), (False, True), (True, True)):
            app.ai_page.busy = ai_busy
            app.proton_page.busy = proton_busy
            self.assertTrue(app.window.emit('close-request'))
            self.assertTrue(app.proton_page.alive)
            self.assertEqual(app.ai_page.generation, generation)
        app.ai_page.busy = app.proton_page.busy = False
        self.assertFalse(InfinityConfig._close_requested(app))
        self.assertFalse(app.proton_page.alive)
        self.assertGreater(app.ai_page.generation, generation)
        app.window.destroy()

    def test_local_controls_and_translations_render(self):
        import config_ai_i18n
        from config_ai_models_page import ModelsPage
        page = object.__new__(ModelsPage)
        page.current = dict(title='Qwen')
        page.body = card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        with patch.object(config_ai_i18n.locale, 'getlocale', return_value=('pl_PL', 'UTF-8')):
            page.show_settings(dict(context=4096, output=1024, temperature=0.8))
        labels = [child.get_label() for child in descendants(card)
                  if isinstance(child, (Gtk.Label, Gtk.Button))]
        self.assertIn('Kontekst (tokeny)', labels)
        self.assertIn('Zastosuj ustawienia modelu', labels)

    def test_codex_folders_apply_once_and_remove_offline_paths(self):
        import config_ai_i18n
        page = object.__new__(self.ui.AiPage)
        page.app = SimpleNamespace(status=Gtk.Label())
        page.job = lambda work, done, error: done(work())
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

        def click(title):
            next(w for w in descendants(card)
                 if isinstance(w, Gtk.Button) and w.get_label() == title).emit('clicked')

        with tempfile.TemporaryDirectory() as directory, \
             patch.object(config_ai_i18n.locale, 'getlocale', return_value=('pl_PL', 'UTF-8')), \
             patch.object(self.ui.access, 'save_and_restart', return_value=True) as restart:
            page.chooser = lambda title, action, callback: callback(directory)
            page.codex_folders(card, {'/offline': 1}, {'/offline': False})
            click('Usuń')
            click('Dodaj folder…')
            click('Dodaj folder…')
            restart.assert_not_called()
            click('Zapisz i uruchom ponownie InfinityTerminal')
            restart.assert_called_once_with(dict([self.ui.access.check_folder(directory)]))
            self.assertIn('Karta Codexa', page.app.status.get_text())

    def test_provider_limits_render_without_inventing_tokens(self):
        page = object.__new__(self.ui.AiPage)
        card, status = Gtk.Box(), Gtk.Label()
        data = {'account': {'email': 'example@example.test', 'type': 'chatgpt'},
                'limits': {'rateLimits': {'primary': {'usedPercent': 25, 'windowDurationMins': 300}}}}
        card.append(self.ui.row_title('Codex', 'avatar-default-symbolic', status))
        page.account_controls(card, status, 'codex', data)
        self.assertEqual(status.get_text(), 'example@example.test')
        widgets = list(descendants(card))
        self.assertEqual([w.get_fraction() for w in widgets if isinstance(w, Gtk.ProgressBar)], [.75])
        labels = ' '.join(w.get_text() for w in widgets if isinstance(w, Gtk.Label))
        self.assertIn('75%', labels)
        self.assertNotIn('Total tokens', labels)

    def test_incomplete_provider_responses_preserve_usage_fallback(self):
        page = object.__new__(self.ui.AiPage)
        for limits in (['unexpected'], {'rateLimitsByLimitId': ['bad']},
                       {'rateLimits': {'credits': 'unavailable'}}):
            card = Gtk.Box()
            page.usage(card, 'codex', {'limits': limits, 'usage': {'summary': ['bad']}})
            self.assertIn('Usage unavailable', card.get_last_child().get_text())
        card = Gtk.Box()
        page.usage(card, 'codex', {'limits': {'rateLimitsByLimitId': ['bad'],
                    'rateLimits': {'primary': {'usedPercent': 10 ** 400}}}})
        self.assertIn('0% remaining', [w.get_text() for w in descendants(card) if isinstance(w, Gtk.Label)])

    def test_usage_clamps_invalid_percentages_and_omits_missing_buckets(self):
        page = object.__new__(self.ui.AiPage)
        card = Gtk.Box()
        page.usage(card, 'codex', {'limits': {'rateLimitsByLimitId': {
            'codex': {'primary': {'usedPercent': 180, 'resetsAt': 'bad'},
                      'secondary': {'usedPercent': -2}},
            'other': {'primary': {'usedPercent': 'invalid'}},
        }}})
        self.assertEqual([w.get_fraction() for w in descendants(card)
                          if isinstance(w, Gtk.ProgressBar)], [0, 1])

    def test_local_models_available_before_first_download(self):
        from config_ai_models_page import ModelsPage
        app = SimpleNamespace(stack=Gtk.Stack(), _select_tab=lambda *_: None)
        page = ModelsPage(app, Gtk.Box(), Gtk.ToggleButton())
        self.assertTrue(page.tab.get_visible())
        self.assertIsNotNone(app.stack.get_child_by_name('Local Models'))
        page.memory = (16, 8)
        with patch('config_ai_models_page.hub.paused', return_value=()):
            page.show_center()
        buttons = [w.get_label() for w in descendants(page.catalog) if isinstance(w, Gtk.Button)]
        self.assertEqual(buttons.count('View files'), 3)

    def test_settings_validate_response_length_before_applying(self):
        from config_ai_models_page import ModelsPage
        page = object.__new__(ModelsPage)
        page.current = dict(title='Qwen')
        page.body, page.feedback = Gtk.Box(), Gtk.Box()
        page.show_settings(dict(context=2048, output=4096, temperature=.8))
        apply = next(w for w in descendants(page.body)
                     if isinstance(w, Gtk.Button) and w.get_label() == 'Apply model settings')
        with patch.object(page, 'change') as change:
            apply.emit('clicked')
            change.assert_not_called()
            self.assertIn('must not exceed', page.feedback.get_first_child().get_text())

    def test_local_permissions_can_be_changed_and_reset(self):
        from config_ai_models_page import Choices, ModelsPage, permissions
        app = SimpleNamespace(stack=Gtk.Stack(), _select_tab=lambda *_: None)
        page = ModelsPage(app, Gtk.Box(), Gtk.ToggleButton())
        with tempfile.TemporaryDirectory() as directory, patch.object(Path, 'home', return_value=Path(directory)), \
             patch.object(page, 'change', side_effect=lambda work, **kwargs: work()):
            page.show_permissions()
            pickers = [w for w in descendants(page.body) if isinstance(w, Choices)]
            buttons = {w.get_label(): w for w in descendants(page.body) if isinstance(w, Gtk.Button)}
            self.assertEqual(len(pickers), 5)
            for picker in pickers:
                picker.set_selected(2)
            buttons['Save permissions'].emit('clicked')
            self.assertEqual(set(permissions.read(True).values()), {'deny'})
            buttons['Ask for everything'].emit('clicked')
            buttons['Save permissions'].emit('clicked')
            self.assertEqual(set(permissions.read(True).values()), {'ask'})

    def test_launch_buttons_capture_the_correct_model(self):
        from config_ai_models_page import ModelsPage
        app = SimpleNamespace(stack=Gtk.Stack(), _select_tab=lambda *_: None)
        page = ModelsPage(app, Gtk.Box(), Gtk.ToggleButton())
        page.items = [dict(title=name, size=1, active=name == 'default') for name in ('one', 'default', 'two')]
        page.current, page.storage = page.items[1], ('', None)
        with patch.object(page, 'launch') as launch:
            page.show_mine(False)
            for widget in descendants(page.body):
                if isinstance(widget, Gtk.Button) and widget.get_label() == 'Open in Terminal':
                    widget.emit('clicked')
            self.assertEqual([call.args[0]['title'] for call in launch.call_args_list], ['default', 'one', 'two'])

    def test_engine_picker_waits_for_a_successful_probe(self):
        from config_ai_models_page import Choices, ModelsPage, engines
        page = ModelsPage(SimpleNamespace(stack=Gtk.Stack(), _select_tab=lambda *_: None),
                          Gtk.Box(), Gtk.ToggleButton())
        with patch.object(engines, 'selected', return_value='ollama'), patch.object(engines, 'runner'), \
             patch.object(page, 'switch_engine') as switch:
            page.engine_row()
            picker = next(w for w in descendants(page.body) if isinstance(w, Choices))
            picker.buttons[1].emit("clicked")
            switch.assert_called_once_with('llamacpp')
            self.assertEqual(picker.get_selected(), 0)

    def test_only_llama_settings_show_hardware_options(self):
        from config_ai_models_page import Choices, ModelsPage, engines
        page = ModelsPage(SimpleNamespace(stack=Gtk.Stack(), _select_tab=lambda *_: None),
                          Gtk.Box(), Gtk.ToggleButton())
        page.current = dict(title='Example')
        page.show_settings(engines.DEFAULTS)
        picker = next(w for w in descendants(page.body) if isinstance(w, Choices))
        picker.buttons[1].emit("clicked")
        spins = [w for w in descendants(page.body) if isinstance(w, Gtk.SpinButton)]
        self.assertEqual(len(spins), 4)
        spins[-1].set_value(3)
        apply = next(w for w in descendants(page.body)
                     if isinstance(w, Gtk.Button) and w.get_label() == 'Apply model settings')
        with patch.object(page, 'job', side_effect=lambda work, *_: work()), \
             patch('config_ai_models_page.models.tune_llama') as save:
            apply.emit('clicked')
            save.assert_called_once_with(page.current, dict(engines.DEFAULTS, gpu='cpu', threads=3))
        page.show_settings(dict(context=2048, output=512, temperature=.5))
        self.assertFalse(any(isinstance(w, Choices) for w in descendants(page.body)))

    def model_library(self):
        import config_ai_models_page as ui
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(Path, 'home', return_value=Path(temp)))
        self.enterContext(patch.object(ui.models, 'storage', return_value=('', None)))
        self.enterContext(patch.object(ui.hub, 'memory', return_value=(16, 8)))
        self.enterContext(patch.object(ui.cleanup, 'try_cleanup'))
        self.library = []
        self.enterContext(patch.object(ui.models, 'inventory', side_effect=lambda: self.library.copy()))
        self.work = []
        self.enterContext(patch.object(ui, 'background', side_effect=lambda fn, cb: self.work.append((fn, cb))))
        app = SimpleNamespace(stack=Gtk.Stack(), _select_tab=lambda *_: None)
        page = ui.ModelsPage(app, Gtk.Box(), Gtk.ToggleButton())
        self.addCleanup(page.close)
        page.tab.set_active(True)
        self.finish_job()
        self.item = ui.hub.File('org/demo', 'b' * 40, 'demo.gguf', 100, 'a' * 64)
        self.model = dict(title='Demo', name='demo', size=100, active=False,
                          source='demo', digest=self.item.digest)
        return page

    def finish_job(self, index=0):
        work, finish = self.work.pop(index)
        finish(work(), None)

    def test_tab_switch_during_download_and_import_preserves_search(self):
        page = self.model_library()
        page.center.set_active(True)
        page.query.set_text('demo')
        page.show_files('org/demo', [self.item])
        page.start(self.item)
        self.assertTrue(page.busy)
        self.assertTrue(page.views.is_sensitive())
        self.assertTrue(page.spinner.get_spinning())
        self.assertFalse(page.import_button.is_sensitive())
        page.mine.set_active(True)
        self.assertTrue(page.body.is_sensitive())
        self.assertTrue(page.scroller.get_visible())
        self.assertFalse(page.transfer_panel.get_visible())
        page.center.set_active(True)
        self.assertEqual(page.query.get_text(), 'demo')
        self.assertTrue(page.transfer_panel.get_visible())
        page.start(self.item)
        self.assertEqual(len(self.work), 2)  # one transfer and one poll
        _, downloaded = self.work.pop(0)
        downloaded(None, None)
        self.assertTrue(page.views.is_sensitive())
        self.assertTrue(page.busy)
        page.mine.set_active(True)
        with patch('config_ai_models_page.models.add', side_effect=lambda *_: self.library.append(self.model)):
            self.finish_job(1)
        self.assertFalse(page.busy)
        self.assertFalse(page.spinner.get_spinning())
        self.assertTrue(page.mine.get_active())
        self.assertEqual(page.items, self.library)
        self.assertTrue(page.import_button.is_sensitive())
        self.assertTrue(any(isinstance(w, Gtk.Button) and w.get_label() == 'My Models'
                            for w in descendants(page.results)))
        # A response from a pre-import poll cannot hide the new model.
        _, old_response = self.work.pop()
        old_response(([], 'ollama', True, None), None)
        self.assertEqual(page.items, self.library)

    def test_automatic_inventory_refresh_does_not_replace_permission_edits(self):
        from config_ai_models_page import Choices
        page = self.model_library()
        first = page.body.get_first_child()
        page.poll()
        page.poll()
        self.assertEqual(len(self.work), 1)
        self.finish_job()
        self.assertIs(page.body.get_first_child(), first)
        self.library.append(self.model)
        page.poll()
        self.finish_job()
        self.assertEqual(page.items, self.library)
        page.show_permissions()
        picker = next(w for w in descendants(page.body) if isinstance(w, Choices))
        picker.set_selected(2)
        self.library.clear()
        page.poll()
        self.finish_job()
        self.assertEqual(page.items, [])
        self.assertIsNotNone(picker.get_parent())
        self.assertEqual(picker.get_selected(), 2)
        page.tab.set_active(False)
        self.assertEqual(page.timer, 0)
        page.poll()
        self.assertFalse(self.work)

    def test_import_waits_for_an_existing_operation_and_marks_new_model(self):
        page = self.model_library()
        page.start(self.item)
        page.job(lambda: None, lambda _: None)
        _, downloaded = self.work.pop(0)
        downloaded(None, None)
        self.assertIs(page.pending_import, self.item)
        self.assertEqual(len(self.work), 1)
        self.finish_job()
        page.center.set_active(True)
        with patch('config_ai_models_page.models.add', side_effect=lambda *_: self.library.append(self.model)):
            self.finish_job()
        self.assertTrue(page.center.get_active())
        self.assertTrue(page.new.get_visible())
        self.assertEqual(page.items, self.library)
        page.mine.set_active(True)
        self.assertFalse(page.new.get_visible())

    def test_pause_or_cancel_at_verification_never_imports(self):
        page = self.model_library()
        for cancel in (False, True):
            page.start(self.item)
            (page.cancel if cancel else page.pause).emit('clicked')
            _, downloaded = self.work.pop()
            downloaded(None, None)
            self.assertFalse(page.busy)
            self.assertFalse(self.work)
            self.assertFalse(page.spinner.get_spinning())
            self.assertTrue(page.mine.get_active())
            self.assertFalse(page.transfer_panel.get_visible())

    def test_failed_import_does_not_navigate_or_leave_activity_running(self):
        page = self.model_library()
        page.start(self.item)
        _, downloaded = self.work.pop()
        downloaded(None, None)
        _, imported = self.work.pop()
        imported(None, OSError(28, 'Full disk'))
        self.assertFalse(page.busy)
        self.assertTrue(page.mine.get_active())
        self.assertFalse(page.nav_spinner.get_spinning())
        self.assertTrue(page.activity.get_visible())
        page.center.set_active(True)
        self.assertFalse(page.activity.get_visible())
        self.assertTrue(page.transfer_panel.get_visible())
        self.assertIn('disk space', page.transfer_panel.get_first_child().get_text())
