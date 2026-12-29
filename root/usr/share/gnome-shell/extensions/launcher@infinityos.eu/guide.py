# SPDX-License-Identifier: GPL-3.0-or-later
"""Report Guide holds and pointer actions for the current focused window."""
import ctypes as ct
import os
import runpy
import select
import struct
import subprocess
import sys
import time
from pathlib import Path

GUIDE = 5  # SDL_GAMEPAD_BUTTON_GUIDE
HOLD = .75


class Hold:
    """Require a release on connect and after every hold, including hotplug."""
    def __init__(self):
        self.armed = False
        self.since = None

    def step(self, pressed, now):
        if not pressed:
            self.armed, self.since = True, None
        elif self.armed:
            if self.since is None:
                self.since = now
            elif now - self.since >= HOLD:
                self.armed = False
                return True
        return False


def pad_model(vendor, product, kind, name):
    # Use SDL's physical identity first. Steam Input can also expose a
    # virtual Xbox-compatible device without the original controller name.
    name = name.lower().replace('-', '').replace(' ', '')
    if vendor == 0x28de and product in (0x1102, 0x1142):
        return 'original'
    if 'steamdeck' in name:
        return 'deck'
    if (vendor == 0x28de and product in (0x11fc, 0x1302, 0x1303, 0x1304, 0x1305)
            or 'steamcontroller' in name):
        return 'steam'
    if 'dualsense' in name or kind == 6:
        return 'ps5'
    if 'dualshock' in name or kind in (4, 5):
        return 'ps4'
    if 'switch' in name or 'joycon' in name or kind in (7, 8, 9, 10):
        return 'switch'
    if 'xbox' in name or kind in (2, 3):
        return 'xbox'
    return 'generic'


def identify(lib, pad):
    return pad_model(lib.SDL_GetGamepadVendor(pad), lib.SDL_GetGamepadProduct(pad),
                     lib.SDL_GetGamepadType(pad),
                     (lib.SDL_GetGamepadName(pad) or b'').decode(errors='replace'))


def discover(lib, pads):
    # Gamepad events are disabled because we poll buttons. SDL_UpdateGamepads
    # alone can leave Linux hotplug events pending after Steam takes over a
    # receiver or hands it back. This worker owns its SDL queue exclusively.
    lib.SDL_PumpEvents()
    lib.SDL_FlushEvents(0, 0xffff)
    count = ct.c_int()
    ids = lib.SDL_GetGamepads(ct.byref(count))
    if not ids:
        return
    try:
        for i in range(count.value):
            ident = ids[i]
            if ident not in pads and (pad := lib.SDL_OpenGamepad(ident)):
                pads[ident] = (pad, Hold(), identify(lib, pad))
    finally:
        lib.SDL_free(ids)


VIEW, X, A, B = 4, 2, 0, 1
DEADZONE = .20
BUTTONS = range(26)  # SDL_GAMEPAD_BUTTON_SOUTH through MISC6


