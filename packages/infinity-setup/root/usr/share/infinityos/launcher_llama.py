"""Share one local llama-server between tabs with the same model and settings.

Each terminal holds a Unix socket for its lifetime. The last disconnect ends
the server after a short handoff window for InfinityConfig's launch check.
"""
from contextlib import contextmanager
import errno
import hashlib
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import secrets
import select
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time


def command(binary, blob, name, options):
    args = [binary, '--model', str(blob), '--alias', name, '--parallel', '1',
            '--ctx-size', str(options['context']), '--n-predict', str(options['output']),
            '--temp', str(options['temperature']), '--no-webui']
    if options['threads']:
        args.extend(['--threads', str(options['threads'])])
    if options['gpu'] != 'auto':
        args.extend(['--gpu-layers', '0' if options['gpu'] == 'cpu' else 'all'])
    return args


def _same_user(connection):
    credentials = connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize('iII'))
    return struct.unpack('iII', credentials)[1] == os.getuid()


@contextmanager
def session(args):
    # Abstract sockets disappear with the last open descriptor. No PID files
    # or persistent tokens, and concurrent launches cannot both own the name.
    identity = hashlib.sha256(json.dumps(args).encode()).hexdigest()
    address = f'\0infinity-llama-{os.getuid()}-{identity}'
    with socket.socket(socket.AF_UNIX) as listener:
        try:
            listener.bind(address)
        except OSError as exc:
            if exc.errno != errno.EADDRINUSE:
                raise
        else:
            listener.listen()
            subprocess.Popen([sys.executable, '-I', __file__, str(listener.fileno()), *args],
                             pass_fds=(listener.fileno(),), start_new_session=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    with socket.socket(socket.AF_UNIX) as lease:
        lease.settimeout(190)
        lease.connect(address)
        if not _same_user(lease):
            raise PermissionError('Unexpected local engine owner')
        with lease.makefile('rb') as stream:
            reply = stream.readline(2048)
        if not reply:
            raise RuntimeError('llama.cpp could not load this model.')
        yield json.loads(reply)


def _ready(process, port, key):
    deadline = time.monotonic() + 180
    while process.poll() is None and time.monotonic() < deadline:
        connection = HTTPConnection('127.0.0.1', port, timeout=2)
        try:
            connection.request('GET', '/v1/models', headers={'Authorization': 'Bearer ' + key})
            response = connection.getresponse()
            if response.status == 200 and json.loads(response.read(1024 * 1024)).get('data'):
                return True
        except (OSError, HTTPException, ValueError):
            pass
        finally:
            connection.close()
        time.sleep(.15)
    return False


def _context(port, key):
    # Some builds cap --ctx-size at the GGUF's native context size.
    connection = HTTPConnection('127.0.0.1', port, timeout=3)
    try:
        connection.request('GET', '/props', headers={'Authorization': 'Bearer ' + key})
        response = connection.getresponse()
        if response.status == 200:
            settings = json.loads(response.read(1024 * 1024)).get('default_generation_settings', {})
            actual = settings.get('n_ctx')
            if type(actual) is int and actual > 0:
                return actual
    except (OSError, HTTPException, ValueError):
        pass
    finally:
        connection.close()
    return None


def _serve(listener, process, options):
    payload = (json.dumps(options) + '\n').encode()
    clients = set()
    idle = time.monotonic()
    while process.poll() is None and (clients or time.monotonic() - idle < 5):
        ready, _, _ = select.select([listener, *clients], [], [], 1)
        for connection in ready:
            if connection is listener:
                client, _ = listener.accept()
                if _same_user(client):
                    try:
                        client.sendall(payload)
                        clients.add(client)
                        continue
                    except OSError:
                        pass
                client.close()
            else:
                clients.remove(connection)
                connection.close()
                idle = time.monotonic()


def supervise(listener, args):
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    key = secrets.token_hex(32)
    env = {k: v for k, v in os.environ.items() if not k.startswith('LLAMA_')}
    libs = Path(args[0]).parent
    if (libs / 'libllama.so').is_file():
        env['LD_LIBRARY_PATH'] = str(libs)
    with tempfile.NamedTemporaryFile(mode='w') as token:
        token.write(key + '\n')
        token.flush()
        process = subprocess.Popen([*args, '--host', '127.0.0.1', '--port', str(port),
                                    '--api-key-file', token.name], env=env)
        try:
            if _ready(process, port, key):
                token.close()
                _serve(listener, process, {'baseURL': f'http://127.0.0.1:{port}/v1', 'apiKey': key,
                                           'context': _context(port, key)})
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    with socket.socket(fileno=int(sys.argv[1])) as server:
        supervise(server, sys.argv[2:])
