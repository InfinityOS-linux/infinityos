"""Design and Touchpad settings. All edits go through the settings used by the desktop."""
from pathlib import Path

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango

from config_backend import CURSOR_SCHEMA, DOCK_SCHEMA, cursor_percent, cursor_size, dock_percent, dock_size
from launcher_i18n import tr

V = Gtk.Orientation.VERTICAL
GRID = "org.gnome.shell.extensions.vertical-workspaces"
PANEL = "org.gnome.shell.extensions.wack-shell"
BG = "org.gnome.desktop.background"
MOUSE = "org.gnome.desktop.peripherals.mouse"
PAD = "org.gnome.desktop.peripherals.touchpad"
MACCURVES = "org.infinityos.touchpad"
EXTENSIONS = {
    GRID: "vertical-workspaces@G-dH.github.com",
    DOCK_SCHEMA: "dash2dock-animated@infinityos.org",
    PANEL: "wack-shell@rinzler69-wastaken.github.com",
}
WALL_DIR = Path("/usr/share/backgrounds/infinityos")
WALLS = {name: tuple((WALL_DIR / pattern.format(mode=mode)).as_uri() for mode in ("light", "dark"))
         for name, pattern in (("Chroma", "{mode}-chroma-parallax.png"),
                               ("Flow", "infinityos-flow-{mode}.png"),
                               ("Glass", "infinityos-glass-{mode}.jpg"))}
CATEGORIES = {
    "Appearance": "color-select-symbolic",
    "App grid": "view-app-grid-symbolic",
    "Dock": "view-more-horizontal-symbolic",
    "Top bar": "video-display-symbolic",
    "Pointer & scrolling": "input-mouse-symbolic",
}

DESIGN_CSS = b"""
box.design-page { margin: 12px 24px; }
box.design-rail { padding-right: 8px; border-right: 1px solid alpha(currentColor, .13); }
button.design-category { border: 0; border-radius: 8px; background: transparent; color: inherit; box-shadow: none; padding: 7px 9px; }
button.design-category:hover { background: alpha(currentColor, .06); }
button.design-category.active { background: #58416e; color: white; }
.light-mode button.design-category.active { background: #e3d5f2; color: #452e63; }
box.design-sheet { border-radius: 10px; border: 1px solid alpha(currentColor, .15); padding: 0 10px; background: alpha(currentColor, .025); }
box.design-setting { min-height: 32px; padding: 3px 0; }
button.design-choice { min-height: 24px; min-width: 20px; padding: 0 8px; background: #312939; color: #f1e9f9; border: 1px solid transparent; box-shadow: none; }
.light-mode button.design-choice { background: #eee8f3; color: #382744; }
button.design-choice.active { background: #58416e; color: white; }
.light-mode button.design-choice.active { background: #e3d5f2; color: #452e63; }
button.design-choice:disabled { opacity: .45; }
box.design-sheet separator { background: alpha(currentColor, .12); }
label.design-readout { min-width: 49px; font-variant-numeric: tabular-nums; }
box.design-preview-panel, box.design-preview-dock { background: rgba(26,21,32,.92); color: white; }
.light-mode box.design-preview-panel, .light-mode box.design-preview-dock { background: rgba(245,240,250,.94); color: #2c2337; }
box.design-preview-panel { padding: 0 9px; }
overlay.design-preview { border-radius: 10px; background: #33293d; }
box.design-preview-dock { border-radius: 10px; padding: 4px 8px; margin: 6px; }
box.design-grid-shade { background: rgba(22,15,32,.56); }
grid.design-preview-grid label { color: white; font-size: 11px; }
box.design-dot { min-height: 3px; min-width: 3px; border-radius: 2px; background: currentColor; }
"""

