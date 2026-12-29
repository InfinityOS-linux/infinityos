#!/usr/bin/python3
"""Pin private GitLab source and verify the RPMs built on GitHub Actions."""
import argparse
import hashlib
import io
import shutil
import tarfile
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

API = 'https://gitlab.com/api/v4/projects/matul%2Finfinity-launcher'
REF = 'feature/heroic-parity'
APP = 'infinity-game-launcher-beta'
ENGINE = 'infinity-game-launcher-godot'
BASE = f'/usr/libexec/{APP}'
DESKTOP = 'eu.infinityos.InfinityLauncher'
ENGINE_HASH = '8d106cbe6144c2dc7e881d61d2429c1a8a76e6b22ef48bd5e48dcf934953f71e'


def get(path, limit=1_000_000):
    token = os.environ.get('GITLAB_LAUNCHER_TOKEN')
    if not token:
        raise RuntimeError('Set the read-only GITLAB_LAUNCHER_TOKEN repository secret first')
    request = Request(API + path)
    # Archive redirects to object storage must never receive the GitLab token.
    request.add_unredirected_header('PRIVATE-TOKEN', token)
    with urlopen(request, timeout=120) as response:
        if not response.url.startswith('https://'):
            raise ValueError('Unexpected artifact transport')
        data = response.read(limit + 1)
    if not data or len(data) > limit:
        raise ValueError('Unexpected GitLab response length')
    return data


def latest():
    branch = json.loads(get('/repository/branches/' + quote(REF, safe='')))
    sha = branch['commit']['id']
    if branch['name'] != REF or not re.fullmatch('[a-f0-9]{40}', sha):
        raise ValueError('Unexpected Launcher Beta branch')
    return sha


def repository():
    release = json.loads(Path('releases/stable.json').read_text())
    return ('https://infinityos-linux.github.io/infinityos/rpm/'
            f'{release["fedora_release"]}/releases/{release["version"]}/x86_64/')


def published():
    try:
        with urlopen(repository() + 'launcher-build', timeout=30) as reply:
            marker = reply.read(256).decode('ascii')
    except HTTPError as exc:
        if exc.code != 404:
            raise
        return None
    match = re.fullmatch(r'([1-9][0-9]{0,17}) ([0-9a-f]{40}) ([0-9]+\.[0-9]+\.[0-9]+)\n', marker)
    if not match:
        raise ValueError('Invalid launcher release marker')
    return int(match[1]), match[2], match[3]


def plan(run, preview):
    sha = latest()
    previous = None if preview else published()
    if previous and run <= previous[0]:
        raise ValueError('Refusing to replace a newer or already published build')
    changed = not previous or previous[1] != sha
    print(f'revision={sha}')
    print(f'changed={str(changed).lower()}')
    print(f'build={run if changed else previous[0]}')
    if previous:
        print(f'previous_version={previous[2]}')


def fetch(sha, directory):
    # Extract regular files only, always beneath a fresh private directory.
    # Never echo GitLab response bodies, archive member names or source code.
    data = get('/repository/archive.tar.gz?sha=' + sha, 128 * 1024 * 1024)
    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    prefix = None
    total = 0
    with tarfile.open(fileobj=io.BytesIO(data), mode='r:gz') as archive:
        for index, member in enumerate(archive):
            path = PurePosixPath(member.name)
            total += member.size
            if (index >= 20000 or total > 512 * 1024 * 1024 or path.is_absolute()
                    or not path.parts or '..' in path.parts or not (member.isdir() or member.isfile())):
                raise ValueError('Invalid source archive')
            prefix = prefix or path.parts[0]
            if path.parts[0] != prefix:
                raise ValueError('Multiple source roots')
            if member.isdir():
                continue
            target = directory.joinpath(*path.parts[1:])
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.extractfile(member) as source, target.open('xb') as dest:
                shutil.copyfileobj(source, dest)
            target.chmod(0o755 if member.mode & 0o111 else 0o644)
    for name in ('Cargo.lock', 'tools/dev.py', 'packaging/rpm/build.py'):
        if not (directory / name).is_file():
            raise ValueError('Incomplete launcher source archive')


def restore(build, version, directory):
    # Other OS packages can change without a new launcher. Reuse the published
    # pair only after checking both signatures and the pinned revision.
    if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', version):
        raise ValueError('Invalid previous version')
    directory.mkdir(parents=True, exist_ok=False)
    for kind, nevra in [('launcher', f'{APP}-{version}-1.infinityos.{build}'),
                        ('engine', f'{ENGINE}-4.7.2-1.infinityos.1')]:
        with urlopen(repository() + nevra + '.x86_64.rpm', timeout=120) as reply:
            payload = reply.read(100 * 1024 * 1024 + 1)
        if not 0 < len(payload) <= 100 * 1024 * 1024:
            raise ValueError('Invalid RPM download size')
        (directory / f'{kind}.rpm').write_bytes(payload)


def query(path, *args):
    return subprocess.check_output(['rpm', '-qp', *args, str(path)], text=True)


