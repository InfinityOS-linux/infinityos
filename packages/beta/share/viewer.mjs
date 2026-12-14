// SPDX-License-Identifier: GPL-3.0-or-later
export const html = `<!doctype html>
<html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Infinity Share · Beta</title>
<link rel="stylesheet" href="/viewer.css">
<script type="module" src="/viewer.js"></script>
<header><b><span>∞</span> InfinityOS</b> Share · Beta</header>
<main>
<section>
<svg width="64" height="64" viewBox="0 0 64 64" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><rect x="5" y="9" width="54" height="37" rx="6"/><path d="M22 55h20M32 46v9M24 28l8-8 8 8m-8-7v15"/></svg>
<h1 id="title">Join a live stream</h1>
<p id="info" role="status">Only join someone you trust. A direct connection can reveal your IP address to the host.</p>
<strong id="code"></strong>
<button hidden id="join">Request access</button>
</section>
<video hidden muted autoplay playsinline aria-label="Shared video"></video>
</main>
<footer><span id="status">View only · No audio</span>
<button hidden id="sound">Unmute</button><button hidden id="full">Full screen</button><button hidden id="leave">Leave</button></footer>
</html>`;

export const style = `
:root{color-scheme:dark;font:16px/1.5 system-ui,sans-serif;background:#101018;color:#f6f5ff}
body{margin:0;min-height:100dvh;display:grid;grid-template-rows:auto 1fr auto}
header,footer{display:flex;gap:14px;align-items:center;padding:15px clamp(16px,4vw,48px);color:#bfbbd3;font-size:.9rem}
header{border-bottom:1px solid #ffffff14}header b{font-size:1.1rem;color:white;display:flex;align-items:center;gap:9px}
header span{font: bold 2.4rem/1 system-ui;color:#b8a3ff}
main{display:grid;place-items:center;text-align:center;background:radial-gradient(ellipse at center,#25213b,transparent 70%)}
section{padding:24px;max-width:435px}svg{color:#bfaeff}
h1{font-size:clamp(1.6rem,4vw,2.2rem);line-height:1.2;letter-spacing:-.04em;margin:20px auto 12px}
p{color:#c7c4d9;margin:0 auto 24px}strong{display:block;font:600 2.2rem monospace;letter-spacing:.14em}
button{color:white;background:#343343;border:0;border-radius:12px;padding:12px 20px;font:inherit;font-weight:600;cursor:pointer}
button:hover{filter:brightness(1.16)}#join{background:#bdaaff;color:#17112b}
video{width:100%;height:calc(100dvh - 146px);object-fit:contain;background:black}
footer span{margin-right:auto}footer{min-height:46px}footer button{padding:10px 14px}
@media(max-width:450px){footer{gap:5px;font-size:.8rem;flex-wrap:wrap}footer button{padding:9px}}
`;

export const script = String.raw`
const get = id => document.getElementById(id);
const video = document.querySelector('video');
const panel = document.querySelector('section');
const ticket = location.hash.slice(1);
history.replaceState(null, '', '/');
let peer, socket, timer, ended = false;
const stream = new MediaStream();
function status() {
    get('status').textContent = 'Live · ' + video.videoWidth + '×' + video.videoHeight;
}
get('sound').onclick = () => {
    video.muted = !video.muted;
    get('sound').textContent = video.muted ? 'Unmute' : 'Mute';
    video.play().catch(() => { video.controls = true; });
};
function show(title, info) {
    get('title').textContent = title;
    get('info').textContent = info;
    get('code').textContent = '';
}
function end(reason = 'Ask the host for a new link to join again.') {
    if (ended) return;
    ended = true;
    clearTimeout(timer);
    socket?.close();
    peer?.close();
    video.srcObject = null;
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    video.hidden = get('sound').hidden = get('leave').hidden = get('full').hidden = true;
    panel.hidden = false;
    get('status').textContent = 'Disconnected';
    show('Session ended', reason);
}
const failed = 'A direct connection failed. Try another network and a new link.';
function send(data) {
    if (socket.readyState === 1) socket.send(JSON.stringify(data));
}
const pending = [];
async function handle(raw) {
    if (ended) return;
    const message = JSON.parse(raw);
    if (message.type === 'removed') {
        end('The host declined or ended your access.');
    } else if (message.type === 'joined') {
        show('Waiting for approval', 'Tell the host this code so they can verify your request.');
        get('code').textContent = message.code;
    } else if (message.type === 'offer') {
        show('Connecting', 'Setting up your direct connection…');
        timer = setTimeout(() => end(failed), 45000);
        peer = new RTCPeerConnection({iceServers: [{urls: 'stun:stun.cloudflare.com:3478'}]});
        peer.onicecandidate = ({candidate}) => {
            if (candidate?.candidate) send({type: 'ice', candidate: candidate.candidate, index: candidate.sdpMLineIndex ?? 0});
        };
        peer.onconnectionstatechange = () => {
            if (['disconnected','failed','closed'].includes(peer.connectionState)) end(failed);
        };
        peer.ontrack = ({track}) => {
            stream.addTrack(track);
            if (track.kind === 'audio') {
                get('sound').hidden = false;
                return;
            }
            video.srcObject = stream;
            panel.hidden = true;
            video.hidden = false;
            get('status').textContent = 'Connecting…';
            video.play().catch(() => { if (!ended) video.controls = true; });
            track.onended = () => end();
        };
        await peer.setRemoteDescription(message);
        for (const candidate of pending) await peer.addIceCandidate(candidate);
        await peer.setLocalDescription(await peer.createAnswer());
        send({type:'answer', sdp:peer.localDescription.sdp});
    } else if (message.type === 'ice') {
        const ice = {candidate:message.candidate, sdpMLineIndex:message.index ?? 0};
        if (peer?.remoteDescription) await peer.addIceCandidate(ice);
        else pending.push(ice);
    }
}
video.onplaying = () => {
    if (ended) return;
    clearTimeout(timer);
    panel.hidden = true;
    status();
    video.onresize = () => { if (!ended) status(); };
    video.hidden = false;
    get('full').hidden = !video.requestFullscreen && !video.webkitEnterFullscreen;
};
get('full').onclick = () => video.requestFullscreen ? video.requestFullscreen() : video.webkitEnterFullscreen();
get('leave').onclick = () => end();
addEventListener('pagehide', () => end());
if (!/^[a-f0-9]{64}$/.test(ticket)) {
    show('Open an invitation link', 'Ask the host to open Sharecast → Share online in InfinityOS and send you a new link.');
} else if (!window.RTCPeerConnection) {
    show('Browser unsupported', 'Open your invitation in a browser with WebRTC support.');
} else {
    get('join').hidden = false;
    get('join').onclick = () => {
        get('join').hidden = true;
        get('leave').hidden = false;
        show('Requesting access', 'Contacting the host…');
        socket = new WebSocket(location.origin.replace(/^http/,'ws') + '/join', 'room.' + ticket);
        socket.onclose = () => end();
        socket.onerror = () => end('The room is full or the link has expired. Check with the host.');
        let queue = Promise.resolve();
        socket.onmessage = event => {
            queue = queue.then(() => handle(event.data)).catch(() => end(failed));
        };
    };
}
`;
