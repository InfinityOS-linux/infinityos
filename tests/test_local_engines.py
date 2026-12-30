"""Engine switches, shared weights, and independent local model settings."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

for package in ('infinity-config', 'infinity-setup'):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'packages' / package / 'root/usr/share/infinityos'))

import config_ai_models as models
import launcher_engines as engines
import launcher_llama as llama


class EngineTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        home = Path(temporary.name)
        self.enterContext(patch.object(Path, 'home', return_value=home))
        self.blob = home / 'Model storage' / 'blobs' / ('sha256-' + 'a' * 64)
        self.blob.parent.mkdir(parents=True)
        self.blob.write_bytes(b'GGUF-weights')
        self.name = 'demo:q4'
        models.pin(False)
        models.config_ai.set_active(self.name, None, home)
        self.api = self.enterContext(patch.object(engines, 'ollama',
            return_value={'modelfile': f'# FROM demo\nFROM {self.blob}\n', 'capabilities': ['completion']}))
        self.runner = self.enterContext(patch.object(engines, 'runner', return_value='/bin/llama-server'))

    def test_switch_preserves_default_pin_and_ollama_tuning(self):
        self.assertEqual(engines.selected(), 'ollama')
        with patch.object(models, 'check') as check, patch.object(models.config_ai, 'select_local') as tune:
            models.switch_engine('llamacpp')
            check.assert_called_once_with(self.name, 'llamacpp')
            self.assertEqual(engines.selected(), 'llamacpp')
            models.tune_llama({'name': self.name}, dict(engines.DEFAULTS, context=4096, threads=2))
            models.switch_engine('ollama')
            self.assertEqual(engines.selected(), 'ollama')
            self.assertEqual(models.active_local_model(), self.name)
            self.assertFalse(models.pinned())
            tune.assert_not_called()
        self.assertEqual(engines.settings(self.blob)['threads'], 2)

    def test_failed_probe_or_selection_race_cannot_change_engine(self):
        with patch.object(models, 'check', side_effect=RuntimeError), self.assertRaises(RuntimeError):
            models.switch_engine('llamacpp')
        self.assertEqual(engines.selected(), 'ollama')
        with patch.object(models, 'check', side_effect=lambda *_: models.deactivate_local_model()), \
             self.assertRaises(RuntimeError):
            models.switch_engine('llamacpp')
        self.assertEqual(engines.selected(), 'ollama')

    def test_missing_runner_never_prevents_switch_back(self):
        self.runner.side_effect = engines.MissingRunner
        with self.assertRaises(engines.MissingRunner):
            models.switch_engine('llamacpp')
        engines.select('llamacpp')
        models.switch_engine('ollama')
        self.assertEqual(engines.selected(), 'ollama')

    def test_settings_follow_the_weights_across_storage_moves(self):
        original = engines.weights(self.name)
        values = dict(engines.DEFAULTS, gpu='cpu', threads=3, temperature=.4)
        engines.save_settings(original, values)
        moved = Path.home() / 'New drive' / 'blobs' / self.blob.name
        moved.parent.mkdir(parents=True)
        original.replace(moved)
        self.api.return_value = {'modelfile': f'FROM "{moved}"\n'}
        self.assertEqual(engines.weights(self.name), moved)
        self.assertEqual(engines.settings(moved), values)
        self.assertEqual(engines.settings(moved.with_name('sha256-' + 'b' * 64)), engines.DEFAULTS)

    def test_profile_validation_and_failure_keep_previous_settings(self):
        engines.select('llamacpp')
        engines.save_settings(self.blob, engines.DEFAULTS)
        for override in ({'threads': -1}, {'output': 9000}, {'temperature': float('nan')},
                         {'context': True}, {'gpu': 'invalid'}, {'extra': 1}):
            with self.assertRaises(ValueError):
                engines.save_settings(self.blob, dict(engines.DEFAULTS, **override))
        with patch.object(models, 'check', side_effect=RuntimeError), self.assertRaises(RuntimeError):
            models.tune_llama({'name': self.name}, dict(engines.DEFAULTS, gpu='all'))
        self.assertEqual(engines.settings(self.blob), engines.DEFAULTS)

    def test_rejects_missing_invalid_and_composite_weights(self):
        for suffix in ('\nADAPTER other', '\nFROM extra', '\nPROJECTOR image'):
            self.api.return_value = {'modelfile': f'FROM {self.blob}' + suffix}
            with self.assertRaises(engines.UnsupportedModel):
                engines.weights(self.name)
        self.api.return_value = {'modelfile': f'FROM {self.blob}'}
        self.blob.write_bytes(b'not GGUF')
        with self.assertRaises(engines.UnsupportedModel):
            engines.weights(self.name)
        self.blob.unlink()
        with self.assertRaises(engines.UnsupportedModel):
            engines.weights(self.name)

    def test_llama_launch_does_not_preload_ollama(self):
        engines.select('llamacpp')
        with patch.object(models, 'check') as check, patch.object(models, 'ollama') as api, \
             patch.object(models.subprocess, 'run') as command:
            models.launch({'name': 'other'})
            check.assert_called_once_with('other')
            api.assert_not_called()
            self.assertEqual(command.call_args.args[0][-4:], ['--model', 'other', '--engine', 'llamacpp'])
            self.assertEqual(models.active_local_model(), self.name)

    def test_llama_options_only_affect_the_selected_runner(self):
        auto = llama.command('llama-server', self.blob, self.name, engines.DEFAULTS)
        self.assertNotIn('--threads', auto)
        self.assertNotIn('--gpu-layers', auto)
        for mode, value in (('cpu', '0'), ('all', 'all')):
            options = dict(engines.DEFAULTS, gpu=mode, threads=2, context=4096)
            command = llama.command('llama-server', self.blob, self.name, options)
            for flag, expected in (('--threads', '2'), ('--ctx-size', '4096'),
                                   ('--gpu-layers', value), ('--model', str(self.blob))):
                self.assertEqual(command[command.index(flag)+1], expected)

    def test_profile_removed_only_with_last_copy_of_weights(self):
        engines.save_settings(self.blob, engines.DEFAULTS)
        models.deactivate_local_model()
        with patch.object(models.cleanup, 'protected', return_value=set()), \
             patch.object(models, 'ollama', return_value={'models': [{'name': self.name}]}) as api:
            models.remove(models.inventory()[0])
            self.assertTrue(engines.settings_path(self.blob).exists())
            def remove_blob(endpoint, *args, **kwargs):
                if endpoint == 'delete':
                    self.blob.unlink()
                return {'models': [{'name': self.name}]}
            api.side_effect = remove_blob
            models.remove(models.inventory()[0])
            self.assertFalse(engines.settings_path(self.blob).exists())
