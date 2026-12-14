# Infinity Share beta

Open Quick Settings → Cast → Share. Click Copy Link and send it privately to one trusted viewer. Opening the page alone does not consume the link. The viewer clicks Request access within ten minutes and reads the six-digit code back to the host. Verify the code before approving, then choose the window or display in GNOME. Closing the window, locking the desktop, stopping from Cast or revoking capture ends sharing. Use a fresh invitation after disconnecting.

The beta sends video only. Both peers may see each other's network address. No TURN relay is configured, so restrictive networks can prevent direct connections. Avoid sharing sensitive windows. A viewer can record what they see.

## Packaging and service

The shell overlay and its additional dependencies are installed only by the beta build. The sender uses the packaged FluxCast portal helper and GStreamer. Stable Cast and display discovery remain independent.

The beta Worker is deployed separately from RPM signing at https://infinity-share-beta.infinityos.workers.dev/. Deploy both .mjs modules together with worker.mjs as the entry point, compatibility date 2026-06-01, logs off, previews off. Bind ROOMS to the SQLite Durable Object class Room (first migration v1). Bind LIMIT to a rate limiter with namespace 7291 and a limit of 20 upgrades per 60 seconds per IP per location. Stay on Workers Free. The public page, scripts and room traffic count toward the free quotas. If exhausted, new connections can fail.

The invitation uses an unguessable server-assigned room ID. It travels in the URL fragment and WebSocket subprotocol, never in the HTTP path. Each room accepts one viewer and passes only bounded session descriptions and ICE messages. WebSocket attachments keep the single-use flag and deadline during hibernation. Rooms have no persistent media or invitation database. WebRTC sends the encrypted video directly. Cloudflare provides STUN and signaling.

For release testing, run the Cast tests and compare both RPM file lists. Confirm a fresh link never starts capture by itself, a second viewer cannot join, declining terminates the room, the first viewer sees moving video after consent, and stopping from either endpoint closes the other. Test both a monitor and a window under Wayland.
