"""Remove only zero padding beyond both the ISO and the backup GPT."""
from pathlib import Path
import sys


def finish(image):
    if not image.is_file():
        raise ValueError('Expected an ISO file')
    with image.open('r+b') as out:
        out.seek(16 * 2048)
        descriptor = out.read(2048)
        out.seek(512)
        header = out.read(512)
        end = int.from_bytes(descriptor[80:84], 'little') * 2048
        if (descriptor[:7] != b'\x01CD001\x01' or header[:8] != b'EFI PART' or
                end != (int.from_bytes(header[32:40], 'little') + 1) * 512 or
                not 0 <= image.stat().st_size - end <= 512 * 1024):
            raise ValueError('Unexpected ISO or GPT boundary')
        out.seek(end - 512)
        if out.read(512)[:8] != b'EFI PART' or any(out.read()):
            raise ValueError('Missing backup GPT or unexpected trailing data')
        out.truncate(end)


if __name__ == '__main__':
    finish(Path(sys.argv[1]))
