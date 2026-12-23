import fcntl
import json
import os
from pathlib import Path
import subprocess
import tempfile
from datetime import datetime, timezone

from release import available_release, installed_version, load_manifest
from github_update import check_github_updates
from managed_tools import check_tools
from pending import OFFLINE, failed_result, package_key, read_result
from pending import packages as pending_packages
from compatibility import classify_updates
import flatpak_updates
import rpm_policy
import beta


def offline_status(directory=Path('/var/lib/infinityos'), trigger=Path('/system-update'), dnf_offline=OFFLINE):
    stored = read_result(directory)
    try:
        prepared = trigger.is_symlink() and trigger.resolve() == dnf_offline.resolve()
    except (OSError, RuntimeError):
        prepared = False
    if prepared:
        result = {'pending': True}
        if stored.get('held_packages'):
            result['held_packages'] = stored['held_packages']
        try:
            result['packages'] = pending_packages(dnf_offline)
        except (FileNotFoundError, ValueError, KeyError, TypeError, AttributeError):
            return {**result, 'pending': False, 'status': 'failed', 'phase': 'prepare'}
        except OSError:
            return result  # Administrator-only metadata can still be valid.
        held = {package_key(item) for item in result.get('held_packages', [])}
        if any(package_key(item) in held for item in result['packages']):
            return {**stored, 'pending': False, 'status': 'failed'}
        return result
    result = failed_result(stored, directory)
    if result.get('status') == 'failed':
        result['log'] = result.get('error', '')
        try:
            with (directory / 'offline-update.log').open('rb') as log:
                log.seek(0, 2)
                log.seek(max(0, log.tell() - 16000))
                result['log'] = log.read().decode('utf-8', errors='replace')
        except OSError:
            pass  # The detailed root log is private on installed systems.
    return result


def state_path():
    cache = Path(os.environ.get('XDG_CACHE_HOME', Path.home() / '.cache'))
    return cache / 'infinityos' / 'updates.json'


def boot_id():
    return Path('/proc/sys/kernel/random/boot_id').read_text().strip()


def _run(args):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        return subprocess.CompletedProcess(args, 1, '', str(error))


def firmware_updates(result):
    try:
        data = json.loads(result.stdout)
    except (TypeError, ValueError):
        return None
    devices = data.get('Devices') if isinstance(data, dict) else None
    if not isinstance(devices, list):
        return None
    updates = []
    for device in devices:
        if not isinstance(device, dict):
            continue
        releases = device.get('Releases', [])
        if not isinstance(releases, list) or not releases:
            continue
        release = releases[0]
        if isinstance(release, dict):
            updates.append({'kind': 'Firmware', 'name': device.get('Name') or 'Device firmware',
                            'version': release.get('Version') or '',
                            'source': release.get('RemoteId') or 'LVFS'})
    return updates


def check_updates(report=None):
    report = report or (lambda _source: None)
    report("System packages")
    updates = []
    errors = []
    # The user only needs the RPM database for this read-only query. Fresh
    # images can have root-only DNF system state files that repoquery cannot open.
    rpm_check_ok = False
    try:
        policy = rpm_policy.exclusions()
        with tempfile.TemporaryDirectory(prefix='infinityos-dnf-state-') as state_dir:
            result = _run(['dnf', '--quiet', '--assumeyes', '--refresh',
                           # A new user cache can inherit stale system metadata even with --refresh.
                           f'--setopt=system_cachedir={state_dir}/cache',
                           f'--setopt=system_state_dir={state_dir}', *rpm_policy.options(policy),
                           'repoquery', '--upgrades',
                           *(['--latest-limit=1'] if beta.REPO.exists() else []), '--qf', '%{name}|%{evr}|%{repoid}|%{arch}\n'])
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or 'Could not check updates')
        for line in result.stdout.splitlines():
            fields = line.split('|', 3)
            if len(fields) in (3, 4):
                updates.append({'kind': 'RPM', 'name': fields[0],
                                'version': fields[1], 'source': fields[2],
                                **({'arch': fields[3]} if len(fields) == 4 else {})})
        updates = classify_updates(updates, policy)
        rpm_check_ok = True
    except Exception as error:
        # Keep candidates visible when only the solver failed.
        errors.append(('RPM compatibility: ' if updates else 'RPM: ') + str(error))

    report("InfinityApps apps")
    github_updates, github_errors = check_github_updates()
    updates.extend(github_updates)
    errors.extend(github_errors)
    tools, tool_errors = check_tools()
    updates.extend(tools)
    errors.extend(tool_errors)

    for scope in ('system', 'user'):
        report('System Flatpaks' if scope == 'system' else 'Your Flatpaks')
        result = _run(['flatpak', 'remote-ls', '--' + scope, '--updates',
                       '--columns=ref,version,origin'])
        if result.returncode == 0:
            for line in result.stdout.splitlines():
                fields = line.split('\t')
                if len(fields) == 3 and len(fields[0].split('/')) == 4:
                    item = flatpak_updates.classify(scope, *fields)
                    if item is not None:
                        updates.append(item)
        else:
            errors.append('Flatpak ' + scope + ': ' +
                          (result.stderr.strip() or 'Could not check updates'))

    report('Device firmware')
    result = _run(['fwupdmgr', 'get-updates', '--json'])
    firmware = firmware_updates(result)
    if result.returncode == 0 and firmware is not None:
        updates.extend(firmware)
    elif not (result.returncode == 2 and firmware == []) and not any(
            message in (result.stdout + result.stderr).lower() for message in
            ('no updates available', 'no updatable devices', 'no supported devices')):
        errors.append('Firmware: ' + (result.stderr.strip() or result.stdout.strip() or
                                      'Could not check updates'))

    report('Infinity OS releases')
    release = None
    try:
        current, fedora = installed_version()
        release = available_release(load_manifest(), current, fedora)
    except (OSError, ValueError, KeyError, TimeoutError, subprocess.SubprocessError) as error:
        errors.append('Release: ' + str(error))

    return {'boot_id': boot_id(), 'checked_at': datetime.now(timezone.utc).isoformat(),
            'updates': updates, 'release': release,
            'rpm_check_ok': rpm_check_ok, 'errors': errors}


