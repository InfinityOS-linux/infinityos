"""One-shot guest service. Only the live user can request a reviewed install."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import pwd
import secrets
import socket
import struct
import subprocess as sp
import sys
import tempfile
import threading
import traceback

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))
from locale_data import settings
from layout import geometry, plan, valid_passphrase
import storage
from account import validate

PC = (APP/'pc-image').is_file()
if PC:
    import hardware
targets = {}
selected = None

SOURCE = Path('/run/initramfs/live') / ('LiveOS/squashfs.img' if PC else 'Chroma/system.tar.zst')
SOCKET = '/run/infinityos-chroma/installer'
lock = threading.Lock()
status = {'phase': 'Checking installation files', 'progress': 0}


def update(phase, **data):
    global status
    print(phase, flush=True)
    with lock:
        status = {'phase': phase, **data}


def output(*args):
    return sp.check_output(args, text=True).strip()


def eligible(devices):
    disks = [item for item in devices if item['type'] == 'disk' and not item['name'].startswith('zram')]
    if len(disks) != 1:
        raise ValueError('Attach exactly one VirtIO disk to the VM.')
    disk = disks[0]
    if (disk['name'] != 'vda' or disk['serial'] != 'CHROMA-BETA' or disk['ro']
            or disk['rm'] or disk.get('fstype') or disk.get('log-sec') != 512
            or disk.get('pttype') not in (None, 'gpt')
            or (not disk.get('pttype') and disk.get('children'))):
        raise ValueError('Use a tagged VirtIO disk with a blank or GPT partition table.')
    if disk['size'] < 40 * 1024**3:
        raise ValueError('The virtual disk must have at least 40 GiB.')
    storage.idle(disk)
    return disk


def check_firmware(secure, payload, lockdown=Path('/sys/kernel/security/lockdown'), pc=False, arch='x86_64'):
    if not secure.parent.is_dir():
        raise ValueError('UEFI firmware is required.')
    try:
        state = secure.read_bytes()[4:]
    except FileNotFoundError:
        state = None
    if pc and arch == 'aarch64':
        # QEMU's non-Secure-Boot AAVMF firmware omits the variable entirely.
        # Never treat malformed data or a read error as a disabled setting.
        if payload.exists():
            raise ValueError('ARM64 requires the rEFInd image.')
        if state == b'\x00':
            return
        if (state is None and lockdown.is_file() and '[none]' in lockdown.read_text().split()
                and output('systemd-detect-virt', '--vm') in ('qemu', 'kvm')):
            return
        raise ValueError('ARM64 requires Secure Boot off. Check the UEFI settings.')
    if pc and (arch != 'x86_64' or not payload.is_dir() or state not in (b'\x00', b'\x01')):
        raise ValueError('The signed PC image and readable UEFI settings are required.')
    if payload.is_dir():
        if state == b'\x01':
            if not lockdown.exists() or not any(
                    mode in lockdown.read_text() for mode in ('[integrity]', '[confidentiality]')):
                raise ValueError('Secure Boot is active but kernel lockdown is missing.')
        elif not pc:
            raise ValueError('Use the Secure Boot launcher with pre-enrolled UEFI keys.')
        sp.run(['sha256sum','--check','--status','SHA256SUMS'], cwd=payload, check=True)
    elif state not in (None, b'\x00'):
        raise ValueError('This image requires the standard VM launcher.')


def preflight():
    if 'rd.live.image' not in Path('/proc/cmdline').read_text().split():
        raise ValueError('Boot the InfinityOS live ISO.')
    if not PC and output('systemd-detect-virt', '--vm') not in ('kvm', 'qemu'):
        raise ValueError('This VM image only installs in QEMU or KVM.')
    secure = Path('/sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c')
    arch = os.uname().machine
    if PC and (APP/'pc-image').read_text().strip() != arch:
        raise ValueError('The Chroma installer does not match the live system architecture.')
    check_firmware(secure, APP/'secure', pc=PC, arch=arch)
    if PC:
        hardware.require_pc()


def inspect():
    preflight()
    if PC:
        return hardware.inventory(selected)[0]
    columns = 'NAME,TYPE,SIZE,SERIAL,RO,RM,MOUNTPOINTS,FSTYPE,PTTYPE,LOG-SEC'
    seq = Path('/sys/block/vda/diskseq').read_text().strip()
    disk = eligible(json.loads(output('lsblk', '-Jb', '-o', columns))['blockdevices'])
    sectors = disk['size'] // 512
    table = storage.probe(storage.DEVICE, sectors, disk.get('pttype') == 'gpt')
    geometry_info = geometry(sectors, table)
    storage.kernel_check(table)
    if seq != Path('/sys/block/vda/diskseq').read_text().strip():
        raise ValueError('Virtual disk changed during inspection.')
    return seq, geometry_info, table


def fingerprint():
    st = SOURCE.stat()
    if 'ro' not in output('findmnt', '-no', 'OPTIONS', '-T', str(SOURCE)).split(','):
        raise ValueError('A read-only installation ISO is required.')
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns


def check():
    global identity
    try:
        if PC:
            preflight()
        ident = (None if PC else inspect(), fingerprint())
        sha = hashlib.sha256()
        with SOURCE.open('rb') as stream:
            while chunk := stream.read(8 * 1024**2):
                sha.update(chunk)
                with lock:
                    status['progress'] = stream.tell() / ident[1][2]
        if sha.hexdigest() != (APP/'system.sha256').read_text().split()[0]:
            raise ValueError('Damaged installation files. Check the ISO checksum.')
        if PC:
            for candidate in hardware.inventory():
                targets[secrets.token_hex(16)] = (candidate, ident[1])
            if fingerprint() != ident[1]:
                raise ValueError('Installation media changed.')
            update('select', **drive_list())
            return
        if ident != (inspect(), fingerprint()):
            raise ValueError('The VM storage changed. Restart the live session.')
        identity = ident
        update('ready', token=secrets.token_hex(16), disk=ident[0][1])
    except Exception as exc:
        traceback.print_exc()
        update('blocked', message=str(exc))


def drive_list():
    return dict(token=secrets.token_hex(16), drives=[
        dict(key=key, title=disk['title'], gib=round(disk['sectors']/2097152, 1))
        for key, ((_,disk,_),_) in targets.items()])


@contextmanager
def install_source():
    if not PC:
        yield None
        return
    # Mount the pristine image in the service's private namespace before
    # modifying the target. Never recurse into the running desktop overlay.
    root = Path(tempfile.mkdtemp(prefix='chroma-source.', dir='/run'))
    try:
        sp.run(['mount', '-t', 'erofs', '-o', 'loop,ro,nodev,nosuid,noexec',
                str(SOURCE), str(root)], check=True)
        try:
            live = os.uname()
            modules = root/'usr/lib/modules'/live.release
            names = ('vmlinuz', 'vmlinuz-dtbloader.efi') if live.machine == 'aarch64' else ('vmlinuz',)
            if not any((modules/name).is_file() and (modules/name).stat().st_size for name in names):
                raise ValueError('The installation image does not match the live kernel.')
            yield str(root)
        finally:
            sp.run(['umount', str(root)], check=True)
    finally:
        root.rmdir()


def check_encryption(source):
    root = Path(source or '/')
    if not all(path.is_file() for path in (
            Path('/usr/bin/cryptsetup'), root/'usr/lib/systemd/systemd-cryptsetup',
            root/'usr/lib/systemd/system-generators/systemd-cryptsetup-generator')):
        raise ValueError('Encryption tools missing. No disk changes were made.')
    sp.run(['modprobe', 'dm_crypt'], check=True)
    sp.run(['cryptsetup', '--version'], check=True)


def install(args, choice, account, passphrase):
    with open('/run/infinityos-chroma/install.log', 'w') as log:
        try:
            with install_source() as source:
                if passphrase is not None:
                    check_encryption(source)
                if identity != (inspect(), fingerprint()):
                    raise ValueError('Storage changed. Restart the live session.')
                update('Preparing disk')
                env = os.environ.copy()
                if source:
                    env['CHROMA_SOURCE'] = source
                nodes = storage.apply(identity[0], choice, inspect, env)
                env['CHROMA_TARGET'] = selected or storage.DEVICE
                env['CHROMA_ENCRYPTION'] = 'luks2' if passphrase is not None else 'off'
                username, avatar, password = account
                cmd = ['bash', str(APP/'deploy'), identity[0][0], *args, username, avatar, *nodes]
                with sp.Popen(cmd, env=env, stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.STDOUT, text=True,
                              errors='replace') as proc:
                    if passphrase is not None:
                        # The deploy script consumes this line before starting any children.
                        proc.stdin.write(passphrase + '\n')
                        proc.stdin.flush()
                        passphrase = None
                    for line in proc.stdout:
                        log.write(line)
                        log.flush()
                        if line.strip() == 'CHROMA:Creating account' and not proc.stdin.closed:
                            # Deliver the secret only when the target chpasswd is about to read it.
                            proc.stdin.write(f'{username}:{password}\n')
                            proc.stdin.close()
                        if line.startswith('CHROMA:'):
                            update(line[7:].strip())
                if proc.returncode:
                    raise RuntimeError('Could not finish installing. Check the installation log before retrying. The target may be partially written.')
            update('done')
        except Exception as exc:
            traceback.print_exc(file=log)
            update('failed', message=str(exc))


def request(data):
    global status, selected, identity
    with lock:
        if PC and data.get('op') in ('select','drives') and status['phase'] in ('select','ready'):
            if data.get('token') != status['token']:
                raise ValueError('Drive list expired')
            if data['op'] == 'drives':
                selected = None
                status = dict(phase='select', **drive_list())
            else:
                identity = targets[data['key']]
                disk = identity[0][1]
                selected = disk['device']
                status = dict(phase='ready', token=secrets.token_hex(16), disk=disk)
        if data.get('op') == 'install' and status['phase'] == 'ready':
            if data.get('token') != status['token']:
                raise ValueError('Review expired')
            choice = data['layout']
            plan(status['disk'], choice)
            if data.get('erase_confirmed', False) is not (choice['mode'] == 'erase'):
                raise ValueError('Whole-drive formatting requires explicit confirmation.')
            encrypted = data.get('encrypted')
            passphrase = data.get('passphrase')
            if (type(encrypted) is not bool or
                    (not valid_passphrase(passphrase) if encrypted else 'passphrase' in data)):
                raise ValueError('Invalid disk encryption request.')
            account = validate(data['account'])
            args = settings(data['lang'], data['key'], data['zone'], data['extra'])
            status = {'phase':'Rechecking disk'}
            threading.Thread(target=install, args=(args, choice, account, passphrase)).start()
        return dict(status)


def serve():
    uid = pwd.getpwnam('liveuser').pw_uid
    directory = Path(SOCKET).parent
    directory.mkdir(mode=0o755, exist_ok=True)
    Path(SOCKET).unlink(missing_ok=True)
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(SOCKET)
        os.chmod(SOCKET, 0o600)
        os.chown(SOCKET, uid, -1)
        server.listen(4)
        threading.Thread(target=check).start()
        while True:
            client, _ = server.accept()
            with client:
                try:
                    client.settimeout(2)
                    peer = client.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
                    if struct.unpack('3i', peer)[1] != uid:
                        continue
                    data = json.loads(client.makefile('rb').readline(8192))
                    reply = request(data)
                    del data
                    client.sendall(json.dumps(reply).encode())
                except (OSError, KeyError, TypeError, AttributeError, ValueError):
                    continue


if __name__ == '__main__':
    serve()
