import ast
import sys
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

try:
    import gi
    gi.require_version('Gtk', '4.0')
    from gi.repository import Gtk
except (ImportError, ValueError):
    Gtk = None


@unittest.skipUnless(Gtk, 'GTK requires Fedora and Xvfb')
class UpdaterActionsTests(unittest.TestCase):
    def test_blurred_surface_and_button_states_do_not_paint_shadow_rectangles(self):
        if not Gtk.init_check():
            self.skipTest('GTK needs a display')
        import cairo
        gi.require_foreign('cairo')
        from gi.repository import Gdk
        repo = Path(__file__).resolve().parents[1]
        source = repo / 'packages/infinity-updater/root/usr/share/infinityos/updater/updater.py'
        tree = ast.parse(source.read_text())
        style = next(ast.literal_eval(node.value) for node in tree.body
                     if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'STYLE' for t in node.targets))
        display = Gdk.Display.get_default()
        provider = Gtk.CssProvider()
        provider.load_from_data(style)
        theme = Gtk.CssProvider()
        window = Gtk.Window(decorated=False)
        for name in ('infinity-updater', 'csd', 'shell-backdrop', 'motion-enabled'):
            window.add_css_class(name)
        button = Gtk.Button(label='Install updates')
        layout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        hero = Gtk.Box()
        hero.add_css_class('hero')
        layout.append(hero)
        layout.append(button)
        window.set_child(layout)

        def alpha(widget, x, y):
            surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 208, 104)
            context = cairo.Context(surface)
            Gtk.render_background(widget.get_style_context(), context, 24, 24, 160, 56)
            Gtk.render_frame(widget.get_style_context(), context, 24, 24, 160, 56)
            if widget.get_state_flags() & Gtk.StateFlags.FOCUS_VISIBLE:
                Gtk.render_focus(widget.get_style_context(), context, 24, 24, 160, 56)
            surface.flush()
            pixel = bytes(surface.get_data()[y * surface.get_stride() + x * 4:
                                             y * surface.get_stride() + x * 4 + 4])
            return int.from_bytes(pixel, sys.byteorder) >> 24

        Gtk.StyleContext.add_provider_for_display(display, provider, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)
        Gtk.StyleContext.add_provider_for_display(display, theme, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        try:
            for light in (False, True):
                theme.load_from_path(str(repo / 'root/usr/share/themes' /
                                         f'Orchis-Purple-{"Light" if light else "Dark"}-Compact/gtk-4.0/gtk.css'))
                if light:
                    window.add_css_class('light-mode')
                for state in (Gtk.StateFlags.NORMAL, Gtk.StateFlags.PRELIGHT,
                              Gtk.StateFlags.ACTIVE | Gtk.StateFlags.PRELIGHT,
                              Gtk.StateFlags.FOCUSED | Gtk.StateFlags.FOCUS_VISIBLE,
                              Gtk.StateFlags.BACKDROP, Gtk.StateFlags.INSENSITIVE):
                    window.set_state_flags(state, True)
                    self.assertEqual(alpha(window, 100, 20), 0, (light, state, 'above title'))
                    self.assertEqual(alpha(window, 100, 50), 0, (light, state, 'window surface'))
                    hero.set_state_flags(state, True)
                    self.assertEqual(alpha(hero, 100, 50), 0, (light, state, 'header matches the body backdrop'))
                    for name in ('primary', 'secondary', 'restart'):
                        with self.subTest(light=light, state=state, button=name):
                            button.add_css_class(name)
                            button.set_state_flags(state, True)
                            self.assertEqual(alpha(button, 20, 50), 0, 'shadow left of button')
                            self.assertEqual(alpha(button, 100, 20), 0, 'shadow above button')
                            self.assertEqual(alpha(button, 100, 23), 0, 'external focus outline')
                            self.assertEqual(alpha(button, 24, 24), 0, 'square button corner')
                            self.assertGreater(alpha(button, 100, 50), 240, 'button stays opaque')
                            button.remove_css_class(name)
        finally:
            window.destroy()
            Gtk.StyleContext.remove_provider_for_display(display, provider)
            Gtk.StyleContext.remove_provider_for_display(display, theme)

    def test_actions_move_between_edges_and_center_when_install_visibility_changes(self):
        if not Gtk.init_check():
            self.skipTest('GTK needs a display')
        source = Path(__file__).resolve().parents[1] / 'packages/infinity-updater/root/usr/share/infinityos/updater/updater.py'
        tree = ast.parse(source.read_text())
        methods = {node.name: node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
        app = SimpleNamespace(on_refresh_action=Mock(), show_history=Mock(), on_apply=Mock())
        namespace = {'Gtk': Gtk, 'self': app, 'tr': lambda text: text}
        exec(compile(ast.Module(body=[methods['layout_actions']], type_ignores=[]), str(source), 'exec'), namespace)
        app.layout_actions = lambda *args: namespace['layout_actions'](app)
        body = methods['do_activate'].body
        start = next(i for i, node in enumerate(body) if isinstance(node, ast.Assign)
                     and ast.unparse(node.targets[0]) == 'self.actions')
        end = next(i for i, node in enumerate(body) if isinstance(node, ast.Assign)
                   and ast.unparse(node.targets[0]) == 'self.release_apply')
        exec(compile(ast.Module(body=body[start:end], type_ignores=[]), str(source), 'exec'), namespace)
        self.assertEqual(app.refresh.get_icon_name(), 'view-refresh-symbolic')
        self.assertIsNone(app.refresh.get_label())
        self.assertEqual(app.refresh.get_tooltip_text(), 'Check again')
        for ready, visible in ((False, True), (True, False), (True, True), (False, False), (False, True)):
            app.restart_ready = ready
            app.apply.set_visible(visible)
            app.layout_actions()
            app.actions.allocate(900, 60, -1, None)
            left = (app.apply if visible else app.history_button) if ready else app.refresh
            right = app.refresh if ready else app.apply if visible else app.history_button
            self.assertEqual(app.history_button.get_tooltip_text(), 'History')
            if ready and visible:
                self.assertEqual(app.history_button.get_icon_name(), 'document-open-recent-symbolic')
            else:
                self.assertEqual(app.history_button.get_label(), 'History')
            self.assertIs(app.actions.get_start_widget(), left)
            self.assertIs(app.actions.get_center_widget(), app.history_button if visible else None)
            self.assertIs(app.actions.get_end_widget(), right)
            self.assertEqual(left.get_allocation().x, 0)
            allocation = right.get_allocation()
            self.assertEqual(allocation.x + allocation.width, 900)
            if visible:
                allocation = app.history_button.get_allocation()
                self.assertAlmostEqual(allocation.x + allocation.width / 2, 450, delta=1)

    def test_updater_stylesheet_parses_in_gtk(self):
        source = Path(__file__).resolve().parents[1] / 'packages/infinity-updater/root/usr/share/infinityos/updater/updater.py'
        tree = ast.parse(source.read_text())
        style = next(ast.literal_eval(node.value) for node in tree.body
                     if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'STYLE' for t in node.targets))
        errors = []
        provider = Gtk.CssProvider()
        provider.connect('parsing-error', lambda _provider, _section, error: errors.append(str(error)))
        provider.load_from_data(style)
        self.assertEqual(errors, [])

    def test_action_labels_keep_readable_theme_colors(self):
        if not Gtk.init_check():
            self.skipTest('GTK needs a display')
        from gi.repository import Gdk
        source = Path(__file__).resolve().parents[1] / 'packages/infinity-updater/root/usr/share/infinityos/updater/updater.py'
        tree = ast.parse(source.read_text())
        style = next(ast.literal_eval(node.value) for node in tree.body
                     if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'STYLE' for t in node.targets))
        provider = Gtk.CssProvider()
        provider.load_from_data(style)
        display = Gdk.Display.get_default()
        Gtk.StyleContext.add_provider_for_display(display, provider, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)
        user_theme = Gtk.CssProvider()
        user_theme.load_from_data(b'button { background: #181624; color: #151025; } button label { color: #151025; }')
        Gtk.StyleContext.add_provider_for_display(display, user_theme, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        window = Gtk.Window()
        window.add_css_class('infinity-updater')
        button = Gtk.Button(label='Install updates')
        window.set_child(button)
        try:
            for light in (False, True):
                if light:
                    window.add_css_class('light-mode')
                for name in ('primary', 'restart'):
                    button.add_css_class(name)
                    for sensitive in (True, False):
                        button.set_sensitive(sensitive)
                        color = button.get_child().get_style_context().get_color()
                        brightness = (color.red + color.green + color.blue) / 3
                        if light:
                            self.assertLess(brightness, 0.5)
                        else:
                            self.assertGreater(brightness, 0.7)
                    button.remove_css_class(name)
        finally:
            window.destroy()
            Gtk.StyleContext.remove_provider_for_display(display, provider)
            Gtk.StyleContext.remove_provider_for_display(display, user_theme)

    def test_compatibility_group_is_separate_from_installable_rows_and_rechecks_clear_it(self):
        if not Gtk.init_check():
            self.skipTest('GTK needs a display')
        from gi.repository import Pango
        from datetime import datetime
        import importlib.util
        import sys
        source = Path(__file__).resolve().parents[1] / 'packages/infinity-updater/root/usr/share/infinityos/updater/updater.py'
        sys.path.insert(0, str(source.parent))
        sys.path.insert(0, str(source.parents[6] / 'infinity-setup/root/usr/share/infinityos'))
        spec = importlib.util.spec_from_file_location('compatibility_page_updater', source)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        tree = ast.parse(source.read_text())
        methods = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
                   and node.name in ('render', 'update_card')]
        namespace = {'Gtk': Gtk, 'Pango': Pango, 'datetime': datetime,
                     'tr': lambda text: text, 'update_count': lambda count: f'{count} available updates',
                     'offline_status': lambda: {}, 'update_rows': module.update_rows,
                     'beta': module.beta, 'Path': Path, 'release_blocker': module.release_blocker,
                     'restart_ready': module.restart_ready, 'update_sections': module.update_sections,
                     'is_app_update': module.is_app_update,
                     'OFFLINE_FAILURE_PHASES': module.OFFLINE_FAILURE_PHASES}
        exec(compile(ast.Module(body=methods, type_ignores=[]), str(source), 'exec'), namespace)
        held = dict(kind='RPM', name='held', version='2-1', source='repo', arch='x86_64', deferred=True)
        ready = dict(kind='RPM', name='ready', version='2-1', source='repo', arch='x86_64')
        app = SimpleNamespace(state={'updates': [held], 'errors': []}, checking=False,
                              offline=False, busy=False, items=Gtk.Box(), content=Mock(),
                              beta_toggle=Gtk.CheckButton(), beta_info=Gtk.Label(),
                              refresh=Gtk.Button(), apply=Gtk.Button(), release_apply=Gtk.Button(),
                              summary=Gtk.Label(), scope=Gtk.Label(), status=Gtk.Label(), layout_actions=Mock())
        app.beta_handler = app.beta_toggle.connect('toggled', lambda *_: self.fail('unexpected channel change'))
        app.update_card = lambda item: namespace['update_card'](app, item)
        def children(widget):
            result = []
            child = widget.get_first_child()
            while child:
                result.append(child)
                child = child.get_next_sibling()
            return result
        for updates, count, grouped in (([held], 0, True), ([ready, held], 1, True),
                                        ([ready, {**held, 'deferred': False}], 2, False)):
            app.state['updates'] = updates
            namespace['render'](app)
            widgets = children(app.items)
            self.assertEqual(app.summary.get_label(), f'{count} available updates' if count else 'System update')
            groups = [widget for widget in widgets if isinstance(widget, Gtk.Expander)]
            self.assertEqual(bool(groups), grouped)
            self.assertEqual(app.apply.get_visible(), count > 0)
            if grouped:
                self.assertEqual(groups[0].get_label(), 'Waiting for compatibility (1)')
                self.assertFalse(groups[0].get_expanded())
                normal_cards = [widget for widget in widgets if widget.has_css_class('update-card')]
                self.assertEqual(len(normal_cards), count)

        namespace['beta'] = SimpleNamespace(REPO=Path('/nonexistent/disabled-beta'),
                                            RESTORING=Path('/nonexistent/restoring-beta'))
        app.state.update(release={'version': '2.1', 'supported': True}, rpm_check_ok=True)
        updater = dict(ready, name='infinity-updater', source='infinityos', arch='noarch')
        for entries, enabled in (([ready], True), ([held], True), ([], True),
                                 ([updater], False), ([held, updater], False)):
            app.state['updates'] = entries
            namespace['render'](app)
            self.assertTrue(app.release_apply.get_visible())
            self.assertEqual(app.release_apply.get_sensitive(), enabled)
            if not enabled:
                message = app.items.get_first_child().get_last_child().get_text()
                self.assertEqual(message, app.release_apply.get_tooltip_text())
            else:
                self.assertIsNone(app.release_apply.get_tooltip_text())
        app.state.pop('release')

        namespace['offline_status'] = lambda: {'pending': True, 'packages': [ready]}
        app.state['updates'] = [ready]
        namespace['render'](app)
        self.assertEqual(app.summary.get_text(), 'Restart to finish')
        self.assertFalse(app.apply.get_visible())
        downloaded, = children(app.items)
        self.assertEqual(downloaded.get_label(), 'Downloaded updates (1)')
        self.assertFalse(downloaded.get_expanded())
        self.assertEqual(len(children(downloaded.get_child())), 1)
        namespace['offline_status'] = lambda: {}
        failed = dict(kind='Flatpak system', name='org.example.Reader', version='1',
                      source='fedora', ref='app/org.example.Reader/x86_64/stable',
                      deferred=True, problem='Disk is full', retryable=True)
        app.on_apply = Mock()
        for updates in ([failed], [ready, failed]):
            app.state['updates'] = updates
            namespace['render'](app)
            widgets = children(app.items)
            self.assertEqual(app.apply.get_visible(), ready in updates)
            group, = [widget for widget in widgets if isinstance(widget, Gtk.Expander)]
            self.assertEqual(group.get_label(), 'Updates with problems (1)')
            self.assertTrue(group.get_expanded())
            details = children(group.get_child().get_first_child())
            self.assertEqual(details[-2].get_label(), 'Disk is full')
            details[-1].emit('clicked')
            selected = {**failed, 'pending': False}
            app.on_apply.assert_called_with(details[-1], selected)
            self.assertFalse(app.restart_ready)
            capture = Mock(return_value=[])
            apply_method = next(node for node in ast.walk(tree)
                                if isinstance(node, ast.FunctionDef) and node.name == 'on_apply')
            namespace['install_commands'] = capture
            exec(compile(ast.Module(body=[apply_method], type_ignores=[]), str(source), 'exec'), namespace)
            namespace['on_apply'](app, details[-1], selected)
            capture.assert_called_once_with([{**selected, 'deferred': False}])

        previously_failed = {**ready, 'phase': 'file_conflict'}
        namespace['offline_status'] = lambda: {
            'status': 'failed', 'phase': 'file_conflict', 'held_packages': [previously_failed]}
        app.state['updates'] = [ready]
        app.offline = True
        namespace['render'](app)
        widgets = children(app.items)
        self.assertEqual(app.summary.get_label(), 'System update')
        group = next(widget for widget in widgets if isinstance(widget, Gtk.Expander))
        self.assertEqual(group.get_label(), 'Updates with problems (1)')
        card = children(group.get_child())[1]
        self.assertEqual(children(card)[-1].get_label(), module.OFFLINE_FAILURE_PHASES['file_conflict'])
        self.assertFalse(app.apply.get_visible())
        self.assertFalse(app.restart_ready)
