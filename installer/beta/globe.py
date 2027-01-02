"""Offline GTK language illustration, projected onto a rotating sphere."""
import json
from math import cos, sin, radians, tau, pi
from pathlib import Path

import cairo
import gi
gi.require_foreign('cairo')
gi.require_version('Gtk', '4.0')
gi.require_version('PangoCairo', '1.0')
from gi.repository import Gtk, Pango, PangoCairo

# Representative points for the locale defaults, never the user's location.
PLACES = {
    'en_US': (-74.01, 40.71, 'Hello'), 'pl_PL': (19.15, 52.12, 'Cześć'),
    'en_GB': (-.13, 51.51, 'Cheers!'), 'de_DE': (13.40, 52.52, 'Hallo'),
    'fr_FR': (2.35, 48.86, 'Bonjour'), 'es_ES': (-3.70, 40.42, '¡Hola!'),
    'it_IT': (12.50, 41.90, 'Ciao'), 'pt_BR': (-46.63, -23.55, 'Olá!'),
    'pt_PT': (-9.14, 38.72, 'Olá'), 'nl_NL': (4.90, 52.37, 'Hoi'),
    'cs_CZ': (14.42, 50.08, 'Ahoj'), 'uk_UA': (30.52, 50.45, 'Привіт'),
    'sv_SE': (18.07, 59.33, 'Hej'), 'tr_TR': (28.98, 41.01, 'Merhaba'),
    'ja_JP': (139.69, 35.69, 'こんにちは'),
}


COUNTRIES = {
    'US':'United States', 'PL':'Polska', 'GB':'United Kingdom', 'DE':'Deutschland',
    'FR':'France', 'ES':'España', 'IT':'Italia', 'BR':'Brasil', 'PT':'Portugal',
    'NL':'Nederland', 'CZ':'Česko', 'UA':'Україна', 'SE':'Sverige',
    'TR':'Türkiye', 'JP':'日本',
}
POLAND = 'pl_PL'


def flag_for(country):
    return ''.join(chr(0x1F1E6 + ord(c)-65) for c in country)


def xyz(lon, lat):
    a, b = radians(lon), radians(lat)
    return sin(a)*cos(b), sin(b), cos(a)*cos(b)


# Sampled Natural Earth land. Trig for the mesh is computed once.
MESH = json.loads(Path(__file__).with_name('land.json').read_text())
LAND = [xyz(lon, lat) for lat, row in MESH['land'] for lon in row]
POINTS = {locale: xyz(lon, lat) for locale, (lon, lat, _) in PLACES.items()}
GRID = [[xyz(lon, lat) for lat in range(-90, 91, 4)] for lon in range(0, 360, 30)]
GRID += [[xyz(lon, lat) for lon in range(0, 361, 4)] for lat in range(-60, 61, 30)]


def smooth(t):
    t = min(1., max(0., t))
    return t*t*t*(10 + t*(6*t-15))


def circle(cr, x, y, radius):
    cr.new_sub_path()
    cr.arc(x, y, radius, 0, tau)


def gradient(pattern, stops):
    for offset, rgba in stops:
        pattern.add_color_stop_rgba(offset, *rgba)
    return pattern


