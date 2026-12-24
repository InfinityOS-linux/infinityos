# SPDX-License-Identifier: GPL-3.0-or-later
"""Portal-authorized capture. The shell owns the control pipe, never the media."""
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

import gi
gi.require_version('Gst', '1.0')
from gi.repository import GLib, Gst

sys.path.insert(0, '/usr/share/fluxcast')

Gst.init(None)
ENCODERS = {
    'nvh264enc': ('H.264 · NVENC', 'h264'), 'vah264enc': ('H.264 · VA-API', 'h264'),
    'nvh265enc': ('HEVC · NVENC', 'h265'), 'vah265enc': ('HEVC · VA-API', 'h265'),
    'nvav1enc': ('AV1 · NVENC', 'av1'), 'vaav1enc': ('AV1 · VA-API', 'av1'),
    'x264enc': ('H.264 · CPU', 'h264'), 'openh264enc': ('H.264 · OpenH264', 'h264'),
    'x265enc': ('HEVC · CPU', 'h265'),
}
SIZES = {'native': None, '1080p': (1920, 1080), '1440p': (2560, 1440),
         'uw1080': (2560, 1080), 'uw1440': (3440, 1440), '720p': (1280, 720)}
MUX = {'mkv': 'matroskamux', 'mp4': 'mp4mux'}
DEST = Path(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_VIDEOS) or Path.home() / 'Videos') / 'InfinityOS'


def emit(**state):
    try:
        print(json.dumps(state), flush=True)
    except BrokenPipeError:
        pass


def available():
    found = Gst.ElementFactory.find
    return {key: label for key, (label, codec) in ENCODERS.items()
            if found(key) and found(codec + 'parse')}


def free_space():
    path = DEST
    while not path.exists():
        path = path.parent
    return shutil.disk_usage(path).free


def devices(options):
    def default(kind):
        device = subprocess.check_output(['pactl', 'get-default-' + kind], timeout=3).decode().strip()
        if not device or device.endswith('.monitor'):
            raise ValueError('Select a default audio device in Sound settings.')
        return device
    names = []
    if options.get('desktop'):
        names.append(default('sink') + '.monitor')
    if options.get('mic'):
        names.append(default('source'))
    return names


