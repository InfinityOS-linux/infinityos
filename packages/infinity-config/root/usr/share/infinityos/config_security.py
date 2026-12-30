"""Shared backend for ClamAV + YARA versions, incremental scanning, pause/resume, and quarantine."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import sqlite3
import stat
import subprocess
import tempfile
import threading
import time
import uuid

CLAMAV_DB_DIR = Path('/var/lib/clamav')
SYSTEM_SECURITY_DIR = Path('/var/lib/infinityos/security')
CLAMAV_STATUS_FILE = SYSTEM_SECURITY_DIR / 'clamav-status.json'
YARA_VAR_DIR = SYSTEM_SECURITY_DIR / 'yara'
YARA_COMPILED_FILE = YARA_VAR_DIR / 'rules.yarac'
YARA_VERSION_FILE = YARA_VAR_DIR / 'version.json'
YARA_BUNDLED_DIR = Path('/usr/share/infinityos/security/yara-rules')
HELPER_PATH = '/usr/libexec/infinityos-security-helper'
SECURITY_SCHEMA = 'org.infinityos.security'

RULE_RE = re.compile(r'^\s*(?:private\s+|global\s+)*rule\s+([A-Za-z_][A-Za-z0-9_]*)', re.MULTILINE)
# The original 10-malware-payloads.yar matched its own Kinsing rule.
LEGACY_YARA_SELF_MATCH = (
    'YARA', 'YARA.Linux_Malware_Kinsing_Dropper',
    '2cdc91f6030f9414f4a2ee5e18a074b43cf89dcbcbf4c775c727749ddf6d7700',
)
SKIP_DIR_NAMES = {
    '.git', '.hg', '.svn', '__pycache__', 'mesa_shader_cache',
    'mesa_shader_cache_db', 'nvidia', 'shadercache',
}
LOCKSCREEN_MAX_FILE_BYTES = 512 * 1024 * 1024  # 512 MiB cap for opportunistic lockscreen passes


def user_cache_dir() -> Path:
    base = Path(os.environ.get('XDG_CACHE_HOME') or (Path.home() / '.cache'))
    return base / 'infinityos' / 'security'


def user_data_dir() -> Path:
    base = Path(os.environ.get('XDG_DATA_HOME') or (Path.home() / '.local/share'))
    return base / 'infinityos' / 'security'


def state_file_path() -> Path:
    return user_cache_dir() / 'state.json'


def threats_file_path() -> Path:
    return user_data_dir() / 'threats.json'


def allowlist_file_path() -> Path:
    return user_data_dir() / 'allowlist.json'


def quarantine_dir_path() -> Path:
    return user_data_dir() / 'quarantine'


def control_socket_path() -> Path:
    runtime = os.environ.get('XDG_RUNTIME_DIR')
    if runtime:
        return Path(runtime) / 'infinityos-security.sock'
    return user_cache_dir() / 'control.sock'


def atomic_write_json(path: Path, payload: dict | list, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f'.{path.name}.', dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            json.dump(payload, handle, indent=2)
            handle.write('\n')
        os.chmod(tmp_path, mode)
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def parse_cvd_header(path: Path) -> dict | None:
    """Parse ClamAV's 512-byte ASCII CVD/CLD header without loading signatures into RAM."""
    try:
        with path.open('rb') as handle:
            raw = handle.read(512)
    except OSError:
        return None
    header = raw.rstrip(b'\x00 ').decode('ascii', errors='ignore')
    if not header.startswith('ClamAV-VDB:'):
        return None
    parts = header.split(':')
    if len(parts) < 4:
        return None
    try:
        signatures = int(parts[3])
    except ValueError:
        signatures = None
    return {
        'build_time': parts[1].strip(),
        'version': parts[2].strip(),
        'signatures': signatures,
    }


def _command_line(args: list[str], timeout: float = 5.0) -> str | None:
    try:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    output = (proc.stdout or proc.stderr or '').strip()
    return output.splitlines()[0].strip() if output else None


