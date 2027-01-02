/* extension.js
 *
 * This program is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation, either version 2 of the License, or
 * (at your option) any later version.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program.  If not, see <http://www.gnu.org/licenses/>.
 *
 * SPDX-License-Identifier: GPL-2.0-or-later
 *
 */

('use strict');

import * as LoginManager from 'resource:///org/gnome/shell/misc/loginManager.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as Fav from 'resource:///org/gnome/shell/ui/appFavorites.js';

import St from 'gi://St';
import Shell from 'gi://Shell';
import Mtk from 'gi://Mtk';
import { windowTarget } from './window-target.mjs';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Clutter from 'gi://Clutter';
import { loadFile } from './utils.js';

import { Timer } from './timer.js';
import { Style } from './style.js';
import { Dock } from './dock.js';
import { hasTaskTitle, isPlaceholderSize } from './dock-apps.mjs';
import { Services } from './services.js';
import { Integrations } from './integrations.js';
import { runTests } from './diagnostics.js';

import {
  Extension,
  gettext as _,
} from 'resource:///org/gnome/shell/extensions/extension.js';

import { schemaId, SettingsKeys } from './preferences/keys.js';

const SERVICES_UPDATE_INTERVAL = 2500;

const ANIM_ICON_QUALITY = 2.0;
const ANIM_INTERVAL = 15;
const ANIM_INTERVAL_PAD = 15;

export default class Dash2DockLiteExt extends Extension {
  createDock(monitorIndex = Main.layoutManager.primaryIndex, config = null) {
    let d = new Dock({ extension: this });
    d.extension = this;
    d._monitorIndex = monitorIndex;
    d._config = config;
    d.opacity = 0; // animate
    this.docks.push(d);
    try {
      d.dock();
    } catch (error) {
      this.destroyDocks();
      throw error;
    }
    this.dock = d;
    this.listeners = [this.services, ...this.docks];
    this._monitorIndex = 0;
    return d;
  }

  _dockTargets() {
    const {monitors, primaryIndex} = Main.layoutManager;
    if (Array.isArray(this._config.docks)) {
      const targets = [];
      for (const config of this._config.docks) {
        const monitor = monitors.find(m =>
          m.x == config.monitor?.x && m.y == config.monitor?.y);
        if (monitor) targets.push({index: monitor.index, config});
      }
      if (targets.length) return targets;
      return [{index: primaryIndex, config: null}];
    }
    if (this.multi_monitor_preference == 1)
      return monitors.map(m => ({index: m.index, config: null}));
    return [{index: this._queryDisplay(primaryIndex), config: null}];
  }

  createTheDocks() {
    const targets = this._dockTargets();
    // Mutter replaces monitor objects even when the connectors stay the same.
    // Keep live actors (and their struts) on stage across these changes.
    if (targets.length === this.docks.length && this.docks.every((dock, i) =>
      dock.get_stage() && dock._monitorIndex === targets[i].index &&
      dock._config === targets[i].config)) {
      this.animate({refresh: true});
      for (const dock of this.docks) {
        // Chrome may still be hidden for the previous monitor. Sliding
        // autohide is independent of actor visibility.
        if (!dock.visible && dock._monitor && !dock._monitor.inFullscreen &&
            !dock.autohider._installerOpen() && !dock.autohider._launcherOpen())
          dock.visible = true;
      }
      return;
    }

    this.destroyDocks();
    for (const {index, config} of targets)
      this.createDock(index, config);
  }

  destroyDocks() {
    const retired = this.docks;
    this.listeners = this.services ? [this.services] : [];
    this.docks = [];
    this.dock = null;
    for (const dock of retired) {
      dock.undock();
      dock.autohider.destroy();
      dock.cancelAnimations();
      dock.destroyDash();
      dock.destroy();
    }
  }

  recreateAllDocks(delay = 750) {
    // console.log('recreate all docks');

    // recreate only the dash
    this.docks.forEach((d) => {
      d.recreateDash();
      d._beginAnimation();
      d._debounceEndAnimation();
    });
  }

  _showMainOverviewDash(show) {
    const dash = Main.overview.dash;
    if (!dash) return;
    dash.opacity = show ? 255 : 0;
    // Main.overview.dash._background.opacity = show ? 255 : 0;
    if (dash._background)
      dash._background.style = show ? '' : 'background: transparent !important;';

    const box = dash.__box || dash._box;
    box?.get_children().forEach((c) => {
      c.opacity = show ? 255 : 0;
      c.visible = show;
      if (c.child) {
        c.child.reactive = show;
        c.child.track_hover = show;
      }
    });

    if (dash._showAppsIcon) {
      dash._showAppsIcon.opacity = show ? 255 : 0;
      if (dash._showAppsIcon.child) {
        dash._showAppsIcon.child.reactive = show;
        dash._showAppsIcon.child.track_hover = show;
      }
    }
  }

