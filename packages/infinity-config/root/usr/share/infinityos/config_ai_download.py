"""Public, single-file GGUF downloads. Never execute repository code."""
from dataclasses import asdict, dataclass, field
import hashlib
import os
import tempfile
import json
from pathlib import Path
import re
import shutil
import subprocess
import time
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from launcher_backend import LOCAL_MODELS


RAM_GIB = {LOCAL_MODELS[name].remote[6:].split(':')[0]: ram for name, ram in (
    ('infinity-qwen-9b', 16), ('infinity-gemma-12b', 32), ('infinity-qwen-35b', 64))}


class Paused(Exception):
    pass


def _json(path):
    with urlopen('https://huggingface.co/api/models' + path, timeout=15) as response:
        return json.loads(response.read(8 * 1024 * 1024))


def valid_repo(repo):
    return (isinstance(repo, str) and '..' not in repo and
            re.fullmatch(r'[\w-][\w.-]{0,95}/[\w-][\w.-]{0,95}', repo, re.ASCII))


def search(query):
    if not query.strip():
        return list(RAM_GIB)
    results = _json('?' + urlencode(dict(search=query.strip(), filter='gguf', limit=30, sort='downloads')))
    return [m['id'] for m in results if valid_repo(m.get('id')) and not
            (m.get('private') or m.get('gated') or m.get('disabled'))]


def settings_file():
    return Path.home() / '.config/infinityos/download-folder'


def folder_setting():
    try:
        value = settings_file().read_text()
        path, _, identity = value.partition('\n')
    except FileNotFoundError:
        return '', ''
    return (path, identity) if Path(path).is_absolute() else ('', '')


def folder():
    return folder_setting()[0]


def folder_id(path):
    # A mount point can still exist after the external drive is removed.
    return f'{os.statvfs(path).f_fsid}:{Path(path).stat().st_ino}'


def cache():
    return Path.home() / '.cache/infinityos/gguf'


def set_folder(location):
    """Change future downloads only. Never move or delete an old folder."""
    marker = settings_file()
    if not location:
        marker.unlink(missing_ok=True)
        return
    root = Path(location).resolve(strict=True)
    if not root.is_dir() or any(ch in str(root) for ch in '\r\n"'):
        raise ValueError('Choose a local directory')
    with tempfile.NamedTemporaryFile(dir=root):
        pass
    marker.parent.mkdir(parents=True, exist_ok=True)
    tmp = marker.with_suffix('.tmp')
    tmp.write_text(str(root) + '\n' + folder_id(root))
    tmp.replace(marker)


@dataclass(frozen=True)
class File:
    repo: str
    revision: str
    name: str
    size: int
    digest: str
    destination: str = field(default_factory=folder)
    identity: str = ''

    def __post_init__(self):
        if not (isinstance(self.destination, str)
                and (not self.destination or Path(self.destination).is_absolute())
                and valid_repo(self.repo) and re.fullmatch('[a-f0-9]{40}', self.revision)
                and re.fullmatch('[a-f0-9]{64}', self.digest)
                and re.fullmatch(r'[\w./+ -]{1,250}\.gguf', self.name, re.ASCII | re.I)
                and all(part not in ('', '.', '..') for part in self.name.split('/'))
                and not re.search(r'mmproj|adapter|-of-\d+\.gguf', self.name, re.I)
                and type(self.size) is int and self.size > 4):
            raise ValueError('Invalid GGUF file')
        if self.destination and not self.identity:
            current, identity = folder_setting()
            if current == self.destination:
                object.__setattr__(self, 'identity', identity)

    def check_folder(self):
        if self.destination and (not Path(self.destination).is_dir() or
                self.identity and folder_id(self.destination) != self.identity):
            raise FileNotFoundError('Download folder unavailable')

    @property
    def path(self):
        if self.destination:
            return Path(self.destination) / ('.infinityos-' + self.digest + '.gguf')
        return cache() / (self.digest + '.gguf')

    def prepare(self):
        cache().mkdir(mode=0o700, parents=True, exist_ok=True)
        self.check_folder()
        if self.path.is_symlink() or self.path.exists() and (
                not self.manifest.is_file() or not self.path.is_file() or self.path.stat().st_nlink != 1):
            raise ValueError('Unmanaged download file')
        if self.manifest.exists() and json.loads(self.manifest.read_text()) != asdict(self):
            raise ValueError('A download already exists in another folder')

    def imported(self):
        self.check_folder()
        if not self.destination:
            self.discard()
            return
        # Reserve a fresh name, even on filesystems without hard links.
        with tempfile.NamedTemporaryFile(dir=self.destination, prefix=Path(self.name).stem[:100] + '-',
                                         suffix='.gguf', delete=False) as target:
            filename = Path(target.name)
        try:
            self.path.replace(filename)
        except OSError:
            filename.unlink(missing_ok=True)
            raise
        self.manifest.unlink(missing_ok=True)

    @property
    def manifest(self):
        return cache() / (self.digest + '.json')

    @property
    def offset(self):
        try:
            self.check_folder()
            return self.path.stat().st_size if self.path.is_file() else 0
        except OSError:
            return 0

    def discard(self):
        self.check_folder()
        if not self.manifest.is_file() or json.loads(self.manifest.read_text()) != asdict(self):
            raise OSError('Download changed')
        self.path.unlink(missing_ok=True)
        self.manifest.unlink(missing_ok=True)