def clamav_database_info(db_dir: Path = CLAMAV_DB_DIR, status_file: Path = CLAMAV_STATUS_FILE) -> dict:
    clamscan_bin = shutil.which('clamscan')
    freshclam_bin = shutil.which('freshclam')
    engine_version = None
    for binary in (freshclam_bin, clamscan_bin):
        if binary:
            line = _command_line([binary, '--version'], timeout=4.0)
            if line and line.startswith('ClamAV '):
                token = line.split(' ', 1)[1].split('/', 1)[0].strip()
                if token:
                    engine_version = token
                    break

    daily = None
    for name in ('daily.cld', 'daily.cvd'):
        daily = parse_cvd_header(db_dir / name)
        if daily:
            break
    main_db = None
    for name in ('main.cld', 'main.cvd'):
        main_db = parse_cvd_header(db_dir / name)
        if main_db:
            break
    bytecode_db = None
    for name in ('bytecode.cld', 'bytecode.cvd'):
        bytecode_db = parse_cvd_header(db_dir / name)
        if bytecode_db:
            break

    cached = read_json(status_file, {}) if status_file.is_file() else {}
    total_sigs = 0
    found_sigs = False
    for entry in (daily, main_db, bytecode_db):
        if entry and isinstance(entry.get('signatures'), int):
            total_sigs += entry['signatures']
            found_sigs = True

    version = (daily or {}).get('version') or cached.get('version')
    main_version = (main_db or {}).get('version') or cached.get('main_version')
    updated_at = cached.get('updated_at') or (daily or {}).get('build_time') or (main_db or {}).get('build_time')
    signatures = total_sigs if found_sigs else cached.get('signatures')

    display_version = None
    if version and main_version:
        display_version = f'Daily v{version} • Main v{main_version}'
    elif version:
        display_version = f'v{version}'
    elif main_version:
        display_version = f'Main v{main_version}'

    return {
        'installed': bool(clamscan_bin),
        'engine_version': engine_version,
        'version': str(version) if version else None,
        'main_version': str(main_version) if main_version else None,
        'bytecode_version': (bytecode_db or {}).get('version'),
        'display_version': display_version,
        'signatures': signatures,
        'updated_at': updated_at,
        'ready': bool(clamscan_bin and (version or main_version)),
    }


def count_yara_rules(paths: list[Path]) -> int:
    total = 0
    for path in paths:
        try:
            content = path.read_text(encoding='utf-8', errors='ignore')
        except OSError:
            continue
        total += len(RULE_RE.findall(content))
    return total


def active_yara_rule_files(var_dir: Path = YARA_VAR_DIR, bundled_dir: Path = YARA_BUNDLED_DIR) -> list[Path]:
    files: dict[str, Path] = {}
    if bundled_dir.is_dir():
        for item in sorted(bundled_dir.glob('*.yar*')):
            if item.suffix in ('.yar', '.yara') and item.is_file():
                files[item.name] = item
    downloaded = var_dir / 'downloaded'
    if downloaded.is_dir():
        for item in sorted(downloaded.glob('*.yar*')):
            if item.suffix in ('.yar', '.yara') and item.is_file():
                files[item.name] = item
    return [files[key] for key in sorted(files)]


def yara_database_info(var_dir: Path = YARA_VAR_DIR, bundled_dir: Path = YARA_BUNDLED_DIR) -> dict:
    yara_bin = shutil.which('yara')
    engine_version = _command_line([yara_bin, '--version'], timeout=4.0) if yara_bin else None
    meta = read_json(var_dir / 'version.json', None)
    if not meta:
        meta = read_json(bundled_dir / 'version.json', {})
    rule_files = active_yara_rule_files(var_dir, bundled_dir)
    compiled_file = var_dir / 'rules.yarac'
    compiled = compiled_file.is_file()
    rule_count = meta.get('rule_count')
    if not isinstance(rule_count, int) or rule_count <= 0:
        rule_count = count_yara_rules(rule_files)
    version = meta.get('version') or ('bundled' if rule_files else None)
    updated_at = meta.get('updated_at')
    return {
        'installed': bool(yara_bin),
        'engine_version': engine_version,
        'version': str(version) if version else None,
        'rule_count': rule_count,
        'compiled': compiled,
        'compiled_path': str(compiled_file) if compiled else None,
        'rule_files': [str(p) for p in rule_files],
        'updated_at': updated_at,
        'ready': bool(yara_bin and (compiled or rule_files)),
    }


def sha256_file(path: Path, cancelled=None) -> str | None:
    try:
        digest = hashlib.sha256()
        with path.open('rb') as handle:
            while chunk := handle.read(256 * 1024):
                if cancelled and cancelled():
                    return None
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def load_allowlist() -> set[str]:
    data = read_json(allowlist_file_path(), {'sha256': []})
    return set(data.get('sha256', []))


