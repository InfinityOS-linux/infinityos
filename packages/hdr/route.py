"""Validate release markers and split unsigned CI artifacts before signing."""
from pathlib import Path
import re
import shutil
import subprocess
import sys

ARCHES = ('aarch64', 'x86_64')
NATIVE = ('mutter', 'mutter-devkit', 'mutter-devel', 'mutter-tests', 'gnome-control-center', 'gnome-shell')
COMMON = ('mutter-common', 'gnome-control-center-filesystem', 'gnome-shell-common')
SOURCES = ('mutter', 'gnome-control-center', 'gnome-shell')
EXPECTED = ({(name, arch) for name in NATIVE for arch in ARCHES} |
            {(name, 'noarch') for name in COMMON} | {(name, 'src') for name in SOURCES})
BETA = re.compile(r'\.infinityos\.(\d+)\.beta\.\d+$')


def metadata(file):
    values = subprocess.check_output(
        ['rpm', '-qp', '--qf', '%{NAME}|%{ARCH}|%{VERSION}|%{RELEASE}|%{VENDOR}|%{SOURCEPACKAGE}', str(file)],
        text=True)
    name, arch, version, release, vendor, source = values.split('|')
    if source == '1':
        arch = 'src'
    if file.name != f'{name}-{version}-{release}.{arch}.rpm':
        raise ValueError(f'Unexpected filename {file.name}')
    return (name, arch), release, vendor


def route(stable, hdr, beta, channel):
    if channel not in ('beta', 'stable'):
        raise ValueError('Unknown HDR channel')
    replacements = {}
    runs = set()
    for file in hdr.glob('*.rpm'):
        key, release, vendor = metadata(file)
        match = (BETA if channel == 'beta' else re.compile(r'\.infinityos\.(\d+)$')).search(release)
        if not match or vendor != 'InfinityOS' or key in replacements:
            raise ValueError(f'Untrusted or duplicate HDR artifact {file.name}')
        runs.add(match[1])
        replacements[key] = file
    if replacements.keys() != EXPECTED or len(runs) != 1:
        raise ValueError(f'Inconsistent HDR build {runs}, unexpected or missing {EXPECTED ^ replacements.keys()}')
    existing = {}
    for file in stable.glob('*.rpm'):
        key, release, _ = metadata(file)
        if BETA.search(release):
            raise ValueError(f'Beta package leaked into stable input {file.name}')
        existing[key] = file
    beta.mkdir(exist_ok=True)
    for file in beta.glob('*.rpm'):
        key, release, vendor = metadata(file)
        if not BETA.search(release) or vendor != 'InfinityOS' or key in replacements or key not in existing:
            raise ValueError(f'Unexpected beta artifact or missing stable equivalent {file.name}')
    for key, file in replacements.items():
        if channel == 'stable' and key in existing:
            existing[key].unlink()
        shutil.copy2(file, beta if channel == 'beta' else stable)


if __name__ == '__main__':
    route(*map(Path, sys.argv[1:]), Path(__file__).with_name('channel').read_text().strip())
