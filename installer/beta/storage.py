"""GPT inspection and verified partitioning for a reviewed disk."""
import fcntl
import json
import os
from pathlib import Path
import struct
import subprocess as sp
import uuid
import zlib

from layout import plan

DEVICE = '/dev/vda'


def read(*cmd):
    result = sp.run(cmd, check=True, capture_output=True, text=True, env=dict(os.environ, LC_ALL='C'))
    if result.stderr.strip():
        raise ValueError('Storage inspection reported a problem. Check the partition table.')
    return result.stdout.strip()


def signatures(device):
    data = json.loads(read('wipefs', '--json', '--no-act', '--output', 'TYPE', device))
    return sorted(item['type'] for item in data['signatures'])


def probe(device, sectors, gpt):
    """Require both matching GPT copies, a single protective MBR entry and 128 slots."""
    if not gpt:
        if signatures(device):
            raise ValueError('Unexpected disk signature. Use a blank or healthy GPT disk.')
        return None
    if signatures(device) != ['PMBR', 'gpt', 'gpt']:
        raise ValueError('Unsupported or damaged partition table. No repairs will be attempted.')
    with open(device, 'rb', buffering=0) as disk:
        mbr = disk.read(512)
        primary = disk.read(512)
        entries = disk.read(16384)
        disk.seek((sectors - 33) * 512)
        mirror = disk.read(16384)
        backup = disk.read(512)
    if (len(mbr) != 512 or mbr[510:] != b'\x55\xaa' or mbr[450] != 0xee or
            any(mbr[462:510]) or len(entries) != 16384 or entries != mirror or
            primary[40:72] != backup[40:72]):
        raise ValueError('Nonstandard or inconsistent GPT. Use a different disk.')
    # Never let a utility silently fall back to the surviving GPT copy.
    for header, here, other, array in ((primary, 1, sectors-1, 2),
                                       (backup, sectors-1, 1, sectors-33)):
        if (len(header) != 512 or header[:8] != b'EFI PART' or
                struct.unpack_from('<I', header, 12)[0] != 92 or
                struct.unpack_from('<QQ', header, 24) != (here, other) or
                struct.unpack_from('<QIII', header, 72) != (array, 128, 128, zlib.crc32(entries)) or
                struct.unpack_from('<I', header, 16)[0] != zlib.crc32(header[:16]+bytes(4)+header[20:92])):
            raise ValueError('Damaged GPT header or partition entries. No repair was attempted.')
    read('sfdisk', '--verify', device)
    table = json.loads(read('sfdisk', '--json', device))['partitiontable']
    if table['device'] != device:
        raise ValueError('Disk identity changed.')
    return table


def idle(disk):
    for entry in [disk, *disk.get('children', [])]:
        if (entry.get('ro') or entry.get('rm') or any(entry.get('mountpoints') or []) or
                (entry is not disk and (entry['type'] != 'part' or entry.get('children')))):
            raise ValueError('Unmount disk partitions and restart the live session.')


def kernel_check(table, device=DEVICE):
    """Never format a stale device node, even if the partition table was updated."""
    expected = {p['node']: p for p in (table or {}).get('partitions', [])}
    nodes = set()
    root = Path('/sys/block') / Path(device).name
    for path in [root, *(p.parent for p in root.glob('*/partition'))]:
        rdev = Path('/dev',path.name).stat().st_rdev
        if f'{os.major(rdev)}:{os.minor(rdev)}' != (path/'dev').read_text().strip():
            raise ValueError('Stale block device.')
        if any((path/'holders').iterdir()):
            raise ValueError('Disk is in use.')
        if path == root:
            continue
        node = '/dev/' + path.name
        part = expected.get(node)
        if (not part or not Path(node).is_block_device() or
                int((path/'start').read_text()) != part['start'] or
                int((path/'size').read_text()) != part['size']):
            raise ValueError('Kernel and partition table disagree.')
        nodes.add(node)
    if nodes != set(expected):
        raise ValueError('Partition devices are not ready.')


def script(parts, append):
    lines = [] if append else ['label: gpt']
    for p in parts:
        lines.append('start={start},size={size},type={type},uuid={uuid},name="InfinityOS {role}"'.format(**p))
    return '\n'.join(lines) + '\n'


def write_table(device, previous, disk, choice):
    """Only the reviewed erase mode can replace an existing partition table."""
    parts = plan(disk, choice)
    for part in parts:
        part['uuid'] = str(uuid.uuid4()).upper()
    erase = choice['mode'] == 'erase'
    append = previous is not None and not erase
    args = ['sfdisk', '--lock=no', '--wipe=never', '--quiet']
    if append:
        args.append('--append')
    text = script(parts, append)
    sp.run([*args, '--no-act', '--wipe-partitions=never', device], input=text, text=True, check=True)
    wipe = '--wipe-partitions=always' if erase else '--wipe-partitions=never'
    sp.run([*args, wipe, device], input=text, text=True, check=True)
    return parts


def resolve(previous, current, parts):
    """Match by newly generated GUID *and* exact geometry, preserving every old entry."""
    old = (previous or {}).get('partitions', [])
    current_parts = current['partitions']
    if ((previous and previous['id'] != current['id']) or len(current_parts) != len(old) + len(parts)
            or any(p not in current_parts for p in old)):
        raise ValueError('The disk layout changed unexpectedly. Formatting stopped.')
    nodes = []
    for new in parts:
        matches = [p for p in current_parts if p not in old and
                   all(p[k] == new[k] for k in ('uuid','start','size','type'))]
        if len(matches) != 1:
            raise ValueError('New partition could not be verified. Formatting stopped.')
        nodes.append(matches[0]['node'])
    if len(set(nodes)) != len(nodes):
        raise ValueError('Duplicate partition devices.')
    return nodes


def apply(review, choice, inspect, env=None):
    """Hold the device lock across the last preflight and both sfdisk invocations."""
    seq, disk, previous = review
    device = disk.get('device', DEVICE)
    with open(device, 'rb', buffering=0) as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if inspect() != review:
            raise ValueError('Storage changed since review. Restart the live session.')
        parts = write_table(device, previous, disk, choice)
    sp.run(['udevadm', 'trigger', '--subsystem-match=block', '--action=change',
            '--sysname-match='+Path(device).name+'*'], check=True)
    sp.run(['udevadm', 'settle', '--timeout=20'], check=True)
    new_seq, new_disk, table = inspect()
    if seq != new_seq or disk.get('identity') != new_disk.get('identity') or disk['sectors'] != new_disk['sectors'] or not table:
        raise ValueError('Disk changed during partitioning.')
    # In erase mode require exactly the new entries, with fresh GUIDs and geometry.
    nodes = resolve(None if choice['mode'] == 'erase' else previous, table, parts)
    if any(signatures(node) for node in nodes):
        raise ValueError('Unexpected data in a new partition. Formatting stopped.')
    if env is not None:
        env['CHROMA_PARTS'] = ' '.join(p['uuid'] for p in parts)
    return nodes