def pipeline(options, source, output, tracks, audio='pulsesrc'):
    key, container = options['encoder'], options['container']
    fps, rate = options['fps'], options['bitrate']
    if (type(fps) is not int or fps not in (30, 60, 120, 144) or type(rate) is not int
            or not 5 <= rate <= 120 or key not in ENCODERS or container not in MUX):
        raise ValueError('Invalid recording settings.')
    if container == "mp4" and ENCODERS[key][1] == "av1":
        raise ValueError("Choose MKV for AV1 video.")
    size = SIZES[options['size']]
    # 4:2:0 encoders can reject odd-sized windows. Let the scaler negotiate
    # the closest even size and preserve the aspect ratio on square pixels.
    dims = (f',width={size[0]},height={size[1]}' if size else
            ',width=(int)[ 2, 16384, 2 ],height=(int)[ 2, 16384, 2 ]')
    dims += ',pixel-aspect-ratio=1/1'
    codec = ENCODERS[key][1]
    units = 1000000 if key == 'openh264enc' else 1000
    encoder = f'{key} bitrate={rate * units}'
    if key in ('x264enc', 'x265enc'):
        encoder += ' speed-preset=ultrafast tune=zerolatency'
    raw = 'I420' if key in ('x265enc', 'openh264enc') else 'NV12'
    # Some Mutter streams report an unspecified pixel aspect ratio. Give
    # the scaler square desktop pixels and require raw video upstream of
    # capssetter so PipeWire negotiates a video source.
    desc = (f'{source} ! video/x-raw ! queue max-size-buffers=4 leaky=downstream ! valve name=gate0 drop-mode=forward-sticky-events ! '
            'identity single-segment=true ! capssetter caps="video/x-raw,pixel-aspect-ratio=(fraction)1/1" ! '
            'videoconvertscale add-borders=true ! videorate ! '
            f'capsfilter name=canvas caps="video/x-raw,format={raw},framerate={fps}/1{dims}" ! {encoder} ! '
            f'{codec}parse ! queue ! mux. {MUX[container]} name=mux ! filesink name=file')
    for index in range(len(tracks)):
        audioenc = 'opusenc' if container == 'mkv' else 'avenc_aac ! aacparse'
        desc += (f' {audio} name=track{index} ! queue ! valve name=gate{index+1} drop-mode=forward-sticky-events ! '
                 'identity single-segment=true ! audioconvert ! audioresample ! '
                 f'audio/x-raw,channels=2,rate=48000 ! {audioenc} ! queue ! mux.')
    stream = Gst.parse_launch(desc)
    if size is None:
        # Keep the encoder canvas fixed while a captured window resizes. MP4
        # and some MKV decoders cannot follow mid-stream parameter changes.
        def fix_canvas(pad, info):
            event = info.get_event()
            if event.type != Gst.EventType.CAPS:
                return Gst.PadProbeReturn.OK
            caps = event.parse_caps()
            pad.get_parent_element().set_property('caps', caps)
            return Gst.PadProbeReturn.REMOVE
        stream.get_by_name('canvas').get_static_pad('src').add_probe(
            Gst.PadProbeType.EVENT_DOWNSTREAM, fix_canvas)
    stream.get_by_name('file').set_property('location', str(output))
    for index, name in enumerate(tracks):
        if name:
            stream.get_by_name('track' + str(index)).set_property('device', name)
    return stream


