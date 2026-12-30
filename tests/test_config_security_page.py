"""GTK4 UI tests for the Security tab in InfinityConfig."""
from pathlib import Path
import os
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

try:
    import gi
    gi.require_version('Gtk', '4.0')
    from gi.repository import Gtk
except (ImportError, ValueError):
    Gtk = None


@unittest.skipUnless(Gtk, 'GTK requires Fedora and Xvfb')
class SecurityPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        repo = Path(__file__).resolve().parents[1]
        for pkg in ('infinity-config', 'infinity-setup'):
            path = str(repo / 'packages' / pkg / 'root/usr/share/infinityos')
            if path not in sys.path:
                sys.path.insert(0, path)
        import config_security
        import config_security_i18n
        import config_security_page
        cls.sec = config_security
        cls.i18n = config_security_i18n
        cls.ui = config_security_page
        if not Gtk.init_check():
            raise unittest.SkipTest('GTK needs a display')

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._env = patch.dict(os.environ, {
            'XDG_CACHE_HOME': f'{self._tmp.name}/cache',
            'XDG_DATA_HOME': f'{self._tmp.name}/data',
            'XDG_STATE_HOME': f'{self._tmp.name}/state',
        })
        self._env.start()
        self.addCleanup(self._env.stop)

        self.window = Gtk.Window()
        self.addCleanup(self.window.destroy)
        self.app = SimpleNamespace(
            window=self.window,
            stack=Gtk.Stack(),
            status=Gtk.Label(),
            _select_tab=lambda b, name: self.app.stack.set_visible_child_name(name) if b.get_active() else None,
        )
        self.app.stack.add_named(Gtk.Box(), 'Design')
        self.page = self.ui.SecurityPage(self.app, Gtk.Box(), Gtk.ToggleButton())
        self.addCleanup(self.page.close)

    def test_no_clean_verdict_until_scan_completes(self):
        for state, expected in (
            ({}, 'No completed scan'),
            ({'last_scan_completed': '2026-12-01'}, 'No threats detected'),
            ({'threats_count': 2}, 'Threats detected: {count}'),
            ({'manual_scanning': True, 'paused': True}, 'Paused'),
        ):
            with self.subTest(state=state), patch.object(self.sec, 'read_json', return_value=state):
                self.page._sync_state_from_disk()
                self.assertEqual(self.page.status_badge.get_text(), self.i18n.tr(expected).format(count=2))

    def test_saved_scan_and_cooldown(self):
        state = dict(automatic_state='power', automatic_pending=True, lockscreen_scanning=True,
                     paused=True, percent=35, last_automatic=1800000000)
        with patch.object(self.sec, 'read_json', return_value=state), \
                patch.object(self.i18n.locale, 'getlocale', return_value=('en_US', 'UTF-8')):
            self.page._sync_state_from_disk()
            self.assertEqual(self.page.status_badge.get_text(), 'Waiting for external power')
            self.assertIn('35%', self.page.progress.get_text())
            self.assertEqual(self.page.progress.get_parent(), self.page.overview_card)
            self.assertFalse(self.page.pause_btn.get_visible())
            self.assertTrue(self.page.scan_full_btn.get_sensitive())
            self.assertIn('Last automatic scan', self.page.schedule_label.get_text())
            state.update(automatic_state='cooldown', lockscreen_scanning=False, paused=False,
                         automatic_pending=False, next_eligible=1800086400)
            self.page._sync_state_from_disk()
            self.assertIn('Next eligible', self.page.schedule_label.get_text())
            self.assertFalse(self.page.active_controls.get_visible())
            self.assertEqual(self.page.progress.get_parent(), self.page.scan_card)
            with patch.object(self.i18n.locale, 'getlocale', return_value=('pl_PL','UTF-8')):
                self.page._sync_state_from_disk()
                self.assertIn('najwcześniej', self.page.schedule_label.get_text())

    def test_busy_monitor_does_not_launch_a_second_scan(self):
        with patch.object(self.sec, 'send_monitor_command', return_value={'ok':False, 'error':'busy'}), \
                patch.object(self.page, '_run_inprocess_scan') as local:
            self.page.start_scan('quick')
            local.assert_not_called()

    def test_focus_engine_selects_clamav_or_yara_and_renders_versions(self):
        with patch.object(self.page, 'refresh') as refresh:
            self.page.focus_engine('clamav')
            self.assertEqual(self.page.selected_engine_mode(), 'clamav')
            refresh.assert_called_once()
            self.page.focus_engine('yara')
            self.assertEqual(self.page.selected_engine_mode(), 'yara')
            self.page.focus_engine(None)
            self.assertEqual(self.page.selected_engine_mode(), 'both')

        self.page._apply_db_info(
            {'installed': True, 'display_version': 'Daily v27482 • Main v62',
             'engine_version': '1.4.2', 'signatures': 8700000, 'updated_at': '2026-11-30'},
            {'installed': True, 'version': '2026.11.30',
             'engine_version': '4.5.2', 'rule_count': 12, 'updated_at': '2026-11-30'},
        )
        self.assertEqual(self.page.clamav_version_badge.get_text(), 'Daily v27482 • Main v62')
        self.assertIn('8,700,000', self.page.clamav_details.get_text())
        self.assertEqual(self.page.yara_version_badge.get_text(), 'v2026.11.30')
        self.assertIn('12', self.page.yara_details.get_text())

    def test_only_the_visible_security_page_acknowledges_findings(self):
        self.sec.save_threats([{'id': 'first', 'state': 'active'}])
        self.page._render_threats()
        self.assertTrue(self.sec.has_unseen_threats())
        with patch.object(self.window, 'is_suspended', return_value=False), \
                patch.object(self.page.scroll, 'get_mapped', return_value=True), \
                patch.object(self.page, 'refresh'):
            self.page._review_if_visible()
            self.assertTrue(self.sec.has_unseen_threats())
            self.page.focus_engine(None)
            self.assertFalse(self.sec.has_unseen_threats())

    def test_polish_update_feedback_and_busy_close_guard(self):
        from config import InfinityConfig
        with patch.object(self.i18n.locale, 'getlocale', return_value=('pl_PL', 'UTF-8')):
            self.page._finish_update(
                'clamav', True, '',
                {'installed': True, 'display_version': 'v27482'},
                {'installed': True, 'version': '2026.11.30'},
            )
            self.assertEqual(self.app.status.get_text(), 'Zaktualizowano bazę ClamAV.')
            self.page._finish_update(
                'yara', False, 'denied',
                {'installed': True, 'display_version': 'v27482'},
                {'installed': True, 'version': '2026.11.30'},
            )
            self.assertIn('nie powiodła', self.app.status.get_text())

        self.page.updating_clamav = True
        self.app.tweaks = SimpleNamespace(busy=False)
        self.app.backups_page = SimpleNamespace(busy=False, alive=True)
        self.app.ai_page = SimpleNamespace(busy=False, close=lambda: False)
        from config_proton_page import ProtonPage
        self.app.proton_page = ProtonPage(self.app, Gtk.Box(), Gtk.ToggleButton())
        self.app.security_page = self.page
        self.assertTrue(InfinityConfig._close_requested(self.app))
        self.assertTrue(self.app.proton_page.alive)
        self.page.updating_clamav = False
        self.app.proton_page.busy = True
        self.assertTrue(InfinityConfig._close_requested(self.app))
        self.assertTrue(self.page.alive)
        self.app.proton_page.busy = False
        self.assertFalse(InfinityConfig._close_requested(self.app))
        self.assertFalse(self.app.proton_page.alive)
        self.assertFalse(self.page.alive)


if __name__ == '__main__':
    unittest.main()
