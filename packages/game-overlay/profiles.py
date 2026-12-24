# SPDX-License-Identifier: GPL-3.0-or-later
"""Read lsfg-vk 2.1 profiles. Only edit single-game entries created here."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import tomllib

DEFAULTS = dict(model='lsfg-4.0', multiplier=2, flow_scale=1.0, performance_mode=False,
                color_space='srgb', transfer_function='srgb')
COLORS = {'srgb': ('srgb',), 'scrgb': ('linear',), 'hdr10': ('pq', 'hlg')}
WRAPPERS = {'gamescope', 'gamescopereaper', 'mangohud', 'gamemoderun', 'steam', 'steamwebhelper', 'proton', 'reaper', 'bash', 'sh',
            'env', 'wine', 'wine64', 'wineserver', 'python', 'python3', 'bwrap', 'Xwayland',
            'gnome-shell', 'explorer.exe', 'services.exe', 'winedevice.exe', 'start.exe'}


def executable(pid, proc=Path('/proc')):
    """Follow a nested compositor to the actual game. Never target a wrapper."""
    if pid <= 1:
        return None
    pending = [pid]
    native = set()
    for _ in range(256):
        if not pending:
            break
        current = pending.pop()
        base = proc / str(current)
        try:
            if base.stat().st_uid != os.getuid():
                continue
            name = (base / 'exe').readlink().name
            argv = (base / 'cmdline').read_bytes().decode(errors='replace').split('\0')
            # Require a matching live process for a native Gamescope command.
            if name in ('gamescope', 'gamescopereaper') and '--' in argv:
                for arg in argv[argv.index('--') + 1:]:
                    if not arg or arg.startswith('-'):
                        break
                    if '=' not in arg:
                        native.add(Path(arg).name)
            # Steam hands Proton a Windows path even on a Linux host.
            if 'waitforexitandrun' in argv and any(Path(s).name == 'proton' for s in argv):
                argv = argv[argv.index('waitforexitandrun') + 1:]
            elif 'wine' not in name:
                argv = []
            exe = next((s.replace('\\', '/').split('/')[-1] for s in argv if s.lower().endswith('.exe')), None)
            if exe and exe.lower() not in WRAPPERS and exe.isprintable():
                return exe
            if (current == pid or name in native) and name not in WRAPPERS and not name.startswith(('wine', 'python', 'steam-')):
                return name if name.isprintable() else None
            for thread in (base / 'task').iterdir():
                pending.extend(map(int, (thread / 'children').read_text().split()))
        except (OSError, ValueError):
            continue
    return None


def layer_manifest(file):
    try:
        layer = json.loads(file.read_text())['layer']
        library = layer['library_path']
        if not layer['name'].startswith('VK_LAYER_LSFGVK_frame_generation') or not library:
            return False
        # A bare soname is resolved by the dynamic loader in the game runtime.
        return '/' not in library or (file.parent / library).is_file()
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


def installed(doc, home):
    roots = [home / '.local/share/Steam', home / '.steam/steam', home / '.steam/root',
             home / '.steam/debian-installation', home / '.var/app/com.valvesoftware.Steam/.local/share/Steam',
             home / 'snap/steam/common/.local/share/Steam']
    for root in roots.copy():
        try:
            info = (root / 'steamapps/libraryfolders.vdf').read_text()
            roots.extend(Path(p) for p in re.findall(r'"path"\s+"(/[^"]+)"', info))
        except OSError:
            pass
    candidates = [p / 'steamapps/common/Lossless Scaling/lsfg-vk.dll' for p in roots]
    custom = doc['global'].get('dll')
    if custom:
        override = Path(custom).expanduser()
        if override.name == 'Lossless Scaling':
            override /= 'lsfg-vk.dll'
        elif override.name in ('Lossless.dll', 'LosslessScaling.dll'):
            override = override.with_name('lsfg-vk.dll')
        candidates = [override]
    dll = next((p for p in candidates if p.is_file() and p.stat().st_size), None)
    data = os.environ.get('XDG_DATA_DIRS') or '/usr/local/share:/usr/share'
    paths = [Path(os.environ.get('XDG_CONFIG_HOME') or home / '.config'),
             *(Path(p) for p in (os.environ.get('XDG_CONFIG_DIRS') or '/etc/xdg').split(':') if p),
             Path('/etc'), Path(os.environ.get('XDG_DATA_HOME') or home / '.local/share'),
             *(Path(p) for p in data.split(':') if p)]
    layer = any(layer_manifest(file) for p in paths for file in
                (p / 'vulkan/implicit_layer.d').glob('*.json'))
    return dll, layer


def profile_for(doc, game):
    name = f'InfinityOS · {game}'
    entry = None
    for p in doc.get('profile', []):
        active = p.get('active_in', [])
        active = [active] if isinstance(active, str) else active
        if p.get('name') == name and active in ([], [game]) and not entry:
            entry = p
        elif p.get('name') == name or any(game.endswith(a) or a.endswith('/' + game) for a in active):
            raise ValueError('Another profile matches this game. Edit it in lsfg-vk.')
    return entry


def validate(values):
    if (set(values) != set(DEFAULTS) or values['model'] not in ('lsfg-4.0', 'lsfg-3.1')
            or type(values['multiplier']) is not int or values['multiplier'] not in (2, 3, 4)
            or type(values['flow_scale']) not in (float, int) or not .25 <= values['flow_scale'] <= 1
            or type(values['performance_mode']) is not bool
            or values['transfer_function'] not in COLORS.get(values['color_space'], ())):
        raise ValueError('Unsupported frame generation settings.')
    values['flow_scale'] = float(values['flow_scale'])
    if values['model'] != 'lsfg-3.1':
        values['performance_mode'] = False


EMPTY_CONFIG = 'version = 2\n\n[global]\nallow_fp16 = true\n'


def config_text(path, fallback=EMPTY_CONFIG):
    if not path.is_absolute() or path.is_symlink():
        raise ValueError('Open the custom profile in lsfg-vk.')
    return path.read_text() if path.exists() else fallback


def save(path, text, game, values, enabled, dll):
    import tomlkit
    validate(values)
    config = tomlkit.parse(text)
    profile = profile_for(config, game)
    if profile is None:
        if 'profile' not in config:
            config['profile'] = tomlkit.aot()
        profile = tomlkit.table()
        profile['name'] = f'InfinityOS · {game}'
        config['profile'].append(profile)
    if 'dll' not in config['global']:
        config['global']['dll'] = str(dll)
    profile['active_in'] = [game] if enabled else []
    profile.update(values)
    serialized = tomlkit.dumps(config)
    result = profile_for(tomllib.loads(serialized), game)
    if not result or bool(result.get('active_in')) != enabled:
        raise ValueError('Profile could not be verified.')
    write_config(path, text, serialized)


def write_config(path, text, serialized, fallback=EMPTY_CONFIG):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as file:
        tmp = Path(file.name)
        try:
            file.write(serialized)
            file.flush()
            if config_text(path, fallback) != text:
                raise ValueError('Configuration changed. Reopen GameHub.')
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def inspect(pid, update=None):
    home = Path.home()
    base = Path(os.environ.get('XDG_CONFIG_HOME') or home / '.config')
    path = Path(os.environ.get('LSFGVK_CONFIG') or base / 'lsfg-vk/conf.toml')
    text = config_text(path)
    doc = tomllib.loads(text)
    if doc.get('version') != 2 or not isinstance(doc.get('global'), dict):
        raise ValueError('Check the configuration version in lsfg-vk.')
    dll, layer = installed(doc, home)
    game = executable(pid)
    info = dict(game=game, steam=bool(dll), layer=layer)
    if not dll:
        if update:
            raise ValueError('Game or LSFG installation changed.')
        return info
    # Keep defaults separate from active lsfg-vk profiles. Never associate
    # them with a launcher, or enable frame generation globally.
    defaults_path = base / 'infinityos/gamehub/lsfg.json'
    entry = profile_for(doc, game) if game else None
    defaults_text = config_text(defaults_path, '{}') if entry is None else '{}'
    signature = hashlib.sha256((text + '\0' + defaults_text).encode()).hexdigest()
    info['revision'] = signature
    if update:
        if update['game'] != game or update['revision'] != signature or type(update['enabled']) is not bool:
            raise ValueError('Game or profile changed. Reopen GameHub.')
        if game:
            save(path, text, game, update['settings'], update['enabled'], dll)
        else:
            if update['enabled']:
                raise ValueError('Select a game to enable frame generation.')
            validate(update['settings'])
            write_config(defaults_path, defaults_text, json.dumps(update['settings']), '{}')
        return inspect(pid)
    enabled = bool(entry and entry.get('active_in'))
    if entry is None:
        entry = json.loads(defaults_text)
    settings = {k: entry.get(k, v) for k, v in DEFAULTS.items()}
    validate(settings)
    return dict(info, enabled=enabled, settings=settings)


if __name__ == '__main__':
    try:
        print(json.dumps(inspect(int(sys.argv[1]), json.loads(sys.argv[2]) if len(sys.argv) > 2 else None)))
    except (OSError, ImportError, KeyError, TypeError, AttributeError, tomllib.TOMLDecodeError):
        print(json.dumps({'error': 'Unable to read or save lsfg-vk settings.'}))
    except ValueError as exc:
        print(json.dumps({'error': str(exc)[:120]}))
