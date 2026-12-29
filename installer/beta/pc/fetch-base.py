"""Resolve a verified official x64 base without accepting an arbitrary artifact URL."""
import hashlib
import json
from pathlib import Path
import re
import subprocess as sp
import sys

ORIGIN = 'https://pub-e469fa86a4a44e72bc57e09b9a85eb81.r2.dev'


def image(release):
    revision = release['revision']
    entry = release['images']['x64']
    name = entry['filename']
    if (not re.fullmatch('[a-f0-9]{40}',revision) or
            not re.fullmatch(r'InfinityOS-[0-9.]+-Fedora45-GNOME51-x86_64-'+revision[:7]+r'-[0-9]{8}\.iso',name)
            or entry['url'] != f'{ORIGIN}/releases/{revision}/{name}'
            or not re.fullmatch('[a-f0-9]{64}',entry['sha256'])
            or type(entry['bytes']) is not int or entry['bytes'] <= 0):
        raise ValueError('Unexpected stable image manifest')
    return entry


if __name__ == '__main__':
    dest = Path(sys.argv[1])
    if dest.exists():
        raise FileExistsError(dest)
    curl = ['curl','--proto','=https','--fail','--silent','--show-error','--retry','4']
    release = json.loads(sp.check_output([*curl,ORIGIN+'/latest.json']))
    entry = image(release)
    print('Official base',entry['filename'],entry['sha256'],flush=True)
    sp.run([*curl,'--output',dest,entry['url']], check=True)
    with dest.open('rb') as f:
        if dest.stat().st_size != entry['bytes'] or hashlib.file_digest(f,'sha256').hexdigest()!=entry['sha256']:
            raise ValueError('Official base checksum mismatch')
