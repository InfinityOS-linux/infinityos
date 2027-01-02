"""Client-side Chroma shadow shared by InfinityApps and InfinityConfig."""
from gi.repository import Gdk, Graphene, Gsk, Gtk


# A transparent CSD shadow reserves the drawing area outside the window frame.
# GTK excludes it from both the input region and the compositor's window geometry.
WINDOW_STYLE = b"""
window.infinity-window.csd, window.infinity-window.csd:backdrop {
    background: transparent; padding: 0; border: 0; border-radius: 20px;
    box-shadow: 0 0 80px transparent, 0 14px 42px -6px rgba(7,3,18,.60);
}
window.infinity-window.csd.light-mode {
    box-shadow: 0 0 80px transparent, 0 14px 42px -6px rgba(25,12,56,.25);
}
window.infinity-window.csd.maximized, window.infinity-window.csd.fullscreen {
    box-shadow: none; border-radius: 0;
}
"""


def _palette():
    stops = []
    for offset, color in ((0, '#ab9ae4'), (.14, '#8d99d8'), (.24, '#87c2dc'),
                          (.35, '#9accc5'), (.46, '#dbcfab'), (.54, '#e3b39e'),
                          (.63, '#df9ca6'), (.76, '#cc94ba'), (.88, '#b99acc'),
                          (1, '#ab9ae4')):
        stop = Gsk.ColorStop()
        stop.offset = offset
        rgba = Gdk.RGBA()
        rgba.parse(color)
        stop.color = rgba
        stops.append(stop)
    return stops


class ChromaWindow(Gtk.ApplicationWindow):
    PERIOD_US = 48_000_000
    FADE_US = 850_000

    def __init__(self, *, width, compact_width, **kwargs):
        super().__init__(**kwargs)
        self.add_css_class('infinity-window')
        # GtkWindow clips custom snapshots to the frame by default. Allow
        # only the outer window to paint into its reserved CSD shadow area.
        self.set_overflow(Gtk.Overflow.VISIBLE)
        self.set_titlebar(Gtk.Box(visible=False))
        geometry = self.get_display().get_monitors().get_item(0).get_geometry()
        if geometry.width < compact_width:
            self.add_css_class('compact')
        self.set_default_size(min(width, max(400, geometry.width - 80)),
                              min(704, max(360, geometry.height - 156)))
        self.card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.card.add_css_class('infinity-card')
        self.overlay = Gtk.Overlay(child=self.card)
        self.overlay.set_overflow(Gtk.Overflow.HIDDEN)
        self.set_child(self.overlay)
        self._stops = _palette()
        self._angle = -46
        self._alpha = 0
        self._tick = self._settings_id = 0
        self.connect('map', self._mapped)
        self.connect('unmap', self._unmapped)
        for prop in ('is-active', 'maximized', 'fullscreened'):
            self.connect('notify::' + prop, self._sync_shadow)

    def _mapped(self, *_args):
        self._settings_id = self.get_settings().connect('notify::gtk-enable-animations', self._sync_shadow)
        self._sync_shadow()

    def _unmapped(self, *_args):
        if self._settings_id:
            self.get_settings().disconnect(self._settings_id)
            self._settings_id = 0
        self._stop_tick()

    def _stop_tick(self):
        if self._tick:
            self.remove_tick_callback(self._tick)
            self._tick = 0

    def _sync_shadow(self, *_args):
        if not self.get_mapped():
            return
        floating = not self.is_maximized() and not self.is_fullscreen()
        self._target = float(self.is_active() and floating)
        if not floating or not self.get_settings().get_property('gtk-enable-animations'):
            self._stop_tick()
            self._alpha = self._target
            self.queue_draw()
            return
        self._initial = self._alpha
        self._started = self._last_frame = self.get_frame_clock().get_frame_time()
        if not self._tick and (self._alpha or self._target):
            self._tick = self.add_tick_callback(self._advance)

    def _advance(self, _widget, clock):
        now = clock.get_frame_time()
        elapsed = now - self._last_frame
        # The slow gradient needs only a few updates per second once focused.
        if elapsed < (16_000 if self._alpha != self._target else 66_000):
            return True
        self._last_frame = now
        progress = min(1, (now - self._started) / self.FADE_US)
        self._alpha = self._target + (self._initial - self._target) * (1 - progress) ** 3
        self._angle = (self._angle + 360 * elapsed / self.PERIOD_US) % 360
        self.queue_draw()
        if self._alpha == 0:
            self._tick = 0
            return False
        return True

    def do_snapshot(self, snapshot):
        if self._alpha:
            width, height = self.get_width(), self.get_height()
            bounds = Graphene.Rect().init(0, 0, width, height)
            outline = Gsk.RoundedRect()
            outline.init_from_rect(bounds, 20)
            # Mask the gradient with two outset shadows. No desktop pixels
            # are sampled, and the window contents never enter a blur pass.
            snapshot.push_opacity(self._alpha * .56 * (.78 if self.has_css_class('light-mode') else 1))
            snapshot.push_mask(Gsk.MaskMode.ALPHA)
            mask = Gdk.RGBA()
            mask.parse('white')
            snapshot.append_outset_shadow(outline, mask, 0, 0, 4, 71)
            mask.alpha = .44
            snapshot.append_outset_shadow(outline, mask, 0, 0, 0, 21)
            snapshot.pop()
            snapshot.append_conic_gradient(Graphene.Rect().init(-120, -120, width + 240, height + 240),
                                           Graphene.Point().init(width / 2, height / 2),
                                           self._angle, self._stops)
            snapshot.pop()
            snapshot.pop()
        Gtk.ApplicationWindow.do_snapshot(self, snapshot)
