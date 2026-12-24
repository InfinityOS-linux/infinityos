// SPDX-License-Identifier: GPL-3.0-or-later
import Cairo from 'cairo';
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const clouds = [
    [-13, -3, -41, -24, 10, .015], [-8, -7, -26, -41, 12, 0],
    [0, -7, -5, -49, 12, .020], [5, -6, 15, -43, 10, .035],
    [11, -4, 35, -29, 11, 0], [14, 0, 42, -12, 6, .025],
];
const specks = [[-47, -14], [-32, -52], [4, -58], [35, -44], [47, -26]];
const mix = (a, b, t) => a + (b - a) * t;
function smooth(t) {
    t = Math.max(0, Math.min(1, t));
    return t * t * (3 - 2 * t);
}

const contours = clouds.map((_, j) => Array.from({length: 30}, (unused, i) => {
    const angle = 2 * Math.PI * i / 30;
    const r = 1 + .135 * Math.cos(4 * angle + j * .92) + .055 * Math.sin(3 * angle - j * .92);
    return [r * Math.cos(angle), r * Math.sin(angle)];
}));

function paintBurst(cr, seconds) {
    clouds.forEach(([ox, oy, ex, ey, radius, delay], j) => {
        const p = (seconds - delay) / .53;
        if (p <= 0 || p >= 1)
            return;
        const travel = 1 - (1 - p) ** 2.4;
        const r = radius * (.40 + .65 * smooth(p / .28)) * (1 - .8 * smooth((p - .40) / .6));
        const alpha = Math.min(1, p / .10) * (1 - smooth((p - .30) / .70)) * .91;
        cr.save();
        cr.translate(mix(ox, ex, travel), -16 + mix(oy, ey, travel));
        cr.rotate((p - .2) * (j % 2 ? .85 : -.8));
        cr.scale(r, r * .83);
        const points = contours[j];
        cr.moveTo(...points[0]);
        for (let i = 0; i < 30; ++i) {
            const a = points[(i + 29) % 30], b = points[i];
            const c = points[(i + 1) % 30], d = points[(i + 2) % 30];
            cr.curveTo(b[0] + (c[0] - a[0]) / 6, b[1] + (c[1] - a[1]) / 6,
                c[0] - (d[0] - b[0]) / 6, c[1] - (d[1] - b[1]) / 6, ...c);
        }
        cr.closePath();
        const gradient = new Cairo.LinearGradient(0, -1, 0, 1);
        gradient.addColorStopRGBA(0, .96, .91, 1, alpha);
        gradient.addColorStopRGBA(.48, .83, .72, .95, alpha);
        gradient.addColorStopRGBA(1, .61, .48, .78, alpha);
        cr.setSource(gradient);
        cr.fill();
        cr.restore();
    });
    const p = (seconds - .02) / .43;
    if (p <= 0 || p >= 1)
        return;
    const travel = 1 - (1 - p) ** 2;
    cr.setSourceRGBA(.91, .81, 1, Math.sin(Math.PI * p) * .9);
    for (const [ex, ey] of specks) {
        cr.arc(ex * (.55 + travel * .45), -16 + ey * (.48 + travel * .52),
            1.75 * (1 - p * .6), 0, Math.PI * 2);
        cr.fill();
    }
}

// The caller supplies the current Bin geometry so dock magnification can move
// while the animation is running. Nothing here participates in drag picking.
export function playDropEffect(geometry, sourceIcon, onFrame, onDone, folder = false) {
    const settings = St.Settings.get();
    if (!settings.enable_animations || settings.reduced_motion === St.ReducedMotion.REDUCE || Main.sessionMode.isLocked)
        return null;
    const animatedBin = !folder && settings.gtk_icon_theme === 'InfinityIcons';
    const group = new Clutter.Actor({reactive: false});
    const paper = new St.Icon({gicon: Gio.Icon.new_for_string(sourceIcon), reactive: false});
    const smoke = new St.DrawingArea({reactive: false});
    group.add_child(paper);
    group.add_child(smoke);
    Main.uiGroup.add_child(group);
    let t = 0;
    smoke.connect('repaint', () => {
        const cr = smoke.get_context();
        try {
            const [w, h] = smoke.get_surface_size();
            cr.scale(w / 120, h / 150);
            cr.translate(60, 80);
            if (folder) {
                // A short ripple follows the file into the folder opening.
                const p = (t - .19) / .25;
                if (p > 0 && p < 1) {
                    cr.translate(0, 1);
                    cr.scale(1, .28);
                    cr.arc(0, 0, 9 + 22 * smooth(p), 0, 2 * Math.PI);
                    cr.setLineWidth(3 * (1 - .5 * p));
                    cr.setSourceRGBA(.84, .71, 1, .84 * Math.sin(Math.PI * p));
                    cr.stroke();
                }
            } else if (!animatedBin) {
                paintBurst(cr, t - .14);
            }
        } finally {
            cr.$dispose();
        }
    });
    paper.set_pivot_point(.5, .5);
    const timeline = new Clutter.Timeline({duration: folder ? 440 : animatedBin ? 180 : 705, actor: group});
    function frame(ms) {
        const bounds = geometry();
        if (!bounds || Main.sessionMode.isLocked) {
            group.destroy();
            return;
        }
        const [cx, cy, size] = bounds;
        t = ms / 1000;
        group.set_position(cx - size * .6, cy - size * .8);
        smoke.set_size(size * 1.2, size * 1.5);
        const impact = folder ? .19 : animatedBin ? .18 : .14;
        const f = Math.min(t / impact, 1);
        const width = Math.max(1, Math.round(size * (folder ? .68 : animatedBin ? .38 : .5696)));
        paper.icon_size = width;
        paper.set_size(width, width);
        const y = folder ? .42 + .39 * smooth(f) : animatedBin ? .24 + .38 * f * f : .58 + .12 * f * f;
        paper.set_position(size * (animatedBin ? .6 : .57) - width / 2, size * y - width / 2);
        paper.set_scale(1 - f ** 1.35, 1 - f ** 1.35);
        paper.rotation_angle_z = -.17 * f * 180 / Math.PI;
        paper.visible = f < 1;
        const v = Math.max(0, t - impact);
        if (!animatedBin) {
            onFrame?.(.095 * Math.sin(v * 34) * Math.exp(-v * 10));
            smoke.queue_repaint();
        }
    }
    group.connect('destroy', () => { timeline.stop(); onDone(); });
    timeline.connect('new-frame', (_, ms) => frame(ms));
    timeline.connect('completed', () => group.destroy());
    frame(0);
    if (group.get_parent())
        timeline.start();
    return group;
}
