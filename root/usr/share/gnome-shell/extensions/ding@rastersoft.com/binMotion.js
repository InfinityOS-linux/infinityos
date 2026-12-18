// SPDX-License-Identifier: GPL-3.0-or-later
// One 64-unit drawing for the GTK desktop and the Shell dock. Only animate
// the moving parts of InfinityOS's Kora Bin. The base never changes position.
import Cairo from 'cairo';
import Gio from 'gi://Gio';

export const BURN_MS = 1420;
export const DROP_MS = 515;
export const HOVER_MS = 190;

export function watchEmpty(callback) {
    const bus = Gio.DBus.session;
    const id = bus.signal_subscribe('org.gnome.Nautilus', 'org.infinityos.Trash',
        'Emptied', '/org/gnome/Nautilus', null, Gio.DBusSignalFlags.NONE, callback);
    return () => bus.signal_unsubscribe(id);
}

function ease(t) {
    t = Math.max(0, Math.min(1, t));
    return t * t * (3 - 2 * t);
}

function color(cr, hex, alpha = 1) {
    cr.setSourceRGBA((hex >> 16) / 255, ((hex >> 8) & 255) / 255, (hex & 255) / 255, alpha);
}

function ellipse(cr, x, y, rx, ry) {
    cr.save();
    cr.translate(x, y);
    cr.scale(rx, ry);
    cr.arc(0, 0, 1, 0, 2 * Math.PI);
    cr.restore();
}

function papers(cr, offset) {
    cr.save();
    cr.translate(0, offset);
    cr.setLineWidth(.7);
    function polygon(fill, outline, ...points) {
        for (const [x, y] of points)
            cr.lineTo(x, y);
        cr.closePath();
        color(cr, fill);
        cr.fillPreserve();
        color(cr, outline);
        cr.stroke();
    }
    polygon(0xf8f5ff, 0xc1b3d5, [24, 24], [21, 9], [30, 6], [35, 10], [37, 24]);
    polygon(0xd7cbe6, 0xc1b3d5, [30, 6], [31, 11], [35, 10]);
    color(cr, 0xa798bd);
    cr.moveTo(25, 13);
    cr.lineTo(30, 12);
    cr.moveTo(26, 16);
    cr.lineTo(31, 15);
    cr.stroke();
    polygon(0xbc9d87, 0x8d7369, [34, 24], [35, 12], [43, 13], [46, 18], [43, 26]);
    polygon(0xdcc4ac, 0x92796c, [35, 12], [39, 16], [46, 18], [43, 13]);
    cr.moveTo(43, 13);
    cr.lineTo(39, 16);
    cr.lineTo(38, 26);
    cr.stroke();
    polygon(0xeee8f6, 0xb0a2c5, [17, 22], [18, 16], [21, 13], [25, 14], [28, 18], [27, 24]);
    cr.moveTo(18, 16);
    cr.lineTo(22, 18);
    cr.lineTo(21, 13);
    cr.moveTo(20, 22);
    cr.lineTo(22, 18);
    cr.lineTo(27, 18);
    cr.lineTo(24, 21);
    cr.lineTo(27, 24);
    cr.stroke();
    polygon(0xd2c9df, 0x8c7b9e, [28, 25], [27, 19], [35, 18], [37, 24], [34, 27]);
    ellipse(cr, 31, 18.5, 4, 1.5);
    cr.fill();
    color(cr, 0x574860);
    ellipse(cr, 31, 18.5, 1.5, .55);
    cr.fill();
    cr.restore();
}

