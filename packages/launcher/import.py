#!/usr/bin/python3
"""Read only successful GitLab push builds. No signing credentials in this job."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

API = 'https://gitlab.com/api/v4/projects/matul%2Finfinity-launcher'
REF = 'feature/heroic-parity'
APP = 'infinity-game-launcher-beta'
ENGINE = 'infinity-game-launcher-godot'
BASE = f'/usr/libexec/{APP}'
DESKTOP = 'eu.infinityos.InfinityLauncher'
JOBS = {'bootstrap': 'launcher', 'launcher-engine': 'engine'}
ENGINE_HASH = '8d106cbe6144c2dc7e881d61d2429c1a8a76e6b22ef48bd5e48dcf934953f71e'


def get(path, limit=1_000_000):
    token = os.environ.get('GITLAB_LAUNCHER_TOKEN')
    if not token:
        raise RuntimeError('Set the read-only GITLAB_LAUNCHER_TOKEN repository secret first')
    request = Request(API + path)
    # Artifact redirects to object storage must never receive the GitLab token.
    request.add_unredirected_header('PRIVATE-TOKEN', token)
    with urlopen(request, timeout=120) as response:
        if not response.url.startswith('https://'):
            raise ValueError('Unexpected artifact transport')
        data = response.read(limit + 1)
    if not data or len(data) > limit:
        raise ValueError('Unexpected GitLab response length')
    return data


def latest():
    query = urlencode(dict(ref=REF, status='success', source='push',
                           order_by='id', sort='desc', per_page=1))
    pipelines = json.loads(get('/pipelines?' + query))
    if not pipelines:
        raise ValueError('No successful Launcher Beta push pipeline')
    return check_pipeline(pipelines[0])


def check_pipeline(pipeline):
    if (pipeline['ref'] != REF or pipeline['source'] != 'push' or pipeline['status'] != 'success'
            or type(pipeline['id']) is not int or pipeline['id'] <= 0
            or not re.fullmatch('[a-f0-9]{40}', pipeline['sha'])):
        raise ValueError('Unexpected Launcher Beta pipeline')
    return pipeline['id'], pipeline['sha']


def published():
    release = json.loads(Path('releases/stable.json').read_text())
    url = ('https://infinityos-linux.github.io/infinityos/rpm/'
           f'{release["fedora_release"]}/releases/{release["version"]}/x86_64/launcher-build')
    try:
        with urlopen(url, timeout=30) as reply:
            return int(reply.read(32))
    except HTTPError as exc:
        if exc.code != 404:
            raise
        return 0


def fetch(pipeline, directory):
    ident, sha = check_pipeline(json.loads(get(f'/pipelines/{pipeline}')))
    if ident != pipeline:
        raise ValueError('Mismatched pipeline')
    jobs = json.loads(get(f'/pipelines/{ident}/jobs?per_page=100'))
    directory.mkdir(parents=True, exist_ok=False)
    for name, kind in JOBS.items():
        job, = [j for j in jobs if j['name'] == name and j['status'] == 'success']
        if (job['commit']['id'] != sha or job['pipeline']['id'] != ident or job['ref'] != REF
                or type(job['id']) is not int):
            raise ValueError('Mismatched artifact source')
        payload = get(f'/jobs/{job["id"]}/artifacts/rpm/{kind}.rpm', 100 * 1024 * 1024)
        (directory / f'{kind}.rpm').write_bytes(payload)
    (directory / 'revision').write_text(sha + '\n')


def query(path, *args):
    return subprocess.check_output(['rpm', '-qp', *args, str(path)], text=True)


def validate(path, engine, pipeline, revision):
    subprocess.run(['rpm', '--checksig', '--nosignature', path], check=True)
    name = ENGINE if engine else APP
    header = query(path, '--qf', '%{NAME}|%{VERSION}|%{RELEASE}|%{VENDOR}|%{ARCH}|%{EPOCHNUM}|%{FILEDIGESTALGO}')
    actual, version, release, vendor, arch, epoch, digest = header.split('|')
    if ((actual, vendor, arch, epoch, digest) != (name, 'InfinityOS', 'x86_64', '0', '8')
            or not re.fullmatch(r'\d+\.\d+\.\d+', version)
            or release != f'1.infinityos.{1 if engine else pipeline}'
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
    parser.add_argument('action', choices=['check', 'fetch', 'verify'])
    parser.add_argument('--pipeline', type=int)
    args = parser.parse_args()
    directory = Path('.build/launcher-import')
    if args.action == 'check':
        ident, _ = latest()
        previous = published()
        if ident < previous:
            raise ValueError('Refusing to roll back the published launcher')
        print(f'pipeline={ident}')
        print(f'changed={str(ident > previous).lower()}')
    elif args.action == 'fetch':
        fetch(args.pipeline, directory)
    else:
        revision = (directory / 'revision').read_text().strip()
        output = Path('.build/launcher-verified')
        output.mkdir(exist_ok=False)
        for kind in JOBS.values():
            path = directory / f'{kind}.rpm'
            path.rename(output / validate(path, kind == 'engine', args.pipeline, revision))


if __name__ == '__main__':
    main()
