"""Local account setup. Password widgets are never displayed on review."""
from gi.repository import Gtk
from account import AVATARS, FACES, available_faces, reserved_names, problem
from widgets import box, label


def photo(face, size):
    image = Gtk.Picture.new_for_filename(str(FACES / (face+'.jpg')))
    image.set_content_fit(Gtk.ContentFit.COVER)
    image.set_size_request(size, size)
    # Constrain the natural size of the JPEG, including on small VM displays.
    view = Gtk.Overlay(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
    view.set_size_request(size, size)
    view.set_overflow(Gtk.Overflow.HIDDEN)
    view.add_css_class('portrait')
    view.add_overlay(image)
    return view


class Profile:
    def __init__(self):
        self.faces = available_faces()
        self.avatar = self.faces[0] if self.faces else None
        self.reserved = reserved_names()
        self.username = ''
        self.clear()

    def clear(self):
        self.password = self.repeat = ''
        self.fields = []

    def data(self):
        return dict(username=self.username, password=self.password, avatar=self.avatar)

    def valid(self):
        return (self.avatar in self.faces and not problem(self.username,self.password,self.reserved)
                and self.password == self.repeat)

    def gallery(self, win):
        t = win.tr
        outer = box(gap=18)
        outer.set_size_request(385, -1)
        outer.set_valign(Gtk.Align.CENTER)
        preview = box(gap=0)
        preview.set_halign(Gtk.Align.CENTER)
        preview.add_css_class('portrait-frame')
        outer.append(preview)
        outer.append(label(t('Choose your picture','Wybierz zdjęcie'), 'value', True))
        grid = Gtk.Grid(column_spacing=12, row_spacing=12, halign=Gtk.Align.CENTER)
        outer.append(grid)
        choices = {}

        def select(_, face):
            self.avatar = face
            if preview.get_first_child():
                preview.remove(preview.get_first_child())
            preview.append(photo(face, 190))
            for name, control in choices.items():
                if name == face:
                    control.add_css_class('chosen')
                else:
                    control.remove_css_class('chosen')
                control.update_state([Gtk.AccessibleState.PRESSED], [int(name == face)])

        for i, face in enumerate(self.faces):
            control = Gtk.Button(tooltip_text=AVATARS[face])
            control.update_property([Gtk.AccessibleProperty.LABEL], [AVATARS[face]])
            control.add_css_class('avatar')
            control.set_child(photo(face, 52))
            control.connect('clicked', select, face)
            choices[face] = control
            grid.attach(win.pad.add(control), i % 4, i // 4, 1, 1)
        if self.avatar:
            select(None, self.avatar)
        return outer

    def build(self, win, panel):
        t = win.tr
        panel.append(label(t('Your account', 'Twoje konto'), 'title'))
        panel.append(label(t('You’ll use this account to sign in and manage InfinityOS.',
                             'Tym kontem zalogujesz się do InfinityOS i zarządzisz systemem.'), 'muted'))
        self.fields = []
        for field, caption in [('username',t('Username','Nazwa użytkownika')),
                               ('password',t('Password','Hasło')),
                               ('repeat',t('Confirm password','Powtórz hasło'))]:
            row = box(gap=6)
            row.append(label(caption,'value'))
            entry = (Gtk.Entry(max_length=31) if field == 'username' else
                     Gtk.PasswordEntry(show_peek_icon=True))
            entry.add_css_class('account-entry')
            entry.update_property([Gtk.AccessibleProperty.LABEL], [caption])
            entry.set_text(getattr(self, field))
            entry.connect('changed', self.changed, win, field)
            entry.connect('activate', self.advance, win)
            self.fields.append(entry)
            row.append(win.pad.add(entry))
            panel.append(row)
        self.feedback = label('', 'muted')
        self.feedback.set_max_width_chars(48)
        panel.append(self.feedback)

    def advance(self, widget, win):
        index = self.fields.index(widget)
        if index < 2:
            self.fields[index+1].grab_focus()
        elif self.valid():
            win.navigate(5)

    def changed(self, widget, win, field):
        setattr(self, field, widget.get_text())
        if win.step == 4:
            win.refresh()

    def refresh(self, win):
        t = win.tr
        reason = problem(self.username, self.password, self.reserved)
        if not self.avatar:
            text = t('No profile pictures found. Check the ISO.', 'Brak zdjęć. Sprawdź obraz ISO.')
        elif reason == 'name':
            text = t('Start with a lowercase letter. Use a–z, 0–9, - or _.',
                     'Zacznij małą literą. Użyj a–z, 0–9, - lub _.')
        elif reason == 'reserved':
            text = t('That username is taken. Choose another.', 'Ta nazwa jest zajęta. Wybierz inną.')
        elif reason == 'password':
            text = t('Use 8–128 printable characters for your password.',
                     'Użyj od 8 do 128 znaków drukowalnych w haśle.')
        elif self.password != self.repeat:
            text = t('Passwords don’t match.', 'Hasła nie są zgodne.') if self.repeat else t(
                'Enter your password again.', 'Wpisz ponownie hasło.')
        else:
            text = t('✓  Passwords match', '✓  Hasła są zgodne')
        self.feedback.set_text(text)
        win.next.set_sensitive(self.valid())

    def review(self, win, panel):
        row = box(False, 12)
        row.append(photo(self.avatar, 44))
        name = label(self.username + '   ·   Administrator', 'value')
        name.set_hexpand(True)
        row.append(name)
        panel.append(row)


class PadKeys:
    """Small controller-only keyboard for the three account fields."""
    def __init__(self, field, pad):
        self.field, self.pad = field, pad
        self.pop = Gtk.Popover()
        self.pop.set_parent(field)
        self.pop.connect('closed', self.closed)
        self.cursor = 10
        self.upper = False
        self.grid = Gtk.Grid(column_spacing=3, row_spacing=3, column_homogeneous=True)
        self.pop.set_child(self.grid)
        self.buttons = []
        for i in range(50):
            key = Gtk.Button()
            key.add_css_class('pad-key')
            key.connect('clicked', self.press, i)
            self.grid.attach(key, i % 10, i // 10, 1, 1)
            self.buttons.append(key)
        self.render()
        self.pop.popup()

    def closed(self, *_):
        self.pad.keyboard = None
        self.pop.unparent()

    def render(self):
        letters = 'qwertyuiopasdfghjkl-zxcvbnm_.@'
        digits = '!@#$%^&*()' if self.upper else '1234567890'
        self.keys = list(digits + (letters.upper() if self.upper else letters)) + [
            '⇧','?','+','=','/','[',']','␣','⌫','✓']
        for i, button in enumerate(self.buttons):
            button.set_label(self.keys[i])
            if i == self.cursor:
                button.add_css_class('chosen')
            else:
                button.remove_css_class('chosen')

    def press(self, _, index):
        key = self.keys[index]
        if key == '✓':
            self.pop.popdown()
        elif key == '⇧':
            self.upper = not self.upper
            self.render()
        elif key == '⌫':
            self.field.set_text(self.field.get_text()[:-1])
        else:
            self.field.set_text(self.field.get_text() + (' ' if key == '␣' else key))
        self.field.set_position(-1)

    def input(self, key):
        if key in ('back','next'):
            self.pop.popdown()
        elif key == 'accept':
            self.press(None, self.cursor)
        elif key == 'previous':
            self.press(None, 48)
        else:
            self.cursor = (self.cursor + {'left':-1,'right':1,'up':-10,'down':10}.get(key,0)) % 50
            self.render()
