#!/usr/bin/python3
import argparse
import getpass
import re
import shutil
import sys
import threading
from functools import lru_cache
from pathlib import Path

sys.dont_write_bytecode = True
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Goa", "1.0")
gi.require_version("Graphene", "1.0")
gi.require_version("Gst", "1.0")
from gi.repository import Adw, Gdk, Gio, GLib, Goa, Graphene, Gst, Gtk, Pango

from welcome_i18n import tr
from wifi import WifiPage
from systems import GOOGLE_PLAY, PHONE, SYSTEM_DIR, apply_choices, available_mail_clients, catalog, tv_available
import launcher_shared as shared
from welcome_mail import MAIL_CLIENTS, connected_mail

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
RELEASE_MARKER = Path("/etc/infinityos-release")
ICONS = SYSTEM_DIR / "launcher-icons"
DISCORD = "https://discord.gg/QA8N3XKsH8"
MARKER = Path(GLib.get_user_config_dir()) / "infinityos/launcher-complete"


def release_label():
    try:
        version = RELEASE_MARKER.read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        return ""
    if not re.fullmatch(r"[1-9][0-9]*\.[0-9]+(?:\.[0-9]+)?", version):
        return ""
    major, _, minor = version.partition(".")
    return "_" + major.zfill(2) + ("" if minor == "0" else "." + minor)


PROVIDERS = (
    ("owncloud", "Nextcloud", "Calendar, contacts, files", "goa-account-owncloud"),
    ("google", "Google", "Email, calendar, contacts", "goa-account-google"),
    ("ms_graph", "Microsoft 365", "Email, calendar, contacts, files", "goa-account-ms365"),
    ("exchange", "Microsoft Exchange", "Email, calendar, contacts", "goa-account-exchange"),
    ("fedora", "Fedora", "Enterprise authentication", "goa-account-fedora"),
    ("imap_smtp", "Email Server", "IMAP/SMTP", "mail-unread-symbolic"),
    ("webdav", "Calendar, Contacts and Files", "WebDAV", "folder-remote-symbolic"),
    ("kerberos", "Enterprise Authentication", "Kerberos", "network-workgroup-symbolic"),
)
RUNTIMES = {"Android": ("Droidloom", "android.svg"), "Windows": ("WinBoat", "windows11.svg")}
TV_CHOICES = {
    "Emulators": ("EmulationStation (ES-DE)", SYSTEM_DIR / "refind-theme/icons/os_infinityos_esde.png"),
    "Steam": ("Steam Big Picture", ICONS / "com.valvesoftware.Steam.png"),
}
PHONE_CHOICE = {PHONE: ("GSConnect", "phone-platforms.svg")}
CHOICES = {"Android": RUNTIMES["Android"], GOOGLE_PLAY: ("Google services", "droidloom-gapps.svg"),
           "Windows": RUNTIMES["Windows"], **TV_CHOICES, **PHONE_CHOICE,
           **{name: ("Email", app_id + ".png") for name, app_id in MAIL_CLIENTS.items()}}
(WELCOME, WIFI, ACCOUNTS, SYSTEMS, TV, PHONE_PAGE, SECURITY, TERMINAL, TEAM, REVIEW_PAGE) = range(10)
PAGE_COUNT = REVIEW_PAGE + 1
CENTER = Gtk.Align.CENTER
VERTICAL = Gtk.Orientation.VERTICAL


def style(widget, *names):
    for name in names:
        widget.add_css_class(name)
    return widget


def label(text, css, **kwargs):
    return style(Gtk.Label(label=tr(text), xalign=0, wrap=True, **kwargs), css)


def file_icon(path, size):
    image = Gtk.Image.new_from_file(str(path))
    image.set_pixel_size(size)
    return image


def icon(name, size):
    return Gtk.Image(icon_name=name, pixel_size=size)


def choice_icon(filename, size):
    if str(filename).endswith("-symbolic"):
        return icon(filename, size)
    return file_icon(ICONS / filename, size)


def spacer():
    return Gtk.Box(hexpand=True)


@lru_cache(maxsize=4)
def hero_texture(filename):
    return Gdk.Texture.new_from_filename(str(ASSETS / filename))


class SplashLogo(Gtk.Widget):
    def __init__(self):
        super().__init__(halign=CENTER, valign=CENTER)
        self.set_size_request(280, 150)
        self.texture = hero_texture("infinity.png")
        self.blur = 0.0
        self.scale = 1.0

    def do_snapshot(self, snapshot):
        w, h = self.get_width(), self.get_height()
        width = w * self.scale
        height = width * self.texture.get_height() / self.texture.get_width()
        rect = Graphene.Rect().init((w-width)/2, (h-height)/2, width, height)
        snapshot.push_blur(self.blur)
        snapshot.append_texture(self.texture, rect)
        snapshot.pop()


