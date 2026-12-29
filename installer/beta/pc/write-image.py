"""Consume xorriso output into a private copy without unsharing identical blocks."""
import fcntl
import os
import struct
import sys


def align_payload(base, out, offset, chunk):
    # A larger directory tree can shift the entire live filesystem and archive.
    # Clone the shifted suffix once. The normal loop still checks every byte.
    clone = getattr(fcntl, 'FICLONERANGE', None)
    if clone is None:
        return
    window = os.pread(base.fileno(), len(chunk) + offset, 0)
    start = window.find(chunk)
    if start < 0 or start % 4096 or start == offset:
        return
    try:
        fcntl.ioctl(out.fileno(), clone, struct.pack('=qQQQ', base.fileno(), start, 0, offset))
    except OSError:
        pass  # The volume might not support reflinks.


with open(sys.argv[1], 'r+b', buffering=0) as out, open(sys.argv[2], 'rb') as base:
    offset = 0
    while chunk := sys.stdin.buffer.read(1024**2):
        if offset == 1024**2:
            align_payload(base, out, offset, chunk)
        if out.read(len(chunk)) != chunk:
            out.seek(offset)
            if out.write(chunk) != len(chunk):
                raise OSError('Incomplete ISO write')
        offset += len(chunk)
    if offset < 10_000_000_000:
        raise ValueError('Truncated image')
    out.truncate(offset)
