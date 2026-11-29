import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';

const source = readFileSync(new URL('../root/usr/share/gnome-shell/extensions/dash2dock-animated@infinityos.org/dockItems.js', import.meta.url), 'utf8');
const start = source.indexOf('export const DockIcon =');
const end = source.indexOf('export const DockItemContainer =', start);

// GI cannot run under Node. Model only the upstream constructor boundary:
// DashIcon does not forward iconParams, AppIcon accepts isDraggable.
class AppIcon {
  _init(app, {isDraggable = true, ...params} = {}) {
    this.app = app;
    this.iconParams = params;
    this._dot = {};
    if (isDraggable) this._draggable = {};
  }
}
class DashIcon extends AppIcon {
  scaleAndFade() {}
  undoScaleAndFade() {}
  handleDragOver() { return 0; }
  acceptDrop() { return false; }
  _init(app) { super._init(app, {setSizeManually: true, showLabel: false, popupMenuSide: 2}); }
}
const DockIcon = new Function('GObject', 'AppIcon', 'DashIcon', 'St', 'DND', 'Clutter',
  source.slice(start, end).replace('export const DockIcon =', 'const DockIcon =') + '\nreturn DockIcon;')(
  {registerClass: (_params, cls) => cls}, AppIcon, DashIcon,
  {Side: {BOTTOM: 2}}, {DragMotionResult: {CONTINUE: 0}}, {});

test('utility launchers opt out of DND before GNOME can grab input or call Shell.App methods', () => {
  const desktopInfo = {get_id: () => 'downloads.desktop', get_name: () => 'Downloads'};
  const icon = new DockIcon();
  icon._init(desktopInfo);
  assert.equal(icon._draggable, undefined,
    'a Gio.DesktopAppInfo launcher must never register the Shell app drag gesture');
  assert.equal(icon.iconParams.showLabel, false);
  assert.equal(icon.iconParams.setSizeManually, true);
});

test('utility launchers cannot become app-grid drop targets or change the dock scale', () => {
  const icon = new DockIcon();
  icon._init({});
  assert.equal(icon.handleDragOver(), 0);
  assert.equal(icon.acceptDrop(), false);
  icon.scaleAndFade();
  icon.undoScaleAndFade();
});
