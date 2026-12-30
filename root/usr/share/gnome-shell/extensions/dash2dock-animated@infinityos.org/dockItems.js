'use strict';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import { trySpawnCommandLine } from './utils.js';

// import { trySpawnCommandLine } from 'resource:///org/gnome/shell/misc/util.js';

import { AppIcon } from 'resource:///org/gnome/shell/ui/appDisplay.js';
import * as DND from 'resource:///org/gnome/shell/ui/dnd.js';

import Shell from 'gi://Shell';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Clutter from 'gi://Clutter';
import St from 'gi://St';

import {
  DashItemContainer,
} from 'resource:///org/gnome/shell/ui/dash.js';

import { DockPosition } from './dock.js';
import { paintDockOutline } from './dock-outline.mjs';
import { dockSurfaceLayers, paintDockSurface } from './dock-surface.mjs';

class DockItemMenu extends PopupMenu.PopupMenu {
  constructor(sourceActor, side = St.Side.TOP, params = {}) {
    if (Clutter.get_default_text_direction() === Clutter.TextDirection.RTL) {
      if (side === St.Side.LEFT) side = St.Side.RIGHT;
      else if (side === St.Side.RIGHT) side = St.Side.LEFT;
    }

    super(sourceActor, 0.5, side);

    let { desktopApp } = params;
    if (!desktopApp) return;

    this.desktopApp = desktopApp;

    this._newWindowItem = this.addAction('Open Window', () => {
      let workspaceManager = global.workspace_manager;
      let workspace = workspaceManager.get_active_workspace();
      let ctx = global.create_app_launch_context(0, workspace);
      desktopApp.launch([], ctx);
      this._onActivate();
    });

    desktopApp.list_actions().forEach((action) => {
      let name = desktopApp.get_action_name(action);
      this.addAction(name, () => {
        let workspaceManager = global.workspace_manager;
        let workspace = workspaceManager.get_active_workspace();
        let ctx = global.create_app_launch_context(0, workspace);
        desktopApp.launch_action(action, ctx);
        this.item.dock.extension.animate({ refresh: true });
      });
    });
  }

  _onActivate() {}

  popup() {
    this.open({animate: true});
    // GNOME 51 handles the release through PopupMenuManager itself.
  }
}

const DockItemOverlay = GObject.registerClass(
  {},
  class DockItemOverlay extends St.Widget {
    _init(renderer, params) {
      super._init({
        name: 'DockItemContainer',
        ...params,
      });

      this.renderer = renderer;
      if (renderer) {
        this.add_child(renderer);
      }
    }
  }
);

export const DockItemDotsOverlay = GObject.registerClass(
  {},
  class DockItemDotsOverlay extends DockItemOverlay {
    update(data) {
      const renderer = this.renderer;
      const {appCount, position, vertical, extension, centerX, centerY, size} = data;
      const canvasScale = size / renderer._canvas.width;
      renderer._canvas.set_scale(canvasScale, canvasScale);
      const offset = size / 8;
      const offsetX = vertical ? (position === DockPosition.RIGHT ? offset : -offset) : 0;
      const offsetY = vertical ? 0 : (position === DockPosition.TOP ? -offset : offset);
      this.set_size(size, size);
      this.set_position(centerX - size / 2 + offsetX, centerY - size / 2 + offsetY);

      let options = extension.running_indicator_style_options;
      let running_indicator_style = options[extension.running_indicator_style];
      let running_indicator_color = extension.running_indicator_color;
      // Preserve explicit colors chosen in Dock preferences.
      if (!extension._customIndicator && extension._lightIndicator)
        running_indicator_color = [64 / 255, 54 / 255, 141 / 255, 1];

      renderer.set_state({
        count: appCount,
        color: running_indicator_color || [1, 1, 1, 1],
        style: running_indicator_style || 'default',
        size: extension.running_indicator_size || 0,
        rotate: vertical
          ? position == DockPosition.RIGHT
            ? -90
            : 90
          : position == DockPosition.TOP
            ? 180
            : 0,
      });
    }
  }
);

export const DockItemBadgeOverlay = GObject.registerClass(
  {},
  class DockItemBadgeOverlay extends DockItemOverlay {
    update(icon, data) {
      let renderer = this.renderer;
      let { noticesCount, position, vertical, extension, scale } = data;

      renderer.width = icon._icon.width;
      renderer.height = icon._icon.height;
      let canvasScale = renderer.width / renderer._canvas.width;
      renderer._canvas.set_scale(canvasScale, canvasScale);

      let options = extension.notification_badge_style_options;
      let notification_badge_style =
        options[extension.notification_badge_style];
      let notification_badge_color = extension.notification_badge_color;

      renderer.translationX = renderer.width / 1.5;
      // renderer.translationY = icon._icon.translationY;

      renderer.set_state({
        count: noticesCount,
        color: notification_badge_color || [1, 1, 1, 1],
        style: notification_badge_style || 'default',
        size: extension.notification_badge_size || 0,
        translate: [0, -0.85],
      });
    }
  }
);

