import assert from 'node:assert/strict';
import { test } from 'node:test';
import { downloadsFan, folderItemsOrOpen } from '../root/usr/share/gnome-shell/extensions/dash2dock-animated@infinityos.org/folderClick.js';

test('empty Downloads opens the folder', async () => {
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
