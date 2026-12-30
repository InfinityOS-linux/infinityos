import Blur from "gi://Blur";
import { registerGObjectClass } from "../../utils/gjs.js";
import { GObject, St, Clutter, Gio, GLib } from "../../gi/ext.js";
import SnapAssistLayout from "./snapAssistLayout.js";
import Tile from "../layout/Tile.js";
import Settings from "../../settings/settings.js";
import GlobalState from "../../utils/globalState.js";
import SignalHandling from "../../utils/signalHandling.js";
import {
  buildMarginOf,
  enableScalingFactorSupport,
  getScalingFactorOf
} from "../../utils/ui.js";
const SNAP_ASSIST_SIGNAL = "snap-assist";
const TOP_GAP = 56;
const LAYOUT_WIDTH = 57;
const LAYOUT_HEIGHT = 34;
const LAYOUT_SPACING = 16;
const PREVIEW_DELAY = 120;
const _SnapAssistContent = class _SnapAssistContent extends St.BoxLayout {
  _container;
  _showing;
  _signals;
  _snapAssistLayouts;
  _layoutSpacing;
  _previewTimer = 0;
  _hoveredInfo;
  _appearance;
  _snapAssistantThreshold;
  _snapAssistantAnimationTime;
  constructor(container) {
    super({
      name: "snap_assist_content",
      xAlign: Clutter.ActorAlign.CENTER,
      yAlign: Clutter.ActorAlign.CENTER,
      reactive: false,
      styleClass: "snap-assistant"
    });
    this._container = container;
    this._container.add_child(this);
    this._signals = new SignalHandling();
    this._snapAssistLayouts = [];
    this._showing = false;
    this.hide();
    this._appearance = new Gio.Settings({ schema_id: "org.gnome.desktop.interface" });
    this._signals.connect(this._appearance, "changed::color-scheme", () => this._applyStyle());
    this.add_effect_with_name("blur", new Blur.BlurEffect({
      mode: Blur.BlurMode.BACKGROUND, brightness: 1, enabled: false
    }));
    this._snapAssistantAnimationTime = 100;
    this._snapAssistantThreshold = 54 * getScalingFactorOf(this)[1];
    Settings.bind(
      Settings.KEY_ENABLE_BLUR_SNAP_ASSISTANT,
      this,
      "blur",
      Gio.SettingsBindFlags.GET
    );
    Settings.bind(
      Settings.KEY_SNAP_ASSISTANT_THRESHOLD,
      this,
      "snapAssistantThreshold",
      Gio.SettingsBindFlags.GET
    );
    Settings.bind(
      Settings.KEY_SNAP_ASSISTANT_ANIMATION_TIME,
      this,
      "snapAssistantAnimationTime",
      Gio.SettingsBindFlags.GET
    );
    this._applyStyle();
    this._signals.connect(
      St.ThemeContext.get_for_stage(global.get_stage()),
      "changed",
      () => {
        this._applyStyle();
      }
    );
    this._setLayouts(GlobalState.get().layouts);
    this._signals.connect(
      GlobalState.get(),
      GlobalState.SIGNAL_LAYOUTS_CHANGED,
      () => {
        this._setLayouts(GlobalState.get().layouts);
      }
    );
    this.connect("destroy", () => {
      this._cancelPreview();
      this._signals.disconnect();
    });
  }

  set blur(value) {
    this.get_effect("blur").set_enabled(value);
    this._applyStyle();
  }

  set snapAssistantThreshold(value) {
    this._snapAssistantThreshold = value * getScalingFactorOf(this)[1];
  }

  set snapAssistantAnimationTime(value) {
    this._snapAssistantAnimationTime = value;
  }

  get showing() {
    return this._showing;
  }

  get topGap() {
    return Math.round(TOP_GAP * getScalingFactorOf(this)[1]);
  }

  _applyStyle() {
    const light = this._appearance.get_string("color-scheme") !== "prefer-dark";
    if (light) this.add_style_class_name("light");
    else this.remove_style_class_name("light");
    const effect = this.get_effect("blur");
    if (effect.get_enabled()) this.add_style_class_name("glass");
    else this.remove_style_class_name("glass");
    effect.radius = Math.round(44 * getScalingFactorOf(this)[1]);
    effect.corner_radius = this.get_theme_node().get_border_radius(St.Corner.TOPLEFT);
  }

  close(ease = false) {
    if (!this._showing) return;
    this._showing = false;
    this._cancelPreview();
    this._hoveredInfo?.[0].set_hover(false);
    this._hoveredInfo = void 0;
    this.ease({
      opacity: 0,
      duration: ease ? this._snapAssistantAnimationTime : 0,
      mode: Clutter.AnimationMode.EASE_OUT_QUAD,
      onComplete: () => {
        if (!this._showing) this.hide();
      }
    });
  }

  open(ease = false) {
    this.get_parent()?.set_child_above_sibling(this, null);
    this.set_position(Math.round((this._container.width - this.width) / 2), this.topGap);
    // Fade in at the final position so the targets never slide under the pointer.
    if (!this.visible) this.opacity = 0;
    this.show();
    this._showing = true;
    this.ease({
      opacity: 255,
      duration: ease ? this._snapAssistantAnimationTime : 0,
      mode: Clutter.AnimationMode.EASE_OUT_QUAD
    });
  }

  _setLayouts(layouts) {
    this.close();
    this.destroy_all_children();
    const [, scalingFactor] = getScalingFactorOf(this);
    this._layoutSpacing = Math.round(LAYOUT_SPACING * scalingFactor);
    const layoutGaps = buildMarginOf(3);
    const width = Math.round(LAYOUT_WIDTH * scalingFactor);
    const height = Math.round(LAYOUT_HEIGHT * scalingFactor);
    this._snapAssistLayouts = layouts.map((lay, ind) => {
      const saLay = new SnapAssistLayout(
        this,
        lay,
        layoutGaps,
        new Clutter.Margin(),
        width,
        height
      );
      if (ind < layouts.length - 1) {
        this.add_child(
          new St.Bin({
            width: this._layoutSpacing,
            child: new St.Widget({
              style_class: "snap-assist-divider", width: Math.round(scalingFactor),
              height: Math.round(20 * scalingFactor),
              x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER
            })
          })
        );
      }
      return saLay;
    });
    this.ensure_style();
    this.set_position(Math.round((this._container.width - this.width) / 2), this.topGap);
  }

  _cancelPreview() {
    if (this._previewTimer) GLib.Source.remove(this._previewTimer);
    this._previewTimer = 0;
  }

  commitPreview() {
    this._cancelPreview();
    if (!this._hoveredInfo) return;
    const [preview, layout] = this._hoveredInfo;
    this._container.emit(SNAP_ASSIST_SIGNAL, preview.tile, layout.layout.id);
  }

  onMovingWindow(currPointerPos, ease = false) {
    const hadTile = !!this._hoveredInfo;
    this.handleOpening(currPointerPos, ease);
    if (this._showing && !this.handleTileHovering(currPointerPos)) return;
    this._cancelPreview();
    if (hadTile) {
      this._container.emit(SNAP_ASSIST_SIGNAL,
        new Tile({ x: 0, y: 0, width: 0, height: 0, groups: [] }), "");
    }
    // Highlight immediately, but don't flash a full-size preview on the way up.
    if (this._hoveredInfo) {
      this._previewTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, PREVIEW_DELAY, () => {
        this._previewTimer = 0;
        this.commitPreview();
        return GLib.SOURCE_REMOVE;
      });
    }
  }

  handleOpening({ x, y }, ease = false) {
    const center = this._container.x + this._container.width / 2;
    const dy = y - this._container.y - this.topGap;
    const near = Math.abs(x - center) <= this.width / 2 + this._snapAssistantThreshold &&
      dy >= 0 && dy <= this.height + this._snapAssistantThreshold;
    if (near && !this._showing) this.open(ease);
    else if (!near) this.close(ease);
  }

  handleTileHovering(cursorPos) {
    let newTileHovered;
    let layoutHovered;
    // On the first motion event Clutter hasn't allocated the newly visible
    // children yet. Use the same fixed layout dimensions as the box.
    const count = this._snapAssistLayouts.length;
    const rtl = this.get_text_direction() === Clutter.TextDirection.RTL;
    for (let index = 0; index < count; index++) {
      const layout = this._snapAssistLayouts[index];
      const step = layout.width + this._layoutSpacing;
      const offset = ((rtl ? count - 1 - index : index) - (count - 1) / 2) * step;
      const x = this._container.x + this.x + (this.width - layout.width) / 2 + offset;
      const y = this._container.y + this.topGap + (this.height - layout.height) / 2;
      newTileHovered = layout.getTileBelow(cursorPos.x - x, cursorPos.y - y);
      if (newTileHovered) {
        layoutHovered = layout;
        break;
      }
    }
    const oldTile = this._hoveredInfo ? this._hoveredInfo[0] : void 0;
    const tileChanged = newTileHovered !== oldTile;
    if (tileChanged) {
      oldTile?.set_hover(false);
      if (newTileHovered === void 0 || layoutHovered === void 0)
        this._hoveredInfo = void 0;
      else this._hoveredInfo = [newTileHovered, layoutHovered];
    }
    if (this._hoveredInfo) this._hoveredInfo[0].set_hover(true);
    return tileChanged;
  }
};
registerGObjectClass(_SnapAssistContent, {
  GTypeName: "SnapAssistContent",
  Properties: {
    blur: GObject.ParamSpec.boolean(
      "blur",
      "blur",
      "Enable or disable the blur effect",
      GObject.ParamFlags.READWRITE,
      false
    ),
    snapAssistantThreshold: GObject.ParamSpec.uint(
      "snapAssistantThreshold",
      "snapAssistantThreshold",
      "Distance from the snap assistant to trigger its opening/closing",
      GObject.ParamFlags.READWRITE,
      0,
      2e3,
      16
    ),
    snapAssistantAnimationTime: GObject.ParamSpec.uint(
      "snapAssistantAnimationTime",
      "snapAssistantAnimationTime",
      "Animation time in milliseconds",
      GObject.ParamFlags.READWRITE,
      0,
      2e3,
      180
    )
  }
});
let SnapAssistContent = _SnapAssistContent;
const _SnapAssist = class _SnapAssist extends St.Widget {
  _content;
  constructor(parent, workArea, scalingFactor) {
    super();
    parent.add_child(this);
    this.workArea = workArea;
    this.set_clip(0, 0, workArea.width, workArea.height);
    if (scalingFactor) enableScalingFactorSupport(this, scalingFactor);
    this._content = new SnapAssistContent(this);
  }

  set workArea(newWorkArea) {
    this.set_position(newWorkArea.x, newWorkArea.y);
    this.set_width(newWorkArea.width);
    this.set_clip(0, 0, newWorkArea.width, newWorkArea.height);
  }

  get topGap() {
    return this._content.topGap;
  }

  onMovingWindow(currPointerPos, ease = false) {
    this._content.onMovingWindow(currPointerPos, ease);
  }

  commitPreview() {
    this._content.commitPreview();
  }

  close(ease = false) {
    this._content.close(ease);
  }
};
registerGObjectClass(_SnapAssist, {
  GTypeName: "SnapAssist",
  Signals: {
    "snap-assist": {
      param_types: [Tile.$gtype, String.$gtype]
      // tile, layout_id
    }
  }
});
let SnapAssist = _SnapAssist;
export {
  SNAP_ASSIST_SIGNAL,
  SnapAssist as default
};
