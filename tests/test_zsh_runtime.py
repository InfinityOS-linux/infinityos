"""The stock image loader must survive the desktop upgrade and removal."""
from pathlib import Path
import hashlib
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ZshRuntimeTest(unittest.TestCase):
    def test_only_stock_loader_is_switched_and_restored(self):
        with tempfile.TemporaryDirectory() as temp:
            stock = b'# stock loader'
            loader = Path(temp, 'oh-my-zsh.sh')
            entry = Path(temp, 'entry.zsh')
            entry.touch()
            script = (ROOT / 'packages/infinityos-shell-extensions/zsh-channel').read_text()
            script = script.replace('/usr/share/oh-my-zsh', temp).replace('/usr/share/infinityos/zsh-runtime', temp)
            script = re.sub('stock=[a-f0-9]{64}', 'stock=' + hashlib.sha256(stock).hexdigest(), script)
            def switch(action):
                subprocess.run(['bash', '-c', script, 'channel', action], check=True)

            loader.write_bytes(stock + b'# custom')
            switch('enable')
            self.assertEqual(loader.read_bytes(), stock + b'# custom')
            loader.write_bytes(stock)
            for _ in range(2):
                switch('enable')
                switch('enable')
                self.assertEqual(loader.readlink(), entry)
                switch('restore')
                self.assertFalse(loader.is_symlink())
                self.assertEqual(loader.read_bytes(), stock)