def paused():
    for path in cache().glob('*.json'):
        try:
            item = File(**json.loads(path.read_text()))
            if path == item.manifest:
                yield item
        except (TypeError, ValueError, OSError):
            continue


def files(repo):
    if not valid_repo(repo):
        raise ValueError('Invalid repository')
    info = _json('/' + repo + '?blobs=true')
    if info.get('private') or info.get('gated') or info.get('disabled'):
        return []
    items = []
    for entry in info['siblings']:
        try:
            items.append(File(repo, info['sha'], entry['rfilename'], entry['size'], entry['lfs']['sha256']))
        except (KeyError, ValueError, TypeError):
            continue
    partials = {item.digest: item for item in paused()}
    return sorted([partials.get(item.digest, item) for item in items], key=lambda x: x.size)


def memory():
    """System memory and largest reported dedicated GPU, in GiB."""
    ram = int(Path('/proc/meminfo').read_text().split()[1]) / 1024**2
    gpu = 0
    for path in Path('/sys/class/drm').glob('card*/device/mem_info_vram_total'):
        try:
            gpu = max(gpu, int(path.read_text()) / 1024**3)
        except (ValueError, OSError):
            pass
    if shutil.which('nvidia-smi'):
        try:
            result = subprocess.run(['nvidia-smi', '--query-gpu=memory.total', '--format=csv,noheader,nounits'],
                                    capture_output=True, timeout=3, check=True, text=True)
            gpu = max([gpu] + [int(line) / 1024 for line in result.stdout.splitlines()])
        except (ValueError, OSError, subprocess.SubprocessError):
            pass
    return ram, gpu


def recommended(items, memory_gib):
    ram, gpu = memory_gib
    # Leave headroom for the OS, KV cache and runtime. Prefer a GPU-resident
    # variant when possible, but do not assume RAM and VRAM are additive.
    candidates = [i for i in items if re.search(r'Q[45][_.-]', i.name, re.I)]
    for budget in (gpu * .75, ram * .60):
        suitable = [i for i in candidates if i.size <= budget * 1024**3]
        if suitable:
            return max(suitable, key=lambda i: i.size)
    return None


def download(item, stop, progress):
    """Keep verified or partial files until import succeeds or the user discards them."""
    item.prepare()
    offset = item.offset
    if offset > item.size:
        raise ValueError('Oversized partial file')
    if shutil.disk_usage(item.path.parent).free < item.size - offset:
        raise OSError(28, 'Not enough space')
    temp = item.manifest.with_suffix('.tmp')
    temp.write_text(json.dumps(asdict(item)))
    temp.replace(item.manifest)
    if stop.is_set():
        raise Paused()
    if offset < item.size:
        url = f'https://huggingface.co/{item.repo}/resolve/{item.revision}/{quote(item.name)}'
        headers = {'Range': f'bytes={offset}-'} if offset else {}
        with urlopen(Request(url, headers=headers), timeout=30) as reply:
            if not reply.geturl().startswith('https://'):
                raise ValueError('Unexpected URL')
            if reply.status == 206:
                if reply.headers.get('Content-Range') != f'bytes {offset}-{item.size - 1}/{item.size}':
                    raise ValueError('Invalid range')
            elif reply.status == 200:
                # A server may ignore Range. Keep the existing bytes until its
                # full response has caught up, even if the connection drops.
                if offset:
                    with item.path.open('rb') as partial:
                        remaining = offset
                        while remaining:
                            if stop.is_set():
                                raise Paused()
                            chunk = reply.read(min(512 * 1024, remaining))
                            if not chunk or partial.read(len(chunk)) != chunk:
                                raise ValueError('Resume prefix mismatch')
                            remaining -= len(chunk)
            else:
                raise ValueError('Download unavailable')
            if stop.is_set():
                raise Paused()
            item.prepare()
            start = time.monotonic()
            last = 0
            done = offset
            def no_links(path, flags):
                return os.open(path, flags | os.O_NOFOLLOW, 0o600)
            with open(item.path, 'ab', opener=no_links) as output:
                if os.fstat(output.fileno()).st_size != offset:
                    raise ValueError('Download changed')
                while done < item.size:
                    if stop.is_set():
                        raise Paused()
                    chunk = reply.read(min(512 * 1024, item.size - done))
                    if not chunk:
                        raise OSError('Incomplete download')
                    done += output.write(chunk)
                    now = time.monotonic()
                    if now - last >= .25 or done == item.size:
                        progress(done, item.size, (done - offset) / max(.001, now - start))
                        last = now
    progress(item.size, item.size, 0)
    digest = hashlib.sha256()
    with item.path.open('rb') as stream:
        while chunk := stream.read(1024 * 1024):
            if stop.is_set():
                raise Paused()
            digest.update(chunk)
        stream.seek(0)
        valid = stream.read(4) == b'GGUF' and digest.hexdigest() == item.digest
    if not valid:
        item.discard()
        raise ValueError('GGUF verification failed')
    if stop.is_set():
        raise Paused()
