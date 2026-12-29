"""Consume xorriso output into a private copy without unsharing identical blocks."""
import sys

with open(sys.argv[1], 'r+b') as out:
    offset = 0
    while chunk := sys.stdin.buffer.read(1024**2):
        if out.read(len(chunk)) != chunk:
            out.seek(offset)
            out.write(chunk)
        offset += len(chunk)
    if offset < 10_000_000_000:
        raise ValueError('Truncated image')
    out.truncate(offset)
