# SPDX-License-Identifier: GPL-3.0-or-later
"""Read only finalized GameHub recordings in Videos/InfinityOS."""
import base64
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

from gi.repository import GLib

DEST = Path(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_VIDEOS) or Path.home() / 'Videos') / 'InfinityOS'
NAME = re.compile(r'(Game|Replay) (\d{4}-\d\d-\d\d) (\d\d-\d\d-\d\d) [a-z0-9_]{8,16}\.(mkv|mp4)')
PAGE = 4


def identity(info):
    return f'{info.st_dev}/{info.st_ino}/{info.st_size}/{info.st_mtime_ns}'


def inspect(path):
    match = NAME.fullmatch(path.name)
    if not match:
        return None
    try:
        info = path.lstat()
    except OSError:
        return None
    if not stat.S_ISREG(info.st_mode) or not info.st_size or info.st_uid != os.getuid():
        return None
    kind, date, clock, ext = match.groups()
    return dict(name=path.name, token=identity(info), kind='Recording' if kind == 'Game' else kind,
                date=date, clock=clock.replace('-', ':'), format=ext.upper(),
                size=info.st_size, modified=info.st_mtime_ns)


def preview(item):
    # Limit access to the already-open clip, even if a file is replaced during
    # enumeration. Force the container and prevent external playlist lookups.
    try:
        with os.fdopen(os.open(DEST / item['name'], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as clip:
            if identity(os.fstat(clip.fileno())) != item['token']:
                return
            fmt = 'matroska' if item['format'] == 'MKV' else 'mov'
            try:
                metadata = json.loads(subprocess.check_output(
                    ['ffprobe', '-v', 'error', '-protocol_whitelist', 'file', '-f', fmt, '-show_entries',
                     'format=duration:chapter=start_time:chapter_tags=title', '-of', 'json',
                     '/proc/self/fd/0'],
                    stdin=clip, stderr=subprocess.DEVNULL, timeout=1))
                duration = float(metadata.get('format', {}).get('duration', 0))
                marks = []
                for entry in metadata.get('chapters', [])[:240]:
                    title = entry.get('tags', {}).get('title')
                    time = float(entry.get('start_time', -1))
                    if title in ('Highlight', 'Push-to-talk', 'Chat audio') and 0 <= time < duration:
                        marks.append([int(time), title])
                item['marks'] = marks
                if 0 < duration < 10**8:
                    item['seconds'] = round(duration)
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
            image = subprocess.check_output(
                ['ffmpeg', '-v', 'error', '-nostdin', '-threads', '1', '-protocol_whitelist', 'file',
                 '-f', fmt, '-i', '/proc/self/fd/0', '-map', '0:v:0', '-frames:v', '1', '-vf',
                 'scale=256:144:force_original_aspect_ratio=decrease,pad=256:144:(ow-iw)/2:(oh-ih)/2',
                 '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                stdin=clip, stderr=subprocess.DEVNULL, timeout=2)
            if len(image) == 256 * 144 * 3:
                item['image'] = base64.b64encode(image).decode('ascii')
    except (OSError, subprocess.SubprocessError):
        pass  # A missing thumbnail must not hide a playable recording.


def listing(page):
    items = [item for path in DEST.iterdir() if (item := inspect(path))] if DEST.is_dir() else []
    items.sort(key=lambda i: (i['modified'], i['name']), reverse=True)
    pages = max(1, (len(items) + PAGE - 1) // PAGE)
    page = max(0, min(page, pages - 1))
    visible = items[page * PAGE:(page + 1) * PAGE]
    for item in visible:
        preview(item)
    return dict(items=visible, page=page, pages=pages, count=len(items),
                folder=DEST.as_uri() if DEST.is_dir() else None)


def resolve(name, token):
    if NAME.fullmatch(name):
        item = inspect(DEST / name)
        if item and item['token'] == token:
            return dict(uri=(DEST / name).as_uri())
    return dict(error='Clip moved or changed. Refresh the gallery.')


if __name__ == '__main__':
    try:
        result = resolve(*sys.argv[2:]) if sys.argv[1] == 'open' else listing(int(sys.argv[1]))
    except (ValueError, OSError):
        result = dict(error='Could not read the GameHub clips folder.')
    print(json.dumps(result))
