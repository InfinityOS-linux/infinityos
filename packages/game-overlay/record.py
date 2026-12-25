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

sys.path.insert(0, str(Path(__file__).resolve().parent))
import voice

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


def game_target(pid):
    # A missing or ambiguous stream is never a reason to capture the sink.
    try:
        if type(pid) is not int or pid <= 1:
            return None
        src = Gst.ElementFactory.make('pipewiresrc')
        if not src or not all(src.find_property(k) for k in ('target-object', 'stream-properties')):
            return None
        token = (voice.snapshot(pid).get('Game') or {}).get('token')
        if token:
            serial = token.split('/')[1]
            if serial.isascii() and serial.isdecimal() and 0 < int(serial) < 2**64 - 1:
                return token
    except voice.FAILURES:
        pass
    return None


def devices(options):
    if options.get('gameOnly'):
        token = game_target(options.get('gamePid'))
        if not token or token != options.get('gameToken'):
            raise ValueError('Game audio changed. Reopen GameHub over the game.')
        return [int(token.split('/')[1])]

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
    replay = options.get('replay', 0)
    if type(replay) is not int or replay not in (0, 30, 60, 120) or (replay and container != 'mkv'):
        raise ValueError('Invalid replay settings.')
    if replay:
        if key in ('x264enc', 'x265enc'):
            encoder += f' key-int-max={fps}'
        elif key == 'openh264enc' or key.startswith('nv'):
            encoder += f' gop-size={fps}'
        sink = ('mux.video splitmuxsink name=mux muxer=matroskamux '
                'max-size-time=1000000000 send-keyframe-requests=true')
    else:
        sink = f'mux. {MUX[container]} name=mux ! filesink name=file'
    raw = 'I420' if key in ('x265enc', 'openh264enc') else 'NV12'
    # Some Mutter streams report an unspecified pixel aspect ratio. Give
    # the scaler square desktop pixels and require raw video upstream of
    # capssetter so PipeWire negotiates a video source.
    desc = (f'{source} ! video/x-raw ! queue max-size-buffers=4 leaky=downstream ! valve name=gate0 drop-mode=forward-sticky-events ! '
            'identity single-segment=true ! capssetter caps="video/x-raw,pixel-aspect-ratio=(fraction)1/1" ! '
            'videoconvertscale add-borders=true ! videorate ! '
            f'capsfilter name=canvas caps="video/x-raw,format={raw},framerate={fps}/1{dims}" ! {encoder} ! '
            f'{codec}parse ! queue ! {sink}')
    if options.get('gameOnly'):
        if len(tracks) != 1 or type(tracks[0]) is not int or not 0 < tracks[0] < 2**64 - 1:
            raise ValueError('No isolated game audio.')
        # Bind to the node serial, never a reusable node ID or default source.
        audio = ('pipewiresrc do-timestamp=true stream-properties="props,'
                 'node.dont-fallback=(boolean)true,node.dont-reconnect=(boolean)true,'
                 'stream.capture.sink=(boolean)true"')
    for index in range(len(tracks)):
        audioenc = 'opusenc' if container == 'mkv' else 'avenc_aac ! aacparse'
        pad = f'audio_{index}' if replay else ''
        desc += (f' {audio} name=track{index} ! queue ! valve name=gate{index+1} drop-mode=forward-sticky-events ! '
                 'identity single-segment=true ! audioconvert ! audioresample ! '
                 f'audio/x-raw,channels=2,rate=48000 ! {audioenc} ! queue ! mux.{pad}')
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
    if replay:
        stream.get_by_name('mux').connect('format-location', lambda _, i: str(output / f'{i}.mkv'))
    else:
        stream.get_by_name('file').set_property('location', str(output))
    for index, name in enumerate(tracks):
        if options.get('gameOnly'):
            stream.get_by_name('track0').set_property('target-object', str(name))
        elif name:
            stream.get_by_name('track' + str(index)).set_property('device', name)
    return stream


BOOKMARKS = {'mark': 'Highlight', 'talk': 'Push-to-talk', 'chat': 'Chat audio'}


