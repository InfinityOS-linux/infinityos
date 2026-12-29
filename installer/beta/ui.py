"""Fullscreen live-session wizard. Runs without privileges."""
import json
import math
from pathlib import Path
import platform
import socket
import subprocess
import sys
import threading

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Gsk', '4.0')
gi.require_version('Gdk', '4.0')
gi.require_version('Graphene', '1.0')
gi.require_version('GdkPixbuf', '2.0')
from gi.repository import Gdk, Gsk, Graphene, GdkPixbuf, Gio, GLib, Gtk

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
BETA = 'PC Beta' if (HERE/'pc-beta').is_file() else 'VM Beta'
from pad import Gamepad
from locale_data import LANGUAGES, KEYS, zones


try:
    from globe import Globe
except ImportError:
    # Live images without the PyGObject Cairo bridge still have the static art.
    Globe = None

from widgets import box, label, button, dropdown
from disk_view import DiskEditor
from profile_view import Profile


class Canvas(Gtk.Widget):
    """Fit a full wizard page into a small virtual display, including hit targets."""
    def __init__(self, content):
        super().__init__()
        content.set_parent(self)

    def do_measure(self, orientation, for_size):
        return 0, 0, -1, -1

    def do_size_allocate(self, width, height, baseline):
        # GTK maps pointer events through this transform too. Keep vertical
        # scrolling available on unusually short displays.
        scale = max(.62, min(1., width / 980, height / 720))
        transform = Gsk.Transform.new().scale(scale, scale)
        self.get_first_child().allocate(math.floor(width / scale), math.floor(height / scale),
                                        -1, transform)


class Reveal(Gtk.Box):
    """Move the contents at paint time without reflowing the page on each frame."""
    def __init__(self, child, delay, duration, distance, zoom):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.append(child)
        self.delay, self.duration = delay, duration
        self.distance, self.zoom = distance, zoom
        self.ease_in = Globe is not None and isinstance(child, Globe)
        self.update(0)

    def update(self, elapsed):
        t = min(1., max(0., (elapsed - self.delay) / self.duration))
        if self.ease_in:
            # Start the language illustration at rest, including opacity.
            self.remaining = 1 - t*t*(3-2*t)
            self.set_opacity(1 - self.remaining)
        else:
            self.remaining = (1 - t) ** 3
            self.set_opacity(1 - (1 - t) ** 2)
        self.queue_draw()
        return t < 1

    def do_snapshot(self, snapshot):
        scale = self.remaining * self.zoom
        snapshot.save()
        snapshot.translate(Graphene.Point().init(self.get_width() * scale / 2,
                           self.get_height() * scale / 2 + self.distance * self.remaining))
        snapshot.scale(1 - scale, 1 - scale)
        Gtk.Box.do_snapshot(self, snapshot)
        snapshot.restore()


def picture(file, width, height):
    pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(file), width, height, True)
    image = Gtk.Picture.new_for_paintable(Gdk.Texture.new_for_pixbuf(pixbuf))
    image.set_size_request(width, height)
    image.set_halign(Gtk.Align.CENTER)
    image.set_valign(Gtk.Align.CENTER)
    image.set_content_fit(Gtk.ContentFit.CONTAIN)
    frame = Gtk.Fixed(halign=Gtk.Align.CENTER)
    frame.put(image, 0, 0)
    return frame


