"""The disk editor is a local preview. Only the final review sends an install request."""
from gi.repository import Gdk, Graphene, Gtk

from layout import GIB, MIB, MIN_GIB, MIN_HOME, capacity, plan, suggested, valid_passphrase, whole_drive
from widgets import box, button, dropdown, label

COLORS = {'keep':'#8190ad', 'boot':'#ffb888', 'root':'#b89aff', 'home':'#68dfce', 'free':'#393945'}


def amount(sectors):
    if 0 < sectors < GIB:
        return f'{sectors / MIB:.0f} MiB'
    return f'{sectors / GIB:.1f}'.removesuffix('.0') + ' GiB'


def segments(disk, choice):
    parts = plan(disk, choice)
    spans = [] if choice['mode'] == 'erase' else [
        (start, size, 'keep') for start, size, _ in disk['kept']]
    spans += [(parts[0]['start'], 3 * GIB, 'boot'), (parts[2]['start'], parts[2]['size'], 'root')]
    if len(parts) == 4:
        spans.append((parts[3]['start'], parts[3]['size'], 'home'))
    return sorted(spans)


class DiskMap(Gtk.Widget):
    def __init__(self, disk):
        super().__init__(hexpand=True, height_request=30)
        self.disk = disk
        self.spans = []
        self.add_css_class('diskmap')
        self.set_overflow(Gtk.Overflow.HIDDEN)

    def do_snapshot(self, snapshot):
        width, height = self.get_width(), self.get_height()
        bounds = Graphene.Rect().init(0, 0, width, height)
        color = Gdk.RGBA()
        color.parse(COLORS['free'])
        snapshot.append_color(color, bounds)
        factor = width / self.disk['sectors']
        for start, size, role in self.spans:
            left = round(start * factor)
            right = round((start + size) * factor)
            color.parse(COLORS[role])
            snapshot.append_color(color, Graphene.Rect().init(left, 0, max(2, right-left-1), height))


