# SPDX-License-Identifier: GPL-3.0-or-later
"""One local source and encoder, one independently approved WebRTC peer per viewer."""
import json
from pathlib import Path
import re
import signal
import subprocess
import sys
import threading

import gi

for name, version in (('Gtk', '4.0'), ('Adw', '1'), ('Soup', '3.0'),
                      ('Gst', '1.0'), ('GstWebRTC', '1.0'), ('GstSdp', '1.0'),
                      ('GstPbutils', '1.0'), ('GstVideo', '1.0')):
    gi.require_version(name, version)
from gi.repository import Adw, GLib, GLibUnix, Gst, GstPbutils, GstSdp, GstVideo, GstWebRTC, Gtk, Soup

sys.path.insert(0, '/usr/share/fluxcast')
from capture.portal_capture import start_portal_capture, close_portal_capture

SITE = 'https://infinity-share-beta.infinityos.workers.dev'
QUALITY = ((854, 480, 1000000), (1280, 720, 1800000), (1920, 1080, 3500000), (2560, 1440, 6000000))
FPS = (15, 24, 30, 60)
INVITE_SECONDS = 600
AUDIO_LABELS = {'desktop': 'Desktop audio', 'mic': 'Microphone'}
AUDIO_RATE = 96000
FAILED = 'A viewer could not connect directly.'
SCREEN, CAMERA, FILE = range(3)


def cameras():
    devices = []
    for path in sorted(Path('/sys/class/video4linux').glob('video[0-9]*')):
        try:
            if (path / 'index').read_text().strip() != '0':
                continue
            label = (path / 'name').read_text().strip()
            devices.append((f'{label} ({path.name})', '/dev/' + path.name))
        except OSError:
            continue
    return devices


def audio_devices(info, sinks, sources):
    """Keep output monitors out of the microphone list, even if set as default."""
    devices = {}
    for kind, nodes, default, classes in (
            ('desktop', sinks, 'default_sink_name', ('Audio/Sink', 'Audio/Sink/Virtual')),
            ('mic', sources, 'default_source_name', ('Audio/Source', 'Audio/Source/Virtual'))):
        choices = []
        for node in sorted(nodes, key=lambda n: n.get('name') != info.get(default)):
            props = node.get('properties', {})
            name = node.get('name', '')
            if (props.get('media.class') not in classes or not name or name.endswith('.monitor')
                    or name.startswith('@') or name == 'auto_null'):
                continue
            target = name + '.monitor' if kind == 'desktop' else name
            choices.append((node.get('description') or name, target))
        devices[kind] = choices
    return devices


def discover_audio():
    def query(*args):
        return json.loads(subprocess.check_output(
            ['pactl', '-f', 'json', *args], stderr=subprocess.DEVNULL, timeout=2))
    try:
        return audio_devices(query('info'), query('list', 'sinks'), query('list', 'sources'))
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, AttributeError):
        return {'desktop': [], 'mic': []}


def audio_pipeline(enabled, file_source):
    if not enabled:
        return ''
    if file_source:
        start = ('decoder. ! audio/x-raw ! queue ! audioconvert ! audioresample ! '
                 'audio/x-raw,rate=48000,channels=2 ! volume name=volume ! ')
    else:
        # Keep the negotiated track clocked even when both devices are disconnected.
        start = ('audiotestsrc wave=silence is-live=true ! audio/x-raw,rate=48000,channels=2 ! '
                 'audiomixer name=mix ignore-inactive-pads=true latency=30000000 ! audioconvert ! ')
    return (start + f'opusenc bitrate={AUDIO_RATE} ! '
            'appsink name=audio emit-signals=true sync=true max-buffers=4')