class Wizard(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title='InfinityOS Installer · '+BETA)
        self.add_css_class('chroma')
        css = Gtk.CssProvider()
        css.load_from_path(str(HERE/'style.css'))
        Gtk.StyleContext.add_provider_for_display(self.get_display(), css, 801)
        self.fullscreen()
        self.version = platform.freedesktop_os_release().get('INFINITYOS_VERSION_ID','')
        self.lang, self.key, self.zone = 'English (US)', 'us', 'America/New_York'
        self.extra = True
        self.suggestion = ''
        self.editing = False
        self.lookup = None
        self.busy = False
        self.status = {'phase':'Connecting to installer'}
        self.step = self.tick = 0
        self.globe = None
        self.editor = None
        self.profile = Profile()
        self.erase_check = None
        # GNOME may automatically suppress GTK animations on software-rendered VMs.
        # Honour a user's explicit reduced-motion setting even there.
        pref = Gio.Settings.new('org.gnome.desktop.interface').get_user_value('enable-animations')
        self.motion = pref is None or pref.get_boolean()
        frame = box(gap=0)
        canvas = Canvas(frame)
        self.set_child(canvas)
        self.connect('destroy', lambda *_: frame.unparent())
        self.bar = Gtk.CenterBox()
        self.bar.add_css_class('bar')
        frame.append(self.bar)
        self.scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        frame.append(self.scroll)
        hint = label('', 'pad-hint', True)
        hint.set_visible(False)
        frame.append(hint)
        self.pad = Gamepad(self, hint)
        self.go(1)
        self.poll()
        GLib.timeout_add_seconds(1, self.poll)

    def tr(self, en, pl):
        return pl if self.lang == 'Polski' else en

    def header(self):
        t = self.tr
        step = min(5, self.step)
        brand = box(False, 10)
        brand.append(label('InfinityOS', 'brand'))
        brand.append(label(BETA, 'tag'))
        self.bar.set_start_widget(brand)
        tracker = box(False, 10)
        names = [t('Welcome','Start'), t('Language','Język'), t('Disk','Dysk'), t('Account','Konto'), t('Install','Instalacja')]
        for i, name in enumerate(names, 1):
            if i > 1:
                line = Gtk.Box(valign=Gtk.Align.CENTER)
                line.add_css_class('passed' if i <= step else 'line')
                tracker.append(line)
            number = label('✓' if i < step else str(i), 'number', True)
            number.add_css_class('current' if i == step else 'done' if i < step else 'future')
            tracker.append(number)
            tracker.append(label(name, 'active' if i == step else 'caption'))
        self.bar.set_center_widget(tracker if self.step <= 5 else None)
        close = Gtk.Button(icon_name='window-close-symbolic', tooltip_text=t('Return to desktop','Wróć do pulpitu'))
        close.add_css_class('close')
        close.connect('clicked', lambda _: self.close())
        self.bar.set_end_widget(close if self.step <= 5 else None)

    def animate(self, fn):
        if self.tick:
            self.remove_tick_callback(self.tick)
        start = None

        def frame(widget, clock):
            nonlocal start
            if start is None:
                start = clock.get_frame_time()
            elapsed = (clock.get_frame_time() - start) / 1000
            if fn(elapsed):
                return True
            return False
        self.tick = self.add_tick_callback(frame)

    def navigate(self, step):
        if not self.motion:
            self.go(step)
            return
        self.scroll.set_sensitive(False)
        def fade(ms):
            if ms < 150:
                self.scroll.set_opacity(1 - (ms / 150) ** 2)
                return True
            self.tick = 0
            self.go(step)
            return False
        self.animate(fade)

    def go(self, step):
        if step == 5 and not self.profile.valid():
            step = 4
        if step in (4,5) and (not self.editor or not self.editor.choice or self.status['phase'] != 'ready'
                          or self.editor.token != self.status.get('token')):
            step = 3
        if self.lookup:
            self.lookup.cancel()
            self.lookup = None
        if self.tick:
            self.remove_tick_callback(self.tick)
            self.tick = 0
        old, self.step = self.step, step
        self.erase_check = None
        if step > 5:
            self.profile.clear()
        t = self.tr
        self.pad.reset(old != step)
        self.header()
        self.scroll.set_opacity(1)
        self.scroll.set_sensitive(True)
        self.scroll.get_vadjustment().set_value(0)
        wrap = box(False, 32)
        wrap.set_valign(Gtk.Align.CENTER)
        wrap.set_halign(Gtk.Align.CENTER)
        wrap.set_margin_top(16)
        wrap.set_margin_bottom(28 if step in (3, 4, 5) else 72)
        self.scroll.set_child(wrap)
        reveals = []

        def show(parent, child, delay=0, duration=690, distance=24, zoom=0):
            if old != step and self.motion:
                child = Reveal(child, delay, duration, distance if step > old else -distance, zoom)
                reveals.append(child)
            parent.append(child)

        if step == 1:
            panel = box(gap=8)
            wrap.append(panel)
            logo = picture('/usr/share/icons/hicolor/scalable/apps/infinityos-logo.svg', 380, 214)
            show(panel, logo, 0, 1550, 14, .26)
            name = 'InfinityOS ' + self.version + (' Chroma' if self.version == '2.1' else '')
            show(panel, label(t('Hi, welcome to','Witaj w'), 'greeting', True), 250, 950)
            show(panel, label(name, 'hero', True), 430, 1100, 32)
            show(panel, label(t('We’ll help you install InfinityOS. To begin, press Next.',
                                'Pomożemy Ci zainstalować InfinityOS. Aby rozpocząć, kliknij Dalej.'), 'subtitle', True),
                 720, 960)
            start = button(t('Next    →','Dalej    →'), lambda:self.navigate(2), 'primary')
            start.set_halign(Gtk.Align.CENTER)
            start.set_margin_top(26)
            show(panel, self.pad.add(start), 960, 910, 18)
        else:
            if step == 4:
                gallery = self.profile.gallery(self)
                show(wrap, gallery, 0, 780, 18, .07)
            elif step != 3:
                illustration = box(gap=0)
                illustration.set_valign(Gtk.Align.CENTER)
                if step == 2 and Globe:
                    # regional() rebuilds the form as options change. Keep the
                    # current pose and frame clock even during rapid selections.
                    if self.globe is None or old != step:
                        self.globe = Globe()
                    parent = self.globe.get_parent()
                    if parent is not None:
                        parent.remove(self.globe)
                    self.globe.select(LANGUAGES[self.lang][0], self.motion)
                    art = self.globe
                else:
                    name = 'language' if step == 2 else 'disk' if step == 6 or self.status['phase']=='failed' else 'review'
                    art = picture(HERE/(name+'.svg'), 440, 420)
                if art is self.globe:
                    show(illustration, art, 0, 1160, 10, .075)
                else:
                    show(illustration, art, 0, 840, 18, .10)
                wrap.append(illustration)
            content = box(gap=0)
            content.set_valign(Gtk.Align.CENTER)
            content.set_size_request(810 if step == 3 else 438, -1)
            wrap.append(content)
            panel = box(gap=12 if step == 5 else 16)
            show(content, panel, 70)
            if step == 2:
                self.regional(panel)
            elif step == 3:
                self.disk_token = self.status.get('token')
                if self.status['phase'] == 'select':
                    self.editor = None
                    self.pad.choice = None
                    panel.append(label(t('Choose a drive', 'Wybierz dysk'), 'title'))
                    hint = label(t('Back up your files first. Check the drive name, size and serial number.',
                                   'Zrób kopię zapasową. Sprawdź nazwę, rozmiar i numer seryjny dysku.'), 'muted')
                    hint.set_max_width_chars(80)
                    panel.append(hint)
                    for drive in self.status['drives']:
                        title = drive['title'] + f"   ·   {drive['gib']:g} GiB"
                        ctl = button(title, lambda key=drive['key']: self.choose_drive(key), 'mode')
                        panel.append(self.pad.add(ctl))
                    panel.append(label(t('Only eligible internal SATA and NVMe drives are shown.',
                                         'Wyświetlamy tylko obsługiwane dyski wewnętrzne SATA i NVMe.'), 'hint'))
                elif self.status['phase'] == 'ready':
                    if not self.editor or self.editor.token != self.disk_token:
                        self.editor = DiskEditor(self.disk_token, self.status['disk'])
                    self.editor.build(self, panel)
                else:
                    panel.append(label(t('Choose a layout', 'Wybierz układ'), 'title'))
                    self.info = label('', 'hint')
                    self.info.set_max_width_chars(74)
                    panel.append(self.info)
            elif step == 4:
                self.profile.build(self, panel)
            elif step == 5:
                self.token = self.status.get('token')
                self.arm_at = GLib.get_monotonic_time()+600000
                GLib.timeout_add(630,self.refresh)
                panel.append(label(t('Ready to install?', 'Zainstalować?'), 'title'))
                self.reviewed = dict(self.editor.choice)
                self.editor.review(self, panel)
                panel.append(label(self.lang + (' + English (US)' if self.secondary() else ''), 'subtitle'))
                panel.append(label(KEYS[self.key]+'   ·   '+self.zone.replace('_',' '), 'muted'))
                self.profile.review(self, panel)
                panel.append(label(t('Disk encryption off', 'Dysk bez szyfrowania'), 'muted'))
                if self.reviewed['mode'] == 'erase':
                    device = self.editor.device
                    self.erase_check = Gtk.CheckButton(label=t(f'Erase everything on {device}',
                                                               f'Usuń wszystko z dysku {device}'))
                    self.erase_check.connect('toggled', lambda _: self.refresh())
                    panel.append(self.erase_check)
            elif step == 6:
                panel.append(label(t('Installing InfinityOS','Instalowanie InfinityOS'), 'title'))
                self.progress = Gtk.ProgressBar()
                def pulse():
                    if self.step != 6:
                        return False
                    if self.motion:
                        self.progress.pulse()
                    return True
                self.progress.set_visible(self.motion)
                GLib.timeout_add(90, pulse)
                panel.append(self.progress)
                self.info = label('', 'muted')
                panel.append(self.info)
                panel.append(label(t('Keep the power and installation media connected.',
                                     'Nie odłączaj zasilania ani nośnika instalacyjnego.')))
            else:
                success = self.status['phase'] == 'done'
                panel.append(label(t('InfinityOS is ready','InfinityOS jest gotowy') if success else
                                   t('Installation stopped','Instalacja zatrzymana'), 'title'))
                if success:
                    panel.append(label(t('Shut down, remove the installation media and start InfinityOS.',
                                         'Wyłącz komputer, usuń nośnik instalacyjny i uruchom InfinityOS.')))
                    panel.append(button(t('Shut down','Wyłącz'),lambda: subprocess.Popen(['systemctl','poweroff']), 'primary'))
                else:
                    panel.append(label(self.status.get('message',''), 'warning'))
                    panel.append(label('/run/chroma-beta/install.log','muted'))
                    panel.append(button(t('Return to desktop','Wróć do pulpitu'),self.close))
            if step <= 5:
                row = box(False)
                row.set_margin_top(26)
                back = button(t('←   Back','←   Wstecz'),lambda:self.navigate(step-1))
                row.append(back)
                row.append(Gtk.Box(hexpand=True))
                self.next = button(t('Install InfinityOS','Zainstaluj InfinityOS') if step==5 else
                                   t('Review   →','Podsumowanie   →') if step==4 else t('Next   →','Dalej   →'),
                                   self.commit if step==5 else lambda:self.navigate(step+1), 'primary')
                # Review always starts on Back. No carried-over press can install.
                self.pad.add(back)
                if self.erase_check:
                    self.next.set_label(t('Erase and install', 'Wymaż i zainstaluj'))
                    self.next.add_css_class('destructive')
                    self.pad.add(self.erase_check)
                self.pad.add(self.next)
                if step == 3:
                    choosing = self.status['phase'] == 'select'
                    self.next.set_visible(not choosing)
                    self.pad.index = 0 if choosing or (self.editor and not self.editor.choice) else len(self.pad.items) - 1
                elif step == 4:
                    self.pad.index = len(self.profile.faces)
                row.append(self.next)
                show(content, row, 160, 620, 16)

        if step == 7:
            self.pad.add(panel.get_last_child())
        self.pad.render()
        if reveals:
            def enter(ms):
                pending = [item.update(ms) for item in reveals]
                if any(pending):
                    return True
                self.tick = 0
                return False
            self.animate(enter)
        self.refresh()

    def secondary(self):
        return self.extra and not self.lang.startswith('English')

    def regional(self, panel):
        t = self.tr
        panel.append(label(t('Your language','Twój język'), 'title'))
        language = dropdown(LANGUAGES, self.lang, self.language)
        language.add_css_class('language')
        language.update_property([Gtk.AccessibleProperty.LABEL], [t('Language','Język')])
        panel.append(self.pad.add(language))
        region = box(False, 6)
        locate = Gtk.MenuButton(label=t('Use my location','Użyj lokalizacji'))
        locate.add_css_class('location')
        pop = Gtk.Popover()
        consent = box()
        prompt = label(t('Use your approximate location once? GNOME may contact a network location service.',
                         'Użyć przybliżonej lokalizacji jeden raz? GNOME może połączyć się z usługą sieciową.'),'muted')
        prompt.set_max_width_chars(32)
        consent.append(prompt)
        consent.append(button(t('Allow once','Zezwól raz'),self.detect,'primary'))
        pop.set_child(consent)
        locate.set_popover(pop)
        region.append(Gtk.Image(icon_name='find-location-symbolic'))
        self.pad.popover = pop
        region.append(self.pad.add(locate))
        if self.suggestion:
            region.append(label(self.suggestion, 'muted'))
        panel.append(region)
        panel.append(Gtk.Separator())
        settings = box(gap=10)
        panel.append(settings)

        def field(icon, name, value, options, fn):
            row = box(False, 10)
            row.append(Gtk.Image(icon_name=icon))
            caption = label(name, 'muted')
            caption.set_hexpand(True)
            row.append(caption)
            if self.editing:
                control = dropdown(options, value, fn)
                control.update_property([Gtk.AccessibleProperty.LABEL], [name])
                row.append(self.pad.add(control))
            else:
                row.append(label(value.replace('_', ' ').replace('/', ' / '), 'value'))
            settings.append(row)

        field('input-keyboard-symbolic', t('Keyboard','Klawiatura'), KEYS[self.key], KEYS.values(), self.keyboard)
        field('preferences-system-time-symbolic', t('Time zone','Strefa czasowa'), self.zone,
              sorted(zones()),lambda z:self.manual(zone=z))
        if not self.lang.startswith('English'):
            extra = Gtk.CheckButton(label=t('Also keep English (US)', 'Zachowaj też angielski (USA)'), active=self.extra)
            extra.connect('toggled',lambda w:setattr(self,'extra',w.get_active()))
            settings.append(self.pad.add(extra))
        adjust = button(t('Done','Gotowe') if self.editing else t('Change settings','Zmień ustawienia'),
                        lambda:self.manual(editing=not self.editing), 'adjust')
        adjust.set_halign(Gtk.Align.START)
        settings.append(self.pad.add(adjust))

    def manual(self, **kw):
        for k,v in kw.items():
            setattr(self,k,v)
        self.suggestion = ''
        self.go(2)

    def language(self, name):
        self.lang = name
        self.manual(key=LANGUAGES[name][1],zone=LANGUAGES[name][2])

    def keyboard(self, name):
        self.manual(key=next(k for k,v in KEYS.items() if v==name))

    def detect(self):
        self.suggestion = self.tr('Looking for your region…','Wykrywanie regionu…')
        self.go(2)
        cancel = self.lookup = Gio.Cancellable()
        def finish(city=None):
            if self.lookup is not cancel:
                return False
            cancel.cancel()
            if city:
                for name, (_,key,tz,countries) in LANGUAGES.items():
                    if city.get_country() in countries.split():
                        self.lang, self.key = name, key
                        self.zone = city.get_timezone_str() if city.get_timezone_str() in zones() else tz
                        self.suggestion = self.tr('Region detected','Wykryto region')
                        break
                else:
                    city = None
            if not city:
                self.suggestion = self.tr('Location unavailable','Brak lokalizacji')
            self.go(2)
            return False
        def locate():
            try:
                gi.require_version('Geoclue','2.0')
                gi.require_version('GWeather','4.0')
                from gi.repository import Geoclue, GWeather
                geo = Geoclue.Simple.new_sync('org.fedoraproject.welcome-screen',Geoclue.AccuracyLevel.COUNTRY,cancel)
                loc = geo.get_location()
                city = GWeather.Location.get_world().find_nearest_city(loc.get_latitude(),loc.get_longitude())
                GLib.idle_add(finish,city)
            except Exception:
                GLib.idle_add(finish)
        threading.Thread(target=locate,daemon=True).start()
        GLib.timeout_add_seconds(8,finish)

    def refresh(self):
        phase = self.status['phase']
        if self.step == 3:
            if self.disk_token != self.status.get('token'):
                self.go(3)
                return
            self.next.set_sensitive(phase == 'ready' and bool(self.editor.choice))
            if phase not in ('ready','select'):
                info = self.status.get('message', phase)
                if 'progress' in self.status:
                    info = self.tr('Checking installation files','Sprawdzanie plików') + f" · {self.status['progress']:.0%}"
                self.info.set_text(info)
        if self.step == 4:
            self.profile.refresh(self)
        if self.step == 5:
            self.next.set_sensitive(self.confirmed() and phase=='ready' and self.token==self.status.get('token') and GLib.get_monotonic_time() >= self.arm_at)
        if self.step == 6:
            polish = {'Creating account':'Tworzenie konta',
                      'Preparing disk':'Przygotowywanie dysku',
                      'Installing system files':'Instalowanie plików systemowych',
                      'Configuring language and startup':'Konfiguracja języka i rozruchu',
                      'Checking the installed system':'Sprawdzanie instalacji'}
            self.info.set_text(self.tr(phase,polish.get(phase,phase)))

    def confirmed(self):
        return self.profile.valid() and (self.reviewed['mode'] != 'erase' or
                                         bool(self.erase_check and self.erase_check.get_active()))

    def commit(self):
        if (self.step != 5 or not self.confirmed() or self.status['phase'] != 'ready' or self.token != self.status.get('token')
                or GLib.get_monotonic_time() < self.arm_at or not self.scroll.get_sensitive()):
            return False
        if self.busy:
            GLib.timeout_add(80, self.commit)
        else:
            self.next.set_sensitive(False)
            self.send(dict(op='install',token=self.token,layout=self.reviewed,
                           erase_confirmed=bool(self.erase_check and self.erase_check.get_active()),
                           account=self.profile.data(),lang=self.lang,key=self.key,zone=self.zone,extra=self.extra))

    def choose_drive(self, key=None):
        if self.busy or self.step != 3:
            return
        self.send(dict(op='drives' if key is None else 'select', key=key, token=self.disk_token))

    def send(self, data):
        self.busy = True
        def receive(value):
            self.busy = False
            self.status = value
            phase = value['phase']
            if phase in ('done','failed'):
                if self.step!=7:
                    self.go(7)
            elif phase not in ('select','ready','blocked','Checking installation files'):
                if self.step!=6:
                    self.go(6)
            elif self.step in (4,5) and value.get('token') != self.editor.token:
                self.go(3)
            self.refresh()
            return False
        def worker():
            try:
                with socket.socket(socket.AF_UNIX) as client:
                    client.settimeout(2)
                    client.connect('/run/chroma-beta/installer')
                    client.sendall(json.dumps(data).encode()+b'\n')
                    value=json.loads(client.makefile('rb').readline(32768))
            except (OSError,ValueError):
                value=dict(phase='blocked',message='Installer unavailable. Start the Chroma beta ISO again.')
            GLib.idle_add(receive,value)
        threading.Thread(target=worker,daemon=True).start()

    def poll(self):
        if not self.busy and self.step!=7:
            self.send(dict(op='status'))
        return True


def activate(app):
    (app.get_active_window() or Wizard(app)).present()


if __name__ == '__main__':
    app = Gtk.Application(application_id='eu.infinityos.Chroma')
    app.connect('activate',activate)
    app.run()
