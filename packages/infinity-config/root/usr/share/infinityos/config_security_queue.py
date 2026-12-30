"""One resumable automatic scan per user. Only the monitor worker writes the queue."""
from __future__ import annotations

import json
import os
from pathlib import Path
import stat

import config_security as sec


class Interrupted(Exception):
    """Eligibility changed while the scanner was preparing."""


class AutomaticIndex(sec.ScanIndex):
    def __init__(self, db_path=None):
        super().__init__(db_path)
        self._conn.executescript("""
            PRAGMA journal_mode=WAL;
            PRAGMA synchronous=NORMAL;
            CREATE TABLE IF NOT EXISTS schedule (
                id INTEGER PRIMARY KEY CHECK(id=1), covered REAL, automatic REAL,
                retries INTEGER DEFAULT 0, retry_at REAL, pending INTEGER DEFAULT 0,
                discovery TEXT);
            INSERT OR IGNORE INTO schedule(id) VALUES(1);
            CREATE TABLE IF NOT EXISTS directories (path TEXT UNIQUE, visited INTEGER DEFAULT 0);
            CREATE INDEX IF NOT EXISTS to_visit ON directories(visited);
            CREATE TABLE IF NOT EXISTS targets (
                path TEXT UNIQUE, size INTEGER, mtime_ns INTEGER, clamav TEXT, yara TEXT);
        """)

    def schedule(self):
        with self._lock:
            cursor = self._conn.execute('SELECT covered, automatic, retries, retry_at, pending FROM schedule')
            return dict(zip((col[0] for col in cursor.description), cursor.fetchone()))

    def begin(self):
        with self._lock, self._conn:
            self._conn.execute('UPDATE schedule SET pending=1, retry_at=NULL')

    def defer(self, retry_at):
        with self._lock, self._conn:
            self._conn.execute('UPDATE schedule SET retries=retries+1, retry_at=?', (retry_at,))

    def finish(self, completed=None, automatic=False):
        """Discard the snapshot only on explicit cancellation or confirmed coverage."""
        with self._lock, self._conn:
            self._conn.execute('DELETE FROM directories')
            self._conn.execute('DELETE FROM targets')
            self._conn.execute("""
                UPDATE schedule SET pending=0, discovery=NULL, retries=0, retry_at=NULL,
                covered=COALESCE(?,covered), automatic=COALESCE(?,automatic)
            """, (completed, completed if automatic else None))

    def progress(self):
        with self._lock:
            done, total = self._conn.execute("""
                SELECT count(clamav)+count(yara), 2*count(*) FROM targets
            """).fetchone()
            return done, total

    def _discover(self, roots, excluded, check):
        # A committed directory and its children enter the database together.
        # Interrupted discovery repeats at most the uncommitted group.
        key = json.dumps([list(map(str, roots)), sorted(map(str, excluded)), self.versions])
        db = self._conn
        with self._lock, db:
            if db.execute('SELECT discovery FROM schedule').fetchone()[0] != key:
                db.execute('DELETE FROM directories')
                db.executemany('INSERT OR IGNORE INTO directories(path) VALUES(?)', [(sec.index_path(p),) for p in roots])
                db.execute('UPDATE schedule SET discovery=?', (key,))

        while True:
            check()
            with self._lock:
                pending = db.execute('SELECT path FROM directories WHERE visited=0 ORDER BY rowid LIMIT 128').fetchall()
            if not pending:
                return
            with self._lock, db:
                for (name,) in pending:
                    try:
                        check()
                        path = Path(os.fsdecode(name))
                        if not self._excluded(path, excluded) and path.resolve() == path:
                            self._visit(path, excluded, check)
                    except (FileNotFoundError, NotADirectoryError, PermissionError):
                        # Optional startup files and other users' private directories.
                        pass
                    except Interrupted:
                        # Commit completed directories and leave this directory
                        # pending. Entries already discovered are deduplicated.
                        db.commit()
                        raise
                    db.execute('UPDATE directories SET visited=1 WHERE path=?', (name,))

    def _visit(self, path, excluded, check):
        st = path.lstat()
        if not stat.S_ISDIR(st.st_mode):
            self._add(path, st)
            return
        with os.scandir(path) as entries:
            for entry in entries:
                check()
                child = Path(entry.path)
                if child in excluded or entry.is_symlink():
                    continue
                try:
                    if entry.is_dir(follow_symlinks=False):
                        if entry.name not in sec.SKIP_DIR_NAMES:
                            self._conn.execute('INSERT OR IGNORE INTO directories(path) VALUES(?)', (sec.index_path(entry.path),))
                    elif entry.is_file(follow_symlinks=False):
                        self._add(child, entry.stat(follow_symlinks=False))
                except (FileNotFoundError, PermissionError):
                    continue

    def _add(self, path, st):
        if not self._eligible(path, st):
            return
        name = sec.index_path(path)
        clean = self._conn.execute(
            'SELECT clamav_ver,yara_ver FROM scanned_files WHERE path=? AND size=? AND mtime_ns=?',
            (name, st.st_size, st.st_mtime_ns)).fetchone() or (None, None)
        if clean == self.versions:
            return
        done = [v if v == current else None for v, current in zip(clean, self.versions)]
        self._conn.execute('INSERT OR IGNORE INTO targets VALUES(?,?,?,?,?)',
                           (name, st.st_size, st.st_mtime_ns, *done))

    @staticmethod
    def _excluded(path, excluded):
        return path in excluded or any(parent in excluded for parent in path.parents)

    @staticmethod
    def _eligible(path, st):
        return (stat.S_ISREG(st.st_mode) and 0 < st.st_size <= sec.LOCKSCREEN_MAX_FILE_BYTES
                and os.access(path, os.R_OK))

    def prepare(self, versions, excluded, cancelled, home=None):
        """Recover the current snapshot and return only outstanding checks per engine."""
        def check():
            if cancelled():
                raise Interrupted()

        check()
        self.versions = versions
        home = (home or Path.home()).resolve()
        skip = {Path(p).resolve() for p in excluded if p}
        skip.update((sec.user_data_dir().resolve(), sec.user_cache_dir().resolve()))
        self._discover([*sec.scan_hotspots(home), home], skip, check)
        clam, yara = [], []
        cursor = 0
        while True:
            check()
            with self._lock:
                rows = self._conn.execute('SELECT rowid,* FROM targets WHERE rowid>? ORDER BY rowid LIMIT 512',
                                          (cursor,)).fetchall()
            if not rows:
                break
            with self._lock, self._conn:
                for cursor, name, size, mtime, c, y in rows:
                    check()
                    path = Path(os.fsdecode(name))
                    try:
                        st = path.lstat()
                        keep = (self._eligible(path, st) and not self._excluded(path, skip)
                                and path.resolve() == path)
                    except (FileNotFoundError, NotADirectoryError, PermissionError):
                        keep = False
                    if not keep:
                        self._conn.execute('DELETE FROM targets WHERE rowid=?', (cursor,))
                        continue
                    prior = (size, mtime, c, y)
                    if (size, mtime) != (st.st_size, st.st_mtime_ns):
                        c = y = None
                    if c != versions[0]:
                        c = None
                        clam.append((path, st.st_size, st.st_mtime_ns))
                    if y != versions[1]:
                        y = None
                        yara.append((path, st.st_size, st.st_mtime_ns))
                    if prior != (st.st_size, st.st_mtime_ns, c, y):
                        self._conn.execute('UPDATE targets SET size=?,mtime_ns=?,clamav=?,yara=? WHERE rowid=?',
                                           (st.st_size, st.st_mtime_ns, c, y, cursor))
        return clam, yara

    def checked(self, engine, checked):
        """A finding completes work in this pass but never enters the clean cache."""
        version = self.versions[0 if engine == 'clamav' else 1]
        column = 'clamav' if engine == 'clamav' else 'yara'
        with self._lock, self._conn:
            self._conn.executemany(
                f'UPDATE targets SET {column}=? WHERE path=? AND size=? AND mtime_ns=?',
                [(version, sec.index_path(name), size, mt) for (name, size, mt), _ in checked])
        self.mark_verified([entry for entry, hit in checked if not hit],
                           version if engine == 'clamav' else None, version if engine == 'yara' else None)
