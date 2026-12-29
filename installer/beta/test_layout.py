"""Pure geometry tests plus real util-linux operations on temporary sparse files only."""
from copy import deepcopy
import os
from pathlib import Path
import shutil
import subprocess as sp
import tempfile
import unittest
from unittest.mock import patch

import engine
from layout import GIB, MIB, geometry, plan, suggested, whole_drive
import storage


def sample():
    return dict(label='gpt', unit='sectors', device='/dev/vda', firstlba=MIB,
                lastlba=128 * GIB - 34, sectorsize=512, partitions=[
                    dict(node='/dev/vda7', uuid='A', start=MIB, size=18*GIB-MIB),
                    dict(node='/dev/vda2', uuid='B', start=63*GIB, size=4*GIB)])


class Layout(unittest.TestCase):
    def setUp(self):
        self.disk = geometry(128 * GIB, sample())
        self.choice = suggested(self.disk)

    def test_auto(self):
        self.assertEqual(self.disk['gaps'], [[18*GIB,45*GIB], [67*GIB,61*GIB-MIB]])
        self.assertEqual(self.choice['start'], 67*GIB)
        self.assertEqual(len(plan(self.disk, self.choice)), 3)
        empty = geometry(40 * GIB)
        self.assertEqual(plan(empty, suggested(empty))[-1]['size'], 37*GIB - 2*MIB)

    def test_custom(self):
        custom = dict(mode='custom', start=18*GIB, size=44*GIB, home=4*GIB)
        parts = plan(self.disk, custom)
        self.assertEqual([p['size'] // GIB for p in parts], [1,2,37,4])
        self.assertEqual(parts[-1]['start'] + parts[-1]['size'], 62*GIB)
        self.assertEqual([p['role'] for p in parts], ['EFI','Boot','System','Home'])

    def test_do_not_combine_holes(self):
        table = sample()
        table['partitions'][0]['size'] = 35*GIB
        table['partitions'][1]['size'] = 51*GIB
        with self.assertRaises(ValueError):
            suggested(geometry(128*GIB, table))

    def test_reject_bad_table(self):
        for field, value in [('label','dos'),('unit','bytes'),('sectorsize',4096),('lastlba',1234)]:
            with self.assertRaises(ValueError):
                geometry(128*GIB, dict(sample(), **{field:value}))
        for invalid in [dict(start=5*GIB),dict(size=90*GIB),dict(uuid='A'),dict(node='/dev/vda7'),dict(node='5'),dict(node='/dev/vda03')]:
            table = sample()
            table['partitions'][1].update(invalid)
            with self.assertRaises(ValueError):
                geometry(128*GIB, table)

    def test_no_client_geometry_override(self):
        for bad in [dict(mode='erase'),dict(device='/dev/vda1'),dict(size=True),dict(home=-1),
                    dict(start=0),dict(start=18*GIB,size=45*GIB),dict(size=40*GIB),dict(home=6*GIB)]:
            with self.assertRaises(ValueError):
                plan(self.disk,dict(self.choice,**bad))
        custom = dict(self.choice,mode='custom')
        for bad in [dict(size=61*GIB),dict(size=39*GIB),dict(home=22*GIB),dict(home=2*GIB),
                    dict(size=44*GIB+1),dict(home=-4*GIB),dict(start=63*GIB),dict(start=67*GIB-1)]:
            with self.assertRaises(ValueError):
                plan(self.disk,dict(custom,**bad))

    def test_occupied(self):
        disk = dict(name='vda',type='disk',serial='CHROMA-BETA',size=128*1024**3,
                    ro=False,rm=False,pttype='gpt', **{'log-sec':512})
        for busy in [dict(mountpoints=['/data']),dict(children=[dict(type='crypt')]),
                     dict(mountpoints=['[SWAP]']),dict(ro=True)]:
            with self.assertRaises(ValueError):
                engine.eligible([dict(disk, children=[dict(type='part', **busy)])])

    def test_changed_disk_aborts_before_write(self):
        with tempfile.NamedTemporaryFile() as temp, patch.object(storage,'DEVICE',temp.name), \
                patch.object(storage,'write_table') as write:
            with self.assertRaises(ValueError):
                storage.apply(('1',self.disk,None),self.choice,lambda:('2',self.disk,None))
            write.assert_not_called()


@unittest.skipUnless(shutil.which('sfdisk') and shutil.which('wipefs'), 'requires util-linux')
class SparseDisk(unittest.TestCase):
    def test_gpt_header_checksums_and_short_reads(self):
        with tempfile.TemporaryDirectory() as folder:
            disk = str(Path(folder)/'disk')
            with open(disk, 'xb') as f:
                f.truncate(48*1024**3)
            sp.run(['sfdisk','--quiet',disk], input='label: gpt\ntype=L\n', text=True, check=True)
            with patch.object(storage, 'signatures', return_value=['PMBR','gpt','gpt']), \
                    patch.object(storage, 'read') as utility, open(disk, 'r+b', buffering=0) as f:
                for offset in [512+16, (48*GIB-1)*512+16, 512+88, 510]:
                    f.seek(offset)
                    original = f.read(1)
                    f.seek(offset)
                    f.write(bytes([original[0] ^ 1]))
                    with self.assertRaises(ValueError):
                        storage.probe(disk,48*GIB,True)
                    f.seek(offset)
                    f.write(original)
                f.truncate(256)
                with self.assertRaises(ValueError):
                    storage.probe(disk,48*GIB,True)
                utility.assert_not_called()

    def test_erase_full_disk(self):
        with tempfile.TemporaryDirectory() as folder:
            disk = str(Path(folder)/'disk')
            with open(disk,'xb') as f:
                f.truncate(48*1024**3)
            sp.run(['sfdisk','--quiet',disk],input='label: gpt\ntype=L\n', text=True,check=True)
            before = storage.probe(disk,48*GIB,True)
            d = geometry(48*GIB,before)
            self.assertFalse(d['gaps'])
            with self.assertRaises(ValueError):
                suggested(d)
            choice = whole_drive(d)
            with self.assertRaises(ValueError):
                plan(d, dict(choice, size=choice['size'] - MIB))
            parts = storage.write_table(disk,before,d,choice)
            after = storage.probe(disk,48*GIB,True)
            self.assertNotEqual(before['id'], after['id'])
            self.assertEqual(storage.resolve(None,after,parts), [disk+str(i) for i in (1,2,3)])
            self.assertFalse(geometry(48*GIB,after)['gaps'])

    def test_preserve_and_verify(self):
        with tempfile.TemporaryDirectory() as folder:
            disk = str(Path(folder)/'disk')
            with open(disk,'xb') as f:
                f.truncate(128*1024**3)
            sp.run(['sfdisk','--quiet',disk],input='label: gpt\nsize=256MiB,type=L\n'
                   'start=104857600,size=256MiB,type=L\n', text=True,check=True)
            before = storage.probe(disk,128*GIB,True)
            with open(disk,'r+b') as f:
                for p in before['partitions']:
                    f.seek(p['start']*512)
                    f.write(b'keep me')
            d = geometry(128*GIB,before)
            choice = dict(mode='custom',start=d['gaps'][0][0],size=45*GIB,home=5*GIB)
            additions = storage.write_table(disk,before,d,choice)
            after = storage.probe(disk,128*GIB,True)
            self.assertEqual(storage.resolve(before,after,additions),[disk+str(i) for i in (3,4,5,6)])
            for index in (0,-1):
                changed = deepcopy(after)
                changed['partitions'][index]['start'] += MIB
                with self.assertRaises(ValueError):
                    storage.resolve(before,changed,additions)
            with open(disk,'r+b') as f:
                for p in before['partitions']:
                    f.seek(p['start']*512)
                    self.assertEqual(f.read(7), b'keep me')
                f.seek(-512, os.SEEK_END)
                f.write(b'bad GPT!')
            with self.assertRaises(ValueError):
                storage.probe(disk,128*GIB,True)
