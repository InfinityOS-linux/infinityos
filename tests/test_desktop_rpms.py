import contextlib
import io
from pathlib import Path
import runpy
import unittest


check = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/check-desktop-rpms'))


def stale(rows):
    # The fixture uses equal-width fields. The workflow uses RPM labelCompare.
    with contextlib.redirect_stderr(io.StringIO()):
        return list(check['outdated'](rows, ['nautilus'], lambda a, b: (a > b) - (a < b)))


class DesktopRpmTests(unittest.TestCase):
    def test_rebuild_once_for_a_fedora_version_or_release_change(self):
        rows = ('nautilus|0|51.0|1.fc45|fedora|Fedora Project\n'
                'nautilus|0|51.2|3.fc45|updates|Fedora Project\n'
                'nautilus|0|51.1|2.fc45.infinityos.677|infinityos|InfinityOS\n')
        self.assertEqual(stale(rows), ['nautilus'])
        self.assertEqual(stale(rows.replace('51.1', '51.2')), ['nautilus'])
        self.assertEqual(stale(rows.replace('51.1|2', '51.2|3')), [])
        self.assertEqual(stale(rows.replace('51.1|2', '51.2|4')), [])

    def test_missing_or_unpatched_metadata_is_an_error(self):
        for rows in ('', 'nautilus|0|51.2|3.fc45|updates|Fedora Project',
                     'nautilus|0|51.2|3.fc45|infinityos|Fedora Project'):
            with self.assertRaises(ValueError):
                stale(rows)
