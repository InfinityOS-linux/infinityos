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

    def test_tab_tracks_setup_and_restores_desktop_after_removal(self):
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
            with patch.object(self.ui, 'selected_ai', return_value=('local',)) as selected, \
                 patch.object(self.ui.Path, 'home', return_value=Path(directory)), \
                 patch.object(self.ui.AiPage, 'load'):
                page = self.ui.AiPage(app, nav, group)
                self.assertTrue(page.tab.get_visible())
                page.tab.set_active(True)
                self.assertEqual(stack.get_visible_child_name(), 'AI')
                selected.return_value = ()
                marker.unlink()
                page.poll(check_downloads=False)
                self.assertFalse(page.tab.get_visible())
                self.assertEqual(stack.get_visible_child_name(), 'Desktop')
                page._download_status(True)
                self.assertTrue(page.tab.get_visible())
                self.assertEqual(page.selection, ('local',))
                self.assertIsNone(page.local_model)
                page.close()
            window.destroy()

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
        page = object.__new__(self.ui.AiPage)
        page.app = SimpleNamespace(status=Gtk.Label())
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        data = dict(model='test', models=['test', 'other'], context=4096, output=1024, temperature=0.8, storage='/mnt/models')
        with patch.object(config_ai_i18n.locale, 'getlocale', return_value=('pl_PL', 'UTF-8')):
            page.local_controls(card, data, None)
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

    def test_local_switch_ignores_out_of_order_model_parameters(self):
        page = object.__new__(self.ui.AiPage)
        page.generation = 1
        card = Gtk.Box()
        page.local_controls(card, dict(model='a', models=['a', 'b'], context=4096,
                                       output=1024, temperature=.8, storage='/tmp'), None)
        widgets = list(descendants(card))
        dropdown = next(w for w in widgets if isinstance(w, Gtk.DropDown))
        spin = next(w for w in widgets if isinstance(w, Gtk.SpinButton))
        with patch.object(self.ui.threading, 'Thread') as thread, patch.object(self.ui.GLib, 'idle_add') as idle:
            dropdown.set_selected(1)
            first = thread.call_args.kwargs['target']
            dropdown.set_selected(0)
            last = thread.call_args.kwargs['target']
            with patch.object(self.ui, 'model_parameters', side_effect=[
                    dict(context=8192, output=1024, temperature=.6), dict(context=2048, output=512, temperature=.5)]):
                for worker in (last, first):
                    worker()
                    callback, values = idle.call_args.args
                    callback(values)
            self.assertEqual(spin.get_value_as_int(), 8192)
