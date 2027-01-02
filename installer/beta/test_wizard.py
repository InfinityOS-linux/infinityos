"""Exercise the GTK wizard on a test display, without a disk, daemon or gamepad."""
import os
import unittest
from layout import geometry, suggested, GIB
from unittest.mock import Mock, patch


@unittest.skipUnless(os.environ.get('CHROMA_TEST_DISPLAY') == '1', 'Run on a test GTK display')
class WizardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from ui import Gtk, Gio
        cls.app = Gtk.Application(flags=Gio.ApplicationFlags.NON_UNIQUE)
        cls.app.register(None)

    def setUp(self):
        from ui import Gamepad, Wizard, Music
        silence = patch.object(Music, 'start')
        silence.start()
        self.addCleanup(silence.stop)
        with (patch.object(Gamepad, 'connect', return_value=False),
              patch.object(Wizard, 'poll', return_value=False),
              patch('ui.initial_language', return_value='English (US)')):
            self.win = Wizard(self.app)
        self.addCleanup(self.win.destroy)
        self.win.set_default_size(1024, 768)
        self.win.motion = False
        self.win.status = dict(phase='ready', disk=geometry(48 * GIB), token='review')
        self.win.send = Mock()
        self.pad = self.win.pad
        self.pad.pad = True
        self.win.go(1)

    def press(self, sequence):
        for key in sequence.split():
            self.pad.input(key)

    def test_controller_defaults_and_cancel(self):
        self.press('accept accept right')
        self.assertEqual(self.win.lang, 'Polski')
        self.assertEqual(self.win.key, 'pl')
        self.assertEqual(self.win.zone, 'Europe/Warsaw')
        self.assertTrue(self.win.secondary())
        self.press('back')
        self.assertEqual(self.win.lang, 'English (US)')
        self.assertEqual(self.win.zone, 'America/New_York')
        self.assertFalse(self.win.secondary())
        self.press('accept right accept right right accept')
        self.assertFalse(self.win.secondary())
        self.press('right accept')
        self.assertTrue(self.win.editing)
        self.win.send.assert_not_called()

    def fill_account(self):
        self.assertEqual(self.win.step, 4)
        for field, text in zip(self.win.profile.fields, ('chromatest', 'test only', 'test only')):
            field.set_text(text)
        self.assertTrue(self.win.next.is_sensitive())
        self.win.go(5)
        self.assertEqual(self.win.step, 5)

    def test_encryption_review_and_commit(self):
        from ui import Gtk
        win = self.win
        win.go(3)
        editor = win.editor
        self.assertFalse(editor.encrypt_check.get_active())
        self.pad.index = self.pad.items.index(editor.encrypt_check)
        self.press('right')
        self.assertNotIn(self.pad.items[self.pad.index], editor.entries)
        self.press('left accept')
        self.assertTrue(editor.encrypted)
        self.assertFalse(win.next.is_sensitive())
        first, repeat = editor.entries
        secret = 'example disk key'
        first.set_text(secret)
        repeat.set_text('mismatch')
        win.go(4)
        self.assertEqual(win.step, 3)
        self.assertFalse(win.next.is_sensitive())
        repeat.set_text(secret)
        self.assertTrue(win.next.is_sensitive())
        editor.switch(win, 'custom')
        self.assertTrue(editor.valid())
        win.go(4)
        self.fill_account()

        def labels(widget):
            if isinstance(widget, Gtk.Label):
                yield widget.get_text()
            for child in widget:
                yield from labels(child)

        review = ' '.join(labels(win.scroll))
        self.assertIn('LUKS2', review)
        self.assertNotIn(secret, review)
        self.assertNotIn('test only', review)
        win.arm_at = 0
        win.commit()
        win.commit()
        win.send.assert_called_once()
        data = win.send.call_args.args[0]
        self.assertTrue(data['encrypted'])
        self.assertEqual(data['passphrase'], secret)
        self.assertEqual(data['account']['password'], 'test only')
        self.assertEqual([field.get_text() for field in editor.entries], ['', ''])

    def test_disable_and_change_drive_clear_keys(self):
        win = self.win
        win.go(3)
        editor = win.editor
        for change in ('disable', 'drive'):
            editor.encrypt_check.set_active(True)
            for field in editor.entries:
                field.set_text('example disk key')
            if change == 'disable':
                editor.encrypt_check.set_active(False)
                self.assertTrue(win.next.is_sensitive())
            else:
                win.receive(dict(win.status, token='different'))
                self.assertIsNot(win.editor, editor)
                self.assertFalse(win.editor.encrypted)
            self.assertEqual([field.get_text() for field in editor.entries], ['', ''])

    def test_pc_drive_selection(self):
        win = self.win
        win.status = dict(phase='select',token='pick',
                          drives=[dict(key='key',title='NVMe SSD',gib=48)])
        win.go(3)
        self.assertFalse(win.next.get_visible())
        self.press('accept')
        win.send.assert_called_once_with(dict(op='select',key='key',token='pick'))
        win.status = dict(phase='ready',token='selected',
                          disk=dict(geometry(48*GIB),device='/dev/nvme0n1',title='NVMe SSD'))
        win.refresh()
        self.assertEqual(win.editor.choice['mode'],'auto')
        self.assertTrue(win.next.get_visible())
        win.editor.switch(win,'erase')
        win.go(4)
        self.fill_account()
        self.assertIn('/dev/nvme0n1',win.erase_check.get_label())
        self.assertFalse(win.confirmed())

    def test_tracker_keeps_numbers_circular(self):
        from ui import GLib
        self.win.present()
        self.win.go(3)
        tracker = self.win.bar.get_center_widget()
        numbers = [child for child in tracker if child.has_css_class('number')]
        self.assertEqual([n.get_text() for n in numbers], list('12345'))
        context = GLib.MainContext.default()
        deadline = GLib.get_monotonic_time() + 2000000
        while not numbers[-1].get_width() and GLib.get_monotonic_time() < deadline:
            context.iteration(False)
            GLib.usleep(4000)
        for n, state in zip(numbers, ('done', 'done', 'current', 'future', 'future')):
            self.assertTrue(n.has_css_class(state))
            self.assertGreaterEqual(n.get_width(), 34)
            self.assertEqual(n.get_width(), n.get_height())

    def test_switching_language_rebuilds_labels_and_disk_warnings(self):
        from locale_data import LANGUAGES
        win = self.win
        for name, (code, *_) in LANGUAGES.items():
            with self.subTest(locale=code):
                win.language(name)
                english = code.startswith('en_')
                self.assertEqual(win.next.get_label() == 'Next   →', english)
                self.assertEqual(win.get_title() == 'InfinityOS Installer', english)
                win.go(3)
                warning = win.tr('Erase everything on {device}', 'Usuń wszystko z dysku {device}')
                self.assertIn('/dev/test', warning.format(device='/dev/test'))
                self.assertEqual(warning.startswith('Erase everything'), english)
        win.send.assert_not_called()

    def test_regional_search_filters_and_selects_on_first_open(self):
        from ui import GLib, Gtk
        win = self.win
        win.present()
        win.go(2)

        def descendants(widget, kind):
            for child in widget:
                if isinstance(child, kind):
                    yield child
                yield from descendants(child, kind)

        def choose(index, query, expected):
            # Each selection rebuilds the regional page. Use its new controls.
            dropdown = [item for item in self.pad.items if isinstance(item, Gtk.DropDown)][index]
            dropdown.activate()
            search = next(descendants(dropdown, Gtk.SearchEntry))
            results = next(descendants(dropdown, Gtk.ListView))
            model = results.get_model()
            self.assertGreater(model.get_n_items(), 1)
            search.set_text(query)
            deadline = GLib.get_monotonic_time() + 2_000_000
            while model.get_n_items() != 1 and GLib.get_monotonic_time() < deadline:
                GLib.MainContext.default().iteration(False)
                GLib.usleep(4000)
            self.assertEqual(model.get_n_items(), 1, query)
            self.assertEqual(model.get_item(0).get_string(), expected)
            results.emit('activate', 0)

        choose(0, 'pol', 'Polski')
        self.assertEqual(win.lang, 'Polski')
        win.manual(editing=True)
        choose(1, 'fran', 'Français')
        self.assertEqual(win.key, 'fr')
        choose(2, 'new york', 'America/New York')
        self.assertEqual(win.zone, 'America/New_York')
        win.send.assert_not_called()

    def test_language_animation(self):
        from ui import GLib
        self.win.motion = True
        self.win.present()
        self.win.go(2)
        globe = self.win.globe
        self.assertTrue(globe.tick)
        self.win.language('日本語')
        self.win.language('Polski')
        self.assertIs(self.win.globe, globe)
        self.assertEqual(globe.locale, 'pl_PL')
        self.assertEqual(self.win.zone, 'Europe/Warsaw')
        context = GLib.MainContext.default()
        deadline = GLib.get_monotonic_time() + 4000000
        while globe.tick and GLib.get_monotonic_time() < deadline:
            context.iteration(False)
            GLib.usleep(4000)
        self.assertFalse(globe.tick)
        self.assertEqual(globe.progress, 1)
        self.win.manual(editing=True)
        self.assertFalse(globe.tick)
        self.win.go(1)
        self.win.go(2)
        self.assertIsNot(self.win.globe, globe)
        self.assertEqual(self.win.globe.label_state(), ("pl_PL", 1.))

    def test_music_fades_and_playback_error(self):
        from music import level
        self.assertEqual(level(0, 100), 0)
        self.assertEqual(level(3, 100), .225)
        self.assertEqual(level(12, None), .45)
        self.assertEqual(level(93, 100), .225)
        self.assertEqual(level(101, 100), 0)
        audio = self.win.music
        audio.gst = Mock()
        audio.gst.MessageType.ERROR = 1
        audio.gst.MessageType.EOS = 2
        player = audio.player = Mock()
        player.get_bus.return_value.pop_filtered.return_value.type = 1
        self.assertFalse(audio.update())
        player.set_state.assert_called_once_with(audio.gst.State.NULL)
        self.assertIsNone(audio.player)
        self.assertTrue(audio.failed)
        self.assertFalse(self.win.sound.get_sensitive())

    def test_sound_across_steps(self):
        win = self.win
        self.assertFalse(win.music.muted)
        win.sound.emit('clicked')
        self.assertTrue(win.music.muted)
        win.go(2)
        win.language('Polski')
        self.assertEqual(win.sound.get_tooltip_text(), 'Włącz muzykę')
        win.go(6)
        self.press('clips')
        self.assertFalse(win.music.muted)
        self.assertEqual(win.sound.get_tooltip_text(), 'Wycisz muzykę')
        win.music.unavailable()
        self.assertFalse(win.sound.get_sensitive())
        self.assertEqual(win.step, 6)
        win.send.assert_not_called()

    def test_opening_and_reduced_motion(self):
        from welcome import Signature
        logo = Signature()
        self.assertTrue(logo.update(0))
        self.assertEqual((logo.trace, logo.lift), (0., 1.))
        self.assertTrue(logo.update(750))
        self.assertAlmostEqual(logo.trace, .5)
        self.assertFalse(logo.update(2200))
        self.assertEqual((logo.blend, logo.lift), (1., 0.))
        self.assertFalse(self.win.tick)

    def test_slides_follow_install_status(self):
        from ui import slides
        win = self.win
        win.receive(dict(phase='Installing system files'))
        self.assertEqual(len(win.pages), 7)
        self.assertFalse(win.tick)
        for expected in [1, 2, 3, 4, 5, 0]:
            win.advance_at = 0
            win.install_tick()
            self.assertEqual(win.slide, expected)
            self.assertEqual(win.stories.get_visible_child(), win.pages[expected])
        win.receive(dict(phase='blocked', offline=True, message='Reconnecting'))
        win.advance_at = 0
        win.install_tick()
        self.assertEqual(win.slide, 0)
        self.assertEqual(win.info.get_text(), 'Reconnecting')
        for phase in slides.FINISHING:
            win.receive(dict(phase=phase))
            win.advance_at = 0
            win.install_tick()
            self.assertEqual(win.slide, 6)
            self.assertEqual(win.info.get_text(), phase)
        win.receive(dict(phase='done'))
        self.assertEqual(win.step, 7)
        self.assertFalse(win.install_timer)
        win.send.assert_not_called()

    @patch('ui.subprocess.Popen')
    def test_restart_requires_explicit_selection_after_success(self, launch):
        win = self.win
        win.receive(dict(phase='done'))
        self.assertEqual(len(self.pad.items), 1)
        self.assertEqual(self.pad.items[0].get_label(), 'Restart')
        launch.assert_not_called()
        self.pad.items[0].emit('clicked')
        launch.assert_called_once_with(['systemctl', 'reboot'])

        launch.reset_mock()
        win.lang = 'Polski'
        win.go(7)
        self.assertEqual(self.pad.items[0].get_label(), 'Uruchom ponownie')
        self.press('accept')
        launch.assert_called_once_with(['systemctl', 'reboot'])

    def test_install_failure_interrupts_transition(self):
        win = self.win
        win.motion = True
        win.lang = 'Polski'
        win.receive(dict(phase='Installing system files'))
        win.receive(dict(phase='Checking the installed system'))
        self.assertEqual(win.slide, 6)
        self.assertEqual(win.info.get_text(), 'Sprawdzanie instalacji')
        self.assertTrue(win.tick)
        win.receive(dict(phase='failed', message='Test interruption'))
        self.assertEqual(win.step, 7)
        self.assertFalse(win.install_timer)
        self.assertIsNone(win.stories)
        win.send.assert_not_called()

    def test_poll_race_and_disconnect(self):
        win = self.win
        win.go(3)
        win.go(4)
        self.fill_account()
        win.arm_at = 0
        win.busy = True
        win.commit()
        win.commit()
        self.assertEqual(win.step, 6)
        win.send.assert_not_called()
        win.receive(dict(win.status))
        win.send.assert_called_once()
        self.assertEqual(win.send.call_args.args[0]['op'], 'install')
        win.receive(dict(phase='blocked', offline=True, message='Reconnecting'))
        self.assertEqual(win.step, 6)
        self.assertEqual(win.info.get_text(), 'Reconnecting')
        win.receive(dict(phase='Installing system files'))
        win.receive(dict(phase='done'))
        self.assertEqual(win.step, 7)
        win.send.assert_called_once()

    def test_poll_expired_before_submit(self):
        win = self.win
        win.go(3)
        win.go(4)
        self.fill_account()
        win.arm_at = 0
        win.busy = True
        win.commit()
        win.receive(dict(win.status, token='different'))
        win.send.assert_not_called()
        self.assertIsNone(win.pending)
        self.assertEqual(win.step, 3)

    def test_drive_click_during_poll(self):
        win = self.win
        win.status = dict(phase='select',token='list',drives=[dict(title='Disk',gib=48,key='disk')])
        win.go(3)
        win.busy = True
        win.choose_drive('disk')
        win.choose_drive('other')
        win.receive(win.status)
        win.send.assert_called_once_with(dict(op='select', key='disk', token='list'))
        win.receive(dict(phase='ready', token='selected', disk=geometry(48*GIB)))
        self.assertTrue(win.scroll.get_sensitive())

    def test_controller_typing(self):
        from ui import GLib
        self.win.go(3)
        self.win.go(4)
        self.win.present()
        context = GLib.MainContext.default()
        while context.pending():
            context.iteration(False)
        self.press('accept accept right accept')
        self.assertEqual(self.win.profile.username, 'qw')
        self.press('previous back')
        self.assertEqual(self.win.profile.username, 'q')
        self.assertIsNone(self.pad.keyboard)
        self.press('right accept up up accept down down accept back')
        self.assertEqual(self.win.profile.password, 'Q')
        self.assertFalse(self.win.next.is_sensitive())
        self.win.send.assert_not_called()

    def test_account_required_and_avatar(self):
        self.win.go(3)
        self.win.go(5)
        self.assertEqual(self.win.step, 4)
        self.assertFalse(self.win.next.is_sensitive())
        self.pad.index = 1
        self.press('down up accept')
        self.assertEqual(self.win.profile.avatar,'chad')
        name, password, repeat = self.win.profile.fields
        name.set_text('root')
        password.set_text('test only')
        repeat.set_text('test only')
        self.assertFalse(self.win.next.is_sensitive())
        name.set_text('chromatest')
        repeat.set_text('not matching')
        self.assertFalse(self.win.next.is_sensitive())
        self.fill_account()
        self.assertEqual(self.win.profile.avatar,'chad')
        self.win.go(6)
        self.assertEqual(self.win.profile.password, '')
        self.assertFalse(self.win.profile.fields)
        self.win.send.assert_not_called()

    def test_format_requires_explicit_confirmation(self):
        self.win.status['disk'].update(gaps=[], kept=[[2048,48*GIB-4096,1]])
        self.win.go(3)
        self.assertIsNone(self.win.editor.choice)
        self.assertFalse(self.win.next.is_sensitive())
        self.press('accept')
        self.assertEqual(self.win.editor.choice['mode'],'erase')
        self.win.go(4)
        self.fill_account()
        self.win.arm_at = 0
        self.win.commit()
        self.win.send.assert_not_called()
        self.press('right accept')
        self.assertTrue(self.win.confirmed())
        self.press('back')
        self.win.go(5)
        self.assertFalse(self.win.confirmed())
        self.win.arm_at = 0
        self.press('right accept right accept')
        self.win.send.assert_called_once()
        self.assertIs(self.win.send.call_args.args[0]['erase_confirmed'], True)

    def test_controller_review_needs_deliberate_choice(self):
        self.press('accept left accept accept')
        self.fill_account()
        self.assertEqual(self.pad.index, 0)
        self.press('accept')
        self.assertEqual(self.win.step, 4)
        self.press('right right right right accept right accept')
        self.win.send.assert_not_called()
        self.win.arm_at = 0
        self.win.refresh()
        reviewed = self.win.profile.data()
        self.press('accept accept')
        self.assertEqual(self.win.profile.password, '')
        self.win.send.assert_called_once_with(dict(op='install', account=reviewed, encrypted=False, erase_confirmed=False, layout=suggested(self.win.status['disk']), token='review', lang='English (US)',
                                                   key='us', zone='America/New_York', extra=True))

    def test_blocked_or_changed_disk(self):
        self.win.status = dict(phase='blocked', message='Requires an empty disk')
        self.win.go(3)
        self.press('accept')
        self.assertEqual(self.win.step, 3)
        self.win.status = dict(phase='ready', token='first', disk=geometry(48*GIB))
        self.win.refresh()
        self.press('accept')
        self.fill_account()
        self.win.arm_at = 0
        self.win.status['token'] = 'another'
        self.win.refresh()
        self.press('right accept')
        self.win.commit()
        self.win.send.assert_not_called()

    def test_custom_layout_and_review(self):
        self.win.go(3)
        editor = self.win.editor
        editor.switch(self.win, 'custom')
        editor.size.set_value(46)
        editor.separate.set_active(True)
        editor.home.set_value(5)
        self.assertEqual(editor.choice['home'], 5*GIB)
        self.win.go(4)
        self.fill_account()
        self.assertEqual(self.win.reviewed['size'], 46*GIB)
        self.win.go(3)
        self.assertEqual(editor.home.get_value(), 5)
        editor.switch(self.win,'auto')
        self.assertEqual(editor.choice, suggested(editor.disk))
        self.win.send.assert_not_called()

    def test_controller_gap_and_sizes(self):
        self.win.status['disk'] = dict(sectors=128*GIB, kept=[[45*GIB, 23*GIB, 1]],
            gaps=[[2048,45*GIB-2048],[68*GIB,60*GIB-2048]])
        self.win.go(3)
        self.press('right right right accept')
        editor = self.win.editor
        self.assertEqual(editor.choice['mode'], 'custom')
        self.press('right accept left accept')
        self.assertEqual(editor.choice['start'], 2048)
        self.press('right accept left accept')
        self.assertEqual(editor.choice['size'], 44*GIB)
        self.press('right accept')
        self.assertEqual(editor.choice['home'], 4*GIB)
        self.press('left accept right back')
        self.assertEqual(editor.choice['size'], 44*GIB)
        self.win.send.assert_not_called()

    def test_all_steps_and_motion(self):
        from ui import Reveal, Gtk
        reveal = Reveal(Gtk.Label(label='Test'), 250, 950, 24, .1)
        self.assertTrue(reveal.update(249))
        self.assertEqual(reveal.get_opacity(), 0)
        self.assertTrue(reveal.update(725))
        self.assertTrue(0 < reveal.get_opacity() < 1)
        self.assertFalse(reveal.update(1200))
        self.assertEqual(reveal.get_opacity(), 1)
        for phase in ('done','failed'):
            self.win.status = dict(phase=phase)
            self.win.go(6)
            self.assertFalse(self.pad.items)
            self.win.go(7)
            self.assertEqual(len(self.pad.items), 1)
        self.win.send.assert_not_called()


if __name__ == '__main__':
    unittest.main()
