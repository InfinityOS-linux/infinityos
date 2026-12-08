"""Notify the graphical session when NVIDIA userspace and the loaded module differ."""
import json
import os
from pathlib import Path
import re
import subprocess

from i18n import tr


TITLE = 'NVIDIA graphics driver mismatch'
MESSAGES = {
    'waiting': 'The desktop is using driver {loaded}, but apps need {expected}. Wait for the driver build to finish. If this message persists, check the akmods build log in /var/cache/akmods/nvidia/.',
    'restart': 'Driver {expected} is installed for this kernel, but {loaded} is still loaded. Save your work and restart after updates finish to restore smooth graphics.',
    'repair': 'The same mismatch returned after restarting. The loaded driver is {loaded} and apps need {expected}. Have the startup image for kernel {kernel} checked, including the EFI copy on rEFInd systems.',
}


def driver_versions(module=Path('/sys/module/nvidia/version'),
                    library=Path('/usr/lib64/libGLX_nvidia.so.0')):
    try:
        loaded = module.read_text().strip()
        library_name = library.resolve(strict=True).name
    except FileNotFoundError:
        return None
    match = re.fullmatch(r'libGLX_nvidia\.so\.(\d+(?:\.\d+)+)', library_name)
    if match and loaded != match[1] and re.fullmatch(r'\d+(?:\.\d+)+', loaded):
        return loaded, match[1]
    return None


def check(state_file):
    versions = driver_versions()
    if not versions:
        state_file.unlink(missing_ok=True)
        return
    loaded, expected = versions
    kernel = os.uname().release
    boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    try:
        previous = json.loads(state_file.read_text())
    except (FileNotFoundError, ValueError):
        previous = {}
    if not isinstance(previous, dict):
        previous = {}
    installed = subprocess.run(['modinfo', '-k', kernel, '-F', 'version', 'nvidia'],
                               capture_output=True, text=True, timeout=15)
    status = 'waiting'
    problem = [kernel, loaded, expected]
    if installed.returncode == 0 and installed.stdout.strip() == expected:
        status = 'restart'
        if previous.get('problem') == problem and (
            previous.get('status') == 'repair' or
            previous.get('status') == 'restart' and previous.get('boot') != boot
        ):
            status = 'repair'
    state = {'boot': boot, 'problem': problem, 'status': status}
    if state == previous:
        return
    message = tr(MESSAGES[status]).format(loaded=loaded, expected=expected, kernel=kernel)
    subprocess.run(['notify-send', '--app-name=InfinityUpdater',
                    '--hint=string:desktop-entry:org.infinityos.Updater',
                    '--icon=org.infinityos.Updater', tr(TITLE), message], check=True, timeout=15)
    state_file.parent.mkdir(parents=True, exist_ok=True)
    temporary = state_file.with_suffix('.tmp')
    temporary.write_text(json.dumps(state))
    temporary.replace(state_file)


if __name__ == '__main__':
    cache = Path(os.environ.get('XDG_CACHE_HOME') or Path.home() / '.cache')
    check(cache / 'infinityos' / 'nvidia-driver-notice.json')
