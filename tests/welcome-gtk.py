"""Exercise the packaged wizard under a disposable GNOME session."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SHARE = Path(__file__).resolve().parents[1] / "packages/infinity-setup/root/usr/share/infinityos"
sys.path[:0] = [str(SHARE / "welcome"), str(SHARE)]
import systems
import wizard
from gi.repository import GLib, Gtk


class WelcomeTests(unittest.TestCase):
    def test_onboarding(self):
        polish = os.environ.get("LANGUAGE") == "pl"
        pages = (
            ("Welcome to InfinityOS _02", "Witaj w InfinityOS _02"),
            ("Are there any services You want to login?", "Z którymi usługami chcesz połączyć swoje konto?"),
            ("What’s on the menu today?", "Co dziś w menu?"),
            ("COUCH MODE ENGAGED.", "TRYB KANAPOWY WŁĄCZONY."),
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
            with patch.object(wizard.Goa.Client, "new"), patch.object(wizard, "ICONS", SHARE / "launcher-icons"):
                app.activate()
            for index, titles in enumerate(pages):
                self.assertEqual(app.page, index)
                self.assertIn(titles[polish], list(labels(app.body)))
                if index == 0:
                    self.assertFalse(app.back_btn.get_visible())
                    self.assertEqual(app.next_btn.get_label(), "Dalej" if polish else "Next")
                if index == 1:
                    self.assertEqual(len(app.provider_rows), 8)
                    row, _ = app.provider_rows["google"]
                    self.assertFalse(row.get_sensitive())
                    app.supported["google"] = True
                    app.update_providers()
                    self.assertTrue(row.get_sensitive())
                if index == 2:
                    tile = app.play_option.get_prev_sibling().get_first_child()
                    tile.set_active(True)
                    self.assertTrue(app.play_option.get_reveal_child())
                    app.play_check.set_active(True)
                if index == 6:
                    copy = " ".join(labels(app.body))
                    self.assertIn("Tworzymy ten system razem" if polish else "social channels. We’re building", copy)
                if index == 3:
                    app.back_btn.emit("clicked")
                    self.assertTrue(app.play_check.get_active())
                    app.next_btn.emit("clicked")
                if index < len(pages) - 1:
                    app.next_btn.emit("clicked")
            self.assertEqual(app.selected, {"Android", systems.GOOGLE_PLAY})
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
                 patch.object(systems, "pin_launchers") as pin:
                app.preview = True
                finish()
                self.assertEqual(attempts, [])
                self.assertFalse(wizard.MARKER.exists())
                app.back_btn.emit("clicked")
                app.next_btn.emit("clicked")
                app.preview = False
                finish()
                self.assertFalse(wizard.MARKER.exists())
                self.assertEqual(app.next_btn.get_label(), "Spróbuj ponownie" if polish else "Retry")
                finish()
                self.assertTrue(wizard.MARKER.exists())
                self.assertEqual(attempts, ["droidloom", "droidloom-gapps", "droidloom-gapps"])
                pin.assert_called_once_with(["play.desktop"])
            app.stop_music()
            app.window.destroy()


if __name__ == "__main__":
    unittest.main()