def save_allowlist(hashes: set[str]) -> None:
    atomic_write_json(allowlist_file_path(), {'sha256': sorted(hashes)})


def load_threats() -> list[dict]:
    items = read_json(threats_file_path(), [])
    if not isinstance(items, list):
        return []
    return [
        item for item in items if isinstance(item, dict) and (
            item.get('state') != 'active'
            or (item.get('engine'), item.get('signature'), item.get('sha256')) != LEGACY_YARA_SELF_MATCH
        )
    ]


def review_markers(items):
    directory = user_data_dir() / 'reviewed'
    for item in items:
        finding_id = item.get('id')
        if item.get('state') == 'active' and isinstance(finding_id, str) and finding_id:
            # A path-independent key stays stable when a rescan updates detected_at.
            yield directory / hashlib.sha256(finding_id.encode()).hexdigest()


def has_unseen_threats() -> bool:
    return any(not marker.is_file() for marker in review_markers(load_threats()))


def acknowledge_displayed_threats(items) -> None:
    for marker in review_markers(items):
        if not marker.exists():
            marker.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            marker.touch(mode=0o600, exist_ok=True)


def save_threats(items: list[dict]) -> None:
    atomic_write_json(threats_file_path(), items)


def scan_status(state: dict) -> str:
    if state.get('threats_count'):
        return 'threat_found'
    if (state.get('lockscreen_scanning') or state.get('manual_scanning')) and not state.get('paused'):
        return 'scanning'
    if state.get('scan_failed') or state.get('automatic_state') == 'retry':
        return 'incomplete'
    if state.get('paused'):
        return 'paused'
    return 'secured' if state.get('last_scan_completed') else 'pending'


def sync_threats_count_in_state(count: int | None = None) -> None:
    if count is None:
        count = sum(1 for item in load_threats() if item.get('state') != 'quarantined')
    path = state_file_path()
    state = read_json(path, default_state())
    state['threats_count'] = count
    state['status'] = scan_status(state)
    atomic_write_json(path, state)


def record_threat(file_path: Path, signature: str, engine: str, cancelled=None) -> dict | None:
    digest = sha256_file(file_path, cancelled)
    if (engine, signature, digest) == LEGACY_YARA_SELF_MATCH:
        return None
    if digest and digest in load_allowlist():
        return None
    items = load_threats()
    resolved = str(file_path)
    for existing in items:
        if existing.get('path') == resolved and existing.get('signature') == signature and existing.get('state') == 'active':
            existing['detected_at'] = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
            save_threats(items)
            return existing
    entry = {
        'id': uuid.uuid4().hex[:12],
        'path': resolved,
        'signature': signature,
        'engine': engine,
        'sha256': digest,
        'state': 'active',
        'detected_at': datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC'),
    }
    items.insert(0, entry)
    save_threats(items)
    return entry


def quarantine_threat(threat_id: str) -> dict:
    items = load_threats()
    target = next((item for item in items if item.get('id') == threat_id), None)
    if target is None:
        raise FileNotFoundError(f'Unknown threat ID: {threat_id}')
    if target.get('state') == 'quarantined':
        return target
    src = Path(target['path'])
    qdir = quarantine_dir_path()
    qdir.mkdir(parents=True, exist_ok=True)
    os.chmod(qdir, 0o700)
    dst = qdir / f"{threat_id}.quarantine"
    st = src.lstat()
    original_mode = stat.S_IMODE(st.st_mode)
    shutil.move(str(src), str(dst))
    os.chmod(dst, 0o400)
    target['state'] = 'quarantined'
    target['quarantine_path'] = str(dst)
    target['original_mode'] = original_mode
    save_threats(items)
    sync_threats_count_in_state()
    return target


def restore_threat(threat_id: str, allow: bool = True) -> dict:
    items = load_threats()
    target = next((item for item in items if item.get('id') == threat_id), None)
    if target is None:
        raise FileNotFoundError(f'Unknown threat ID: {threat_id}')
    if target.get('state') == 'quarantined' and target.get('quarantine_path'):
        qpath = Path(target['quarantine_path'])
        dst = Path(target['path'])
        dst.parent.mkdir(parents=True, exist_ok=True)
        os.chmod(qpath, 0o600)
        shutil.move(str(qpath), str(dst))
        os.chmod(dst, int(target.get('original_mode') or 0o600))
    digest = target.get('sha256') or sha256_file(Path(target['path']))
    if allow and digest:
        allowed = load_allowlist()
        allowed.add(digest)
        save_allowlist(allowed)
    remaining = [item for item in items if item.get('id') != threat_id]
    save_threats(remaining)
    sync_threats_count_in_state()
    return target