class Source:
    """Encode once. appsink clocks file playback and supplies only encoded buffers."""
    def __init__(self, source, quality, fps, audio, stop, path=None, audio_failed=None):
        width, height, _ = quality
        bitrate = target_rate(quality, fps)
        self.outputs = ()
        self.pipeline = Gst.parse_launch(
            source + ' ! video/x-raw ! queue max-size-buffers=4 ! '
            f'videorate max-rate={fps} ! videoconvertscale add-borders=true ! '
            f'video/x-raw,format=I420,width={width},height={height},pixel-aspect-ratio=1/1 ! '
            f'vp8enc deadline=1 cpu-used=8 threads=4 target-bitrate={bitrate} keyframe-max-dist={fps} ! '
            'appsink name=video emit-signals=true sync=true max-buffers=2 ' +
            audio_pipeline(audio, file_source=path is not None))
        self.mix = self.pipeline.get_by_name('mix')
        self.branches = {}
        self.audio_failed = audio_failed
        if path:
            # Paths never enter the GStreamer launch expression.
            self.pipeline.get_by_name('input').set_property('location', str(path))
        self.volume = self.pipeline.get_by_name('volume')
        for kind in ('video', 'audio'):
            sink = self.pipeline.get_by_name(kind)
            if sink:
                sink.connect('new-sample', self.distribute, kind)
        self.bus = self.pipeline.get_bus()
        self.bus.add_signal_watch()
        self.bus.connect('message::error', self.error, stop)
        self.bus.connect('message::latency', lambda *_: self.pipeline.recalculate_latency())
        self.bus.connect('message::eos', lambda *_: stop('The video source ended.'))

    def error(self, bus, message, stop):
        for kind, (branch, _) in list(self.branches.items()):
            if message.src == branch or message.src.has_as_ancestor(branch):
                self.set_input(kind, None)
                if self.audio_failed:
                    self.audio_failed(kind)
                return
        if message.src == self.pipeline or message.src.has_as_ancestor(self.pipeline):
            stop('Could not read the selected video source.')

    def set_input(self, kind, target):
        """Release each disabled input and keep the shared Opus track alive."""
        if kind in self.branches:
            branch, pad = self.branches.pop(kind)
            pad.set_property('mute', True)
            branch.set_state(Gst.State.NULL)
            branch.get_static_pad('src').unlink(pad)
            self.mix.release_request_pad(pad)
            self.pipeline.remove(branch)
        if target is not None:
            # Never reroute a lost output monitor to the default microphone.
            branch = Gst.parse_bin_from_description(
                'pulsesrc name=capture provide-clock=false buffer-time=60000 '
                'stream-properties="props,node.dont-fallback=(string)true,'
                'node.dont-reconnect=(string)true,'
                'node.dont-move=(string)true" ! audio/x-raw ! watchdog timeout=5000 ! '
                'audioconvert ! audioresample ! audio/x-raw,rate=48000,channels=2 ! '
                'queue max-size-time=100000000 leaky=downstream', True)
            branch.get_by_name('capture').set_property('device', target)
            self.pipeline.add(branch)
            pad = self.mix.request_pad_simple('sink_%u')
            self.branches[kind] = (branch, pad)
            try:
                if branch.get_static_pad('src').link(pad) != Gst.PadLinkReturn.OK:
                    raise RuntimeError('Could not link audio input')
                if not branch.sync_state_with_parent():
                    raise RuntimeError('Audio input unavailable')
            except RuntimeError:
                self.set_input(kind, None)
                raise
        for _, pad in self.branches.values():
            pad.set_property('volume', 1 / len(self.branches))

    def start(self):
        if self.pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            raise RuntimeError('Source unavailable')

    def request_keyframe(self):
        # A newly connected peer has no reference frames for VP8 delta buffers.
        pad = self.pipeline.get_by_name('video').get_static_pad('sink')
        pad.push_event(GstVideo.video_event_new_upstream_force_key_unit(Gst.CLOCK_TIME_NONE, True, 0))

    def distribute(self, sink, kind):
        sample = sink.emit('pull-sample')
        if not sample:
            return Gst.FlowReturn.EOS
        buffer = sample.get_buffer()
        for peer in self.outputs:
            peer.push(buffer, kind)
        return Gst.FlowReturn.OK

    def close(self):
        self.outputs = ()
        self.bus.remove_signal_watch()
        self.pipeline.set_state(Gst.State.NULL)
        for kind in list(self.branches):
            self.set_input(kind, None)


class Peer:
    """A slow viewer cannot block capture or another viewer's transport."""
    def __init__(self, audio, send, changed, stop):
        self.send, self.changed, self.stop = send, changed, stop
        self.pending = []
        self.ready = self.answered = self.offered = self.closed = False
        self.audio = audio
        self.keyframe = False
        self.inputs = {}
        # Negotiate before capture starts so the first viewer sees the start of a file.
        specs = [('video', 'video/x-vp8', 'rtpvp8pay pt=96 picture-id-mode=15-bit',
                  'application/x-rtp,media=video,encoding-name=VP8,payload=96,clock-rate=90000')]
        if audio:
            specs.append(('audio', 'audio/x-opus,rate=48000,channels=2,channel-mapping-family=0',
                          'rtpopuspay pt=97',
                          'application/x-rtp,media=audio,encoding-name=OPUS,payload=97,clock-rate=48000'))
        self.pipeline = Gst.parse_launch(
            'webrtcbin name=rtc bundle-policy=max-bundle stun-server=stun://stun.cloudflare.com:3478 ' +
            ' '.join(f'appsrc name={kind} caps={caps} is-live=true do-timestamp=true format=time '
                     f'leaky-type=downstream max-buffers=8 max-bytes=0 ! {pay} ! {rtp} ! rtc.'
                     for kind, caps, pay, rtp in specs))
        self.rtc = self.pipeline.get_by_name('rtc')
        for index, (kind, _, _, rtp) in enumerate(specs):
            self.inputs[kind] = self.pipeline.get_by_name(kind)
            transceiver = self.rtc.get_static_pad(f'sink_{index}').get_property('transceiver')
            transceiver.set_property('direction', GstWebRTC.WebRTCRTPTransceiverDirection.SENDONLY)
            transceiver.set_property('codec-preferences', Gst.Caps.from_string(rtp))
        self.rtc.connect('on-ice-candidate', self.candidate)
        self.rtc.connect('notify::connection-state', lambda *_: GLib.idle_add(self.connection))
        self.bus = self.pipeline.get_bus()
        self.bus.add_signal_watch()
        self.bus.connect('message::error', lambda *_: stop(FAILED))

    def push(self, buffer, kind):
        if self.closed or not self.ready:
            return
        if kind == 'video' and not self.keyframe:
            if buffer.has_flags(Gst.BufferFlags.DELTA_UNIT):
                return
            self.keyframe = True
        # Share memory without reusing the original clock or mutating another peer's buffer.
        frame = buffer.copy_region(Gst.BufferCopyFlags.MEMORY | Gst.BufferCopyFlags.FLAGS,
                                   0, buffer.get_size())
        frame.duration = buffer.duration
        self.inputs[kind].emit('push-buffer', frame)

    def start(self):
        if self.pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            self.stop(FAILED)
            return
        self.offer()

    def candidate(self, rtc, index, candidate):
        if candidate and not self.closed:
            GLib.idle_add(self.send, {'type': 'ice', 'candidate': candidate, 'index': index})

    def offer(self):
        if self.offered or self.closed:
            return
        self.offered = True
        promise = Gst.Promise.new_with_change_func(self.offer_ready, None, None)
        self.rtc.emit('create-offer', None, promise)

    def offer_ready(self, promise, *_):
        reply = promise.get_reply()
        offer = reply.get_value('offer') if reply else None
        if not offer:
            GLib.idle_add(self.stop, FAILED)
            return
        GLib.idle_add(self.publish, offer.copy())

    def publish(self, offer):
        if not self.closed:
            self.rtc.emit('set-local-description', offer, None)
            self.send({'type': 'offer', 'sdp': offer.sdp.as_text()})

    def receive(self, message):
        if message['type'] == 'ice':
            index = message.get('index', 0)
            if index not in range(1 + self.audio):
                self.stop(FAILED)
                return
            if self.answered:
                self.rtc.emit('add-ice-candidate', index, message['candidate'])
            else:
                self.pending.append((index, message['candidate']))
        elif message['type'] == 'answer' and not self.answered:
            result, sdp = GstSdp.SDPMessage.new_from_text(message['sdp'])
            expected = ['video', 'audio'] if self.audio else ['video']
            if result != GstSdp.SDPResult.OK or [
                    sdp.get_media(i).get_media() for i in range(sdp.medias_len())] != expected:
                self.stop(FAILED)
                return
            answer = GstWebRTC.WebRTCSessionDescription.new(GstWebRTC.WebRTCSDPType.ANSWER, sdp)
            self.rtc.emit('set-remote-description', answer, None)
            self.answered = True
            for index, candidate in self.pending:
                self.rtc.emit('add-ice-candidate', index, candidate)
            self.pending.clear()

    def connection(self):
        if not self.closed:
            state = self.rtc.get_property('connection-state').value_nick
            if state == 'connected' and not self.ready:
                self.ready = True
                self.changed()
            elif state in ('failed', 'closed', 'disconnected'):
                self.stop(FAILED)

    def close(self):
        self.closed = True
        self.bus.remove_signal_watch()
        self.pipeline.set_state(Gst.State.NULL)


