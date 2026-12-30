"""Cross-window notifications and post-install session guidance."""
import json
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

SHARE = Path(__file__).resolve().parents[1] / "packages/infinity-setup/root/usr/share/infinityos"
sys.path.insert(0, str(SHARE))
import launcher_shared as shared
from launcher_phone import PANEL_UUID, UUID
from gi.repository import GLib


class SharedCatalogTests(unittest.TestCase):
    def test_winboat_login_notice_only_for_new_group_access(self):
        windows = shared.catalog()[1]["Windows"]
        gid = shared.os.getgid() + 1
        with patch.object(shared.grp, "getgrnam", return_value=Mock(gr_gid=gid)), \
             patch.object(shared.os, "getgroups", return_value=[]) as session, \
             patch.object(shared.os, "getgrouplist", return_value=[]) as saved:
            self.assertEqual(shared.session_notices([windows]), {})
            saved.return_value = [gid]
            self.assertEqual(shared.session_notices([windows]), {windows: shared.WINBOAT_LOGIN})
            session.return_value = [gid]
            self.assertEqual(shared.session_notices([windows]), {})

    def test_notice_follows_shell_discovery(self):
        metadata = Path(__file__).resolve().parents[1] / "root/usr/share/gnome-shell/extensions" / PANEL_UUID / "metadata.json"
        version = json.loads(metadata.read_text())["version"]
        phone = shared.catalog()[1][shared.PHONE]
        reply = Mock()
        bus = Mock()
        bus.call_sync.return_value = reply
        with patch.object(shared.Gio, "bus_get_sync", return_value=bus):
            reply.unpack.return_value = ({},)
            self.assertEqual(shared.session_notices([phone]), {phone: shared.PHONE_LOGIN})
            reply.unpack.return_value = ({UUID: {"state": 1}},)
            self.assertEqual(shared.session_notices([phone]), {phone: shared.PHONE_LOGIN})
            reply.unpack.return_value = ({UUID: {"state": 1}, PANEL_UUID: {"state": 1, "version": version - 1}},)
            self.assertEqual(shared.session_notices([phone]), {phone: shared.PHONE_LOGIN})
            reply.unpack.return_value = ({UUID: {"state": 2}, PANEL_UUID: {"state": 1, "version": version}},)
            self.assertEqual(shared.session_notices([phone]), {phone: shared.PHONE_LOGIN})
            reply.unpack.return_value = ({UUID: {"state": 3}, PANEL_UUID: {"state": 1, "version": version}},)
            self.assertEqual(shared.session_notices([phone]), {phone: shared.PHONE_EXTENSION_ERROR})
            reply.unpack.return_value = ({UUID: {"state": 1}, PANEL_UUID: {"state": 1, "version": version}},)
            self.assertEqual(shared.session_notices([phone]), {})

    def test_both_live_windows_reread_on_install_and_removal(self):
        def wait(predicate):
            end = time.monotonic() + 4
            while not predicate() and time.monotonic() < end:
                GLib.MainContext.default().iteration(False)
                time.sleep(.005)
            self.assertTrue(predicate())

        snapshot = ({}, {}, {})
        first, second = Mock(), Mock()
        with patch.object(shared, "read_state", side_effect=lambda: snapshot):
            watchers = [shared.CatalogWatch(Mock(), callback) for callback in (first, second)]
            try:
                wait(lambda: first.called and second.called)
                for installed in (True, False):
                    snapshot = ({"Connect your phone": installed}, {"steam": installed}, {})
                    shared.notify_changed()
                    wait(lambda: all(cb.call_args.args == snapshot for cb in (first, second)))
            finally:
                for watcher in watchers:
                    watcher.close()


if __name__ == "__main__":
    unittest.main()