def settings_for(schema_id):
    source = Gio.SettingsSchemaSource.get_default()
    if schema_id in EXTENSIONS:
        directory = Path("/usr/share/gnome-shell/extensions") / EXTENSIONS[schema_id] / "schemas"
        if (directory / "gschemas.compiled").is_file():
            source = Gio.SettingsSchemaSource.new_from_directory(str(directory), source, False)
    schema = source.lookup(schema_id, True)
    return Gio.Settings.new_full(schema, None, None) if schema else None


def text(value, style=None):
    widget = Gtk.Label(label=tr(value), xalign=0)
    if style:
        widget.add_css_class(style)
    return widget


class SettingsPage(Gtk.Box):
    def __init__(self, settings_factory=settings_for, compact=False):
        super().__init__(orientation=V if compact else Gtk.Orientation.HORIZONTAL, spacing=8 if compact else 14)
        self.add_css_class("design-page")
        self.settings = {schema: settings_factory(schema) for schema in self.schemas}
        self.signals = []
        self.history = []
        self.editing = False
        self.updates = []
        self.keys = []
        self.categories = {}
        self.category_menu = None
        self.build_navigation(compact)
        self.scroll = Gtk.ScrolledWindow(hexpand=True, vexpand=True)
        self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.append(self.scroll)
        self.content = Gtk.Box(orientation=V, spacing=6)
        self.content.set_margin_end(5)
        self.scroll.set_child(self.content)
        heading = Gtk.Box(spacing=8)
        self.title = text("", "infinity-page-title")
        self.title.set_hexpand(True)
        heading.append(self.title)
        self.content.append(heading)
        self.build_preview(heading)
        self.sheet = Gtk.Box(orientation=V)
        self.sheet.add_css_class("design-sheet")
        self.content.append(self.sheet)
        self.notice = text("", "infinity-muted")
        self.notice.set_wrap(True)
        self.content.append(self.notice)
        actions = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        self.undo = Gtk.Button(label=tr("Undo"))
        self.undo.connect("clicked", self._undo)
        self.reset = Gtk.Button(label=tr("Restore category defaults"))
        self.reset.connect("clicked", self._reset)
        for button in (self.undo, self.reset):
            button.add_css_class("flat")
            actions.append(button)
        self.content.append(actions)
        for schema, settings in self.settings.items():
            if settings:
                for signal in ("changed", "writable-changed"):
                    handler = settings.connect(signal, self._changed, schema)
                    self.signals.append((settings, handler))
        self.select(self.initial_category)

    def build_navigation(self, compact):
        pass

    def build_preview(self, heading):
        pass

    def close(self):
        for settings, handler in self.signals:
            settings.disconnect(handler)
        self.signals.clear()

    def available(self, ref):
        schema, key = ref
        settings = self.settings[schema]
        return settings is not None and settings.props.settings_schema.has_key(key)

    def value(self, schema, key, fallback=None):
        if self.available((schema, key)):
            return self.settings[schema].get_value(key).unpack()
        return fallback

    def _changed(self, _settings, key, schema):
        if self.editing:
            return
        # A later undo must never overwrite somebody else's edit to the same key.
        ref = (schema, key)
        self.history = [item for item in self.history if ref not in item[1]]
        self.refresh()

    def _write(self, values, remember=True):
        if not values:
            return False
        before = {}
        for (schema, key), value in values.items():
            settings = self.settings[schema]
            if not settings.is_writable(key):
                self.refresh()
                return False
            old = settings.get_user_value(key)
            if old != value:
                before[schema, key] = old
        if not before:
            return False
        self.editing = True
        touched = {self.settings[schema] for schema, key in before}
        try:
            for settings in touched:
                settings.delay()
            for schema, key in before:
                value = values[schema, key]
                if value is None:
                    self.settings[schema].reset(key)
                elif not self.settings[schema].set_value(key, value):
                    for settings in touched:
                        settings.revert()
                    return False
            for settings in touched:
                settings.apply()
            if remember:
                self.history.append((self.category, before))
                self.history = self.history[-40:]
        finally:
            self.editing = False
            self.refresh()
        return True

    def apply(self, changes):
        values = {}
        for (schema, key), value in changes.items():
            current = self.settings[schema].get_value(key)
            if current.unpack() != value:
                values[schema, key] = GLib.Variant(current.get_type_string(), value)
        self._write(values)

    def _undo(self, _):
        if self.history:
            category, old = self.history[-1]
            if self._write(old, remember=False):
                self.history.pop()
                self.select(category)

    def _reset(self, _):
        self._write({ref: None for ref in self.keys if self.settings[ref[0]].is_writable(ref[1])})

    def select(self, category):
        self.category = category
        self.title.set_text(tr(category))
        if self.category_menu:
            self.category_menu.set_label(tr(category))
            self.category_menu.popdown()
        for name, button in self.categories.items():
            button.set_css_classes(["design-category", "active"] if name == category else ["design-category"])
            button.update_state([Gtk.AccessibleState.PRESSED], [int(name == category)])
        while child := self.sheet.get_first_child():
            self.sheet.remove(child)
        self.updates.clear()
        self.keys.clear()
        self.populate(category)
        self.refresh()
        self.scroll.get_vadjustment().set_value(0)

    def row(self, title, refs, controls, sync):
        if self.sheet.get_first_child():
            self.sheet.append(Gtk.Separator())
        row = Gtk.Box(spacing=6)
        row.add_css_class("design-setting")
        name = text(title)
        name.set_hexpand(True)
        name.set_wrap(True)
        row.append(name)
        if all(self.available(ref) for ref in refs):
            self.keys.extend(refs)
            controls.set_valign(Gtk.Align.CENTER)
            controls.update_property([Gtk.AccessibleProperty.LABEL], [tr(title)])
            row.append(controls)
            def update():
                controls.set_sensitive(all(self.settings[s].is_writable(k) for s,k in refs))
                sync()
            self.updates.append(update)
        else:
            row.append(text("Unavailable", "infinity-muted"))
        self.sheet.append(row)

    def step(self, title, schema, key, stops, display, decode=lambda v:v, encode=lambda v:v):
        ref = (schema, key)
        box = Gtk.Box(spacing=3)
        out = text("")
        out.set_xalign(.5)
        out.add_css_class("design-readout")
        def neighbor(direction):
            current = decode(self.value(*ref))
            candidates = [n for n in stops if (n-current)*direction > 0]
            return (min(candidates) if direction > 0 else max(candidates)) if candidates else None
        buttons = {}
        for direction, glyph, hint in ((-1,"−","Decrease"), (1,"+","Increase")):
            button = Gtk.Button(label=glyph)
            button.set_tooltip_text(f"{tr(hint)} · {tr(title)}")
            button.update_property([Gtk.AccessibleProperty.LABEL], [button.get_tooltip_text()])
            button.add_css_class("design-choice")
            def click(_, d=direction):
                n = neighbor(d)
                if n is not None:
                    self.apply({ref: encode(n)})
            button.connect("clicked", click)
            buttons[direction] = button
            if direction == 1:
                box.append(out)
            box.append(button)
        def sync():
            out.set_text(display(decode(self.value(*ref))))
            for d, button in buttons.items():
                button.set_sensitive(neighbor(d) is not None)
        self.row(title, [ref], box, sync)

    def number(self, title, schema, key, low, high, increment, digits, enabled_by=None):
        ref = (schema, key)
        spin = Gtk.SpinButton.new_with_range(low, high, increment)
        spin.set_digits(digits)
        def change(control):
            value = round(control.get_value(), digits) if digits else control.get_value_as_int()
            self.apply({ref: value})
        handler = spin.connect("value-changed", change)
        def sync():
            with spin.handler_block(handler):
                spin.set_value(self.value(*ref))
            if enabled_by:
                spin.set_sensitive(self.settings[schema].is_writable(key) and self.value(schema, enabled_by))
        self.row(title, [ref], spin, sync)

    def switch(self, title, schema, key):
        ref = (schema, key)
        toggle = Gtk.Switch()
        def change(_, active):
            self.apply({ref:active})
            return False
        handler = toggle.connect("state-set", change)
        def sync():
            with toggle.handler_block(handler):
                toggle.set_active(self.value(*ref))
        self.row(title, [ref], toggle, sync)

    def choices(self, title, schema, key, options):
        self.choice_row(title, [(schema,key)], [(name,(v,)) for name,v in options],
                        lambda: (self.value(schema,key),))

    def choice_row(self, title, refs, options, read):
        box = Gtk.Box(spacing=2)
        buttons = []
        custom = text("Custom", "infinity-muted")
        box.append(custom)
        for caption, values in options:
            button = Gtk.Button(label=tr(caption))
            button.connect("clicked", lambda _, v=values: self.apply(dict(zip(refs, v))))
            buttons.append((button, values))
            box.append(button)
        def sync():
            current = read()
            custom.set_visible(all(v != current for _,v in buttons))
            for button, values in buttons:
                active = current == values
                button.set_css_classes(["design-choice","active"] if active else ["design-choice"])
                button.update_state([Gtk.AccessibleState.PRESSED], [int(active)])
        self.row(title, refs, box, sync)

    def refresh(self):
        for update in self.updates:
            update()
        self.undo.set_sensitive(bool(self.history))
        self.reset.set_sensitive(any(self.settings[s].get_user_value(k) is not None and
                                     self.settings[s].is_writable(k) for s,k in self.keys))
        self.refresh_details()