  enable() {
    Main.overview.d2dl = this;

    // Use UUID to avoid conflicting with other instances of this extensions (multi user setup)
    if (!this.uuid) {
      this.uuid = GLib.get_user_name();
    }

    // three available timers
    // for persistent runs
    this._timer = new Timer('loop timer');
    this._timer.initialize(3500);

    // for animation runs
    // resolution (15) will be modified by animation-fps
    this._hiTimer = new Timer('hi-res timer');
    this._hiTimer.initialize(15);

    // for deferred or debounced runs
    this._loTimer = new Timer('lo-res timer');
    this._loTimer.initialize(750);

    this.listeners = [];
    this.scale = 1.0;
    this.icon_size = 0;
    this.icon_quality = ANIM_ICON_QUALITY;

    this._style = new Style();

    this._enableSettings();
    this._loadConfig();

    // no longer needed
    // this._disable_borders = this.border_radius > 0;

    // animations are always on - but may be muted
    if (!this._settingsKeys.getValue('animate-icons')) {
      this._settingsKeys.setValue('animate-icons', true);
    }

    Main.overview.dash.__box = Main.overview.dash._box;
    this.docks = [];

    this.icon_theme = St.IconTheme.new();

    // integrations
    this.integrations = new Integrations();
    this.integrations.extension = this;
    this.integrations.enable();

    // service
    this.services = new Services();
    this.services.extension = this;
    this.services.setupFolderIcons();

    // todo follow animator and autohider protocol
    try {
      this.services.enable();
      this._onCheckServices();
    } catch (error) {
      console.error('Infinity OS dock services failed; continuing with the dock', error);
    }

    this._updateAnimationFPS();
    this._updateShrink();
    this._updateIconResolution();
    this._updateStyle();
    this._updateBlurredBackground();

    this._addEvents();
    this._queryDisplay();
    this._queueDockSync();
    console.log('dash2dock-lite enabled');
  }

  disable() {
    if (this._entranceStartupId) {
      Main.layoutManager.disconnect(this._entranceStartupId);
      this._entranceStartupId = 0;
    }
    if (this._entranceSourceId) {
      GLib.source_remove(this._entranceSourceId);
      this._entranceSourceId = 0;
    }
    this.docks.forEach(dock => { dock.translation_y = 0; });
    this._timer?.shutdown();
    this._hiTimer?.shutdown();
    this._loTimer?.shutdown();
    this._iconThemeRefresh = null;
    this._diagnosticTimer?.shutdown();
    // null later

    this._removeEvents();
    this._disableSettings();

    this._updateShrink(true);
    this._unloadConfig();

    this._showMainOverviewDash(true);

    this.destroyDocks();
    this.docks = [];

    this.integrations.disable();
    this.integrations = null;

    this.services.disable();
    this.services = null;

    this._timer = null;
    this._hiTimer = null;
    this._loTimer = null;
    this._diagnosticTimer = null;

    this._style.unloadAll();
    this._style = null;

    delete this.icon_theme;
    this.icon_theme = null;

    Main.overview.d2dl = null;
    console.log('dash2dock-lite disabled');
  }

  animate(settings = {}) {
    this.docks.forEach((dock) => {
      if (settings && settings.preview) {
        dock.preview();
      }
      if (settings.refresh) {
        dock._icons = null;
        dock.layout();
      }
      dock._beginAnimation();
    });
  }

  // This is needed. Each dock has a autohider class.
  // This informs everyone to re-check overlaps
  // TODO use signals
  checkHide() {
    this.docks.forEach((dock) => {
      if (dock.autohider) {
        dock.autohider._debounceCheckHide();
      }
    });
  }

