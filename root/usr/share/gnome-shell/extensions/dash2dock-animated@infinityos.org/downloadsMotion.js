// SPDX-License-Identifier: GPL-3.0-or-later
import Gio from 'gi://Gio';
import Rsvg from 'gi://Rsvg?version=2.0';
import St from 'gi://St';
import {fanDuration, fanFrame, fanLabel, fanTime} from './folderClick.js';

const viewport = new Rsvg.Rectangle({x: 0, y: 0, width: 64, height: 64});
let artwork;

// The file actors sit between the back and the hinged front of the folder.
// Use the same SVG paths and gradients as the idle launcher, including the arrow.
export function paintFolder(cr, front, open) {
  if (!artwork) {
    const file = Gio.File.new_for_uri(import.meta.url).get_parent().resolve_relative_path('apps/downloads.svg');
    artwork = Rsvg.Handle.new_from_file(file.get_path());
  }
  if (front) {
    cr.translate(32, 56);
    cr.scale(1 + .052 * open, 1 - .225 * open);
    cr.translate(-32, -56);
  }
  artwork.render_layer(cr, front ? '#cover' : '#back', viewport);
}

function layer(front) {
  const area = new St.DrawingArea({reactive: false, width: 128, height: 128});
  area.connect('repaint', actor => {
    const cr = actor.get_context();
    try {
      const [width, height] = actor.get_surface_size();
      cr.scale(width / 64, height / 64);
      paintFolder(cr, front, actor._open ?? 0);
    } finally {
      cr.$dispose();
    }
  });
  return area;
}

export class DownloadsMotion {
  constructor(list, step) {
    this.list = list;
    this.items = list._box.get_children();
    this.duration = fanDuration(this.items.length);
    this.elapsed = 0;
    this.size = list._iconSize;
    const dock = list.dock;
    const vertical = dock._position === 'left' || dock._position === 'right';
    this.labelsRight = dock._position === 'left';
    const belowCenter = vertical && (list._target._renderer ?? list._target).get_transformed_position()[1] + this.size / 2 >
      dock._monitor.y + dock._monitor.height / 2;
    const direction = vertical ? (belowCenter ? -1 : 1) : (dock._position === 'top' ? 1 : -1);
    const turn = vertical ? 0 : 2.5 * dock.extension.items_pullout_angle;
    let dx = vertical ? (this.labelsRight ? 1 : -1) * this.size * 1.4 : 0;
    let dy = vertical ? 0 : direction * this.size * 1.4;
    this.items.forEach((item, index) => {
      item._dx = dx;
      item._dy = dy;
      item._angle = -direction * (index + 1) * turn;
      const angle = item._angle * Math.PI / 180;
      dx += this.size * Math.sin(angle);
      dy += direction * step * Math.cos(angle);
    });

    if (list._target === dock._downloadsIcon && St.Settings.get().gtk_icon_theme === 'InfinityIcons') {
      this.back = layer(false);
      this.cover = layer(true);
      list.insert_child_below(this.back, list._box);
      list.insert_child_above(this.cover, list._box);
    }
    list.connect('destroy', () => this.restore());
  }

  restore() {
    const renderer = this.list._target?._renderer;
    if (renderer && renderer === this.renderer && renderer._icon === this.list._target._icon)
      renderer.opacity = this.opacity;
    this.renderer = null;
  }

  frame(dt) {
    const list = this.list;
    const target = list._target;
    const actor = target._renderer;
    if (!actor?.visible || actor._icon !== target._icon) {
      list.dock._destroyList();
      return;
    }
    const settings = St.Settings.get();
    const instant = !settings.enable_animations || settings.reduced_motion === St.ReducedMotion.REDUCE;
    this.elapsed = fanTime(this.elapsed, this.duration, dt, list._hidden, instant);
    const [left, top] = actor.get_transformed_position();
    const [width, height] = actor.get_transformed_size();
    if (width <= 0 || height <= 0) {
      if (list._hidden) list.dock._destroyList();
      return;
    }
    const x = left - list.x, y = top - list.y;
    if (this.cover) {
      // The dock can reuse this St.Icon for another app when its index changes.
      if (actor !== this.renderer || actor.opacity) this.opacity = actor.opacity;
      this.renderer = actor;
      actor.opacity = 0;
      for (const part of [this.back, this.cover]) {
        part.set_position(x, y);
        part.set_scale(width / 128, height / 128);
        part.opacity = this.opacity;
      }
      const {open} = fanFrame(this.elapsed, this.items.length, 0);
      if (this.cover._open !== open) {
        this.cover._open = open;
        this.cover.queue_repaint();
      }
    }

    list.opacity = 255;
    // Once DING has registered the drag rectangles they must stay stationary.
    if (!list._hidden && list._dragSource) return;
    const dock = list.dock;
    const size = this.size;
    this.items.forEach((item, index) => {
      const state = fanFrame(this.elapsed, this.items.length, index);
      const angle = item._angle * state.travel;
      const pos = fanLabel(size * state.scale, angle, dock.extension.downloads_icon_rotate_labels,
        dock._monitor.geometry_scale);
      const cx = x + width / 2 + item._dx * state.travel;
      const cy = y + height * .54 + item._dy * state.travel;
      item.set_position(cx - pos.x, cy - pos.y);
      item.set_scale(state.scale, state.scale);
      item.rotation_angle_z = angle;
      item.opacity = state.opacity;
      const label = item._label;
      const [, w] = label.get_preferred_width(-1);
      const [, h] = label.get_preferred_height(w);
      item._label_container.set_position(cx, cy);
      item._label_container.rotation_angle_z = pos.rotation;
      label.set_position(this.labelsRight ? pos.offset : -w - pos.offset, -h / 2);
      label.opacity = state.label;
      item._icon.reactive = !list._hidden && state.travel > .7;
      label.reactive = !list._hidden && state.label > 0;
    });
    target._label.hide();
    if (list._hidden && !this.elapsed) dock._destroyList();
    else if (!list._hidden && this.elapsed === this.duration) list.enableDrag();
  }
}
