"""Chroma light trails and the one-shot InfinityOS introduction."""
from math import cos, pi, sin, tau
from pathlib import Path

import cairo
import gi
gi.require_foreign('cairo')
from gi.repository import Graphene, Gtk
from globe import smooth

LOGO = Path(__file__).with_name('infinityos-installer-intro-logo.png')
if not LOGO.exists():  # Earlier VM-only fixtures
    LOGO = Path('/usr/share/cockpit/anaconda-webui') / LOGO.name


def glow(cr, x, y, rx, ry, rgb, strength):
    cr.save()
    cr.translate(x, y)
    cr.scale(rx, ry)
    light = cairo.RadialGradient(0, 0, 0, 0, 0, 1)
    for distance, alpha in ((0, 1), (.3, .64), (.65, .19), (1, 0)):
        light.add_color_stop_rgba(distance, *rgb, alpha*strength)
    cr.set_source(light)
    cr.rectangle(-1, -1, 2, 2)
    cr.fill()
    cr.restore()


class Horizon(Gtk.DrawingArea):
    """Static, scalable bottom edge. GTK caches it between animation frames."""
    def __init__(self):
        super().__init__(can_target=False)
        self.set_accessible_role(Gtk.AccessibleRole.PRESENTATION)
        self.set_draw_func(self.draw)

    def draw(self, widget, cr, width, height):
        cr.translate(0, height)
        cr.scale(width/1440, height/900 * min(1., max(.50, (height-480)/400)))
        glow(cr, 1210, 0, 760, 318, (.13,.21,.38), .56)
        glow(cr, 228, 70, 600, 310, (.20,.26,.38), .37)
        def band(coords, colors, alpha=1, white=0):
            p = cairo.LinearGradient(*coords)
            for x, color in colors:
                values = [int(color[n:n+2],16)/255 for n in (0,2,4)]
                p.add_color_stop_rgba(x, *(v + white*(1-v) for v in values), alpha)
            return p
        def rim(coords, colors, intensity=1):
            # Build the falloff in a mask to avoid hard-edged bands.
            cr.push_group_with_content(cairo.CONTENT_ALPHA)
            cr.set_operator(cairo.OPERATOR_ADD)
            for i in range(1,63):
                size = 1.2 + i*i/35
                cr.set_source_rgba(1,1,1, .034/(1 + size/18))
                cr.set_line_width(size)
                cr.stroke_preserve()
            mask = cr.pop_group()
            cr.set_source(band(coords,colors,intensity))
            cr.mask(mask)
            for size, alpha, high in [(4,.23,.04),(2.3,.51,.28),(1.4,.95,.66),(.72,1,.97)]:
                cr.set_source(band(coords,colors,alpha*intensity,high))
                cr.set_line_width(size)
                cr.stroke_preserve()
            cr.new_path()
        warm = [(0,'ffcc50'),(.24,'fff364'),(.53,'ff9b50'),(.82,'ffb13b'),(1,'fff26c')]
        cool = [(0,'ffe049'),(.14,'c5ffcf'),(.27,'63ffff'),(.53,'56aaff'),(.82,'ae89ff'),(1,'b780ed')]
        def glass(coords, colors, intensity=1):
            path = cr.copy_path()
            cr.rel_line_to(0, 300)
            cr.rel_line_to(-1600, 0)
            cr.close_path()
            cr.save()
            cr.clip()
            cr.set_source(band((0,-226,0,45),[(0,'384560'),(.55,'26334a'),(1,'151c2d')]))
            cr.paint_with_alpha(.88*intensity)
            cr.set_source(band(coords, colors,.26*intensity))
            mask=cairo.LinearGradient(0,min(coords[1],coords[3]),0,30)
            mask.add_color_stop_rgba(0,1,1,1,1)
            mask.add_color_stop_rgba(1,1,1,1,0)
            cr.mask(mask)
            cr.restore()
            cr.append_path(path)
            rim(coords, colors,intensity)
        # Refracted sunrise along the lower edge. The centre is left clear for controls.
        glow(cr, 1370,-198,410,178,(1,.66,.23),.115)
        cr.move_to(678, 99.25)
        cr.line_to(1490,-256)
        glass((837,0,1440,-237),warm)
        cr.move_to(678,99.25)
        cr.line_to(1074,-74)
        cr.curve_to(1244,-149,1390,-166,1465,-18)
        glass((940,-40,1455,-121),cool)
        cr.move_to(780,68)
        cr.curve_to(1070,-75,1210,-32,1226,32)
        glass((878,0,1220,-54),cool,.72)
        glow(cr,45,-84,360,182,(.13,.60,.96),.15)
        cr.move_to(-90,-30)
        cr.curve_to(90,-181,261,-143,464,38)
        glass((-10,-116,450,-104),[(0,'82f2ff'),(.35,'6bbcff'),(.65,'9b88ff'),(1,'e8a9ff')],.87)
        cr.move_to(-44,-156)
        cr.line_to(432,116)
        glass((-20,-120,260,-10),warm,.88)
        cr.move_to(-50,-42)
        cr.curve_to(57,-84,138,-53,254,15)
        glass((-14,-66,245,0),[(0,'b38cff'),(.42,'6ebaff'),(.75,'74fdff'),(1,'ffef81')],.92)


