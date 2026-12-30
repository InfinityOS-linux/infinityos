import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch, Mock

import account
import engine
from layout import geometry, suggested, whole_drive, GIB
import publish
from locale_data import LANGUAGES, settings


class VmBeta(unittest.TestCase):
    disk = dict(name='vda',type='disk',serial='CHROMA-BETA',size=48*1024**3,
                ro=False,rm=False,pttype=None,fstype=None,mountpoints=[None], **{'log-sec':512})

    def test_virtual_drive(self):
        self.assertEqual(engine.eligible([self.disk,dict(name='zram0',type='disk')]),self.disk)
        for devices in [[],[self.disk,self.disk],[dict(self.disk,name='sda')],
                        [dict(self.disk,rm=True)],[dict(self.disk,ro=True)],
                        [dict(self.disk,serial='real')],[dict(self.disk,size=2**32)],
                        [dict(self.disk,children=[{}])],[dict(self.disk,fstype='ntfs')],
                        [dict(self.disk,pttype='dos')],[dict(self.disk,mountpoints=['/'])]]:
            with self.subTest(devices=devices),self.assertRaises(ValueError):
                engine.eligible(devices)

    profile = dict(username='chromatest', password='example only', avatar='gamepad')

    @patch('account.available_faces', return_value=['gamepad'])
    def test_account(self, _):
        self.assertEqual(account.validate(self.profile), ('chromatest', 'gamepad', 'example only'))
        for invalid in [dict(username=s) for s in ('root','liveuser','-a','abc:foo','A','a'*32)] + [
                dict(password=p) for p in ('short',' '*8,'abc12345\nroot:bad',None)] + [
                dict(avatar='../etc/shadow'), dict(shell='/bin/sh')]:
            with self.subTest(fields=invalid.keys()), self.assertRaises(ValueError):
                account.validate(dict(self.profile, **invalid))

    @patch('account.available_faces', return_value=['gamepad'])
    @patch('engine.threading.Thread')
    def test_confirmation(self, thread, _):
        disk = geometry(48 * GIB)
        data = dict(op='install', account=self.profile, layout=suggested(disk), encrypted=False, token='review',lang='Polski',key='pl',zone='Europe/Warsaw',extra=False)
        with patch.object(engine,'status',dict(phase='ready',token='review',disk=disk)):
            with self.assertRaises(ValueError):
                engine.request(dict(data,token='old'))
            with self.assertRaises(ValueError):
                engine.request(dict(data,zone='../etc'))
            with self.assertRaises(ValueError):
                engine.request(dict(data, layout=dict(data['layout'],start=0)))
            for changed in [dict(account=None),dict(erase_confirmed=True),dict(layout=whole_drive(disk)),
                            dict(layout=whole_drive(disk), erase_confirmed=1)]:
                with self.assertRaises(ValueError):
                    engine.request(dict(data, **changed))
            thread.assert_not_called()
            engine.request(data)
            engine.request(data)
            thread.return_value.start.assert_called_once()

    @patch('account.available_faces', return_value=['gamepad'])
    @patch('engine.threading.Thread')
    def test_encryption_request(self, thread, _):
        disk = geometry(48 * GIB)
        data = dict(op='install', account=self.profile, layout=suggested(disk),
                    token='review', lang='Polski', key='pl', zone='Europe/Warsaw', extra=False)
        with patch.object(engine, 'status', dict(phase='ready', token='review', disk=disk)):
            secret = ' example $! key '
            for fields in [{}, dict(encrypted=1, passphrase=secret), dict(encrypted=True),
                           dict(encrypted=False, passphrase=secret)] + [
                    dict(encrypted=True, passphrase=key) for key in
                    (None, '', 'short', ' '*10, 'z'*129, 'example\nkey', '00\x00secret', 'hasło1234')]:
                with self.subTest(fields=fields), self.assertRaises(ValueError):
                    engine.request(dict(data, **fields))
            thread.assert_not_called()
            result = engine.request(dict(data, encrypted=True, passphrase=secret))
            self.assertEqual(result, {'phase':'Rechecking disk'})
            thread.return_value.start.assert_called_once()
            self.assertEqual(thread.call_args.kwargs['args'][-1], secret)
            self.assertNotIn(secret, str(engine.request(dict(op='status'))))

    def test_encryption_preflight(self):
        with tempfile.TemporaryDirectory() as empty, patch.object(engine.sp, 'run') as command:
            with self.assertRaisesRegex(ValueError, 'Encryption tools missing'):
                engine.check_encryption(empty)
            command.assert_not_called()

    def test_locales(self):
        for lang,(locale,key,zone,_) in LANGUAGES.items():
            self.assertEqual(settings(lang,key,zone,False),[locale,zone,key,'no'])
        self.assertEqual(settings('Polski','pl','Europe/Warsaw',True)[2:],['pl,us','yes'])
        self.assertEqual(settings('English (US)','us','America/New_York',True)[2:],['us','no'])

    def test_pc_package_is_separate(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            iso = path/publish.PC_NAME
            iso.write_bytes(b'pc-test')
            checksum = iso.with_suffix('.iso.sha256')
            checksum.write_text(hashlib.sha256(iso.read_bytes()).hexdigest()+'  '+iso.name)
            files = publish.prepare(iso,path/'www','https://cdn.example.org')
            self.assertEqual(len(files),5)
            self.assertTrue(all(k.startswith('beta/installer/pc/') for _,k in files))
            self.assertEqual(files[-1][1],'beta/installer/pc/latest.json')
            manifest = json.loads(files[-1][0].read_text())
            self.assertEqual(manifest['channel'],'pc-beta')
            self.assertNotIn('launcher',manifest)
            self.assertEqual(manifest['filename'],iso.name)
            self.assertEqual(manifest['md5'],hashlib.md5(b'pc-test',usedforsecurity=False).hexdigest())
            self.assertEqual(files[2][0].read_text(),manifest['md5']+'  '+iso.name+'\n')
            self.assertTrue(files[-2][1].endswith('/manifest.json'))
            client=Mock()
            sdk=SimpleNamespace(client=Mock(return_value=client))
            modules={'boto3':sdk,'boto3.s3':Mock(),
                     'boto3.s3.transfer':SimpleNamespace(TransferConfig=Mock())}
            stored={}
            def put(path,bucket,key,**kw):
                stored[key]=(Path(path).read_bytes(),kw['ExtraArgs'].get('Metadata'))
            client.upload_file.side_effect=put
            client.head_object.side_effect=lambda Bucket,Key: dict(
                ContentLength=len(stored[Key][0]),Metadata=stored[Key][1])
            from io import BytesIO
            client.get_object.side_effect=lambda Bucket,Key: dict(Body=BytesIO(stored[Key][0]))
            with patch.dict('sys.modules',modules),patch.dict('os.environ',{
                    'R2_BUCKET':'test-bucket','R2_ACCOUNT_ID':'a'*32}):
                publish.upload(files)
                self.assertEqual(list(stored),[k for _,k in files])
                stored.clear()
                client.get_object.side_effect=lambda **kw: dict(Body=BytesIO(b'corrupt'))
                with self.assertRaises(RuntimeError):
                    publish.upload(files)
                self.assertNotIn(files[-1][1],stored)
                with self.assertRaises(ValueError):
                    publish.upload(files[::-1])
            iso.write_bytes(b'broken')
            with self.assertRaises(ValueError):
                publish.prepare(iso,path/'www','https://cdn.example.org')

    def test_beta_only(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)
            iso=path/publish.NAME
            iso.write_bytes(b'vm-test')
            checksum=iso.with_suffix('.iso.sha256')
            checksum.write_text(hashlib.sha256(iso.read_bytes()).hexdigest()+'  '+iso.name)
            dest=path/'www/download/beta'
            files=publish.prepare(iso,dest,'https://cdn.example.org')
            self.assertTrue(all(k.startswith('beta/installer/') for _,k in files))
            self.assertEqual(files[-1][1],'beta/installer/latest.json')
            manifest=json.loads((dest/'latest.json').read_text())
            self.assertIn(manifest['url'],(dest/'index.html').read_text())
            self.assertIn(manifest['controller'],(dest/'index.html').read_text())
            self.assertTrue(any(path.name == 'run-vm-controller' for path, _ in files))
            self.assertNotIn('{{',(dest/'index.html').read_text())
            self.assertFalse((path/'latest.json').exists())
            client = Mock()
            uploaded = {}
            def upload(path, bucket, key, **kwargs):
                self.assertEqual(bucket, 'test-bucket')
                uploaded[key] = Path(path).stat().st_size
            client.upload_file.side_effect = upload
            client.head_object.side_effect = lambda Bucket,Key: {'ContentLength': uploaded[Key]}
            sdk = SimpleNamespace(client=Mock(return_value=client))
            modules = {'boto3':sdk,'boto3.s3':Mock(),
                       'boto3.s3.transfer':SimpleNamespace(TransferConfig=Mock())}
            with patch.dict('sys.modules', modules), patch.dict('os.environ', {
                    'R2_BUCKET':'test-bucket', 'R2_ACCOUNT_ID':'a'*32}):
                publish.upload(files)
                self.assertEqual(list(uploaded),[key for _,key in files])
                uploaded.clear()
                client.head_object.side_effect = lambda **kwargs: {'ContentLength': 0}
                with self.assertRaises(RuntimeError):
                    publish.upload(files)
                self.assertNotIn('beta/installer/latest.json',uploaded)
            iso.write_bytes(b'broken')
            with self.assertRaises(ValueError):
                publish.prepare(iso,dest,'https://cdn.example.org')


if __name__ == '__main__':
    unittest.main()
