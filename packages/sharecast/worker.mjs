// SPDX-License-Identifier: GPL-3.0-or-later
import {DurableObject} from 'cloudflare:workers';
import {html, script, style} from './viewer.mjs';

const assets = new Map([
    ['/', ['text/html', html]],
    ['/viewer.js', ['text/javascript', script]],
    ['/viewer.css', ['text/css', style]],
]);

export default {
    async fetch(request, env) {
        const {origin, pathname} = new URL(request.url);
        if (request.method !== 'GET')
            return new Response(null, {status: 405});
        if (assets.has(pathname)) {
            const [type, body] = assets.get(pathname);
            return new Response(body, {headers: {
                'Content-Type': type + '; charset=utf-8',
                'Cache-Control': 'no-store',
                'Referrer-Policy': 'no-referrer',
                'X-Content-Type-Options': 'nosniff',
                'X-Robots-Tag': 'noindex, nofollow',
                'Permissions-Policy': 'camera=(), microphone=(), display-capture=()',
                'Content-Security-Policy': "default-src 'none'; script-src 'self'; style-src 'self'; media-src 'self' blob:; connect-src 'self' " +
                    origin.replace(/^http/, 'ws') + "; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
            }});
        }
        const headers = request.headers;
        if (headers.get('Upgrade')?.toLowerCase() !== 'websocket')
            return new Response(null, {status: 404});
        const host = ['/open', '/group'].includes(pathname) && !headers.has('Origin');
        const ticket = headers.get('Sec-WebSocket-Protocol') ?? '';
        if (!host && (pathname !== '/join' || headers.get('Origin') !== origin ||
            !/^room\.[a-f0-9]{64}$/.test(ticket)))
            return new Response(null, {status: 403});
        const key = request.headers.get('CF-Connecting-IP') ?? 'local';
        if (env.LIMIT && !(await env.LIMIT.limit({key})).success)
            return new Response(null, {status: 429});
        let id;
        try {
            // Hosts never choose an ID, even after an old room has closed.
            id = host ? env.ROOMS.newUniqueId() : env.ROOMS.idFromString(ticket.slice(5));
        } catch {
            return new Response(null, {status: 410});
        }
        return env.ROOMS.get(id).fetch(request);
    },
};

const MAX_VIEWERS = 4;
const open = socket => socket?.readyState === 1;
const emit = (socket, message) => socket.send(JSON.stringify(message));

export class Room extends DurableObject {
    fetch(request) {
        const path = new URL(request.url).pathname;
        const joining = path === '/join';
        const host = this.ctx.getWebSockets('host')[0];
        const state = host?.deserializeAttachment();
        const viewers = this.ctx.getWebSockets('viewer').filter(open);
        if (joining && (!open(host) || state.used || Date.now() >= state.expires ||
            viewers.length >= (state.group ? MAX_VIEWERS : 1)))
            return new Response(null, {status: 410});
        const [client, socket] = Object.values(new WebSocketPair());
        const headers = new Headers();
        this.ctx.acceptWebSocket(socket, [joining ? 'viewer' : 'host']);
        if (!joining) {
            // Previous beta senders still use /open and one-use invitations.
            socket.serializeAttachment({expires: Date.now() + 600000, group: path === '/group'});
            emit(socket, {type: 'invite', id: this.ctx.id.toString()});
        } else {
            headers.set('Sec-WebSocket-Protocol', request.headers.get('Sec-WebSocket-Protocol'));
            if (!state.group)
                host.serializeAttachment({...state, used: true});
            const peer = crypto.randomUUID();
            const codes = new Set(viewers.map(s => s.deserializeAttachment().code));
            let code;
            do {
                code = String(crypto.getRandomValues(new Uint32Array(1))[0] % 1000000).padStart(6, '0');
            } while (codes.has(code));
            socket.serializeAttachment({peer, code, approved: !state.group, upstream: 0, downstream: 0});
            emit(host, state.group ? {type: 'joined', peer, code} : {type: 'joined', code});
            emit(socket, {type: 'joined', code});
        }
        return new Response(null, {status: 101, webSocket: client, headers});
    }

    webSocketMessage(socket, raw) {
        const host = this.ctx.getWebSockets('host')[0];
        if (!open(host)) return this.end();
        const group = host.deserializeAttachment().group;
        const fromHost = socket === host;
        let viewer = fromHost ? null : socket;
        try {
            if (typeof raw !== 'string' || raw.length > 32768) throw Error();
            const {type, peer, sdp, candidate, index = 0} = JSON.parse(raw);
            if (fromHost) {
                viewer = this.ctx.getWebSockets('viewer').find(s =>
                    !group || s.deserializeAttachment().peer === peer);
                if (!open(viewer)) return; // A late candidate after disconnection.
            }
            const state = viewer.deserializeAttachment();
            if (fromHost && type === 'remove') {
                emit(viewer, {type: 'removed'});
                viewer.close(1000, 'Removed');
                return;
            }
            if (fromHost && group && type === 'approve') {
                viewer.serializeAttachment({...state, approved: true});
                return;
            }
            const count = fromHost ? 'downstream' : 'upstream';
            if (!state.approved || ++state[count] > 128) throw Error();
            // The viewer never chooses a destination or supplies its own identity.
            const message = {type};
            if (!fromHost && group) message.peer = state.peer;
            if (type === 'ice' && typeof candidate === 'string' && [0, 1].includes(index) &&
                /^candidate:[^\r\n]{1,1500}$/.test(candidate)) {
                Object.assign(message, {candidate, index});
            } else if (type === (fromHost ? 'offer' : 'answer') && !state[type] &&
                typeof sdp === 'string' && sdp.startsWith('v=0\r\n')) {
                const tracks = [...sdp.matchAll(/^m=(\S+)/gm)].map(match => match[1]).join(',');
                if (type === 'offer') {
                    if (tracks !== 'video' && !(group && tracks === 'video,audio')) throw Error();
                    state.tracks = tracks;
                } else if (tracks !== state.tracks) {
                    throw Error();
                }
                state[type] = true;
                message.sdp = sdp;
            } else {
                throw Error();
            }
            viewer.serializeAttachment(state);
            emit(fromHost ? viewer : host, message);
        } catch {
            if (open(viewer)) {
                viewer.close(1008, 'Invalid message');
                this.left(viewer);
            }
        }
    }

    end() {
        for (const peer of this.ctx.getWebSockets()) {
            if (open(peer)) peer.close(1000, 'Session ended');
        }
    }

    left(socket) {
        const host = this.ctx.getWebSockets('host')[0];
        if (!open(host) || !host.deserializeAttachment().group ||
            this.ctx.getTags(socket).includes('host')) {
            this.end();
            return;
        }
        emit(host, {type: 'left', peer: socket.deserializeAttachment().peer});
    }

    webSocketClose(socket) {
        this.left(socket);
        if (socket.readyState === 2) socket.close(1000);
    }

    webSocketError(socket) {
        this.left(socket);
        if (open(socket)) socket.close(1011);
    }
}
