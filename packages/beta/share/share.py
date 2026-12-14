# SPDX-License-Identifier: GPL-3.0-or-later
"""One invitation, one viewer. Only the local GNOME picker can start capture."""
import json
import re
import signal
import sys
import threading

import gi

for name, version in (('Gtk', '4.0'), ('Adw', '1'), ('Soup', '3.0'),
                      ('Gst', '1.0'), ('GstWebRTC', '1.0'), ('GstSdp', '1.0')):
    gi.require_version(name, version)
from gi.repository import Adw, GLib, Gst, GstSdp, GstWebRTC, Gtk, Soup

sys.path.insert(0, '/usr/share/fluxcast')
from capture.portal_capture import start_portal_capture, close_portal_capture

SITE = 'https://infinity-share-beta.infinityos.workers.dev'
FAILED = 'Could not connect directly. Try another network and a new link.'


class Stream:
    def __init__(self, source, send, changed, stop):
        self.send, self.changed, self.stop = send, changed, stop
        self.pending = []
        self.answered = self.offered = self.closed = False
        self.pipeline = Gst.parse_launch(
            'webrtcbin name=rtc bundle-policy=max-bundle stun-server=stun://stun.cloudflare.com:3478 '
            + source + ' ! queue leaky=downstream max-size-buffers=2 ! '
            'videorate drop-only=true ! videoconvertscale ! '
            'video/x-raw,format=I420,width=[2,1920],height=[2,1080],framerate=[0/1,30/1] ! '
            'vp8enc deadline=1 cpu-used=8 threads=4 target-bitrate=3000000 keyframe-max-dist=60 ! '
            'rtpvp8pay pt=96 picture-id-mode=15-bit ! '
            'application/x-rtp,media=video,encoding-name=VP8,payload=96,clock-rate=90000 ! rtc.')
        self.rtc = self.pipeline.get_by_name('rtc')
        transceiver = self.rtc.get_static_pad('sink_0').get_property('transceiver')
        transceiver.set_property('direction', GstWebRTC.WebRTCRTPTransceiverDirection.SENDONLY)
        self.rtc.connect('on-negotiation-needed', lambda *_: GLib.idle_add(self.offer))
        self.rtc.connect('on-ice-candidate', self.candidate)
        self.rtc.connect('notify::connection-state', lambda *_: GLib.idle_add(self.connection))
        self.bus = self.pipeline.get_bus()
        self.bus.add_signal_watch()
        self.bus.connect('message::error', lambda *_: stop('Screen capture failed. Try another window.'))
        self.bus.connect('message::eos', lambda *_: stop('Screen capture ended.'))

    def start(self):
        if self.pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            self.stop('Could not start screen capture.')

    def candidate(self, rtc, index, candidate):
        if index == 0 and candidate:
            GLib.idle_add(self.send, {'type': 'ice', 'candidate': candidate})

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
            if self.answered:
                self.rtc.emit('add-ice-candidate', 0, message['candidate'])
            else:
                self.pending.append(message['candidate'])
        elif message['type'] == 'answer' and not self.answered:
            result, sdp = GstSdp.SDPMessage.new_from_text(message['sdp'])
            if result != GstSdp.SDPResult.OK or sdp.medias_len() != 1 or sdp.get_media(0).get_media() != 'video':
                self.stop(FAILED)
                return
            answer = GstWebRTC.WebRTCSessionDescription.new(GstWebRTC.WebRTCSDPType.ANSWER, sdp)
            self.rtc.emit('set-remote-description', answer, None)
            self.answered = True
            for candidate in self.pending:
                self.rtc.emit('add-ice-candidate', 0, candidate)
            self.pending.clear()

    def connection(self):
        if not self.closed:
            state = self.rtc.get_property('connection-state').value_nick
            if state == 'connected':
                self.changed()
            elif state in ('failed', 'closed', 'disconnected'):
                self.stop(FAILED)

    def close(self):
        self.closed = True
        self.bus.remove_signal_watch()
        self.pipeline.set_state(Gst.State.NULL)


