# SPDX-License-Identifier: GPL-3.0-or-later
"""GameHub Voice. One user-session worker per open Voice page. No audio capture."""
import json
import os
from pathlib import Path
import select
import socket
import stat
import struct
import subprocess
import sys
import time

APPS = {'dev.vencord.vesktop': 'Vesktop', 'com.discordapp.discord': 'Discord'}
BINARIES = {'vesktop': 'Vesktop', 'vesktop.bin': 'Vesktop', 'discord': 'Discord'}
ACTIONS = {'toggleMute', 'toggleDeafen', 'disconnectFromVoiceChannel'}
FAILURES = (OSError, ValueError, subprocess.SubprocessError)


def client(props):
    # Electron's display name is not an identity. Prefer the sandbox's app ID.
    portal = props.get('pipewire.access.portal.app_id', '').lower()
    if portal:
        return APPS.get(portal)
    return (APPS.get(props.get('application.id', '').lower()) or
            BINARIES.get(props.get('application.process.binary', '').lower()))


def focused(pid, window_pid):
    """Match the focused process or a child, e.g. a game under Gamescope."""
    for _ in range(32):
        if pid <= 1:
            break
        if pid == window_pid:
            return True
        try:
            status = Path(f'/proc/{pid}/status').read_text()
            pid = int(status.split('\nPPid:', 1)[1].split()[0])
        except (OSError, IndexError, ValueError):
            break
    return False


def streams(data, window_pid, details=False):
    monitors = {s['index']: s.get('monitor_source') for s in data.get('sinks', [])} if details else {}
    outputs = {}
    for sink in data.get('sinks', []):
        props = sink.get('properties', {})
        # Offer local hardware and local null sinks. A discoverable network
        # receiver must never be the next destination for private chat.
        if (props.get('device.api') not in ('alsa', 'bluez5') and
                props.get('factory.name') != 'support.null-audio-sink'):
            continue
        serial = props.get('object.serial')
        index = sink.get('index')
        title = sink.get('description') or sink.get('name')
        if type(index) is int and str(serial).isdecimal() and title:
            outputs[index] = dict(id=f'{index}/{serial}', title=title[:128])
    clients = {str(c['index']): c['properties'] for c in data['clients']}
    inputs = {s['index'] for s in data['sources'] if not s['name'].endswith('.monitor')
              and s['properties'].get('media.class') == 'Audio/Source'
              and s['properties'].get('device.class') != 'monitor'}
    groups = {}
    for mic, key in [(False, 'sink_inputs'), (True, 'source_outputs')]:
        for stream in data[key]:
            props = {**clients.get(str(stream.get('client')), {}), **stream['properties']}
            app = client(props)
            pid = props.get('application.process.id', '')
            if mic:
                if not app or stream['source'] not in inputs or props.get('stream.capture.sink') == 'true':
                    continue
            elif not app:
                # A sandbox PID can coincide with an unrelated host process.
                if (props.get('pipewire.access.portal.app_id') or props.get('pipewire.access') == 'flatpak'
                        or not str(pid).isdigit() or not focused(int(pid), window_pid)):
                    continue
                app = 'Game'
            slot = app + ('Mic' if mic else '')
            items = groups.setdefault(slot, [])
            serial = stream['properties'].get('object.serial')
            if not serial or not isinstance(stream.get('mute'), bool):
                items.append(None)
                continue
            index = stream['index']
            # Never expose an arbitrary pactl index as a command argument to the UI.
            token = f"{index}/{serial}/{pid}/{stream.get('client')}/{stream.get('source', '')}"
            level = max((v['value'] for v in stream.get('volume', {}).values()), default=None)
            items.append(dict(index=index, token=token, mute=stream['mute'],
                              volume=None if level is None else round(level * 100 / 65536)))
            if not mic and app in ('Discord', 'Vesktop') and stream.get('sink') in outputs:
                items[-1]['output'] = outputs[stream['sink']]['id']
                items[-1]['outputs'] = list(outputs.values())
            if details and not mic:
                items[-1]['levels'] = [v['value'] for v in stream.get('volume', {}).values()]
                items[-1]['monitor'] = monitors.get(stream.get('sink'))
    # Offer individual playback streams, never guess which capture is the mic.
    result = {}
    for slot, items in groups.items():
        if len(items) == 1:
            result[slot] = items[0]
        elif slot.endswith('Mic') or None in items:
            result[slot] = {'ambiguous': True}
            if details:
                # A session may need to re-block its original input or restore
                # volume after another stream appeared. Never expose this to UI.
                result[slot]['choices'] = [item for item in items if item]
        else:
            result[slot] = {'choices': items}
    return result


def target_stream(state, command):
    group = state.get(command['slot']) or {}
    for item in group.get('choices', [group]):
        if item.get('token') and item['token'] == command['token']:
            return item
    raise ValueError('Stream changed')


def pactl(*args):
    return subprocess.check_output(['/usr/bin/pactl', *args], timeout=1.5, stderr=subprocess.DEVNULL,
                                   env={**os.environ, 'LC_ALL': 'C'})


def snapshot(pid):
    return streams(json.loads(pactl('-f', 'json', 'list')), pid)


