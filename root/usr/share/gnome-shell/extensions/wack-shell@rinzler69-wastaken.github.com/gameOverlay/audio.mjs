// SPDX-License-Identifier: GPL-3.0-or-later

// Track a previously observed local block only in memory. A replacement
// stream may be live. Never apply the old setting to a new stream.
export class MicBlocks {
    _blocked = new Map();

    observe(streams, unblocked) {
        for (const app of ['Vesktop', 'Discord']) {
            const mic = streams[app + 'Mic'];
            if (mic?.token && mic.mute)
                this._blocked.set(app, mic.token);
            else if (mic?.token && unblocked === mic.token)
                this._blocked.delete(app);
        }
    }

    warning(app, mic) {
        const previous = this._blocked.get(app);
        if (!previous || mic?.mute) return '';
        if (!mic?.token) return 'Local block unconfirmed. Check your mic before speaking.';
        return mic.token === previous ? 'Local mic block was removed.' :
            'Mic stream changed. The new input is not blocked.';
    }

    dismiss(app) {
        this._blocked.delete(app);
    }
}

export function adjacent(choices, current, direction) {
    if (!choices.length) return null;
    const index = choices.indexOf(current);
    if (index < 0) return direction < 0 ? choices.at(-1) : choices[0];
    return choices[(index + choices.length + direction) % choices.length];
}

export function controls(player) {
    const allowed = Boolean(player?.ready && player.canControl);
    return {
        previous: allowed && player.canGoPrevious,
        next: allowed && player.canGoNext,
        playPause: allowed && (player.isPlaying ? player.canPause : player.canPlay),
        volume: allowed && player.canSetVolume && Number.isFinite(player.volume),
        seek: allowed && player.canSeek && player.length > 0,
    };
}

// A desktop device can vanish and its numeric ID be recycled as the
// user browses. Require the exact device object the user previewed.
export function outputChoice(devices, active, preview) {
    const selected = devices.includes(preview) ? preview :
        devices.includes(active) ? active : devices[0] ?? null;
    return {selected, canApply: Boolean(selected && selected !== active)};
}

export function oneLine(value) {
    return (value ?? '').replace(/\s+/g, ' ').trim().slice(0, 256);
}
