# SPDX-License-Identifier: GPL-3.0-or-later
"""User-requested playback presets. Never store device IDs, mutes or mic state."""
import hashlib
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import music
import profiles
import voice


def levels(values):
    if (not isinstance(values, list) or len(values) != 2 or
            not all(type(v) is int and 0 <= v <= 100 for v in values)):
        raise ValueError('Choose playback levels between 0 and 100%.')
    return values


def read_levels(pid, targets):
    state = voice.snapshot(pid)
    return state, levels([voice.target_stream(state, command)['volume'] for command in targets])


def apply(pid, targets, saved, previous, player=None, track=None):
    # Re-check both stream identities before each write. If a target is lost
    # after the first write, undo only changes we can still identify as ours.
    expected = previous.copy()
    changed = []
    try:
        for i, command in enumerate(targets):
            if previous[i] == saved[i]:
                continue
            state, actual = read_levels(pid, targets)
            if actual != expected:
                raise ValueError('Playback changed.')
            voice.adjust(state, dict(command, value=saved[i]))
            changed.append(i)
            expected[i] = saved[i]
        if read_levels(pid, targets)[1] != saved:
            raise ValueError('Playback not confirmed.')
        if track:
            music.change(player, player['level'], track['level'])
    except voice.FAILURES:
        for i in reversed(changed):
            try:
                state = voice.snapshot(pid)
                command = targets[i]
                if voice.target_stream(state, command)['volume'] == saved[i]:
                    voice.adjust(state, dict(command, value=previous[i]))
            except voice.FAILURES:
                pass
        raise ValueError('Audio changed. Check both playback levels.')


def restore(pid, targets, undo):
    before = levels(undo['before'])
    after = levels(undo['after'])
    skipped = False
    for i, command in enumerate(targets):
        if before[i] == after[i]:
            continue
        try:
            state = voice.snapshot(pid)
            if (undo['tokens'][i] != command['token'] or
                    voice.target_stream(state, command)['volume'] != after[i]):
                skipped = True
                continue
            voice.adjust(state, dict(command, value=before[i]))
        except voice.FAILURES:
            skipped = True
    if undo.get('player'):
        player = undo['player']
        try:
            music.change(player, undo['musicLevel'], player['level'])
        except ValueError:
            skipped = True
    return 'Changed streams skipped.' if skipped else 'Previous levels restored.'


def handle(pid, client, command):
    game = profiles.executable(pid)
    if not game or client not in ('Discord', 'Vesktop'):
        raise ValueError('Open GameHub over a recognized game.')
    base = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config')
    identity = hashlib.sha256((game + '\0' + client).encode()).hexdigest()
    path = base / 'infinityos/gamehub/mixes' / (identity + '.json')
    text = profiles.config_text(path, 'null')
    data = json.loads(text)
    track = None
    if isinstance(data, dict):
        track = data.get('music')
        if (not isinstance(track, dict) or not isinstance(track.get('app'), str) or
                not track['app'] or type(track.get('level')) is not float or not 0 <= track['level'] <= 1):
            raise ValueError('Invalid music profile.')
        data = data.get('levels')
    saved = None if data is None else levels(data)
    action = command.get('action')
    result = dict(game=game, saved=saved, music=track)
    if action == 'read':
        if command.get('media'):
            result['player'] = music.current(track and track['app'])
        return result
    if command.get('game') != game or command.get('saved') != saved or command.get('music') != track:
        raise ValueError('Game or profile changed. Reopen the profile.')
    if action == 'forget':
        profiles.write_config(path, text, 'null', 'null')
        return dict(game=game, saved=None, message='Saved levels cleared.')
    targets = [dict(op='volume', slot=slot, token=command.get(slot)) for slot in ('Game', client)]
    if action == 'undo':
        result['message'] = restore(pid, targets, command['undo'])
        if command.get('media') and track:
            result['player'] = music.current(track['app'])
        return result
    _, current = read_levels(pid, targets)
    player = None
    if command.get('includeMusic'):
        selected = command.get('player')
        if not selected or (action == 'apply' and (not track or track['app'] != selected['app'])):
            raise ValueError('Select the saved music player first.')
        player = music.read(selected['app'], selected['owner'])
        result['player'] = player
    if action == 'save':
        track = dict(app=player['app'], level=player['level']) if player else None
        contents = dict(levels=current, music=track) if track else current
        profiles.write_config(path, text, json.dumps(contents), 'null')
        result.update(saved=current, music=track, message='Playback levels saved.')
        return result
    if action != 'apply' or saved is None:
        raise ValueError('No saved mix.')
    apply(pid, targets, saved, current, player, track if player else None)
    result['undo'] = dict(before=current, after=saved, tokens=[c['token'] for c in targets],
                          player=player, musicLevel=track['level'] if player else None)
    if player:
        result['player'] = dict(player, level=track['level'])
    result['message'] = 'Playback levels applied.'
    return result


if __name__ == '__main__':
    try:
        response = handle(int(sys.argv[1]), sys.argv[2], json.loads(sys.argv[3]))
    except ValueError as exc:
        response = dict(error=str(exc)[:100])
    except voice.FAILURES:
        response = dict(error='Could not access playback levels or profile.')
    print(json.dumps(response))
