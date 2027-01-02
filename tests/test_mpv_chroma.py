"""Integration test using Fedora mpv and a private X server, without sound output."""
import json
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = 'etc/mpv/scripts/infinity-chroma.lua'


class Player(unittest.TestCase):
    def test_controller_ships_with_desktop_defaults(self):
        self.assertTrue((ROOT / 'root' / SCRIPT).is_file())
        for path in ('packages/build-rpm.sh', 'scripts/verify-infinity-iso',
                     'packages/infinityos-shell-extensions/infinityos-shell-extensions.spec'):
            self.assertIn(SCRIPT, (ROOT / path).read_text())

    @unittest.skipUnless(all(shutil.which(x) for x in ('mpv', 'ffmpeg', 'xvfb-run', 'xauth')),
                         'needs mpv, ffmpeg and Xvfb')
    def test_controls(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            video = folder / 'test.mkv'
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=s=900x506:r=5:d=20',
                            '-c:v', 'ffv1', video], check=True)
            video.with_suffix('.srt').write_text('1\n00:00:00,000 --> 00:00:19,900\nVisible\n')
            ipc = str(folder / 'socket')
            with subprocess.Popen(['xvfb-run', '-a', 'mpv', '--player-operation-mode=pseudo-gui',
                                   '--config-dir=' + str(ROOT / 'root/etc/mpv'), '--vo=x11', '--ao=null',
                                   '--pause', '--geometry=900x506', '--input-ipc-server=' + ipc,
                                   '--terminal=yes', '--msg-level=all=error', video],
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as proc:
                try:
                    with socket.socket(socket.AF_UNIX) as sock:
                        sock.settimeout(4)
                        for _ in range(120):
                            if Path(ipc).exists() or proc.poll() is not None:
                                break
                            time.sleep(.05)
                        sock.connect(ipc)
                        with sock.makefile('rb') as stream:
                            self.exercise(sock, stream)
                        sock.sendall(b'{"command":["quit"]}\n')
                    log = proc.communicate(timeout=6)[0].decode()
                    self.assertNotIn('[infinity_chroma]', log)
                    self.assertEqual(proc.returncode, 0, log)
                finally:
                    if proc.poll() is None:
                        proc.terminate()

    def exercise(self, sock, stream):
        def command(*args):
            sock.sendall(json.dumps(dict(command=args, request_id=1)).encode() + b'\n')
            while True:
                result = json.loads(stream.readline())
                if result.get('request_id') == 1:
                    self.assertEqual(result['error'], 'success', result)
                    return result.get('data')

        def click(x, y):
            command('mouse', x, y)
            time.sleep(.1)
            command('mouse', x, y, 0, 'single')
            time.sleep(.2)

        for _ in range(100):
            if not command('get_property', 'osc') and command('get_property', 'osd-width') == 900:
                break
            time.sleep(.05)
        else:
            self.fail('Chroma did not start')
        click(450, 451)
        self.assertFalse(command('get_property', 'pause'))
        click(450, 451)
        self.assertTrue(command('get_property', 'pause'))
        click(450, 411)
        self.assertAlmostEqual(command('get_property', 'time-pos'), 10, delta=.5)
        click(105, 451)
        self.assertAlmostEqual(command('get_property', 'volume'), 37, delta=2)
        click(507, 451)
        self.assertAlmostEqual(command('get_property', 'time-pos'), 15, delta=.5)
        click(697, 451)
        self.assertEqual(command('get_property', 'speed'), 1.25)
        self.assertLess(command('get_property', 'sub-pos'), 80)
        command('script-message', 'osc-visibility', 'never')
        time.sleep(.2)
        self.assertEqual(command('get_property', 'sub-pos'), 100)
