# SPDX-License-Identifier: GPL-3.0-or-later
"""One local source and encoder, one independently approved WebRTC peer per viewer."""
import json
from pathlib import Path
import re
import signal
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


class Source:
    """Encode once. appsink clocks file playback and supplies only encoded buffers."""
    def __init__(self, source, quality, fps, audio, stop, path=None):
        width, height, bitrate = quality
        if fps > 30:
            bitrate = bitrate * 3 // 2
        self.outputs = ()
        self.pipeline = Gst.parse_launch(
            source + ' ! video/x-raw ! queue max-size-buffers=4 ! '
            f'videorate max-rate={fps} ! videoconvertscale add-borders=true ! '
            f'video/x-raw,format=I420,width={width},height={height},pixel-aspect-ratio=1/1 ! '
            f'vp8enc deadline=1 cpu-used=8 threads=4 target-bitrate={bitrate} keyframe-max-dist={fps} ! '
            'appsink name=video emit-signals=true sync=true max-buffers=2 ' +
            ('decoder. ! audio/x-raw ! queue ! audioconvert ! audioresample ! '
             'audio/x-raw,rate=48000,channels=2 ! volume name=volume ! opusenc bitrate=96000 ! '
             'appsink name=audio emit-signals=true sync=true max-buffers=4' if audio else ''))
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
        self.bus.connect('message::error', lambda *_: stop('Could not read the selected video source.'))
        self.bus.connect('message::eos', lambda *_: stop('The video source ended.'))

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


class Share:
    def __init__(self):
        Adw.init()
        Gst.init(None)
        self.loop = GLib.MainLoop()
        self.done = self.picking = self.has_audio = False
        self.socket = self.capture = self.source = self.timer = self.link = self.path = None
        self.viewers = {}
        self.session = Soup.Session(timeout=20)
        self.window = Adw.Window(title='Infinity Share', default_width=470, default_height=588)
        self.window.connect('close-request', self.quit)
        view = Adw.ToolbarView()
        view.add_top_bar(Adw.HeaderBar())
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                      margin_top=8, margin_bottom=20, margin_start=22, margin_end=22)
        self.icon = Gtk.Image(pixel_size=40)
        box.append(self.icon)
        self.title = Gtk.Label(label='Share video', css_classes=['title-1'])
        self.detail = Gtk.Label(wrap=True, max_width_chars=44, justify=Gtk.Justification.CENTER)
        self.options = Adw.PreferencesGroup()
        self.kind = choice('Video source', ['Screen or window', 'Webcam', 'Local video file'])
        self.devices = cameras()
        self.camera = choice('Camera', [name for name, _ in self.devices] or ['No camera detected'])
        self.file = Adw.ActionRow(title='Choose a video…', activatable=True)
        self.file.add_suffix(Gtk.Image(icon_name='document-open-symbolic'))
        self.file.connect('activated', self.choose_file)
        self.quality = choice('Resolution', [f'{w} × {h}' for w, h, _ in QUALITY], 1)
        self.rate = choice('Frame rate', [f'{fps} fps' for fps in FPS], 2)
        for row in (self.kind, self.camera, self.file, self.quality, self.rate):
            self.options.add(row)
        self.audio_group = Adw.PreferencesGroup()
        self.audio = Adw.SwitchRow(title='Share file audio', active=True)
        self.audio.connect('notify::active', self.sound)
        self.audio_group.add(self.audio)
        self.people = Adw.PreferencesGroup(title='Viewers', visible=False)
        self.notice = Gtk.Label(wrap=True, visible=False, max_width_chars=44,
                                justify=Gtk.Justification.CENTER, css_classes=['dim-label'])
        self.action = button('Generate Link', 'suggested-action')
        self.action.add_css_class('pill')
        self.action.connect('clicked', self.activate)
        self.cancel = button('Cancel', 'pill')
        self.cancel.connect('clicked', self.quit)
        for child in (self.title, self.detail, self.options, self.audio_group,
                      self.notice, self.people):
            box.append(child)
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=box)
        view.set_content(scroller)
        actions = Gtk.Box(spacing=10, homogeneous=True, margin_top=12, margin_bottom=16,
                          margin_start=22, margin_end=22)
        actions.append(self.cancel)
        actions.append(self.action)
        view.add_bottom_bar(actions)
        self.window.set_content(view)
        self.kind.connect('notify::selected', self.configure)
        self.configure()
        GLibUnix.signal_add(GLib.PRIORITY_HIGH, signal.SIGTERM, self.quit)

    def configure(self, *_):
        kind = self.kind.get_selected()
        self.icon.set_from_icon_name(('video-display-symbolic', 'camera-web-symbolic',
                                      'video-x-generic-symbolic')[kind])
        self.camera.set_visible(kind == CAMERA)
        self.file.set_visible(kind == FILE)
        self.audio_group.set_visible(kind == FILE and self.has_audio)
        self.action.set_sensitive(kind == SCREEN or (kind == CAMERA and bool(self.devices))
                                  or (kind == FILE and bool(self.path)))
        self.detail.set_text([
            'Choose a screen or window in GNOME after approving your first viewer.',
            'Your camera starts only after approval. The microphone stays off.',
            'Playback starts when the first viewer connects. Later viewers join live.'
        ][kind])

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
            return
        self.mode = self.kind.get_selected()
        self.audio_group.set_visible(self.mode == FILE and self.has_audio)
        self.with_audio = self.mode == FILE and self.has_audio
        self.resolution = QUALITY[self.quality.get_selected()]
        self.fps = FPS[self.rate.get_selected()]
        self.label = f'{self.kind.get_selected_item().get_string()} · {self.resolution[1]}p · {self.fps} fps'
        self.action.set_visible(False)
        self.options.set_visible(False)
        self.icon.set_visible(False)
        self.title.set_text('Creating invitation…')
        self.cancel.grab_focus()
        self.detail.set_text(self.label)
        self.timer = GLib.timeout_add_seconds(25, self.expire)
        message = Soup.Message.new('GET', SITE.replace('http', 'ws', 1) + '/group')
        self.session.websocket_connect_async(message, None, None, GLib.PRIORITY_DEFAULT, None, self.opened)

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
            if message['type'] == 'invite' and not self.link and re.fullmatch('[a-f0-9]{64}', message['id']):
                self.link = SITE + '/#' + message['id']
                GLib.source_remove(self.timer)
                self.timer = GLib.timeout_add_seconds(600, self.expire)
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
        self.detail.set_text(self.label + '\n' + ('Up to 4 viewers · Link valid for 10 minutes'
                                                 if self.link else 'Link expired · New requests closed'))
        self.icon.set_visible(not self.viewers)
        self.people.set_visible(bool(self.viewers))
        self.people.set_title(f'Viewers · {live} live')
        self.notice.set_visible(True)
        self.notice.set_text(info or ('Verify each code before approving. Viewers can see your IP address.'
                                     if pending else 'Send the link privately. Each viewer uses additional upload bandwidth.'))
        if live:
            self.cancel.set_label('Stop Sharing')
            self.cancel.add_css_class('destructive-action')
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
        return Source(source, self.resolution, self.fps, self.with_audio, self.stop, path)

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
