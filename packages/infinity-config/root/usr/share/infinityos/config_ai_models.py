"""Inventory and terminal selection for local Ollama models."""
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import time

import config_ai
import launcher_engines as engines
import config_ai_cleanup as cleanup
from launcher_backend import (LOCAL_MODELS, active_local_model, deactivate_local_model,
                              ensure_local_runtime, ollama, valid_model)

STORAGE = '/usr/libexec/infinity-ai-storage'


def directory():
    return Path.home() / '.config/infinityos'


def pinned():
    return not (directory() / 'local-ai-manual').is_file()


@cleanup.serialized
def pin(enabled):
    # Keep one selection, atomically rename it when switching launch modes.
    if enabled == pinned():
        return
    directory().mkdir(parents=True, exist_ok=True)
    automatic = directory() / 'local-ai-model'
    manual = directory() / 'local-ai-manual'
    if enabled:
        if active_local_model():
            manual.replace(automatic)
        else:
            manual.unlink()
    elif automatic.is_file():
        automatic.replace(manual)
    else:
        manual.touch()


@cleanup.serialized
def deactivate():
    deactivate_local_model()


@cleanup.serialized
def move_storage(path):
    subprocess.run(['pkexec', STORAGE, path], check=True, capture_output=True)


def storage():
    try:
        path = subprocess.run([STORAGE, '--show'], check=True, capture_output=True,
                              text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return '', None
    try:
        return path, shutil.disk_usage(path).free
    except OSError:
        return path, None


def runtime():
    try:
        ollama('tags', timeout=2)
    except (OSError, ValueError, RuntimeError):
        ensure_local_runtime(Path.home())
    else:
        if shutil.which('opencode') or (Path.home() / '.local/bin/opencode').is_file():
            return
        ensure_local_runtime(Path.home(), start_service=False)
    for attempt in range(20):
        try:
            ollama('tags', timeout=2)
            return
        except OSError:
            if attempt == 19:
                raise
            time.sleep(.25)


def key(name):
    name = name.removesuffix(':latest')
    for alias, spec in LOCAL_MODELS.items():
        if name.casefold() == spec.remote.casefold():
            return alias
    return name


def label(name):
    names = {'infinity-qwen-9b': 'Qwen3.5 9B · Q5', 'infinity-gemma-12b': 'Gemma 4 12B · Q4',
             'infinity-qwen-35b': 'Qwen3.5 35B A3B · Q5'}
    return names.get(name, name)


def records():
    try:
        data = json.loads((directory() / 'local-models.json').read_text())
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict):
        raise ValueError('Invalid model index')
    return {name: info for name, info in data.items()
            if valid_model(name) and isinstance(info, dict) and valid_model(info.get('source'))
            and isinstance(info.get('title'), str)
            and (info.get('digest') is None or re.fullmatch('[a-f0-9]{64}', str(info['digest'])))}


def remember(name, source, title, digest=None):
    data = records()
    data[name] = dict(source=source, title=title, digest=digest)
    write_index(data)


def forget(names):
    data = records()
    if any(n in data for n in names):
        write_index({n: info for n, info in data.items() if n not in names})


def write_index(data):
    directory().mkdir(exist_ok=True, parents=True)
    path = directory() / 'local-models.json'
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(data))
    temp.replace(path)


def inventory():
    active = (active_local_model() or '').removesuffix(':latest')
    try:
        index = records()
    except ValueError:
        # Keep the live inventory accessible without overwriting a damaged index.
        index = {}
    groups = {}
    raw = ollama('tags', timeout=3)['models']
    entries = {m['name'].removesuffix(':latest'): m for m in raw
               if valid_model(m.get('name')) and not m.get('remote_model') and not m.get('remote_host')}
    for name, entry in entries.items():
        info = index.get(name, {})
        source = info.get('source') or key(cleanup.source_for(name, entries))
        group = groups.setdefault(source, dict(source=source, names=[], versions={}, title=label(source),
                                                size=entry.get('size', 0), active=False))
        group['names'].append(name)
        group['versions'][name] = entry.get('digest')
        if name == active:
            group['active'] = True
        if info.get('title'):
            group['title'] = info['title']
        if info.get('digest'):
            group['digest'] = info['digest']
    # Preserve the active variant. Otherwise use the most recent saved tuning.
    for source, group in groups.items():
        names = group['names']
        presets = [n for n in names if cleanup.generated(n)]
        saved = max(presets, key=lambda n: entries[n].get('modified_at', ''), default=None)
        if not saved:
            saved = next((name for name in reversed(index) if name in names), None)
        if re.fullmatch(r'infinity-(?:import-[a-f0-9]+|config-[0-9]+(?:-[a-f0-9]+)?)', group['title']):
            details = entries.get(source, entries[names[0]]).get('details') or {}
            original = Path(details.get('parent_model') or '').name
            if original.lower().endswith('.gguf') and not original.startswith('.infinityos-'):
                group['title'] = Path(original).stem
            else:
                group['title'] = ' · '.join(str(v) for v in (details.get('family', 'GGUF'),
                    details.get('parameter_size'), details.get('quantization_level')) if v)
        group['name'] = active if group['active'] else saved or (source if source in names else names[0])
    return list(groups.values())


