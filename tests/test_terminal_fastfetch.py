"""Exercise the packaged logo with Fastfetch itself, without installing the RPM."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


PACKAGE = Path(__file__).resolve().parents[1] / "packages/infinity-terminal"
ROOT = PACKAGE / "root"
ASSETS = "/usr/share/infinityos/ghostty"
CONFIG = ROOT / "etc/xdg/fastfetch/config.jsonc"


class FastfetchTest(unittest.TestCase):
    def test_packaged_logo(self):
        logo = json.loads(CONFIG.read_text())["logo"]
        self.assertEqual(logo["type"], "file")
        self.assertIn("I N F I N I T Y O S", (ROOT / logo["source"].lstrip("/")).read_text("ascii"))
        self.assertIn("InfinityOS", (ROOT / ASSETS[1:] / "infinityos-small.txt").read_text("ascii"))
        self.assertIn("fastfetch", (PACKAGE / "infinity-terminal.spec").read_text().split("%description")[0])

    @unittest.skipUnless(shutil.which("fastfetch") and shutil.which("zsh"), "requires Fastfetch and Zsh")
    def test_system_and_personal_configs(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            env = dict(os.environ, HOME=tmp, XDG_CONFIG_HOME=tmp, TERM="xterm-ghostty")
            config = home / "fastfetch/config.jsonc"
            config.parent.mkdir()
            assets = str(ROOT / ASSETS[1:])
            config.write_text(CONFIG.read_text().replace(ASSETS, assets))
            output = subprocess.check_output(["fastfetch", "--pipe", "true", "-s", "os"], env=env, text=True)
            self.assertIn("I N F I N I T Y O S", output)

            config.write_text('{"logo": "fedora", "modules": ["os"]}')
            bindings = home / "bindings.zsh"
            bindings.write_text((Path(assets) / "keybindings.zsh").read_text().replace(ASSETS, assets))

            def render(width, *args):
                return subprocess.check_output([
                    "zsh", "-fic", 'source "$HOME/bindings.zsh"; COLUMNS=$1; shift; fastfetch --pipe true "$@"',
                    "test", str(width), *args
                ], env=env, text=True)

            self.assertIn("I N F I N I T Y O S", render(160))
            self.assertIn("InfinityOS", render(80).rstrip().splitlines()[-1])
            self.assertNotIn("I N F I N I T Y O S", render(160, "--logo", "none"))
