"""Exercise the real GTK catalog and global search without package operations."""
from pathlib import Path
import sys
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
class SetupPageTests(unittest.TestCase):
    def test_apply_requires_pending_changes_and_an_idle_installer(self):
        if not Gtk.init_check():
            self.skipTest('GTK needs a display')
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'packages/infinity-setup/root/usr/share/infinityos'))
        import launcher

        app = launcher.InfinityApps()
        app.save_button = Gtk.Button()
        app.status = Gtk.Label()
        app.progress = Gtk.ProgressBar()
        app.suite_switch = Gtk.Switch()
        item = type('App', (), {'kind': 'rpm'})()
        switch = app.switches[item] = Gtk.Switch()
        app.initial_active[item] = False
        app.notes[item] = Gtk.Label()
        tv = app.tv_switches['esde'] = Gtk.Switch()
        app.tv_initial['esde'] = False
        for widget in (switch, tv):
            widget.connect('notify::active', app._selection_changed)

        app._selection_changed()
        self.assertFalse(app.save_button.get_sensitive())
        with patch.object(app, '_complete') as complete, patch.object(app, '_review_dialog') as review:
            app._save(app.save_button)
            complete.assert_not_called()
            review.assert_not_called()
        switch.set_active(True)
        self.assertTrue(app.save_button.get_sensitive())
        tv.set_active(True)
        switch.set_active(False)
        self.assertTrue(app.save_button.get_sensitive())
        tv.set_active(False)
        self.assertFalse(app.save_button.get_sensitive())

        app.opening_installers = 1
        switch.set_active(True)
        self.assertFalse(app.save_button.get_sensitive())
        app._installer_opened(Gtk.Button(), Gtk.Label(), '')
        self.assertTrue(app.save_button.get_sensitive())
        with patch.object(launcher.shared, 'notify_changed'), patch.object(launcher, 'available', return_value=True), \
                patch.object(launcher, 'removable', return_value=True), patch.object(launcher.threading, 'Thread'):
            app.search = Gtk.SearchEntry()
            app.stop_button = Gtk.Button()
            app.session_notice = Gtk.Label()
            app._start_install([(item, True)], [])
            self.assertFalse(app.save_button.get_sensitive())
            app._installed(item, True)
            app._finished([])
            self.assertFalse(app.save_button.get_sensitive())
            self.assertEqual(app.status.get_text(), launcher.tr('Installation complete.'))
            switch.set_active(False)
            self.assertTrue(app.save_button.get_sensitive())
            switch.set_active(True)
            self.assertFalse(app.save_button.get_sensitive())
            app.opening_installers = 1
            app._installer_opened(Gtk.Button(), Gtk.Label(), '')
            self.assertFalse(app.save_button.get_sensitive())

    def test_review_groups_changes_and_shows_the_migration_note(self):
        if not Gtk.init_check():
            self.skipTest('GTK needs a display')
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'packages/infinity-setup/root/usr/share/infinityos'))
        import launcher

        app = launcher.InfinityApps()
        app.window = Gtk.Window()
        self.addCleanup(app.window.destroy)
        app.window.add_css_class('light-mode')
        steam = SimpleNamespace(name='Steam', kind='flatpak', source='com.valvesoftware.Steam',
                                icon='applications-games-symbolic')
        other = SimpleNamespace(name='Example', kind='rpm', source='example',
                                icon='package-x-generic-symbolic')
        windows = launcher.shared.catalog()[1]["Windows"]
        review = app._review_dialog([(steam, True), (other, False), (windows, True)], [('steam', True)])
        self.addCleanup(review.destroy)
        self.assertTrue(review.has_css_class('light-mode'))
        self.assertEqual(review.get_widget_for_response(Gtk.ResponseType.ACCEPT).get_label(),
                         launcher.tr('Apply changes'))
        self.assertEqual(review.get_widget_for_response(Gtk.ResponseType.CANCEL).get_label(),
                         launcher.tr('Back'))

        pending = [review.get_content_area()]
        labels = []
        while pending:
            widget = pending.pop()
            if isinstance(widget, Gtk.Label):
                labels.append(widget.get_text())
            child = widget.get_first_child()
            while child is not None:
                pending.append(child)
                child = child.get_next_sibling()
        self.assertIn(launcher.tr('To install'), labels)
        self.assertIn(launcher.tr(launcher.shared.WINBOAT_DOCKER), labels)
        self.assertIn(launcher.tr('To remove'), labels)
        self.assertIn(launcher.tr('Enable TV modes'), labels)
        self.assertIn('Steam Big Picture', labels)
        self.assertNotIn(launcher.tr('Disable TV modes'), labels)
        self.assertIn(launcher.tr('Flatpak data is kept. Games and profiles are not migrated automatically.'), labels)

        install_only = app._review_dialog([(steam, True)], [])
        self.addCleanup(install_only.destroy)
        self.assertEqual(install_only.get_widget_for_response(Gtk.ResponseType.ACCEPT).get_label(),
                         launcher.tr('Install'))
        back_btn = install_only.get_widget_for_response(Gtk.ResponseType.CANCEL)
        install_btn = install_only.get_widget_for_response(Gtk.ResponseType.ACCEPT)
        self.assertIs(back_btn.get_parent(), install_only.left_actions)
        self.assertIs(install_btn.get_parent(), install_only.right_actions)
        self.assertEqual(install_only.left_actions.get_halign(), Gtk.Align.START)
        self.assertEqual(install_only.right_actions.get_halign(), Gtk.Align.END)
        self.assertTrue(install_only.spacer.get_hexpand())
        self.assertNotIsInstance(install_only.scrim, Gtk.Window)

    def test_curated_models_stay_visible_and_show_real_download_progress(self):
        if not Gtk.init_check():
            self.skipTest('GTK needs a display')
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'packages/infinity-setup/root/usr/share/infinityos'))
        import launcher
        app = launcher.InfinityApps()
        app.window = Gtk.Window()
        self.addCleanup(app.window.destroy)
        app.stack = Gtk.Stack()
        app.card = Gtk.Box()
        app.window.set_child(app.card)
        app._build_toolbar()
        app.catalog_status = {}
        app.ai_models = ('infinity-gemma-12b:latest',)
        with patch.object(launcher, 'active_local_model', return_value='infinity-qwen-9b:latest'), \
             patch.object(launcher, 'tv_enabled', return_value=False), patch.object(app, '_refresh_ai'):
            app._build_catalog()
        active, downloaded, new = [a for a in app.switches if a.kind == 'local-model']
        self.assertIsInstance(app.switches[active], Gtk.Switch)
        self.assertTrue(app.switches[active].get_active())
        self.assertEqual(app.notes[downloaded].get_text(), launcher.tr('Downloaded; inactive'))
        self.assertEqual(app.notes[new].get_text(), launcher.tr('Not downloaded'))
        app.installed_tab.set_active(True)
        self.assertIs(app.rows[active].get_parent(), app.results)
        self.assertIs(app.rows[downloaded].get_parent(), app.results)
        self.assertIsNot(app.rows[new].get_parent(), app.results)
        app.switches[downloaded].set_active(True)
        self.assertFalse(app.switches[active].get_active())
        self.assertEqual(app.notes[downloaded].get_text(), launcher.tr('Will activate'))
        self.assertEqual(app.notes[active].get_text(), launcher.tr('Will deactivate · Files stay on this device'))
        app.tabs['ai'].set_active(True)
        app.switches[new].set_active(True)
        self.assertFalse(app.switches[downloaded].get_active())
        self.assertEqual(app.notes[new].get_text(), launcher.tr('Will download and activate'))
        app._set_operation_status('Applying 1/2', '', 13, 20, new)
        self.assertAlmostEqual(app.progress.get_fraction(), .65)
        self.assertEqual(app.percent.get_text(), '65%')
        self.assertTrue(app.percent.get_visible())
        self.assertEqual(app.notes[new].get_text(), launcher.tr('Downloading…'))
        self.assertIn(launcher.GLib.format_size(7), app.transfer_details.get_text())
        app._set_operation_status('Applying 1/2', 'Verifying')
        self.assertFalse(app.percent.get_visible())
        app._set_operation_status('Applying 2/2', 'Downloading 42.5%')
        self.assertAlmostEqual(app.progress.get_fraction(), .425)
        app._installed(active, False)
        app._installed(new, True)
        with patch.object(launcher.shared, 'notify_changed'), \
             patch.object(launcher, 'active_local_model', return_value=new.source):
            app._finished([])
        self.assertFalse(app.percent.get_visible())
        app.installed_tab.set_active(True)
        self.assertTrue(all(app.rows[a].get_parent() == app.results for a in [active, downloaded, new]))
        app.search.set_text('Qwen')
        app._filter_catalog()
        self.assertIs(app.rows[active].get_parent(), app.results)
        self.assertIs(app.rows[new].get_parent(), app.results)
        self.assertNotEqual(app.rows[downloaded].get_parent(), app.results)

    def test_global_search_preserves_selection(self):
        if not Gtk.init_check():
            self.skipTest('GTK needs a display')
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'packages/infinity-setup/root/usr/share/infinityos'))
        import launcher
        app = launcher.InfinityApps()
        app.window = Gtk.Window()
        self.addCleanup(app.window.destroy)
        app.window.add_css_class('shell-backdrop')
        app.overlay = Gtk.Overlay()
        app.stack = Gtk.Stack()
        app.card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        app.shade = Gtk.Box()
        app.overlay.set_child(app.shade)
        app.overlay.add_overlay(app.card)
        app.window.set_child(app.overlay)
        app._build_toolbar()
        self.assertEqual(app.surface.toolbar.get_last_child().get_icon_name(),
                         'window-close-symbolic')
        app.ai_models = ()
        app.catalog_status = {}
        with patch.object(app, '_animate'), patch.object(app, '_refresh_ai'), \
             patch.object(launcher, 'tv_enabled', return_value=False):
            app._build_catalog()
        self.assertFalse(app.save_button.get_sensitive())
        _, shared_apps = launcher.shared.catalog()
        android, windows, phone = (shared_apps[k] for k in ("Android", "Windows", launcher.shared.PHONE))
        app.switches[windows].set_active(True)  # Pending local choice.
        self.assertTrue(app.save_button.get_sensitive())
        app._shared_state_changed({android: True, windows: False, phone: True}, {"esde": True},
                                  {phone: launcher.shared.PHONE_LOGIN})
        self.assertTrue(app.initial_active[android])
        self.assertTrue(app.switches[android].get_active())
        self.assertTrue(app.switches[windows].get_active())
        self.assertFalse(app.initial_active[windows])
        self.assertEqual(app.notes[phone].get_text(), launcher.tr("Installed"))
        self.assertEqual(app.notice_rows[phone].get_text(), launcher.tr(launcher.shared.PHONE_LOGIN))
        self.assertTrue(app.tv_switches["esde"].get_active())
        app._shared_state_changed({android: False, phone: False}, {"esde": False}, {})
        self.assertFalse(app.switches[phone].get_active())
        self.assertFalse(app.notice_rows[phone].get_visible())
        app.switches[windows].set_active(False)
        self.assertFalse(app.save_button.get_sensitive())
        self.assertFalse(app.docker_button.get_visible())
        app._shared_state_changed({windows: True}, {}, {windows: launcher.shared.WINBOAT_LOGIN})
        self.assertTrue(app.docker_button.get_visible())
        self.assertTrue(app.notice_rows[windows].get_visible())
        with patch.object(launcher.Gtk, 'AlertDialog') as alert, patch.object(app, '_start_install') as start:
            app.docker_button.emit('clicked')
            dialog = alert.return_value
            respond = dialog.choose.call_args.args[-1]
            dialog.choose_finish.return_value = 0
            respond(dialog, None)
            start.assert_not_called()
            dialog.choose_finish.return_value = 1
            respond(dialog, None)
            start.assert_called_once_with([(windows, True)], [])
        app._shared_state_changed({windows: False}, {}, {})
        self.assertFalse(app.docker_button.get_visible())
        self.assertEqual(list(app.tabs)[0], 'system')
        self.assertEqual(list(app.tabs)[-1], 'ai')
        self.assertEqual(app.stack.get_visible_child_name(), 'system')
        self.assertTrue(app.tabs['system'].get_active())
        with patch.object(launcher, 'selected_ai', return_value='refresh-test'), \
             patch.object(app, '_page', wraps=app._page) as page:
            app._apply_ai_refresh(())
        page.assert_called_once_with('AI')
        self.assertEqual(app.stack.get_visible_child_name(), 'system')
        header = app.search.get_parent()
        self.assertEqual(app.navigation.get_orientation(), Gtk.Orientation.VERTICAL)
        self.assertIs(header, app.surface.controls)
        self.assertIs(app.page_title.get_parent().get_next_sibling(), app.stack)
        self.assertEqual(app.page_title.get_text(), launcher.tr('Essentials'))
        self.assertEqual(app.search.get_valign(), Gtk.Align.CENTER)
        self.assertTrue(app.search.get_hexpand())
        self.assertFalse(hasattr(app, "filter"))
        app.search.set_text('CraftSuite')
        app._filter_catalog()
        self.assertIs(app.suite_row.get_parent(), app.results)
        self.assertEqual(app.stack.get_visible_child_name(), 'results')
        self.assertEqual(app.page_title.get_text(), launcher.tr('Search results'))
        self.assertTrue(app.results_tab.get_active())
        self.assertIs(app.search.get_parent(), header)
        candidate = next(item for item in app.switches if item.category == 'Code')
        original = app.rows[candidate].get_parent()
        previous = app.rows[candidate].get_prev_sibling()
        app.search.set_text(candidate.name)
        app._filter_catalog()
        self.assertTrue(app.rows[candidate].get_visible())
        self.assertIs(app.rows[candidate].get_parent(), app.results)
        app.switches[candidate].set_active(True)
        app._filter_catalog()
        self.assertTrue(app.rows[candidate].get_visible())
        app.search.set_text('no application has this name')
        app._filter_catalog()
        self.assertIsNone(app.results.get_first_child())
        self.assertEqual(app.page_description.get_text(), launcher.tr("No applications found"))
        self.assertIs(app.rows[candidate].get_parent(), original)
        self.assertIs(app.rows[candidate].get_prev_sibling(), previous)
        app.search.set_text('EmulationStation')
        app._filter_catalog()
        self.assertIs(app.tv_rows['esde'].get_parent(), app.results)
        self.assertIsNot(app.tv_rows['steam'].get_parent(), app.results)
        app.search.set_text('video')
        app._filter_catalog()
        categories = {item.category for item, row in app.rows.items() if row.get_parent() == app.results}
        self.assertTrue({'Multimedia', 'Creative'} <= categories)
        self.assertEqual(app.save_button.get_label(), launcher.tr('Review changes'))
        with patch.object(launcher, 'selected_ai', return_value='refresh-again'):
            app._apply_ai_refresh(())
        self.assertTrue(app.results_tab.get_active())
        self.assertTrue(app.switches[candidate].get_active())

        app.search.set_text('')
        app._filter_catalog()
        self.assertTrue(app.tabs['system'].get_active())
        self.assertIn('systems', app.tabs)
        droidloom = next(item for item in app.switches if item.kind == 'droidloom')
        gapps = next(item for item in app.switches if item.kind == 'droidloom-gapps')
        self.assertIs(app.rows[gapps], app.rows[droidloom])
        for row in [*app.rows.values(), *app.tv_rows.values(), app.suite_row]:
            icon_cell = row.get_first_child()
            self.assertEqual(icon_cell.get_valign(), Gtk.Align.START)
            self.assertEqual(icon_cell.get_first_child().get_pixel_size(), 36)
        self.assertFalse(app.switches[droidloom].get_active())
        app.switches[gapps].set_active(True)
        self.assertTrue(app.switches[droidloom].get_active())
        self.assertEqual(app.notes[gapps].get_text(), launcher.tr('Will install'))
        app.switches[droidloom].set_active(False)
        self.assertFalse(app.switches[gapps].get_active())
        self.assertFalse(app.notes[gapps].get_visible())
        app._installed(candidate, True)
        app.installed_tab.set_active(True)
        self.assertIs(app.rows[candidate].get_parent(), app.results)
        self.assertIsNot(app.rows[droidloom].get_parent(), app.results)
        app.tabs['code'].set_active(True)
        self.assertIs(app.rows[candidate].get_parent(), original)
        self.assertFalse(app.notes[candidate].has_css_class('pending-install'))
        app._selection_changed()
        self.assertFalse(app.save_button.get_sensitive())

        app.card.set_size_request(1020, 640)
        initial_min, initial_nat, _, _ = app.card.measure(Gtk.Orientation.HORIZONTAL, -1)
        self.assertEqual((initial_min, initial_nat), (1020, 1020))

        app._set_operation_status('Applying 1/2: Droidloom…\n' + 'x' * 400)
        self.assertNotIn('\n', app.status.get_text())
        progress_min, progress_nat, _, _ = app.card.measure(Gtk.Orientation.HORIZONTAL, -1)
        self.assertEqual((progress_min, progress_nat), (1020, 1020))

        long_error = 'Droidloom: ' + '\n'.join(
            [f'[{index}/30] Installing package-step-{index}' for index in range(1, 31)]
            + ['Droidloom requires an AMD, Intel, NVIDIA, Qualcomm Adreno or Arm Mali GPU.']
        )
        second_error = 'Google Play for Droidloom: Droidloom installation did not complete.'
        app._finished([long_error, second_error])
        error_min, error_nat, _, _ = app.card.measure(Gtk.Orientation.HORIZONTAL, -1)
        self.assertEqual((error_min, error_nat), (1020, 1020))
        self.assertIsNotNone(app.error_dialog)
        self.addCleanup(lambda: app.error_dialog.destroy() if app.error_dialog else None)
        self.assertFalse(app.error_dialog.get_resizable())
        self.assertTrue(app.status.get_single_line_mode())
        self.assertEqual(app.status.get_max_width_chars(), 44)
        self.assertEqual(app.save_button.get_valign(), Gtk.Align.CENTER)
        self.assertTrue(app.details_button.get_visible())
        self.assertTrue(app.status.get_text().startswith(
            f"{launcher.tr('Could not apply changes:')} Droidloom requires"))
        self.assertNotIn('[1/30]', app.status.get_text())

        close_btn = app.error_dialog.get_widget_for_response(Gtk.ResponseType.CLOSE)
        action_area = close_btn.get_parent()
        action_box = action_area.get_parent()
        self.assertIn('dialog-action-box', action_box.get_css_classes())
        self.assertEqual(action_box.get_halign(), Gtk.Align.FILL)
        self.assertIs(app.error_dialog.scrim.get_parent(), app.overlay)
        self.assertFalse(app.card.get_sensitive())
        self.assertTrue(app.window.has_css_class('shell-backdrop'))

        scrollers = []
        pending = [app.error_dialog.get_content_area()]
        while pending:
            widget = pending.pop()
            if isinstance(widget, Gtk.ScrolledWindow):
                scrollers.append(widget)
            child = widget.get_first_child()
            while child is not None:
                pending.append(child)
                child = child.get_next_sibling()
        self.assertEqual(len(scrollers), 1)
        self.assertLessEqual(scrollers[0].get_max_content_height(), 260)

        app.error_dialog.response(Gtk.ResponseType.CLOSE)
        self.assertIsNone(app.error_dialog)
        self.assertTrue(app.card.get_sensitive())
        self.assertTrue(app.window.has_css_class('shell-backdrop'))
        self.assertFalse(app.save_button.get_sensitive())
        self.assertTrue(app.search.get_sensitive())
        self.assertGreaterEqual(app.stack.get_height() or app.stack.get_size_request()[1], 280)