class Recorder:
    def __init__(self, options):
        self.options = options
        self._excluded = 0
        self.loop = GLib.MainLoop()
        self.capture = self.stream = self.path = None
        self.stopping = self.paused = self.started = self.finished = False

    def choose(self):
        try:
            from capture.portal_capture import start_portal_capture
            session = start_portal_capture(allow_window=self.options['source'] == 'window')
        except Exception:
            GLib.idle_add(self.finish, 'Screen selection cancelled or unavailable.')
            return
        GLib.idle_add(self.selected, session)

    def selected(self, session):
        self.capture = session
        session.on_closed = lambda: GLib.idle_add(self.stop)
        expected = 2 if self.options['source'] == 'window' else 1
        if session.source_type != expected:
            return self.finish('Select a game window.' if expected == 2 else 'Select a display.')
        try:
            DEST.mkdir(parents=True, mode=0o700, exist_ok=True)
            if free_space() < 512 * 2**20:
                return self.finish('Less than 512 MiB of space available.')
            prefix = datetime.now().strftime('Game %Y-%m-%d %H-%M-%S ')
            fd, path = tempfile.mkstemp(dir=DEST, prefix=prefix, suffix='.' + self.options['container'] + '.part')
            os.close(fd)
            self.path = Path(path)
            source = (f'pipewiresrc fd={session.pw_fd} path={session.pw_node_id} '
                      'do-timestamp=true always-copy=true keepalive-time=500')
            self.stream = pipeline(self.options, source, self.path, devices(self.options))
            bus = self.stream.get_bus()
            bus.add_signal_watch()
            bus.connect('message', self.message)
            if self.stream.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
                return self.finish('Could not start recording. Try another encoder.')
            GLib.timeout_add_seconds(15, self.check_start)
            GLib.timeout_add_seconds(3, self.check_space)
        except (OSError, ValueError, GLib.Error, subprocess.SubprocessError) as error:
            self.finish(str(error))

    def check_start(self):
        if not self.started:
            self.finish('Capture did not start. Check the source and encoder.')

    def check_space(self):
        if free_space() < 256 * 2**20:
            self.stop()
            return False
        return not self.stopping

    def message(self, _bus, message):
        if message.type == Gst.MessageType.ERROR:
            self.finish(message.parse_error()[0].message)
        elif message.type == Gst.MessageType.EOS:
            self.finish()
        elif message.type == Gst.MessageType.STATE_CHANGED and message.src == self.stream:
            if message.parse_state_changed()[1] == Gst.State.PLAYING and not self.started:
                self.started = True
                emit(state='recording')

    def control(self, _fd, condition):
        command = '' if condition & GLib.IO_HUP else sys.stdin.readline()
        if not command or command.strip() == 'stop':
            self.stop()
            return False
        if self.started and not self.stopping and command.strip() == 'pause':
            self.toggle_pause()
            emit(state='paused' if self.paused else 'recording')
        return True

    def toggle_pause(self):
        # Keep PipeWire live. Some producers stop supplying buffers if the
        # consumer transitions to PAUSED. Remove the same time from every
        # stream before videorate or it will fill the cut with duplicate frames.
        self.paused = not self.paused
        if self.paused:
            self._pause_start = time.monotonic_ns()
        else:
            self._excluded += time.monotonic_ns() - self._pause_start
        for index in range(3):
            gate = self.stream.get_by_name('gate' + str(index))
            if gate:
                # Changing a valve sends RECONFIGURE upstream. Reconnecting
                # PipeWire for a pause can leave the producer stalled. Filter
                # just this operation, allowing genuine format changes later.
                pad = gate.get_static_pad('sink')
                probe = pad.add_probe(
                    Gst.PadProbeType.EVENT_UPSTREAM, lambda _, info: Gst.PadProbeReturn.DROP
                    if info.get_event().type == Gst.EventType.RECONFIGURE else Gst.PadProbeReturn.OK)
                try:
                    if not self.paused:
                        gate.get_static_pad('src').set_offset(-self._excluded)
                    gate.set_property('drop', self.paused)
                finally:
                    pad.remove_probe(probe)

    def stop(self):
        if self.stopping or self.finished:
            return False
        self.stopping = True
        if not self.stream or not self.started:
            return self.finish('Recording cancelled.')
        emit(state='saving')
        GLib.timeout_add_seconds(10, self.finish, 'Recording did not finalize.')
        if self.paused:
            # Closed valves swallow EOS. Finalize downstream without briefly
            # allowing paused microphone or video buffers into the file.
            for index in range(3):
                gate = self.stream.get_by_name('gate' + str(index))
                if gate and not gate.get_static_pad('src').push_event(Gst.Event.new_eos()):
                    return self.finish('Could not finalize the recording.')
        elif not self.stream.send_event(Gst.Event.new_eos()):
            self.finish('Could not finalize the recording.')
        return False

    def finish(self, error=None):
        if self.finished:
            return False
        self.finished = True
        if self.stream:
            self.stream.set_state(Gst.State.NULL)
        if self.capture:
            from capture.portal_capture import close_portal_capture
            close_portal_capture(self.capture)
        try:
            if self.path and not self.path.stat().st_size:
                self.path.unlink()
                error = error or 'Empty recording.'
            if not error and self.path:
                saved = self.path.with_suffix('')
                os.link(self.path, saved)
                self.path.unlink()
                emit(state='saved', path=str(saved))
            else:
                emit(state='error', error=(error or 'Capture ended.')[:180])
        except OSError as exc:
            emit(state='error', error=str(exc)[:180])
        self.loop.quit()
        return False

    def run(self):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, self.stop)
        GLib.io_add_watch(sys.stdin, GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_HUP, self.control)
        threading.Thread(target=self.choose, daemon=True).start()
        self.loop.run()


if __name__ == '__main__':
    os.umask(0o077)
    if sys.argv[1] == 'probe':
        emit(encoders=available(), free=free_space(), folder=str(DEST))
    else:
        Recorder(json.loads(sys.argv[1])).run()
