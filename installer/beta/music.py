"""One local, installer-only audio stream for the whole wizard."""
from pathlib import Path

import gi
from gi.repository import GLib

TRACK = Path(__file__).with_name('infinityos-installer-music.mp3')
if not TRACK.exists():  # Earlier VM-only fixtures
    TRACK = Path('/usr/share/cockpit/anaconda-webui') / TRACK.name


def level(seconds, duration):
    # Match the fades and default level of InfinityOS's Anaconda web UI.
    return .45 * max(0., min(1., seconds / 6, (duration - seconds) / 14 if duration else 1.))


class Music:
    def __init__(self, changed):
        self.changed = changed
        self.muted = self.failed = False
        self.player = None
        self.timer = 0

    def start(self):
        if self.player or self.failed:
            return
        try:
            gi.require_version('Gst', '1.0')
            from gi.repository import Gst
            Gst.init(None)
            self.gst = Gst
            if not TRACK.is_file():
                raise FileNotFoundError(TRACK)
            self.player = Gst.ElementFactory.make('playbin')
            self.player.set_property('uri', TRACK.as_uri())
            self.player.set_property('volume', 0.)
            self.player.set_property('mute', self.muted)
            if self.player.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
                return self.unavailable()
            self.timer = GLib.timeout_add(100, self.update)
        except (ValueError, ImportError, OSError, AttributeError, TypeError, GLib.Error):
            self.unavailable()

    def update(self):
        gst, player = self.gst, self.player
        message = player.get_bus().pop_filtered(gst.MessageType.ERROR | gst.MessageType.EOS)
        if message:
            if message.type == gst.MessageType.ERROR:
                return self.unavailable()
            player.set_property('volume', 0.)
            if not player.seek_simple(gst.Format.TIME, gst.SeekFlags.FLUSH, 0):
                return self.unavailable()
        valid, position = player.query_position(gst.Format.TIME)
        known, duration = player.query_duration(gst.Format.TIME)
        if valid:
            player.set_property('volume', level(position / gst.SECOND,
                                               duration / gst.SECOND if known else None))
        return True

    def toggle(self):
        if not self.failed:
            self.muted = not self.muted
            if self.player:
                self.player.set_property('mute', self.muted)
            self.changed()

    def unavailable(self):
        self.failed = True
        self.stop()
        self.changed()
        return False

    def stop(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if self.player:
            self.player.set_state(self.gst.State.NULL)
            self.player = None
