"""Exercise the packaged Ghostty integration in a real, resizing Zsh PTY."""
import os
from pathlib import Path
import pty
import select
import shutil
import signal
import subprocess
import tempfile
import termios
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
RESOURCE = Path(os.environ.get('GHOSTTY_RESOURCES_DIR', '/usr/share/ghostty'))
ZSH = RESOURCE / 'shell-integration/zsh'
THEME = ROOT / Path('root/usr/share/oh-my-zsh/custom/themes/powerlevel10k/powerlevel10k.zsh-theme')


@unittest.skipUnless(shutil.which('zsh') and THEME.exists() and (ZSH / '.zshenv').exists(),
                     'requires InfinityTerminal, Powerlevel10k and Zsh')
class PromptTest(unittest.TestCase):
    def test_split_redraw_starts_at_first_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            integration = home / 'ghostty-integration'
            shutil.copy(ZSH / '.zshenv', home)
            shutil.copy(ZSH / 'ghostty-integration', integration)
            if 'p10k_marks' not in integration.read_text():
                patch = (ROOT / 'ghostty/ghostty-1.4.0-infinity.patch').read_text()
                section = patch.split('--- a/src/shell-integration/zsh/ghostty-integration\n')[1]
                subprocess.run(['patch', '--batch', str(integration)], check=True,
                               input=section[section.index('@@'):].split('diff --git')[0], text=True)
            (home / '.zshrc').write_text(
                f'POWERLEVEL9K_DISABLE_CONFIGURATION_WIZARD=true\nsource "{THEME}"\n'
                f'source "{ROOT}/root/usr/share/infinityos/p10k.zsh"\n')
            pid, master = pty.fork()
            if pid == 0:
                os.chdir(tmp)
                os.execvpe('zsh', ['zsh', '-i'], dict(HOME=tmp, ZDOTDIR=tmp, PATH=os.defpath,
                          LANG='C.UTF-8', TERM='xterm-ghostty', TERM_PROGRAM='ghostty'))
            try:
                for width in (240, 119, 60, 240):
                    termios.tcsetwinsize(master, (24, width))
                    data = bytearray()
                    deadline = time.monotonic() + 5
                    while time.monotonic() < deadline:
                        if select.select([master], [], [], .1)[0]:
                            data.extend(os.read(master, 65536))
                        elif b'\x1b]133;B' in data:
                            break
                    self.assertIn(b'\x1b]133;A', data)
                    self.assertIn(b'\x1b]133;B', data)
                    self.assertLess(data.index(b'\x1b]133;A'), data.index('∞'.encode()))
                    self.assertLess(data.index('❯'.encode()), data.index(b'\x1b]133;B'))
                    self.assertNotIn(b'\x1b]133;P;k=i', data)
            finally:
                os.close(master)
                os.kill(pid, signal.SIGHUP)
                os.waitpid(pid, 0)
