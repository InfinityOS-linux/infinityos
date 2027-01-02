'use strict';

import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import GLib from 'gi://GLib';

import { DockPosition } from './dock.js';
import {
  isInRect,
  isOverlapRect,
} from './utils.js';

const DEBOUNCE_HIDE_TIMEOUT = 120;
const PRESSURE_SENSE_DISTANCE = 40;
const LAUNCHER_APP_IDS = new Set([
  'org.infinityos.Welcome.desktop',
]);
const IS_LIVE_SESSION = GLib.get_user_name() === 'liveuser';

// some codes lifted from dash-to-dock intellihide
const handledWindowTypes = [
  Meta.WindowType.NORMAL,
  // Meta.WindowType.DOCK,
  Meta.WindowType.DIALOG,
  Meta.WindowType.MODAL_DIALOG,
  // Meta.WindowType.TOOLBAR,
  // Meta.WindowType.MENU,
  Meta.WindowType.UTILITY,
  // Meta.WindowType.SPLASHSCREEN
];

export let AutoHide = class {
  enable() {
    if (this._enabled) return;
    // console.log('enable autohide');
    this._enabled = true;
    this._shown = true;
    this._dwell = 0;
    console.log('autohide enabled');
  }

  disable() {
    if (!this._enabled) return;
    if (this.extension._hiTimer) {
      this.extension._hiTimer.cancel(this._animationSeq);
    }

    this.show();

    this._enabled = false;

    for (const window of this._trackedWindows ?? [])
      this._untrack(window);

    console.log('autohide disabled');
  }

  destroy() {
    this._destroyed = true;
    this.disable();
    this.extension._loTimer?.cancel(this._debounceCheckSeq);
    this._debounceCheckSeq = null;
  }

  _getScaleFactor() {
    //! use dock scale factor
    let scaleFactor = this.dock._monitor.geometry_scale;
    return scaleFactor;
  }

  _onMotionEvent() {
    if (this.extension.pressure_sense && !this._shown) {
      let monitor = this.dock._monitor;
      let pointer = global.get_pointer();
      if (this.extension.simulated_pointer) {
        pointer = [...this.extension.simulated_pointer];
      }

      let sw = monitor.width;
      let sh = monitor.height;
      let scale = this._getScaleFactor();
      let area = scale * (PRESSURE_SENSE_DISTANCE * PRESSURE_SENSE_DISTANCE);
      let dx = 0;
      let dy = 0;

      if (this.last_pointer) {
        dx = pointer[0] - this.last_pointer[0];
        dx = dx * dx;
        dy = pointer[1] - this.last_pointer[1];
        dy = dy * dy;
      }

      let dwell_count =
        80 - 60 * (this.extension.pressure_sense_sensitivity || 0);

      if (this.dock.isVertical()) {
        if (
          // right
          (this.dock._position == DockPosition.RIGHT &&
            dy < area &&
            pointer[0] > monitor.x + sw - 4) ||
          // left
          (this.dock._position == DockPosition.LEFT &&
            dy < area &&
            pointer[0] < monitor.x + 4)
        ) {
          this._dwell++;
        } else {
          this._dwell = 0;
          this.last_pointer = pointer;
        }
      } else {
        // bottom
        if (dx < area && pointer[1] + 4 > monitor.y + sh) {
          this._dwell++;
        } else {
          this._dwell = 0;
          this.last_pointer = pointer;
        }
      }

      // console.log(`${this._dwell} ${dwell_count} ${this.extension.pressure_sense_sensitivity}`);

      if (this._dwell > dwell_count) {
        this.show();
      }
    }
  }

  _onEnterEvent() {
    if (!this.extension.pressure_sense) {
      this.show();
    }
  }

  _onLeaveEvent() {
    if (this._shown) {
      this._dwell = 0;
      this._debounceCheckHide();
    }
  }

  _onFocusWindow() {
    this._debounceCheckHide();
  }

  _onFullScreen() {
    this._debounceCheckHide();
  }

  show() {
    if (!this.dock._monitor || this.dock._monitor.inFullscreen ||
        this._launcherOpen() || this._installerOpen()) {
      return;
    }
    this._dwell = 0;
    this.frameDelay = 0;
    this._shown = true;
    this.dock.slideIn();
  }

  hide() {
    this._dwell = 0;
    this.frameDelay = 10;
    this._shown = false;
    this.dock.slideOut();
  }

  _launcherOpen() {
    const tracker = Shell.WindowTracker.get_default();
    return global.get_window_actors().some((actor) => {
      const window = actor.get_meta_window();
      if (!window || this?.extension?._unmanagedWindows?.has(window) || !actor.visible || window.minimized || !window.showing_on_its_workspace())
        return false;
      return window.get_gtk_application_id?.() === 'org.infinityos.Welcome' ||
        window.get_wm_class?.() === 'org.infinityos.Welcome' ||
        LAUNCHER_APP_IDS.has(tracker.get_window_app(window)?.get_id());
    });
  }

  _installerOpen() {
    if (!IS_LIVE_SESSION) return false;
    const focusedWindows = new Set();
    for (let window = global.display.focus_window; window; window = window.get_transient_for?.())
      focusedWindows.add(window);
    if (!focusedWindows.size) return false;
    const tracker = Shell.WindowTracker.get_default();
    return global.get_window_actors().some((actor) => {
      const window = actor.get_meta_window();
      if (!window || !focusedWindows.has(window) || !actor.visible || window.minimized || !window.showing_on_its_workspace())
        return false;
      const wmClass = window.get_wm_class?.()?.toLowerCase();
      const appId = tracker.get_window_app(window)?.get_id();
      return wmClass === 'liveinst' || appId === 'anaconda.desktop' ||
        appId === 'liveinst.desktop' || window.get_title?.() === 'Install to Hard Drive';
    });
  }

  _track(window) {
    this._trackedWindows ??= new Set();
    if (this._trackedWindows.has(window)) return;
    const update = () => this.dock.extension.checkHide();
    window.connectObject('position-changed', update, 'size-changed', update, this);
    this._trackedWindows.add(window);
  }

  _untrack(window) {
    if (!this._trackedWindows?.delete(window)) return;
    try {
      window.disconnectObject(this);
    } catch (_error) {
      // The compositor may have destroyed the window already.
    }
  }

  _checkOverlap() {
    // console.log("checking overlap...");
    if (this.extension._inOverview) {
      return false;
    }
    let pointer = global.get_pointer();
    if (this.extension.simulated_pointer) {
      pointer = [...this.extension.simulated_pointer];
    }

    // console.log(pointer);

    let pos = this.dock.struts.get_transformed_position();
    let rect = {
      x: pos[0],
      y: pos[1],
      w: this.dock.struts.width,
      h: this.dock.struts.height,
    };
    //! change to struts rect
    let arect = [rect.x, rect.y, rect.w, rect.h];

    // console.log(arect);

    if (!this.extension.autohide_dash) {
      return false;
    }

    // console.log("checking pointer location...");

    if (this.dock._isWithinDash(pointer) || isInRect(arect, pointer)) {
      return false;
    }

    // A background maximized window must not hide the dock while either
    // Chroma window (or one of its dialogs) has focus on this monitor.
    const isChromaWindow = window => {
      const id = window?.get_gtk_application_id?.() || window?.get_wm_class?.();
      return id === 'org.infinityos.Setup' || id === 'org.infinityos.Config';
    };
    let focused = global.display?.focus_window;
    while (focused?.get_transient_for?.())
      focused = focused.get_transient_for();
    if (isChromaWindow(focused) &&
        focused.get_monitor() === this.dock._monitor?.index && !this.dock._monitor.inFullscreen)
      return false;

    if (!this.extension.autohide_dodge) {
      return true;
    }

    // console.log("checking fullscreen...");

    if (this.dock._monitor && this.dock._monitor.inFullscreen) {
      return true;
    }

    // console.log("checking windows...");

    let monitor = this.dock._monitor;
    let actors = global.get_window_actors();
    let windows = actors.map(actor => actor.get_meta_window());
    windows = windows.filter((w) => w && !w.minimized && w.can_close());
    windows = windows.filter((w) => w.get_monitor() == monitor.index);
    // windows = windows.filter((w) => !w.is_override_redirect());
    let workspace = global.workspace_manager.get_active_workspace_index();
    windows = windows.filter(
      (w) =>
        workspace == w.get_workspace()?.index() && w.showing_on_its_workspace()
    );
    windows = windows.filter((w) => handledWindowTypes.includes(w.get_window_type()));

    let isOverlapped = false;
    let dockRect = this.dock.struts.get_transformed_position();
    dockRect.push(this.dock.struts.width);
    dockRect.push(this.dock.struts.height);

    const currentWindows = new Set(windows);
    for (const window of this._trackedWindows ?? []) {
      if (!currentWindows.has(window)) this._untrack(window);
    }

    windows.forEach((w) => {
      this._track(w);
      if (isOverlapped) return;

      if (isChromaWindow(w)) return;
      let frame = w.get_frame_rect();
      let win = [frame.x, frame.y, frame.width, frame.height];

      if (isOverlapRect(dockRect, win)) {
        isOverlapped = true;
      }
    });

    this.windows = windows;

    // console.log(isOverlapped);
    return isOverlapped;
  }

  _debounceCheckHide() {
    if (this._destroyed) return;
    if (this.extension._loTimer) {
      if (!this._debounceCheckSeq) {
        this._debounceCheckSeq = this.extension._loTimer.runDebounced(
          () => {
            this._checkHide();
          },
          DEBOUNCE_HIDE_TIMEOUT,
          'debounceCheckHide'
        );
      } else {
        this.extension._loTimer.runDebounced(this._debounceCheckSeq);
      }
    }
  }

  _checkHide() {
    if (this._destroyed) return;
    if (this._installerOpen() || this._launcherOpen()) {
      this._setupHidden = true;
      this.dock.visible = false;
      return;
    }
    // Shell also sets visible via trackFullscreen. Closing Welcome, a game
    // or a modal can reverse these events, so do not depend on a paired flag.
    if (this.dock._monitor?.inFullscreen) return;
    if (this._setupHidden || !this.dock.visible) {
      this._setupHidden = false;
      this.dock.visible = true;
      this.dock._icons = null;
      this.dock.dash?._queueRedisplay?.();
      this.dock._beginAnimation();
      if (!this._enabled) {
        this.show();
        return;
      }
    }
    if (this._enabled) {
      if (this._checkOverlap()) {
        this.hide();
      } else {
        this.show();
      }
    }
  }
};