export const DockIcon = GObject.registerClass(
  {},
  class DockIcon extends AppIcon {
    _init(app) {
      // Utility launchers use Gio.DesktopAppInfo, not Shell.App. GNOME 51
      // starts DND with a gesture, so overriding the old button/touch handlers
      // does not prevent a grab followed by getDragActor() calling a missing
      // create_icon_texture(). Opt out before any drag gesture is registered.
      // DashIcon does not forward these options to AppIcon.
      super._init(app, {
        isDraggable: false,
        setSizeManually: true,
        showLabel: false,
        popupMenuSide: St.Side.BOTTOM,
      });
      this._dot.visible = false;
    }

    // Retain DashIcon's behavior as a stationary dock item, not an app-grid
    // folder/drop target. Regular application icons still use native DashIcon.
    scaleAndFade() {}

    undoScaleAndFade() {}

    handleDragOver() {
      return DND.DragMotionResult.CONTINUE;
    }

    acceptDrop() {
      return false;
    }

    _createIcon(size) {
      this._iconActor = new St.Icon({
        ...(this._default_gicon
          ? { gicon: this._default_gicon }
          : { icon_name: this._default_icon_name || 'file' }),
        icon_size: size,
        style_class: this._default_icon_style_class || '',
        track_hover: true,
      });

      let container = this.get_parent();

      // attach event
      let icon = this._iconActor;
      icon.reactive = true;
      icon.track_hover = true;

      icon.connectObject(
        'enter-event',
        () => {
          try {
            container.showLabel();
          } catch (err) {
            console.log(err);
          }
        },
        'leave-event',
        () => {
          try {
            container.hideLabel();
          } catch (err) {
            console.log(err);
          }
        },
        'button-press-event',
        (actor, evt) => {
          if (evt.get_button() != 1) {
            if (container._menu) {
              container._menu.popup();
            }
          } else {
            if (container._onClick) {
              container._onClick();
            }
          }
        },
        this
      );

      return this._iconActor;
    }
  }
);

export const DockItemContainer = GObject.registerClass(
  {},
  class DockItemContainer extends DashItemContainer {
    _init(params) {
      super._init({
        name: 'DockItemContainer',
        style_class: 'dash-item-container',
        ...params,
        scale_x: 1,
        scale_y: 1,
      });

      this.custom_icon = true;

      // hack to get DesktopAppInfo class
      let DesktopAppInfo = Main.overview.d2dl.DesktopAppInfo;
      if (!DesktopAppInfo) {
        try {
          DesktopAppInfo =
            Shell.AppSystem.get_default().get_installed()[0].constructor;
        } catch (err) {
          // should be unreachable
          console.log(err);
        }
        Main.overview.d2dl.DesktopAppInfo = DesktopAppInfo;
      }

      let desktopApp = params.app;
      if (desktopApp) {
        // monkey patch dummy app
        if (!desktopApp.get_icon) {
          desktopApp.can_open_new_window = () => false;
          desktopApp.create_icon_texture = () => null;
          desktopApp.get_windows = () => null;
          desktopApp.get_icon = () => {
            return {
              get_names: () => [],
            };
          };
        }
      } else {
        desktopApp = DesktopAppInfo.new_from_filename(params.appinfo_filename);
      }

      let dashIcon = new DockIcon(desktopApp, {
        name: 'DockItemContainer',
        style_class: 'dash-item-container',
        ...(params || {}),
      });
      this.set_scale(1, 1);
      this.setChild(dashIcon);

      try {
        this.setLabelText(desktopApp.get_name());
        const gicon = desktopApp.get_icon();
        dashIcon._default_gicon = gicon;
        dashIcon._default_icon_name = gicon.get_names?.()[0];
        // AppIcon may have created its St.Icon during construction.
        for (const icon of [
          dashIcon._iconActor,
          dashIcon.icon?.icon,
          dashIcon.icon?._iconBin?.child,
        ]) {
          if (icon instanceof St.Icon)
            icon.gicon = gicon;
        }
      } catch (err) {
        console.log(err);
        console.log(params);
      }

      // menu
      if (params.appinfo_filename) {
        this._menu = new DockItemMenu(this, St.Side.TOP, {
          desktopApp,
        });
        this._menu.item = this;
        this._menuManager = new PopupMenu.PopupMenuManager(this);
        this._menu._menuManager = this._menuManager;
        Main.uiGroup.add_child(this._menu.actor);
        this._menuManager.addMenu(this._menu);
        this._menu.close();
        dashIcon._menu = this._menu;
        this._menu.connect('destroy', menu => {
          if (this._menu === menu) this._menu = null;
          if (dashIcon._menu === menu) dashIcon._menu = null;
        });
        this.connect('destroy', () => this._menu?.destroy());
      }
    }

    activateNewWindow() {
      if (this._menu && this._menu._newWindowItem) {
        this._menu._newWindowItem.emit('activate', null);
      }
    }

    _onClick() {
      this.activateNewWindow();
    }
  }
);