class DesignPage(SettingsPage):
    schemas = (CURSOR_SCHEMA, BG, GRID, DOCK_SCHEMA, PANEL, MOUSE, PAD, "org.gnome.shell")
    initial_category = "App grid"

    def build_navigation(self, compact):
        self.rail = Gtk.Box(orientation=V, spacing=3)
        self.rail.add_css_class("design-rail")
        if compact:
            popover = Gtk.Popover()
            popover.set_child(self.rail)
            self.category_menu = Gtk.MenuButton(popover=popover, halign=Gtk.Align.START)
            self.append(self.category_menu)
        else:
            self.append(self.rail)
        for name, icon in CATEGORIES.items():
            button = Gtk.Button()
            button.add_css_class("design-category")
            child = Gtk.Box(spacing=7)
            child.append(Gtk.Image.new_from_icon_name(icon))
            child.append(text(name))
            button.set_child(child)
            button.connect("clicked", lambda _, n=name: self.select(n))
            self.rail.append(button)
            self.categories[name] = button

    def build_preview(self, heading):
        self.preview_label = text("Live preview", "infinity-muted")
        heading.append(self.preview_label)
        self.preview = DesktopPreview()
        self.content.append(self.preview)

    def populate(self, category):
        if category == "App grid":
            self.step("Icon size", GRID, "app-grid-icon-size", [-1,32,40,48,56,64,72,80,96,112,128],
                      lambda v: tr("Auto") if v < 1 else f"{v} px")
            self.step("Columns", GRID, "app-grid-columns", [0,3,4,5,6,7,8,9,10],
                      lambda v: str(v) if v else tr("Auto"))
            self.choices("Grid spacing", GRID, "app-grid-spacing", [("Tight", 12), ("Standard", 30), ("Roomy", 48)])
            self.choices("App names", GRID, "app-grid-names", [("Always", 1), ("On hover", 2)])
        elif category == "Dock":
            self.step("Dock size", DOCK_SCHEMA, "icon-size", range(20,201,5), lambda p: f"{p}%", dock_percent, dock_size)
            self.choices("Magnification", DOCK_SCHEMA, "animation-magnify",
                         [("Off", 0.), ("Subtle", .02), ("Strong", .3)])
            self.choices("Running indicators", DOCK_SCHEMA, "running-indicator-style",
                         [("Off", 0), ("Dot", 2), ("Dash", 4)])
        elif category == "Top bar":
            self.step("Bar height", PANEL, "panel-height", [0,24,28,32,36,40],
                      lambda v: f"{v} px" if v else tr("Theme"))
            self.choices("Clock format", CURSOR_SCHEMA, "clock-format", [("12-hour", "12h"), ("24-hour", "24h")])
            self.switch("Show weekday", CURSOR_SCHEMA, "clock-show-weekday")
            self.switch("Show seconds", CURSOR_SCHEMA, "clock-show-seconds")
        elif category == "Pointer & scrolling":
            self.step("Cursor size", CURSOR_SCHEMA, "cursor-size", range(20,201,5),
                      lambda p: f"{p}%", cursor_percent, cursor_size)
            self.switch("Natural scrolling for mouse", MOUSE, "natural-scroll")
            self.switch("Natural scrolling for touchpad", PAD, "natural-scroll")
        else:
            self.choices("Desktop style", CURSOR_SCHEMA, "color-scheme",
                         [("Default", "default"), ("Light", "prefer-light"), ("Dark", "prefer-dark")])
            refs = [(BG, "picture-uri"), (BG, "picture-uri-dark")]
            self.choice_row("Wallpaper", refs, list(WALLS.items()), lambda: tuple(self.value(*r) for r in refs))

    def refresh_details(self):
        schema = {"Dock": DOCK_SCHEMA, "App grid": GRID, "Top bar": PANEL}.get(self.category)
        shell = "org.gnome.shell"
        inactive = schema and (self.value(shell, "disable-user-extensions", False) or
                               EXTENSIONS[schema] not in self.value(shell, "enabled-extensions", []) or
                               EXTENSIONS[schema] in self.value(shell, "disabled-extensions", []))
        notice = ""
        if self.category == "App grid" and (inactive or not self.value(GRID,"app-display-module",True)):
            notice = "Grid changes take effect when V-Shell and its App Display module are enabled."
        elif inactive:
            notice = ("Dock changes take effect when Dash2Dock Animated is enabled." if schema == DOCK_SCHEMA
                      else "Bar height takes effect when WACK Shell is enabled.")
        self.notice.set_text(tr(notice))
        self.notice.set_visible(bool(notice))
        self.preview.update(self.category, self.value)


