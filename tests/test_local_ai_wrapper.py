"""Check the launch contract without downloading multi-gigabyte model weights."""

import importlib.machinery
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[1] / "packages/infinity-setup/root/usr/bin/infinity-local-ai"
LOADER = importlib.machinery.SourceFileLoader("infinity_local_ai", str(SOURCE))
SPEC = importlib.util.spec_from_loader(LOADER.name, LOADER)
wrapper = importlib.util.module_from_spec(SPEC)
LOADER.exec_module(wrapper)


class LocalAiWrapperTests(unittest.TestCase):
    def test_check_loads_the_selected_model_in_opencode(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            config = home / ".config/infinityos/local-ai-model"
            config.parent.mkdir(parents=True)
            config.write_text("infinity-qwen-9b\n")
            binary = home / ".local/bin/opencode"
            binary.parent.mkdir(parents=True)
            binary.touch()

            def run(command, **kwargs):
                if command[1] == "show":
                    return SimpleNamespace(returncode=0, stdout="")
                settings = json.loads(kwargs["env"]["OPENCODE_CONFIG_CONTENT"])
                self.assertEqual(settings["model"], "ollama/infinity-qwen-9b")
                model_options = settings["provider"]["ollama"]["models"]["infinity-qwen-9b"]["options"]
                self.assertEqual(model_options["reasoningEffort"], "none")
                self.assertEqual(settings["permission"]["edit"], "ask")
                self.assertEqual(settings["permission"]["external_directory"], "ask")
                return SimpleNamespace(returncode=0, stdout="ollama/infinity-qwen-9b\n")

            with patch.object(wrapper.Path, "home", return_value=home), \
                 patch.object(wrapper.shutil, "which", side_effect=lambda name: "/usr/bin/ollama" if name == "ollama" else None), \
                 patch.object(wrapper.subprocess, "run", side_effect=run), \
                 patch.object(wrapper.sys, "argv", ["infinity-local-ai", "--check"]):
                wrapper.main()

    def test_edit_tab_allows_disk_edits_but_asks_before_shell(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            config = home / ".config/infinityos/local-ai-model"
            config.parent.mkdir(parents=True)
            config.write_text("infinity-gemma-12b\n")
            binary = home / ".local/bin/opencode"
            binary.parent.mkdir(parents=True)
            binary.touch()
            with patch.object(wrapper.Path, "home", return_value=home), \
                 patch.object(wrapper.shutil, "which", side_effect=lambda name: "/usr/bin/ollama" if name == "ollama" else None), \
                 patch.object(wrapper.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout="")), \
                 patch.object(wrapper.os, "execve") as execute, \
                 patch.object(wrapper.sys, "argv", ["infinity-local-ai", "--edit"]):
                wrapper.main()
            settings = json.loads(execute.call_args.args[2]["OPENCODE_CONFIG_CONTENT"])
            self.assertEqual(settings["permission"]["edit"], "allow")
            self.assertEqual(settings["permission"]["external_directory"], "allow")
            self.assertEqual(settings["permission"]["bash"], "ask")
            self.assertEqual(execute.call_args.args[1][-1], "ollama/infinity-gemma-12b")

    def test_custom_model_uses_saved_limits_without_weakening_permissions(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            marker = home / ".config/infinityos/local-ai-model"
            marker.parent.mkdir(parents=True)
            marker.write_text("infinity-config-1000")
            binary = home / ".local/bin/opencode"
            binary.parent.mkdir(parents=True)
            binary.touch()
            with patch.object(wrapper.Path, "home", return_value=home), \
                 patch.object(wrapper.shutil, "which", return_value="/usr/bin/ollama"), \
                 patch.object(wrapper.Path, "exists", return_value=True), \
                 patch.object(wrapper.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout="num_ctx 4096\nnum_predict 1024\ntemperature 0.5\n")), \
                 patch.object(wrapper.os, "execve") as execute, \
                 patch.object(wrapper.sys, "argv", ["infinity-local-ai"]):
                wrapper.main()
            settings = json.loads(execute.call_args.args[2]["OPENCODE_CONFIG_CONTENT"])
            self.assertEqual(settings["provider"]["ollama"]["models"]["infinity-config-1000"]["limit"], {"context": 4096, "output": 1024})
            self.assertEqual(settings["permission"]["bash"], "ask")


    def test_explicit_tab_model_overrides_default_and_saved_rules_also_apply_in_edit(self):
        permissions = wrapper.launcher_permissions
        with tempfile.TemporaryDirectory() as directory, patch.object(Path, 'home', return_value=Path(directory)):
            rules = dict(edit='deny', bash='ask', external_directory='deny', webfetch='allow', websearch='deny')
            permissions.save(rules)
            self.assertEqual(permissions.path().stat().st_mode & 0o777, 0o600)
            marker = permissions.path().with_name('local-ai-manual')
            marker.write_text('default')
            for args, selected in ((['--model', 'chosen:q4'], 'chosen:q4'), (['--edit'], 'default')):
                with patch.object(wrapper.shutil, 'which', return_value='/usr/bin/true'), \
                     patch.object(wrapper.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout='')) as show, \
                     patch.object(wrapper.os, 'execve') as execute, \
                     patch.object(wrapper.sys, 'argv', ['infinity-local-ai', *args]):
                    wrapper.main()
                self.assertEqual(show.call_args.args[0][-1], selected)
                self.assertEqual(execute.call_args.args[1][-1], 'ollama/' + selected)
                config = json.loads(execute.call_args.args[2]['OPENCODE_CONFIG_CONTENT'])
                self.assertEqual(config['permission'], rules)
                self.assertFalse(config["autoupdate"])
                self.assertEqual(execute.call_args.args[2]["OPENCODE_DISABLE_AUTOUPDATE"], "1")
                self.assertEqual(config['model'], 'ollama/' + selected)
                self.assertEqual(marker.read_text(), 'default')

    def test_invalid_permissions_never_enable_edit_or_shell(self):
        permissions = wrapper.launcher_permissions
        with tempfile.TemporaryDirectory() as directory, patch.object(Path, 'home', return_value=Path(directory)):
            self.assertEqual(set(permissions.read().values()), {'ask'})
            with self.assertRaises(ValueError):
                permissions.save({'*': 'allow'})
            permissions.path().parent.mkdir(parents=True)
            for raw in ('{', '{"bash":"allow"}', '["allow"]'):
                permissions.path().write_text(raw)
                self.assertEqual(set(permissions.read(editing=True).values()), {'deny'})


    def test_pinned_llama_tab_uses_runtime_context_and_saved_permissions(self):
        from contextlib import nullcontext
        engines = wrapper.engines
        with tempfile.TemporaryDirectory() as directory, patch.object(Path, 'home', return_value=Path(directory)):
            engines.select('llamacpp')
            (engines.directory() / 'local-ai-model').write_text('selected')
            rules = dict.fromkeys(wrapper.launcher_permissions.TOOLS, 'deny')
            wrapper.launcher_permissions.save(rules)
            provider = dict(context=8192, apiKey='temporary', baseURL='http://127.0.0.1:12345/v1')
            with patch.object(wrapper.shutil, 'which', return_value='/usr/bin/true'), \
                 patch.object(engines, 'weights', return_value=Path('/models/blobs/demo')), \
                 patch.object(engines, 'settings', return_value=dict(engines.DEFAULTS, context=32768)), \
                 patch.object(wrapper.launcher_llama, 'session', return_value=nullcontext(provider)), \
                 patch.object(wrapper.subprocess, 'run', return_value=SimpleNamespace(returncode=0)) as run, \
                 patch.object(wrapper.sys, 'argv', ['infinity-local-ai']), self.assertRaises(SystemExit) as result:
                wrapper.main()
            self.assertEqual(result.exception.code, 0)
            self.assertEqual(run.call_args.args[0][-1], 'llamacpp/selected')
            config = json.loads(run.call_args.kwargs['env']['OPENCODE_CONFIG_CONTENT'])
            self.assertEqual(config["permission"], rules)
            self.assertFalse(config["autoupdate"])
            self.assertEqual(run.call_args.kwargs["env"]["OPENCODE_DISABLE_AUTOUPDATE"], "1")
            llama = config['provider']['llamacpp']
            self.assertEqual(llama['models']['selected']['limit']['context'], 8192)
            self.assertNotIn('context', llama['options'])
            self.assertEqual(llama['options']['apiKey'], 'temporary')


if __name__ == "__main__":
    unittest.main()