def adjust(state, command):
    slot = command['slot']
    target = target_stream(state, command)
    mic = slot.endswith('Mic')
    value = command['value']
    if command['op'] == 'output' and slot in ('Discord', 'Vesktop'):
        # Match both the current route and the previewed destination again.
        dest = next((o for o in target.get('outputs', []) if o['id'] == value), None)
        if not dest or command.get('from') != target['output'] or value == target['output']:
            raise ValueError('Output changed')
        action, argument = 'move-sink-input', dest['id'].split('/')[0]
    elif command['op'] == 'mute' and type(value) is bool:
        action = 'set-source-output-mute' if mic else 'set-sink-input-mute'
        argument = str(int(value))
    elif (command['op'] == 'volume' and not mic and type(value) is int and
          0 <= value <= 100 and target['volume'] is not None):
        action, argument = 'set-sink-input-volume', f'{value}%'
    else:
        raise ValueError('Invalid mixer action')
    pactl(action, str(target['index']), argument)


def endpoint(runtime):
    paths = []
    for name in ['app/dev.vencord.Vesktop/vesktop.sock', 'vesktop.sock']:
        path = runtime / name
        try:
            info = path.lstat()
        except OSError:
            continue
        if stat.S_ISSOCK(info.st_mode) and info.st_uid == os.getuid():
            paths.append((path, f'{info.st_dev}/{info.st_ino}'))
    return paths[0] if len(paths) == 1 else (None, None)


def shortcut(path, action):
    if action not in ACTIONS:
        raise ValueError('Unknown shortcut')
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(.6)
        sock.connect(str(path))
        _, uid, _ = struct.unpack('3i', sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        if uid != os.getuid():
            raise ValueError('Wrong session')
        sock.sendall(f'run-shortcut {action}\n'.encode())
        with sock.makefile('rb') as reply:
            if reply.readline(64) != b'ok\n':
                raise ValueError('Shortcut not acknowledged')


def update(pid, runtime, command=None):
    path, token = endpoint(runtime)
    result = dict(socket=token, streams={}, reply=command is not None)
    if command and command.get('op') == 'shortcut':
        try:
            if not path or command.get('token') != token:
                raise ValueError('Vesktop restarted')
            shortcut(path, command['value'])
            result['message'] = 'Shortcut sent. Check the result in Vesktop.'
        except FAILURES:
            # Delivery may have succeeded. Retrying a toggle could reverse it.
            result['error'] = 'No confirmation. Check Vesktop before trying again.'
    try:
        state = snapshot(pid)
        if command and command.get('op') != 'shortcut':
            try:
                adjust(state, command)
                # PipeWire can acknowledge a move before the graph is relinked.
                # Retry only the readback and only for the original stream.
                delays = (0, .04, .08, .16) if command['op'] == 'output' else (0,)
                for delay in delays:
                    if delay:
                        time.sleep(delay)
                    state = snapshot(pid)
                    current = target_stream(state, command)
                    if current.get(command['op']) == command['value']:
                        break
                else:
                    raise ValueError('Unconfirmed change')
                if command['op'] == 'output':
                    result['message'] = 'Moved this playback stream. System output unchanged.'
            except FAILURES:
                result['error'] = 'Audio changed or unavailable. Check the mixer.'
                state = snapshot(pid)
        result['streams'] = state
    except FAILURES:
        result['offline'] = True
    return result


def quick(runtime, action):
    if action in ('toggleMute', 'toggleDeafen'):
        path, _ = endpoint(runtime)
        if not path:
            return dict(error='Open one compatible Vesktop client.')
        try:
            shortcut(path, action)
        except FAILURES:
            return dict(error='No confirmation. Check Vesktop before trying again.')
        label = 'mute' if action == 'toggleMute' else 'deafen'
        return dict(message=f'Vesktop {label} shortcut sent.')
    if action != 'discordMic':
        return dict(error='Unknown voice shortcut.')
    try:
        mic = snapshot(0).get('DiscordMic')
        if not mic or not mic.get('token'):
            return dict(error='Discord needs one active microphone stream.')
        command = dict(op='mute', slot='DiscordMic', token=mic['token'], value=not mic['mute'])
        response = update(0, runtime, command)
        if response.get('offline') or response.get('error'):
            raise ValueError('Unconfirmed change')
        response['message'] = 'Discord input blocked locally.' if command['value'] else 'Discord input unblocked.'
        return response
    except FAILURES:
        return dict(error='Check Discord input. Local change unconfirmed.')


def watch(pid, runtime):
    # Subscribe only while visible. Ignore the short-lived clients created by
    # pactl itself. Periodically recheck sockets even when audio is idle.
    events = None
    try:
        try:
            events = subprocess.Popen(['/usr/bin/pactl', 'subscribe'], stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, env={**os.environ, 'LC_ALL': 'C'})
        except OSError:
            pass
        command = None
        while True:
            print(json.dumps(update(pid, runtime, command)), flush=True)
            command = None
            deadline = time.monotonic() + (5 if events else 1.5)
            while time.monotonic() < deadline:
                inputs = [sys.stdin] + ([events.stdout] if events else [])
                ready, _, _ = select.select(inputs, [], [], max(0, deadline - time.monotonic()))
                if sys.stdin in ready:
                    line = sys.stdin.readline()
                    if not line:
                        return
                    command = json.loads(line)
                    break
                if events and events.stdout in ready:
                    chunk = os.read(events.stdout.fileno(), 8192)
                    if not chunk:
                        events.wait()
                        events = None
                        break
                    if b'source-output' in chunk or b'sink' in chunk:
                        deadline = min(deadline, time.monotonic() + .06)
    finally:
        if events:
            events.terminate()
            events.wait()


if __name__ == '__main__':
    try:
        runtime = Path(os.environ['XDG_RUNTIME_DIR'])
        if sys.argv[1] == 'quick':
            print(json.dumps(quick(runtime, sys.argv[2])))
        else:
            watch(int(sys.argv[1]), runtime)
    except BrokenPipeError:
        pass
