import os
from pathlib import Path
import subprocess
import tempfile
import unittest


LAUNCHER = (Path(__file__).resolve().parents[1]
            / 'packages/infinity-terminal/root/usr/libexec/infinityos/codex-launch')


class TerminalCodexTests(unittest.TestCase):
    def test_pinned_launcher_scopes_npm_prefix_to_the_managed_cli(self):
        for install_type in ('npm', 'native', 'system'):
            with self.subTest(install_type=install_type), tempfile.TemporaryDirectory() as directory:
                home = Path(directory)
                prefix = home / '.local'
                local_cli = prefix / 'bin/codex'
                local_cli.parent.mkdir(parents=True)
                system_cli = home / 'system/bin/codex'
                system_cli.parent.mkdir(parents=True)
                system_cli.write_text('#!/bin/sh\nexit 1\n')
                system_cli.chmod(0o755)
                cli = local_cli
                if install_type == 'npm':
                    cli = prefix / 'lib/node_modules/@openai/codex/bin/codex.js'
                    cli.parent.mkdir(parents=True)
                    local_cli.symlink_to(cli)
                elif install_type == 'system':
                    cli = system_cli
                cli.write_text('#!/bin/sh\nprintf "%s\\n" "$NPM_CONFIG_PREFIX" '
                               '"$npm_config_prefix" "$(command -v codex)" "$@"\n')
                cli.chmod(0o755)
                env = dict(os.environ, HOME=directory,
                           PATH=f'{system_cli.parent}:{os.defpath}',
                           NPM_CONFIG_PREFIX='/usr/local', npm_config_prefix='/usr/local')

                result = subprocess.run([LAUNCHER, '--yolo', 'a prompt'], env=env,
                                        capture_output=True, text=True, check=True)

                expected_prefix = str(prefix) if install_type == 'npm' else '/usr/local'
                expected_path = local_cli if install_type == 'npm' else system_cli
                self.assertEqual(result.stdout.splitlines(),
                                 [expected_prefix, expected_prefix, str(expected_path),
                                  '--yolo', 'a prompt'])
