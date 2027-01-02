import Blur from "gi://Blur";
import { TransientSignalHolder } from "resource:///org/gnome/shell/misc/signalTracker.js";
import { registerGObjectClass } from "../../utils/gjs.js";
import { GObject, St, Gio } from "../../gi/ext.js";
import TilePreview from "./tilePreview.js";
import Settings from "../../settings/settings.js";
const _SelectionTilePreview = class _SelectionTilePreview extends TilePreview {
  constructor(params) {
    super(params);
    this.set_style_class_name("snap-preview");
    const effect = new Blur.BlurEffect({
      mode: Blur.BlurMode.BACKGROUND, brightness: 1, enabled: false
    });
    this.add_effect_with_name("blur", effect);
    this.connect("style-changed", () => {
      effect.radius = 44 * St.ThemeContext.get_for_stage(global.stage).scale_factor;
      effect.corner_radius = this.get_theme_node().get_border_radius(St.Corner.TOPLEFT);
    });

    const appearance = new Gio.Settings({ schema_id: "org.gnome.desktop.interface" });
    const syncAppearance = () => {
      if (appearance.get_string("color-scheme") === "prefer-dark")
        this.remove_style_class_name("light");
      else this.add_style_class_name("light");
    };
    appearance.connectObject("changed::color-scheme", syncAppearance, this);
    syncAppearance();

    this.connect("notify::mapped", () => this._syncRepaint());
    Settings.bind(
      Settings.KEY_ENABLE_BLUR_SELECTED_TILEPREVIEW,
      this,
      "blur",
      Gio.SettingsBindFlags.GET
    );
    this._rect.width = this.gaps.left + this.gaps.right;
    this._rect.height = this.gaps.top + this.gaps.bottom;
  }

  set blur(value) {
    this.get_effect("blur").set_enabled(value);
    if (value) this.add_style_class_name("glass");
    else this.remove_style_class_name("glass");
    this._syncRepaint();
  }

  _syncRepaint() {
    this._backdropSignals?.destroy();
    this._backdropSignals = null;
    if (!this.mapped || !this.get_effect("blur").get_enabled()) return;
    // Video updates only part of the backdrop even when the pointer is still.
    // Invalidate the whole blur region on those frames to avoid stale pixels.
    this._backdropSignals = new TransientSignalHolder(this);
    const repaint = actor => {
      if (actor.mapped && this._rect.overlap(actor.metaWindow.get_frame_rect()))
        this.queue_redraw();
    };
    for (const actor of global.get_window_actors())
      actor.connectObject("damaged", repaint, this._backdropSignals);
  }

  close(ease = false) {
    if (!this._showing) return;
    this._rect.width = this.gaps.left + this.gaps.right;
    this._rect.height = this.gaps.top + this.gaps.bottom;
    super.close(ease);
  }
};
registerGObjectClass(_SelectionTilePreview, {
  GTypeName: "SelectionTilePreview",
  Properties: {
    blur: GObject.ParamSpec.boolean(
      "blur",
      "blur",
      "Enable or disable the blur effect",
      GObject.ParamFlags.READWRITE,
      false
    )
  }
});
let SelectionTilePreview = _SelectionTilePreview;
export {
  SelectionTilePreview as default
};
