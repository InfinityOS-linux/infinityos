"""Reconcile per-user InfinityConfig presets with the local Ollama inventory."""
import fcntl
from functools import wraps
import os
from pathlib import Path
import re

from launcher_backend import active_local_model, ollama, valid_model


def serialized(operation):
    """Keep the updater from pruning a preset between creation and selection."""
    @wraps(operation)
    def locked(*args, **kwargs):
        folder = Path.home() / '.config/infinityos'
        folder.mkdir(parents=True, exist_ok=True)
        fd = os.open(folder / 'local-models.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return operation(*args, **kwargs)
        finally:
            os.close(fd)
    return locked


def generated(name):
    return bool(re.fullmatch(rf'infinity-config-{os.getuid()}-[a-f0-9]{{32}}', name))


def terminal_models():
    """An idle OpenCode session may be absent from Ollama's loaded-model list."""
    names = set()
    for path in Path('/proc').glob('[0-9]*/cmdline'):
        try:
            if path.parent.stat().st_uid != os.getuid():
                continue
            if not (path.parent / 'comm').read_text(errors='replace').startswith('opencode'):
                continue
            args = path.read_bytes().split(b'\0')
        except (FileNotFoundError, ProcessLookupError):
            continue
        for arg in args:
            value = os.fsdecode(arg).removeprefix('--model=')
            if value.startswith(('ollama/', 'llamacpp/')):
                names.add(value.split('/', 1)[1].removesuffix(':latest'))
    return names


def protected():
    loaded = {m['name'].removesuffix(':latest') for m in ollama('ps', timeout=3)['models']}
    loaded.add((active_local_model() or '').removesuffix(':latest'))
    return loaded | terminal_models()


def source_for(name, entries):
    """Trace old presets back to their base without guessing from model sizes."""
    seen = set()
    while generated(name) and name not in seen:
        seen.add(name)
        parent = (entries.get(name, {}).get('details') or {}).get('parent_model')
        if not valid_model(parent):
            break
        parent = parent.removesuffix(':latest')
        if parent not in entries:
            break
        name = parent
    return name


def fingerprint(name):
    # Compare complete Ollama definitions apart from our three settings.
    # Require a content-addressed FROM, including on older server versions.
    definition = ollama('show', {'model': name}, timeout=4).get('modelfile', '')
    match = re.search(r'(?m)^FROM [^\n]*sha256[-:][0-9a-f]{64}$', definition)
    if not match:
        return None
    # Do not strip blank lines or parameter-like text from multiline prompts.
    result = []
    quoted = False
    for line in definition[match.start():].splitlines():
        if quoted or not re.match(r'^PARAMETER (num_ctx|num_predict|temperature) ', line):
            result.append(line)
        if line.count('"""') % 2:
            quoted = not quoted
    return None if quoted else tuple(result)


@serialized
def cleanup():
    """Remove only redundant auto-generated presets owned by this user."""
    from config_ai_models import inventory, forget, remember
    groups = inventory()
    obsolete = []
    for group in groups:
        presets = [n for n in group['names'] if generated(n)]
        keep = group['name']
        if not presets or presets == [keep]:
            continue
        reference = fingerprint(keep)
        if not reference:
            continue
        # An open tab may still use an older variant. Persist its base too
        # before removing an intermediate parent from a legacy chain.
        for alias in presets:
            remember(alias, group['source'], group['title'], group.get('digest'))
        for name in presets:
            if name != keep and fingerprint(name) == reference:
                obsolete.append((name, keep, reference))
    removed = []
    for name, keep, reference in obsolete:
        if name in protected() or fingerprint(keep) != reference or fingerprint(name) != reference:
            continue
        ollama('delete', {'model': name}, method='DELETE', timeout=5)
        removed.append(name)
        forget([name])
    return removed


def try_cleanup():
    # Missing, offline or older Ollama services must never block OS updates.
    try:
        return cleanup()
    except Exception:
        return []