def validate(path, engine, build, revision):
    subprocess.run(['rpm', '--checksig', '--nosignature', path], check=True)
    name = ENGINE if engine else APP
    header = query(path, '--qf', '%{NAME}|%{VERSION}|%{RELEASE}|%{VENDOR}|%{ARCH}|%{EPOCHNUM}|%{FILEDIGESTALGO}')
    actual, version, release, vendor, arch, epoch, digest = header.split('|')
    if ((actual, vendor, arch, epoch, digest) != (name, 'InfinityOS', 'x86_64', '0', '8')
            or not re.fullmatch(r'\d+\.\d+\.\d+', version)
            or release != f'1.infinityos.{1 if engine else build}'
            or (engine and version != '4.7.2')):
        raise ValueError(f'Unexpected package header {header}')
    expected = f'{version}-{release}'
    if set(query(path, '--provides').splitlines()) != {
            f'{name} = {expected}', f'{name}(x86-64) = {expected}'}:
        raise ValueError('Unexpected package provides')
    if query(path, '--scripts', '--triggers', '--filetriggers').strip():
        raise ValueError('Unexpected RPM scripts')
    if query(path, '--qf', '[%{OBSOLETENAME}]' + '[%{CONFLICTNAME}]').strip():
        raise ValueError('Unexpected replacements or conflicts')
    if query(path, '--qf', '[%{FILECAPS}]').strip():
        raise ValueError('Unexpected file capabilities')
    shared = {BASE, f'/usr/share/licenses/{name}'}
    required = {f'{BASE}/godot'} if engine else {
        f'/usr/bin/{APP}', f'/etc/xdg/autostart/{APP}-dock.desktop',
        f'/usr/share/applications/{DESKTOP}.desktop',
        f'/usr/share/icons/hicolor/scalable/apps/{DESKTOP}.svg',
        *(f'{BASE}/{p}' for p in ('infinityd', 'infinityctl', 'launcher.py', 'infinity-ui.pck',
                                  'revision', 'rpm-build', 'pin.py', 'modules/bootstrap.json')),
    }
    executables = {BASE + '/godot'} if engine else {
        f'/usr/bin/{APP}', BASE + '/infinityd', BASE + '/infinityctl', BASE + '/browser/chrome'}
    required.update(executables)
    files = {}
    listing = query(path, '--qf', r'[%{FILENAMES}|%{FILEMODES:perms}|%{FILEUSERNAME}|%{FILEGROUPNAME}|%{FILEDIGESTS}\n]')
    for line in listing.splitlines():
        file, mode, owner, group, checksum = line.split('|')
        if (file in files or '..' in PurePosixPath(file).parts or str(PurePosixPath(file)) != file
                or mode not in ('drwxr-xr-x', '-rw-r--r--', '-rwxr-xr-x') or owner != 'root' or group != 'root'
                or not (file in shared or file in required or file.startswith(f'/usr/share/licenses/{name}/')
                        or (not engine and file.startswith(BASE + '/') and file != BASE + '/godot'))):
            raise ValueError('Unexpected RPM payload')
        if file in executables and mode != '-rwxr-xr-x':
            raise ValueError('Missing executable permission')
        files[file] = checksum
    if not required <= files.keys() or not all(files[key] for key in required):
        raise ValueError('Incomplete payload')
    if engine:
        if files[BASE + '/godot'] != ENGINE_HASH:
            raise ValueError('Unapproved engine')
    else:
        for key, value in [('revision', revision), ('rpm-build', f'{version}-{release}')]:
            if files[BASE + '/' + key] != hashlib.sha256((value + '\n').encode()).hexdigest():
                raise ValueError('Incorrect application revision')
        if f'{ENGINE} = 4.7.2-1.infinityos.1' not in query(path, '--requires').splitlines():
            raise ValueError('Missing runtime dependency')
    return f'{name}-{version}-{release}.{arch}.rpm'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['check', 'fetch', 'restore', 'verify'])
    parser.add_argument('--preview', action='store_true')
    args = parser.parse_args()
    ident = os.environ.get('BUILD_NUMBER', '')
    if not re.fullmatch('[1-9][0-9]{0,17}', ident):
        raise ValueError('Invalid Actions build number')
    if args.action == 'check':
        plan(int(ident), args.preview)
        return
    revision = os.environ.get('REVISION', '')
    if not re.fullmatch('[a-f0-9]{40}', revision):
        raise ValueError('Invalid revision')
    directory = Path('.build/launcher-import')
    previous = os.environ.get('PREVIOUS_VERSION', '')
    if args.action == 'fetch':
        fetch(revision, Path(os.environ['RUNNER_TEMP']) / 'launcher-private')
    elif args.action == 'restore':
        restore(ident, previous, directory)
    else:
        output = Path('.build/launcher-verified')
        output.mkdir(exist_ok=False)
        for kind in ('launcher', 'engine'):
            path = directory / f'{kind}.rpm'
            if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
                raise ValueError('Expected a standalone RPM')
            if os.environ['CHANGED'] == 'false':
                verified = subprocess.check_output(['rpm', '--checksig', path], text=True)
                if 'digests signatures OK' not in verified:
                    raise ValueError('Missing InfinityOS signature')
            name = validate(path, kind == 'engine', ident, revision)
            if kind == 'launcher' and previous:
                version = query(path, '--qf', '%{VERSION}')
                if tuple(map(int, version.split('.'))) < tuple(map(int, previous.split('.'))):
                    raise ValueError('Refusing a launcher version downgrade')
            path.rename(output / name)


if __name__ == '__main__':
    try:
        main()
    except HTTPError as error:
        raise SystemExit(f'Launcher request failed (HTTP {error.code})') from None
    except Exception as error:
        # Keep exceptions containing source paths and API data out of public logs.
        raise SystemExit(f'Launcher step failed ({type(error).__name__})') from None
