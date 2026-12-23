"""Update the bundled viewer and user-owned npm installations only."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.request import urlopen

PROVIEW = '/usr/libexec/infinityos-update-proview'
CLI = {'@openai/codex': ('codex', 'Codex CLI'),
       '@anthropic-ai/claude-code': ('claude', 'Claude Code CLI')}


def version_key(version):
    if not isinstance(version, str) or not re.fullmatch(r'[0-9]{1,9}\.[0-9]{1,9}\.[0-9]{1,9}', version):
        raise ValueError('Expected a stable three-part CLI version.')
    return tuple(map(int, version.split('.')))


def current_cli(package, home):
    executable, _ = CLI[package]
    prefix = Path(home) / '.local'
    binary = prefix / 'bin' / executable
    directory = prefix / 'lib/node_modules' / package
    if not binary.is_symlink() or not os.access(binary, os.X_OK) or not directory.is_dir():
        return None
    target = binary.resolve()
    if directory.resolve() != directory or not target.is_relative_to(directory):
        return None
    manifest = json.loads((directory / 'package.json').read_text(encoding='utf-8'))
    if (not isinstance(manifest, dict) or manifest.get('name') != package or
            not isinstance(manifest.get('bin'), dict) or
            not isinstance(manifest['bin'].get(executable), str) or
            (directory / manifest['bin'][executable]).resolve() != target):
        return None
    return version_key(manifest.get('version'))


def latest_cli(package):
    with urlopen(f'https://registry.npmjs.org/{package}/latest', timeout=10) as response:
        metadata = json.loads(response.read(1024 * 1024))
    if not isinstance(metadata, dict) or metadata.get('name') != package:
        raise ValueError('Unexpected CLI package metadata.')
    version = metadata.get('version')
    version_key(version)
    return version


def check_tools(home=None):
    updates, errors = [], []
    if Path(PROVIEW).is_file():
        try:
            version = subprocess.check_output([PROVIEW, '--check'], text=True, timeout=15).strip()
            if version:
                updates.append(dict(kind='InfinityApps Viewer', name='Proview', version=version,
                                    source='proview'))
        except (OSError, subprocess.SubprocessError) as error:
            errors.append(f'Proview: {error}')
    for package, (_, name) in CLI.items():
        try:
            current = current_cli(package, home or Path.home())
            if current is None:
                continue
            version = latest_cli(package)
            if version_key(version) > current:
                updates.append(dict(kind='InfinityApps CLI', name=name, version=version,
                                    source=package))
        except (OSError, ValueError, RuntimeError) as error:
            errors.append(f'{name}: {error}')
    return updates, errors


def update_cli(package, version, home=None):
    if package not in CLI:
        raise ValueError('Unknown CLI package.')
    home = Path(home or Path.home())
    current = current_cli(package, home)
    if current is None:
        raise ValueError('The selected CLI is no longer managed by InfinityApps.')
    if version_key(version) <= current:
        return
    if latest_cli(package) != version:
        raise ValueError('The available version changed. Refresh updates and try again.')
    # Claude's package links its platform binary in its postinstall hook.
    flags = ['--ignore-scripts'] if package == '@openai/codex' else []
    subprocess.run(['npm', 'install', '--global', '--prefix', str(home / '.local'),
                    '--registry=https://registry.npmjs.org/', *flags,
                    '--include=optional', '--no-audit', '--no-fund', f'{package}@{version}'],
                   check=True, timeout=300)
    if current_cli(package, home) != version_key(version):
        raise RuntimeError('The requested CLI version was not installed.')


if __name__ == '__main__':
    if len(sys.argv) != 3:
        raise SystemExit('Expected CLI package and version.')
    try:
        update_cli(*sys.argv[1:])
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error))
