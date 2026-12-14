import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';
import {webcrypto} from 'node:crypto';

const source = readFileSync(new URL('../packages/beta/share/worker.mjs', import.meta.url), 'utf8');
class Socket {
    readyState = 1;
    messages = [];
    deserializeAttachment() { return structuredClone(this.data); }
    serializeAttachment(data) { this.data = structuredClone(data); }
    send(text) { this.messages.push(JSON.parse(text)); }
    close() { this.readyState = 3; }
}

function fixture(path = '/group') {
    const sockets = [];
    const ctx = {
        id: 'a'.repeat(64),
        acceptWebSocket(socket, tags) { sockets.push(socket); socket.tags = tags; },
        getWebSockets(tag) { return sockets.filter(s => s.readyState === 1 && (!tag || s.tags.includes(tag))); },
        getTags(socket) { return socket.tags; },
    };
    const Room = vm.runInNewContext(source.slice(source.indexOf('const MAX_VIEWERS'))
        .replace('export class Room', 'class Room') + '\nRoom', {
        crypto: webcrypto, URL, Headers,
        DurableObject: class { constructor(context) { this.ctx = context; } },
        Response: class { constructor(body, options) { Object.assign(this, options); } },
        WebSocketPair: class { constructor() { return [new Socket(), new Socket()]; } },
    });
    const room = new Room(ctx);
    const open = route => room.fetch({url: 'https://share.invalid' + route,
        headers: new Headers({'Sec-WebSocket-Protocol': 'room.' + ctx.id})}).status;
    assert.equal(open(path), 101);
    const host = sockets[0];
    const join = () => {
        assert.equal(open('/join'), 101);
        return sockets.at(-1);
    };
    const send = (socket, message) => room.webSocketMessage(socket, JSON.stringify(message));
    return {room, host, join, send, open};
}

test('group requests are unique, limited, expiring and individually revocable', () => {
    const {host, join, send, open, room} = fixture();
    const viewers = Array.from({length: 4}, join);
    assert.equal(new Set(viewers.map(s => s.data.code)).size, 4);
    assert.equal(open('/join'), 410);
    send(host, {type: 'remove', peer: viewers[0].data.peer});
    assert.equal(viewers[0].readyState, 3);
    const replacement = join();
    viewers[1].close();
    room.webSocketClose(viewers[1]);
    assert.deepEqual(host.messages.at(-1), {type: 'left', peer: viewers[1].data.peer});
    host.data.expires = Date.now() - 1;
    assert.equal(open('/join'), 410);
    assert.equal(replacement.readyState, 1);
    host.close();
    room.webSocketClose(host);
    assert.equal(replacement.readyState, 3);
    assert.equal(open('/join'), 410);
});

test('each approved viewer receives only its own offer and cannot impersonate another peer', () => {
    const {host, join, send} = fixture();
    const first = join(), second = join(), pending = join();
    const peer = first.data.peer;
    send(pending, {type: 'ice', candidate: 'candidate:123'});
    assert.equal(pending.readyState, 3);
    send(host, {type: 'approve', peer});
    const sdp = 'v=0\r\nm=video 9\r\nm=audio 9\r\n';
    send(host, {type: 'offer', sdp, peer});
    assert.deepEqual(first.messages.at(-1), {type: 'offer', sdp});
    send(first, {type: 'answer', sdp, peer: second.data.peer});
    assert.deepEqual(host.messages.at(-1), {type: 'answer', sdp, peer});
    assert.equal(second.messages.length, 1);
    send(host, {type: 'approve', peer: second.data.peer});
    send(host, {type: 'offer', peer: second.data.peer, sdp: sdp + 'm=application 9\r\n'});
    assert.equal(second.readyState, 3);
    assert.equal(first.readyState, 1);
});

test('old beta senders retain a single-use room', () => {
    const {room, join, host, open} = fixture('/open');
    const viewer = join();
    assert.deepEqual(host.messages.at(-1), viewer.messages.at(-1));
    assert.equal(open('/join'), 410);
    viewer.close();
    room.webSocketClose(viewer);
    assert.equal(host.readyState, 3);
});