def delete_threat(threat_id: str) -> None:
    items = load_threats()
    target = next((item for item in items if item.get('id') == threat_id), None)
    if target is None:
        return
    if target.get('state') == 'quarantined' and target.get('quarantine_path'):
        qpath = Path(target['quarantine_path'])
        if qpath.exists():
            os.chmod(qpath, 0o600)
            qpath.unlink()
    else:
        fpath = Path(target['path'])
        if fpath.exists() or fpath.is_symlink():
            fpath.unlink()
    remaining = [item for item in items if item.get('id') != threat_id]
    save_threats(remaining)
    sync_threats_count_in_state()


def default_state() -> dict:
    active_threats = sum(1 for item in load_threats() if item.get('state') != 'quarantined')
    return {
        'status': 'threat_found' if active_threats > 0 else 'pending',
        'lockscreen_scanning': False,
        'manual_scanning': False,
        'paused': False,
        'engine_stage': None,
        'percent': 0,
        'scanned_files': 0,
        'total_files': 0,
        'threats_count': active_threats,
        'last_scan_completed': None,
    }


def index_path(path) -> str | bytes:
    """Keep normal SQLite text keys. Linux also permits non-UTF-8 file names."""
    name = str(path)
    try:
        name.encode('utf-8')
        return name
    except UnicodeEncodeError:
        return os.fsencode(name)


class ScanIndex:
    """SQLite cache tracking verified (path, size, mtime_ns) per ClamAV/YARA DB version."""

    def __init__(self, db_path: Path | None = None):
        self.db_path = db_path or (user_data_dir() / 'scan-index.sqlite')
        self.db_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._lock = threading.Lock()
        with self._conn:
            self._conn.execute(
                'CREATE TABLE IF NOT EXISTS scanned_files ('
                'path TEXT PRIMARY KEY, '
                'size INTEGER NOT NULL, '
                'mtime_ns INTEGER NOT NULL, '
                'clamav_ver TEXT, '
                'yara_ver TEXT, '
                'updated_at REAL NOT NULL)'
            )

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def is_verified(self, path: Path, st: os.stat_result, clamav_ver: str | None, yara_ver: str | None,
                    need_clamav: bool, need_yara: bool) -> bool:
        with self._lock:
            row = self._conn.execute(
                'SELECT size, mtime_ns, clamav_ver, yara_ver FROM scanned_files WHERE path = ?',
                (index_path(path),),
            ).fetchone()
        if not row:
            return False
        size, mtime_ns, c_ver, y_ver = row
        if size != st.st_size or mtime_ns != st.st_mtime_ns:
            return False
        if need_clamav and (not clamav_ver or c_ver != clamav_ver):
            return False
        if need_yara and (not yara_ver or y_ver != yara_ver):
            return False
        return True

    def mark_verified(self, entries: list[tuple[str, int, int]], clamav_ver: str | None, yara_ver: str | None) -> None:
        if not entries:
            return
        now = time.time()
        with self._lock, self._conn:
            for file_path, size, mtime_ns in entries:
                file_path = index_path(file_path)
                existing = self._conn.execute(
                    'SELECT size, mtime_ns, clamav_ver, yara_ver FROM scanned_files WHERE path = ?',
                    (file_path,),
                ).fetchone()
                prev_c = existing[2] if existing and existing[0] == size and existing[1] == mtime_ns else None
                prev_y = existing[3] if existing and existing[0] == size and existing[1] == mtime_ns else None
                self._conn.execute(
                    'INSERT OR REPLACE INTO scanned_files (path, size, mtime_ns, clamav_ver, yara_ver, updated_at) '
                    'VALUES (?, ?, ?, ?, ?, ?)',
                    (file_path, size, mtime_ns, clamav_ver or prev_c, yara_ver or prev_y, now),
                )


