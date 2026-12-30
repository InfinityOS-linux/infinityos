"""Per-user OpenCode tool defaults for InfinityTerminal's local sessions."""
import json
from pathlib import Path
import tempfile

TOOLS = ('edit', 'bash', 'external_directory', 'webfetch', 'websearch')
ACTIONS = ('ask', 'allow', 'deny')


def path():
    return Path.home() / '.config/infinityos/opencode-permissions.json'


def valid(rules):
    return (isinstance(rules, dict) and set(rules) == set(TOOLS)
            and all(value in ACTIONS for value in rules.values()))


def read(editing=False):
    try:
        rules = json.loads(path().read_text())
    except FileNotFoundError:
        rules = dict.fromkeys(TOOLS, 'ask')
        # Preserve the explicit EDIT shortcut until the user sets rules.
        if editing:
            rules.update(edit='allow', external_directory='allow')
        return rules
    except (OSError, ValueError):
        rules = None
    # A damaged profile must never grant access.
    return rules if valid(rules) else dict.fromkeys(TOOLS, 'deny')


def save(rules):
    if not valid(rules):
        raise ValueError('Invalid OpenCode permissions')
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        temporary = Path(folder) / target.name
        temporary.touch(mode=0o600)
        temporary.write_text(json.dumps(rules))
        temporary.replace(target)