class DiskEditor:
    def __init__(self, token, disk):
        self.token, self.disk = token, disk
        self.device = disk.get('device','/dev/vda')
        self.prefix = self.device + ('p' if self.device[-1].isdigit() else '')
        self.title = disk.get('title','VirtIO  ·  /dev/vda')+'  ·  '+amount(disk['sectors'])
        self.can_keep = bool(disk['gaps']) and len(disk['kept']) <= 125
        self.choice = suggested(disk) if self.can_keep else None
        self.custom = dict(self.choice, mode='custom') if self.choice else None
        self.encrypted = False
        self.entries = [Gtk.PasswordEntry(show_peek_icon=True) for _ in range(2)]
        for entry in self.entries:
            entry.connect('changed', self.key_changed)

    def key_changed(self, entry):
        win = self.pad.window
        if self.encrypted and win.step == 3 and win.editor is self:
            self.update_feedback()
            win.refresh()

    def clear_keys(self):
        for field in self.entries:
            field.set_text('')

    def valid(self):
        return bool(self.choice) and (not self.encrypted or (
            valid_passphrase(self.entries[0].get_text()) and
            self.entries[0].get_text() == self.entries[1].get_text()))

    def switch(self, win, mode):
        if self.choice and mode == self.choice['mode']:
            return
        if mode == 'erase':
            self.choice = whole_drive(self.disk)
        elif self.can_keep:
            self.choice = suggested(self.disk) if mode == 'auto' else self.custom
        else:
            return
        win.go(3)
        win.pad.index = ('erase', 'auto', 'custom').index(mode) + int('device' in self.disk)
        win.pad.render()

    def select_gap(self, index):
        start, size = self.disk['gaps'][index]
        self.custom.update(start=start, size=size, home=0)
        self.sync()

    def build(self, win, panel):
        t = win.tr
        self.t = t
        self.pad = win.pad
        heading = box(False)
        title = label(t('Choose a layout', 'Wybierz układ'), 'title')
        title.set_hexpand(True)
        heading.append(title)
        if 'device' in self.disk:
            heading.append(self.pad.add(button(t('Change drive','Zmień dysk'), win.choose_drive)))
        panel_title = label(self.title, 'value')
        panel_title.set_max_width_chars(83)
        panel.append(heading)
        panel.append(panel_title)
        modes = box(False, 16)
        modes.set_homogeneous(True)
        for key, icon, name, desc in [
            ('erase', 'drive-harddisk-symbolic',
             t('Format drive and install only InfinityOS','Sformatuj dysk i zainstaluj tylko InfinityOS'),
             t('Delete all partitions, files and operating systems on this drive.',
               'Usuń wszystkie partycje, pliki i systemy operacyjne z tego dysku.')),
            ('auto', 'starred-symbolic', t('Automatic','Automatycznie'),
             t('Use the largest free space','Użyj największego wolnego obszaru')),
            ('custom', 'preferences-system-symbolic', t('Custom layout','Własny układ'),
             t('Pick a space and set sizes','Wybierz obszar i rozmiary'))]:
            control = Gtk.Button()
            control.add_css_class('mode')
            selected = bool(self.choice and self.choice['mode'] == key)
            if key == 'erase':
                control.add_css_class('erase')
            else:
                control.set_sensitive(self.can_keep)
            if selected:
                control.add_css_class('selected')
            row = box(False, 14)
            row.append(Gtk.Image(icon_name=icon, pixel_size=23))
            words = box(gap=3)
            words.set_hexpand(True)
            for text, style in [(name,'mode-title'),(desc,'mode-detail')]:
                caption = label(text, style)
                if key == 'erase':
                    caption.set_max_width_chars(78)
                words.append(caption)
            row.append(words)
            row.append(Gtk.Image(icon_name='object-select-symbolic' if selected else None, pixel_size=18))
            control.set_child(row)
            control.connect('clicked', lambda _, k=key: self.switch(win, k))
            control.update_state([Gtk.AccessibleState.PRESSED], [int(selected)])
            (panel if key == "erase" else modes).append(self.pad.add(control))
        panel.append(modes)
        if self.choice is None:
            notice = label(t('No suitable free space. Select Format drive only if you want to erase everything.',
                             'Brak wolnego miejsca. Wybierz formatowanie tylko wtedy, gdy chcesz usunąć wszystko.'), 'warning')
            notice.set_max_width_chars(85)
            panel.append(notice)
            return
        if self.choice['mode'] == 'custom':
            self.controls(panel)
        self.chart = DiskMap(self.disk)
        self.legend = box(False, 22)
        panel.append(self.chart)
        panel.append(self.legend)
        self.note = label('', 'muted')
        self.note.set_max_width_chars(92)
        panel.append(self.note)
        self.encryption_controls(win, panel)
        self.sync()

    def encryption_controls(self, win, panel):
        t = win.tr
        card = box(gap=8)
        card.add_css_class('encryption')
        panel.append(card)
        heading = box(False, 10)
        card.append(heading)
        self.encrypt_check = Gtk.CheckButton(
            label=t('Encrypt InfinityOS and my files', 'Zaszyfruj InfinityOS i moje pliki'),
            active=self.encrypted, hexpand=True)
        heading.append(self.pad.add(self.encrypt_check))
        heading.append(Gtk.Image(icon_name='changes-prevent-symbolic', pixel_size=20))
        fields = box(False, 14)
        fields.set_homogeneous(True)
        card.append(fields)
        self.feedback = label('', 'muted')
        self.feedback.set_max_width_chars(92)
        card.append(self.feedback)
        warning = label(t('Keep this passphrase safe. Losing it can lock you out of your files.',
                          'Zachowaj to hasło. Jeśli je utracisz, możesz stracić dostęp do plików.'), 'key-warning')
        warning.set_max_width_chars(90)
        card.append(warning)

        for entry, name in zip(self.entries, (t('Disk passphrase','Hasło dysku'),
                                               t('Confirm passphrase','Powtórz hasło dysku'))):
            # Keep the masked GTK buffers when rebuilding the same drive's editor.
            if entry.get_parent():
                entry.get_parent().remove(entry)
            entry.add_css_class('account-entry')
            entry.update_property([Gtk.AccessibleProperty.LABEL], [name])
            column = box(gap=4)
            column.append(label(name, 'value'))
            column.append(self.pad.add(entry))
            fields.append(column)

        def toggle(widget, initial=False):
            self.encrypted = widget.get_active()
            fields.set_visible(self.encrypted)
            fields.set_sensitive(self.encrypted)
            warning.set_visible(self.encrypted)
            if self.encrypted:
                card.add_css_class('protected')
            else:
                card.remove_css_class('protected')
                self.clear_keys()
            self.update_feedback()
            if not initial:
                self.sync()
                win.refresh()
                if self.encrypted:
                    self.entries[0].grab_focus()
                    # Wait for the expanded card to be allocated before scrolling.
                    def reveal(widget, clock):
                        if widget.get_height() == 0:
                            return True
                        adjustment = win.scroll.get_vadjustment()
                        adjustment.set_value(adjustment.get_upper() - adjustment.get_page_size())
                        return False
                    fields.add_tick_callback(reveal)

        self.encrypt_check.connect('toggled', toggle)
        toggle(self.encrypt_check, initial=True)

    def update_feedback(self):
        t = self.t
        if not self.encrypted:
            message = t('Require a disk passphrase at startup. EFI and /boot stay unencrypted.',
                        'Wymagaj hasła dysku przy starcie. EFI i /boot pozostaną bez szyfrowania.')
        elif not valid_passphrase(self.entries[0].get_text()):
            message = t('Use 8–128 printable ASCII characters. Startup uses the US keyboard layout.',
                        'Użyj 8–128 drukowalnych znaków ASCII. Przy starcie działa układ klawiatury USA.')
        elif not self.valid():
            message = t('Enter the same disk passphrase in both fields.',
                        'Wpisz to samo hasło dysku w obu polach.')
        else:
            message = t('✓  Passphrases match. Unlock at startup using the US keyboard layout.',
                        '✓  Hasła są zgodne. Przy starcie użyj układu klawiatury USA.')
        self.feedback.set_text(message)

    def controls(self, panel):
        t = self.t
        form = box(gap=10)
        panel.append(form)
        gaps = self.disk['gaps']
        if len(gaps) > 1:
            row = box(False)
            caption = label(t('Free space', 'Wolne miejsce'), 'value')
            caption.set_hexpand(True)
            row.append(caption)
            names = []
            for start, size in gaps:
                prior = [n for s, length, n in self.disk['kept'] if s+length <= start]
                where = (t('After partition {number}', 'Za partycją {number}').format(number=prior[-1]) if prior
                         else t('Start of disk','Początek dysku'))
                names.append(where + '   ·   ' + amount(size))
            current = next(i for i,g in enumerate(gaps) if g[0] == self.choice['start'])
            area = dropdown(names, names[current], lambda name: self.select_gap(names.index(name)))
            area.update_property([Gtk.AccessibleProperty.LABEL], [caption.get_text()])
            row.append(self.pad.add(area))
            form.append(row)
        self.size, self.size_text = self.slider(form, t('InfinityOS space','Miejsce na InfinityOS'))
        self.separate = Gtk.CheckButton(label=t('Separate partition for my files (/home)',
                                               'Osobna partycja na moje pliki (/home)'))
        form.append(self.pad.add(self.separate))
        self.home, self.home_text = self.slider(form, t('My files','Moje pliki'))
        self.size.connect('value-changed', self.change_size)
        self.home.connect('value-changed', self.change_home)
        self.separate.connect('toggled', self.split)

    def slider(self, parent, name):
        row = box(False, 16)
        caption = label(name, 'value')
        caption.set_size_request(200, -1)
        row.append(caption)
        slider = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 1)
        slider.set_hexpand(True)
        slider.set_draw_value(False)
        slider.set_round_digits(0)
        slider.update_property([Gtk.AccessibleProperty.LABEL], [name])
        row.append(self.pad.add(slider))
        value = label('', 'hint')
        value.set_size_request(110, -1)
        value.set_xalign(1)
        row.append(value)
        parent.append(row)
        return slider, value

    def change_size(self, slider):
        if not self.syncing:
            n = int(slider.get_value())
            self.custom['size'] = self.gap[1] if n == capacity(self.gap) else n * GIB
            self.custom['home'] = min(self.custom['home'], (n - MIN_GIB) * GIB)
            self.sync()

    def change_home(self, slider):
        if not self.syncing:
            self.custom['home'] = int(slider.get_value()) * GIB
            self.sync()

    def split(self, check):
        if not self.syncing:
            self.custom['home'] = (min(self.chosen - MIN_GIB, max(MIN_HOME, self.chosen // 3)) * GIB if check.get_active() else 0)
            self.sync()

    @staticmethod
    def configure(slider, low, high, value):
        slider.set_range(low, max(low + 1, high))
        slider.set_value(value)
        slider.set_sensitive(high > low)

    def sync(self):
        t = self.t
        c = self.choice
        self.chart.spans = segments(self.disk, c)
        self.chart.queue_draw()
        self.chart.set_tooltip_text(self.details())
        if c['mode'] == 'custom':
            self.syncing = True
            self.gap = next(g for g in self.disk['gaps'] if g[0] == c['start'])
            self.chosen = capacity((c['start'], c['size']))
            self.configure(self.size, MIN_GIB + (MIN_HOME if c['home'] else 0),
                           capacity(self.gap), self.chosen)
            self.size_text.set_text(amount(c['size']))
            self.separate.set_active(bool(c['home']))
            self.separate.set_sensitive(self.chosen >= MIN_GIB + MIN_HOME and len(self.disk['kept']) <= 124)
            self.home.get_parent().set_visible(bool(c['home']))
            if c['home']:
                self.configure(self.home, MIN_HOME, self.chosen - MIN_GIB, c['home'] // GIB)
                self.home_text.set_text(amount(c['home']))
            self.syncing = False
        while self.legend.get_first_child():
            self.legend.remove(self.legend.get_first_child())
        used = sum(span[1] for span in self.chart.spans)
        names = dict(keep=t('Kept','Zachowane'), boot=t('Startup','Rozruch'), root=t('System','System'),
                     home=t('My files','Pliki'), free=t('Free','Wolne'))
        for role, name in names.items():
            total = (self.disk['sectors'] - used if role == 'free' else
                     sum(size for _, size, key in self.chart.spans if key == role))
            if total <= 0 or role == 'free' and total <= 2 * MIB:
                continue
            row = box(False, 7)
            dot = label('●')
            dot.set_markup(f'<span foreground="{COLORS[role]}">●</span>')
            row.append(dot)
            if self.encrypted and role in ('root', 'home'):
                row.append(Gtk.Image(icon_name='changes-prevent-symbolic', pixel_size=15))
            row.append(label(name+'  '+amount(total), 'key'))
            self.legend.append(row)
        count = len(self.disk['kept'])
        if c['mode'] == 'erase':
            self.note.add_css_class('warning')
            self.note.set_text(t('Everything on {device} will be erased. This cannot be undone.',
                                 'Wszystkie dane na {device} zostaną usunięte. Tej operacji nie można cofnąć.').format(device=self.device))
            return
        if count:
            note = t('{count} existing partitions stay unchanged. Only unallocated space will be used.',
                     'Zachowane partycje: {count}. Użyjemy tylko nieprzydzielonego miejsca.').format(count=count)
            if count == 1:
                note = t('The existing partition stays unchanged. Only unallocated space will be used.',
                         'Istniejąca partycja pozostanie bez zmian. Użyjemy tylko nieprzydzielonego miejsca.')
        else:
            note = t('This disk has no partitions. We’ll create the startup partitions for you.',
                     'Na dysku nie ma partycji. Utworzymy partycje rozruchowe.')
        if not c['home']:
            note += t(' System and files share space.', ' System i pliki dzielą miejsce.')
        self.note.set_text(note)

    def details(self):
        names = {'EFI':'/boot/efi', 'Boot':'/boot', 'System':'/', 'Home':'/home'}
        action = self.t('Delete','Usuń') if self.choice['mode'] == 'erase' else self.t('Keep','Zachowaj')
        entries = [(start, f'{self.prefix}{number}   ·   {amount(size)}   ·   '+action)
                   for start, size, number in self.disk['kept']]
        for p in plan(self.disk, self.choice):
            entries.append((p['start'], names[p['role']]+'   ·   '+amount(p['size'])+'   ·   '+self.t('Create','Utwórz')))
        return '\n'.join(text for _, text in sorted(entries))

    def review(self, win, panel):
        t = win.tr
        c = self.choice
        parts = plan(self.disk, c)
        panel.append(label(self.title, 'hint'))
        chart = DiskMap(self.disk)
        chart.spans = segments(self.disk, c)
        chart.set_tooltip_text(self.details())
        panel.append(chart)
        mode = t('Automatic','Automatycznie') if c['mode']=='auto' else t('Custom layout','Własny układ')
        region = amount(c['size']) + t(' at ', ' od ') + amount(c['start'])
        if c['mode'] == 'erase':
            panel.append(label(t('Format drive and install only InfinityOS',
                                 'Sformatuj dysk i zainstaluj tylko InfinityOS'), 'value'))
        else:
            panel.append(label(mode+'   ·   '+region, 'value'))
        sizes = 'EFI 1 GiB   ·   /boot 2 GiB   ·   / '+amount(parts[2]['size'])
        if c['home']:
            sizes += '   ·   /home '+amount(c['home'])
        panel.append(label(sizes, 'muted'))
        if self.encrypted:
            panel.append(label(t('LUKS2 · System and files encrypted. EFI and /boot remain unencrypted.',
                                 'LUKS2 · System i pliki zaszyfrowane. EFI i /boot bez szyfrowania.'), 'hint'))
        else:
            panel.append(label(t('Disk encryption off', 'Dysk bez szyfrowania'), 'muted'))
        notice = t('New partitions will be formatted. This cannot be undone.',
                   'Nowe partycje zostaną sformatowane. Tej operacji nie można cofnąć.')
        if c['mode'] == 'erase':
            notice = t('All files, partitions and operating systems on {device} will be deleted permanently.',
                       'Wszystkie pliki, partycje i systemy na {device} zostaną trwale usunięte.').format(device=self.device)
        elif self.disk['kept']:
            notice += t(' Existing partitions will be kept.', ' Zachowamy istniejące partycje.')
        panel.append(label(notice, 'warning'))