def scan_hotspots(home_dir: Path) -> list[Path]:
    # Stage 1: Rootkit & user persistence hotspots + drop zones
    return [
        Path('/etc/ld.so.preload'),
        home_dir / '.bashrc',
        home_dir / '.zshrc',
        home_dir / '.profile',
        home_dir / '.bash_profile',
        home_dir / '.config/autostart',
        home_dir / '.config/systemd/user',
        home_dir / '.local/bin',
        home_dir / 'Downloads',
        home_dir / 'Desktop',
        Path('/dev/shm'),
        Path('/tmp'),
        Path('/var/tmp'),
    ]


def collect_scan_targets(
    scope: str = 'full',
    custom_target: Path | None = None,
    home: Path | None = None,
    excluded: list[str] | None = None,
    incremental_index: ScanIndex | None = None,
    clamav_ver: str | None = None,
    yara_ver: str | None = None,
    need_clamav: bool = True,
    need_yara: bool = True,
    max_file_bytes: int | None = None,
    cancelled=None,
) -> list[tuple[Path, int, int]]:
    """Return ordered list of (path, size, mtime_ns) prioritizing rootkit/persistence hotspots."""
    home_dir = (home or Path.home()).resolve()
    data_sec = user_data_dir().resolve()
    cache_sec = user_cache_dir().resolve()
    excl = {Path(p).resolve() for p in (excluded or []) if p}
    excl.update({data_sec, cache_sec})

    seen: set[Path] = set()
    results: list[tuple[Path, int, int]] = []

    def add_file(candidate: Path) -> None:
        try:
            if candidate.is_symlink():
                return
            resolved = candidate.resolve()
            if resolved in seen:
                return
            if any(resolved == ex or ex in resolved.parents for ex in excl):
                return
            st = candidate.stat()
            if not stat.S_ISREG(st.st_mode) or st.st_size == 0:
                return
            if max_file_bytes is not None and st.st_size > max_file_bytes:
                return
            if not os.access(candidate, os.R_OK):
                return
            seen.add(resolved)
            if incremental_index and incremental_index.is_verified(
                resolved, st, clamav_ver, yara_ver, need_clamav, need_yara
            ):
                return
            results.append((resolved, st.st_size, st.st_mtime_ns))
        except OSError:
            return

    def walk_tree(root: Path) -> None:
        if (cancelled and cancelled()) or not root.exists() or root.is_symlink():
            return
        if root.is_file():
            add_file(root)
            return
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            if cancelled and cancelled():
                return
            current = Path(dirpath)
            dirnames[:] = [
                d for d in dirnames
                if d not in SKIP_DIR_NAMES
                and not (current / d).is_symlink()
                and not any((current / d).resolve() == ex for ex in excl)
            ]
            for fname in filenames:
                if cancelled and cancelled():
                    return
                add_file(current / fname)

    if scope == 'custom' and custom_target is not None:
        walk_tree(custom_target)
        return results

    for spot in scan_hotspots(home_dir):
        walk_tree(spot)

    if scope == 'full':
        walk_tree(home_dir)

    return results


