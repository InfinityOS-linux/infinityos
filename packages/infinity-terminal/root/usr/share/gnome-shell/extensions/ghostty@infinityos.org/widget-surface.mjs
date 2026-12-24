const PALETTE = {
    dark: {
        track: [204 / 255, 188 / 255, 238 / 255, 0.15],
        tones: {
            blue: [0.53, 0.73, 1, 1],
            accent: [181 / 255, 144 / 255, 248 / 255, 1.0],
            amber: [242 / 255, 157 / 255, 56 / 255, 1.0],
            green: [104 / 255, 216 / 255, 158 / 255, 1.0],
            red: [240 / 255, 93 / 255, 110 / 255, 1.0],
            muted: [190 / 255, 178 / 255, 214 / 255, 0.42],
        },
    },
    light: {
        track: [76 / 255, 52 / 255, 112 / 255, 0.13],
        tones: {
            blue: [0.14, 0.39, 0.72, 1],
            accent: [107 / 255, 68 / 255, 171 / 255, 1.0],
            amber: [212 / 255, 107 / 255, 18 / 255, 1.0],
            green: [30 / 255, 126 / 255, 82 / 255, 1.0],
            red: [196 / 255, 43 / 255, 62 / 255, 1.0],
            muted: [98 / 255, 82 / 255, 124 / 255, 0.40],
        },
    },
};

function roundedRect(cr, x, y, w, h, radius) {
    const r = Math.max(0, Math.min(radius, w / 2, h / 2));
    cr.newPath();
    cr.moveTo(x + r, y);
    cr.lineTo(x + w - r, y);
    cr.arc(x + w - r, y + r, r, -Math.PI / 2, 0);
    cr.lineTo(x + w, y + h - r);
    cr.arc(x + w - r, y + h - r, r, 0, Math.PI / 2);
    cr.lineTo(x + r, y + h);
    cr.arc(x + r, y + h - r, r, Math.PI / 2, Math.PI);
    cr.lineTo(x, y + r);
    cr.arc(x + r, y + r, r, Math.PI, Math.PI * 1.5);
    cr.closePath();
}

export function metricTone(metric) {
    if (!Number.isFinite(metric?.value)) return 'muted';
    if (metric.maximum > 0) {
        const ratio = metric.value / metric.maximum;
        if (ratio >= 0.92) return 'red';
        if (ratio >= 0.80) return 'amber';
        return metric.id === 'memory:used' || metric.id?.endsWith(':memory') ? 'blue' : 'accent';
    }
    if (metric.unit === '°C') {
        if (metric.value >= 85) return 'red';
        if (metric.value >= 75) return 'amber';
    }
    return 'accent';
}

export function paintInstrumentScale(cr, width, height, {
    mode = 'bar',
    ratio = 0,
    upload = 0,
    history = [],
    tone = 'accent',
    light = false,
    scale = 1,
} = {}) {
    if (width <= 0 || height <= 0) return;
    const theme = light ? PALETTE.light : PALETTE.dark;
    const ink = theme.tones[tone] ?? theme.tones.accent;
    if (mode === 'bar' || mode === 'network') {
        const barH = Math.min(height, 3 * scale);
        const draw = (x, length, fraction) => {
            const amount = Number.isFinite(fraction) ? Math.min(1, Math.max(0, fraction)) : 0;
            roundedRect(cr, x, height - barH, length, barH, barH / 2);
            cr.setSourceRGBA(...theme.track);
            cr.fill();
            if (amount > 0) {
                roundedRect(cr, x, height - barH, length * amount, barH, barH / 2);
                cr.setSourceRGBA(...ink);
                cr.fill();
            }
        };
        if (mode === 'network') {
            const half = Math.max(0, (width - 5 * scale) / 2);
            draw(0, half, ratio);
            draw(width - half, half, upload);
        } else {
            draw(0, width, ratio);
        }
        return;
    }

    const baseY = height - 1.5 * scale;
    const finite = history.filter(Number.isFinite);
    if (!finite.length) return;
    const maximum = Math.max(1, ...finite) * 1.12;
    const topPad = 1.5 * scale;
    const usableH = Math.max(2, baseY - topPad);
    const pointAt = (value, index) => [
        history.length > 1 ? index * width / (history.length - 1) : width,
        baseY - Math.max(0, value) / maximum * usableH,
    ];

    let segment = [];
    const flushArea = () => {
        if (segment.length < 2) { segment = []; return; }
        cr.newPath();
        cr.moveTo(segment[0][0], baseY);
        for (const [x, y] of segment) cr.lineTo(x, y);
        cr.lineTo(segment.at(-1)[0], baseY);
        cr.closePath();
        cr.setSourceRGBA(ink[0], ink[1], ink[2], light ? 0.16 : 0.20);
        cr.fill();
        segment = [];
    };
    history.forEach((value, index) => {
        if (value === null || !Number.isFinite(value)) flushArea();
        else segment.push(pointAt(value, index));
    });
    flushArea();

    cr.setSourceRGBA(...ink);
    cr.setLineWidth(1.5 * scale);
    let started = false;
    let lastPoint = null;
    history.forEach((value, index) => {
        if (value === null || !Number.isFinite(value)) { started = false; return; }
        const [x, y] = pointAt(value, index);
        if (started) cr.lineTo(x, y);
        else cr.moveTo(x, y);
        started = true;
        lastPoint = [x, y];
    });
    if (lastPoint) {
        cr.stroke();
        const dotX = Math.min(width - 2.2 * scale, Math.max(2.2 * scale, lastPoint[0]));
        cr.arc(dotX, lastPoint[1], 1.5 * scale, 0, Math.PI * 2);
        cr.fill();
    }
}

// Clutter.BinLayout centers non-expanding children; painting on a full-size
// DrawingArea anchors the 1px hairline to the exact bottom edge of the strip.
export function paintSectionDivider(cr, width, height, {light = false, scale = 1} = {}) {
    if (width <= 0 || height <= 0) return;
    const thickness = Math.max(1, Math.round(scale));
    const color = light
        ? [84 / 255, 54 / 255, 122 / 255, 0.22]
        : [188 / 255, 168 / 255, 228 / 255, 0.24];
    cr.setSourceRGBA(...color);
    cr.rectangle(0, height - thickness, width, thickness);
    cr.fill();
}

