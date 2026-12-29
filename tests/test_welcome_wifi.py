"""NetworkManager profile and scan tests. Never contact the system daemon."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] /
                       'packages/infinity-setup/root/usr/share/infinityos/welcome'))
try:
    import wifi
except (ImportError, ValueError):
    wifi = None
finally:
    sys.path.pop(0)


@unittest.skipUnless(wifi, "Requires Gtk4 and NetworkManager introspection")
class WifiTests(unittest.TestCase):
    def ap(self, flags, strength=88, ssid=b'Chroma'):
        ap = Mock()
        ap.get_ssid.return_value = wifi.GLib.Bytes.new(ssid)
        ap.get_strength.return_value = strength
        ap.get_rsn_flags.return_value = flags
        ap.get_wpa_flags.return_value = ap.get_flags.return_value = 0
        return ap

    def test_strongest_unless_connected_and_never_merge_open_with_secure(self):
        weak = self.ap(wifi.SEC.KEY_MGMT_PSK, 6)
        dev = Mock()
        dev.get_state.return_value = wifi.NM.DeviceState.ACTIVATED
        dev.get_active_access_point.return_value = weak
        dev.get_access_points.return_value = [self.ap(0), self.ap(0, 40), self.ap(0, ssid=b''),
                                              self.ap(wifi.SEC.KEY_MGMT_PSK), weak]
        rows = wifi.nearby([dev])
        self.assertEqual([(n.security, n.connected, n.strength) for n in rows],
                         [('wpa-psk', True, 6), ('open', False, 88)])

    def test_security_and_user_scoped_profiles(self):
        for flag, key in [(wifi.SEC.KEY_MGMT_PSK, 'wpa-psk'), (wifi.SEC.KEY_MGMT_SAE, 'sae'), (0, 'open')]:
            ap = self.ap(flag)
            self.assertEqual(wifi.security(ap), key)
            profile = wifi.profile(wifi.Network('Chroma', 88, key, ap=ap), 'sampleonly')
            self.assertTrue(profile.verify())
            self.assertTrue(profile.verify_secrets())
            self.assertEqual(profile.get_setting_connection().get_num_permissions(), 1)
            auth = profile.get_setting_wireless_security()
            if key == 'open':
                self.assertIsNone(auth)
            else:
                self.assertEqual(auth.props.psk_flags, wifi.NM.SettingSecretFlags.AGENT_OWNED)

    def test_unknown_and_enterprise_networks_go_to_settings(self):
        self.assertEqual(wifi.security(self.ap(wifi.SEC.KEY_MGMT_802_1X)), 'settings')
        ap = self.ap(0)
        ap.get_flags.return_value = wifi.PRIVACY
        self.assertEqual(wifi.security(ap), 'settings')