class ScanRunner:
    """Pausable (`SIGSTOP`/`SIGCONT`) ClamAV + YARA scan session."""

    def __init__(
        self,
        targets: list[tuple[Path, int, int]],
        engines: str = 'both',
        lockscreen: bool = False,
        index: ScanIndex | None = None,
        clamav_info: dict | None = None,
        yara_info: dict | None = None,
        on_progress=None,
        engine_targets=None,
        on_checked=None,
    ):
        self.targets = targets
        self.engines = engines  # 'both' | 'clamav' | 'yara'
        self.lockscreen = lockscreen
        self.index = index
        self.clamav_info = clamav_info or clamav_database_info()
        self.yara_info = yara_info or yara_database_info()
        self.on_progress = on_progress
        self.on_checked = on_checked

        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        self.paused = False
        self.cancelled = False
        self.scanned_steps = 0
        self.threats_found: list[dict] = []

        use_clam = engines in ('both', 'clamav') and self.clamav_info.get('ready')
        use_yara = engines in ('both', 'yara') and self.yara_info.get('ready')
        self.use_clamav = bool(use_clam)
        self.use_yara = bool(use_yara)
        self.clam_targets, self.yara_targets = engine_targets or (targets, targets)
        self.total_steps = ((len(self.clam_targets) if self.use_clamav else 0)
                            + (len(self.yara_targets) if self.use_yara else 0))
        self.failed = ((engines in ('both', 'clamav') and not self.use_clamav)
                       or (engines in ('both', 'yara') and not self.use_yara))

    def _emit(self, stage: str | None) -> None:
        if self.on_progress:
            self.on_progress(stage, self.scanned_steps, self.total_steps, len(self.threats_found), self.paused)

    def pause(self) -> bool:
        with self._lock:
            if self.paused or self.cancelled:
                return self.paused
            self.paused = True
            if self._proc and self._proc.poll() is None:
                try:
                    os.killpg(self._proc.pid, signal.SIGSTOP)
                except ProcessLookupError:
                    pass
        self._emit(None)
        return True

    def resume(self) -> bool:
        with self._lock:
            if not self.paused or self.cancelled:
                return False
            self.paused = False
            if self._proc and self._proc.poll() is None:
                try:
                    os.killpg(self._proc.pid, signal.SIGCONT)
                except ProcessLookupError:
                    pass
        self._emit(None)
        return True

    def cancel(self) -> None:
        with self._lock:
            self.cancelled = True
            proc = self._proc
            if proc and proc.poll() is None:
                try:
                    # Never wake a stopped scanner to cancel it. A retired
                    # automatic worker must not continue reading on battery.
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            self.paused = False

    def _wait_if_paused(self) -> None:
        while True:
            with self._lock:
                if self.cancelled or not self.paused:
                    return
            time.sleep(0.1)

    def run(self) -> dict:
        if self.use_clamav and self.clam_targets and not self.cancelled:
            self._run_clamav()
        if self.use_yara and self.yara_targets and not self.cancelled:
            self._run_yara()
        return {
            'cancelled': self.cancelled,
            'complete': not self.cancelled and not self.failed and self.scanned_steps == self.total_steps,
            'scanned_files': len(self.targets),
            'threats': list(self.threats_found),
        }

    def _checked(self, engine, checked):
        """Keep verified results independent, even when the next engine is interrupted."""
        if not checked:
            return
        if self.on_checked:
            self.on_checked(engine, checked)
        elif self.index:
            clean = [entry for entry, hit in checked if not hit]
            self.index.mark_verified(clean, self.clamav_info.get('version') if engine == 'clamav' else None,
                                     self.yara_info.get('version') if engine == 'yara' else None)
        self.scanned_steps += len(checked)
        self._emit('ClamAV' if engine == 'clamav' else 'YARA')

    def _wrap_ionice(self, cmd: list[str]) -> list[str]:
        if self.lockscreen:
            if shutil.which('nice'):
                cmd = ['nice', '-n', '19', *cmd]
            if shutil.which('ionice'):
                cmd = ['ionice', '-c', '3', *cmd]
        return cmd

    def _scan_list(self, cmd, entries, consume, *, clamav=False):
        self._wait_if_paused()
        if self.cancelled:
            return
        # Both CLIs use a newline-delimited manifest. Never interpret part
        # of a filename as another target or accept a truncated verdict.
        with tempfile.TemporaryDirectory(prefix='infinityos-scan-') as tmp:
            aliases = {}
            manifest = Path(tmp) / 'paths'
            with manifest.open('w', encoding='utf-8') as out:
                for path, _, _ in entries:
                    if self.cancelled:
                        return
                    if '\n' in path or '\r' in path or isinstance(index_path(path), bytes):
                        # Give the CLI a private, single-line name for this file.
                        alias = Path(tmp) / f'entry-{len(aliases)}'
                        alias.symlink_to(path)
                        aliases[str(alias)] = path
                        path = str(alias)
                    out.write(path + '\n')
            with self._lock:
                if self.cancelled:
                    return
                proc = subprocess.Popen(
                    self._wrap_ionice([*cmd, str(manifest)]), stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL if clamav else subprocess.STDOUT,
                    text=True, errors='replace', start_new_session=True,
                )
                self._proc = proc
                if self.paused:
                    try:
                        os.killpg(proc.pid, signal.SIGSTOP)
                    except ProcessLookupError:
                        pass
            try:
                for line in proc.stdout:
                    if self.cancelled:
                        break
                    line = line.rstrip('\r\n')
                    if aliases:
                        if clamav:
                            name, sep, verdict = line.rpartition(': ')
                            line = aliases.get(name, name) + sep + verdict
                        else:
                            rule, sep, name = line.partition(' ')
                            line = rule + sep + aliases.get(name, name)
                    consume(line)
            except BaseException:
                proc.kill()
                raise
            finally:
                proc.stdout.close()
                code = proc.wait()
                with self._lock:
                    self._proc = None
            return code

    def _run_clamav(self):
        self._emit('ClamAV')
        remaining = {}
        for path, size, mtime in self.clam_targets:
            if self.cancelled:
                return
            name = str(path)
            remaining[name] = (name, size, mtime)
        entries = remaining.values()
        checked = []
        detections = 0

        def consume(line):
            nonlocal detections
            path, _, verdict = line.rpartition(': ')
            entry = remaining.pop(path, None)
            if not entry:
                return
            hit = verdict.endswith(' FOUND')
            if hit:
                detections += 1
                recorded = record_threat(Path(path), verdict[:-6].strip(), 'ClamAV', lambda: self.cancelled)
                if recorded:
                    self.threats_found.append(recorded)
            elif verdict != 'OK':
                self.failed = True
                return
            checked.append((entry, hit))
            # Always hold the final batch until the process exits. Otherwise
            # an error after its final verdict leaves no work for the retry.
            if len(checked) >= 64 and remaining:
                self._checked('clamav', checked)
                checked.clear()

        code = self._scan_list(['clamscan', '--stdout', '--no-summary', '-f'], entries, consume, clamav=True)
        valid_exit = code == 0 or (code == 1 and detections > 0)
        if self.cancelled or valid_exit or remaining or self.failed:
            # Preserve explicit verdicts on pause and on individual file
            # failures. Unreported and failed entries stay in the queue.
            self._checked('clamav', checked)
        if remaining or not valid_exit:
            self.failed = True

    def _run_yara(self):
        compiled = self.yara_info.get('compiled_path')
        rules = ['-C', compiled] if compiled and Path(compiled).is_file() else list(self.yara_info.get('rule_files') or [])
        if not rules:
            self.failed = True
            return
        cmd = ['yara', '-w', '-p', '1' if self.lockscreen else '2', '--scan-list', *rules]
        for offset in range(0, len(self.yara_targets), 128):
            if self.cancelled:
                return
            self._emit('YARA')
            chunk = [(str(p), sz, mt) for p, sz, mt in self.yara_targets[offset:offset + 128]]
            paths = {entry[0] for entry in chunk}
            hits = set()
            invalid = False

            def consume(line):
                nonlocal invalid
                rule, _, path = line.partition(' ')
                if path not in paths:
                    # YARA can report individual read errors even on exit 0.
                    invalid = True
                    return
                hits.add(path)
                recorded = record_threat(Path(path), f'YARA.{rule}', 'YARA', lambda: self.cancelled)
                if recorded:
                    self.threats_found.append(recorded)

            code = self._scan_list(cmd, chunk, consume)
            if self.cancelled:
                return
            if code != 0 or invalid:
                self.failed = True
                continue
            self._checked('yara', [(entry, entry[0] in hits) for entry in chunk])


