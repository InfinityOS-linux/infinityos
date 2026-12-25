import assert from 'node:assert/strict';
import { test } from 'node:test';
import { downloadsFan, fanLabel, folderItemsOrOpen, fanFrame, fanDuration, fanTime } from '../root/usr/share/gnome-shell/extensions/dash2dock-animated@infinityos.org/folderClick.js';

test('empty Downloads still animates its Open Downloads action', async () => {
  const files = await folderItemsOrOpen({items: () => [], refresh: async () => {}, open: null});
  const action = {name: 'Open Downloads'};
  assert.deepEqual(downloadsFan(files, action, 48, 1, 200).items, [action]);
  assert.ok(fanFrame(210, 1, 0).travel > 0 && fanFrame(210, 1, 0).travel < 1);
});

test('callers with an empty-folder fallback still open the folder', async () => {
  let files;
  let opened = 0;
  const result = await folderItemsOrOpen({
    items: () => files,
    prepare: () => { files = []; },
    refresh: async () => {},
    open: () => { opened++; },
  });
  assert.equal(result, null);
  assert.equal(opened, 1);
});

test('a download arriving before refresh keeps the popup', async () => {
  let files = [];
  let opened = 0;
  const result = await folderItemsOrOpen({
    items: () => files,
    prepare: () => {},
    refresh: () => { files = [{ name: 'new.txt' }]; },
    open: () => { opened++; },
  });
  assert.deepEqual(result, [{ name: 'new.txt' }]);
  assert.equal(opened, 0);
});

test('an empty virtual folder also opens in the file manager', async () => {
  let opened = 0;
  const result = await folderItemsOrOpen({
    items: () => [],
    prepare: () => {},
    refresh: null,
    open: () => { opened++; },
  });
  assert.equal(result, null);
  assert.equal(opened, 1);
});

test('Downloads opens the folder from the nearest slot and leaves space between files', () => {
  const open = {name: 'Open Downloads'};
  const files = [{index: 1}, {index: 0}, {index: 2}];
  for (const scale of [1, 1.25, 2]) {
    const size = 40 * scale;
    const {items, step} = downloadsFan(files, open, size, scale, 200 * scale);
    assert.deepEqual(items, [open, files[2], files[0], files[1]]);
    assert.equal(step, 54 * scale);
  }
});

test('a short Downloads fan keeps the folder action and the newest files that fit', () => {
  const open = {name: 'Open Downloads'};
  const files = [{index: 0}, {index: 1}, {index: 2}];
  assert.deepEqual(downloadsFan(files, open, 40, 1, 60).items, [open, files[0]]);
  assert.deepEqual(downloadsFan(files, open, 40, 1, 0).items, [open]);
});

test('fan labels stay centered beside tilted icons with a scaled gap', () => {
  for (const scale of [1, 1.25, 2]) {
    const size = 50 * scale;
    for (const degrees of [0, -12, 8, 24]) {
      const label = fanLabel(size, degrees, false, scale);
      const angle = degrees * Math.PI / 180;
      const left = Math.min(0, -Math.sin(angle) * size);
      const center = size * (Math.cos(angle) + Math.sin(angle)) / 2;
      assert.ok(Math.abs(label.y - center) < .001);
      assert.ok(Math.abs(left - (label.x - label.offset) - 8 * scale) < .001);
      assert.equal(label.rotation, 0);
      const rotated = fanLabel(size, degrees, true, scale);
      assert.equal(rotated.rotation, degrees);
      assert.equal(rotated.offset, size / 2 + 8 * scale);
    }
  }
});

test('the Downloads cover opens first and the outermost file leaves before the folder action', () => {
  for (const count of [1, 2, 6, 24]) {
    const end = fanDuration(count);
    assert.ok(end <= 510);
    const start = fanFrame(95, count, count - 1);
    assert.ok(start.open > .8);
    assert.equal(start.opacity, 0);
    if (count > 1)
      assert.ok(fanFrame(120, count, count - 1).travel > fanFrame(120, count, 0).travel);
    for (let i = 0; i < count; i++) {
      const finish = fanFrame(end, count, i);
      assert.deepEqual(finish, {open: 1, travel: 1, scale: 1, opacity: 255, label: 255});
      let previous = finish;
      for (let ms = end; ms >= 0; ms--) {
        const frame = fanFrame(ms, count, i);
        assert.ok(frame.travel <= previous.travel && frame.open <= previous.open);
        if (frame.travel < .7) assert.equal(frame.label, 0);
        if (frame.open < .8) assert.equal(frame.opacity, 0);
        previous = frame;
      }
    }
  }
});

test('dismissal retraces a full or interrupted fan at the opening speed', () => {
  const end = fanDuration(6);
  for (const start of [45, 217, end]) {
    let elapsed = fanTime(0, end, start, false, false);
    for (let ms = start; ms > 0; ms -= 16) {
      assert.equal(elapsed, ms);
      elapsed = fanTime(elapsed, end, 16, true, false);
    }
    assert.equal(elapsed, 0);
  }
  assert.equal(fanTime(0, end, 16, false, true), end);
  assert.equal(fanTime(end, end, 16, true, true), 0);
});
