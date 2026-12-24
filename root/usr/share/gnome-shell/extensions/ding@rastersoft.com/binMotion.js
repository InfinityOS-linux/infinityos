// SPDX-License-Identifier: GPL-3.0-or-later
// Render the same SVG layers as the theme on both GTK and Shell surfaces.
import Cairo from 'cairo';
import Gio from 'gi://Gio';
import Rsvg from 'gi://Rsvg?version=2.0';

export const RECYCLE_MS = 1260;
export const DROP_MS = 550;
export const HOVER_MS = 210;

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

let artwork;
const viewport = new Rsvg.Rectangle({x: 0, y: 0, width: 120, height: 120});

function recycle(cr, t) {
    const alpha = ease(t * 5) * ease((1 - t) * 5);
    cr.save();
    cr.translate(60, 67);
    cr.rotate(2 * Math.PI * ease(t));
    cr.arc(0, 0, 24, 0, 2 * Math.PI);
    cr.setSourceRGBA(.27, .25, .37, alpha);
    cr.fill();
    cr.setLineCap(Cairo.LineCap.ROUND);
    cr.setLineWidth(4.3);
    for (let i = 0; i < 3; i++) {
        cr.rotate(2 * Math.PI / 3);
        cr.setSourceRGBA(i === 1 ? .78 : .98, i === 1 ? .71 : .97, 1, alpha);
        cr.arc(0, 0, 14, -1.46, 0);
        cr.moveTo(8, -4);
        cr.lineTo(14, 1);
        cr.lineTo(18, -5);
        cr.stroke();
    }
    cr.restore();
}

export function drawBin(cr, full, open, dropMs = null, recycleMs = null) {
    if (!artwork) {
        const file = Gio.File.new_for_uri(import.meta.url).get_parent().get_child('bin.svg');
        artwork = Rsvg.Handle.new_from_file(file.get_path());
    }
    const layer = name => artwork.render_layer(cr, '#' + name, viewport);
    let lift = full ? 23 : 0;
    let offset = 0;
    if (dropMs !== null) {
        // The dragged item is drawn separately by binPoof until it lands.
        lift = 23 + 15 * (1 - ease((dropMs - 145) / 310));
        offset = full ? 0 : 32 * (1 - ease((dropMs - 110) / 185));
        full = true;
    } else if (recycleMs !== null) {
        lift = (23 + 12 * ease(recycleMs / 235)) * (1 - ease((recycleMs - 710) / 365));
        offset = 32 * ease((recycleMs - 140) / 560);
        full = recycleMs < 700;
    } else {
        lift += (38 - lift) * open;
    }

    cr.save();
    cr.scale(64 / 120, 64 / 120);
    layer('base');
    if (full) {
        cr.save();
        cr.rectangle(29, 0, 62, 36);
        cr.save();
        cr.translate(60, 36);
        cr.scale(31, 5.6);
        cr.newSubPath();
        cr.arc(0, 0, 1, 0, 2 * Math.PI);
        cr.restore();
        cr.clip();
        cr.translate(0, offset);
        layer('contents');
        cr.restore();
    }
    layer('lip');
    // Undo the stored full position before applying the live rotation.
    cr.save();
    cr.translate(89 + 4 * lift / 23, 36 - 4 * lift / 23);
    cr.rotate((lift - 23) * Math.PI / 180);
    cr.translate(-93, -32);
    layer('hinge');
    cr.restore();
    if (recycleMs !== null)
        recycle(cr, recycleMs / RECYCLE_MS);
    cr.restore();
}