  startUp() {
    try {
      this.createTheDocks();
    } catch (error) {
      console.error('Failed to create Infinity OS dock', error);
    }
    this._showMainOverviewDash(this.docks.length === 0);
    if (!this.docks.length) return;
    this.checkHide();
    if (!global.infinityosDockEntrancePlayed && Main.sessionMode.currentMode === 'user') {
      global.infinityosDockEntrancePlayed = true;
      const animations = new Gio.Settings({ schema_id: 'org.gnome.desktop.interface' })
        .get_boolean('enable-animations');
      if (animations) {
        const entranceDocks = [...this.docks];
        entranceDocks.forEach(dock => { dock.translation_y = 110; });
        const revealDock = () => {
          this._entranceSourceId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 690, () => {
            this._entranceSourceId = 0;
            entranceDocks.forEach(dock => {
              if (this.docks.includes(dock) && dock.get_stage())
                dock.ease({ translation_y: 0, duration: 480,
                  mode: Clutter.AnimationMode.EASE_OUT_CUBIC });
            });
            return GLib.SOURCE_REMOVE;
          });
        };
        if (Main.layoutManager._startingUp) {
          this._entranceStartupId = Main.layoutManager.connect('startup-complete', () => {
            Main.layoutManager.disconnect(this._entranceStartupId);
            this._entranceStartupId = 0;
            revealDock();
          });
        } else {
          revealDock();
        }
      }
    }
    this._loTimer.runOnce(() => {
      this._updateWidgetStyle();
      this.animate({ refresh: true });
      this.docks.forEach((dock) => {
        dock._beginAnimation();
        dock._debounceEndAnimation();
      });
    }, 10);
  }

  _autohiders() {
    return this.docks.map((d) => {
      return d.autohider;
    });
  }

  // to be called by docks
  _queryDisplay(currentMonitorIndex) {
    if (
      Main.layoutManager.monitors.length > 0 &&
      this.multi_monitor_preference > 0
    ) {
      // if multi-monitor ... let _updateLayout take care of updating the docks
      return currentMonitorIndex;
    }

    let idx = this.preferred_monitor || 0;
    if (idx == 0) {
      idx = Main.layoutManager.primaryIndex;
    } else if (idx == Main.layoutManager.primaryIndex) {
      idx = 0;
    }

    if (!Main.layoutManager.monitors[idx]) {
      idx = Main.layoutManager.primaryIndex;
    }

    return idx;
  }

  async _loadConfig() {
    this._config = {};
    let fn_config = Gio.File.new_for_path('.config/d2da/config.json');
    if (fn_config.query_exists(null)) {
      try {
        const contents = await loadFile(fn_config);
        this._config = JSON.parse(contents);
      } catch (err) {
        console.log(err);
      }

      // precompute
      {
        let icon_size = this._config['icon-size'] ?? 0;
        if (typeof icon_size == 'string') {
          icon_size = parseInt(icon_size);
        }
        this._config.icon_size = icon_size > 0 ? icon_size : null;
      }

      {
        let speed_up = this._config['speed-up'] ?? 1;
        if (typeof speed_up == 'string') {
          speed_up = parseFloat(speed_up);
        }
        if (speed_up > 4) {
          speed_up = 4;
        }
        if (speed_up < 0.5) {
          speed_up = 0.5;
        }
        this._config.speed_up = speed_up;
      }
    }

    let fn_icons = Gio.File.new_for_path('.config/d2da/icons.json');
    if (fn_icons.query_exists(null)) {
      try {
        const contents = await loadFile(fn_icons);
        let json = JSON.parse(contents);
        if (json['icons']) {
          this.icon_map = json['icons'];
          this.icon_map_cache = {};
          Object.keys(this.icon_map).forEach((k) => {
            let path = this.icon_map[k];
            if (path.toLowerCase().endsWith('.svg')) {
              let file = Gio.File.new_for_path(`.config/d2da/${path}`);
              if (file.query_exists(null)) {
                console.log(`loading icon ${file.get_path()}`);
                this.icon_map_cache[k] = new Gio.FileIcon({ file: file });
              }
            }
          });
        }
        if (json['apps']) {
          this.app_map = json['apps'];
          this.app_map_cache = {};
          Object.keys(this.app_map).forEach((k) => {
            let path = this.app_map[k];
            if (path.toLowerCase().endsWith('.svg')) {
              let file = Gio.File.new_for_path(`.config/d2da/${path}`);
              if (file.query_exists(null)) {
                console.log(`loading icon ${file.get_path()}`);
                this.app_map_cache[k] = new Gio.FileIcon({ file: file });
              }
            }
          });
        }
      } catch (err) {
        console.log(err);
      }
    }

    let fn_style = Gio.File.new_for_path('.config/d2da/style.css');
    if (fn_style.query_exists(null)) {
      let ctx = St.ThemeContext.get_for_stage(global.stage);
      let theme = ctx.get_theme();
      theme.load_stylesheet(fn_style);
    }
  }

  _unloadConfig() {
    this.icon_map = {};
    this.icon_map_cache = {};
    this.app_map_cache = {};

    let fn_style = Gio.File.new_for_path('.config/d2da/style.css');
    if (fn_style.query_exists(null)) {
      let ctx = St.ThemeContext.get_for_stage(global.stage);
      let theme = ctx.get_theme();
      theme.unload_stylesheet(fn_style);
    }
  }

  _enableSettings() {
    try {
      this._interfaceSettings = new Gio.Settings({
        schema_id: 'org.gnome.desktop.interface',
      });
      this._interfaceSettings.connectObject(
        'changed::color-scheme',
        () => {
          this._updateStyle();
        },
        this
      );
    } catch (err) {
      console.log(err);
      this._interfaceSettings = null;
    }

    this._settings = this.getSettings(schemaId);
    this._customIndicator = !!this._settings.get_user_value('running-indicator-color');
    this._settingsKeys = SettingsKeys();

    this._settingsKeys.connectSettings(this._settings, (name, value) => {
      let n = name.replace(/-/g, '_');
      this[n] = value;
      if (name === 'running-indicator-color')
        this._customIndicator = !!this._settings.get_user_value(name);

      // console.log(`${n} ${value}`);

      switch (name) {
        case 'msg-to-ext': {
          if (value.length) {
            try {
              eval(value);
            } catch (err) {
              console.log(err);
            }
            this._settings.set_string('msg-to-ext', '');
          }
          break;
        }
        case 'lamp-app-animation': {
          this.integrations.hookCompiz();
          break;
        }
        case 'animation-fps': {
          this._updateAnimationFPS();
          break;
        }
        case 'debug-visual':
          this.animate();
          break;
        case 'mounted-icon': {
          this.services.checkMounts();
          this.services._commitMounts();
          this.animate({ refresh: true });
          break;
        }
        case 'peek-hidden-icons': {
          this.animate();
          break;
        }
        case 'animation-magnify':
        case 'animation-spread':
        case 'animation-rise':
        case 'animation-rise-curve':
        case 'animation-bounce-height': {
          if (this.animate_icons) {
            this.animate({ preview: true });
          }
          break;
        }
        case 'notification-badge-size':
        case 'notification-badge-color':
        case 'notification-badge-style':
        case 'running-indicator-size':
        case 'running-indicator-color':
        case 'running-indicator-style': {
          this.animate();
          break;
        }
        case 'clock-style':
        case 'calendar-style':
          this._updateWidgetStyle();
          break;
        case 'max-recent-items':
          this.services._debounceCheckDownloads();
          this.services._debounceCheckRecents();
          break;
        case 'apps-icon':
        case 'apps-icon-front':
        case 'calendar-icon':
        case 'clock-icon':
        case 'favorites-only': {
          this.animate({ refresh: true });
          break;
        }
        case 'downloads-path':
          this.services.setupDownloads();
          break;
        // problematic settings needing animator restart
        case 'dock-location':
          this.recreateAllDocks();
          this.animate({ preview: true });
          break;
        case 'icon-resolution': {
          this._updateIconResolution();
          this._updateStyle();
          this._updateLayout();
          this._updateIconSpacing();
          this.animate();
          break;
        }
        case 'icon-effect': {
          this.docks.forEach((dock) => {
            dock._updateIconEffect();
          });
          break;
        }
        case 'icon-effect-color': {
          this.docks.forEach((dock) => {
            dock._updateIconEffectColor(this.icon_effect_color);
          });
          this.animate();
          break;
        }
        case 'icon-spacing': {
          this._updateIconSpacing();
          break;
        }
        case 'multi-monitor-preference':
          this._queueDockSync();
          break;
        case 'icon-size':
        case 'preferred-monitor': {
          this._updateLayout();
          this.animate({ refresh: true });
          break;
        }
        case 'autohide-dodge':
        case 'autohide-dash': {
          this._updateAutohide();
          break;
        }
        case 'dock-padding':
        case 'edge-distance': {
          this.animate();
          break;
        }
        case 'shrink-icons':
        case 'icon-size': {
          this._updateShrink();
          this.animate();
          break;
        }
        case 'border-radius':
          this._debouncedUpdateStyle();
          this.animate();
          break;
        case 'separator-thickness':
          this._updateStyle();
          this.recreateAllDocks();
          this.animate({ preview: true });
          break;
        case 'icon-border-color':
        case 'icon-border-thickness':
        case 'icon-border-radius':
        case 'icon-background-color':
        case 'separator-color':
        case 'border-color':
        case 'border-thickness':
        case 'customize-topbar':
        case 'icon-shadow':
        case 'topbar-border-color':
        case 'topbar-border-thickness':
        case 'topbar-background-color':
        case 'topbar-foreground-color':
        case 'customize-label':
        case 'label-border-radius':
        case 'label-border-color':
        case 'label-border-thickness':
        case 'label-background-color':
        case 'label-foreground-color':
        case 'panel-mode': {
          this._updateStyle();
          this._updateLayout();
          this.animate();
          break;
        }
        // case 'topbar-background-color':
        // case 'topbar-blur-background':
        case 'background-color':
        case 'adaptive-background':
        case 'blur-resolution':
        case 'blur-background':
          this.integrations.hookBms();
          this._updateBlurredBackground();
          this._updateStyle();
          this._updateLayout();
          this.animate();
          break;
        case 'pressure-sense': {
          break;
        }
        case 'downloads-icon':
        case 'documents-icon':
        case 'trash-icon': {
          this._updateLayout();
          this.animate({ refresh: true });
          break;
        }
      }
    });

    Object.keys(this._settingsKeys._keys).forEach((k) => {
      let key = this._settingsKeys.getKey(k);
      let name = k.replace(/-/g, '_');
      this[name] = key.value;
      // console.log(`${name} = ${key.value}`);
      if (key.options) {
        this[`${name}_options`] = key.options;
      }
    });
  }

  _disableSettings() {
    this._settingsKeys.disconnectSettings();
    this._settingsKeys = null;
    this._settings = null;

    if (this._interfaceSettings) {
      this._interfaceSettings.disconnectObject(this);
      this._interfaceSettings = null;
    }
  }

  _queueDockWindowRefresh() {
    if (this._dockWindowRefresh) return;
    this._dockWindowRefresh = GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
      this._dockWindowRefresh = 0;
      this._onAppsChanged();
      this.checkHide();
      return GLib.SOURCE_REMOVE;
    });
  }

  _updateWindowTarget(window) {
    // Mutter queues both effects before notifying us, then Shell reads the
    // rectangle when it starts the effect. No per-frame window updates needed.
    const app = Shell.WindowTracker.get_default().get_window_app(window);
    const target = windowTarget(this.docks, window, app);
    if (!target) {
      this._clearWindowTarget(window);
      return;
    }
    const previous = this._windowTargets.get(window);
    const [valid, current] = window.get_icon_geometry();
    // Restore an existing taskbar target only while we still own the geometry.
    let original = valid ? current : null;
    if (previous && valid && current.equal(previous.rect))
      original = previous.original;
    const rect = new Mtk.Rectangle(target);
    window.set_icon_geometry(rect);
    this._windowTargets.set(window, {rect, original});
  }

  _clearWindowTarget(window) {
    const target = this._windowTargets.get(window);
    if (!target) return;
    const [valid, current] = window.get_icon_geometry();
    if (valid && current.equal(target.rect))
      window.set_icon_geometry(target.original);
    this._windowTargets.delete(window);
  }

  _watchDockWindow(window) {
    if (this._dockWindows.has(window)) return;
    this._dockWindows.add(window);
    const changed = () => this._queueDockWindowRefresh();
    let taskTitle = hasTaskTitle(window.get_title());
    const titleChanged = () => {
      const current = hasTaskTitle(window.get_title());
      if (current === taskTitle) return;
      taskTitle = current;
      changed();
    };
    let placeholder = isPlaceholderSize(window);
    const sizeChanged = () => {
      const current = isPlaceholderSize(window);
      if (current === placeholder) return;
      placeholder = current;
      changed();
    };
    window.connectObject(
      'notify::minimized', () => {
        // A background window can minimize without changing focus or stacking.
        this.checkHide();
        this._updateWindowTarget(window);
      },
      'size-changed', sizeChanged,
      'notify::window-type', changed,
      'notify::skip-taskbar', changed,
      'notify::title', titleChanged,
      'notify::gtk-application-id', changed,
      'notify::wm-class', changed,
      'notify::wm-class-instance', changed,
      'notify::transient-for', changed,
      'unmanaged', () => {
        this._dockWindows.delete(window);
        this._unmanagedWindows.add(window);
        window.disconnectObject(this);
        changed();
      },
      this
    );
  }

  _addEvents() {
    this._appSystem = Shell.AppSystem.get_default();

    Shell.WindowTracker.get_default().connectObject(
      'tracked-windows-changed', () => this._onAppsChanged(), this);
    this._appSystem.connectObject(
      'installed-changed',
      () => {
        this._queueDockWindowRefresh();
      },
      'app-state-changed',
      () => {
        this._onAppsChanged();
      },
      this
    );

    this._appFavorites = Fav.getAppFavorites();
    this._appFavorites.connectObject(
      'changed',
      () => {
        this._queueDockWindowRefresh();
      },
      this
    );

    this._loginManager = LoginManager.getLoginManager();
    this._loginManager.connectObject('prepare-for-sleep', (_manager, sleeping) => {
      if (sleeping) this._cancelDockSync();
      else this._queueDockSync();
    }, this);

    Main.sessionMode.connectObject(
      'updated',
      this._onSessionUpdated.bind(this),
      this
    );

    Main.extensionManager.connectObject(
      'extensions-loaded',
      (manager) => {
        this.integrations.hookCompiz(true);
        this.integrations.hookBms(true);
      },
      'extension-state-changed',
      (manager, extension) => {
        switch (extension.uuid) {
          case 'compiz-alike-magic-lamp-effect@hermes83.github.com':
            this.integrations.hookCompiz(extension.state == 1);
            break;
          case 'blur-my-shell@aunetx':
            this.integrations.hookBms(extension.state == 1);
            if (extension.state == 1) {
              this.animate();
            }
            break;
        }
      },
      this
    );

    Main.layoutManager.connectObject(
      'startup-complete',
      () => {
        if (this.docks.length > 0)
          this._showMainOverviewDash(false);
        // fix for topbar not blurring
        this._updateBlurredBackground();
      },
      // this.startUp.bind(this),
      'monitors-changed',
      () => {
        this._queueDockSync();
      },
      this
    );

    Main.messageTray.connectObject(
      'queue-changed',
      (count) => {
        this.services.checkNotifications();
        this.animate();
      },
      this
    );

    this._dockWindows = new Set();
    this._unmanagedWindows = new WeakSet();
    this._windowTargets = new WeakMap();
    global.display.connectObject(
      'window-created', (_display, window) => this._watchDockWindow(window),
      'notify::focus-window',
      this._onFocusWindow.bind(this),
      'in-fullscreen-changed',
      this._onFullScreen.bind(this),
      'restacked',
      this._onRestacked.bind(this),
      this
    );

    for (const actor of global.get_window_actors())
      this._watchDockWindow(actor.meta_window);

    // global.stage.connectObject(
    //   'key-press-event',
    //   this._onKeyPressed.bind(this),
    //   this
    // );

    Main.overview.connectObject(
      'showing',
      this._onOverviewShowing.bind(this),
      'hidden',
      this._onOverviewHidden.bind(this),
      this
    );

    St.TextureCache.get_default().connectObject(
      'icon-theme-changed',
      this._onIconThemeChanged.bind(this),
      this
    );

    St.ThemeContext.get_for_stage(global.stage).connectObject(
      'notify::scale-factor',
      this.recreateAllDocks.bind(this),
      this
    );

    // move to services.js
    this._timer.runLoop(
      () => {
        this._onCheckServices();
      },
      SERVICES_UPDATE_INTERVAL,
      'services'
    );
  }

  _removeEvents() {
    this._cancelDockSync();
    this._loginManager.disconnectObject(this);
    this._loginManager = null;
    Shell.WindowTracker.get_default().disconnectObject(this);
    this._appSystem.disconnectObject(this);
    this._appSystem = null;
    this._appFavorites.disconnectObject(this);
    this._appFavorites = null;
    Main.extensionManager.disconnectObject(this);
    Main.messageTray.disconnectObject(this);
    Main.overview.disconnectObject(this);
    Main.layoutManager.disconnectObject(this);
    Main.sessionMode.disconnectObject(this);
    global.display.disconnectObject(this);
    for (const window of this._dockWindows) {
      this._clearWindowTarget(window);
      window.disconnectObject(this);
    }
    this._dockWindows.clear();
    if (this._dockWindowRefresh) {
      GLib.Source.remove(this._dockWindowRefresh);
      this._dockWindowRefresh = 0;
    }
    global.stage.disconnectObject(this);
    St.TextureCache.get_default().disconnectObject(this);
    St.ThemeContext.get_for_stage(global.stage).disconnectObject(this);
  }

  _onKeyPressed(evt) {
    this.docks.forEach((d) => {
      if (d._list && d._list.visible) {
        d._list.slideOut();
      }
    });
    return Clutter.EVENT_PROPAGATE;
  }

  _onIconThemeChanged() {
    // RPM transactions invalidate the icon cache repeatedly. Rebuild once after
    // the burst, without restarting services or hiding a working dock.
    if (this._iconThemeRefresh) {
      this._loTimer.runDebounced(this._iconThemeRefresh);
      return;
    }
    this._iconThemeRefresh = this._loTimer.runDebounced(() => {
      this._iconThemeRefresh = null;
      this.icon_theme = St.IconTheme.new();
      // St.Icon already observes the texture cache. Its existing paint
      // must survive while Shell replaces source actors asynchronously.
      for (const dock of this.docks)
        dock.animator._iconSnapshots = null;
      this.animate({refresh: true});
      this.checkHide();
    }, 750, 'icon-theme-refresh');
  }

  _onFocusWindow() {
    let listeners = [...this.listeners];
    listeners.forEach((l) => {
      if (l._onFocusWindow) l._onFocusWindow();
    });
  }

  _onFullScreen(display) {
    let listeners = [...this.listeners];
    listeners.forEach((l) => {
      if (l._onFullScreen) l._onFullScreen();
    });
    // console.log(`_onFullScreen ${f}`);
  }

  _onRestacked() {
    let listeners = [...this.listeners];
    listeners.forEach((l) => {
      if (l._onRestacked) l._onRestacked();
    });
  }

  _onAppsChanged() {
    let listeners = [...this.listeners];
    listeners.forEach((l) => {
      if (l._onAppsChanged) l._onAppsChanged();
    });
  }

  _onOverviewShowing() {
    if (this.docks.length > 0)
      this._showMainOverviewDash(false);
    //this._loTimer.runOnce(() => { Main.overview.dash.set_height(1); }, 50);
    this._inOverview = true;
    this._autohiders().forEach((autohider) => {
      autohider._debounceCheckHide();
    });
    this.animate();
    this.docks.forEach((dock) => {
      dock._updateTransparenies();
    });
  }

  _onOverviewHidden() {
    //Main.overview.dash.set_height(1);
    this._inOverview = false;
    this._autohiders().forEach((autohider) => {
      autohider._debounceCheckHide();
    });
    this.docks.forEach((dock) => {
      dock._updateTransparenies();
    });
  }

  _onSessionUpdated() {
    this._queueDockSync();
  }

  _onCheckServices() {
    if (!this.services) return; // todo why does this happen?
    // Reuse the slow services tick. No continuous animation or new polling
    // loop when the dock is idle. Skip startup, lock and monitor teardown.
    if (Main.sessionMode.currentMode === 'user' && !Main.layoutManager._startingUp &&
        !this._loginManager?.preparingForSleep && Main.layoutManager.monitors.length) {
      for (const dock of this.docks) {
        try {
          dock.checkPresentation();
        } catch (error) {
          console.error('InfinityOS dock presentation check failed', error);
        }
      }
    }
    // todo convert services time in seconds
    this.services.update(SERVICES_UPDATE_INTERVAL);
  }

  _updateWidgetStyle() {
    this._widgetStyle = {
      dark_color: this.drawing_dark_color,
      light_color: this.drawing_light_color,
      accent_color: this.drawing_accent_color,
      dark_foreground: this.drawing_dark_foreground,
      light_foreground: this.drawing_light_foreground,
      secondary_color: this.drawing_secondary_color,
      clock_style: this.clock_style,
    };
    this.docks.forEach((dock) => {
      let widgets = [dock._clock, dock._calendar];
      widgets.forEach((w) => {
        if (w) {
          w.settings = this._widgetStyle;
          w.redraw();
        }
      });
    });
    this.animate();
  }

  _updateBlurredBackground() {}

  _getPreferredColorScheme() {
    let scheme = 'light';

    if (this._interfaceSettings) {
      try {
        scheme = this._interfaceSettings.get_string('color-scheme') || 'light';
      } catch (err) {
        console.log(err);
      }
    } else if (Main.panel?.has_style_pseudo_class?.('dark')) {
      return 'dark';
    }

    if (scheme === 'prefer-dark') {
      return 'dark';
    }

    return 'light';
  }

  _updateAnimationFPS() {
    this.docks.forEach((dock) => {
      dock.cancelAnimations();
    });
    this.animationInterval =
      ANIM_INTERVAL + (this.animation_fps || 0) * ANIM_INTERVAL_PAD;
    this._hiTimer.shutdown();
    this._hiTimer.initialize(this.animationInterval);
  }

  _updateShrink(disable) {
    if (this.shrink_icons && !disable) {
      this.scale = 0.8; // * rescale_modifier;
    } else {
      this.scale = 1.0; // * rescale_modifier;
    }
    if (this.animate_icons) {
      // this._animators().forEach((animator) => {
      //   animator.relayout();
      // });
    }
  }

  _cancelDockSync() {
    if (this._dockSyncId) {
      GLib.Source.remove(this._dockSyncId);
      this._dockSyncId = 0;
    }
  }

  _queueDockSync(retries = 4) {
    this._cancelDockSync();
    if (Main.sessionMode.currentMode !== 'user' || this._loginManager?.preparingForSleep)
      return;

    // Coalesce hotplug, wake and unlock. A temporary lack of outputs must
    // never tear down a working dock or start a dock on monitor -1.
    this._dockSyncId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 250, () => {
      this._dockSyncId = 0;
      if (Main.sessionMode.currentMode !== 'user' || this._loginManager?.preparingForSleep)
        return GLib.SOURCE_REMOVE;
      const {monitors, primaryIndex} = Main.layoutManager;
      const ready = monitors[primaryIndex] && monitors.every(m => m.width > 0 && m.height > 0);
      if (ready) this.startUp();
      if (retries && (!ready || !this.docks.length))
        this._queueDockSync(retries - 1);
      return GLib.SOURCE_REMOVE;
    });
  }

  _updateIconResolution(disable) {
    this.icon_quality = 1 + [2, 0, 1, 2, 3][this.icon_resolution || 0];
  }

  _debouncedUpdateStyle(disable) {
    if (disable) return;
    if (!this._debounceStyleSeq) {
      this._debounceStyleSeq = this._hiTimer.runDebounced(
        () => {
          this._updateStyle();
        },
        500,
        'debounceStyle'
      );
    } else {
      this._hiTimer.runDebounced(this._debounceStyleSeq);
    }
  }

  _updateStyle(disable) {
    this._lightIndicator = this._getPreferredColorScheme() === 'light';
    let styles = [];

    let rads = [0, 8, 16, 20, 24, 28, 32, 36, 40, 42];

    // icons-shadow
    if (this.icon_shadow) {
      const shadow = this.adaptive_background && !this.panel_mode && this._lightIndicator
        ? 'rgba(43, 29, 69, 0.18) 0 2px 3px'
        : 'rgba(0, 0, 0, 0.32) 0 2px 6px';
      styles.push(`#d2daIcon, #DockItemList StIcon {icon-shadow: ${shadow};}`);
      // styles.push(
      //   '#dash StIcon:hover, #DockItemList StIcon:hover {icon-shadow: rgba(0, 0, 0, 0.24) 0 2px 8px;}'
      // );
    }

    // dash
    {
      let r = rads[Math.floor(this.border_radius)];
      let ss = [];
      if (this.panel_mode) {
        r = 0;
      }
      ss.push(`border-radius: ${r}px;`);
      this.computed_border_radius = r;
      // The translucent surface lets Blur My Shell carry the wallpaper's hue.
      // Keep the tint neutral so gray and warm wallpapers do not turn purple.
      let surface = this.background_color;
      if (this.adaptive_background) {
        surface = this.panel_mode
          ? (this._getPreferredColorScheme() === 'dark' ? [0.07, 0.07, 0.09, 0.26] : [1, 1, 1, 0.32])
          : [0, 0, 0, 0]; // The Cairo pill copies the updater's panel tint layers.
      }
      let rgba = this._style.rgba(surface);
      ss.push(`background: rgba(${rgba});`);
      this._updateBorderStyle();
      ss.push(this._backgroundStyle);
      styles.push(`#d2daBackground { ${ss.join(' ')}}`);
    }

    // icon backgrounds
    {
      let ss = [];
      ss.push(`margin: 2px;`);

      let r = rads[Math.floor(this.icon_border_radius)];
      ss.push(`border-radius: ${r}px;`);

      {
        let rgba = this._style.rgba(this.icon_background_color);
        ss.push(`background: rgba(${rgba});`);
      }

      // {
      //   let rgba = this._style.rgba(this.icon_border_color);
      //   let t = this.icon_border_thickness;
      //   ss.push(`border: ${t}px rgba(${rgba});`);
      // }

      // styles.push(`.icon-focused { ${ss.join(' ')}}`);
    }

    // dash label
    if (this.customize_label) {
      let rads = [0, 2, 6, 10, 12, 16, 20];
      let r = rads[Math.floor(this.label_border_radius)];
      let ss = [];
      ss.push(`border-radius: ${r}px;`);

      {
        let rgba = this._style.rgba(this.label_background_color);
        ss.push(`background: rgba(${rgba});`);
      }

      {
        let rgba = this._style.rgba(this.label_border_color);
        let t = this.label_border_thickness;
        ss.push(`border: ${t}px rgba(${rgba});`);
      }

      {
        let rgba = this._style.rgba(this.label_foreground_color);
        ss.push(`color: rgba(${rgba});`);
      }

      // ss.push(`padding: 8px;`);
      styles.push(`.dash-label { ${ss.join(' ')}}`);
    }

    // topbar
    if (this.customize_topbar) {
      let ss = [];
      // border
      if (this.topbar_border_thickness) {
        let rgba = this._style.rgba(this.topbar_border_color);
        ss.push(
          `border: ${this.topbar_border_thickness}px solid rgba(${rgba}); border-top: 0px; border-left: 0px; border-right: 0px;`
        );
      }

      // background
      // ss.push('background: transparent;');
      {
        let rgba = this._style.rgba(this.topbar_background_color);
        ss.push(`background: rgba(${rgba});`);
      }
      styles.push(`#panelBox #panel {${ss.join(' ')}}`);
      ss = [];

      // foreground
      if (this.topbar_foreground_color && this.topbar_foreground_color[3] > 0) {
        let rgba = this._style.rgba(this.topbar_foreground_color);
        styles.push(
          `.panel-status-indicator-icon, #panelBox #panel * { color: rgba(${rgba}) }`
        );
      } else {
        let rgba = this._style.rgba([0, 0, 0, 1]);
        let bg = this.topbar_background_color;
        if (0.3 * bg[0] + 0.59 * bg[1] + 0.11 * bg[2] < 0.5) {
          rgba = this._style.rgba([1, 1, 1, 1]);
        }
        styles.push(
          `.panel-status-indicator-icon, #panelBox #panel * { color: rgba(${rgba}) }`
        );
      }
    }

    if (this.separator_thickness) {
      let separatorColor = this.adaptive_background && this._lightIndicator
        ? (this.panel_mode ? [0.12, 0.10, 0.16, 0.6] : [0.26, 0.19, 0.36, 0.3])
        : this.separator_color;
      let rgba = this._style.rgba(separatorColor);
      styles.push(`#dashtodockContainer .infinity-dock-divider { background-color: rgba(${rgba}); }`);
    }

    this._style.build('custom-d2dl', styles);
    // A stationary dock may receive no animation frames during a theme change.
    for (const dock of this.docks)
      dock._background.syncAppearance(this);
  }

  _updateBorderStyle() {
    this._backgroundStyle = '';

    // apply border as inline style... otherwise buggy and won't show at startup
    // also add deferred bordering... otherwise rounder borders show with artifacts
    // no longer necessary<<<?

    let border_style = '';
    if (this.border_thickness /* && !this._disable_borders */) {
      let borderColor = this.adaptive_background
        ? (this._getPreferredColorScheme() === 'dark'
          ? [0.87, 0.80, 1, 0.32] : [1, 1, 1, 0.65])
        : this.border_color;
      let rgba = this._style.rgba(borderColor);
      border_style = `border: ${this.border_thickness}px solid rgba(${rgba}) !important;`;
    }

    // The adaptive pill paints one continuous contour in DockBackground.
    // Per-side St borders create different colors where the lower arcs join.
    if (this.adaptive_background && !this.panel_mode) {
      border_style = 'border: 0px solid transparent !important;';
    }

    let panel_borders = '';
    if (this.panel_mode) {
      panel_borders =
        'border-left: 0px; border-right: 0px; border-bottom: 0px;';
      // vertical border-left/right doesn;t seem to work
      if (this._position == 'left') {
        panel_borders =
          'border-left: 0px; border-top: 0px; border-bottom: 0px;';
      }
      if (this._position == 'right') {
        panel_borders =
          'border-top: 0px; border-right: 0px; border-bottom: 0px;';
      }
    }

    this._backgroundStyle = `${border_style} ${panel_borders}`;
  }

  _updateLayout(disable) {
    this.docks.forEach((dock) => {
      dock.layout();
    });
  }

  _updateIconSpacing(disable) {
    if (!this._iconSpacingDebounceSeq) {
      this._iconSpacingDebounceSeq = this._loTimer.runDebounced(() => {
        this.animate({ refresh: true });
      }, 750);
    } else {
      this._loTimer.runDebounced(this._iconSpacingDebounceSeq);
    }
  }

  _updateAutohide(disable) {
    if (this.autohide_dash && !disable) {
      this._autohiders().forEach((autohider) => {
        autohider.enable();
      });
    } else {
      this._autohiders().forEach((autohider) => {
        autohider.disable();
      });
    }

    if (!disable) {
      this.docks.forEach((dock) => {
        dock.removeFromChrome();
        dock.addToChrome();
      });
    }

    if (this.animate_icons && !disable) {
      this.animate();
    }
  }

  runDiagnostics() {
    if (!this._diagnosticTimer) {
      this._diagnosticTimer = new Timer('diagnostics');
      this._diagnosticTimer.initialize(50);
    }
    runTests(this, this._settingsKeys);
  }

  dumpTimers() {
    this._timer.dumpSubscribers();
    this._hiTimer.dumpSubscribers();
    this._loTimer.dumpSubscribers();
    if (this._diagnosticTimer) {
      this._diagnosticTimer.dumpSubscribers();
    }
  }

  lookup_icon_from_names(names) {
    for (let i = 0; i < names.length; i++) {
      if (this.icon_theme.lookup_icon(names[i], 16, 1)) {
        return names[i];
      }
    }
    return null;
  }

  file_explorer() {
    let fe = 'nautilus --select';
    if (this._config && this._config['file-explorer']) {
      fe = this._config['file-explorer'];
    }
    return fe;
  }
}
