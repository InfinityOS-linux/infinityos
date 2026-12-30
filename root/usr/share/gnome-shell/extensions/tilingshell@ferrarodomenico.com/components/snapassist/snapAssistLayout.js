import { registerGObjectClass } from "../../utils/gjs.js";
import LayoutWidget from "../layout/LayoutWidget.js";
import SnapAssistTile from "./snapAssistTile.js";
import { buildRectangle } from "../../utils/ui.js";
const _SnapAssistLayout = class _SnapAssistLayout extends LayoutWidget {
  constructor(parent, layout, innerGaps, outerGaps, width, height) {
    super({
      containerRect: buildRectangle({ x: 0, y: 0, width, height }),
      parent,
      layout,
      innerGaps,
      outerGaps
    });
    this.set_size(width, height);
    super.relayout();
  }

  buildTile(parent, rect, gaps, tile) {
    return new SnapAssistTile({ parent, rect, gaps, tile, compact: true });
  }

  getTileBelow(x, y) {
    return this._previews.find(({ rect }) =>
      x >= rect.x && x < rect.x + rect.width && y >= rect.y && y < rect.y + rect.height);
  }
};
registerGObjectClass(_SnapAssistLayout);
let SnapAssistLayout = _SnapAssistLayout;
export {
  SnapAssistLayout as default
};
