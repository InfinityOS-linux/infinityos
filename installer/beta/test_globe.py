"""Language page rendering tests. Run alongside test_wizard on a test display."""
import os
import unittest

from locale_data import LANGUAGES


@unittest.skipUnless(os.environ.get('CHROMA_TEST_DISPLAY') == '1', 'Run on a test GTK display')
class GlobeTests(unittest.TestCase):
    def test_destinations_and_retargeting(self):
        from globe import Globe, PLACES
        import cairo
        globe = Globe()
        self.assertAlmostEqual(globe.pose[0], PLACES['pl_PL'][0]+21)
        globe.select('en_US', True)
        self.assertEqual(globe.label_state(), ("pl_PL", 1.))
        self.assertGreater(globe.pause, 0)
        self.assertEqual(set(PLACES), {values[0] for values in LANGUAGES.values()})
        frames = set()
        for locale, (lon, lat, greeting) in PLACES.items():
            globe.select(locale, False)
            self.assertFalse(globe.tick)
            self.assertEqual(globe.greeting, greeting)
            self.assertAlmostEqual((globe.pose[0] + (-21 if locale=="pl_PL" else 21) - lon + 180) % 360, 180)
            self.assertAlmostEqual(globe.pose[1] + 19, lat)
            image = cairo.ImageSurface(cairo.FORMAT_ARGB32, 440, 420)
            globe.draw(globe, cairo.Context(image), 440, 420)
            frames.add(bytes(image.get_data()))
        self.assertEqual(len(frames), len(PLACES))
        globe.select('en_US', True)
        self.assertLessEqual(abs(globe.turn), 180)
        globe.seek(.45)
        pose = globe.pose
        globe.select('pl_PL', True)
        self.assertEqual(globe.pose, pose)
        globe.select('pl_PL', False)
        self.assertFalse(globe.tick)
        self.assertEqual(globe.progress, 1)

    def test_greeting_follows_its_country(self):
        from globe import Globe, POLAND
        globe = Globe()
        globe.select("en_US", True)
        start = globe.pose
        globe.seek(.01)
        self.assertLess(abs(start[0]-globe.pose[0]), .002)
        globe.seek(.25)
        self.assertEqual(globe.label_state()[0], POLAND)
        globe.seek(.46)
        self.assertEqual(globe.label_state()[1], 0.)
        globe.seek(.81)
        label, phase = globe.label_state(), globe.phase
        self.assertEqual(label[0], "en_US")
        globe.select("ja_JP", True)
        self.assertEqual(globe.label_state(), label)
        self.assertAlmostEqual(globe.phase, phase)
        globe.seek(1)
        self.assertEqual(globe.label_state(), ("ja_JP", 1.))
        globe.select(POLAND, False)
        self.assertEqual(globe.label_state(), (POLAND, 1.))
