"""Exercise the packaged wizard under a disposable GNOME session."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

SHARE = Path(__file__).resolve().parents[1] / "packages/infinity-setup/root/usr/share/infinityos"
sys.path[:0] = [str(SHARE / "welcome"), str(SHARE)]
import systems
import wizard
import welcome_mail
from gi.repository import GLib, Gtk


class WelcomeTests(unittest.TestCase):
    def test_windows_retry_finishes_docker_even_when_rpm_was_installed(self):
        backend, apps = systems.catalog()
        with patch.object(backend, "installed", return_value=True), patch.object(backend, "available", return_value=True), \
             patch.object(backend, "install") as install, patch.object(systems, "dock_launcher"), \
             patch.object(systems, "pin_launchers") as pin:
            systems.apply_choices(("Windows",), True, Mock())
            install.assert_not_called()
            pin.assert_not_called()
            systems.apply_choices(("Windows",), False, Mock())
            install.assert_called_once_with(apps["Windows"])
            pin.assert_called_once()

    def test_play_only_cannot_reinstall_removed_android(self):
        backend, apps = systems.catalog()
        with patch.object(backend, "installed", return_value=False) as installed, \
             patch.object(backend, "install") as install:
            with self.assertRaisesRegex(RuntimeError, "Android"):
                systems._apply_selected((systems.GOOGLE_PLAY,), False, Mock(), ())
            installed.assert_called_once_with(apps["Android"])
            install.assert_not_called()

    def test_mail_clients_match_architecture_in_preview_and_install(self):
        self.assertIn("Mozilla Thunderbird", systems.available_mail_clients("x86_64"))
        self.assertEqual(systems.available_mail_clients("aarch64"), ("GNOME Evolution",))
        with patch.object(systems, "available_mail_clients", return_value=("GNOME Evolution",)), \
             patch.object(systems, "verify_mail_accounts") as verify:
            for preview in (True, False):
                with self.assertRaisesRegex(RuntimeError, "Thunderbird"):
                    systems.apply_mail("Mozilla Thunderbird", ({"id": "test"},), preview, Mock())
            verify.assert_not_called()

    def test_revealed_qr_and_failed_setup_on_short_display(self):
        app = wizard.Wizard(preview=True)
        app.register(None)
        gtk = Gtk.Settings.get_default()
        animations = gtk.get_property("gtk-enable-animations")
        self.addCleanup(gtk.set_property, "gtk-enable-animations", animations)
        gtk.set_property("gtk-enable-animations", False)
        with patch.object(wizard.shared, "CatalogWatch"), patch.object(wizard.Goa.Client, "new"), \
             patch.object(wizard.Gst.ElementFactory, "make", return_value=None):
            app.activate()
        self.addCleanup(app.window.destroy)
        app.window.set_default_size(800, 600)
        app.advance()
        self.assertEqual(app.page, wizard.WIFI)
        wifi = app.wifi
        wifi.choose(None, wifi.demo[0])
        self.assertIsNotNone(wifi.password)
        app.back()
        self.assertIsNone(wifi.password)
        wifi.choose(None, wifi.demo[0])
        app.advance()
        self.assertFalse(app.next_btn.get_sensitive())
        wifi.refresh()
        self.assertTrue(wifi.online())
        self.assertTrue(app.next_btn.get_sensitive())
        app.advance()
        self.assertEqual(app.page, wizard.ACCOUNTS)
        self.assertTrue(wifi.cancel.is_cancelled())
        app.page = wizard.PHONE_PAGE
        app.render()
        def settle():
            loop = GLib.MainLoop()
            GLib.timeout_add(200, loop.quit)
            loop.run()
        settle()
        app.phone_info.get_prev_sibling().get_first_child().set_active(True)
        settle()
        adjustment = app.scroll.get_vadjustment()
        self.assertGreater(adjustment.get_value(), 0)
        ok, bounds = app.phone_info.compute_bounds(app.scroll)
        self.assertTrue(ok)
        self.assertLessEqual(bounds.get_y() + bounds.get_height(), app.scroll.get_height() + 1)
        app.page = wizard.REVIEW_PAGE
        app.selected.update(wizard.CHOICES)
        app.mail_accounts = ({"address": "test@example.test"},)
        app.finished("failed-" * 40)
        settle()
        self.assertEqual(adjustment.get_value(), 0)
        self.assertTrue(app.notice.get_visible())
        self.assertEqual(app.notice, app.body.get_first_child().get_next_sibling())
        self.assertLessEqual(app.notice.get_width(), app.scroll.get_width())
        self.assertEqual(app.statuses["Mozilla Thunderbird"].get_parent().get_next_sibling().get_text(),
                         "test@example.test")

    def test_mail_dock_position(self):
        settings = Mock()
        settings.get_strv.return_value = ["first", "play", "boat", "mail", "last"]
        with patch.object(systems.Gio.SettingsSchemaSource, "get_default", return_value=Mock()), \
             patch.object(systems.Gio.Settings, "new_full", return_value=settings), \
             patch.object(systems.Gio.Settings, "sync"):
            systems.pin_launchers(["mail"], index=2)
        settings.set_strv.assert_called_once_with("favorite-apps", ["first", "play", "mail", "boat", "last"])

    def test_mail_apply(self):
        import launcher_backend as backend

        accounts = ({"id": "demo"},)
        report = Mock()
        with patch.object(systems, "verify_mail_accounts") as verify, patch.object(backend, "install") as install:
            systems.apply_mail("Mozilla Thunderbird", accounts, True, report)
            verify.assert_not_called()
            install.assert_not_called()
        with tempfile.TemporaryDirectory() as temp:
            appdir = Path(temp) / "export/share/applications"
            appdir.mkdir(parents=True)
            desktop = appdir / "org.mozilla.thunderbird.desktop"
            desktop.touch()
            with patch.object(systems, "verify_mail_accounts", return_value=accounts), \
                 patch.object(backend, "installed", side_effect=[False, True]), \
                 patch.object(backend, "install") as install, \
                 patch.object(systems.subprocess, "run", return_value=Mock(returncode=0, stdout=temp)), \
                 patch.object(systems, "configure_thunderbird", side_effect=[RuntimeError("retry"), None]) as configure, \
                 patch.object(systems, "pin_launchers") as pin, \
                 patch.object(systems.Gio.DesktopAppInfo, "new_from_filename") as info:
                with self.assertRaisesRegex(RuntimeError, "retry"):
                    systems.apply_mail("Mozilla Thunderbird", accounts, False, report)
                pin.assert_not_called()
                systems.apply_mail("Mozilla Thunderbird", accounts, False, report)
                self.assertEqual(install.call_count, 1)
                configure.assert_called_with("org.mozilla.thunderbird", accounts)
                pin.assert_called_once_with([desktop.name], index=2)
                info.return_value.launch.assert_called_once()

    def test_thunderbird_keeps_existing_mail_and_skips_duplicates(self):
        with tempfile.TemporaryDirectory() as temp:
            profile = Path(temp)
            prefs = profile / "prefs.js"
            prefs.write_text('user_pref("mail.accountmanager.accounts", "account7");\n'
                             'user_pref("mail.account.lastKey", 9);\n'
                             'user_pref("mail.accountmanager.defaultaccount", "account7");\n'
                             'user_pref("mail.account.account7.server", "server1");\n'
                             'user_pref("mail.account.account7.identities", "id1");\n'
                             'user_pref("mail.identity.id1.useremail", "existing@example.test");\n')
            existing = {"address": "Existing@example.test"}
            new = {"provider": "ms_graph", "address": "new@example.test", "name": "Example"}
            welcome_mail.provision_profile(profile, [existing, new])
            contents = prefs.read_text()
            self.assertIn('"mail.account.lastKey", 10', contents)
            self.assertIn('"mail.accountmanager.accounts", "account7,account10"', contents)
            self.assertIn('"mail.accountmanager.defaultaccount", "account7"', contents)
            self.assertIn('"mail.server.server2.authMethod", 10', contents)
            self.assertIn('"mail.smtpserver.smtp1.try_ssl", 2', contents)
            welcome_mail.provision_profile(profile, [existing, new])
            self.assertEqual(contents, prefs.read_text())

    def test_release_label(self):
        for version, label in (("2.0", "_02"), ("2.1", "_02.1"), ("10.0.2", "_10.0.2"),
                               ("2.1<bad>", ""), ("", "")):
            with self.subTest(version=version), patch.object(wizard, "RELEASE_MARKER") as marker:
                marker.read_text.return_value = version
                self.assertEqual(wizard.release_label(), label)

    def test_onboarding(self):
        marker = Path(__file__).resolve().parents[1] / "root/usr/share/infinityos/image-release-version"
        self.enterContext(patch.object(wizard, "RELEASE_MARKER", marker))
        major, _, minor = marker.read_text().strip().partition(".")
        label = f"_{int(major):02d}" + (f".{minor}" if minor != "0" else "")
        polish = os.environ.get("LANGUAGE") == "pl"
        pages = (
            (f"Welcome to InfinityOS {label}", f"Witaj w InfinityOS {label}"),
            ("Connect to Wi-Fi", "Połącz się z Wi-Fi"),
            ("Which accounts would you like to connect?", "Z którymi usługami chcesz połączyć swoje konto?"),
            ("What’s on the menu today?", "Co dziś w menu?"),
            ("Couch mode: engaged. Grab your controller.", "Czas na kanapę. Chwyć kontroler!"),
            ("Connect your phone", "Połącz telefon"),
            ("InfinityOS is secured by default.", "InfinityOS chroni Cię od samego początku."),
            ("InfinityTerminal, at your service.", "InfinityTerminal do usług."),
            ("Your system, your rules.", "Twój system, Twoje zasady."),
            ("Review your setup", "Sprawdź swój wybór"),
        )
        def labels(widget):
            if isinstance(widget, Gtk.Label):
                yield widget.get_text()
            for child in widget:
                yield from labels(child)

        app = wizard.Wizard()
        app.register(None)
        with tempfile.TemporaryDirectory() as temp, patch.object(wizard, "MARKER", Path(temp) / "complete"):
            with patch.object(wizard.shared, "CatalogWatch"), patch.object(wizard.Goa.Client, "new"), patch.object(wizard, "ICONS", SHARE / "launcher-icons"):
                with patch.object(Gtk.Window, "fullscreen", autospec=True) as fullscreen:
                    app.activate()
                    fullscreen.assert_called_once()
                    with patch.object(app, "get_active_window", return_value=app.window):
                        fullscreen.reset_mock()
                        app.activate()
                        fullscreen.assert_called_once()
            for index, titles in enumerate(pages):
                self.assertEqual(app.page, index)
                self.assertIn(titles[polish], list(labels(app.body)))
                if index == wizard.WELCOME:
                    self.assertFalse(app.back_btn.get_visible())
                    self.assertEqual(app.next_btn.get_label(), "Dalej" if polish else "Next")
                if index == wizard.WIFI:
                    self.assertEqual(app.next_btn.get_label(), "Pomiń na razie" if polish else "Skip for now")
                    self.assertTrue(app.next_btn.get_sensitive())
                if index == wizard.ACCOUNTS:
                    self.assertIsNone(app.wifi)
                    self.assertEqual(len(app.provider_rows), 8)
                    row, _ = app.provider_rows["google"]
                    self.assertFalse(row.get_sensitive())
                    app.supported["google"] = True
                    app.update_providers()
                    self.assertTrue(row.get_sensitive())
                    self.assertFalse(app.mail_option.get_reveal_child())
                    obj = wizard.Goa.ObjectSkeleton.new("/org/gnome/OnlineAccounts/Accounts/sample")
                    account = wizard.Goa.AccountSkeleton(provider_type="google", id="sample",
                                                         identity="mail@example.test")
                    obj.set_account(account)
                    app.client = Mock()
                    app.client.get_accounts.return_value = [obj]
                    app.sync_accounts()
                    self.assertFalse(app.mail_option.get_reveal_child())
                    obj.set_mail(wizard.Goa.MailSkeleton(email_address="mail@example.test"))
                    app.sync_accounts()
                    self.assertTrue(app.mail_option.get_reveal_child())
                    self.assertFalse(app.mail_check.get_active())
                    app.mail_check.set_active(True)
                    self.assertIn("GNOME Evolution", app.selected)
                    app.mail_dropdown.set_selected(1)
                    self.assertEqual(app.selected, {"Mozilla Thunderbird"})
                    self.assertIn("mail@example.test", app.mail_hint.get_text())
                    app.next_btn.emit("clicked")
                    app.back_btn.emit("clicked")
                    self.assertTrue(app.mail_check.get_active())
                    self.assertEqual(app.mail_dropdown.get_selected(), 1)
                    account.props.mail_disabled = True
                    app.sync_accounts()
                    self.assertFalse(app.mail_option.get_reveal_child())
                    self.assertFalse(app.selected)

                if index == wizard.SYSTEMS:
                    _, apps = systems.catalog()
                    windows = app.play_option.get_prev_sibling().get_first_child().get_next_sibling()
                    self.assertFalse(app.docker_info.get_reveal_child())
                    windows.set_active(True)
                    self.assertTrue(app.docker_info.get_reveal_child())
                    self.assertIn("root", app.docker_info.get_child().get_text())
                    windows.set_active(False)
                    self.assertFalse(app.docker_info.get_reveal_child())
                    app.shared_state_changed({apps["Android"]: True, apps["Windows"]: True}, {}, {})
                    tile = app.play_option.get_prev_sibling().get_first_child()
                    self.assertTrue(tile.get_active())
                    self.assertFalse(tile.get_sensitive())
                    self.assertTrue(tile.get_next_sibling().get_active())
                    self.assertIn("Już zainstalowano" if polish else "Already installed", " ".join(labels(tile)))
                    self.assertTrue(app.play_check.get_sensitive())
                    app.play_check.set_active(True)
                    self.assertEqual(app.selected, {systems.GOOGLE_PLAY})
                    app.shared_state_changed({}, {}, {})
                    self.assertFalse(app.selected)
                    self.assertFalse(app.play_option.get_reveal_child())
                    app.shared_state_changed({apps["Android"]: True}, {}, {})
                    app.play_check.set_active(True)
                    app.shared_state_changed({apps["Android"]: True, apps[systems.GOOGLE_PLAY]: True}, {}, {})
                    self.assertTrue(app.play_check.get_active())
                    self.assertFalse(app.play_check.get_sensitive())
                    self.assertFalse(app.selected)
                    app.shared_state_changed({}, {}, {})
                    tile = app.play_option.get_prev_sibling().get_first_child()
                    tile.set_active(True)
                    self.assertTrue(app.play_option.get_reveal_child())
                    app.play_check.set_active(True)
                if index == wizard.PHONE_PAGE:
                    self.assertFalse(app.phone_info.get_reveal_child())
                    tile = app.phone_info.get_prev_sibling().get_first_child()
                    tile.set_active(True)
                    self.assertTrue(app.phone_info.get_reveal_child())
                    self.assertIn("KDE Connect", " ".join(labels(app.phone_info)))
                    self.assertIn("sparowanie" if polish else "request pairing", " ".join(labels(app.phone_info)))
                    store_box = app.phone_info.get_child().get_last_child()
                    qr, selector = store_box.get_first_child(), store_box.get_last_child()
                    self.assertTrue(qr.get_file().get_path().endswith("google-play-qr.svg"))
                    selector.get_last_child().set_active(True)
                    self.assertEqual(app.phone_platform, "iOS")
                    self.assertTrue(qr.get_file().get_path().endswith("app-store-qr.svg"))
                    self.assertIn("App Store", qr.get_alternative_text())
                    help_text = " ".join(labels(app.phone_info))
                    self.assertIn("App Store", help_text)
                    self.assertNotIn("F-Droid", help_text)
                    self.assertIn("\n\nJeśli" if polish else "\n\nIf GSConnect", help_text)
                    tile.set_active(False)
                    self.assertFalse(app.phone_info.get_reveal_child())
                    self.assertNotIn(systems.PHONE, app.selected)
                    tile.set_active(True)
                    app.next_btn.emit("clicked")
                    app.back_btn.emit("clicked")
                    self.assertTrue(app.phone_info.get_reveal_child())
                    self.assertEqual(app.phone_platform, "iOS")
                    store_box = app.phone_info.get_child().get_last_child()
                    self.assertTrue(store_box.get_last_child().get_last_child().get_active())
                    store_box.get_last_child().get_first_child().set_active(True)
                    self.assertIn("F-Droid", " ".join(labels(app.phone_info)))
                if index == wizard.TEAM:
                    copy = " ".join(labels(app.body))
                    self.assertIn("Tworzymy ten system razem" if polish else "social channels. We’re building", copy)
                if index == wizard.TV:
                    info = app.emulator_info
                    emulators = info.get_prev_sibling().get_first_child()
                    self.assertFalse(info.get_reveal_child())
                    emulators.set_active(True)
                    self.assertTrue(info.get_reveal_child())
                    hint = " ".join(labels(info))
                    self.assertIn("W katalogu domowym znajdziesz folder Emulation." if polish else
                                  "Open Emulation in your home folder.", hint)
                    self.assertIn("roms", hint)
                    self.assertIn("bios", hint)
                    emulators.set_active(False)
                    self.assertFalse(info.get_reveal_child())
                    self.assertNotIn("TRYB KANAPOWY WŁĄCZONY." if polish else "COUCH MODE ENGAGED.", list(labels(app.body)))
                    app.back_btn.emit("clicked")
                    self.assertTrue(app.play_check.get_active())
                    app.next_btn.emit("clicked")
                if index < len(pages) - 1:
                    app.next_btn.emit("clicked")
            self.assertEqual(app.selected, {"Android", systems.GOOGLE_PLAY, systems.PHONE})
            backend, _ = systems.catalog()
            installed = set()
            attempts = []
            def install(item):
                attempts.append(item.kind)
                if item.kind == "droidloom-gapps" and attempts.count(item.kind) == 1:
                    raise RuntimeError("test failure")
                installed.add(item.kind)
            def finish():
                app.next_btn.emit("clicked")
                while app.busy:
                    GLib.MainContext.default().iteration(True)
            with patch.object(backend, "installed", side_effect=lambda app: app.kind in installed), \
                 patch.object(backend, "install", side_effect=install), \
                 patch.object(systems, "dock_launcher", return_value="play.desktop"), \
                 patch.object(systems, "pin_launchers") as pin, \
                 patch.object(wizard.Gio.DesktopAppInfo, "new") as phone_shortcut:
                app.preview = True
                finish()
                phone_shortcut.assert_not_called()
                self.assertEqual(attempts, [])
                self.assertFalse(wizard.MARKER.exists())
                app.back_btn.emit("clicked")
                app.next_btn.emit("clicked")
                app.preview = False
                finish()
                self.assertFalse(wizard.MARKER.exists())
                phone_shortcut.assert_not_called()
                self.assertEqual(app.next_btn.get_label(), "Spróbuj ponownie" if polish else "Retry")
                finish()
                self.assertTrue(wizard.MARKER.exists())
                self.assertEqual(attempts, ["droidloom", "droidloom-gapps", "droidloom-gapps", "gsconnect"])
                pin.assert_called_once_with(["play.desktop"])
                phone_shortcut.assert_called_once_with("org.infinityos.AndroidPhoneConnect.desktop")
                phone_shortcut.return_value.launch.assert_called_once()
            app.stop_music()
            app.window.destroy()


if __name__ == "__main__":
    unittest.main()
