"""Signed, additive beta repository and targeted offline return to stable."""
from pathlib import Path
import os
import re
import subprocess
import tempfile

from release import BASE_URL, installed_version

REPO = Path('/etc/yum.repos.d/infinityos-beta.repo')
RESTORING = REPO.with_suffix('.restoring')
STABLE = ('infinityos', 'fedora', 'updates')
MARKER = re.compile(r'\.infinityos\.\d+\.beta\.\d+$')


def configuration():
    version, fedora = installed_version()
    return f"""[infinityos-beta]
name=Infinity OS {version} Beta - $basearch
baseurl={BASE_URL}/rpm/{fedora}/releases/{version}/beta/$basearch/
enabled=1
gpgcheck=1
repo_gpgcheck=1
gpgkey=file:///etc/pki/rpm-gpg/RPM-GPG-KEY-infinityos
skip_if_unavailable=0
"""


def installed():
    rows = subprocess.check_output(
        ['rpm', '-qa', '--qf', '%{NAME}|%{ARCH}|%{RELEASE}|%{VENDOR}\\n'], text=True)
    return {f'{name}.{arch}' for name, arch, release, vendor in
            (row.split('|', 3) for row in rows.splitlines())
            if vendor == 'InfinityOS' and MARKER.search(release)}


def restore_command(specs):
    # Keep downstream customizations whenever Infinity OS has the package.
    # Only Fedora packages absent from that channel may change back to Fedora.
    # DNF 5.4.6 can reuse the pre-promotion cache even with --refresh.
    # Require fresh stable metadata for both discovery and the transaction.
    refresh = ['--refresh', '--setopt=infinityos.metadata_expire=0']
    rows = subprocess.check_output([
        'dnf', '-qy', *refresh, '--repo=infinityos', 'repoquery', '--available',
        '--qf', '%{name}.%{arch}\\n', '--', *sorted(specs)], text=True)
    downstream = specs.intersection(rows.splitlines())
    command = ['dnf', '-y', *refresh, *('--repo=' + repo for repo in STABLE)]
    if downstream:
        for repo in ('fedora', 'updates'):
            command.append(f'--setopt={repo}.excludepkgs=' + ','.join(sorted(downstream)))
    if specs - downstream:
        # Fedora 45 base images predate DNF's per-package option. This is
        # scoped to one named distro-sync and validated before it is armed.
        command.append('--allow-vendor-change')
    return command + ['distro-sync', '--offline', '--', *sorted(specs)]


def validate_restore(specs, transaction, inbound):
    if (transaction.get('groups') or transaction.get('environments') or
            any(row['action'] not in {'Install', 'Upgrade', 'Downgrade', 'Reinstall', 'Replaced'}
                for row in transaction['rpms'])):
        raise RuntimeError('Stable restoration requires an unsupported removal or group change.')
    # Never let dependency solving switch any other installed package.
    # An additional dependency is only safe if it is a new installation.
    for row in transaction['rpms']:
        if row['action'] != 'Install':
            nvr, arch = row['nevra'].rsplit('.', 1)
            name, _, _ = nvr.rsplit('-', 2)
            if name + '.' + arch not in specs:
                raise RuntimeError(f'Refusing to change an unrelated package: {name}.{arch}')
    restored = set()
    for item in inbound:
        if item['source'] not in STABLE or MARKER.search(item['version']):
            raise RuntimeError('Unexpected package source during stable restoration.')
        restored.add(item['name'] + '.' + item['arch'])
    missing = specs - restored
    if missing:
        raise RuntimeError('Missing stable replacements for ' + ', '.join(sorted(missing)))


def change(enable, stage, trigger):
    if trigger.is_symlink() or trigger.exists() or Path('/etc/infinityos-release-pending.json').exists():
        raise RuntimeError('Finish the pending update before changing channels.')
    content = configuration()
    for path in (REPO, RESTORING):
        if path.is_symlink() or (path.exists() and
                                 (not path.is_file() or path.read_text() != content)):
            raise RuntimeError(f'Refusing to overwrite unmanaged repository configuration {path}')
    if enable:
        if RESTORING.exists():
            raise RuntimeError('Finish restoring stable packages first.')
        if REPO.exists():
            return
        with tempfile.NamedTemporaryFile(mode='w', dir=REPO.parent, delete=False) as file:
            tmp = Path(file.name)
            try:
                file.write(content)
                file.flush()
                os.fchmod(file.fileno(), 0o644)
                os.fsync(file.fileno())
                tmp.replace(REPO)
            finally:
                tmp.unlink(missing_ok=True)
        try:
            stage()
        except BaseException:
            REPO.unlink()
            raise
    else:
        specs = installed()
        if not specs:
            REPO.unlink(missing_ok=True)
            RESTORING.unlink(missing_ok=True)
            return
        was_enabled = REPO.exists()
        if was_enabled:
            REPO.replace(RESTORING)
        elif not RESTORING.exists():
            raise RuntimeError('No managed beta channel to restore.')
        try:
            stage(restore=specs)
        except BaseException:
            if was_enabled:
                RESTORING.replace(REPO)
            raise


def finish_restore():
    if RESTORING.exists():
        if installed():
            raise RuntimeError('Beta packages remain installed. Retry returning to stable.')
        RESTORING.unlink()