class Signature(Gtk.Box):
    """Trace both loops from their crossing, then settle into the real mark."""
    def __init__(self):
        super().__init__(halign=Gtk.Align.CENTER)
        self.art = Gtk.DrawingArea(content_width=420, content_height=232, can_target=False)
        self.art.set_accessible_role(Gtk.AccessibleRole.PRESENTATION)
        self.logo = cairo.ImageSurface.create_from_png(str(LOGO))
        self.art.set_draw_func(self.draw)
        self.append(self.art)
        self.update(2200)

    def update(self, ms):
        self.trace = smooth(ms / 1500)
        self.blend = smooth((ms-1000)/660)
        self.lift = 1 - smooth((ms-1310)/860)
        self.art.queue_draw()
        self.queue_draw()
        return self.lift > 0

    def do_snapshot(self, snapshot):
        snapshot.save()
        scale = 1 + .26*self.lift
        snapshot.translate(Graphene.Point().init(self.get_width()*(1-scale)/2,
                           self.get_height()*(1-scale)/2 + 120*self.lift))
        snapshot.scale(scale, scale)
        Gtk.Box.do_snapshot(self, snapshot)
        snapshot.restore()

    def draw(self, widget, cr, width, height):
        cr.translate(width/2, height/2)
        cr.scale(width/480, width/480)
        glow(cr, 0, 0, 237, 130, (.48,.18,1.), .16+.25*sin(self.blend*pi))
        if self.blend:
            cr.set_source_surface(self.logo, -self.logo.get_width()/2, -self.logo.get_height()/2)
            cr.paint_with_alpha(self.blend)
        if self.blend == 1:
            return
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        for side in (-1, 1):
            cr.save()
            cr.scale(side, side)
            # Round the outer turns to follow the two lobes of the Chroma emblem.
            for i in range(161):
                t = tau/2 * self.trace * i/160
                x, y = 113*sin(t), -94*sin(t)*cos(t)*(1-.19*cos(2*t))
                cr.line_to(x, y)
            for size, alpha in ((34,.05), (20,.12), (11,.35), (5,.87), (2,1.)):
                cr.set_source_rgba(1. if size==2 else .67, 1. if size==2 else .38, 1,
                                   alpha*(1-self.blend))
                cr.set_line_width(size)
                cr.stroke_preserve()
            cr.new_path()
            glow(cr, x, y, 34, 34, (.69,.44,1), 1-self.blend)
            glow(cr, x, y, 27, 3, (1,.85,1), 1-self.blend)
            glow(cr, x, y, 7, 7, (1,1,1), 1-self.blend)
            cr.restore()