def choice(title, entries, default=0):
    return Adw.ComboRow(title=title, model=Gtk.StringList.new(entries), selected=default)


def button(text, style=None):
    return Gtk.Button(label=text, valign=Gtk.Align.CENTER, css_classes=[style] if style else [])


def wide_sizes(geometries):
    """GDK monitor sizes are logical pixels. Match the shape before applying scale."""
    sizes = set()
    for w, h, scale in geometries:
        if h <= 0 or scale <= 0 or not 2.25 <= w / h <= 2.45:
            continue
        width, height = (2 * round(n * scale / 2) for n in (w, h))
        # Fractional scaling may round a logical edge by a pixel.
        for x, y in ((2560, 1080), (3440, 1440), (3840, 1600), (5120, 2160)):
            if abs(width - x) <= 2 and abs(height - y) <= 2:
                width, height = x, y
                break
        if width and height:
            sizes.add((width, height))
    return sorted(sizes)


def wide_presets(sizes):
    # The marketed 21:9 modes have slightly different ratios. Offer exact
    # native modes plus a lightweight 720-line version of the display.
    widest, height = max(sizes)
    modes = {(round(360 * widest / height) * 2, 720)}
    for w, h in ((2560, 1080), (3440, 1440), *sizes):
        if w <= min(widest, 5120) and 720 <= h <= 2160:
            modes.add((w, h))
    return tuple((w, h, round(w * h * 1.65 / 100000) * 100000) for w, h in sorted(modes))


def target_rate(quality, fps):
    return quality[2] * 3 // 2 if fps > 30 else quality[2]


def selector(labels, active, icons=()):
    group = Adw.ToggleGroup(homogeneous=True)
    for i, label in enumerate(labels):
        item = Adw.Toggle(label=label)
        if icons:
            item.set_child(Adw.ButtonContent(icon_name=icons[i], label=label))
        group.add(item)
    group.set_active(active)
    return group


