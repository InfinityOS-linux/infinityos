"""Per-user extra folders for new InfinityTerminal Codex sessions."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid


def settings_file():
    config = os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config'
    return Path(config) / 'infinityos/codex-folders.json'


def read_folders():
    try:
        folders = json.loads(settings_file().read_text(encoding='utf-8'))
    except FileNotFoundError:
        return {}
    if not isinstance(folders, dict) or not all(
            path.startswith('/') and '\0' not in path and type(fsid) is int
            for path, fsid in folders.items()):
        raise ValueError('Invalid Codex folders')
    return folders


def writable_filesystem(path):
    if path == Path('/') or not path.is_dir() or not os.access(path, os.W_OK | os.X_OK):
        return None
    info = os.statvfs(path)
    return info.f_fsid if not info.f_flag & os.ST_RDONLY else None


def folder_status(folders):
    # Keep disconnected drives in settings. Never grant a replacement symlink
    # or the empty mount point left behind on a different filesystem.
    result = {}
    for name, fsid in folders.items():
        path = Path(name)
        try:
            result[name] = str(path.resolve(strict=True)) == name and writable_filesystem(path) == fsid
        except (OSError, RuntimeError, ValueError):
            result[name] = False
    return result


def check_folder(name):
    path = Path(name).resolve(strict=True)
    fsid = writable_filesystem(path)
    if fsid is None:
        raise ValueError('Choose a writable folder other than /')
    return str(path), fsid


def save_and_restart(folders):
    target = settings_file()
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    stream = tempfile.NamedTemporaryFile(dir=target.parent, delete=False, mode='w', encoding='utf-8')
    try:
        with stream:
            json.dump(folders, stream)
        os.replace(stream.name, target)
    finally:
        Path(stream.name).unlink(missing_ok=True)

    # A successful systemctl call only means that the service was spawned.
    # Wait for the newly selected pinned tab to consume the folder list.
    runtime = os.environ.get('XDG_RUNTIME_DIR')
    if not runtime:
        return False
    request = Path(runtime) / 'infinityos-focus-codex'
    try:
        request.write_text(uuid.uuid4().hex + '\n', encoding='ascii')
    except OSError:
        return False
    try:
        subprocess.run(['systemctl', '--user', 'restart', 'ghostty.service'], check=True, timeout=30)
        deadline = time.monotonic() + 10
        while request.exists():
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.05)
        return True
    except (OSError, subprocess.SubprocessError):
        return False
    finally:
        request.unlink(missing_ok=True)


if __name__ == '__main__':
    try:
        for folder, available in folder_status(read_folders()).items():
            if available:
                sys.stdout.buffer.write(os.fsencode(folder) + b'\0')
        sys.stdout.buffer.flush()
        if os.environ.get('INFINITYOS_FOCUS_CODEX') and os.environ.get('XDG_RUNTIME_DIR'):
            request = Path(os.environ['XDG_RUNTIME_DIR']) / 'infinityos-focus-codex'
            if request.exists() and request.read_text(encoding='ascii').strip() == os.environ['INFINITYOS_FOCUS_CODEX']:
                request.unlink()
    except (OSError, ValueError, RecursionError):
        print('InfinityTerminal could not read Codex folder settings.', file=sys.stderr)