class TouchpadPage(SettingsPage):
    schemas = (PAD, MACCURVES)
    initial_category = "Touchpad"

    def populate(self, category):
        def pointer_profile():
            profile = self.value(PAD, "accel-profile")
            if profile == "flat":
                return (False, "flat")
            return (self.value(MACCURVES, "pointer-curve"),
                    "adaptive" if profile == "default" else profile)
        self.choice_row("Pointer acceleration", [(MACCURVES, "pointer-curve"), (PAD, "accel-profile")],
                        [("MacCurves", (True, "adaptive")), ("Standard", (False, "adaptive")),
                         ("Flat", (False, "flat"))], pointer_profile)
        self.number("Pointer speed", PAD, "speed", -1, 1, 0.05, 2)
        self.switch("Natural scrolling for touchpad", PAD, "natural-scroll")
        self.switch("Momentum scrolling", MACCURVES, "scroll-curve")
        self.number("Scroll distance multiplier", MACCURVES, "scroll-scale", 0.01, 4, 0.01, 3,
                    enabled_by="scroll-curve")
        self.switch("Palm rejection on Apple touchpads", MACCURVES, "palm-rejection")
        self.number("Minimum finger pressure", MACCURVES, "firm-pressure", 0, 65535, 1, 0,
                    enabled_by="palm-rejection")
        self.number("Minimum front-edge pressure", MACCURVES, "edge-pressure", 0, 65535, 1, 0,
                    enabled_by="palm-rejection")
        self.number("Palm contact size threshold", MACCURVES, "palm-size", 1, 65535, 1, 0,
                    enabled_by="palm-rejection")

    def refresh_details(self):
        self.notice.set_text(tr("Sign out and back in to apply MacCurves changes. Palm pressure and size settings apply to compatible Apple touchpads."))


