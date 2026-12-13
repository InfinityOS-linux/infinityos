import Tile from "./Tile.js";
import { buildRectangle } from "../../utils/ui.js";

class TileUtils {
  // Adjacent tiles share a boundary. Round both endpoints so that an odd
  // pixel belongs to exactly one window, even on a negative-origin monitor.
  static pixelRect({x, y, width, height}) {
    const left = Math.round(x);
    const top = Math.round(y);
    return buildRectangle({
      x: left,
      y: top,
      width: Math.round(x + width) - left,
      height: Math.round(y + height) - top
    });
  }

  static apply_props(tile, container) {
    const rect = TileUtils.apply_props_relative_to(tile, container);
    rect.x += container.x;
    rect.y += container.y;
    return rect;
  }

  static apply_props_relative_to(tile, container) {
    return TileUtils.pixelRect({
      x: container.width * tile.x,
      y: container.height * tile.y,
      width: container.width * tile.width,
      height: container.height * tile.height
    });
  }

  static build_tile(rect, container) {
    return new Tile({
      x: (rect.x - container.x) / container.width,
      y: (rect.y - container.y) / container.height,
      width: rect.width / container.width,
      height: rect.height / container.height,
      groups: []
    });
  }
}

export {
  TileUtils as default
};