def downloaded(item, items):
    for model in items:
        if model.get('digest') == item.digest:
            return True
        spec = LOCAL_MODELS.get(model['source'])
        if spec:
            repo, quant = spec.remote[6:].split(':')
            if repo.casefold() == item.repo.casefold() and item.name.casefold().endswith(
                    '-' + quant.casefold() + '.gguf'):
                return True
    return False


def check(name, engine=None, options=None):
    if not valid_model(name):
        raise ValueError('Invalid model')
    engine = engine or engines.selected()
    env = dict(os.environ, INFINITYOS_CHECK_MODEL=name)
    env.pop('INFINITYOS_CHECK_OPTIONS', None)
    if engine == 'llamacpp':
        engines.runner()
        engines.weights(name)
        if options is not None:
            env['INFINITYOS_CHECK_OPTIONS'] = json.dumps(engines.validate(options))
    subprocess.run(['/usr/bin/infinity-local-ai', '--check', '--engine', engine],
                   check=True, capture_output=True, timeout=235 if engine == 'llamacpp' else 45, env=env)


@cleanup.serialized
def switch_engine(engine):
    if engine not in engines.ENGINES:
        raise ValueError('Unknown engine')
    if engine == 'llamacpp':
        engines.runner()
    active = active_local_model()
    if active and engine == 'llamacpp':
        check(active, engine)
    # Always allow returning to Ollama, even when the previous model is gone.
    if active != active_local_model():
        raise RuntimeError('Model selection changed')
    engines.select(engine)


@cleanup.serialized
def tune_llama(model, options):
    name = model['name']
    if engines.selected() != 'llamacpp' or (active_local_model() or '').removesuffix(':latest') != name:
        raise RuntimeError('Model selection changed')
    blob = engines.weights(name)
    check(name, 'llamacpp', options)
    if blob != engines.weights(name):
        raise RuntimeError('Model selection changed')
    engines.save_settings(blob, options)


@cleanup.serialized
def update_runtime():
    ensure_local_runtime(Path.home(), upgrade=True)
    engines.runner()


@cleanup.serialized
def activate(model):
    previous = active_local_model()
    runtime()
    check(model['name'])
    config_ai.set_active(model['name'], previous, Path.home())


@cleanup.serialized
def launch(model):
    name = model['name']
    engine = engines.selected()
    check(name)
    if engine == 'ollama':
        # An empty prompt loads weights without generating text or starting a chat.
        ollama('generate', {'model': name, 'stream': False, 'keep_alive': '5m'}, timeout=180)
    subprocess.run(['infinity-terminal', '-e', 'infinity-local-ai', '--model', name, '--engine', engine],
                   check=True, timeout=20)


def tune(model, context, output, temperature):
    _tune(model, context, output, temperature)
    cleanup.try_cleanup()


@cleanup.serialized
def _tune(model, context, output, temperature):
    if engines.selected() != 'ollama' or (active_local_model() or '').removesuffix(':latest') != model['name']:
        raise RuntimeError('Model selection changed')
    if config_ai.model_parameters(model['name']) == dict(context=context, output=output, temperature=temperature):
        return

    created = []
    def ready(alias):
        check(alias)
        remember(alias, model['source'], model['title'], model.get('digest'))
        created.append(alias)
    try:
        config_ai.select_local(model['name'], context, output, temperature, ready=ready)
    except Exception:
        if created and active_local_model() != created[0]:
            forget(created)
        raise


@cleanup.serialized
def remove(model):
    # Fail before touching Ollama if the index cannot be updated.
    records()
    # Never use cached names as the authority for a destructive action.
    current = next((entry for entry in inventory() if entry['source'] == model['source']), None)
    if not current or current['active'] or current['versions'] != model.get('versions'):
        raise RuntimeError('Model selection changed')
    running = cleanup.protected()
    if running.intersection(current['names']):
        raise RuntimeError('Model in use')
    profile = None
    if (engines.directory() / 'llamacpp').is_dir():
        try:
            profile = engines.weights(current['name'])
        except (OSError, ValueError, RuntimeError):
            pass
    for name in current['names']:
        if (active_local_model() or '').removesuffix(':latest') in current['names']:
            raise RuntimeError('Model selection changed')
        ollama('delete', {'model': name}, method='DELETE', timeout=60)
        forget([name])
    # Other model tags can still share this GGUF and its tuning.
    if profile and profile.parent.is_dir() and not profile.exists():
        engines.settings_path(profile).unlink(missing_ok=True)


@cleanup.serialized
def add(path, item=None):
    records()  # A damaged index must not leave an untracked import.
    if item:
        digest = item.digest
    else:
        with Path(path).open('rb') as stream:
            if stream.read(4) != b'GGUF':
                raise ValueError('Choose a GGUF model file')
            stream.seek(0)
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    runtime()
    # Re-importing a saved GGUF must not create another randomly named model.
    if not any(model.get('digest') == digest for model in inventory()):
        name = config_ai.import_model(path)
        title = Path(item.name if item else path).stem
        try:
            remember(name, name, title, digest)
        except Exception:
            # An import is given a new random alias, never a user's prior tag.
            if name not in cleanup.protected():
                ollama('delete', {'model': name}, method='DELETE', timeout=5)
            raise
    if item:
        item.imported()