class DesktopPreview(Gtk.Overlay):
    APPS = (("Firefox","firefox"), ("Files","org.gnome.Nautilus"), ("Calendar","org.gnome.Calendar"),
            ("Weather","org.gnome.Weather"), ("Terminal","utilities-terminal"),
            ("Photos","org.gnome.Loupe"), ("Maps","org.gnome.Maps"), ("Camera","org.gnome.Snapshot"),
            ("Calculator","org.gnome.Calculator"), ("Text Editor","org.gnome.TextEditor"))

    def __init__(self):
        super().__init__()
        self.add_css_class("design-preview")
        self.set_overflow(Gtk.Overflow.HIDDEN)
        self.set_size_request(-1, 144)
        self.wall = Gtk.Picture(can_shrink=True, content_fit=Gtk.ContentFit.COVER)
        # An overlay image must not contribute its wallpaper's native dimensions.
        self.set_child(Gtk.Box())
        self.add_overlay(self.wall)
        self.uri = None
        self.scene = Gtk.Box(orientation=V)
        self.add_overlay(self.scene)
        self.panel = Gtk.Box(spacing=6)
        self.panel.add_css_class("design-preview-panel")
        self.panel.append(Gtk.Label(label="∞", xalign=0, hexpand=True))
        self.clock = text("")
        self.panel.append(self.clock)
        right = Gtk.Box(halign=Gtk.Align.END, hexpand=True)
        right.append(Gtk.Image.new_from_icon_name("network-wireless-symbolic"))
        self.panel.append(right)
        self.scene.append(self.panel)
        stage = Gtk.CenterBox(orientation=V, vexpand=True)
        backdrop = Gtk.Box(orientation=V, vexpand=True)
        stage.set_vexpand(True)
        backdrop.append(stage)
        self.scene.append(backdrop)
        self.stage_background = backdrop
        self.grid = Gtk.Grid(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, column_homogeneous=True)
        self.grid.add_css_class("design-preview-grid")
        stage.set_center_widget(self.grid)
        self.pointer = Gtk.DrawingArea()
        self.pointer.set_draw_func(self._draw_pointer)
        self.pointer.set_halign(Gtk.Align.CENTER)
        self.pointer.set_valign(Gtk.Align.CENTER)
        self.add_overlay(self.pointer)
        self.dock = Gtk.Box(halign=Gtk.Align.CENTER, spacing=5)
        self.dock.add_css_class("design-preview-dock")
        stage.set_end_widget(self.dock)
        self.dock_items = []
        for i, (_, icon) in enumerate(self.APPS[:5]):
            tile = Gtk.Box(orientation=V, spacing=2)
            image = Gtk.Image.new_from_icon_name(icon)
            tile.append(image)
            dot = Gtk.Box(halign=Gtk.Align.CENTER)
            tile.append(dot)
            self.dock.append(tile)
            if i < 2:
                dot.add_css_class("design-dot")
            motion = Gtk.EventControllerMotion()
            motion.connect("enter", lambda _,x,y,img=image: img.set_pixel_size(round(self.dock_size * (1+self.zoom))))
            motion.connect("leave", lambda _,img=image: img.set_pixel_size(self.dock_size))
            tile.add_controller(motion)
            self.dock_items.append((image,dot))
        self.grid_spec = None

    @staticmethod
    def _draw_pointer(_area, cr, width, height):
        cr.scale(width / 24, height / 24)
        for i, (x, y) in enumerate(((3,2),(19,14),(12,15),(16,22),(12,23),(8,16),(4,21))):
            (cr.line_to if i else cr.move_to)(x, y)
        cr.close_path()
        cr.set_source_rgb(.13, .10, .18)
        cr.fill_preserve()
        cr.set_source_rgb(1, 1, 1)
        cr.set_line_width(1.4)
        cr.stroke()

    def update(self, category, value):
        dark = value(CURSOR_SCHEMA, "color-scheme") == "prefer-dark"
        uri = value(BG, "picture-uri-dark" if dark else "picture-uri", "")
        if uri != self.uri:
            self.uri = uri
            path = Gio.File.new_for_uri(uri).get_path() if uri else None
            self.wall.set_paintable(None)
            if path:
                try:
                    image = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 640, 320, True)
                    fmt = (Gdk.MemoryFormat.R8G8B8A8 if image.get_has_alpha()
                           else Gdk.MemoryFormat.R8G8B8)
                    self.wall.set_paintable(Gdk.MemoryTexture.new(
                        image.get_width(), image.get_height(), fmt,
                        image.read_pixel_bytes(), image.get_rowstride()))
                except GLib.Error:
                    pass
        clock = "16:40" if value(CURSOR_SCHEMA,"clock-format") == "24h" else "4:40"
        if value(CURSOR_SCHEMA,"clock-show-seconds"):
            clock += ":08"
        if value(CURSOR_SCHEMA,"clock-format") == "12h":
            clock += " PM"
        if value(CURSOR_SCHEMA,"clock-show-weekday"):
            clock = tr("Mon") + "  " + clock
        self.clock.set_text(clock)
        self.panel.set_size_request(-1, round((value(PANEL,"panel-height") or 30) * .65))
        if category == "App grid":
            self.stage_background.add_css_class("design-grid-shade")
        else:
            self.stage_background.remove_css_class("design-grid-shade")
        self.grid.set_visible(category == "App grid")
        self.dock.set_visible(category != "App grid")
        self.pointer.set_visible(category == "Pointer & scrolling")
        pointer_size = max(12, min(64, value(CURSOR_SCHEMA, "cursor-size", 24)))
        self.pointer.set_size_request(pointer_size, pointer_size)
        self.dock_size = max(12,round(dock_percent(value(DOCK_SCHEMA,"icon-size",dock_size(100)))*.24))
        self.zoom = value(DOCK_SCHEMA,"animation-magnify",0)
        indicator = value(DOCK_SCHEMA,"running-indicator-style",0)
        for image,dot in self.dock_items:
            image.set_pixel_size(self.dock_size)
            dot.set_visible(indicator != 0)
            dot.set_size_request(9 if indicator == 4 else 3,3)
        if category != "App grid":
            return
        cols = max(1,min(10,value(GRID,"app-grid-columns",0) or 5))
        size = value(GRID,"app-grid-icon-size",-1)
        size = min(40,max(14, round((size if size>0 else 64)*.43)))
        gap = max(1,min(12, round(value(GRID,"app-grid-spacing",30)*.2)))
        labels = value(GRID,"app-grid-names",1) != 2
        spec = (cols,size,gap,labels)
        if spec == self.grid_spec:
            return
        self.grid_spec = spec
        while child := self.grid.get_first_child():
            self.grid.remove(child)
        self.grid.set_column_spacing(gap)
        self.grid.set_row_spacing(gap//2)
        for i, (name, icon) in enumerate(self.APPS[:cols * 2]):
            tile = Gtk.Box(orientation=V, halign=Gtk.Align.CENTER)
            tile.set_size_request(min(65, 380 // cols), -1)
            tile.append(Gtk.Image(icon_name=icon, pixel_size=size))
            if labels:
                caption = text(name)
                caption.set_xalign(.5)
                caption.set_max_width_chars(9 if cols < 7 else 6)
                caption.set_ellipsize(Pango.EllipsizeMode.END)
                tile.append(caption)
            else:
                tile.set_tooltip_text(tr(name))
            self.grid.attach(tile, i % cols, i // cols, 1, 1)