class Pointer:
    """One controller owns the pointer until it disconnects or focus changes."""

    def __init__(self, mode, hints=False):
        self.hints = hints
        self.displayed = None
        self.pressed_at = {}
        self.taps = {}
        self.active = mode == 'auto'
        self.manual = False
        self.announced = False
        self.owner = None
        self.previous = {}
        self.view_since = {}
        self.last = self.scroll_at = 0

    def select(self, ident, model):
        if not self.hints or self.displayed == ident:
            return []
        self.displayed = ident
        return ['pad ' + model]

    def _dismiss(self):
        self.hints = False
        self.displayed = None
        self.pressed_at.clear()
        self.taps.clear()
        return ['dismiss']

    def _guide(self, ident, buttons, new, now):
        # While the guide is up, emit a short A/B/X tap on release so a
        # long press cannot click a focused install/confirmation button.
        events = []
        held = self.pressed_at
        # Test elapsed time before processing release. A release arriving
        # on the one-second boundary must not be interpreted as a click.
        if any(key[0] == ident and now - since >= 1 for key, since in held.items()):
            return self._dismiss()
        before = bool(held)
        released = {key for key in held if key[0] == ident and key[1] not in buttons}
        for key in released:
            del held[key]
        for button in new:
            held[ident, button] = now
        if before != bool(held):
            events.append('holding' if held else 'released')
        return events

    def step(self, ident, buttons, axes, now, model='generic'):
        if self.owner is not None and ident != self.owner:
            return []
        x, y, scroll, trigger = axes
        radius = (x*x + y*y) ** .5
        if ident not in self.previous:
            # Never carry a held button or stick across a focus switch.
            if not buttons and max(radius, abs(scroll)) < DEADZONE:
                self.previous[ident] = set()
            return []
        new = buttons - self.previous[ident]
        self.previous[ident] = buttons
        if VIEW in new:
            self.view_since[ident] = now
        chord = VIEW in buttons and X in buttons and (X in new or VIEW in new)
        if chord or (not self.hints and X in new and self.active):
            self.view_since.pop(ident, None)
            self.owner = ident
            self.active = self.announced = True
            return (self._dismiss() if self.hints else []) + ['keyboard']
        if ident in self.view_since and now - self.view_since[ident] >= 1:
            self.view_since.pop(ident)
            # A prompt may already allow pointing. The advertised hold
            # confirms mouse mode rather than immediately toggling it off.
            self.active = self.hints or not self.active
            self.manual = self.active
            self.announced = self.active
            self.owner = ident
            return (self._dismiss() if self.hints else []) + ['on' if self.active else 'off']
        if VIEW not in buttons:
            self.view_since.pop(ident, None)
        prefix = []
        if self.hints:
            if new or radius > DEADZONE or abs(scroll) > .35:
                prefix += self.select(ident, model)
            prefix += self._guide(ident, buttons, new, now)
            if not self.hints:
                return prefix
            if self.active:
                if VIEW in buttons:
                    self.taps.pop(ident, None)
                elif new & {A, B, X}:
                    self.taps[ident] = min(new & {A, B, X})
                tap = self.taps.get(ident)
                if tap is not None and tap not in buttons:
                    self.taps.pop(ident)
                    self.owner = ident
                    self.announced = True
                    return prefix + self._dismiss() + [{A: 'left', B: 'right', X: 'keyboard'}[tap]]
            new = set()
        if not self.active or VIEW in buttons:
            return prefix

        dt = min(.04, now - self.last)
        self.last = now
        events = []
        if A in new or B in new:
            events.append('left' if A in new else 'right')
        if radius > DEADZONE:
            speed = ((min(radius, 1) - DEADZONE) / (1 - DEADZONE)) ** 1.7
            scale = speed * dt * (300 if trigger > .35 else 1450) / radius
            events.append(f'move {x*scale:.3f} {y*scale:.3f}')
        if abs(scroll) < .35:
            self.scroll_at = 0
        elif now >= self.scroll_at:
            self.scroll_at = now + .22 - .16 * abs(scroll)
            events.append('scroll 0 ' + ('-1' if scroll < 0 else '1'))
        if events:
            self.owner = ident
            if not self.announced:
                self.announced = True
                if not self.hints:
                    events.insert(0, 'on')
        return prefix + events


# Linux hid-steam.c, steam_do_ibex_input_event. The wired, Puck and
# Bluetooth inputs use the same buttons with two different report lengths.
def steam_sample(report):
    if (len(report), report[:1]) not in ((54, b'\x42'), (46, b'\x45')):
        return None
    mask = int.from_bytes(report[2:6], 'little')
    buttons = {button for bit, button in STEAM_BUTTONS if mask & (1 << bit)}
    left, _, x, y, _, scroll = struct.unpack_from('<6h', report, 6)
    return buttons, (x / 32768, -y / 32768, -scroll / 32768, left / 32768)


STEAM_BUTTONS = ((0, A), (1, B), (2, X), (3, 3), (4, 15), (5, 8), (6, 6),
                 (7, 16), (8, 18), (9, 10), (10, 12), (11, 14), (12, 13),
                 (13, 11), (14, VIEW), (15, 7), (16, GUIDE), (17, 17),
                 (18, 19), (19, 9))


def steam_client():
    try:
        pid = (Path.home() / '.steam/steam.pid').read_text().strip()
        if pid.isdecimal():
            proc = Path('/proc') / pid
            if proc.stat().st_uid == os.getuid() and (proc / 'comm').read_text().strip() == 'steam':
                return proc
    except OSError:
        pass
    return None


def steam_devices():
    # Steam Input consumes Guide before the virtual gamepad. Only share HID
    # endpoints already held by this user's Steam client. Opening one first
    # unregisters the kernel pad. Never open keyboards or write HID reports.
    try:
        proc = steam_client()
        if proc is None:
            return set()
        devices = set()
        for fd in (proc / 'fd').iterdir():
            try:
                path = os.readlink(fd)
                if not path.startswith('/dev/hidraw') or not path.removeprefix('/dev/hidraw').isdecimal():
                    continue
                hid = (Path('/sys/class/hidraw') / Path(path).name / 'device').resolve(strict=True)
                _, vendor, product = hid.name.split('.')[0].split(':')
                if vendor != '28DE' or product not in ('1302', '1303', '1304'):
                    continue
                if (hid / 'driver').resolve().name != 'hid-steam':
                    continue
                devices.add((path, os.stat(fd).st_rdev))
            except OSError:
                continue
        return devices
    except (OSError, ValueError):
        return set()