function fire(cr, ms, heat) {
    const phase = ms * .022;
    if (heat > 0) {
        const glow = new Cairo.RadialGradient(32, 14, 0, 32, 14, 29);
        glow.addColorStopRGBA(0, 1, .66, .25, .92 * heat);
        glow.addColorStopRGBA(.45, 1, .38, .2, .42 * heat);
        glow.addColorStopRGBA(1, 1, .3, .22, 0);
        cr.setSource(glow);
        cr.paint();
        cr.save();
        cr.translate(32, 22);
        cr.scale(Math.sqrt(heat), heat);
        cr.translate(-32, -22);
        const flame = new Cairo.LinearGradient(0, -10, 0, 22);
        flame.addColorStopRGB(0, 1, .70, .22);
        flame.addColorStopRGB(.52, 1, .32, .15);
        flame.addColorStopRGB(1, 1, .47, .24);
        cr.setSource(flame);
        for (let i = 0; i < 3; i++) {
            const x = 25 + i * 7;
            const q = phase + 2.7 * i;
            const top = (i === 1 ? -9 : 1) - 3 * Math.sin(q * .75) - Math.cos(q * 1.35);
            const tip = x + 4 * Math.sin(q * .57);
            cr.moveTo(x - 5, 21);
            cr.curveTo(x - 9, 15, x - 5, 10, x - 5, 9);
            cr.curveTo(x - 5, 11, x - 3, 12, x - 2, 12);
            cr.curveTo(x + 2, 6, tip - 6, top + 7, tip, top);
            cr.curveTo(tip - 1, top + 6, x + 10, 8, x + 6, 19);
            cr.curveTo(x + 4, 24, x - 2, 24, x - 5, 21);
            cr.fill();
        }
        color(cr, 0xffc239);
        cr.moveTo(21, 19);
        cr.curveTo(18, 15, 21, 10, 22, 9);
        cr.curveTo(22, 16, 32, 15, 29 + 2 * Math.sin(phase), 2);
        cr.curveTo(38, 6, 34, 18, 42, 8);
        cr.curveTo(49, 26, 23, 27, 21, 19);
        cr.fill();
        color(cr, 0xfff5bb);
        cr.moveTo(25, 21);
        cr.curveTo(23, 19, 26, 16, 26, 15);
        cr.curveTo(27, 20, 33, 17, 31 + Math.sin(phase), 10);
        cr.curveTo(46, 24, 30, 26, 25, 21);
        cr.fill();
        cr.restore();
        color(cr, 0xffb267, heat * .8);
        cr.setLineWidth(1.7);
        cr.moveTo(13, 20);
        cr.curveTo(25.67, 28.67, 38.33, 28.67, 51, 20);
        cr.stroke();
    }
    for (let i = 0; i < 16; i++) {
        const age = (ms - 80 - i * 57) / (360 + i % 4 * 65);
        if (age <= 0 || age >= 1)
            continue;
        const x = 32 + Math.sin(i * 4.8) * (5 + 14 * age) + Math.sin(phase * .21 + i) * 2;
        color(cr, i % 2 ? 0xff8746 : 0xffce61, Math.sin(Math.PI * age));
        ellipse(cr, x, 19 - age * (24 + i % 3 * 6), .68, 1.08);
        cr.fill();
    }
}


export function drawBin(cr, full, open, dropMs = null, burnMs = null) {
    let bounce = 0;
    let offset = 0;
    if (dropMs !== null) {
        open = 1 - ease((dropMs - 140) / 235);
        const t = Math.max(0, Math.min(1, (dropMs - 150) / (DROP_MS - 150)));
        bounce = Math.sin(t * Math.PI * 2) * (1 - t) ** 2;
        if (!full)
            offset = 18 * (1 - ease((dropMs - 110) / 175));
        full = true;
    }
    const heat = burnMs === null ? 0 : ease(burnMs / 300) * (1 - ease((burnMs - 735) / 480));
    if (burnMs !== null) {
        full = burnMs < 775;
        offset = 19 * ease((burnMs - 120) / 650);
    }
    const rx = 19 + 3.1 * open + 1.6 * bounce;
    const ry = 7 + 1.55 * open;
    const y = 20 - 1.6 * open + 3.3 * bounce;
    const body = new Cairo.LinearGradient(13, 19, 51, 57);
    body.addColorStopRGB(0, .533, .439, .714);
    body.addColorStopRGB(.42, .392, .325, .58);
    body.addColorStopRGB(1, .267, .204, .337);
    for (const depth of [2, 0]) {
        cr.moveTo(32 - rx, y - 1);
        cr.lineTo(17, 49 + depth);
        cr.curveTo(17.67, 54.33 + depth, 20.67, 57 + depth, 26, 57 + depth);
        cr.lineTo(38, 57 + depth);
        cr.curveTo(43.33, 57 + depth, 46.33, 54.33 + depth, 47, 49 + depth);
        cr.lineTo(32 + rx, y - 1);
        if (depth)
            color(cr, 0x221b30);
        else
            cr.setSource(body);
        cr.fill();
    }
    const rim = new Cairo.LinearGradient(0, y - ry, 0, y + ry);
    rim.addColorStopRGB(0, .64, .54, .8);
    rim.addColorStopRGB(1, .392, .325, .58);
    cr.setSource(rim);
    ellipse(cr, 32, y, rx, ry);
    cr.fill();
    color(cr, 0x221b30);
    ellipse(cr, 32, y, rx - 3.5, ry - 2.5 + .45 * open);
    cr.fillPreserve();
    if (full) {
        cr.save();
        cr.rectangle(32 - rx + 3.5, 0, 2 * rx - 7, y);
        cr.clip();
        papers(cr, offset + 6 * open + 5 * bounce);
        cr.restore();
    }
    cr.newPath();
    color(cr, 0x8970b5);
    cr.setLineWidth(2.5);
    cr.moveTo(32 - rx, y);
    const lip = y + (2 * ry - 1) * 2 / 3;
    cr.curveTo(32 - rx / 3, lip, 32 + rx / 3, lip, 32 + rx, y);
    cr.stroke();
    color(cr, 0xf8f5ff);
    cr.setLineWidth(2);
    cr.setLineCap(Cairo.LineCap.ROUND);
    for (const [x, top, end, bottom] of [[23, 33, 25, 48], [32, 34, 32, 50], [41, 33, 39, 48]]) {
        cr.moveTo(x, top);
        cr.lineTo(end, bottom);
    }
    cr.stroke();
    if (burnMs !== null)
        fire(cr, burnMs, heat);
}
