from types import SimpleNamespace
import unittest
from unittest.mock import patch
from test_config_overclocking import AMD, NVIDIA, snapshot, STATS

try:
    import gi
    gi.require_version('Gtk', '4.0')
    from gi.repository import Gtk
except (ImportError, ValueError):
    Gtk = None


@unittest.skipUnless(Gtk, 'GTK needs Fedora')
class GpuPageTests(unittest.TestCase):
    def setUp(self):
        if not Gtk.init_check():
            raise unittest.SkipTest('GTK needs a display')
        import config_overclocking_page as ui
        stack = Gtk.Stack()
        stack.add_named(Gtk.Box(), 'Design')
        app = SimpleNamespace(stack=stack, _select_tab=lambda *_: None)
        self.page = ui.OverclockingPage(app, Gtk.Box(), Gtk.ToggleButton(), compact=True)
        self.addCleanup(self.page.close)
        self.page.run = lambda work, done: done(work())

    def test_lazy_empty_and_unavailable(self):
        import config_overclocking_i18n as language
        with patch.object(self.page, 'client') as client:
            client.return_value.__enter__.return_value.devices.return_value = {}
            self.assertFalse(client.called)
            self.page.app.stack.set_visible_child_name('Overclocking')
            self.assertTrue(client.called)
            title = self.page.body.get_first_child().get_first_child()
            self.assertEqual(title.get_text(), language.tr('No compatible GPU found'))
            self.assertFalse(self.page.poll)
            self.page.failure(PermissionError())
            title = self.page.body.get_first_child().get_first_child()
            self.assertEqual(title.get_text(), language.tr('Access denied'))

    def load(self, device):
        with patch.object(self.page, 'client') as client:
            mock = client.return_value.__enter__.return_value
            mock.devices.return_value = {AMD: 'Radeon', NVIDIA: 'GeForce'}
            mock.snapshot.return_value = snapshot(device)
            self.page.device = device
            self.page.app.stack.set_visible_child_name('Overclocking')
            self.assertTrue(self.page.poll)
            self.assertFalse(mock.start.called)

    def test_review_and_back_do_not_write(self):
        page = self.page
        self.load(AMD)
        row = page.rows['voltage_offset'][0]
        row.get_last_child().get_first_child().set_value(-15)
        self.assertEqual(page.edits, {'voltage_offset': -15})
        self.assertTrue(page.review_button.get_sensitive())
        page.review()
        page.edit()
        self.assertEqual(page.edits, {'voltage_offset': -15})
        page.app.stack.set_visible_child_name('Design')
        self.assertFalse(page.poll)

    def test_nvidia_curve_and_expiry(self):
        page = self.page
        self.load(NVIDIA)
        page.flatten_curve()
        self.assertEqual(page.edits, {'vf:7': 2300})
        self.assertFalse(page.rows['gpu_clock_offsets'][0].get_sensitive())
        page.review()
        results = []
        page.busy = True
        with patch.object(page, 'load') as load:
            page.countdown(SimpleNamespace(client=SimpleNamespace(clock=lambda: 7), deadline=6,
                                           finish=results.append))
            self.assertEqual(results, [False])
            self.assertFalse(page.busy)
            load.assert_called_once()

    def test_polish(self):
        import config_overclocking_i18n as language
        with patch.object(language.locale, 'getlocale', return_value=('pl_PL', 'UTF-8')):
            self.assertEqual(language.tr('Overclocking'), 'Podkręcanie')


if __name__ == '__main__':
    unittest.main()
