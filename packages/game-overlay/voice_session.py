# SPDX-License-Identifier: GPL-3.0-or-later
"""One explicitly enabled, stream-bound Voice feature per control pipe."""
import json
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from voice import FAILURES, adjust, pactl, streams, target_stream


def status(**message):
    print(json.dumps(message), flush=True)


def state(pid):
    return streams(json.loads(pactl('-f', 'json', 'list')), pid, details=True)


class Talk:
    """The selected app input rests blocked. Never follow a replacement mic."""
    def __init__(self, client, token):
        self.target = dict(slot=client + 'Mic', token=token, op='mute')
        self.live = False

    def change(self, live):
        current = state(0)
        if (current.get(self.target['slot']) or {}).get('ambiguous') and (live or not self.live):
            raise ValueError('Multiple inputs.')
        mic = target_stream(current, self.target)
        if live and not mic['mute']:
            raise ValueError('Input was unblocked elsewhere.')
        # Retain the cleanup obligation even if confirmation fails.
        if live:
            self.live = True
        if mic['mute'] == live:
            adjust(current, dict(self.target, value=not live))
        if target_stream(state(0), self.target)['mute'] == live:
            raise ValueError('Input change unconfirmed.')
        self.live = live
        status(live=live)

    def run(self, control):
        self.change(False)
        deadline = limit = check = 0
        pending = b''
        try:
            while True:
                ready = select.select([control], [], [], .2 if self.live else 1)[0]
                now = time.monotonic()
                if self.live and (now >= deadline or now >= limit):
                    self.change(False)
                    status(message='Talk timed out. Release and press again.')
                if not ready or now >= check:
                    current = state(0)
                    mic = target_stream(current, self.target)
                    if current[self.target['slot']].get('ambiguous') or mic['mute'] == self.live:
                        raise ValueError('Input changed outside GameHub.')
                    check = now + .5
                if not ready:
                    continue
                # Don't leave a rapid release in a buffered readline().
                data = os.read(control.fileno(), 512)
                if not data:
                    return
                *events, pending = (pending + data).split(b'\n')
                for i, event in enumerate(events):
                    if event == b'press' and not self.live and b'release' not in events[i+1:]:
                        deadline, limit = now + 1, now + 30
                        self.change(True)
                    elif event == b'hold' and self.live:
                        deadline = now + 1
                    elif event == b'release' and self.live:
                        self.change(False)
        finally:
            if self.live:
                self.change(False)


class Duck:
    """Attenuate the chosen game stream only while chosen playback is audible."""
    def __init__(self, pid, game, client, chat):
        self.pid = pid
        self.game = dict(slot='Game', token=game)
        self.chat = dict(slot=client, token=chat)
        self.original = self.reduced = None
        self.until = 0

    def change(self, game, lower):
        levels = game['levels']
        if not levels or not all(type(v) is int and 0 <= v <= 65536 for v in levels):
            raise ValueError('Unsupported volume.')
        if self.reduced is not None and levels != self.reduced:
            # A user or the game adjusted the volume. Relinquish ownership.
            self.reduced = None
            raise ValueError('Game volume changed.')
        if lower == (self.reduced is not None):
            return
        if lower:
            if game['mute'] or not any(levels):
                return
            self.original = levels
            self.reduced = [round(v * .75) for v in levels]
        target = self.reduced if lower else self.original
        pactl('set-sink-input-volume', str(game['index']), *map(str, target))
        if not lower:
            self.reduced = None
        status(lowered=lower)

    def restore(self):
        if self.reduced is not None:
            self.change(target_stream(state(self.pid), self.game), False)

    def run(self, control):
        current = state(self.pid)
        target_stream(current, self.game)
        chat = target_stream(current, self.chat)
        monitor = chat['monitor']
        if not monitor or not monitor.endswith('.monitor'):
            raise ValueError('No playback monitor.')
        # Both selectors are required. No default source, mic or whole-output
        # fallback. Reduce to a peak in memory and discard each chunk.
        reader = subprocess.Popen(['/usr/bin/parec', '--device=' + monitor,
                                   '--monitor-stream=' + str(chat['index']), '--rate=8000',
                                   '--channels=1', '--format=s16le', '--latency-msec=60'],
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        try:
            status(lowered=False)
            check = 0
            last_active = False
            while True:
                ready = select.select([control, reader.stdout], [], [], .15)[0]
                if control in ready:
                    return
                now = time.monotonic()
                if reader.stdout in ready:
                    chunk = os.read(reader.stdout.fileno(), 8192)
                    if not chunk:
                        raise ValueError('Playback monitor ended.')
                    if any(abs(v) > 650 for v in memoryview(chunk).cast('h')):
                        self.until = now + .85
                active = now < self.until
                if now < check and active == last_active:
                    continue
                current = state(self.pid)
                chat = target_stream(current, self.chat)
                if chat['monitor'] != monitor:
                    raise ValueError('Output changed.')
                game = target_stream(current, self.game)
                self.change(game, active and not chat['mute'] and not game['mute'])
                check = now + .8
                last_active = active
        finally:
            reader.terminate()
            try:
                self.restore()
            finally:
                try:
                    reader.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    reader.kill()
                    reader.wait()


def terminate(_signal, _frame):
    raise SystemExit


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, terminate)
    mode, client, token = sys.argv[1:4]
    try:
        if client not in ('Discord', 'Vesktop'):
            raise ValueError('Unknown voice client.')
        if mode == 'talk':
            Talk(client, token).run(sys.stdin)
        elif mode == 'duck':
            Duck(int(sys.argv[4]), sys.argv[5], client, token).run(sys.stdin)
    except FAILURES:
        status(error='Push-to-talk ended. Check your mic before speaking.' if mode == 'talk' else
               'Auto mix stopped. Check the game and chat streams.')
