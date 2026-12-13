// SPDX-License-Identifier: GPL-3.0-or-later
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const ACTION = 'dock-file-source';
const SIGNATURE = '(sa(iiiiss))';

function rowBounds(item) {
  const icon = item._icon.get_transformed_extents();
  const label = item._label.get_transformed_extents();
  const x = Math.floor(Math.min(icon.get_x(), label.get_x()));
  const y = Math.floor(Math.min(icon.get_y(), label.get_y()));
  const right = Math.max(icon.get_x() + icon.get_width(), label.get_x() + label.get_width());
  const bottom = Math.max(icon.get_y() + icon.get_height(), label.get_y() + label.get_height());
  return [x, y, Math.ceil(right) - x, Math.ceil(bottom) - y, item.file.path, item.file.icon];
}

// Wait for both the fan animation and DING's native surface before handing
// over pointer input. Plain Shell clicks still work if DING is disabled.
export class DownloadDrag {
  constructor(list, items) {
    this.id = GLib.uuid_string_random();
    this.app = Gio.DBusActionGroup.get(Gio.DBus.session, 'com.rastersoft.ding', '/com/rastersoft/ding');
    this.app.list_actions();
    this.changed = this.app.connect('action-state-changed::' + ACTION, (_, _name, state) => {
      if (state.deepUnpack() === this.id)
        list.dock._destroyList();
    });
    this.removed = this.app.connect('action-removed::' + ACTION, () => list.slideOut());
    this.overview = Main.overview.connect('showing', () => list.slideOut());
    this.session = Main.sessionMode.connect('updated', () => list.slideOut());
    this.monitors = Main.layoutManager.connect('monitors-changed', () => list.slideOut());
    const deadline = GLib.get_monotonic_time() + 1500000;
    this.timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 16, () => {
      if (GLib.get_monotonic_time() >= deadline) {
        this.timer = 0;
        this.destroy();
        return GLib.SOURCE_REMOVE;
      }
      if (!this.app.has_action(ACTION) || !list.mapped || list.pressed)
        return GLib.SOURCE_CONTINUE;
      if (!this.rows) {
        this.rows = items.map(rowBounds);
        this.x = Math.min(...this.rows.map(row => row[0]));
        this.y = Math.min(...this.rows.map(row => row[1]));
        this.app.activate_action(ACTION, new GLib.Variant(SIGNATURE, [this.id, this.rows]));
      }
      const title = `File drag ${this.x},${this.y}@!T`;
      const actor = global.get_window_actors().find(a =>
        a.mapped && a.meta_window?.customJS_ding && a.meta_window.title === title);
      const rect = actor?.meta_window.get_frame_rect();
      if (!rect || rect.x !== this.x || rect.y !== this.y)
        return GLib.SOURCE_CONTINUE;
      this.timer = 0;
      this.window = actor.meta_window;
      this.unmanaged = this.window.connect('unmanaged', () => list.slideOut());
      list.reactive = false;
      for (const item of items)
        item._icon.reactive = item._label.reactive = false;
      this.capture = global.stage.connect('captured-event', (_, event) => {
        if (event.type() === Clutter.EventType.KEY_PRESS && event.get_key_symbol() === Clutter.KEY_Escape) {
          list.slideOut();
          return Clutter.EVENT_STOP;
        }
        if (event.type() === Clutter.EventType.BUTTON_PRESS) {
          const [x, y] = event.get_coords();
          const source = global.stage.get_event_actor(event);
          if (!(source && list.contains(source)) &&
              !this.rows.some(([l, t, w, h]) => x >= l && x < l + w && y >= t && y < t + h)) {
            list.slideOut();
            return Clutter.EVENT_STOP;
          }
        }
        return Clutter.EVENT_PROPAGATE;
      });
      return GLib.SOURCE_REMOVE;
    });
  }

  destroy() {
    if (!this.app) return;
    if (this.timer) GLib.Source.remove(this.timer);
    if (this.capture) global.stage.disconnect(this.capture);
    if (this.window) this.window.disconnect(this.unmanaged);
    Main.overview.disconnect(this.overview);
    Main.sessionMode.disconnect(this.session);
    Main.layoutManager.disconnect(this.monitors);
    this.app.disconnect(this.changed);
    this.app.disconnect(this.removed);
    if (this.rows && this.app.has_action(ACTION))
      this.app.activate_action(ACTION, new GLib.Variant(SIGNATURE, [this.id, []]));
    this.app = null;
  }
}