def send_monitor_command(payload: dict, timeout: float = 2.0) -> dict | None:
    """Send a JSON control command to the user's infinityos-security-monitor socket."""
    sock_path = control_socket_path()
    if not sock_path.exists():
        return None
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(timeout)
            client.connect(str(sock_path))
            client.sendall((json.dumps(payload) + '\n').encode('utf-8'))
            data = b''
            while not data.endswith(b'\n'):
                chunk = client.recv(4096)
                if not chunk:
                    break
                data += chunk
            return json.loads(data.decode('utf-8')) if data else None
    except (OSError, ValueError):
        return None


def update_database_privileged(engine: str, interactive: bool = True) -> tuple[bool, str]:
    action = 'update-clamav' if engine == 'clamav' else 'update-yara'
    cmd = ['pkexec']
    if not interactive:
        cmd.append('--disable-internal-agent')
    cmd.extend([HELPER_PATH, action])
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, check=False, timeout=300,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)
    if proc.returncode == 0:
        return True, (proc.stdout or '').strip()
    return False, (proc.stderr or proc.stdout or f'Exit code {proc.returncode}').strip()


def ensure_clamav_initialized(
    db_dir: Path = CLAMAV_DB_DIR,
    status_file: Path = CLAMAV_STATUS_FILE,
    interactive: bool = False,
) -> dict:
    """Ensure ClamAV signatures are downloaded before the first scan runs."""
    info = clamav_database_info(db_dir=db_dir, status_file=status_file)
    if info.get('installed') and not info.get('ready'):
        update_database_privileged('clamav', interactive=interactive)
        info = clamav_database_info(db_dir=db_dir, status_file=status_file)
    return info