def landscape(area, cr, width, height):
    """Decorative dusk skyline. Never opens a capture device."""
    import cairo
    from math import tau
    cr.save()
    cr.scale(width / 460, height / 136)
    sky = cairo.LinearGradient(235, 0, 305, 125)
    for pos, rgb in [(0, (0.18, 0.13, 0.36)), (.48, (.44, .29, .68)),
                     (.8, (.90, .53, .69)), (1, (1, .77, .59))]:
        sky.add_color_stop_rgb(pos, *rgb)
    cr.set_source(sky)
    cr.paint()
    for i in range(53):
        x, y = 207 + (i * 73) % 253, 7 + (i * i * 7 + i * 11) % 61
        cr.set_source_rgba(1, .96, 1, .4 + (i % 5) / 10)
        cr.arc(x, y, .45 + (i % 4) * .15, 0, tau)
        cr.fill()
    x, y = 367, 58
    glow = cairo.RadialGradient(x, y, 14, x, y, 55)
    glow.add_color_stop_rgba(0, 1, .75, .65, .56)
    glow.add_color_stop_rgba(1, 1, .65, .72, 0)
    cr.set_source(glow)
    cr.paint()
    cr.set_source_rgb(1, .9, .8)
    cr.arc(x, y, 19, 0, tau)
    cr.fill()
    for color, ridge in [
        ((.48,.33,.68), [(180,91),(243,59),(284,85),(310,70),(319,72),(340,58),
                         (364,77),(372,75),(419,48),(433,56),(460,43)]),
        ((.32,.23,.55), [(190,78),(245,74),(273,64),(328,98),(359,90),(390,74),
                         (403,77),(431,56),(460,75)]),
        ((.21,.16,.41), [(213,103),(267,86),(283,91),(307,83),(342,106),
                         (362,108),(398,91),(427,87),(460,66)]),
        ((.12,.10,.27), [(170,84),(269,100),(301,118),(350,126),(399,111),(460,83)]),
    ]:
        cr.set_source_rgb(*color)
        cr.move_to(0,136)
        for px, py in ridge:
            cr.line_to(px,py)
        cr.line_to(460,136)
        cr.fill()
    fade = cairo.LinearGradient(105, 0, 365, 0)
    for pos, a in [(0,1),(.48,.93),(.8,.42),(1,0)]:
        fade.add_color_stop_rgba(pos,.125,.095,.265,a)
    cr.set_source(fade)
    cr.paint()
    cr.restore()