export const DockBackground = GObject.registerClass(
  {},
  class DockBackground extends St.DrawingArea {
    _init(params) {
      super._init({
        name: 'DockBackground',
        ...(params || {}),
      });
      this.connect('repaint', () => {
        const cr = this.get_context();
        try {
          const ext = this._dock?.extension;
          if (!ext?.adaptive_background || ext.panel_mode) return;
          const [width, height] = this.get_surface_size();
          const light = ext._getPreferredColorScheme() === 'light';
          const layers = dockSurfaceLayers(Main.panel, light,
            Boolean(this._infinityPanelBackdrop && !this._infinityPanelBackdrop.destroyed));
          this._surfaceLayers = layers;
          paintDockSurface(cr, width, height, ext.computed_border_radius, layers,
            St.ThemeContext.get_for_stage(global.stage).scale_factor);
          paintDockOutline(cr, width, height, ext.computed_border_radius,
            ext.border_thickness, light,
            St.ThemeContext.get_for_stage(global.stage).scale_factor);
        } finally { cr.$dispose(); }
      });
      this.connect('style-changed', () => this.queue_repaint());
      this._surfaceTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 500, () => {
        const ext = this._dock?.extension;
        if (ext?.adaptive_background && !ext.panel_mode && this.is_mapped()) {
          const key = JSON.stringify(dockSurfaceLayers(Main.panel,
            ext._getPreferredColorScheme() === 'light',
            Boolean(this._infinityPanelBackdrop && !this._infinityPanelBackdrop.destroyed)));
          if (key !== this._surfaceKey) { this._surfaceKey = key; this.queue_repaint(); }
        }
        return GLib.SOURCE_CONTINUE;
      });
      this.connect('destroy', () => {
        if (this._surfaceTimer) GLib.Source.remove(this._surfaceTimer);
        this._surfaceTimer = 0;
        this._shadow?.destroy();
      });
    }

    _syncShadow(ext) {
      // St.DrawingArea paints its own content, so a CSS shadow on it has no
      // silhouette. A non-reactive sibling follows the pill, including zoom.
      if (!ext.adaptive_background || ext.panel_mode || ext._getPreferredColorScheme() !== 'light') {
        this._shadow?.destroy();
        this._shadow = null;
        return;
      }
      if (!this._shadow) {
        this._shadow = new St.Widget({reactive: false});
        this._shadow.connect('destroy', () => { this._shadow = null; });
        this._shadow.add_constraint(new Clutter.BindConstraint({
          source: this, coordinate: Clutter.BindCoordinate.ALL,
        }));
        for (const prop of ['opacity', 'visible'])
          this.bind_property(prop, this._shadow, prop, GObject.BindingFlags.SYNC_CREATE);
        this.get_parent().insert_child_below(this._shadow, this);
      }
      this._shadow.style = `border-radius: ${ext.computed_border_radius}px;
        background-color: rgba(250, 249, 254, 0.80);
        box-shadow: 0 4px 12px rgba(41, 24, 68, 0.30);`;
    }

    syncAppearance(ext) {
      const signature = [ext.adaptive_background, ext.panel_mode, ext.computed_border_radius,
        ext.border_thickness, ext._getPreferredColorScheme()].join(':');
      if (signature !== this._outlineSignature) {
        this._outlineSignature = signature;
        this._syncShadow(ext);
        this.queue_repaint();
      }
    }

    update(params) {
      this._dock = params.dock;
      this.syncAppearance(params.dock.extension);
      let {
        first,
        last,
        iconSize,
        scaleFactor,
        vertical,
        position,
        panel_mode,
        dock,
      } = params;

      this._padding = 0;

      if (!first || !last || first == last) {
        this.opacity = 0;
        return;
      }

      let dp = dock.dash.get_transformed_position();
      if (isNaN(dp[0]) || isNaN(dp[1])) return;

      let padding =
        iconSize * 0.1 * (dock.extension.dock_padding || 0) * scaleFactor;

      if (first && last) {
        let tx = first._icon.translationX;
        let ty = first._icon.translationY;
        let tx2 = last._icon.translationX;
        let ty2 = last._icon.translationY;

        // bottom
        this.x = dp[0];
        this.y = dp[1];
        let width = dock.dash.width;
        let height = dock.dash.height;

        if (dock.isVertical()) {
          this.y += ty;
          height += ty2 - ty;
        } else {
          this.x += tx;
          width += tx2 - tx;
        }

        // padding
        this.x -= padding;
        width += padding * 2;
        this.y -= padding;
        height += padding * 2;

        if (!isNaN(width)) {
          this.width = width;
        }
        if (!isNaN(height)) {
          this.height = height;
        }

        this.x -= dock.x;
        this.y -= dock.y;
        this._padding = padding;

        // adjust padding
        let az = -padding;
        this.x += az / 2;
        this.width -= az * (1 + !vertical);
        this.y += az / 2;
        this.height -= az * (1 + vertical);

        if (panel_mode) {
          if (vertical) {
            this.y = dock.y;
            this.height = dock.height;
          } else {
            this.x = dock.x;
            this.width = dock.width;
          }
        }

        this.opacity = 255;
        dock.dash.opacity = this.opacity;
      }
    }
  }
);