class Wizard(Adw.Application):
    def __init__(self, preview=False, fullscreen=False):
        suffix = ".Preview" if preview else ""
        super().__init__(application_id="org.infinityos.Welcome" + suffix)
        self.preview = preview
        self.fullscreen = fullscreen or not preview
        self.page = WELCOME
        self.wifi = None
        self.connect("shutdown", self.close_wifi)
        self.phone_platform = "Android"
        self.selected = set()
        self.installed_choices = set()
        self.session_messages = {}
        self.results = {}
        self.connected = set()
        self.supported = {}
        self.provider_rows = {}
        self.mail_accounts = ()
        self.mail_clients = available_mail_clients()
        self.mail_client = next(iter(self.mail_clients), None)
        self.mail_option = None
        self.client = None
        self.account_error = ""
        self.busy = False
        self.complete = False

    def do_activate(self):
        active_window = self.get_active_window()
        if active_window is not None:
            if self.fullscreen:
                active_window.fullscreen()
            active_window.present()
            return
        self.get_style_manager().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        css = Gtk.CssProvider()
        css.load_from_path(str(ROOT / "style.css"))
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.window = style(Gtk.ApplicationWindow(application=self, title=tr("InfinityOS · Preview") if self.preview else "InfinityOS"), "wizard")
        Gtk.IconTheme.get_for_display(self.window.get_display()).add_search_path(str(ASSETS))
        self.window.set_icon_name("org.infinityos.Welcome")
        self.window.set_default_size(940, 740)
        if self.fullscreen:
            self.window.set_decorated(False)
            self.window.fullscreen()
        self.window.connect("close-request", self.close_request)
        self.root = Gtk.Overlay()
        self.window.set_child(self.root)
        self.black = style(Gtk.Box(), "black")
        self.root.set_child(self.black)
        self.scene = style(Gtk.Box(orientation=VERTICAL), "backdrop")
        self.root.add_overlay(self.scene)
        clamp = Adw.Clamp(maximum_size=640, tightening_threshold=640, valign=CENTER,
                          margin_start=15, margin_end=15, margin_top=26, margin_bottom=26)
        clamp.set_vexpand(True)
        self.scene.append(clamp)
        self.card = style(Gtk.Box(orientation=VERTICAL, overflow=Gtk.Overflow.HIDDEN), "card")
        clamp.set_child(self.card)
        self.build_topbar()
        self.pages = Gtk.Stack(hhomogeneous=False, vhomogeneous=False,
                               transition_duration=240,
                               overflow=Gtk.Overflow.HIDDEN)
        for name in ("first", "second"):
            self.pages.add_named(Gtk.Box(orientation=VERTICAL), name)
        self.scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                         propagate_natural_height=True)
        self.scroll.set_child(self.pages)
        self.card.append(self.scroll)
        self.build_footer()
        previous = Gio.SimpleAction.new("back", None)
        previous.connect("activate", self.back)
        self.window.add_action(previous)
        self.set_accels_for_action("win.back", ["<Alt>Left", "XF86Back"])
        self.splash = SplashLogo()
        self.root.add_overlay(self.splash)
        self.render()
        self.scene.set_visible(False)
        self.black.set_opacity(0)
        self.splash.set_opacity(0)
        self.window.present()
        if Gtk.Settings.get_default().get_property("gtk-enable-animations"):
            self.started = None
            self.root.add_tick_callback(self.animate)
        else:
            self.end_intro()
        self.catalog_watch = shared.CatalogWatch(self.window, self.shared_state_changed)
        Goa.Client.new(None, self.accounts_ready)

    def build_topbar(self):
        bar = style(Gtk.Box(spacing=9), "brandline")
        bar.append(file_icon(ASSETS / "org.infinityos.Welcome.png", 34))
        bar.append(label("InfinityOS", "wordmark"))
        bar.append(spacer())
        self.step = label("", "team")
        bar.append(self.step)
        self.mute = style(Gtk.ToggleButton(icon_name="audio-volume-medium-symbolic",
                                           valign=CENTER, tooltip_text=tr("Mute music")), "music-control")
        self.mute.update_property([Gtk.AccessibleProperty.LABEL], [tr("Mute music")])
        bar.append(self.mute)
        self.card.append(bar)

        Gst.init(None)
        self.music = Gst.ElementFactory.make("playbin")
        if self.music is None:
            self.music_unavailable("The GStreamer playback plugin is unavailable.")
            return
        self.music.set_property("uri", (ASSETS / "Installation Groove.mp3").as_uri())
        self.music.set_property("volume", 0.4)
        bus = self.music.get_bus()
        bus.add_signal_watch()
        bus.connect("message::eos", self.repeat_music)
        bus.connect("message::error", self.music_error)
        self.mute.connect("toggled", self.toggle_music)
        self.connect("shutdown", self.stop_music)
        self.music.set_state(Gst.State.PLAYING)

    def toggle_music(self, button):
        muted = button.get_active()
        self.music.set_property("mute", muted)
        button.set_icon_name("audio-volume-muted-symbolic" if muted else "audio-volume-medium-symbolic")
        description = tr("Unmute music" if muted else "Mute music")
        button.set_tooltip_text(description)
        button.update_property([Gtk.AccessibleProperty.LABEL], [description])

    def repeat_music(self, _bus, _message):
        if not self.music.seek_simple(Gst.Format.TIME, Gst.SeekFlags.FLUSH, 0):
            self.music.set_state(Gst.State.READY)
            self.music.set_state(Gst.State.PLAYING)

    def music_error(self, _bus, message):
        error, _debug = message.parse_error()
        self.music.set_state(Gst.State.NULL)
        self.music_unavailable(error.message)

    def music_unavailable(self, reason):
        self.mute.set_sensitive(False)
        self.mute.set_icon_name("audio-volume-muted-symbolic")
        self.mute.set_tooltip_text(tr("Music unavailable: {reason}").format(reason=tr(reason)))

    def stop_music(self, *_):
        self.music.get_bus().remove_signal_watch()
        self.music.set_state(Gst.State.NULL)

    def animate(self, widget, clock):
        now = clock.get_frame_time()
        if self.started is None:
            self.started = now
        t = (now - self.started) / 1_000_000

        def ease(start, duration):
            x = max(0, min(1, (t - start) / duration))
            return x*x*(3-2*x)

        self.black.set_opacity(ease(0, .42))
        fade = ease(1.38, .56)
        self.splash.set_opacity(ease(.28, .55) * (1-fade))
        self.splash.blur = 15 * fade
        self.splash.scale = .83 + .13 * ease(.28, 1.12) + .04 * fade
        self.splash.queue_draw()
        if t >= 1.82:
            alpha = ease(1.82, .42)
            self.scene.set_visible(True)
            self.scene.set_opacity(alpha)
            self.card.set_margin_top(round(12*(1-alpha)))
        if t < 2.26:
            return True
        self.end_intro()
        return False

    def end_intro(self):
        self.black.set_opacity(1)
        self.splash.set_visible(False)
        self.scene.set_visible(True)
        self.scene.set_opacity(1)
        self.card.set_margin_top(0)
        self.next_btn.grab_focus()

    def accounts_ready(self, _source, result):
        try:
            self.client = Goa.Client.new_finish(result)
            self.client.connect("account-added", self.sync_accounts)
            self.client.connect("account-removed", self.sync_accounts)
            self.client.connect("account-changed", self.sync_accounts)
            self.sync_accounts()
            manager = self.client.get_manager()
            if manager is None:
                self.account_error = tr("GNOME Online Accounts is unavailable.")
                self.update_providers()
                if self.page == ACCOUNTS:
                    self.show_error(self.account_error)
                return
            for key, *_ in PROVIDERS:
                manager.call_is_supported_provider(key, None, self.provider_ready, key)
        except GLib.Error as error:
            self.account_error = error.message
            if self.page == ACCOUNTS:
                self.render()

    def provider_ready(self, manager, result, key):
        try:
            self.supported[key] = manager.call_is_supported_provider_finish(result)
        except GLib.Error:
            # Older GOA releases can still open the Settings dialog.
            self.supported[key] = True
        self.update_providers()

    def sync_accounts(self, *_):
        objects = self.client.get_accounts()
        self.connected = {obj.get_account().props.provider_type for obj in objects if obj.get_account()}
        mail = connected_mail(objects)
        changed = self.mail_accounts != mail
        self.mail_accounts = mail
        if not mail and not self.busy and not self.complete:
            self.selected.difference_update(MAIL_CLIENTS)
        if self.page == ACCOUNTS and self.mail_option:
            self.refresh_mail_option()
        elif self.page == REVIEW_PAGE and changed and not self.busy and not self.complete:
            self.render()
        self.update_providers()

    def update_providers(self):
        for key, (row, indicator) in self.provider_rows.items():
            supported = self.supported.get(key)
            row.set_sensitive(supported is True and not self.account_error)
            done = key in self.connected
            indicator.set_from_icon_name("object-select-symbolic" if done else "go-next-symbolic")
            if done:
                indicator.add_css_class("connected")
            else:
                indicator.remove_css_class("connected")
            row.set_tooltip_text(tr("Checking available accounts…") if supported is None and not self.account_error else
                                 tr("Unavailable on this system") if not supported or self.account_error else
                                 tr("Account connected") if done else None)

    def open_provider(self, _button, key):
        try:
            if not shutil.which("gnome-control-center"):
                raise RuntimeError("GNOME Settings is unavailable.")
            info = Gio.AppInfo.create_from_commandline(
                f"gnome-control-center online-accounts add {key}", tr("Online Accounts"),
                Gio.AppInfoCreateFlags.SUPPORTS_STARTUP_NOTIFICATION)
            info.launch([], self.window.get_display().get_app_launch_context())
        except (GLib.Error, RuntimeError) as error:
            self.show_error(str(error))

    def show_error(self, message):
        self.notice.set_text(tr(message))
        self.notice.set_visible(True)
        self.scroll.get_vadjustment().set_value(0)

    def close_wifi(self, *_):
        if self.wifi:
            self.wifi.close()
            self.wifi = None

    def render(self, transition=Gtk.StackTransitionType.NONE):
        self.close_wifi()
        # Keep the outgoing page intact while GTK animates the incoming one.
        name = "second" if self.pages.get_visible_child_name() == "first" else "first"
        content = self.pages.get_child_by_name(name)
        while child := content.get_first_child():
            content.remove(child)
        self.scroll.get_vadjustment().set_value(0)
        self.provider_rows.clear()
        self.mail_option = None
        if self.page in (WELCOME, SECURITY, TERMINAL, TEAM):
            hero = style(Gtk.Overlay(height_request=166, overflow=Gtk.Overflow.HIDDEN), "hero")
            picture = Gtk.Picture.new_for_paintable(hero_texture("orbit.jpg"))
            picture.set_content_fit(Gtk.ContentFit.COVER)
            # An overlay image contributes no intrinsic size to the card.
            hero.set_child(Gtk.Box())
            hero.add_overlay(picture)
            if self.page == TEAM:
                mark = Gtk.Box(spacing=8, halign=CENTER, valign=CENTER)
                mark.append(style(icon("infinity-config", 118), "team-config-art"))
                mark.append(style(icon("infinity-setup", 132), "team-apps-art"))
            else:
                artwork = {WELCOME: "infinity.png", SECURITY: "security-art.svg", TERMINAL: "terminal-handle.svg"}
                mark = Gtk.Picture.new_for_paintable(hero_texture(artwork[self.page]))
                if self.page == WELCOME:
                    mark.set_size_request(190, 100)
                    mark.set_halign(CENTER)
                    mark.set_valign(CENTER)
                else:
                    mark.set_content_fit(Gtk.ContentFit.CONTAIN)
            mark.set_accessible_role(Gtk.AccessibleRole.PRESENTATION)
            mark.set_can_target(False)
            hero.add_overlay(mark)
            content.append(hero)
        self.body = style(Gtk.Box(orientation=VERTICAL, spacing=12), "body")
        content.append(self.body)
        self.notice = label("", "error", visible=False, selectable=True, wrap_mode=Pango.WrapMode.WORD_CHAR)
        if self.page == WELCOME:
            self.welcome()
        elif self.page == WIFI:
            self.wifi = WifiPage(self)
        elif self.page == ACCOUNTS:
            self.accounts()
        elif self.page == SYSTEMS:
            self.systems()
        elif self.page == TV:
            self.tv_modes()
        elif self.page == PHONE_PAGE:
            self.phone()
        elif self.page == SECURITY:
            self.body.append(label("InfinityOS is secured by default.", "wizard-title"))
            self.body.append(label("Linux is known for being safe. Still, it’s better to be sure - "
                                   "and we’ve got you covered.", "message"))
            self.body.append(label("While idle, your files are automatically scanned for viruses, "
                                   "rootkits, cryptominers, and other threats.", "muted"))
            self.body.append(label("The InfinityOS team believes that an operating system is inherently "
                                   "personal and private. Accordingly, we do not engage in user tracking, "
                                   "data collection, or any invasive practices.", "message"))
        elif self.page == TERMINAL:
            self.body.append(label("InfinityTerminal, at your service.", "wizard-title"))
            shortcut = label("", "muted")
            shortcut.set_markup(tr("Drag the top handle or hit <b>Super + T</b> to drop it in anytime."))
            self.body.append(shortcut)
            agents = label("", "message", margin_top=4)
            agents.set_markup(tr("Supercharge your workflow with AI agents. OpenAI, Anthropic, Google, "
                                 "or local models. Pick your poison in <b>InfinityApps</b>."))
            self.body.append(agents)
            self.body.append(label("Plus, check out the cool built-in widgets!", "message"))
        elif self.page == TEAM:
            self.team_message()
        else:
            self.review()
        # Keep errors visible even if the review extends below the viewport.
        self.body.insert_child_after(self.notice, self.body.get_first_child())
        self.pages.set_visible_child_full(name, transition)
        self.footer()

    def welcome(self):
        title = style(Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER), "wizard-title")
        title.set_markup(tr('Welcome to Infinity<span foreground="#B7B1F7">OS</span> {version}').format(
            version=release_label()).rstrip())
        self.body.append(title)
        self.body.append(style(Gtk.Label(
            label=tr("This wizard will help you set up your desktop."),
            wrap=True, justify=Gtk.Justification.CENTER,
        ), "message"))
        line = Adw.WrapBox(align=0.5, child_spacing=4, line_spacing=3, margin_top=5)
        line.append(label("Suggestion or problem? Visit us on", "team"))
        link = style(Gtk.LinkButton(uri=DISCORD, tooltip_text=DISCORD), "textlink")
        content = Gtk.Box(spacing=4)
        content.append(file_icon(ICONS / "com.discordapp.Discord.png", 17))
        content.append(label("Discord", "team"))
        link.set_child(content)
        line.append(link)
        self.body.append(line)
        self.body.append(style(Gtk.Label(
            label=tr("Rules are yours to break, limits are yours to push."),
            wrap=True, justify=Gtk.Justification.CENTER,
        ), "message"))

    def accounts(self):
        self.body.append(label("Which accounts would you like to connect?", "wizard-title"))
        hint = ("Signing in here connects a real desktop account, even in preview." if self.preview else
                "Choose an account to connect, or continue with Next.")
        self.body.append(label(hint, "muted"))
        rows = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
                           min_children_per_line=1, max_children_per_line=2,
                           column_spacing=10, row_spacing=6, margin_top=4)
        rows.add_css_class("providers")
        self.body.append(rows)
        for key, name, detail, logo in PROVIDERS:
            row = style(Gtk.Button(hexpand=True), "provider")
            content = Gtk.Box(spacing=10)
            badge = style(icon(logo, 26), "provider-icon", key)
            badge.set_valign(CENTER)
            content.append(badge)
            text = Gtk.Box(orientation=VERTICAL, spacing=3, hexpand=True, valign=CENTER)
            text.append(label(name, "item"))
            text.append(label(detail, "detail"))
            content.append(text)
            indicator = style(icon("go-next-symbolic", 12), "provider-status")
            content.append(indicator)
            row.set_child(content)
            row.connect("clicked", self.open_provider, key)
            rows.append(row)
            row.get_parent().set_focusable(False)
            self.provider_rows[key] = (row, indicator)
        self.update_providers()
        if self.account_error:
            self.show_error(self.account_error)
        if not self.mail_clients:
            return
        self.mail_option = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN,
                                       transition_duration=220)
        panel = style(Gtk.Box(orientation=VERTICAL, spacing=6), "mail-option")
        line = Adw.WrapBox(child_spacing=10, line_spacing=5)
        self.mail_check = Gtk.CheckButton(label=tr("Install and configure:"),
                                         active=self.mail_client in self.selected)
        self.mail_dropdown = Gtk.DropDown.new_from_strings(self.mail_clients)
        self.mail_dropdown.set_selected(self.mail_clients.index(self.mail_client))
        self.mail_dropdown.update_property([Gtk.AccessibleProperty.LABEL], [tr("Email client")])
        self.mail_check.connect("toggled", self.mail_changed)
        self.mail_dropdown.connect("notify::selected", self.mail_changed)
        line.append(self.mail_check)
        line.append(self.mail_dropdown)
        panel.append(line)
        self.mail_hint = label("", "detail", wrap_mode=Pango.WrapMode.WORD_CHAR)
        panel.append(self.mail_hint)
        self.mail_option.set_child(panel)
        self.body.append(self.mail_option)
        self.refresh_mail_option()

    def refresh_mail_option(self):
        self.reveal_option(self.mail_option, bool(self.mail_accounts))
        self.mail_check.set_active(self.mail_client in self.selected)
        self.mail_dropdown.set_sensitive(self.mail_check.get_active())
        addresses = ", ".join(dict.fromkeys(mail["address"] for mail in self.mail_accounts))
        hint = ("Evolution uses your GNOME login for {accounts}." if self.mail_client == "GNOME Evolution" else
                "Thunderbird will set up {accounts} and open so you can sign in.")
        self.mail_check.set_label(tr("Configure installed email client" if self.mail_client in self.installed_choices
                                     else "Install and configure:"))
        self.mail_hint.set_text(tr(hint).format(accounts=addresses))

    def mail_changed(self, *_):
        index = self.mail_dropdown.get_selected()
        if index >= len(self.mail_clients):
            return
        self.mail_client = self.mail_clients[index]
        self.selected.difference_update(MAIL_CLIENTS)
        if self.mail_accounts and self.mail_check.get_active():
            self.selected.add(self.mail_client)
        self.refresh_mail_option()

    def shared_state_changed(self, states, modes, notices):
        if self.busy:
            return
        _, apps = catalog()
        installed = {name for name, app in apps.items() if states.get(app)}
        installed.update(name for name, mode in shared.TV_MODES.items() if modes.get(mode))
        messages = {name: notices[app] for name, app in apps.items() if app in notices}
        if (installed, messages) == (self.installed_choices, self.session_messages):
            return
        self.installed_choices, self.session_messages = installed, messages
        if not self.complete and not self.results:
            self.selected.difference_update(installed - MAIL_CLIENTS.keys())
        if not self.complete and "Android" not in self.selected | installed:
            self.selected.discard(GOOGLE_PLAY)
        # Leave an installation or launch error visible until the user acts.
        if self.page in (ACCOUNTS, SYSTEMS, TV, PHONE_PAGE, REVIEW_PAGE):
            error = self.notice.get_text() if self.page == REVIEW_PAGE and self.notice.get_visible() else None
            self.render()
            if error:
                self.show_error(error)
                if self.selected and not self.complete:
                    self.next_btn.set_label(tr("Retry"))

    def systems(self):
        menu = Adw.WrapBox(child_spacing=7, line_spacing=2)
        menu.append(label("What’s on the menu today?", "wizard-title"))
        menu.append(label("Android, Windows, or a splash of both?", "message"))
        self.body.append(menu)
        self.body.append(style(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), "menu-divider"))
        description = label("", "muted")
        description.set_markup(tr("<b>InfinityOS</b> lets you mix in native Android and Windows layers - "
                               "so your favorite apps run right alongside your desktop, seamlessly integrated."))
        self.body.append(description)
        try:
            backend, apps = catalog()
        except (ImportError, KeyError) as error:
            self.show_error(tr("The InfinityApps system catalog is unavailable. {error}").format(error=error))
            return
        self.choice_tiles(RUNTIMES, lambda name: backend.available(apps[name]))
        self.play_option = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN,
                                        transition_duration=220, reveal_child="Android" in self.selected | self.installed_choices)
        self.play_check = style(Gtk.CheckButton(active=GOOGLE_PLAY in self.selected | self.installed_choices), "play-option")
        self.play_check.set_child(label("Google Play and Google services · Installed" if GOOGLE_PLAY in self.installed_choices
                                        else "Add Google Play and Google services", "item"))
        self.play_check.set_sensitive(GOOGLE_PLAY not in self.installed_choices and backend.available(apps[GOOGLE_PLAY]))
        self.play_check.connect("toggled", self.toggle_play)
        self.play_option.set_child(self.play_check)
        self.body.append(self.play_option)
        self.docker_info = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN,
                                       transition_duration=220, reveal_child="Windows" in self.selected)
        self.docker_info.set_child(label(shared.WINBOAT_DOCKER, "message"))
        self.body.append(self.docker_info)

    def tv_modes(self):
        self.body.append(label("Couch mode: engaged. Grab your controller.", "wizard-title"))
        self.body.append(style(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), "menu-divider"))
        description = label("", "muted")
        description.set_markup(tr("Add a dedicated <b>TV Mode</b> directly to your boot menu. "
                               "Boot straight into a controller-friendly interface built for the big screen "
                               "- ready for Steam and your favorite emulators."))
        self.body.append(description)
        try:
            self.choice_tiles(TV_CHOICES, tv_available)
        except (ImportError, KeyError) as error:
            self.show_error(tr("The InfinityApps TV modes are unavailable. {error}").format(error=error))
            return
        self.emulator_info = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN,
                                          transition_duration=220, reveal_child="Emulators" in self.selected | self.installed_choices)
        panel = style(Gtk.Box(spacing=10), "emulator-info")
        panel.append(icon("folder-symbolic", 20))
        paths = label("", "message", selectable=True)
        paths.set_markup(tr("Open <tt>Emulation</tt> in your home folder.\n"
                         "Put each ROM in its system’s folder under <tt>roms</tt> and BIOS files in <tt>bios</tt>."))
        panel.append(paths)
        self.emulator_info.set_child(panel)
        self.body.append(self.emulator_info)
        if self.installed_choices.intersection(TV_CHOICES):
            self.body.append(label(shared.TV_BOOT, "message"))

    def phone(self):
        self.body.append(label(PHONE, "wizard-title"))
        self.body.append(style(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), "menu-divider"))
        self.body.append(label("Share files and links with an Android phone or iPhone.", "muted"))
        self.choice_tiles(PHONE_CHOICE, lambda name: True)
        self.phone_info = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN,
                                       transition_duration=220, reveal_child=PHONE in self.selected | self.installed_choices)
        panel = style(Gtk.Box(spacing=10), "emulator-info")
        panel.append(icon("dialog-information-symbolic", 20))
        instructions = label("", "message", selectable=True, hexpand=True)
        panel.append(instructions)
        stores = Gtk.Box(orientation=VERTICAL, spacing=6, valign=CENTER)
        qr = Gtk.Picture(can_shrink=False, halign=CENTER)
        stores.append(qr)
        selector = style(Gtk.Box(homogeneous=True), "linked", "phone-stores")
        stores.append(selector)
        panel.append(stores)
        self.phone_info.set_child(panel)
        self.body.append(self.phone_info)

        def select_store(button, platform, filename, alt, install):
            if button.get_active():
                self.phone_platform = platform
                qr.set_filename(str(ASSETS / filename))
                qr.set_alternative_text(tr(alt))
                instructions.set_text(
                    tr(install) + " " + tr("Connect both devices to the same local network.") + "\n\n" +
                    tr("In KDE Connect, select this computer and request pairing. Accept the request on your desktop.") +
                    "\n\n" + tr("If GSConnect is missing from the desktop menu, sign out and back in."))

        first = None
        for platform, filename, alt, install in (
            ("Android", "kde-connect-google-play-qr.svg", "Scan to get KDE Connect on Google Play",
             "Install KDE Connect from Google Play or F-Droid."),
            ("iOS", "kde-connect-app-store-qr.svg", "Scan to get KDE Connect on the App Store",
             "Install KDE Connect from the App Store and allow local network access."),
        ):
            button = Gtk.ToggleButton(label=platform)
            if first is None:
                first = button
            else:
                button.set_group(first)
            button.connect("toggled", select_store, platform, filename, alt, install)
            selector.append(button)
            button.set_active(platform == self.phone_platform)

    def choice_tiles(self, choices, available):
        tiles = Gtk.Box(spacing=12, homogeneous=True, margin_top=8)
        self.body.append(tiles)
        for name, (runtime, filename) in choices.items():
            already = name in self.installed_choices
            tile = style(Gtk.ToggleButton(active=already or name in self.selected), "tile", name.lower().replace(" ", "-"))
            tile.set_overflow(Gtk.Overflow.HIDDEN)
            supported = available(name)
            tile.set_sensitive(supported and not already)
            if name == PHONE:
                artwork = style(Gtk.Box(height_request=152), "phone-artwork")
                content = style(Gtk.Box(orientation=VERTICAL, spacing=3, hexpand=True), "tile-face")
                artwork.append(content)
                mark = Gtk.Picture.new_for_filename(str(ASSETS / "phone-pair.svg"))
                mark.set_content_fit(Gtk.ContentFit.CONTAIN)
                mark.set_size_request(190, 132)
                mark.set_margin_end(12)
                artwork.append(mark)
            else:
                artwork = Gtk.Overlay(height_request=152, overflow=Gtk.Overflow.HIDDEN)
                artwork.set_child(Gtk.Box())
                mark = style(choice_icon(filename, 152), "tile-mark")
                mark.set_halign(Gtk.Align.END)
                artwork.add_overlay(mark)
                content = style(Gtk.Box(orientation=VERTICAL, spacing=3), "tile-face")
                artwork.add_overlay(content)
                artwork.set_measure_overlay(content, True)
            mark.set_valign(CENTER)
            mark.set_can_target(False)
            mark.set_accessible_role(Gtk.AccessibleRole.PRESENTATION)
            check = style(Gtk.Label(label="✓" if tile.get_active() else "",
                                    halign=Gtk.Align.START), "check")
            content.append(check)
            content.append(Gtk.Box(vexpand=True))
            content.append(label(name, "tile-title"))
            detail = tr(runtime) if supported else tr("Unavailable on this system")
            if already:
                status = "Already enabled" if name in TV_CHOICES else "Already installed"
                detail = f"{tr(runtime)} · {tr(status)}"
            content.append(label(detail, "detail"))
            tile.set_child(artwork)
            tile.connect("toggled", self.toggle_system, name, check)
            tiles.append(tile)

    def reveal_option(self, option, active):
        if active == option.get_reveal_child():
            return
        option.set_reveal_child(active)
        if active and option.get_mapped():
            # Wait for the expanded allocation even with animations off.
            # Don't scroll a page the user has left.
            def after_expand(widget, _clock):
                if not widget.get_reveal_child() or not widget.is_ancestor(self.body):
                    return False
                if not widget.get_child_revealed() or not widget.get_height():
                    return True
                self.scroll.get_child().scroll_to(widget)
                return False
            option.add_tick_callback(after_expand)

    def toggle_system(self, tile, name, check):
        if tile.get_active():
            self.selected.add(name)
        else:
            self.selected.discard(name)
        check.set_text("✓" if tile.get_active() else "")
        if name == "Android":
            if not tile.get_active():
                self.play_check.set_active(False)
            self.reveal_option(self.play_option, tile.get_active())
        elif name == "Windows":
            self.reveal_option(self.docker_info, tile.get_active())
        elif name == PHONE:
            self.reveal_option(self.phone_info, tile.get_active())
        elif name == "Emulators":
            self.reveal_option(self.emulator_info, tile.get_active())

    def toggle_play(self, checkbox):
        if checkbox.get_active() and "Android" in self.selected | self.installed_choices:
            self.selected.add(GOOGLE_PLAY)
        else:
            self.selected.discard(GOOGLE_PLAY)

    def team_message(self):
        self.body.append(label("Your system, your rules.", "wizard-title"))
        apps = label("", "message")
        apps.set_markup(tr("Head over to <b>InfinityConfig</b> to dial in your system settings, "
                        "or browse <b>InfinityApps</b> to load up on awesome apps."))
        self.body.append(apps)
        community = label("", "message")
        community.set_markup(tr("Keep your system updated for fresh bug fixes, and hop into our "
                             '<a href="{url}">Discord</a> or social channels. We’re building '
                             "this together, and we need you!").format(url=DISCORD))
        self.body.append(community)
        signature = label("", "message", margin_top=6)
        signature.set_markup(tr("- Love from Poland 🇵🇱  Your friends, <b>InfinityTeam</b>."))
        self.body.append(signature)

    def review(self):
        title = "Preview complete" if self.complete and self.preview else "Setup complete" if self.complete else "Review your setup"
        self.body.append(label(title, "wizard-title"))
        if self.complete:
            hint = "You can close the wizard."
        elif self.preview:
            hint = "Preview mode checks your selections without installing software."
        elif self.selected:
            hint = "Apply your selected setup options."
        else:
            hint = "Finish to complete your first-run setup."
        self.body.append(label(hint, "subtitle"))
        self.statuses = {}
        group = style(Gtk.Box(orientation=VERTICAL, spacing=14, margin_top=5), "review")
        self.body.append(group)
        if not self.selected:
            group.append(label("No optional software selected.", "message"))
        if "Windows" in self.selected and not self.complete:
            group.append(label(shared.WINBOAT_DOCKER, "message"))
        if any(name in self.selected for name in TV_CHOICES):
            group.append(label("TV mode automatically signs you in to this account.", "message"))
            group.append(label(shared.TV_BOOT, "message"))
            if self.results.get("Steam") == "Enabled":
                group.append(label("TV Mode is installed. Open Steam from the desktop to finish its first update.", "message"))
        for message in self.session_messages.values():
            group.append(label(message, "message"))
        for name in CHOICES:
            if name in self.selected:
                runtime, filename = CHOICES[name]
                row = Gtk.Box(spacing=10)
                row.append(choice_icon(filename, 26))
                row.append(label(f"{tr(name)} · {tr(runtime)}", "item", hexpand=True))
                status = label(self.results.get(name, "Selected"), "detail")
                row.append(status)
                self.statuses[name] = status
                group.append(row)
                if name in MAIL_CLIENTS:
                    addresses = ", ".join(dict.fromkeys(mail["address"] for mail in self.mail_accounts))
                    group.append(label(addresses, "detail", wrap_mode=Pango.WrapMode.WORD_CHAR))

    def build_footer(self):
        bar = style(Gtk.CenterBox(), "footer")
        self.card.append(bar)
        self.back_btn = style(Gtk.Button(label=tr("Back")), "secondary")
        self.back_btn.connect("clicked", self.back)
        bar.set_start_widget(self.back_btn)
        self.dots = Gtk.Box(spacing=5, valign=CENTER)
        for _ in range(PAGE_COUNT):
            self.dots.append(style(Gtk.Box(), "dot"))
        bar.set_center_widget(self.dots)
        self.next_btn = style(Gtk.Button(), "primary")
        self.next_btn.connect("clicked", self.advance)
        bar.set_end_widget(self.next_btn)

    def footer(self):
        self.back_btn.set_visible(self.page > 0 and (self.preview or not self.complete))
        enabled = not self.busy and (not self.wifi or self.wifi.pending is None)
        self.back_btn.set_sensitive(enabled)
        self.next_btn.set_sensitive(enabled)
        self.step.set_text(tr("Step {page} of {total}").format(page=self.page + 1, total=PAGE_COUNT))
        self.dots.set_tooltip_text(self.step.get_text())
        for i, dot in enumerate(self.dots):
            if i == self.page:
                dot.add_css_class("current")
            else:
                dot.remove_css_class("current")
        action = self.wifi.action() if self.wifi else "Next"
        if self.complete:
            action = "Close"
        elif self.page == REVIEW_PAGE:
            action = "Test selections" if self.preview else "Install" if self.selected else "Finish"
        self.next_btn.set_label(tr(action))

    def back(self, *_):
        if self.page == WELCOME or self.busy or (self.complete and not self.preview):
            return
        if self.wifi and (self.wifi.pending is not None or self.wifi.back()):
            return
        self.complete = False
        self.page -= 1
        self.render(Gtk.StackTransitionType.SLIDE_RIGHT)
        (self.back_btn if self.page else self.next_btn).grab_focus()

    def advance(self, *_):
        if self.busy:
            return
        if self.complete:
            self.window.close()
        elif self.wifi and self.wifi.selected:
            self.wifi.connect()
        elif self.page < REVIEW_PAGE:
            self.page += 1
            self.results = {}
            self.render(Gtk.StackTransitionType.SLIDE_LEFT)
            self.next_btn.grab_focus()
        elif (not self.preview and "Android" in self.selected and "Android" not in self.installed_choices
              and shared.offer_android_driver(self.window)):
            return
        else:
            self.busy = True
            self.next_btn.set_sensitive(False)
            self.back_btn.set_sensitive(False)
            self.next_btn.set_label(tr("Working…"))
            self.notice.set_visible(False)
            selected = tuple(k for k in CHOICES if k in self.selected)
            threading.Thread(target=self.apply, args=(selected, self.mail_accounts), daemon=True).start()

    def apply(self, selected, mail_accounts):
        try:
            apply_choices(selected, self.preview, lambda n, s: GLib.idle_add(self.progress, n, s), mail_accounts)
            if not self.preview:
                MARKER.parent.mkdir(parents=True, exist_ok=True)
                MARKER.touch()
            error = None
        except Exception as exc:
            error = str(exc) or type(exc).__name__
        GLib.idle_add(self.finished, error)

    def progress(self, name, status):
        self.results[name] = status
        if name in self.statuses:
            self.statuses[name].set_text(tr(status))
        return False

    def finished(self, error):
        self.busy = False
        self.complete = error is None
        if error:
            for name in self.results:
                if self.results[name] in {"Installing…", "Enabling…", "Configuring…"}:
                    self.results[name] = "Installation interrupted"
        self.render(Gtk.StackTransitionType.CROSSFADE)
        if error:
            self.show_error(tr("Setup could not finish. {error}").format(error=tr(error)))
            self.next_btn.set_label(tr("Retry"))
        elif not self.preview and PHONE in self.selected:
            try:
                shared.phone_settings(self.window.get_display())
            except (GLib.Error, RuntimeError) as exc:
                self.show_error(str(exc))
        if self.selected and not self.preview:
            shared.notify_changed()
        self.next_btn.grab_focus()
        return False

    def close_request(self, *_):
        if self.busy:
            self.show_error("Please wait for the current installation to finish.")
        return self.busy


def main():
    parser = argparse.ArgumentParser(description="InfinityOS first-run wizard")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--preview", action="store_true", help="test selections without installing packages")
    mode.add_argument("--first-run", action="store_true", help="run once on the installed desktop")
    parser.add_argument("--fullscreen", action="store_true", help="also use full screen in preview mode")
    args = parser.parse_args()
    if args.first_run and (MARKER.exists() or getpass.getuser() in {"gnome-initial-setup", "liveuser"}):
        return 0
    return Wizard(preview=args.preview, fullscreen=args.fullscreen).run([sys.argv[0]])


if __name__ == "__main__":
    raise SystemExit(main())
