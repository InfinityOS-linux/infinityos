"""Generate /download/beta/ and optionally upload an isolated beta to R2."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

PREFIX = 'beta/installer'
HERE = Path(__file__).resolve().parent
NAME = 'InfinityOS-2.1-Chroma-Installer-VM-Beta-x86_64.iso'


PC_NAME = 'InfinityOS-2.1-Chroma-Installer-PC-Beta-x86_64.iso'
PC_FILE = re.compile(r'InfinityOS-([0-9]+(?:\.[0-9]+){1,2})-Chroma-Installer-PC-Beta-x86_64'
                     r'(?:-[a-f0-9]{7}-[0-9]{8})?\.iso')
PC_PREFIX = PREFIX + '/pc'


def prepare(iso, website, origin):
    pc = PC_FILE.fullmatch(iso.name)
    if (not pc and iso.name != NAME) or not iso.is_file() or iso.stat().st_size == 0:
        raise ValueError('Expected a non-empty Chroma beta ISO')
    url = urlsplit(origin)
    if (url.scheme != 'https' or not re.fullmatch(r'[A-Za-z0-9.-]+', url.netloc)
            or url.path or url.query or url.fragment):
        raise ValueError('Specify the HTTPS R2 public origin without a trailing slash')
    sha, md5 = hashlib.sha256(), hashlib.md5(usedforsecurity=False)
    with iso.open('rb') as f:
        while chunk := f.read(8 * 1024**2):
            sha.update(chunk)
            if pc:
                md5.update(chunk)
    digest = sha.hexdigest()
    checksum = iso.with_suffix('.iso.sha256')
    if checksum.read_text().split() != [digest, iso.name]:
        raise ValueError('Checksum mismatch')
    if pc:
        md5_file = iso.with_suffix('.iso.md5')
        if md5_file.exists() and md5_file.read_text().split() != [md5.hexdigest(),iso.name]:
            raise ValueError('MD5 mismatch')
        if not md5_file.exists():
            md5_file.write_text(f'{md5.hexdigest()}  {iso.name}\n')
        key = f'{PC_PREFIX}/{digest}'
        manifest = dict(channel='pc-beta',arch='x86_64',version=pc[1],filename=iso.name,
                        sha256=digest,md5=md5.hexdigest(),bytes=iso.stat().st_size,
                        url=f'{origin}/{key}/{iso.name}')
        website.mkdir(parents=True,exist_ok=True)
        latest = website/'latest.json'
        latest.write_text(json.dumps(manifest,indent=2)+'\n')
        return [(iso, f'{key}/{iso.name}'), (checksum, f'{key}/{checksum.name}'),
                (md5_file, f'{key}/{md5_file.name}'), (latest, f'{key}/manifest.json'),
                (latest, f'{PC_PREFIX}/latest.json')]
    key = f'{PREFIX}/{digest}'
    manifest = dict(channel='vm-beta', arch='x86_64', sha256=digest, bytes=iso.stat().st_size,
                    url=f'{origin}/{key}/{iso.name}', launcher=f'{origin}/{key}/run-vm',
                    controller=f'{origin}/{key}/run-vm-controller')
    page = (HERE/'index.template.html').read_text()
    for name in ['url', 'sha256', 'launcher', 'controller']:
        page = page.replace('{{'+name+'}}', manifest[name])
    website.mkdir(parents=True, exist_ok=True)
    (website/'index.html').write_text(page)
    (website/'latest.json').write_text(json.dumps(manifest, indent=2)+'\n')
    return [(iso, f'{key}/{iso.name}'), (checksum, f'{key}/{checksum.name}'),
            (HERE/'run-vm', f'{key}/run-vm'), (HERE/'run-vm-controller', f'{key}/run-vm-controller'),
            (website/'latest.json', f'{PREFIX}/latest.json')]


def upload(items):
    import boto3
    from boto3.s3.transfer import TransferConfig
    account, bucket = os.environ['R2_ACCOUNT_ID'], os.environ['R2_BUCKET']
    if not re.fullmatch('[a-f0-9]{32}', account):
        raise ValueError('Invalid account')
    client = boto3.client('s3', region_name='auto',
                          endpoint_url=f'https://{account}.r2.cloudflarestorage.com')
    config = TransferConfig(multipart_chunksize=64*1024**2, max_concurrency=4)
    pc = any(key.startswith(PC_PREFIX+'/') for _,key in items)
    if pc:
        manifest = json.loads(items[-1][0].read_text())
        keybase = f"{PC_PREFIX}/{manifest['sha256']}/"
        expected = [keybase+manifest['filename']+suffix for suffix in ('','.sha256','.md5')]
        if ([k for _,k in items] != expected + [keybase+'manifest.json',PC_PREFIX+'/latest.json']
                or manifest['channel'] != 'pc-beta' or not PC_FILE.fullmatch(manifest['filename'])
                or not re.fullmatch('[a-f0-9]{64}',manifest['sha256'])):
            raise ValueError('Invalid PC beta publication plan')
    for path, key in items:
        if not key.startswith(PREFIX+'/') or '..' in key:
            raise ValueError('Unexpected destination')
        meta = {'CacheControl':'no-store', 'ContentType':'application/json'} if path.suffix=='.json' else {
            'ContentDisposition':f'attachment; filename="{path.name}"',
            'ContentType':'application/octet-stream'}
        if pc and path.suffix=='.iso':
            meta['Metadata'] = {field:manifest[field] for field in ('sha256','md5')}
        print('Uploading', key, flush=True)
        client.upload_file(str(path), bucket, key, ExtraArgs=meta, Config=config)
        head = client.head_object(Bucket=bucket, Key=key)
        if head['ContentLength'] != path.stat().st_size:
            raise RuntimeError(f'Could not verify {key}')
        if pc:
            if path.suffix == '.iso':
                if head.get('Metadata') != meta['Metadata'] or head['ContentLength'] != manifest['bytes']:
                    raise RuntimeError('Uploaded beta metadata mismatch')
            elif client.get_object(Bucket=bucket, Key=key)['Body'].read() != path.read_bytes():
                raise RuntimeError(f'Uploaded content mismatch for {key}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('iso',type=Path)
    parser.add_argument('website',type=Path)
    parser.add_argument('--upload-beta',action='store_true')
    args=parser.parse_args()
    files=prepare(args.iso,args.website,os.environ['R2_PUBLIC_URL'])
    for path, key in files:
        print(path.name, '->', key)
    if args.upload_beta:
        upload(files)
