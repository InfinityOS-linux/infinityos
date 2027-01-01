"""Read-only inventory for the PC installer. Never take device paths from the UI."""
import json
import platform
from pathlib import Path
import re
import subprocess as sp

from layout import geometry
import storage

COLUMNS = 'NAME,TYPE,SIZE,SERIAL,WWN,RO,RM,MOUNTPOINTS,FSTYPE,PTTYPE,LOG-SEC,TRAN,HOTPLUG,MODEL,MAJ:MIN'


def require_pc():
    if ('rd.infinityos.pc=1' not in Path('/proc/cmdline').read_text().split()
            or not Path('/sys/firmware/efi/efivars').is_mount()
            or 'rw' not in storage.read('findmnt','-no','OPTIONS','-M','/sys/firmware/efi/efivars').split(',')):
        raise ValueError('Start Chroma in UEFI mode with writable firmware variables.')
    storage.read('efibootmgr')


def media():
    mount = '/run/initramfs/live'
    if storage.read('findmnt', '-no', 'FSTYPE', '-M', mount) != 'iso9660':
        raise ValueError('Write the ISO directly to a USB drive and boot from it.')
    source = storage.read('findmnt', '-no', 'MAJ:MIN', '-M', mount)
    path = (Path('/sys/dev/block') / source).resolve(strict=True)
    if (path/'partition').exists():
        path = path.parent
    if not (path/'diskseq').exists() or any((path/'slaves').iterdir()):
        raise ValueError('Cannot identify the installation media.')
    return path.name


def eligible(disk, live, path):
    name = disk['name']
    nvme = disk['tran'] == 'nvme' and re.fullmatch(r'nvme[0-9]+n[1-9][0-9]*', name)
    sata = disk['tran'] in ('sata','ata') and re.fullmatch(r'sd[a-z]+', name)
    # ARM PCI hosts may be children of platform devices. VirtIO block
    # targets must also have the kernel's VirtIO topology and a stable ID.
    arm = platform.machine() == 'aarch64'
    bus = path.startswith('/sys/devices/pci') or (arm and path.startswith('/sys/devices/platform/'))
    virtio = (arm and disk['tran'] in (None, 'virtio') and re.fullmatch(r'vd[a-z]+', name)
              and re.search(r'/virtio[0-9]+/block/' + name + r'$', path))
    if (disk['type'] != 'disk' or name == live or not (nvme or sata or virtio)
            or not bus or '/usb' in path
            or disk['hotplug'] != 0 or disk['ro'] != 0 or disk['rm'] != 0
            or not (disk['serial'] or disk['wwn']) or disk['size'] < 40 * 1024**3
            or disk['log-sec'] != 512 or disk['fstype'] or disk['pttype'] not in (None, 'gpt')
            or (not disk['pttype'] and disk.get('children'))):
        raise ValueError('Unsupported drive.')
    storage.idle(disk)
    for child in disk.get('children', []):
        fs = child.get('fstype') or ''
        if fs.endswith('_member') or fs in ('LVM2_member','zfs_member','iso9660'):
            raise ValueError('Storage pool or installation media detected.')


def describe(disk, live):
    name = disk['name']
    path = (Path('/sys/block') / name).resolve(strict=True)
    eligible(disk, live, str(path))
    # PCI devices behind an external Thunderbolt/USB4 bridge are untrusted.
    for parent in path.parents:
        flag = parent/'untrusted'
        if flag.exists() and flag.read_text().strip() != '0':
            raise ValueError('External device.')
    seq = (path/'diskseq').read_text().strip()
    if (path/'dev').read_text().strip() != disk['maj:min'] or (path/'queue/zoned').read_text().strip() != 'none':
        raise ValueError('Storage changed or unsupported.')
    device = '/dev/' + name
    sectors = disk['size'] // 512
    table = storage.probe(device, sectors, disk['pttype'] == 'gpt')
    info = geometry(sectors, table)
    storage.kernel_check(table, device)
    if seq != (path/'diskseq').read_text().strip():
        raise ValueError('Storage changed during inspection.')
    model = ' '.join((disk['model'] or disk['tran'] or 'VirtIO').split())[:36]
    serial = (disk['serial'] or disk['wwn']).strip()
    info.update(device=device, title=f'{model} · {device} · …{serial[-8:]}',
                identity=[str(path),disk['maj:min'],disk['serial'],disk['wwn'],disk['tran']])
    return seq, info, table


def inventory(only=None):
    live = media()
    sp.run(['udevadm','settle','--timeout=20'], check=True)
    devices = json.loads(storage.read('lsblk','-Jb','-o',COLUMNS))['blockdevices']
    result = []
    for disk in devices:
        if disk['type'] != 'disk' or (only and '/dev/'+disk['name'] != only):
            continue
        try:
            result.append(describe(disk, live))
        except (ValueError, OSError, sp.CalledProcessError) as exc:
            print(disk['name'], exc, flush=True)
    if not result:
        types = 'SATA, NVMe or VirtIO' if platform.machine() == 'aarch64' else 'SATA or NVMe'
        raise ValueError(f'No eligible drive. Use an idle internal {types} drive with a stable ID, '
                         'a blank or healthy GPT layout and at least 40 GiB. '
                         'Unmount volumes and restart the live session.')
    return result