class Share:
    def __init__(self):
        Adw.init()
        Gst.init(None)
        self.loop = GLib.MainLoop()
        self.done = False
        self.socket = self.capture = self.stream = self.timer = None
        self.link = None
        self.session = Soup.Session(timeout=20)
        self.window = Adw.Window(title='Infinity Share', default_width=420, resizable=False)
        self.window.connect('close-request', self.quit)
        view = Adw.ToolbarView()
        view.add_top_bar(Adw.HeaderBar())
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14,
                      margin_top=12, margin_bottom=26, margin_start=26, margin_end=26)
        box.append(Gtk.Image(icon_name='video-display-symbolic', pixel_size=48))
        self.title = Gtk.Label(label='Creating invitation…', css_classes=['title-2'])
        self.detail = Gtk.Label(label='Connecting to Infinity Share', wrap=True,
                                max_width_chars=42, justify=Gtk.Justification.CENTER)
        self.action = Gtk.Button(visible=False, css_classes=['suggested-action', 'pill'])
        self.action.connect('clicked', self.activate)
        self.cancel = Gtk.Button(label='Cancel', css_classes=['pill'])
        self.cancel.connect('clicked', self.quit)
        for widget in (self.title, self.detail, self.action, self.cancel):
            box.append(widget)
        view.set_content(box)
        self.window.set_content(view)
        GLib.unix_signal_add(GLib.PRIORITY_HIGH, signal.SIGTERM, self.quit)

    def show(self, title, detail, action=None, cancel='Cancel'):
        self.title.set_text(title)
        self.detail.set_text(detail)
        self.action.set_visible(bool(action))
        self.action.set_label(action or '')
        self.cancel.set_label(cancel)
        self.cancel.grab_focus()
        self.window.present()

    def timeout(self, seconds=0, reason=FAILED):
        if self.timer:
            GLib.source_remove(self.timer)
        self.timer = None
        if seconds:
            def expired():
                self.timer = None
                self.stop(reason)
            self.timer = GLib.timeout_add_seconds(seconds, expired)

    def run(self):
        self.window.present()
        self.timeout(25, 'Could not create an invitation. Check your connection and try again.')
        message = Soup.Message.new('GET', SITE.replace('http', 'ws', 1) + '/open')
        self.session.websocket_connect_async(message, None, None, GLib.PRIORITY_DEFAULT, None, self.opened)
        self.loop.run()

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
        self.socket.connect('closed', lambda *_: self.stop('The viewer left or the connection closed.'))
        self.socket.connect('error', lambda *_: self.stop('The connection closed.'))

    def send(self, data):
        if not self.done and self.socket.get_state() == Soup.WebsocketState.OPEN:
            self.socket.send_text(json.dumps(data))

    def receive(self, socket, kind, data):
        if self.done:
            return
        try:
            message = json.loads(data.get_data())
            if message['type'] == 'invite' and re.fullmatch('[a-f0-9]{64}', message['id']):
                self.link = SITE + '/#' + message['id']
                self.timeout(600, 'Your invitation expired. Open Share to create a new link.')
                self.show('Share your screen', 'Send this one-time link to someone you trust. It expires '
                          'in 10 minutes. You choose what to share after they join.', 'Copy Link')
            elif message['type'] == 'joined' and self.link and re.fullmatch('[0-9]{6}', message['code']):
                self.link = None
                self.timeout(180, 'The approval request expired.')
                self.show('Verify ' + message['code'], 'Check this code with your viewer before continuing. '
                          'They can see your IP address and the window or screen you select. No audio or control.',
                          'Approve and Choose Screen…', 'Decline')
            elif self.stream:
                self.stream.receive(message)
            else:
                self.stop(FAILED)
        except (ValueError, KeyError, TypeError, GLib.Error):
            self.stop(FAILED)

    def activate(self, button):
        if self.done:
            return
        if self.link:
            self.window.get_clipboard().set(self.link)
            button.set_label('Copied · Copy Again')
            return
        self.show('Choose what to share', 'Select a screen or window in the system dialog.')
        threading.Thread(target=self.pick, daemon=True).start()

    def pick(self):
        try:
            capture = start_portal_capture(allow_window=True)
        except Exception:
            GLib.idle_add(self.stop, 'Screen selection was cancelled or unavailable.')
            return
        capture.on_closed = lambda: GLib.idle_add(self.stop, 'Screen capture ended.')
        GLib.idle_add(self.start, capture)

    def start(self, capture):
        if self.done:
            close_portal_capture(capture)
            return
        self.capture = capture
        self.start_stream(f'pipewiresrc fd={capture.pw_fd} path={capture.pw_node_id} do-timestamp=true')

    def start_stream(self, source):
        self.timeout(45)
        self.show('Connecting…', 'Setting up a direct connection.', cancel='Stop Sharing')
        try:
            self.stream = Stream(source, self.send, self.connected, self.stop)
            self.stream.start()
        except (GLib.Error, AttributeError, TypeError):
            self.stop('Could not start the video encoder. Check for system updates.')

    def connected(self):
        self.timeout()
        self.show('Sharing your screen', 'One viewer · View only · No audio', cancel='Stop Sharing')

    def stop(self, reason=None):
        if self.done:
            return
        self.done = True
        self.timeout()
        if self.stream:
            self.stream.close()
        if self.socket and self.socket.get_state() == Soup.WebsocketState.OPEN:
            self.socket.close(1000, 'Ended')
        if self.capture:
            close_portal_capture(self.capture)
        if reason:
            self.show('Session ended', reason, cancel='Close')

    def quit(self, *_):
        self.stop()
        self.loop.quit()
        return False


if __name__ == '__main__':
    Share().run()
