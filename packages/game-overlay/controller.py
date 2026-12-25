# SPDX-License-Identifier: GPL-3.0-or-later
"""Read SDL gamepad controls only while the GameHub panel is open."""
import ctypes as ct
import json
import select
import sys
import time

# SDL_GamepadButton positions, independent of the printed button labels.
BUTTONS = {0: 'accept', 1: 'back', 3: 'clips', 9: 'previous', 10: 'next',
           11: 'up', 12: 'down', 13: 'left', 14: 'right'}
DIRECTIONS = {'up', 'down', 'left', 'right'}


def library():
    lib = ct.CDLL('libSDL3.so.0')
    ptr, boolean, integer = ct.c_void_p, ct.c_bool, ct.c_int
    for name, result, *args in [
        ('SetHint', boolean, ct.c_char_p, ct.c_char_p),
        ('InitSubSystem', boolean, ct.c_uint32),
        ('GetGamepads', ct.POINTER(ct.c_uint32), ct.POINTER(integer)),
        ('OpenGamepad', ptr, ct.c_uint32), ('CloseGamepad', None, ptr),
        ('GamepadConnected', boolean, ptr), ('GetGamepadButton', boolean, ptr, integer),
        ('GetGamepadAxis', ct.c_int16, ptr, integer), ('free', None, ptr),
        ('SetGamepadEventsEnabled', None, boolean), ('UpdateGamepads', None), ('Quit', None),
    ]:
        fn = getattr(lib, 'SDL_' + name)
        fn.restype, fn.argtypes = result, args
    lib.SDL_SetHint(b'SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS', b'1')
    if not lib.SDL_InitSubSystem(0x2000):  # SDL_INIT_GAMEPAD
        raise OSError('SDL gamepad initialization failed')
    lib.SDL_SetGamepadEventsEnabled(False)
    return lib


def first_pad(lib):
    count = ct.c_int()
    ids = lib.SDL_GetGamepads(ct.byref(count))
    if ids:
        try:
            for i in range(count.value):
                if pad := lib.SDL_OpenGamepad(ids[i]):
                    return pad
        finally:
            lib.SDL_free(ids)
    return None


def controls(lib, pad):
    pressed = {name for code, name in BUTTONS.items() if lib.SDL_GetGamepadButton(pad, code)}
    x, y = (lib.SDL_GetGamepadAxis(pad, axis) for axis in (0, 1))
    if max(abs(x), abs(y)) > 18000 and not pressed.intersection(DIRECTIONS):
        if abs(x) > abs(y):
            pressed.add('left' if x < 0 else 'right')
        else:
            pressed.add('up' if y < 0 else 'down')
    return pressed


class Presses:
    """Require neutral on connect. Only directions repeat."""
    def __init__(self):
        self.previous = None
        self.repeat = 0

    def step(self, pressed, now):
        if not pressed:
            self.previous = set()
            return None
        if self.previous is None:
            return None
        new = pressed - self.previous
        self.previous = pressed
        if len(pressed) != 1:
            return None
        key = next(iter(pressed))
        if new:
            self.repeat = now + .4
            return key
        if key in DIRECTIONS and now >= self.repeat:
            self.repeat = now + .13
            return key
        return None


def watch(lib, control):
    pad = None
    try:
        while not select.select([control], [], [], .02 if pad else .25)[0]:
            lib.SDL_UpdateGamepads()
            if pad and not lib.SDL_GamepadConnected(pad):
                lib.SDL_CloseGamepad(pad)
                pad = None
                yield dict(connected=False)
            if not pad:
                pad = first_pad(lib)
                if not pad:
                    continue
                presses = Presses()
                yield dict(connected=True)
            if key := presses.step(controls(lib, pad), time.monotonic()):
                yield dict(key=key)
    finally:
        if pad:
            lib.SDL_CloseGamepad(pad)
        lib.SDL_Quit()


if __name__ == '__main__':
    try:
        for message in watch(library(), sys.stdin):
            print(json.dumps(message), flush=True)
    except (OSError, AttributeError):
        pass
