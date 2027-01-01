"""PC inventory and authorization tests. All fixtures are synthetic."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import engine
import hardware
from layout import GIB, geometry
from test_layout import sample


class Hardware(unittest.TestCase):
    drive = dict(type='disk',name='sda',tran='sata',serial='PC1234',wwn=None,hotplug=False,
                 ro=False,rm=False,pttype='gpt',size=48*1024**3,fstype=None,**{'log-sec':512})
    path = '/sys/devices/pci0000:00/controller/ata1/block/sda'

    def test_internal(self):
        hardware.eligible(self.drive,'sdb',self.path)
        hardware.eligible(dict(self.drive,name='nvme0n1',tran='nvme'),'sdb',
                          '/sys/devices/pci0000:00/nvme/nvme0/nvme0n1')
        table = sample()
        table.update(device='/dev/nvme0n1')
        for part in table['partitions']:
            part['node']=part['node'].replace('vda','nvme0n1p')
        self.assertEqual(geometry(128*GIB,table),geometry(128*GIB,sample()))
        table['partitions'][0]['node']='/dev/nvme0n17'
        with self.assertRaises(ValueError):
            geometry(128*GIB,table)

    def test_excluded(self):
        for live,path in [('sda',self.path),('sdb',self.path+'/usb1/1-2'),('sdb','/sys/devices/virtual/block')]:
            with self.assertRaises(ValueError):
                hardware.eligible(self.drive,live,path)
        for override in [dict(hotplug=True),dict(ro=True),dict(rm=True),dict(tran='usb'),
                         dict(pttype='dos'),dict(name='vda'),dict(serial=None),dict(size=512),
                         dict(fstype='iso9660'),{'log-sec':4096},dict(mountpoints=['/']),
                         dict(children=[dict(type='part',fstype='linux_raid_member')]),
                         dict(children=[dict(type='part',mountpoints=['[SWAP]'])]),
                         dict(children=[dict(type='part',children=[dict(type='crypt')])])]:
            with self.subTest(override=override),self.assertRaises(ValueError):
                hardware.eligible(dict(self.drive,**override),'sdb',self.path)

    def test_arm_platform_and_virtual_controllers(self):
        bus = '/sys/devices/platform/4010000000.pcie/pci0000:00/0000:00:02.0'
        nvme = dict(self.drive, name='nvme0n1', tran='nvme')
        virtio = dict(self.drive, name='vdb', tran=None, model=None)
        devices = [(nvme, bus + '/nvme/nvme0/nvme0n1'),
                   (virtio, bus + '/virtio1/block/vdb')]
        with patch('hardware.platform.machine', return_value='aarch64'):
            for disk, path in devices:
                hardware.eligible(disk, 'vda', path)
                for changed in [dict(serial=None), dict(rm=True), dict(hotplug=True),
                                dict(ro=True), dict(mountpoints=['/']), {'log-sec':4096}]:
                    with self.subTest(disk=disk, changed=changed), self.assertRaises(ValueError):
                        hardware.eligible(dict(disk, **changed), 'vda', path)
                with self.assertRaises(ValueError):
                    hardware.eligible(disk, disk['name'], path)
                with self.assertRaises(ValueError):
                    hardware.eligible(disk, 'vda', path.replace('/pci', '/usb1/pci'))
            with self.assertRaises(ValueError):
                hardware.eligible(virtio, 'vda', bus + '/block/vdb')
        with patch('hardware.platform.machine', return_value='x86_64'):
            for disk, path in devices:
                with self.assertRaises(ValueError):
                    hardware.eligible(disk, 'vda', path)

    def test_arm_requires_unsigned_media_and_secure_boot_off(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            flag, payload = directory/'SecureBoot', directory/'secure'
            def check(arch='aarch64'):
                engine.check_firmware(flag, payload, directory/'lockdown', pc=True, arch=arch)
            for value in (None, b'attr', b'attr\x01', b'attr\x02', b'attr\x00\x00'):
                if value:
                    flag.write_bytes(value)
                with self.subTest(value=value), self.assertRaises(ValueError):
                    check()
            flag.write_bytes(b'attr\x00')
            check()
            for arch in ('x86_64', 'unknown'):
                with self.assertRaises(ValueError):
                    check(arch)
            payload.mkdir()
            with self.assertRaises(ValueError):
                check()

    def test_arm_virtual_firmware_without_secure_boot_support(self):
        with tempfile.TemporaryDirectory() as tmp, patch('engine.output', return_value='qemu') as virt:
            root = Path(tmp)
            flag, lockdown = root/'SecureBoot', root/'lockdown'
            def check():
                engine.check_firmware(flag, root/'secure', lockdown, pc=True, arch='aarch64')
            for mode in ('', 'none [integrity] confidentiality', 'none integrity [confidentiality]'):
                lockdown.write_text(mode)
                with self.assertRaises(ValueError):
                    check()
            lockdown.write_text('[none] integrity confidentiality')
            check()
            virt.assert_called_once_with('systemd-detect-virt', '--vm')
            virt.return_value = 'other'
            with self.assertRaises(ValueError):
                check()
            virt.return_value = 'kvm'
            for state in (b'attr', b'attr\x01', b'attr\x02'):
                flag.write_bytes(state)
                with self.assertRaises(ValueError):
                    check()

    def test_token_scoped_to_drive(self):
        disk = dict(geometry(48*GIB),device='/dev/sda',title='SATA')
        targets = {'first':(('1',disk,None),()),'second':(('2',dict(disk,device='/dev/sdc'),None),())}
        with patch.multiple(engine,create=True,PC=True,selected=None,identity=None,
                            status=dict(phase='select',token='list'),targets=targets):
            with self.assertRaises(KeyError):
                engine.request(dict(op='select',token='list',key='/dev/sdb'))
            ready=engine.request(dict(op='select',token='list',key='first',device='/dev/sdb'))
            self.assertEqual(engine.selected,'/dev/sda')
            choices=engine.request(dict(op='drives',token=ready['token']))
            engine.request(dict(op='select',token=choices['token'],key='second'))
            self.assertEqual(engine.selected,'/dev/sdc')
            with self.assertRaises(ValueError):
                engine.request(dict(op='install',token=ready['token']))

    def test_pc_firmware(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            flag = directory/'SecureBoot'
            lockdown = directory/'lockdown'
            with patch('engine.sp.run') as check:
                for value in (None, b'attr', b'attr\x02',b'attr\x01'):
                    if value:
                        flag.write_bytes(value)
                    with self.assertRaises(ValueError):
                        engine.check_firmware(flag,directory,lockdown,pc=True)
                check.assert_not_called()
                flag.write_bytes(b'attr\x00')
                engine.check_firmware(flag,directory,lockdown,pc=True)
                flag.write_bytes(b'attr\x01')
                lockdown.write_text('none [integrity] confidentiality')
                engine.check_firmware(flag,directory,lockdown,pc=True)
                self.assertEqual(check.call_count,2)
