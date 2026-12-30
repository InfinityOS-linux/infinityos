"""One Ollama catalog, with independent llama.cpp settings per GGUF."""
import json
import os
from pathlib import Path
import re
import shutil
import tempfile

from launcher_backend import ollama, ollama_binary, valid_model

ENGINES = {'ollama': 'Ollama', 'llamacpp': 'llama.cpp'}
DEFAULTS = dict(context=8192, output=2048, temperature=.8, threads=0, gpu='auto')
GPU_MODES = ('auto', 'cpu', 'all')


class MissingRunner(RuntimeError):
    pass


class UnsupportedModel(RuntimeError):
    pass


def directory():
    return Path.home() / '.config/infinityos'


def selected():
    try:
        value = (directory() / 'local-engine').read_text().strip()
    except FileNotFoundError:
        return 'ollama'
    return value if value in ENGINES else 'ollama'


def _save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        pending = Path(tmp) / path.name
        pending.write_text(value)
        pending.replace(path)


def select(engine):
    if engine not in ENGINES:
        raise ValueError('Unknown engine')
    _save(directory() / 'local-engine', engine + '\n')


def runner():
    # Recent upstream Ollama installs include a CPU-capable llama-server.
    binary = shutil.which('llama-server')
    if binary:
        return str(Path(binary).resolve())
    ollama_path = ollama_binary()
    if ollama_path:
        prefix = Path(ollama_path).resolve().parents[1]
        for lib in ('lib', 'lib64'):
            candidate = prefix / lib / 'ollama/llama-server'
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return str(candidate)
    raise MissingRunner('Install llama-server or update the Ollama runtime.')


def weights(model):
    """Resolve the current library on every launch, including after migration."""
    if not valid_model(model):
        raise ValueError('Invalid model')
    info = ollama('show', {'model': model}, timeout=10)
    definition = info.get('modelfile', '')
    sources = re.findall(r'(?m)^FROM (.+)$', definition)
    if (len(sources) != 1 or info.get('remote_model') or info.get('remote_host')
            or re.search(r'(?m)^(ADAPTER|PROJECTOR) ', definition)
            or 'vision' in info.get('capabilities', [])
            or (info.get('capabilities') and 'completion' not in info['capabilities'])):
        raise UnsupportedModel('Choose a single-file text GGUF.')
    path = Path(sources[0].strip('"'))
    if (not path.is_absolute() or path.parent.name != 'blobs'
            or not re.fullmatch('sha256-[a-f0-9]{64}', path.name)
            or path.is_symlink() or not path.is_file()):
        raise UnsupportedModel('Shared GGUF unavailable.')
    try:
        with path.open('rb') as stream:
            if stream.read(4) != b'GGUF':
                raise UnsupportedModel('Expected a GGUF.')
    except OSError as exc:
        raise UnsupportedModel('Shared GGUF unavailable.') from exc
    return path


def validate(options):
    if (not isinstance(options, dict) or set(options) != set(DEFAULTS)
            or any(type(options[k]) is not int for k in ('context', 'output', 'threads'))
            or type(options['temperature']) not in (float, int)
            or not 512 <= options['context'] <= 262144
            or not 1 <= options['output'] <= options['context']
            or not 0 <= options['temperature'] <= 2
            or not 0 <= options['threads'] <= 1024
            or options['gpu'] not in GPU_MODES):
        raise ValueError('Invalid llama.cpp settings')
    return options


def settings_path(blob):
    return directory() / 'llamacpp' / (blob.name + '.json')


def settings(blob):
    try:
        return validate(json.loads(settings_path(blob).read_text()))
    except (FileNotFoundError, ValueError):
        return DEFAULTS.copy()


def save_settings(blob, options):
    _save(settings_path(blob), json.dumps(validate(options)))
