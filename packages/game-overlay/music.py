# SPDX-License-Identifier: GPL-3.0-or-later
"""Read or adjust only the selected MPRIS player's own volume."""

BUS = 'org.freedesktop.DBus'
PATH = '/org/mpris/MediaPlayer2'
PLAYER = 'org.mpris.MediaPlayer2.Player'
PROPS = 'org.freedesktop.DBus.Properties'
PREFIX = 'org.mpris.MediaPlayer2.'


def call(dest, method, args=None):
    from gi.repository import Gio, GLib

    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        reply = bus.call_sync(dest, '/org/freedesktop/DBus' if dest == BUS else PATH,
                              BUS if dest == BUS else PROPS, method, args, None,
                              Gio.DBusCallFlags.NO_AUTO_START, 400, None)
        return reply.unpack()
    except GLib.Error:
        raise ValueError('Music player unavailable.') from None


def read(app, owner=None):
    from gi.repository import GLib

    name = PREFIX + app
    actual, = call(BUS, 'GetNameOwner', GLib.Variant('(s)', (name,)))
    if owner is not None and owner != actual:
        raise ValueError('Music player changed.')
    def prop(key):
        return call(actual, 'Get', GLib.Variant('(ss)', (PLAYER, key)))[0]
    level = prop('Volume')
    if prop('CanControl') is not True or type(level) is not float or not 0 <= level <= 1:
        raise ValueError('Music volume unavailable.')
    return dict(app=app, owner=actual, level=level, playing=prop('PlaybackStatus') == 'Playing')


def current(app=None):
    try:
        if app:
            return read(app)
        names = [name[len(PREFIX):] for name in call(BUS, 'ListNames')[0] if name.startswith(PREFIX)]
        if len(names) > 5:
            return None
        players = []
        for name in names:
            try:
                players.append(read(name))
            except ValueError:
                continue
        choices = [p for p in players if p['playing']] or players
        return choices[0] if len(choices) == 1 else None
    except ValueError:
        return None


def change(target, expected, value):
    from gi.repository import GLib

    actual = read(target['app'], target['owner'])
    if actual['level'] != expected or not 0 <= value <= 1:
        raise ValueError('Music volume changed.')
    if value == expected:
        return
    call(actual['owner'], 'Set', GLib.Variant('(ssv)', (PLAYER, 'Volume', GLib.Variant('d', value))))
    if abs(read(target['app'], target['owner'])['level'] - value) > 0.0001:
        raise ValueError('Music volume not confirmed.')