class Globe(Gtk.DrawingArea):
    def __init__(self):
        super().__init__(content_width=440, content_height=420, halign=Gtk.Align.CENTER,
                         valign=Gtk.Align.CENTER, can_target=False)
        self.set_accessible_role(Gtk.AccessibleRole.PRESENTATION)
        self.set_draw_func(self.draw)
        lon, lat, _ = PLACES[POLAND]
        self.pose = (lon+21, lat-19, 1.)
        self.phase = 0.
        self.locale = None
        self.tick = 0

    def select(self, locale, motion):
        if self.locale == locale and motion:
            return
        if self.tick:
            self.remove_tick_callback(self.tick)
            self.tick = 0
        # Retain whichever label was visible when the destination changed.
        if self.locale is None:
            self.outgoing, self.opacity = POLAND, 1.
            self.pause = 1.28 if locale != POLAND else 0
        else:
            self.outgoing, self.opacity = self.label_state()
            self.pause = 0
        self.locale = locale
        lon, lat, self.greeting = PLACES[locale]
        self.phase_start = self.phase % 1.
        self.start = self.pose
        # Always travel the short way around the globe, including across 180°.
        target = lon + 21 if locale == POLAND else lon - 21
        self.turn = (target - self.start[0] + 180) % 360 - 180
        self.tilt = lat - 19
        self.duration = 1.42 + .92*abs(self.turn)/180
        self.started = None
        self.seek(0 if motion else 1)
        if motion:
            self.tick = self.add_tick_callback(self.advance)

    def advance(self, widget, clock):
        now = clock.get_frame_time()
        if self.started is None:
            self.started = now
        elapsed = (now-self.started)/1e6
        if elapsed < self.pause:
            return True  # GTK can reuse the sphere during the page reveal.
        self.seek(min(1., (elapsed-self.pause)/self.duration))
        if self.progress == 1:
            self.tick = 0
            return False
        return True

    def seek(self, progress):
        self.progress = progress
        self.phase = self.phase_start + smooth(progress)
        t = smooth(progress/.96)
        lon, lat, scale = self.start
        self.pose = (lon + self.turn*t, lat + (self.tilt-lat)*t,
                     scale + (1-scale)*t - .055*sin(pi*t)*min(1., abs(self.turn)/50))
        self.queue_draw()

    def label_state(self):
        # A single callout travels with its own map point. Never leave the
        # outgoing greeting pointing at a different continent.
        t = self.progress
        if self.outgoing == self.locale:
            return self.locale, self.opacity + (1-self.opacity)*smooth(t/.45)
        if t < .5:
            return self.outgoing, self.opacity*(1-smooth((t-.05)/.33))
        return self.locale, smooth((t-.56)/.4)

    def draw(self, widget, cr, width, height):
        cr.translate(width/2, height/2)
        cr.scale(min(width/440, height/420), min(width/440, height/420))
        t = self.progress
        lon, lat, scale = self.pose
        a, b = radians(lon), radians(lat)
        sa, ca, sb, cb = sin(a), cos(a), sin(b), cos(b)
        r = 136*scale

        def project(p):
            x, y, z = p
            depth = x*sa + z*ca
            return r*(x*ca-z*sa), r*(depth*sb-y*cb), y*sb+depth*cb

        cr.set_source(gradient(cairo.RadialGradient(0, 0, 64, 0, 0, 210),
                              [(0,(.42,.25,1,.48)), (1,(.36,.2,1,0))]))
        cr.paint()
        self.orbit(cr, False)
        circle(cr, 0, 0, r)
        cr.set_source(gradient(cairo.RadialGradient(-r*.49, -r*.58, 0, 0, 0, r),
                     [(0,(.72,.63,1,1)), (.52,(.44,.29,.94,1)), (.88,(.18,.12,.43,1)),
                      (1,(.29,.21,.56,1))]))
        cr.fill_preserve()
        cr.save()
        cr.clip()
        cr.set_line_width(.9)
        cr.set_source_rgba(.94,.92,1,.22)
        for line in GRID:
            visible = False
            for point in line:
                x, y, z = project(point)
                if z >= 0:
                    (cr.line_to if visible else cr.move_to)(x, y)
                visible = z >= 0
        cr.stroke()
        cr.set_source_rgba(.98,.96,1,.88)
        for point in LAND:
            x, y, z = project(point)
            if z > 0:
                circle(cr, x, y, (.65 + 1.13*z)*scale)
        cr.fill()
        cr.restore()
        circle(cr, 0, 0, r)
        cr.set_source(gradient(cairo.LinearGradient(-r, -r, r, r),
                     [(0,(1,.96,1,1)), (.54,(.58,.51,1,1)), (1,(1,.52,.76,1))]))
        cr.set_line_width(2.5)
        cr.stroke()
        self.orbit(cr, True)
        for x, y, size in [(-143,108,10), (138,102,12), (-164,-36,4), (158,-4,4),
                            (98,139,4), (-103,135,3)]:
            cr.save()
            cr.translate(x, y)
            cr.scale(size*.78, size)
            cr.rotate(tau*self.phase/4)
            cr.move_to(0,-1)
            for _ in range(4):
                cr.curve_to(.14,-.16,.14,-.16,1,0)
                cr.rotate(pi/2)
            cr.set_source_rgba(.93,.88,1,.88)
            cr.fill()
            cr.restore()
        locale, amount = self.label_state()
        x, y, z = project(POINTS[locale])
        if z <= 0 or amount <= 0:
            return
        polish = locale == POLAND
        country = locale.split('_')[1]
        pulse = smooth((t-.65)/.35) if locale == self.locale else 1.
        self.marker(cr, x, y, country, amount, pulse)
        # Keep the tip a few pixels clear of the flag as the globe moves.
        dx, dy = (-80, -84) if polish else (75, -76)
        bx = max(-132, min(132, x+dx))
        by = max(-164, y+dy)
        self.bubble(cr, bx, by, PLACES[locale][2], COUNTRIES[country], not polish, amount)

    @staticmethod
    def poland_badge(cr):
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.new_path()
        for x, y in MESH['poland']:
            cr.line_to(x,y)
        cr.close_path()
        cr.set_source_rgb(.15,.06,.33)
        cr.set_line_width(4)
        cr.stroke_preserve()
        cr.set_source_rgb(1,1,1)
        cr.set_line_width(1.6)
        cr.stroke_preserve()
        cr.clip()
        cr.paint()
        cr.rectangle(-21,0,42,21)
        cr.set_source_rgb(.86,.08,.24)
        cr.fill()

    @staticmethod
    def marker(cr, x, y, country, landing, pulse):
        if landing:
            cr.save()
            cr.translate(x, y)
            circle(cr, 0, 0, (21 if country == "PL" else 11)+23*pulse)
            cr.set_source_rgba(1,.93,1,.9*(1-pulse))
            cr.set_line_width(2)
            cr.stroke()
            size = .82 + .18*landing
            cr.scale(size,size)
            cr.push_group()
            if country == 'PL':
                Globe.poland_badge(cr)
            else:
                Globe.flag_badge(cr, flag_for(country))
            cr.pop_group_to_source()
            cr.paint_with_alpha(landing)
            cr.restore()

    @staticmethod
    def flag_badge(cr, symbol):
        for radius, color in [(12,(.18,.08,.36)), (10,(1,1,1)), (7,(1,.23,.54))]:
            circle(cr, 0, 0, radius)
            cr.set_source_rgb(*color)
            cr.fill()
        flag = PangoCairo.create_layout(cr)
        flag.set_font_description(Pango.FontDescription('Noto Color Emoji 17'))
        flag.set_text(symbol, -1)
        w, h = flag.get_pixel_size()
        if not flag.get_unknown_glyphs_count() and w <= 36:
            circle(cr, 0, 0, 9.5)
            cr.clip()
            cr.move_to(-w/2,-h/2)
            PangoCairo.show_layout(cr,flag)

    def orbit(self, cr, front):
        cr.save()
        cr.rotate(-.40)
        cr.save()
        cr.scale(198,53)
        cr.arc(0,0,1,0 if front else pi,pi if front else tau)
        cr.restore()
        alpha = 1. if front else .47
        cr.set_source(gradient(cairo.LinearGradient(-198,0,198,0),
                      [(0,(.4,1,1,alpha)), (.5,(.9,.85,1,alpha)), (1,(1,.57,.83,alpha))]))
        cr.set_line_width(2.5 if front else 1.4)
        cr.stroke()
        angle = 2.4 - tau*self.phase
        if (sin(angle)>0) == front:
            x, y = 198*cos(angle), 53*sin(angle)
            cr.set_source(gradient(cairo.RadialGradient(x,y,0,x,y,18),
                          [(0,(.55,1,1,.92)), (1,(.38,.95,1,0))]))
            circle(cr,x,y,18)
            cr.fill()
            cr.set_source_rgb(.81,1,1)
            circle(cr,x,y,5)
            cr.fill()
        cr.restore()

    @staticmethod
    def bubble(cr, x, y, text, country, active, amount):
        if amount <= 0:
            return
        cr.save()
        cr.translate(round(x), round(y + 9*(1-amount)))
        layout = PangoCairo.create_layout(cr)
        layout.set_font_description(Pango.FontDescription('IBM Plex Sans Bold 17'))
        layout.set_text(text,-1)
        w, h = layout.get_pixel_size()
        caption = PangoCairo.create_layout(cr)
        caption.set_font_description(Pango.FontDescription('IBM Plex Sans SemiBold 10'))
        caption.set_text(country,-1)
        cw, ch = caption.get_pixel_size()
        half = max(61, max(w,cw)/2+19)
        cr.new_path()
        cr.push_group()
        for cx, cy, a in [(half-18,-18,-pi/2),(half-18,18,0),(-half+18,18,pi/2),(-half+18,-18,pi)]:
            cr.arc(cx,cy,18,a,a+pi/2)
        cr.close_path()
        side = -1 if active else 1
        cr.move_to(side*(23 if active else 46),26)
        cr.line_to(side*62,60)
        cr.line_to(side*(46 if active else 23),24)
        cr.close_path()
        cr.set_source_rgb(*((.79,.72,1) if active else (.96,.93,1)))
        cr.fill()
        cr.move_to(-cw/2,-15-ch/2)
        cr.set_source_rgb(.33,.23,.54)
        PangoCairo.show_layout(cr,caption)
        cr.move_to(-w/2, 8-h/2)
        cr.set_source_rgb(.17,.11,.34)
        PangoCairo.show_layout(cr,layout)
        cr.pop_group_to_source()
        cr.paint_with_alpha(amount)
        cr.restore()
