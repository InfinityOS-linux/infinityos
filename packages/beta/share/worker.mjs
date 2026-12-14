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
        const host = pathname === '/open' && !headers.has('Origin');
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

export class Room extends DurableObject {
    fetch(request) {
        const opening = new URL(request.url).pathname === '/open';
        const host = this.ctx.getWebSockets('host')[0];
        const state = host?.deserializeAttachment();
        if (!opening && (!state || state.used || host.readyState !== 1 || Date.now() >= state.expires))
            return new Response(null, {status: 410});
        const [client, socket] = Object.values(new WebSocketPair());
        const headers = new Headers();
        this.ctx.acceptWebSocket(socket, [opening ? 'host' : 'viewer']);
        if (opening) {
            socket.serializeAttachment({expires: Date.now() + 600000, used: false, count: 0});
            socket.send(JSON.stringify({type: 'invite', id: this.ctx.id.toString()}));
        } else {
            headers.set('Sec-WebSocket-Protocol', request.headers.get('Sec-WebSocket-Protocol'));
            host.serializeAttachment({...state, used: true});
            socket.serializeAttachment({count: 0});
            const code = String(crypto.getRandomValues(new Uint32Array(1))[0] % 1000000).padStart(6, '0');
            const joined = JSON.stringify({type: 'joined', code});
            host.send(joined);
            socket.send(joined);
        }
        return new Response(null, {status: 101, webSocket: client, headers});
    }

    webSocketMessage(socket, raw) {
        const state = socket.deserializeAttachment();
        const fromHost = 'expires' in state;
        const other = this.ctx.getWebSockets(fromHost ? 'viewer' : 'host')[0];
        try {
            if (!other || typeof raw !== 'string' || raw.length > 32768 || ++state.count > 96)
                throw Error();
            const {type, sdp, candidate} = JSON.parse(raw);
            if (type === 'ice' && typeof candidate === 'string' &&
                /^candidate:[^\r\n]{1,1500}$/.test(candidate)) {
                other.send(JSON.stringify({type, candidate}));
            } else if (type === (fromHost ? 'offer' : 'answer') && !state.sent &&
                typeof sdp === 'string' && sdp.startsWith('v=0\r\n') &&
                sdp.match(/^m=/gm)?.length === 1 && /^m=video /m.test(sdp)) {
                state.sent = true;
                other.send(JSON.stringify({type, sdp}));
            } else {
                throw Error();
            }
            socket.serializeAttachment(state);
        } catch {
            this.end();
        }
    }

    end() {
        for (const peer of this.ctx.getWebSockets()) {
            if (peer.readyState === 1)
                peer.close(1000, 'Session ended');
        }
    }

    webSocketClose(socket, code) {
        if (socket.readyState === 2)
            socket.close(1000);
        this.end();
    }

    webSocketError() {
        this.end();
    }
}
