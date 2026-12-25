'use strict';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import { trySpawnCommandLine } from './utils.js';
import { DownloadDrag } from './downloadDrag.js';
import { downloadsFan, folderItemsOrOpen } from './folderClick.js';

import Cairo from 'cairo';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Clutter from 'gi://Clutter';
import Meta from 'gi://Meta';
import St from 'gi://St';

import { DockPosition } from './dock.js';
import { DownloadsMotion } from './downloadsMotion.js';

export const DockItemList = GObject.registerClass(
  {},
  class DockItemList extends St.Widget {
    _init(renderer, params) {
      super._init({
        name: 'DockItemList',
        reactive: true,
        ...params,
      });

      this._box = null;
      this._labels = null;

      this.connect('destroy', () => this._dragSource?.destroy());
      this._dismissOnPress(this);
    }

    _dismissOnPress(actor) {
      actor.connect('button-press-event', () => {
        this.slideOut();
        return Clutter.EVENT_STOP;
      });
    }

    // Mutter routes a press over a Wayland client directly to that client.
    // Keep Shell input everywhere except the exact rows owned by DING.
    handOffRows(rows, items) {
      const outside = new Cairo.Region();
      outside.unionRectangle({x: 0, y: 0, width: this.width, height: this.height});
      for (const [x, y, width, height] of rows)
        outside.subtractRectangle({x: x - this.x, y: y - this.y, width, height});

      for (let i = 0; i < outside.numRectangles(); i++) {
        const area = new St.Widget({...outside.getRectangle(i), reactive: true});
        this._dismissOnPress(area);
        this.insert_child_at_index(area, 0);
      }
      this.reactive = false;
      for (const item of items)
        item._icon.reactive = item._label.reactive = false;
    }

    static createItem(dock, f) {
      let file_explorer = dock.extension.file_explorer();
      let target = dock.createItem(f.path);
      const downloads = f.icon === '_downloadsIcon';
      if (downloads) {
        // The overview owns a stage grab. Claim just this launcher before
        // AppIcon or the app grid handles the same press as an app launch.
        global.stage.connectObject('captured-event', (stage, event) => {
          if (!Main.overview.visible || Main.modalCount > 1 || dock._list ||
              event.type() !== Clutter.EventType.BUTTON_PRESS ||
              event.get_button() !== Clutter.BUTTON_PRIMARY || !target.mapped)
            return Clutter.EVENT_PROPAGATE;
          const [x, y] = event.get_coords();
          const picked = stage.get_actor_at_pos(Clutter.PickMode.REACTIVE, x, y);
          if (!picked) return Clutter.EVENT_PROPAGATE;
          if (!target.contains(picked)) {
            // The magnified icon is a non-reactive clone. Its painted bounds
            // can extend over the app grid, outside the original hit target.
            const actor = target._renderer;
            if (!actor?.mapped || actor._icon !== target._icon ||
                !(Main.layoutManager.overviewGroup.contains(picked) || dock.contains(picked)))
              return Clutter.EVENT_PROPAGATE;
            const [left, top] = actor.get_transformed_position();
            const [width, height] = actor.get_transformed_size();
            if (x < left || x >= left + width || y < top || y >= top + height)
              return Clutter.EVENT_PROPAGATE;
          }
          target._onClick();
          return Clutter.EVENT_STOP;
        }, target);
      }
      target._onClick = async () => {
        const inOverview = Main.overview.visible;
        if (
          !downloads && dock._position != DockPosition.BOTTOM &&
          dock._position != DockPosition.TOP
        ) {
          target.activateNewWindow();
          return;
        }
        if (dock._list) {
          dock._list.slideOut();
          return;
        }
        let files;
        try {
          files = await folderItemsOrOpen({
            items: () => dock.extension.services[f.items],
            prepare: f.prepare,
            // The download monitor may still be waiting for its debounce timer.
            refresh: downloads
              ? () => dock.extension.services.checkDownloads()
              : null,
            open: downloads ? null : () => {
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
        if (!files || !target._menu || dock[f.icon] !== target ||
            inOverview !== Main.overview.visible) return;
        let step;
        if (downloads) {
          const monitor = dock._monitor;
          const scale = monitor.geometry_scale;
          const size = dock._iconSizeScaledDown * scale;
          const [, targetY] = (target._renderer ?? target).get_transformed_position();
          // Reserve the first slot and clearance for the dock's hover translation.
          const room = dock.isVertical()
            ? Math.max(targetY - monitor.y, monitor.y + monitor.height - targetY - size) - size
            : dock._position === DockPosition.BOTTOM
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

        // Another click may have completed while the directory was loading.
        if (dock._list) return;
        dock._list = new DockItemList();
        dock._list.dock = dock;
        if (inOverview)
          Main.layoutManager.addTopChrome(dock._list);
        else
          Main.uiGroup.add_child(dock._list);
        dock._list.slideIn(target, files, step);
      };

      return target;
    }

    slideIn(target, list, step) {
      this.opacity = 0;

      let dock = this.dock;
      if (target === dock._downloadsIcon) {
        this.set_size(global.stage.width, global.stage.height);
        this._inOverview = Main.overview.visible;
        Main.overview.connectObject(this._inOverview ? 'hiding' : 'showing',
          () => this.slideOut(), this);
        global.stage.connectObject('captured-event', (_, event) => {
          if (this._hidden || event.type() !== Clutter.EventType.KEY_PRESS || event.get_key_symbol() !== Clutter.KEY_Escape)
            return Clutter.EVENT_PROPAGATE;
          this.slideOut();
          return Clutter.EVENT_STOP;
        }, this);
      } else {
        this.set_position(dock._monitor.x, dock._monitor.y);
        this.set_size(dock._monitor.width, dock._monitor.height);
      }

      this._hidden = false;
      this.reactive = true;
      this.pressed = null;
      this._target = target;

      this._box = new St.Widget({});
      this.add_child(this._box);
      this._labels = new St.Widget({});
      this.add_child(this._labels);

      dock._updateIconEffect();

      const icon_size = dock._iconSizeScaledDown * dock._monitor.geometry_scale;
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
        icon.add_child(new St.Icon({
          name: 'icon',
          ...(typeof l.icon === 'string' ? {icon_name: l.icon} : {gicon: l.icon}),
          icon_size,
        }));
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
              if (this._inOverview) Main.overview.hide();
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
            this.slideOut();
            return Clutter.EVENT_STOP;
          });
        }
      });

      this._iconSize = icon_size;
      this._motion = new DownloadsMotion(this, step ?? icon_size);
      dock._beginAnimation();
    }

    enableDrag() {
      // DING lives behind the grid. Keep the Shell rows interactive there.
      if (this._dragSource || this._inOverview || this._hidden) return;
      const files = this._box.get_children().filter(item => item.file);
      if (files.length) this._dragSource = new DownloadDrag(this, files);
    }

    slideOut() {
      if (this._hidden) return;
      this._hidden = true;
      this.pressed = null;
      this._dragSource?.destroy();
      this._dragSource = null;
      this.reactive = true;
      this.dock._beginAnimation();
    }

    animate(dt) {
      this._motion?.frame(dt);
    }
  }
);