class SteamDesktop:
    """Keep Steam Input from also emitting desktop XTest mouse and key events."""

    def __init__(self):
        self.active = None
        self.retry = self.refresh = self.seen = 0
        self.menu = None

    def send(self, client, app):
        remote = Path.home() / '.steam/root/ubuntu12_32/steam-runtime/amd64/usr/bin/steam-runtime-steam-remote'
        if not client or client != steam_client() or not remote.is_file():
            return False
        try:
            # Use only the running client's IPC utility. Never launch Steam.
            return subprocess.run([remote, '-silent', f'steam://forceinputappid/{app}'],
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, timeout=.35).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    def release(self):
        if self.active:
            self.send(self.active, 0)
        self.active = self.menu = None
        self.retry = self.refresh = self.seen = 0

    def update(self, desktop, reports, now):
        if not desktop:
            self.release()
            return
        if not reports:
            if self.active and now - self.seen > 1:
                self.release()
            return
        self.seen = now
        # A long Menu press can restore Steam's desktop layout without a
        # focus change. Reapply the gamepad template once after the switch.
        if any(6 in buttons for _, _, buttons, _ in reports.values()):
            if self.menu is None:
                self.menu = now
        elif self.menu is not None:
            if now - self.menu >= .6:
                self.refresh = now + .15
            self.menu = None
        if now < self.retry or (self.active and (not self.refresh or now < self.refresh)):
            return
        client = steam_client()
        if self.send(client, 241100):
            # Steam can load its initial desktop profile after connecting.
            self.refresh = now + 4 if not self.active else 0
            self.active = client
        else:
            self.retry = now + 2


class SteamReports:
    def __init__(self):
        self.open = {}
        self.live = {}

    def sync(self, devices):
        for key in self.open.keys() - devices:
            os.close(self.open.pop(key))
        for key in devices - self.open.keys():
            path, device = key
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
                if os.fstat(fd).st_rdev != device:
                    os.close(fd)
                    continue
                self.open[key] = fd
            except OSError:
                continue

    def poll(self, now):
        for key, fd in list(self.open.items()):
            # Drain a bounded batch at the normal pointer polling interval.
            # Only the newest state may trigger actions in the focused window.
            sample = None
            try:
                for _ in range(64):
                    data = os.read(fd, 128)
                    if not data:
                        raise OSError()
                    sample = steam_sample(data) or sample
            except BlockingIOError:
                pass
            except OSError:
                os.close(self.open.pop(key))
                continue
            if sample:
                old = self.live.get(key)
                hold = old[0] if old and now - old[1] < .25 else Hold()
                self.live[key] = hold, now, sample
        for key, (_, last, _) in list(self.live.items()):
            if key not in self.open or now - last >= .25:
                del self.live[key]


def next_pointer(previous, mode, hints):
    if mode == 'off':
        return None
    pointer = Pointer(mode, hints)
    if previous and previous.manual:
        # Keep explicit mouse mode across desktop focus changes. Re-arm
        # buttons from neutral so a held press never clicks the new window.
        pointer.active = pointer.manual = pointer.announced = True
        pointer.owner = previous.owner
        pointer.hints = False
    return pointer


class Connections:
    """Announce stable pads at login and hotplug, ignoring brief HID gaps."""

    def __init__(self):
        self.live = {}

    def update(self, models, now):
        for ident, model in models.items():
            previous = self.live.get(ident)
            if not previous or previous[0] != model:
                self.live[ident] = [model, now, now, False]
            else:
                previous[2] = now
        for ident in list(self.live):
            if now - self.live[ident][2] > 2:
                del self.live[ident]
        fresh = []
        for ident, row in self.live.items():
            if ident in models and not row[3] and now - row[1] >= .6:
                row[3] = True
                fresh.append(row[0])
        return fresh


