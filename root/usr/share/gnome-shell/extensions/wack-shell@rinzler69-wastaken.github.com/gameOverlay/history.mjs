// SPDX-License-Identifier: GPL-3.0-or-later
// Damage timestamps measure updates submitted to the desktop window, including
// generated frames. They cannot identify unique game-engine render submissions.
export class WindowHistory {
    constructor() {
        this.samples = [];
        this._previous = null;
        this._pending = [];
    }

    frame(ms) {
        const delta = ms - this._previous;
        if (this._previous !== null && delta < 1)
            return; // Several damaged surfaces in one commit.
        if (this._previous !== null && delta <= 1000)
            this._pending.push(delta);
        this._previous = ms;
    }

    sample(now, sensors) {
        const frames = this._pending;
        this._pending = [];
        const ms = frames.length ? frames.reduce((a, b) => a + b, 0) / frames.length : null;
        this.samples.push({...sensors, now, ms, fps: ms ? 1000 / ms : null, frames});
        while (this.samples.length > 300 || this.samples[0]?.now <= now - 300000)
            this.samples.shift();
    }

    view(seconds) {
        const since = (this.samples.at(-1)?.now ?? 0) - 1000 * seconds;
        const samples = this.samples.filter(s => s.now > since);
        // Keep the frame callback O(1). Aggregate into tenths of a millisecond
        // only when the chart is open, so a long session has a bounded cost.
        const bins = new Map();
        let count = 0, duration = 0;
        for (const sample of samples) {
            for (const frame of sample.frames) {
                const key = Math.round(frame * 10);
                bins.set(key, (bins.get(key) ?? 0) + 1);
                duration += frame;
                count++;
            }
        }
        const slowest = [...bins.keys()].sort((a, b) => b - a);
        const low = fraction => {
            if (count < fraction) return null;
            const size = Math.ceil(count / fraction);
            let remaining = size, total = 0;
            for (const bucket of slowest) {
                const n = Math.min(remaining, bins.get(bucket));
                total += n * bucket;
                remaining -= n;
                if (!remaining) break;
            }
            return 10000 * size / total;
        };
        return {samples, average: count ? 1000 * count / duration : null, low: low(100), rare: low(1000)};
    }
}

export const series = [
    ['Frames', 'fps', 'ms', 'Window FPS', 'Frame time', 'fps', 'ms'],
    ['Load', 'gpu', 'cpu', 'GPU load', 'CPU load', '%', '%'],
    ['Heat', 'gpuTemp', 'cpuTemp', 'GPU temperature', 'CPU temperature', '°C', '°C'],
    ['Power', 'gpuWatts', 'cpuWatts', 'GPU power', 'CPU power', 'W', 'W'],
    ['Clocks', 'gpuClock', 'cpuClock', 'GPU clock', 'CPU clock', 'MHz', 'MHz'],
    ['Memory', 'vram', 'ram', 'Video memory', 'System memory', 'GiB', 'GiB'],
];

export function value(number, unit = '') {
    if (!Number.isFinite(number)) return '—';
    const digits = unit === 'ms' ? 2 : unit === 'GiB' ? 1 : 0;
    return number.toFixed(digits) + (unit === '%' || !unit ? unit : ' ' + unit);
}

export function formattedTime(seconds) {
    return [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, Math.floor(seconds) % 60]
        .map(n => String(n).padStart(2, '0')).join(':');
}