def save_state(state, path=None):
    path = Path(path or state_path())
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8',
                                     dir=path.parent, delete=False) as temp:
        temporary = Path(temp.name)
        try:
            json.dump(state, temp)
            temp.write('\n')
            temp.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def read_json(path):
    try:
        with open(path, encoding='utf-8') as file:
            return json.load(file)
    except (OSError, ValueError):
        return None


def read_state(path=None):
    state = read_json(path or state_path())
    if not isinstance(state, dict) or state.get('boot_id') != boot_id():
        return empty_state()
    # A partial cache must trigger a new check, never a partial install.
    updates = state.get('updates')
    errors = state.get('errors', [])
    release = state.get('release')
    if not isinstance(updates, list) or not isinstance(errors, list) or not all(
            isinstance(error, str) for error in errors):
        return empty_state()
    if release is not None:
        if not isinstance(release, dict) or not isinstance(release.get('version'), str):
            return empty_state()
        if release.get('supported') and type(release.get('fedora_release')) is not int:
            return empty_state()
    if state.get('checked_at') is not None:
        try:
            datetime.fromisoformat(state['checked_at']).astimezone()
        except (TypeError, ValueError, OverflowError, OSError):
            return empty_state()
    for item in updates:
        if not isinstance(item, dict) or not all(isinstance(item.get(key), str)
                for key in ('kind', 'name', 'source', 'version')):
            return empty_state()
        if any(key in item and not isinstance(item[key], str) for key in ('ref', 'arch', 'problem')):
            return empty_state()
        kind = item['kind']
        if kind.endswith((' RPM', ' AppImage')):
            item['kind'] = 'InfinityApps ' + kind.rsplit(' ', 1)[1]
    return reconcile_offline_result(state)


def empty_state():
    return {'checked_at': None, 'updates': [], 'release': None,
            'rpm_check_ok': False, 'errors': []}


def reconcile_offline_result(state, directory=Path('/var/lib/infinityos')):
    """Do not display pre-install RPM results after a successful offline update.

    Match the panel's offline-result handling before rendering cached rows. Keep
    other update sources and failed transactions intact, and force a fresh check
    instead of treating the reconciled cache as a new repository query.
    """
    try:
        result_path = directory / 'offline-update-result.json'
        result = json.loads(result_path.read_text())
        checked = datetime.fromisoformat(state['checked_at']).timestamp()
        if checked >= result_path.stat().st_mtime:
            return state
        if result.get('status') in ('failed', 'running') and 'held_packages' in result:
            # A partial transaction may have updated some packages before failing.
            return {**state, 'checked_at': None, 'rpm_check_ok': False}
        if result.get('status') != 'success':
            return state
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return state
    return {**state, 'updates': [item for item in state.get('updates', [])
                                if item.get('kind') != 'RPM'],
            'release': None, 'checked_at': None, 'rpm_check_ok': False}


def fresh_state(state, max_age=300):
    if any(item.get('kind', '').startswith('Flatpak ') and not item.get('ref')
           for item in state.get('updates', [])):
        return False
    try:
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(state['checked_at'])).total_seconds()
        return 0 <= age < max_age and not state.get('errors')
    except (KeyError, TypeError, ValueError):
        return False


def refresh_state(report=None, force=False):
    """One checker per account; a waiting window reuses the result just published."""
    path = state_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    before = read_state(path)
    with (path.parent / 'check.lock').open('a') as lock:
        os.fchmod(lock.fileno(), 0o600)
        fcntl.flock(lock, fcntl.LOCK_EX)
        current = read_state(path)
        if fresh_state(current) and (not force or current != before):
            return current
        result = check_updates(report)
        save_state(result, path)
        return result