def chapters(marks, start, end):
    # All times are relative to the first retained video keyframe. Avoid a
    # burst of automatic markers hiding an intentional manual highlight.
    result = []
    for timestamp, kind in marks:
        if not start <= timestamp < end:
            continue
        # Leave room for a final chapter when mark and save arrive together.
        ms = min((timestamp - start) // Gst.MSECOND, max(0, (end - start) // Gst.MSECOND - 50))
        if result and ms - result[-1][0] < 1000:
            if kind == 'mark':
                result[-1] = (ms, kind)
            continue
        result.append((ms, kind))
    return result


class Replay:
    """Keep whole GOPs in a private directory. Only an explicit save creates a clip."""
    def __init__(self, seconds):
        self.window = seconds * Gst.SECOND
        self.temp = tempfile.TemporaryDirectory(prefix='.gamehub-', dir=DEST)
        self.directory = Path(self.temp.name)
        self.fragments = []
        self.marks = []
        self.pending = self.export = None
        self.last = time.monotonic()

    def bookmark(self, timestamp, kind):
        if kind not in BOOKMARKS:
            return
        if self.marks:
            last, previous = self.marks[-1]
            if kind != 'mark' and timestamp - last < 5 * Gst.SECOND:
                return
            if previous == kind and timestamp - last < Gst.SECOND:
                return
        self.marks.append((timestamp, kind))

    def save(self, timestamp):
        if self.pending is not None or self.export and self.export.is_alive():
            emit(clipError='A replay is already being saved.')
            return
        self.pending = timestamp

    def fragment(self, event):
        name = event.get_name()
        if name == 'splitmuxsink-fragment-opened':
            self.start = event.get_value('running-time')
        elif name == 'splitmuxsink-fragment-closed':
            self.last = time.monotonic()
            end = event.get_value('running-time')
            self.fragments.append((self.start, end, Path(event.get_value('location'))))
            # The muxer can lag behind the game by a GOP. Include the action
            # that triggered the shortcut, then trim the end at export time.
            if self.pending is not None and end >= self.pending:
                self.flush()
            while self.fragments and self.fragments[0][1] <= end - self.window:
                self.fragments.pop(0)[2].unlink()
            self.marks = [(t, key) for t, key in self.marks if t >= end - self.window]

    def flush(self):
        if self.pending is None:
            return
        timestamp, self.pending = self.pending, None
        parts = [part for part in self.fragments if part[1] > timestamp - self.window]
        if not parts or timestamp <= parts[0][0]:
            emit(clipError='Replay buffer is empty.')
            return
        # Pin the selected files while normal pruning and capture continue.
        snapshot = tempfile.TemporaryDirectory(dir=self.directory)
        try:
            with (Path(snapshot.name) / 'list.txt').open('w') as manifest:
                for i, (start, end, path) in enumerate(parts):
                    os.link(path, Path(snapshot.name) / f'{i}.mkv')
                    # Use video boundaries, not audio packet rounding, as the
                    # timeline. Otherwise A/V drift accumulates across files.
                    manifest.write(f'file {i}.mkv\nduration {(end-start)/Gst.SECOND:.9f}\n')
            duration = (timestamp - parts[0][0]) / Gst.SECOND
            marks = chapters(self.marks, parts[0][0], timestamp)
            if marks:
                with (Path(snapshot.name) / 'marks.txt').open('w') as metadata:
                    metadata.write(';FFMETADATA1\n')
                    for i, (start, kind) in enumerate(marks):
                        stop = marks[i+1][0] if i+1 < len(marks) else max(start + 1, round(duration * 1000))
                        metadata.write(f'[CHAPTER]\nTIMEBASE=1/1000\nSTART={start}\nEND={stop}\n'
                                       f'TITLE={BOOKMARKS[kind]}\n')
            self.export = threading.Thread(target=self.write, args=(snapshot, duration))
            self.export.start()
        except OSError as error:
            snapshot.cleanup()
            emit(clipError=str(error)[:180])

    @staticmethod
    def write(snapshot, duration):
        try:
            with snapshot as folder:
                output = Path(folder) / 'clip.mkv'
                extra = ['-f', 'ffmetadata', '-i', 'marks.txt', '-map_chapters', '1'] if (
                    Path(folder) / 'marks.txt').exists() else []
                subprocess.run(['ffmpeg', '-nostdin', '-loglevel', 'error', '-f', 'concat',
                                '-safe', '1', '-i', 'list.txt', *extra, '-t', str(duration), '-map', '0',
                                '-c', 'copy', 'clip.mkv'], cwd=folder, check=True, timeout=60,
                               stdout=subprocess.DEVNULL)
                prefix = datetime.now().strftime('Replay %Y-%m-%d %H-%M-%S ')
                saved = DEST / (prefix + Path(folder).name + '.mkv')
                os.link(output, saved)
                emit(clip=str(saved))
        except (OSError, subprocess.SubprocessError):
            emit(clipError='Could not save replay. Check FFmpeg and free disk space.')

    def close(self):
        if self.export:
            self.export.join()
        self.temp.cleanup()


class Recorder:
    def __init__(self, options):
        self.options = options
        self._excluded = 0
        self._input = b''
        self.loop = GLib.MainLoop()
        self.capture = self.stream = self.path = self.replay = None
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
            if self.options.get('replay'):
                if not shutil.which('ffmpeg'):
                    return self.finish('Install FFmpeg to save replays.')
                self.replay = Replay(self.options['replay'])
                output = self.replay.directory
            else:
                prefix = datetime.now().strftime('Game %Y-%m-%d %H-%M-%S ')
                fd, path = tempfile.mkstemp(dir=DEST, prefix=prefix, suffix='.' + self.options['container'] + '.part')
                os.close(fd)
                self.path = Path(path)
                output = self.path
            source = (f'pipewiresrc fd={session.pw_fd} path={session.pw_node_id} '
                      'do-timestamp=true always-copy=true keepalive-time=500')
            self.stream = pipeline(self.options, source, output, devices(self.options))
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
        if self.stopping:
            return False
        if self.replay and time.monotonic() - self.replay.last > 12:
            return self.finish('Replay stalled. Try a different encoder.')
        if free_space() < 256 * 2**20:
            if self.replay:
                return self.finish('Replay stopped. Low disk space.')
            self.stop()
            return False
        return not self.stopping

    def message(self, _bus, message):
        if message.type == Gst.MessageType.ERROR:
            self.finish(message.parse_error()[0].message)
        elif message.type == Gst.MessageType.EOS:
            self.finish()
        elif self.replay and message.type == Gst.MessageType.ELEMENT:
            try:
                self.replay.fragment(message.get_structure())
            except OSError as error:
                self.finish(str(error))
        elif message.type == Gst.MessageType.STATE_CHANGED and message.src == self.stream:
            if message.parse_state_changed()[1] == Gst.State.PLAYING and not self.started:
                self.started = True
                emit(state='recording')

    def control(self, _fd, _condition):
        # A mark and save can arrive together. Drain complete lines from
        # the same read so a buffered save never waits for another command.
        chunk = os.read(sys.stdin.fileno(), 4096)
        if not chunk:
            return self.stop()
        *commands, self._input = (self._input + chunk).split(b'\n')
        for line in commands:
            command = line.decode('ascii', errors='replace').strip()
            if command == 'stop':
                return self.stop()
            if not self.started or self.stopping:
                continue
            if self.replay:
                now = self.stream.get_current_running_time()
                if command == 'clip':
                    self.replay.save(now)
                elif command == 'mark' or (self.options.get('autoMarks') and command in BOOKMARKS):
                    self.replay.bookmark(now, command)
                    if command == 'mark':
                        emit(bookmarked=True)
            elif command == 'pause':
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
            if self.replay:
                try:
                    if not error:
                        self.replay.flush()
                finally:
                    self.replay.close()
            if self.path and not self.path.stat().st_size:
                self.path.unlink()
                error = error or 'Empty recording.'
            if self.replay and not error:
                emit(state='stopped')
            elif not error and self.path:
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
        pid = int(sys.argv[2]) if len(sys.argv) > 2 else 0
        emit(encoders=available(), free=free_space(), folder=str(DEST), gameToken=game_target(pid), gamePid=pid)
    else:
        Recorder(json.loads(sys.argv[1])).run()