class Share:
    def __init__(self):
        Adw.init()
        Gst.init(None)
        self.loop = GLib.MainLoop()
        self.done = self.picking = self.has_audio = False
        self.socket = self.capture = self.source = self.timer = self.link = self.path = None
        self.expires_at = self.copy_timer = None
        self.viewers = {}
        self.session = Soup.Session(timeout=20)
        self.window = Adw.Window(title='Infinity Share', default_width=504)
        self.window.connect('close-request', self.quit)
        view = Adw.ToolbarView()
        view.add_top_bar(Adw.HeaderBar())
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16,
                      margin_top=6, margin_bottom=18, margin_start=22, margin_end=22)
        self.kind = selector(['Screen', 'Webcam', 'File'], SCREEN,
                             ['video-display-symbolic', 'camera-web-symbolic', 'video-x-generic-symbolic'])
        box.append(self.kind)
        banner = Gtk.Overlay(overflow=Gtk.Overflow.HIDDEN, css_classes=['card'])
        backdrop = Gtk.DrawingArea(content_height=116)
        backdrop.set_draw_func(landscape)
        banner.set_child(backdrop)
        captions = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6,
                           margin_start=20, margin_end=16, margin_top=18, margin_bottom=18,
                           valign=Gtk.Align.CENTER, halign=Gtk.Align.START)
        self.title = Gtk.Label(css_classes=['title-1'], xalign=0, wrap=True)
        self.detail = Gtk.Label(wrap=True, max_width_chars=32, xalign=0)
        captions.append(self.title)
        captions.append(self.detail)
        banner.add_overlay(captions)
        banner.set_measure_overlay(captions, True)
        style = Gtk.CssProvider()
        style.load_from_string('.share-caption { color: white; } .share-note { color: #e2defa; }')
        for widget, name in [(self.title, 'share-caption'), (self.detail, 'share-note')]:
            widget.add_css_class(name)
        Gtk.StyleContext.add_provider_for_display(self.window.get_display(), style,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        box.append(banner)

        self.sources = Adw.PreferencesGroup()
        self.devices = cameras()
        self.camera = choice('Camera', [name for name, _ in self.devices] or ['No camera detected'])
        self.file = Adw.ActionRow(title='Choose a video…', activatable=True)
        self.file.add_suffix(Gtk.Image(icon_name='document-open-symbolic'))
        self.file.connect('activated', self.choose_file)
        self.sources.add(self.camera)
        self.sources.add(self.file)
        box.append(self.sources)

        self.options = Adw.PreferencesGroup(title='Video quality')
        self.estimate = Gtk.Label(css_classes=['dim-label', 'caption'])
        self.options.set_header_suffix(self.estimate)
        self.aspect = selector(['16:9', '21:9'], 0)
        self.aspect.set_valign(Gtk.Align.CENTER)
        self.aspect.set_size_request(166, -1)
        self.aspect_row = Adw.ActionRow(title='Aspect ratio')
        self.aspect_row.add_suffix(self.aspect)
        self.quality = choice('Resolution', [])
        self.rate = selector([str(value) for value in FPS], 2)
        self.rate.set_valign(Gtk.Align.CENTER)
        self.rate_row = Adw.ActionRow(title='Frame rate (fps)')
        self.rate_row.add_suffix(self.rate)
        for row in (self.aspect_row, self.quality, self.rate_row):
            self.options.add(row)
        box.append(self.options)
        self.audio_group = Adw.PreferencesGroup(title='Audio')
        self.refresh = Gtk.Button(icon_name='view-refresh-symbolic', css_classes=['flat', 'circular'],
                                  tooltip_text='Refresh audio devices')
        self.refresh.connect('clicked', self.refresh_audio)
        self.audio_group.set_header_suffix(self.refresh)
        self.inputs = {}
        self.menus = {}
        self.selected = {}
        self.allowed = {}
        for kind, title in AUDIO_LABELS.items():
            row = Adw.SwitchRow(title=title, active=False, use_markup=False, subtitle_lines=1)
            icon = 'audio-volume-high-symbolic' if kind == 'desktop' else 'audio-input-microphone-symbolic'
            row.add_prefix(Gtk.Image(icon_name=icon))
            menu = Gtk.MenuButton(icon_name='pan-down-symbolic', valign=Gtk.Align.CENTER,
                                  css_classes=['flat'], visible=False, tooltip_text='Choose device')
            row.add_suffix(menu)
            row.connect('notify::active', self.input_changed, kind)
            self.inputs[kind] = row
            self.menus[kind] = menu
            self.audio_group.add(row)
        self.audio = Adw.SwitchRow(title='Share file audio', active=True)
        self.audio.connect('notify::active', self.sound)
        self.audio_group.add(self.audio)
        box.append(self.audio_group)
        self.stats = Adw.PreferencesGroup(visible=False)
        self.invite = Adw.ActionRow(title='Invitation')
        self.invite.add_prefix(Gtk.Image(icon_name='insert-link-symbolic'))
        self.clock = Gtk.Label(css_classes=['numeric'])
        self.invite.add_suffix(self.clock)
        self.stats.add(self.invite)
        box.append(self.stats)
        self.people = Adw.PreferencesGroup(title='Viewers', visible=False)
        self.upload = Gtk.Label(css_classes=['dim-label', 'caption'])
        self.people.set_header_suffix(self.upload)
        box.append(self.people)
        note = Gtk.Box(spacing=10, margin_start=3, margin_end=3)
        note.append(Gtk.Image(icon_name='channel-secure-symbolic', pixel_size=18))
        self.notice = Gtk.Label(wrap=True, xalign=0, hexpand=True, css_classes=['dim-label'])
        note.append(self.notice)
        box.append(note)
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=box,
                                      propagate_natural_height=True, max_content_height=742)
        view.set_content(scroller)
        actions = Gtk.Box(spacing=12, homogeneous=True, margin_top=12, margin_bottom=16,
                          margin_start=22, margin_end=22)
        self.action = button('Generate Link', 'suggested-action')
        self.action.add_css_class('pill')
        self.action.connect('clicked', self.activate)
        self.cancel = button('Cancel', 'pill')
        self.cancel.connect('clicked', self.quit)
        actions.append(self.cancel)
        actions.append(self.action)
        view.add_bottom_bar(actions)
        self.window.set_content(view)
        self.auto_height = None
        self.presets = ()
        self.saved = {}
        self.current_format = None
        self.monitors = self.window.get_display().get_monitors()
        self.monitor_signals = []
        self.watch = self.monitors.connect('items-changed', self.watch_monitors)
        self.watch_monitors()
        self.refresh_audio()
        self.kind.connect('notify::active', self.configure)
        self.aspect.connect('notify::active', self.configure)
        self.quality.connect('notify::selected', self.estimate_rate)
        self.rate.connect('notify::active', self.estimate_rate)
        self.quit_signal = GLibUnix.signal_add(GLib.PRIORITY_HIGH, signal.SIGTERM, self.quit)

    def unwatch(self):
        for monitor, handler in self.monitor_signals:
            monitor.disconnect(handler)
        self.monitor_signals.clear()

    def watch_monitors(self, *_):
        self.unwatch()
        for monitor in self.monitors:
            for prop in ('geometry', 'scale'):
                self.monitor_signals.append((monitor, monitor.connect('notify::' + prop, self.displays_changed)))
        self.displays_changed()

    def displays_changed(self, *_):
        if self.done or not self.options.get_visible():
            return
        modes = []
        for monitor in self.monitors:
            rect = monitor.get_geometry()
            modes.append((rect.width, rect.height, monitor.get_scale()))
        self.sizes = wide_sizes(modes)
        if not self.presets:
            self.aspect.set_active(int(bool(self.sizes) and len(modes) == 1))
        self.configure()

    def configure(self, *_):
        if self.done or not self.options.get_visible():
            return
        kind = self.kind.get_active()
        self.sources.set_visible(kind != SCREEN)
        self.camera.set_visible(kind == CAMERA)
        self.file.set_visible(kind == FILE)
        if self.current_format and self.current_format[0] != kind:
            for row in self.inputs.values():
                row.set_active(False)
        self.audio_group.set_visible(kind != FILE or self.has_audio)
        self.audio.set_visible(kind == FILE)
        self.refresh.set_visible(kind != FILE)
        for row in self.inputs.values():
            row.set_visible(kind != FILE)
        self.action.set_sensitive(kind == SCREEN or (kind == CAMERA and bool(self.devices))
                                  or (kind == FILE and bool(self.path)))
        self.title.set_text(['Screen or window', 'Webcam', 'Video file'][kind])
        self.detail.set_text([
            'Approve a viewer, then choose a screen or window in GNOME.',
            'Your camera starts when the first approved viewer connects.',
            'Playback starts when the first viewer connects. Others join live.'
        ][kind])
        self.notice.set_text('You approve each viewer. Links expire in 10 minutes and allow up to 4 viewers.')
        available = kind == SCREEN and bool(self.sizes)
        self.aspect_row.set_visible(available)
        wide = available and self.aspect.get_active() == 1
        modes = wide_presets(self.sizes) if wide else QUALITY
        if modes != self.presets or (kind, wide) != self.current_format:
            index = self.quality.get_selected()
            if index < len(self.presets):
                self.saved[self.current_format] = self.presets[index]
            self.presets = modes
            self.current_format = kind, wide
            previous = self.saved.get(self.current_format)
            index = modes.index(previous) if previous in modes else (0 if wide else 1)
            self.quality.set_model(Gtk.StringList.new([f'{w} × {h}' for w, h, _ in modes]))
            self.quality.set_selected(index)
        self.estimate_rate()
        self.fit_content()

    def fit_content(self):
        # Keep a manually resized window at the size the user chose.
        width, height = self.window.get_default_size()
        if self.window.is_maximized() or (self.auto_height and height not in (-1, self.auto_height)):
            return
        _, natural, *_ = self.window.get_content().measure(Gtk.Orientation.VERTICAL, width)
        self.auto_height = natural
        self.window.set_default_size(width, natural)

    def estimate_rate(self, *_):
        index = self.quality.get_selected()
        if index < len(self.presets):
            rate = target_rate(self.presets[index], FPS[self.rate.get_active()])
            if self.has_track():
                rate += AUDIO_RATE
            self.estimate.set_text(f'≈ {rate / 1e6:.3g} Mbps per viewer')

    def choose_file(self, *_):
        dialog = Gtk.FileDialog(title='Choose a local video')
        dialog.open(self.window, None, self.file_selected)

    def file_selected(self, dialog, result):
        try:
            path = dialog.open_finish(result).get_path()
        except GLib.Error:
            return
        self.path = None
        self.has_audio = False
        self.configure()
        self.file.set_subtitle('Checking video…')
        self.file.set_sensitive(False)
        threading.Thread(target=self.inspect_file, args=(path,), daemon=True).start()

    def inspect_file(self, path):
        try:
            file = Path(path)
            if not file.is_file():
                raise ValueError()
            info = GstPbutils.Discoverer.new(8 * Gst.SECOND).discover_uri(file.as_uri())
            if not any(not stream.is_image() for stream in info.get_video_streams()):
                raise ValueError()
            GLib.idle_add(self.file_ready, file, bool(info.get_audio_streams()))
        except (ValueError, TypeError, OSError, GLib.Error):
            GLib.idle_add(self.file_ready, None, False)

    def file_ready(self, path, audio):
        if self.done or not self.options.get_visible():
            return
        self.file.set_sensitive(True)
        self.path, self.has_audio = path, audio
        self.file.set_use_markup(False)
        self.file.set_subtitle_lines(1)
        self.file.set_title('Video file' if path else 'Choose a video…')
        self.file.set_subtitle((path.name + ('' if audio else ' · Silent')) if path
                               else 'Select a supported local video file.')
        self.configure()

    def refresh_audio(self, *_):
        self.refresh.set_sensitive(False)
        for row in self.inputs.values():
            row.set_active(False)
            row.set_sensitive(False)
            row.set_subtitle('Finding devices…')

        def load():
            GLib.idle_add(self.audio_ready, discover_audio())
        threading.Thread(target=load, daemon=True).start()

    def audio_ready(self, devices):
        if self.done or not self.options.get_visible():
            return
        self.refresh.set_sensitive(True)
        self.selected.clear()
        for kind, choices in devices.items():
            row = self.inputs[kind]
            menu = self.menus[kind]
            row.set_sensitive(bool(choices))
            menu.set_visible(len(choices) > 1)
            if not choices:
                row.set_subtitle('No output found' if kind == 'desktop' else 'No microphone found')
                continue
            self.choose_audio(None, kind, choices[0])
            if len(choices) > 1:
                box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
                for device in choices:
                    pick = button(device[0], 'flat')
                    pick.connect('clicked', self.choose_audio, kind, device)
                    box.append(pick)
                scroller = Gtk.ScrolledWindow(child=box, propagate_natural_height=True,
                                              propagate_natural_width=True, max_content_height=260,
                                              max_content_width=340)
                menu.set_popover(Gtk.Popover(child=scroller))

    def choose_audio(self, button, kind, device):
        if not self.options.get_visible():
            return
        if button:
            self.menus[kind].popdown()
        name, target = device
        self.selected[kind] = target
        self.inputs[kind].set_subtitle(f'All apps on {name}' if kind == 'desktop' else name)

    def has_track(self):
        if self.kind.get_active() == FILE:
            return self.has_audio
        return any(row.get_active() for row in self.inputs.values())

    def input_changed(self, row, prop, kind):
        if self.done:
            return
        if self.options.get_visible():
            self.estimate_rate()
        elif self.source and kind in self.allowed:
            try:
                self.source.set_input(kind, self.allowed[kind] if row.get_active() else None)
            except (GLib.Error, RuntimeError):
                self.input_failed(kind)

    def input_failed(self, kind):
        if not self.done:
            row = self.inputs[kind]
            row.set_active(False)
            row.set_sensitive(False)
            row.set_subtitle('Device unavailable · Sharing continues without it')

    def sound(self, *_):
        if self.source and self.source.volume:
            self.source.volume.set_property('mute', not self.audio.get_active())

    def run(self):
        self.window.present()
        self.loop.run()

    def activate(self, *_):
        if self.done or not self.action.get_visible() or not self.action.get_sensitive():
            return
        if self.link:
            self.window.get_clipboard().set(self.link)
            self.action.set_label('Link Copied')
            if self.copy_timer:
                GLib.source_remove(self.copy_timer)
            self.copy_timer = GLib.timeout_add(2000, self.reset_copy)
            return
        self.mode = self.kind.get_active()
        # Freeze the list of permitted devices at invitation time. The user can
        # disconnect and reconnect these devices without WebRTC renegotiation.
        self.with_audio = self.has_track()
        self.audio_group.set_visible(self.with_audio)
        self.refresh.set_visible(False)
        for kind, row in self.inputs.items():
            self.menus[kind].set_visible(False)
            if self.mode != FILE and row.get_active():
                self.allowed[kind] = self.selected[kind]
            else:
                row.set_visible(False)
        self.resolution = self.presets[self.quality.get_selected()]
        self.fps = FPS[self.rate.get_active()]
        self.label = (f'{self.title.get_text()}\n{self.resolution[0]} × {self.resolution[1]} · {self.fps} fps')
        self.action.set_visible(False)
        self.options.set_visible(False)
        self.kind.set_visible(False)
        self.sources.set_visible(False)
        self.title.set_text('Creating invitation…')
        self.cancel.grab_focus()
        self.detail.set_text(self.label)
        self.fit_content()
        self.timer = GLib.timeout_add_seconds(25, self.expire)
        message = Soup.Message.new('GET', SITE.replace('http', 'ws', 1) + '/group')
        self.session.websocket_connect_async(message, None, None, GLib.PRIORITY_DEFAULT, None, self.opened)

    def reset_copy(self):
        self.copy_timer = None
        self.action.set_label('Copy Link')

    def tick(self):
        remaining = (self.expires_at - GLib.get_monotonic_time() + 999999) // 1000000
        if remaining <= 0:
            self.clock.set_text('Expired')
            self.expire()
            return False
        self.clock.set_text(f'{remaining // 60}:{remaining % 60:02d} left')
        return True

    def expire(self):
        self.timer = None
        self.action.set_visible(False)
        self.link = None
        if not self.viewers:
            self.stop('The invitation expired or the service is unavailable. Try a new link.')
        else:
            self.update()

    def opened(self, session, result):
        try:
            self.socket = session.websocket_connect_finish(result)
        except GLib.Error:
            self.stop('The free service is unavailable. Try again later.')
            return
        if self.done:
            self.socket.close(1000, 'Ended')
            return
        self.socket.set_max_incoming_payload_size(65536)
        self.socket.connect('message', self.receive)
        self.socket.connect('closed', lambda *_: self.stop('The connection closed.'))
        self.socket.connect('error', lambda *_: self.stop('The connection closed.'))

    def send(self, peer, data):
        if not self.done and peer in self.viewers and self.socket.get_state() == Soup.WebsocketState.OPEN:
            self.socket.send_text(json.dumps({**data, 'peer': peer}))

    def receive(self, socket, kind, data):
        if self.done:
            return
        try:
            message = json.loads(data.get_data())
            if message['type'] == 'invite' and self.expires_at is None and re.fullmatch('[a-f0-9]{64}', message['id']):
                self.link = SITE + '/#' + message['id']
                GLib.source_remove(self.timer)
                self.expires_at = GLib.get_monotonic_time() + INVITE_SECONDS * 1000000
                self.tick()
                self.timer = GLib.timeout_add(1000, self.tick)
                self.action.set_label('Copy Link')
                self.action.set_visible(True)
                self.cancel.set_label('End Session')
                self.update()
                return
            peer = message['peer']
            if message['type'] == 'joined' and re.fullmatch('[0-9]{6}', message['code']):
                self.join(peer, message['code'])
            elif peer in self.viewers:
                if message['type'] == 'left':
                    self.remove(peer, notify=False)
                elif self.viewers[peer]['peer']:
                    self.viewers[peer]['peer'].receive(message)
        except (ValueError, TypeError, KeyError, GLib.Error):
            self.stop('Could not read the connection request.')

    def update(self, info=None):
        if self.done:
            return
        live = sum(1 for v in self.viewers.values() if v['peer'] and v['peer'].ready)
        pending = any(not v['approved'] for v in self.viewers.values())
        self.title.set_text('Sharing live' if live else 'Choose a screen' if self.picking
                            else 'Viewer request' if pending else 'Connecting…' if self.viewers
                            else 'Your link is ready')
        self.detail.set_text(self.label)
        self.stats.set_visible(True)
        self.people.set_visible(bool(self.viewers))
        self.people.set_title(f'Viewers · {len(self.viewers)} of 4')
        rate = target_rate(self.resolution, self.fps) + (AUDIO_RATE if self.with_audio else 0)
        self.upload.set_text(f'≈ {live * rate / 1e6:.3g} Mbps upload' if live else '')
        if pending:
            note = 'Confirm the six-digit code privately before approving. Viewers can see your IP address.'
        elif not self.link:
            note = 'The link has expired. Existing viewers can keep watching.'
        elif live:
            note = 'Remove a viewer at any time or stop sharing for everyone.'
        else:
            note = 'Send the link privately. You approve each viewer before they can watch.'
        self.notice.set_text(info or note)
        self.cancel.set_label('Stop Sharing' if live else 'End Session')
        if live:
            self.cancel.add_css_class('destructive-action')
        else:
            self.cancel.remove_css_class('destructive-action')
        self.fit_content()
        if pending:
            self.window.present()

    def join(self, key, code):
        if key in self.viewers:
            return
        row = Adw.ActionRow(title=code, subtitle='Waiting for approval')
        approve, deny = button('Approve', 'suggested-action'), button('Decline')
        approve.connect('clicked', lambda *_: self.approve(key))
        deny.connect('clicked', lambda *_: self.remove(key))
        row.add_suffix(deny)
        row.add_suffix(approve)
        self.people.add(row)
        self.viewers[key] = dict(row=row, approve=approve, deny=deny, approved=False, peer=None, timer=None)
        self.deadline(key, 180)
        self.update()

    def deadline(self, key, seconds):
        entry = self.viewers[key]
        if entry['timer']:
            GLib.source_remove(entry['timer'])
        entry['timer'] = None
        if seconds:
            def expired():
                entry['timer'] = None
                self.remove(key, 'Viewer request timed out.')
            entry['timer'] = GLib.timeout_add_seconds(seconds, expired)

    def approve(self, key):
        entry = self.viewers.get(key)
        if not entry or entry['approved'] or self.done:
            return
        entry['approved'] = True
        entry['row'].set_subtitle('Connecting…')
        entry['approve'].set_visible(False)
        entry['deny'].set_label('Remove')
        self.send(key, {'type': 'approve'})
        if self.mode == SCREEN and not self.capture:
            if not self.picking:
                self.picking = True
                threading.Thread(target=self.pick, daemon=True).start()
        else:
            self.connect(key)
        self.update()

    def pick(self):
        try:
            capture = start_portal_capture(allow_window=True)
        except Exception:
            GLib.idle_add(self.stop, 'Screen selection was cancelled or unavailable.')
            return
        capture.on_closed = lambda: GLib.idle_add(self.stop, 'Screen capture ended.')
        GLib.idle_add(self.selected, capture)

    def selected(self, capture):
        if self.done:
            close_portal_capture(capture)
            return
        self.picking = False
        self.capture = capture
        for key in list(self.viewers):
            if key in self.viewers and self.viewers[key]['approved']:
                self.connect(key)
        self.update()

    def connect(self, key):
        self.deadline(key, 45)
        try:
            peer = Peer(self.with_audio, lambda data: self.send(key, data),
                        lambda: self.connected(key), lambda reason: self.remove(key, reason))
            self.viewers[key]['peer'] = peer
            peer.start()
        except (GLib.Error, AttributeError, TypeError):
            self.remove(key, FAILED)

    def make_source(self):
        path = None
        if self.mode == CAMERA:
            device = self.devices[self.camera.get_selected()][1]
            source = f'v4l2src device={device} do-timestamp=true ! decodebin'
        elif self.mode == FILE:
            path = self.path
            source = 'filesrc name=input ! decodebin name=decoder'
        else:
            source = (f'pipewiresrc fd={self.capture.pw_fd} path={self.capture.pw_node_id} '
                      'do-timestamp=true always-copy=true keepalive-time=500')
        return Source(source, self.resolution, self.fps, self.with_audio, self.stop, path, self.input_failed)

    def connected(self, key):
        if self.done or key not in self.viewers:
            return
        self.deadline(key, 0)
        self.viewers[key]['row'].set_subtitle('Live')
        first = self.source is None
        try:
            if first:
                self.source = self.make_source()
                self.sound()
            self.outputs()
            if first:
                self.source.start()
                for kind in self.allowed:
                    self.input_changed(self.inputs[kind], None, kind)
            else:
                self.source.request_keyframe()
        except (GLib.Error, RuntimeError, TypeError, AttributeError):
            self.stop('Could not open this video source. Try another source or resolution.')
            return
        self.update()

    def outputs(self):
        if self.source:
            self.source.outputs = tuple(v['peer'] for v in self.viewers.values()
                                        if v['peer'] and v['peer'].ready)

    def remove(self, key, reason=None, notify=True):
        if key not in self.viewers or self.done:
            return
        self.deadline(key, 0)
        if notify:
            self.send(key, {'type': 'remove'})
        entry = self.viewers.pop(key)
        self.people.remove(entry['row'])
        self.outputs()
        if entry['peer']:
            entry['peer'].close()
        if (entry['approved'] and not any(v['approved'] for v in self.viewers.values())) or (
                not self.link and not self.viewers):
            self.stop(reason or 'The last approved viewer left.')
        else:
            self.update(reason)

    def stop(self, reason=None):
        if self.done:
            return
        self.done = True
        self.monitors.disconnect(self.watch)
        self.unwatch()
        if self.copy_timer:
            GLib.source_remove(self.copy_timer)
        if self.timer:
            GLib.source_remove(self.timer)
        if self.source:
            self.source.close()
        for key, entry in self.viewers.items():
            self.deadline(key, 0)
            if entry['peer']:
                entry['peer'].close()
        self.viewers.clear()
        if self.socket and self.socket.get_state() == Soup.WebsocketState.OPEN:
            self.socket.close(1000, 'Ended')
        if self.capture:
            close_portal_capture(self.capture)
        if reason:
            # Let Shell show the reason and immediately release the menu for another session.
            print('Sharecast ended: ' + reason, flush=True)
            self.loop.quit()

    def quit(self, *_):
        self.stop()
        self.loop.quit()
        return False


if __name__ == '__main__':
    Share().run()
