# Sharecast

Open **Quick Settings → Sharecast → Share online**. Choose a video source, resolution and frame rate before generating the link. Copy the same private link to up to four trusted viewers. Keep the Share window open.

- **Screen or window** opens GNOME’s picker after the first approval. One selection applies to all viewers.
- **Webcam** lets you select a local Video4Linux camera. Camera capture starts when the first viewer connects.
- **Local video file** plays once when the first viewer connects. Later viewers join at the current position. Use **Share file audio** to mute or restore the soundtrack for everyone. File support depends on installed GStreamer codecs.

## Audio

For **Screen** and **Webcam**, choose audio before generating the link. Both switches start off. Changing the video source or refreshing the device list resets them.

- **Desktop audio** shares every app and notification playing through the chosen output, even when you share a single window.
- **Microphone** shares the selected input. Headphones help prevent feedback.
- Use the arrow beside a device to choose another one when several are available. Refresh the list after connecting a device.

Audio capture starts only when the first approved viewer connects. Switch either selected device off to release it, then on to reconnect. If a device disappears, the other input and video continue. Generate a new link to add a device you did not select during setup. File sharing uses only the file’s own soundtrack.

Viewers receive one stereo Opus track when audio is enabled. Each browser starts muted and has its own **Unmute** button.

## Video quality

When a 21:9 display is connected, **Screen** offers both **16:9** and **21:9**. A single ultrawide display defaults to 21:9. With multiple displays, choose the aspect ratio that matches the screen you plan to share. For example, a 3440 × 1440 display offers 1720 × 720, 2560 × 1080 and 3440 × 1440. The list updates when displays change during setup. Once you generate a link the output size stays fixed. The encoder fits the selected screen or window without stretching.

Standard sizes are 480p, 720p, 1080p and 1440p. Choose a maximum of 15, 24, 30 or 60 fps. Defaults are 720 lines and 30 fps. The displayed upload estimate uses the target video bitrate plus 96 kbps for an audio track when present. It excludes network overhead. The host encodes once and uploads a separate copy to each viewer. The live estimate counts connected viewers. Lower the resolution or frame rate if CPU or upload capacity is limited.

## Admission and privacy

A viewer clicks **Request access** within ten minutes of link creation. Confirm their six-digit code privately before clicking **Approve**. Decline an unfamiliar request or remove an individual viewer from the list. Pending requests also occupy a slot and expire after three minutes. Viewers cannot see other viewers’ codes or control the desktop. An expired invitation blocks new joins while existing viewers continue. Stopping, locking, closing the Share window, ending the source or losing the last approved viewer ends the session.

The encrypted stream travels directly between peers, so they may learn each other’s network address. No TURN relay is configured. Restrictive networks may prevent a connection. A viewer can record what they see and hear.

## Packaging and service

The stable infinityos-shell-extensions package installs the sender and requires the packaged FluxCast portal helper and GStreamer. Wireless display discovery works independently of the online service.

Deploy both .mjs modules together at https://infinity-share-beta.infinityos.workers.dev/ with worker.mjs as the entry point, compatibility date 2026-06-01, logs off, previews off. Keep the existing ROOMS binding to the SQLite Durable Object class Room (first migration v1). Bind LIMIT to a rate limiter with namespace 7291 and a limit of 20 upgrades per 60 seconds per IP per location. Stay on Workers Free. If the free quotas are exhausted, new connections can fail.

The invitation uses an unguessable server-assigned room ID in the URL fragment and WebSocket subprotocol. Hosts use /group. The previous beta uses /open for single-use invitations. The service assigns each viewer a unique peer ID for signaling. The host must approve it before WebRTC setup. Only the server stamps viewer messages with the ID. WebSocket attachments keep request state across hibernation. Rooms have no persistent media or invitation database.

For release testing, exercise the Cast and room tests and compare both RPM file lists. Check simultaneous Chromium and Firefox playback, a late arrival, desktop and microphone capture separately and together, live mute, device removal, file mute, a declined request, independent disconnects, locked desktop and teardown. Test both a monitor and a window under Wayland and each available webcam.
