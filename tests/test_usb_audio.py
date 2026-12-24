"""Check the packaged USB audio quirk with WirePlumber's own rule matcher."""

import unittest
from pathlib import Path

try:
    import gi
    gi.require_version("Wp", "0.5")
    from gi.repository import Wp
except (ImportError, ValueError):
    Wp = None


PACKAGE = Path(__file__).resolve().parents[1] / "packages/infinity-config"
RULE = "usr/share/wireplumber/wireplumber.conf.d/61-unitek-y247a-analog.conf"


class UsbAudioTests(unittest.TestCase):
    def test_infinity_config_ships_rule(self):
        self.assertTrue((PACKAGE / "root" / RULE).is_file())
        spec = (PACKAGE / "infinity-config.spec").read_text()
        self.assertIn("/" + RULE, spec.split("%files\n")[1].splitlines())

    @unittest.skipUnless(Wp, "requires WirePlumber 0.5 introspection")
    def test_only_unitek_uses_analog_profile_set(self):
        Wp.init(Wp.InitFlags.ALL)
        conf = Wp.Conf.new(str(PACKAGE / "root" / RULE))
        self.assertTrue(conf.open())
        rules = conf.get_section("monitor.alsa.rules")
        card = {
            "device.name": "alsa_card.usb-C-Media_Electronics_Inc._USB_Audio_Device-00",
            "device.vendor.id": "0x0d8c",
            "device.product.id": "0x0014",
        }
        for change in ({}, {"device.product.id": "0x0015"},
                       {"device.vendor.id": "0x1234"}, {"device.name": "alsa_card.usb-DAC-00"}):
            with self.subTest(change=change):
                props = Wp.Properties.new_empty()
                for key, value in (card | change).items():
                    props.set(key, value)
                Wp.json_utils_match_rules_update_properties(rules, props)
                self.assertEqual(props.get("device.profile-set"),
                                 None if change else "analog-only.conf")


if __name__ == "__main__":
    unittest.main()
