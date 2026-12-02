export const WIDGET_RADIUS = 24;

const PALETTE = {
    dark: {
        shadow: [6 / 255, 4 / 255, 14 / 255, 0.28],
        surface: [36 / 255, 30 / 255, 52 / 255, 0.76],
        surfaceActive: [54 / 255, 45 / 255, 78 / 255, 0.86],
        topSheen: [1, 1, 1, 0.045],
        bottomRecess: [12 / 255, 8 / 255, 22 / 255, 0.12],
        outline: [0.87, 0.80, 1.0, 0.32],
        outlineActive: [0.91, 0.85, 1.0, 0.54],
        highlight: [218 / 255, 199 / 255, 1.0, 0.55],
        highlightActive: [236 / 255, 224 / 255, 1.0, 0.74],
        tickMinor: [214 / 255, 202 / 255, 238 / 255, 0.22],
        tickMajor: [228 / 255, 218 / 255, 248 / 255, 0.44],
        track: [204 / 255, 188 / 255, 238 / 255, 0.15],
        needle: [246 / 255, 243 / 255, 252 / 255, 0.92],
        tones: {
            accent: [181 / 255, 144 / 255, 248 / 255, 1.0],
            amber: [242 / 255, 157 / 255, 56 / 255, 1.0],
            green: [104 / 255, 216 / 255, 158 / 255, 1.0],
            red: [240 / 255, 93 / 255, 110 / 255, 1.0],
            muted: [190 / 255, 178 / 255, 214 / 255, 0.42],
        },
    },
    light: {
        shadow: [42 / 255, 26 / 255, 68 / 255, 0.09],
        surface: [253 / 255, 251 / 255, 255 / 255, 0.90],
        surfaceActive: [1, 1, 1, 0.97],
        topSheen: [1, 1, 1, 0.62],
        bottomRecess: [88 / 255, 58 / 255, 128 / 255, 0.035],
        outline: [76 / 255, 48 / 255, 112 / 255, 0.24],
        outlineActive: [98 / 255, 60 / 255, 150 / 255, 0.46],
        highlight: [70 / 255, 40 / 255, 100 / 255, 0.35],
        highlightActive: [98 / 255, 60 / 255, 150 / 255, 0.52],
        tickMinor: [72 / 255, 50 / 255, 104 / 255, 0.22],
        tickMajor: [62 / 255, 40 / 255, 94 / 255, 0.44],
        track: [76 / 255, 52 / 255, 112 / 255, 0.13],
        needle: [34 / 255, 26 / 255, 48 / 255, 0.90],
        tones: {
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
        return 'accent';
    }
    if (metric.unit === '°C') {
        if (metric.value >= 85) return 'red';
        if (metric.value >= 75) return 'amber';
    }
    return 'accent';
}

// One continuous Cairo capsule matches the dock's rounded pill silhouette and
// upper specular rim without St per-side border seams at the lower corners.
export function paintWidgetCapsule(cr, width, height, {
    radius = WIDGET_RADIUS,
    light = false,
    active = false,
    scale = 1,
} = {}) {
    const highlight = 1.75 * scale;
    const stroke = 1.0 * scale;
    const pad = Math.max(stroke, highlight) / 2 + 0.75 * scale;
    const w = width - pad * 2;
    const h = height - pad * 2;
    if (w <= 0 || h <= 0) return;
    const theme = light ? PALETTE.light : PALETTE.dark;
    const r = Math.max(0, Math.min(radius * scale - pad, w / 2, h / 2));

    roundedRect(cr, pad, pad + 0.65 * scale, w, h, r);
    cr.setSourceRGBA(...theme.shadow);
    cr.setLineWidth(1.3 * scale);
    cr.stroke();

    cr.save();
    roundedRect(cr, pad, pad, w, h, r);
    cr.clip();
    cr.setSourceRGBA(...(active ? theme.surfaceActive : theme.surface));
    cr.paint();
    cr.rectangle(pad, pad, w, h * 0.52);
    cr.setSourceRGBA(...theme.topSheen);
    cr.fill();
    cr.rectangle(pad, pad + h * 0.52, w, h * 0.48);
    cr.setSourceRGBA(...theme.bottomRecess);
    cr.fill();
    cr.restore();

    roundedRect(cr, pad, pad, w, h, r);
    cr.setSourceRGBA(...(active ? theme.outlineActive : theme.outline));
    cr.setLineWidth(stroke);
    cr.stroke();

    cr.save();
    cr.rectangle(0, 0, width, Math.min(pad + highlight * 1.5, height / 2));
    cr.clip();
    roundedRect(cr, pad, pad, w, h, r);
    cr.setSourceRGBA(...(active ? theme.highlightActive : theme.highlight));
    cr.setLineWidth(highlight);
    cr.stroke();
    cr.restore();
}

// Braun-inspired graduated instrument scale: fine tick marks paired with a
// recessed rounded meter bar, horizon index, or live time-series sparkline.
export function paintInstrumentScale(cr, width, height, {
    mode = 'bar',
    ratio = 0,
    history = [],
    tone = 'accent',
    light = false,
    scale = 1,
} = {}) {
    if (width <= 0 || height <= 0) return;
    const theme = light ? PALETTE.light : PALETTE.dark;
    const ink = theme.tones[tone] ?? theme.tones.accent;
    const tickCount = 10;

    if (mode === 'bar' || mode === 'ticks') {
        const tickTop = 1.0 * scale;
        const majorBottom = Math.min(height * 0.46, 6.2 * scale);
        const minorBottom = Math.min(height * 0.32, 4.2 * scale);
        cr.setLineWidth(Math.max(1, 0.9 * scale));
        for (let i = 0; i <= tickCount; i++) {
            const major = i === 0 || i === 5 || i === tickCount;
            const x = 0.5 * scale + (width - 1.0 * scale) * (i / tickCount);
            cr.setSourceRGBA(...(major ? theme.tickMajor : theme.tickMinor));
            cr.moveTo(x, tickTop);
            cr.lineTo(x, major ? majorBottom : minorBottom);
            cr.stroke();
        }
        const barH = Math.max(2.5 * scale, Math.min(4.0 * scale, height * 0.30));
        const barY = height - barH - 1.0 * scale;
        roundedRect(cr, 0, barY, width, barH, barH / 2);
        cr.setSourceRGBA(...theme.track);
        cr.fill();
        if (mode === 'ticks') {
            if (tone !== 'muted') {
                const center = width / 2;
                cr.setSourceRGBA(...ink);
                cr.arc(center, barY + barH / 2, barH * 0.62, 0, Math.PI * 2);
                cr.fill();
            }
            return;
        }
        const clamped = Number.isFinite(ratio) ? Math.max(0, Math.min(1, ratio)) : 0;
        if (clamped > 0) {
            const fillW = Math.max(barH, width * clamped);
            roundedRect(cr, 0, barY, Math.min(width, fillW), barH, barH / 2);
            cr.setSourceRGBA(...ink);
            cr.fill();
            if (clamped > 0.03 && clamped < 0.98) {
                const needleX = Math.min(width - 1 * scale, Math.max(1 * scale, width * clamped));
                cr.setSourceRGBA(...theme.needle);
                cr.setLineWidth(1.25 * scale);
                cr.moveTo(needleX, barY - 1.2 * scale);
                cr.lineTo(needleX, barY + barH + 1.0 * scale);
                cr.stroke();
            }
        }
        return;
    }

    // Sparkline mode with subtle Braun reference baseline and graduation ticks.
    const baseY = height - 1.5 * scale;
    const midY = height * 0.5;
    cr.setLineWidth(Math.max(1, 0.85 * scale));
    cr.setSourceRGBA(...theme.track);
    cr.moveTo(0, midY);
    cr.lineTo(width, midY);
    cr.moveTo(0, baseY);
    cr.lineTo(width, baseY);
    cr.stroke();
    for (let i = 0; i <= 4; i++) {
        const x = 0.5 * scale + (width - 1.0 * scale) * (i / 4);
        cr.setSourceRGBA(...theme.tickMinor);
        cr.moveTo(x, baseY - 2.2 * scale);
        cr.lineTo(x, baseY);
        cr.stroke();
    }

    const finite = history.filter(Number.isFinite);
    if (!finite.length) return;
    const maximum = Math.max(1, ...finite) * 1.12;
    const topPad = 2.2 * scale;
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
        cr.arc(dotX, lastPoint[1], 2.0 * scale, 0, Math.PI * 2);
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

