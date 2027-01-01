"""Exercise the actual systemd user generator against a disposable device tree."""
import hashlib
from pathlib import Path
import subprocess
import tempfile
import unittest


REPO = Path(__file__).resolve().parents[1]
GENERATOR = REPO / 'packages/infinityos-droidloom-presenter/infinityos-droidloom-generator'


class PresenterTests(unittest.TestCase):
    def generate(self, arch='x86_64', driver='nvidia', managed=True, current=True, forwarded=True, release=66):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            gpu = '0000:03:00.0'
            binary = root / 'upstream'
            binary.write_bytes(arch.encode() if current else b'new upstream')
            presenter = root / 'presenter'
            presenter.touch(mode=0o755)
            (root / "presenter-66").touch(mode=0o755)
            device = root / gpu
            device.mkdir()
            (device / 'driver').symlink_to('/drivers/' + driver)
            if managed:
                (root / 'ready').touch()
            (root / 'runtime').write_text('DROIDLOOM_GPU=' + gpu if forwarded else '')
            script = GENERATOR.read_text()
            for source, target in (
                ('/etc/droidloom/runtime.env', root / 'runtime'),
                ('/var/lib/infinityos-droidloom/ready.json', root / 'ready'),
                ('/usr/libexec/infinityos/droidloom-wayland', presenter),
                ('/usr/bin/droidloom-wayland', binary),
                ('/sys/bus/pci/devices', root),
                ('$(uname -m)', arch),
            ):
                script = script.replace(source, str(target))
            for machine in ('x86_64', 'aarch64'):
                start = script.index(machine + ') digest=') + len(machine + ') digest=')
                if release == 75:
                    start = script.index('current=', start) + len('current=')
                digest = script[start:start+64]
                self.assertRegex(digest, r'^[0-9a-f]{64}$')
                script = script.replace(digest, hashlib.sha256(machine.encode()).hexdigest())
            dest = root / 'generated'
            subprocess.run(['bash', '-s', '--', dest], text=True, input=script, check=True)
            generated = dest / 'droidloom.service.d/50-infinityos-nvidia.conf'
            if not generated.exists():
                return False
            if release == 66:
                presenter = root / 'presenter-66'
            self.assertEqual(generated.read_text(), f'[Service]\nExecStart=\nExecStart={presenter}\n')
            return True

    def test_both_release_66_and_75_architectures_select_the_nvidia_presenter(self):
        for arch in ('x86_64', 'aarch64'):
            with self.subTest(arch=arch):
                self.assertTrue(self.generate(arch))
                self.assertTrue(self.generate(arch, release=75))

    def test_other_drivers_and_new_or_unmanaged_releases_keep_upstream(self):
        for case in (dict(driver='amdgpu'), dict(driver='i915'), dict(driver='nouveau'),
                     dict(current=False), dict(managed=False), dict(forwarded=False), dict(arch='other')):
            with self.subTest(case=case):
                self.assertFalse(self.generate(**case))
