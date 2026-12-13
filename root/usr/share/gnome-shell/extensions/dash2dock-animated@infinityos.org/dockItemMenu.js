'use strict';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as BoxPointer from 'resource:///org/gnome/shell/ui/boxpointer.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import { trySpawnCommandLine } from './utils.js';
import { DownloadDrag } from './downloadDrag.js';
import { downloadsFan, fanLabel, folderItemsOrOpen } from './folderClick.js';
// import { trySpawnCommandLine } from 'resource:///org/gnome/shell/misc/util.js';

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Clutter from 'gi://Clutter';
import Meta from 'gi://Meta';
import St from 'gi://St';
import Graphene from 'gi://Graphene';
const Point = Graphene.Point;

import { DockPosition } from './dock.js';
import { Vector } from './vector.js';

const ANIM_POSITION_PER_SEC = 450 / 1000;

export const DockItemList = GObject.registerClass(
  {},
  class DockItemList extends St.Widget {
    _init(renderer, params) {
      super._init({
        name: 'DockItemList',
        reactive: true,
        // style_class: 'hi',
        ...params,
      });

      this._box = null;
      this._labels = null;

      this.connect('destroy', () => this._dragSource?.destroy());
      this.connect('button-press-event', (obj, evt) => {
        if (!this._box || !this._box.get_children().length) {
          return Clutter.EVENT_PROPAGATE;
        }
        this.slideOut();
        return Clutter.EVENT_PROPAGATE;
      });
    }

    static createItem(dock, f) {
      let file_explorer = dock.extension.file_explorer();
      let target = dock.createItem(f.path);
      target._onClick = async () => {
        if (
          dock._position != DockPosition.BOTTOM &&
          dock._position != DockPosition.TOP
        ) {
          target.activateNewWindow();
          return;
        }
        let files;
        try {
          files = await folderItemsOrOpen({
            items: () => dock.extension.services[f.items],
            prepare: f.prepare,
            // The download monitor may still be waiting for its debounce timer.
            refresh: f.icon === '_downloadsIcon'
              ? () => dock.extension.services.checkDownloads()
              : null,
            open: () => {
              const folder = f.folder.includes('://')
                ? Gio.File.new_for_uri(f.folder)
                : Gio.File.new_for_path(f.folder);
              Gio.AppInfo.launch_default_for_uri(folder.get_uri(), null);
            },
          });
        } catch (err) {
          console.error(err);
          return;
        }
        if (!files || !target._menu) return;
        let step;
        if (f.icon === '_downloadsIcon') {
          const monitor = dock._monitor;
          const scale = monitor.geometry_scale;
          const size = dock._iconSizeScaledDown * scale;
          const [, targetY] = target.get_transformed_position();
          // Reserve the first slot and clearance for the dock's hover translation.
          const room = dock._position === DockPosition.BOTTOM
            ? targetY - monitor.y - 1.5 * size
            : monitor.y + monitor.height - targetY - 3 * size;
          const openFolder = {
            name: GLib.get_language_names()[0].startsWith('pl') ? 'Otwórz Pobrane' : 'Open Downloads',
            exec: '/usr/libexec/infinityos-open-downloads',
            icon: target._icon.gicon ?? target._icon.icon_name,
            type: 'exec',
          };
          ({ items: files, step } = downloadsFan(files, openFolder, size, scale, room));
        } else {
          files.sort((a, b) => b.index - a.index);
          if (files.length < dock.extension.services[f.itemsLength]) {
            files.push({
              name: 'More...',
              exec: `${file_explorer} "${f.folder}"`,
              icon: target._icon.gicon ?? target._icon.icon_name,
              type: 'exec',
            });
          }
        }

        if (!dock._list) {
          dock._list = new DockItemList();
          dock._list.dock = dock;
          Main.uiGroup.add_child(dock._list);
        } else if (dock._list.visible) {
          dock._list.slideOut();
        } else {
          // remove and re-add so that it is repositioned to topmost
          Main.uiGroup.remove_child(dock._list);
          Main.uiGroup.add_child(dock._list);
          dock._list.visible = true;
        }

        if (dock._list && dock._list.visible && !dock._list._hidden) {
          dock._list.slideIn(target, files, step);
        }
      };

      return target;
    }

    slideIn(target, list, step) {
      if (this._box) {
        this.remove_child(this._box);
        this._box = null;
        this.remove_child(this._labels);
        this._labels = null;
      }

      if (!list.length) return;

      this.opacity = 0;

      let dock = this.dock;
      this.x = dock._monitor.x;
      this.y = dock._monitor.y;
      this.width = dock._monitor.width;
      this.height = dock._monitor.height;

      this._hidden = false;
      this.reactive = true;
      this.pressed = null;
      this._dragSource?.destroy();
      this._dragSource = null;
      this._hiddenFrames = 0;

      this._target = target;

      this._box = new St.Widget({});
      this.add_child(this._box);
      this._labels = new St.Widget({});
      this.add_child(this._labels);

      dock._updateIconEffect();

      let iconSize = dock._iconSizeScaledDown * dock._monitor.geometry_scale;
      // dock.dash._box.first_child._icon.width;

      // scaling hack - temporary
      let iconAdjust = 1;
      // if (dock._scaleFactor != 1 && dock._scaleFactor != 2) {
      //   iconAdjust += 0.5;
      // }

      let icon_size = iconSize * iconAdjust;
      list.forEach((l) => {
        let w = new St.Widget({});
        let wl = new St.Widget({});
        let icon = new St.Widget({
          name: 'icon_placeholder',
          reactive: true,
          track_hover: true,
        });
        icon.set_size(icon_size, icon_size);

        this._box.add_child(w);
        this._labels.add_child(wl);

        let short = (l.name ?? '').replace(/(.{32})..+/, '$1...');
        let label = new St.Label({ style_class: 'dash-label', text: short });
        w.add_child(icon);
        w._label_container = wl;
        wl.add_child(label);
        w._icon = icon;
        w._label = label;
        w.createActualIcon = () => {
          let _icon = new St.Icon({
            name: 'icon',
            ...(typeof l.icon === 'string'
              ? { icon_name: l.icon }
              : { gicon: l.icon }),
            icon_size: icon_size,
          });
          w._icon.add_child(_icon);
        };
        label.opacity = 0;

        if (target === dock._downloadsIcon && l.path)
          w.file = l;
        label.reactive = true;
        // A press starts a possible drag. Only an ordinary release opens the
        // file, including while the fan is animating or DING is unavailable.
        const moved = event => {
          const [x, y] = event.get_coords();
          return Math.hypot(x - this.pressed.x, y - this.pressed.y) >= Meta.prefs_get_drag_threshold();
        };
        for (const part of [icon, label]) {
          part.connect('button-press-event', (_, event) => {
            if (event.get_button() === 1) {
              const [x, y] = event.get_coords();
              this.pressed = {x, y, part};
            }
            return Clutter.EVENT_STOP;
          });
          part.connect('motion-event', (_, event) => {
            if (this.pressed && moved(event)) this.pressed.moved = true;
            return Clutter.EVENT_PROPAGATE;
          });
          part.connect('button-release-event', (_, event) => {
            if (!this.pressed || event.get_button() !== 1) return Clutter.EVENT_STOP;
            const click = this.pressed.part === part && !this.pressed.moved && !moved(event);
            this.pressed = null;
            if (click) {
              this.dock._maybeBounce(this._target);
              if (l.type === 'exec') {
                trySpawnCommandLine(l.exec).catch(console.error);
              } else {
                const uri = Gio.File.new_for_path(l.path).get_uri();
                Gio.AppInfo.launch_default_for_uri_async(uri, global.create_app_launch_context(0, -1), null,
                  (_, result) => {
                    try { Gio.AppInfo.launch_default_for_uri_finish(result); }
                    catch (error) { console.error(error); }
                  });
              }
            }
            this.dock._destroyList();
            return Clutter.EVENT_STOP;
          });
        }
      });

      let tp = this._target.get_transformed_position();
      let angleInc = 0 + 2.5 * dock.extension.items_pullout_angle;
      let startAngle = 270 + 1 * angleInc;
      let angle = startAngle;
      let rad = iconSize; // * dock._scaleFactor;

      if (
        dock._position == DockPosition.TOP ||
        dock._position == DockPosition.RIGHT
      ) {
        rad = -iconSize;
      }

      let ox = 0;
      let oy = 0;

      this._iconSize = icon_size;
      let dir_angle = 0;

      switch (dock._position) {
        case DockPosition.BOTTOM:
          ox = 0;
          oy = -icon_size / 4;
          break;
        case DockPosition.TOP:
          ox = 0;
          oy = icon_size * 2;
          break;
        case DockPosition.LEFT:
          oy = icon_size / 4;
          ox = icon_size;
          dir_angle = 90;
          break;
        case DockPosition.RIGHT:
          oy = icon_size / 4;
          ox = -icon_size;
          dir_angle = 90;
          break;
      }

      let children = this._box.get_children();
      children.forEach((l) => {
        let hX = Math.cos((angle + dir_angle) * 0.0174533);
        let hY = Math.sin((angle + dir_angle) * 0.0174533);
        let hl = Math.sqrt(hX * hX + hY * hY);
        hX /= hl;
        hY /= hl;
        hX *= rad;
        hY *= Math.sign(rad) * (step ?? iconSize);

        l.x = tp[0] - this.x + ox;
        l.y = tp[1] - this.y + oy;

        ox += hX;
        oy += hY;

        if (
          dock._position == DockPosition.TOP ||
          dock._position == DockPosition.LEFT
        ) {
          angle -= angleInc;
        } else {
          angle += angleInc;
        }

        l.rotation_angle_z = angle - startAngle;

      });

      if (children.length == 0) return;

      let first = children[0];
      let fx = first.x;
      let fy = first.y;
      children.forEach((l) => {
        l._ox = first.x;
        l._oy = first.y;
        l._oz = 0;
        l._label.opacity = 0;
        l._x = l.x;
        l._y = l.y;

        switch (dock._position) {
          case DockPosition.BOTTOM:
            l._y = l.y - rad * 0.9;
            break;
        }

        l._rotation_angle_z = l.rotation_angle_z;
        l.x = first.x;
        l.y = first.y;
        l._label_container.x = l.x;
        l._label_container.y = l.y;
        l.rotation_angle_z = 0;
      });

      for (let i = 0; i < children.length; i++) {
        let target = children[i];
        let wp = new Vector([first._x, first._y, 0]);
        wp.rotation_angle_z = target._rotation_angle_z;
        target._waypointsIn = [wp];
        target._waypointsOut = [wp];
        for (let j = 0; j <= i; j++) {
          let wp = new Vector([children[j]._x, children[j]._y, 0]);
          wp.rotation_angle_z = children[j]._rotation_angle_z;
          target._waypointsIn.push(wp);
          target._waypointsOut.unshift(wp);
        }

        let start = new Vector([tp[0] - this.x, tp[1] - this.y, 0]);
        target._waypointsIn.unshift(start);
        target._waypointsOut.push(start);
      }
    }

    slideOut() {
      if (!this._hidden) {
        this._dragSource?.destroy();
        this.reactive = true;
        this._hidden = true;
        this._hiddenFrames = 80;
      }
    }

    animate(dt) {
      // let faster
      for (let i = 0; i < 3; i++) {
        // more precise animation
        this._animate(dt / 2);
        this._animate(dt / 2);
      }
    }

    _animate(dt) {
      let dock = this.dock;
      let list = dock._list;
      if (!list) return;

      // Freeze the expanded fan while GTK owns the corresponding input rows.
      if (this._dragSource && !this._hidden) return;

      let target = list._target;
      let list_coef = 2;

      let speed = 3 * ANIM_POSITION_PER_SEC;
      let didAnimate = false;

      if (dock.isVertical()) {
        list.translationY = target._icon.translationY;
        list.translationX =
          -((dock._iconSizeScaledDown / 4) * target._scale) *
            (dock._position == 'left' ? -1 : 1) +
          target._icon.translationX;
      } else {
        list.translationX = target._icon.translationX;
        list.translationY =
          -((dock._iconSizeScaledDown / 4) * target._scale) +
          target._icon.translationY;
      }

      let tw = target.width * target._icon.scaleX;
      let th = target.height * target._icon.scaleY;
      let prev = null;

      if (list._box) {
        list._labels.x = list._box.x;
        list._labels.y = list._box.y;
      }

      list._box?.get_children().forEach((c) => {
        let waypoints = list._hidden ? c._waypointsOut : c._waypointsIn;
        if (!waypoints || !waypoints.length) {
          return;
        }

        if (list._hidden) {
          c._icon.reactive = c._label.reactive = false;
        }

        let posVector = new Vector([c.x, c.y]);
        let wp = waypoints[0];

        didAnimate = true;

        let dir = wp.subtract(posVector);
        let mag = dir.magnitude();
        if (mag > 0) {
          dir = dir.normalize();
        }
        let delta = dir.multiplyScalar(speed * dt);
        posVector = posVector.add(delta);
        if (delta.magnitude() > mag || mag == 0) {
          waypoints.shift();
          posVector = wp;
        }
        c.x = posVector.x;
        c.y = posVector.y;

        c.rotation_angle_z =
          (c.rotation_angle_z + (wp.rotation_angle_z || 0)) / 2;
        const pos = fanLabel(this._iconSize, c.rotation_angle_z,
          dock.extension.downloads_icon_rotate_labels, dock._monitor.geometry_scale);
        c._label_container.set_position(c.x + pos.x, c.y + pos.y);
        c._label_container.rotation_angle_z = pos.rotation;
        const [, width] = c._label.get_preferred_width(-1);
        const [, height] = c._label.get_preferred_height(width);
        c._label.set_position(-width - pos.offset, -height / 2);
        c._label.opacity = list._hidden ? 0 : 255;

        if (!c._icon.first_child) {
          c.createActualIcon();
        }
      });

      if (list._hidden) {
        let opacity = list.opacity - 2;
        if (opacity < 0) opacity = 0;
        list.opacity = opacity;
      } else {
        list.opacity = 255;
      }

      if (!didAnimate && !list._hidden && !this._dragSource) {
        const files = list._box.get_children().filter(item => item.file);
        if (files.length) this._dragSource = new DownloadDrag(this, files);
      }
      if (!didAnimate && list._hidden) {
        // console.log('destroy');
        dock._destroyList();
      }

      target._label.hide();
    }
  }
);
