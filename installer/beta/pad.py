"""Live installer gamepad navigation using InfinityOS's SDL3 GameHub reader."""
import sys
import time
from gi.repository import GLib, Gtk


class Gamepad:
    def __init__(self, window, hint):
        self.window, self.hint = window, hint
        self.pad = None
        self.keyboard = None
        self.choice = None
        self.index = 0
        self.items = []
        self.popover = None
        GLib.idle_add(self.connect)

    def connect(self):
        sys.path.append('/usr/libexec/infinityos-game-overlay')
        try:
            import controller
            self.reader = controller
            self.lib = controller.library()
        except (ImportError, OSError, AttributeError) as error:
            print('Gamepad unavailable:', error, file=sys.stderr)
            return False
        GLib.timeout_add(32, self.poll)
        return False

    def poll(self):
        win = self.window
        if not win.get_visible():
            if self.pad:
                self.lib.SDL_CloseGamepad(self.pad)
            self.lib.SDL_Quit()
            return False
        if not win.is_active():
            self.presses = self.reader.Presses()
            return True
        self.lib.SDL_UpdateGamepads()
        if self.pad and not self.lib.SDL_GamepadConnected(self.pad):
            self.lib.SDL_CloseGamepad(self.pad)
            self.pad = None
            self.choice = None
            self.render()
        if not self.pad:
            self.pad = self.reader.first_pad(self.lib)
            if not self.pad:
                return True
            self.presses = self.reader.Presses()
            self.render()
        key = self.presses.step(self.reader.controls(self.lib, self.pad), time.monotonic())
        if key == 'clips' or (key and not win.tick and win.scroll.get_sensitive()):
            self.input(key)
        return True

    def reset(self, changed):
        if self.keyboard:
            self.keyboard.pop.popdown()
        self.items = []
        self.popover = None
        if changed:
            self.choice = None
            self.index = 0

    def add(self, widget):
        self.items.append(widget)
        return widget

    def render(self):
        t = self.window.tr
        self.hint.set_visible(bool(self.pad and self.items))
        if not self.items:
            return
        self.index = min(self.index, len(self.items) - 1)
        for i, widget in enumerate(self.items):
            widget.remove_css_class('pad-focus')
            widget.remove_css_class('pad-edit')
            if self.pad and i == self.index:
                widget.add_css_class('pad-edit' if self.choice else 'pad-focus')
        if self.choice:
            text = t('← →  Change      A  Done      B  Cancel','← →  Zmień      A  Gotowe      B  Anuluj')
        else:
            text = t('D-pad  Move      A  Select      B  Back', 'Krzyżak  Ruch      A  Wybierz      B  Wstecz')
        if not self.choice:
            text += t('      Y  Music', '      Y  Muzyka')
        self.hint.set_text(text)

    def input(self, key):
        win = self.window
        if key == 'clips':  # North face button (Y / triangle)
            win.music.toggle()
            return
        if not self.items:
            return
        if self.keyboard:
            self.keyboard.input(key)
            return
        if self.popover and self.popover.get_visible():
            if key == 'back':
                self.popover.popdown()
            elif key == 'accept':
                self.popover.popdown()
                win.detect()
            return
        item = self.items[self.index]
        directions = {'left':-1, 'up':-1, 'right':1, 'down':1, 'previous':-1, 'next':1}
        if self.choice and win.step == 3:
            if key in directions:
                step = directions[key]
                if isinstance(item, Gtk.Scale):
                    item.set_value(item.get_value() + step * (5 if key in ('previous','next') else 1))
                elif isinstance(item, Gtk.DropDown):
                    item.set_selected((item.get_selected()+step) % item.get_model().get_n_items())
            elif key in ('accept','back'):
                original, self.choice = self.choice, None
                if key == 'back':
                    win.editor.custom.update(original)
                    win.go(3)
        elif self.choice and isinstance(item, Gtk.DropDown):
            if key in directions:
                jump = 10 if key in ('previous','next') and item.get_model().get_n_items() > 30 else 1
                item.set_selected((item.get_selected()+directions[key]*jump) % item.get_model().get_n_items())
            elif key in ('accept','back'):
                original, self.choice = self.choice, None
                if key == 'back':
                    win.manual(**original)
        elif key == 'back':
            if 1 < win.step <= 5:
                win.navigate(win.step-1)
            elif win.step == 1:
                win.close()
            return
        elif win.step == 4 and key in ('up','down') and self.index < len(win.profile.faces):
            count = len(win.profile.faces)
            if key == 'up':
                self.index = self.index - 4 if self.index >= 4 else len(self.items) - 1
            else:
                self.index = min(count, self.index + 4)
        elif key in directions:
            for _ in self.items:
                self.index = (self.index+directions[key]) % len(self.items)
                candidate = self.items[self.index]
                if win.step != 3 or (candidate.is_sensitive() and candidate.get_visible()
                                     and candidate.get_parent().get_visible()):
                    if win.step == 3:
                        candidate.grab_focus()
                    break
        elif key == 'accept' and item.is_sensitive():
            if isinstance(item, (Gtk.Entry, Gtk.PasswordEntry)):
                from profile_view import PadKeys
                self.keyboard = PadKeys(item, self)
            elif win.step == 3 and isinstance(item, (Gtk.DropDown, Gtk.Scale)):
                self.choice = dict(win.editor.custom)
            elif isinstance(item, Gtk.DropDown):
                self.choice = dict(lang=win.lang,key=win.key,zone=win.zone,extra=win.extra)
            elif isinstance(item, Gtk.MenuButton):
                item.popup()
            elif isinstance(item, Gtk.CheckButton):
                item.set_active(not item.get_active())
            else:
                item.emit('clicked')
        self.render()
