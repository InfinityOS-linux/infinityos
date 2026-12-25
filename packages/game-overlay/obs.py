# SPDX-License-Identifier: GPL-3.0-or-later
"""One explicit local OBS WebSocket v5 login. Credentials travel on stdin only."""
from base64 import b64encode
import hashlib
import json
import sys
import uuid


def receive(ws, opcode):
    packet = json.loads(ws.recv(timeout=3))
    if packet['op'] != opcode or not isinstance(packet['d'], dict):
        raise ValueError
    return packet['d']


def digest(text):
    return b64encode(hashlib.sha256(text.encode()).digest()).decode()


def identify(ws, password):
    hello = receive(ws, 0)
    auth = hello['authentication']
    if not password or not auth['salt'] or not auth['challenge'] or hello['rpcVersion'] < 1:
        raise ValueError
    response = digest(digest(password + auth['salt']) + auth['challenge'])
    ws.send(json.dumps(dict(op=1, d=dict(rpcVersion=1, authentication=response, eventSubscriptions=0))))
    if receive(ws, 2)['negotiatedRpcVersion'] != 1:
        raise ValueError


def request(ws, name):
    key = uuid.uuid4().hex
    ws.send(json.dumps(dict(op=6, d=dict(requestId=key, requestType=name))))
    data = receive(ws, 7)
    if (data['requestId'] != key or data['requestType'] != name or
            data['requestStatus']['result'] is not True):
        raise ValueError
    return data.get('responseData', {})


def status(ws, save=False):
    active = request(ws, 'GetReplayBufferStatus')['outputActive']
    if type(active) is not bool:
        raise ValueError
    if active and save:
        request(ws, 'SaveReplayBuffer')
    return dict(active=active, saved=active and save)


def run():
    from websockets.sync.client import connect

    with connect('ws://127.0.0.1:4455', proxy=None, open_timeout=2, close_timeout=1,
                 max_size=65536, compression=None) as ws:
        identify(ws, json.loads(sys.stdin.readline())['password'])
        print(json.dumps(status(ws)), flush=True)
        for line in sys.stdin:
            if line.strip() not in ('status', 'save'):
                return
            print(json.dumps(status(ws, line.strip() == 'save')), flush=True)


if __name__ == '__main__':
    try:
        run()
    except Exception:
        # Never echo server messages, credentials, or request payloads.
        print(json.dumps(dict(error='Check OBS, its password and the local WebSocket server.')), flush=True)
