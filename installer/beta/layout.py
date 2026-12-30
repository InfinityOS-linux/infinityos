"""Disk geometry shared by review and the installer. All offsets are 512-byte sectors."""
MIB = 2048
GIB = 1024 * MIB
MIN_GIB = 40
MIN_SPACE = MIN_GIB * GIB - 2 * MIB
MIN_HOME = 4
EFI = 'C12A7328-F81F-11D2-BA4B-00A0C93EC93B'
LINUX = '0FC63DAF-8483-4772-8E79-3D69D8477DE4'


def valid_passphrase(value):
    # Early boot uses the US console keymap. Also keep the pipe protocol line-safe.
    return (isinstance(value, str) and 8 <= len(value) <= 128 and
            value.isascii() and value.isprintable() and bool(value.strip()))


def geometry(sectors, table=None):
    """Expose just partition numbers and geometry, never labels, paths or commands."""
    if type(sectors) is not int or sectors < MIN_GIB * GIB:
        raise ValueError('The disk must have at least 40 GiB.')
    first, end = MIB, sectors - 33
    kept = []
    if table is not None:
        if (table['label'] != 'gpt' or table['unit'] != 'sectors' or table['sectorsize'] != 512
                or table['firstlba'] < 34 or table['lastlba'] != end - 1):
            raise ValueError('Only standard 512-byte GPT disks are supported.')
        first = table['firstlba']
        ids = set()
        for part in table.get('partitions', []):
            prefix = table['device'] + ('p' if table['device'][-1].isdigit() else '')
            suffix = part['node'].removeprefix(prefix)
            if (not part['node'].startswith(prefix) or not suffix.isascii() or not suffix.isdecimal()
                    or suffix.startswith('0') or not 1 <= int(suffix) <= 128 or part['uuid'] in ids):
                raise ValueError('Invalid or ambiguous GPT entry.')
            ids.add(part['uuid'])
            kept.append([part['start'], part['size'], int(suffix)])
        if len(kept) > 128 or len({p[2] for p in kept}) != len(kept):
            raise ValueError('Insufficient free GPT entries or duplicate partition numbers.')
    kept.sort()
    gaps = []
    cursor = first
    for start, size, number in kept + [[end, 0, 0]]:
        if start < cursor or size < (1 if number else 0):
            raise ValueError('Overlapping or invalid partitions. No changes were made.')
        left = (cursor + MIB - 1) // MIB * MIB
        right = start // MIB * MIB
        if right - left >= MIN_SPACE:
            gaps.append([left, right - left])
        cursor = start + size
    return dict(sectors=sectors, kept=kept, gaps=gaps)


def capacity(gap):
    # A nominal 40 GiB disk loses two MiB to alignment and the GPT headers.
    return (gap[1] + 2 * MIB) // GIB


def suggested(disk):
    if len(disk['kept']) > 125:
        raise ValueError('Three unused GPT entries are required.')
    if not disk['gaps']:
        raise ValueError('No contiguous 40 GiB space. Existing partitions cannot be resized here.')
    start, size = max(disk['gaps'], key=lambda g: g[1])
    return dict(mode='auto', start=start, size=size, home=0)


def whole_drive(disk):
    """Derive a fresh GPT layout independently of the current partitions."""
    return dict(suggested(geometry(disk['sectors'])), mode='erase')


def plan(disk, choice):
    """Validate the complete intent and derive every new partition server-side."""
    if (type(choice) is not dict or set(choice) != {'mode','start','size','home'}
            or any(type(choice[k]) is not int for k in ('start','size','home'))):
        raise ValueError('Invalid partition request.')
    if choice['mode'] == 'erase':
        if choice != whole_drive(disk):
            raise ValueError('Formatting requires the exact full-drive layout.')
        disk = geometry(disk['sectors'])
        choice = dict(choice, mode='auto')
    start, size, home = choice['start'], choice['size'], choice['home']
    gap = next((g for g in disk['gaps'] if g[0] == start), None)
    if choice['mode'] == 'auto':
        if choice != suggested(disk):
            raise ValueError('Automatic layout changed.')
    elif choice['mode'] != 'custom':
        raise ValueError('Unknown partition mode.')
    if (not gap or len(disk["kept"]) > 125 or size < MIN_SPACE or size > gap[1] or size % MIB or
            home % GIB or (home and (home < MIN_HOME * GIB or len(disk['kept']) > 124)) or
            size - home < MIN_SPACE):
        raise ValueError('Layout does not fit in the selected space.')
    specs = [('EFI', GIB, EFI), ('Boot', 2 * GIB, LINUX),
             ('System', size - 3 * GIB - home, LINUX)]
    if home:
        specs.append(('Home', home, LINUX))
    parts = []
    for role, length, kind in specs:
        parts.append(dict(role=role, start=start, size=length, type=kind))
        start += length
    return parts
