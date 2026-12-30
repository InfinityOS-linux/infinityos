"""Offline Download Center and terminal handoff checks."""
import hashlib
import io
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

for package in ('infinity-config', 'infinity-setup'):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'packages' / package / 'root/usr/share/infinityos'))

import config_ai_download as hub
import config_ai_models as models
import launcher_backend as backend


class Response(io.BytesIO):
    def __init__(self, data, status=200, content_range=None):
        super().__init__(data)
        self.status = status
        self.headers = {'Content-Range': content_range}

    def geturl(self):
        return 'https://huggingface.co/example'


class LocalModels(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        home = patch.object(Path, 'home', return_value=Path(directory.name))
        home.start()
        self.addCleanup(home.stop)
        self.data = b'GGUF' + bytes(600000)
        self.file = hub.File('org/name', 'a' * 40, 'test-Q4_K_M.gguf', len(self.data),
                             hashlib.sha256(self.data).hexdigest())
        self.stop = threading.Event()

    def test_partial_download_resumes_by_digest_and_can_be_discarded(self):
        with patch.object(hub, 'urlopen', return_value=Response(self.data)):
            with self.assertRaises(hub.Paused):
                hub.download(self.file, self.stop, lambda *_: self.stop.set())
        self.assertEqual(list(hub.paused()), [self.file])
        offset = self.file.offset
        self.assertTrue(0 < offset < self.file.size)
        self.stop.clear()
        reply = Response(self.data[offset:], 206, f'bytes {offset}-{len(self.data)-1}/{len(self.data)}')
        with patch.object(hub, 'urlopen', return_value=reply) as get:
            hub.download(self.file, self.stop, lambda *_: None)
        self.assertEqual(get.call_args.args[0].get_header('Range'), f'bytes={offset}-')
        self.assertEqual(self.file.path.read_bytes(), self.data)
        self.file.discard()
        self.assertFalse(self.file.path.exists())
        self.assertFalse(list(hub.paused()))

    def test_bad_checksum_is_never_imported(self):
        with patch.object(hub, 'urlopen', return_value=Response(b'GGUF' + b'a' * 600000)):
            with self.assertRaises(ValueError):
                hub.download(self.file, self.stop, lambda *_: None)
        self.assertFalse(self.file.path.exists())

    def partial(self, contents):
        self.stop.set()
        with self.assertRaises(hub.Paused):
            hub.download(self.file, self.stop, lambda *_: None)
        self.stop.clear()
        self.file.path.write_bytes(contents)

    def test_invalid_range_never_appends(self):
        self.partial(b'GGUF')
        with patch.object(hub, 'urlopen', return_value=Response(self.data, 206, 'bytes 0-600003/600004')):
            with self.assertRaises(ValueError):
                hub.download(self.file, self.stop, lambda *_: None)
        self.assertEqual(self.file.path.read_bytes(), b'GGUF')

    def test_search_and_file_filters(self):
        with patch.object(hub, '_json', return_value=[{'id': 'owner/public'}, {'id': 'bad/../path'},
                                                       {'id': 'org/gated', 'gated': True}]):
            self.assertEqual(hub.search('qwen'), ['owner/public'])
        entries = [dict(rfilename=name, size=600004, lfs={'sha256': self.file.digest}) for name in
                   ('adapter.gguf', '../unsafe.gguf', 'mmproj.gguf', 'model-00001-of-00002.gguf',
                    'readme.md', 'test-Q4_K_M.gguf')]
        with patch.object(hub, '_json', return_value={'sha': self.file.revision, 'siblings': entries}):
            self.assertEqual(hub.files('org/name'), [self.file])

    def test_recommendation_leaves_room_for_runtime(self):
        from dataclasses import replace
        small = replace(self.file, size=4 * 1024**3)
        large = replace(self.file, size=8 * 1024**3)
        self.assertEqual(hub.recommended([small, large], (16, 6)), small)
        self.assertEqual(hub.recommended([small, large], (16, 0)), large)
        self.assertIsNone(hub.recommended([large], (8, 0)))

    def test_legacy_aliases_deduplicate_and_keep_active_choice(self):
        from dataclasses import replace
        alias = 'infinity-qwen-9b'
        remote = backend.LOCAL_MODELS[alias].remote
        models.directory().mkdir(parents=True)
        (models.directory() / 'local-ai-model').write_text(alias)
        tags = {'models': [{'name': remote}, {'name': alias + ':latest'}, {'name': 'external:q4'}]}
        with patch.object(models, 'ollama', return_value=tags):
            items = models.inventory()
            self.assertEqual(len(items), 2)
            self.assertTrue(items[0]['active'])
            with self.assertRaises(RuntimeError):
                models.remove(items[0])
        self.assertTrue(models.downloaded(replace(self.file, repo=remote[6:].split(':')[0],
                                                 name='Qwen3.5-9B-UD-Q5_K_XL.gguf'), items))
        self.assertEqual(backend.active_local_model(), alias)

    def test_failed_switch_preserves_selection_and_pin_is_independent(self):
        models.directory().mkdir(parents=True)
        (models.directory() / 'local-ai-model').write_text('first')
        with patch.object(models, 'runtime'), patch.object(models, 'check', side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                models.activate({'name': 'second'})
        models.pin(False)
        self.assertFalse(models.pinned())
        self.assertEqual(backend.active_local_model(), 'first')
        models.pin(True)
        self.assertTrue(models.pinned())

    def test_running_model_cannot_be_removed(self):
        with patch.object(models, 'ollama', return_value={'models': [{'name': 'busy:latest'}]}) as api, patch.object(models.cleanup, 'ollama', api):
            with self.assertRaises(RuntimeError):
                models.remove(models.inventory()[0])
        self.assertNotIn('delete', [call.args[0] for call in api.call_args_list])

    def test_empty_ollama_delete_response(self):
        with patch.object(backend.urllib.request, 'build_opener') as opener:
            opener.return_value.open.return_value = Response(b'')
            self.assertEqual(backend.ollama('delete', {'model': 'old'}, method='DELETE'), {})
            self.assertEqual(opener.return_value.open.call_args.args[0].get_method(), 'DELETE')

    def test_import_never_activates_and_keeps_file_on_error(self):
        self.partial(self.data)
        with patch.object(models, 'runtime'), patch.object(models, 'inventory', return_value=[]), \
             patch.object(models.config_ai, 'import_model') as add:
            add.side_effect = RuntimeError()
            with self.assertRaises(RuntimeError):
                models.add(self.file.path, self.file)
            self.assertTrue(self.file.path.exists())
            add.side_effect = None
            add.return_value = 'imported'
            models.add(self.file.path, self.file)
            self.assertFalse(self.file.path.exists())
            self.assertIsNone(backend.active_local_model())
        self.assertEqual(models.records()['imported']['digest'], self.file.digest)

    def test_tuned_model_and_base_share_one_row_after_switching(self):
        models.remember('tuned', 'example', 'Example')
        tags = {'models': [{'name': 'example:latest'}, {'name': 'tuned:latest'}]}
        with patch.object(models, 'ollama', return_value=tags):
            items = models.inventory()
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['name'], 'tuned')
        self.assertEqual(items[0]['title'], 'Example')
        self.assertFalse(items[0]['active'])

    def test_invalid_activation_does_not_replace_active_alias(self):
        models.directory().mkdir(parents=True)
        (models.directory() / 'local-ai-model').write_text('first')
        with patch.object(models, 'runtime'), patch.object(models.subprocess, 'run') as command:
            with self.assertRaises(ValueError):
                models.activate({'name': '../bad'})
        command.assert_not_called()
        self.assertEqual(backend.active_local_model(), 'first')

    def test_folder_switch_resumes_original_and_keeps_custom_download(self):
        from dataclasses import replace
        first, second = (Path.home() / s for s in ('Models on disk', 'Other'))
        first.mkdir()
        second.mkdir()
        hub.set_folder(first)
        item = replace(self.file, destination=hub.folder())
        with patch.object(hub, 'urlopen', return_value=Response(self.data)):
            with self.assertRaises(hub.Paused):
                hub.download(item, self.stop, lambda *_: self.stop.set())
        hub.set_folder(second)
        old, = hub.paused()
        self.assertEqual(old.path.parent, first)
        self.assertEqual(hub.folder(), str(second))
        self.stop.clear()
        with patch.object(hub, 'urlopen', return_value=Response(self.data)):
            hub.download(old, self.stop, lambda *_: None)
        old.imported()
        self.assertFalse(list(hub.paused()))
        saved, = first.glob('*.gguf')
        self.assertEqual(saved.read_bytes(), self.data)
        self.assertFalse(list(second.iterdir()))
        fresh = replace(self.file, destination=hub.folder())
        with patch.object(hub, 'urlopen', return_value=Response(self.data)):
            hub.download(fresh, self.stop, lambda *_: None)
        self.assertEqual(fresh.path.parent, second)
        fresh.discard()
        hub.set_folder('')
        self.assertEqual(hub.folder(), '')
        self.assertTrue(saved.exists())

    def test_unplugged_drive_is_not_recreated(self):
        from dataclasses import replace
        drive = Path.home() / 'drive'
        drive.mkdir()
        hub.set_folder(drive)
        item = replace(self.file, destination=hub.folder())
        drive.rmdir()
        with self.assertRaises(FileNotFoundError):
            item.prepare()
        self.assertFalse(drive.exists())

    def test_manual_launch_keeps_pin_preference_after_deactivation(self):
        models.pin(False)
        models.config_ai.set_active('demo', None, Path.home())
        self.assertFalse((models.directory() / 'local-ai-model').exists())
        self.assertEqual(backend.active_local_model(), 'demo')
        backend.deactivate_local_model()
        self.assertFalse(models.pinned())
        self.assertIsNone(backend.active_local_model())
        models.pin(True)
        self.assertTrue(models.pinned())
        self.assertIsNone(backend.active_local_model())

    def test_cleanup_verifies_weight_and_protects_active_and_open_sessions(self):
        import os
        from config_ai_cleanup import cleanup
        prefix = f'infinity-config-{os.getuid()}-'
        current, stale, open_tab, loaded, unrelated = [prefix + c * 32 for c in 'abcde']
        other_user = f'infinity-config-{os.getuid()+1}-' + 'f' * 32
        models.directory().mkdir(parents=True)
        (models.directory() / 'local-ai-model').write_text(current)
        tags = [{'name': 'infinity-qwen-9b'}, {'name': 'infinity-import-123456abcdef'}]
        for name in (stale, current, open_tab, loaded, unrelated, other_user):
            parent = stale if name == current else 'infinity-qwen-9b'
            tags.append({'name': name + ':latest', 'details': {'parent_model': parent + ':latest'}})
        deleted = []

        def api(path, args=None, **kwargs):
            if path == 'tags':
                return {'models': tags}
            if path == 'ps':
                return {'models': [{'name': loaded + ':latest'}]}
            if path == 'show':
                digest = ('2' if args['model'] == unrelated else '1') * 64
                return {'modelfile': 'FROM /ollama/blobs/sha256-' + digest + '\nPARAMETER num_ctx 512'}
            self.assertEqual((path, kwargs['method']), ('delete', 'DELETE'))
            deleted.append(args['model'])

        with patch.object(models, 'ollama', side_effect=api), \
             patch.object(models.cleanup, 'ollama', side_effect=api), \
             patch.object(models.cleanup, 'terminal_models', return_value={open_tab}):
            self.assertEqual(cleanup(), [stale])
        self.assertEqual(deleted, [stale])
        self.assertEqual(backend.active_local_model(), current)
        self.assertEqual(models.records()[current]['source'], 'infinity-qwen-9b')

    def test_import_of_known_gguf_does_not_create_new_alias(self):
        path = Path.home() / 'another name.gguf'
        path.write_bytes(self.data)
        with patch.object(models, 'runtime'), patch.object(models, 'inventory',
             return_value=[{'digest': self.file.digest}]), patch.object(models.config_ai, 'import_model') as add:
            models.add(path)
        add.assert_not_called()
        self.assertEqual(path.read_bytes(), self.data)

    def test_failed_validation_removes_only_the_new_preset(self):
        models.directory().mkdir(parents=True)
        (models.directory() / 'local-ai-model').write_text('working')
        with patch.object(models.config_ai, 'ollama', return_value={}) as api:
            with self.assertRaises(RuntimeError):
                models.config_ai.select_local('working', 4096, 1024, .5,
                    ready=lambda _: self.fail_check())
            self.assertEqual(api.call_args.args[0], 'delete')
            self.assertEqual(api.call_args.args[1]['model'], api.call_args_list[1].args[1]['model'])
            self.assertEqual(backend.active_local_model(), 'working')

    @staticmethod
    def fail_check():
        raise RuntimeError('Model check failed')

    def test_interrupted_full_response_preserves_the_original_partial(self):
        self.partial(self.data[:2048])
        with patch.object(hub, 'urlopen', return_value=Response(self.data[:512])):
            with self.assertRaises(ValueError):
                hub.download(self.file, self.stop, lambda *_: None)
        self.assertEqual(self.file.path.read_bytes(), self.data[:2048])
        self.assertEqual(list(hub.paused()), [self.file])

    def test_replaced_mount_point_cannot_receive_or_discard_old_download(self):
        from dataclasses import replace
        drive = Path.home() / 'USB'
        drive.mkdir()
        hub.set_folder(drive)
        self.file = replace(self.file, destination=hub.folder())
        self.partial(b'GGUF')
        drive.rename(Path.home() / 'unplugged')
        drive.mkdir()
        self.file.path.write_bytes(b'other file')
        paused, = hub.paused()
        with self.assertRaises(FileNotFoundError):
            paused.discard()
        with self.assertRaises(FileNotFoundError):
            paused.prepare()
        self.assertEqual(self.file.path.read_bytes(), b'other file')
        self.assertTrue(paused.manifest.exists())
        self.assertEqual((Path.home() / 'unplugged' / paused.path.name).read_bytes(), b'GGUF')

    def test_same_name_new_weights_cannot_be_removed_from_stale_view(self):
        tags = {'models': [{'name': 'demo:latest', 'digest': 'original'}]}
        with patch.object(models, 'ollama', return_value=tags) as api, \
             patch.object(models.cleanup, 'protected', return_value=set()):
            chosen, = models.inventory()
            tags['models'][0]['digest'] = 'replacement'
            with self.assertRaises(RuntimeError):
                models.remove(chosen)
            self.assertNotIn('delete', [call.args[0] for call in api.call_args_list])

    def test_launch_preloads_clicked_model_without_changing_manual_default(self):
        models.pin(False)
        models.config_ai.set_active('default', None, Path.home())
        with patch.object(models, 'check') as check, patch.object(models, 'ollama') as api, \
             patch.object(models.subprocess, 'run') as command:
            models.launch({'name': 'other:q4'})
            check.assert_called_once_with('other:q4')
            api.assert_called_once_with('generate', {'model': 'other:q4', 'stream': False,
                                                      'keep_alive': '5m'}, timeout=180)
            self.assertEqual(command.call_args.args[0],
                             ['infinity-terminal', '-e', 'infinity-local-ai', '--model', 'other:q4', '--engine', 'ollama'])
            self.assertEqual(backend.active_local_model(), 'default')
            self.assertFalse(models.pinned())

    def test_failed_preload_cannot_open_an_unrelated_session(self):
        with patch.object(models, 'check'), patch.object(models, 'ollama', side_effect=RuntimeError), \
             patch.object(models.subprocess, 'run') as command:
            with self.assertRaises(RuntimeError):
                models.launch({'name': 'demo'})
            command.assert_not_called()

    def test_updater_skips_cleanup_during_preset_validation(self):
        models.pin(False)
        models.config_ai.set_active('original', None, Path.home())
        with patch.object(models.config_ai, 'model_parameters', return_value={}), \
             patch.object(models.config_ai, 'ollama', return_value={}), \
             patch.object(models, 'inventory', return_value=[]) as inventory:
            def check(_):
                self.assertEqual(models.cleanup.try_cleanup(), [])
                inventory.assert_not_called()
            with patch.object(models, 'check', side_effect=check):
                models.tune({'name': 'original', 'source': 'original', 'title': 'Model'}, 2048, 1024, .5)
            inventory.assert_called_once()
            self.assertNotEqual(backend.active_local_model(), 'original')

    def test_multiline_instructions_are_not_preset_parameters(self):
        prefix = 'FROM /blobs/sha256-' + 'a' * 64 + '\nSYSTEM """run\n'
        with patch.object(models.cleanup, 'ollama', side_effect=[
                {'modelfile': prefix + 'PARAMETER num_ctx 512\nend"""'},
                {'modelfile': prefix + 'end"""'}]):
            self.assertNotEqual(models.cleanup.fingerprint('a'), models.cleanup.fingerprint('b'))

    def test_corrupt_index_does_not_hide_ollama_inventory(self):
        models.directory().mkdir(parents=True)
        for invalid in ['{', '{"demo":null}', '{"demo":{"source":[]}}']:
            (models.directory() / 'local-models.json').write_text(invalid)
            with patch.object(models, 'ollama', return_value={'models': [{'name': 'demo'}]}):
                self.assertEqual(models.inventory()[0]['title'], 'demo')

    def test_failed_index_write_rolls_back_only_the_new_import_and_keeps_gguf(self):
        self.partial(self.data)
        with patch.object(models, 'runtime'), patch.object(models, 'inventory', return_value=[]), \
             patch.object(models.config_ai, 'import_model', return_value='new-import'), \
             patch.object(models, 'write_index', side_effect=OSError('out of space')), \
             patch.object(models.cleanup, 'protected', return_value={'previous'}), \
             patch.object(models, 'ollama') as api:
            with self.assertRaises(OSError):
                models.add(self.file.path, self.file)
            api.assert_called_once_with('delete', {'model': 'new-import'}, method='DELETE', timeout=5)
        self.assertEqual(self.file.path.read_bytes(), self.data)
        self.assertEqual(list(hub.paused()), [self.file])