def watch(lib, control):
    lib.SDL_PumpEvents.argtypes, lib.SDL_PumpEvents.restype = [], None
    lib.SDL_FlushEvents.argtypes, lib.SDL_FlushEvents.restype = [ct.c_uint32, ct.c_uint32], None
    for field, result in [('Vendor', ct.c_uint16), ('Product', ct.c_uint16),
                          ('Type', ct.c_int), ('Name', ct.c_char_p)]:
        function = getattr(lib, 'SDL_GetGamepad' + field)
        function.argtypes, function.restype = [ct.c_void_p], result
    pads = {}
    steam = SteamReports()
    desktop = SteamDesktop()
    known = set()
    connections = Connections()
    scan = 0
    epoch, mode, pointer = '0', 'off', None
    pending = b''
    try:
        while True:
            interval = (.016 if pointer and pointer.active else .04) if pads or steam.open else .5
            if select.select([control], [], [], interval)[0]:
                data = os.read(control.fileno(), 4096)
                if not data:
                    return
                pending += data
                while b'\n' in pending:
                    line, pending = pending.split(b'\n', 1)
                    epoch, mode, *flags = line.decode().split()
                    # Older Shell instances may still request hints for every
                    # desktop window until logout. Require explicit ownership.
                    hints = 'running' in flags and 'hints' in flags
                    if mode == 'auto' and 'running' not in flags:
                        mode = 'manual'
                    pointer = next_pointer(pointer, mode, hints)
            lib.SDL_UpdateGamepads()
            now = time.monotonic()
            if now >= scan:
                discover(lib, pads)
                steam.sync(steam_devices())
                scan = now + 1
            steam.poll(now)
            samples = {ident: (hold, 'steam', *values)
                       for ident, (hold, last, values) in steam.live.items()
                       if now - last < .10}
            physical = bool(samples)
            desktop.update(pointer is not None, samples, now)
            for ident, (pad, hold, model) in list(pads.items()):
                if not lib.SDL_GamepadConnected(pad):
                    lib.SDL_CloseGamepad(pad)
                    del pads[ident]
                    continue
                # Do not fire a second click or keyboard chord from the same
                # Steam Input device translated into a virtual Xbox pad.
                if (physical and lib.SDL_GetGamepadVendor(pad) == 0x28de
                        and lib.SDL_GetGamepadProduct(pad) == 0x11ff):
                    continue
                keys = BUTTONS if pointer and pointer.hints else (GUIDE, VIEW, X, A, B)
                buttons = {b for b in keys if lib.SDL_GetGamepadButton(pad, b)}
                axes = [lib.SDL_GetGamepadAxis(pad, a) / 32768 for a in (0, 1, 3, 4)]
                samples[ident] = hold, model, buttons, axes
            if pointer:
                for ident in known - samples.keys():
                    if pointer.displayed == ident or pointer.owner == ident:
                        print(epoch, 'unplug', flush=True)
                        pointer = Pointer(mode, pointer.hints)
                    else:
                        pointer.previous.pop(ident, None)
                        pointer.view_since.pop(ident, None)
                        pointer.taps.pop(ident, None)
                        pointer.pressed_at = {k: v for k, v in pointer.pressed_at.items()
                                              if k[0] != ident}
                if samples and pointer.hints and pointer.displayed is None:
                    first = next((i for i, (_, m, _, _) in samples.items()
                                  if m not in ('xbox', 'generic')), next(iter(samples)))
                    for event in pointer.select(first, samples[first][1]):
                        print(epoch, event, flush=True)
            # A physical Steam pad can produce reports on multiple interfaces
            # and reappear as an SDL Xbox controller when its mode changes.
            models = {}
            for ident, (_, model, _, _) in samples.items():
                if model == 'steam':
                    models['steam'] = model
                elif ident in pads and lib.SDL_GetGamepadVendor(pads[ident][0]) == 0x28de and lib.SDL_GetGamepadProduct(pads[ident][0]) == 0x11ff:
                    continue
                else:
                    models[ident] = model
            for model in connections.update(models, now):
                print('connected', model, flush=True)
            known = set(samples)
            for ident, (hold, model, buttons, axes) in samples.items():
                if hold.step(GUIDE in buttons, now):
                    print('hold', flush=True)
                if pointer:
                    for event in pointer.step(ident, buttons, axes, now, model):
                        print(epoch, event, flush=True)
    finally:
        desktop.release()
        steam.sync(set())
        for pad, _, _ in pads.values():
            lib.SDL_CloseGamepad(pad)
        lib.SDL_Quit()


def configure_input(env, kernel_steam):
    env.setdefault('SDL_GAMECONTROLLER_ALLOW_STEAM_VIRTUAL_GAMEPAD', '1')
    if kernel_steam:
        # Opening the Steam HID interface unregisters hid-steam's evdev
        # gamepad for every other client. Share evdev with the launcher
        # instead, including while focus changes start or stop this worker.
        env['SDL_JOYSTICK_HIDAPI_STEAM'] = '0'


if __name__ == '__main__':
    configure_input(os.environ, os.path.isdir('/sys/bus/hid/drivers/hid-steam'))
    controller = runpy.run_path('/usr/libexec/infinityos-game-overlay/controller.py')
    watch(controller['library'](), sys.stdin)
