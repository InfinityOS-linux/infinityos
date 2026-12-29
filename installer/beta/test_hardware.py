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
