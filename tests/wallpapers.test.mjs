import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';
import { join } from 'node:path';
import { test } from 'node:test';

const repo = new URL('../', import.meta.url).pathname;
const read = path => readFileSync(join(repo, path), 'utf8');
const folder = 'root/usr/share/backgrounds/infinityos/';
const pairs = [
  ['Horyzont', '02-horyzont'],
  ['Pętla', '01-petla'],
  ['Portal', '03-portal'],
  ['Wstęga', '04-wstega'],
  ['Przepływ', '05-przeplyw'],
];

test('SVG pairs lead the GNOME 51 sorted wallpaper list', () => {
  const catalog = read('root/usr/share/infinityos/background-catalog.xml');
  const entries = [...catalog.matchAll(/<wallpaper deleted="false">([\s\S]*?)<\/wallpaper>/g)]
    .map(([, xml]) => ({
      name: xml.match(/<name>(.*?)<\/name>/)[1],
      file: xml.match(/<filename>(.*?)<\/filename>/)[1],
      dark: xml.match(/<filename-dark>(.*?)<\/filename-dark>/)[1],
    }));
  assert.equal(entries.filter(item => item.name === 'Default Background').length, 1);
  // GNOME 51 bg-wallpapers-source.c: Default Background first, then strcmp.
  entries.push({ name: 'Adwaita', file: 'stock.svg' }, { name: 'Blobs', file: 'stock.svg' });
  entries.sort((a, b) => a.name === 'Default Background' ? -1 :
    b.name === 'Default Background' ? 1 : Buffer.compare(Buffer.from(a.name), Buffer.from(b.name)));
  for (const [index, [, stem]] of pairs.entries()) {
    assert.equal(entries[index].file, `/usr/share/backgrounds/infinityos/light-${stem}.svg`);
    assert.equal(entries[index].dark, `/usr/share/backgrounds/infinityos/dark-${stem}.svg`);
    assert.ok(existsSync(join(repo, folder, `light-${stem}.svg`)));
    assert.ok(existsSync(join(repo, folder, `dark-${stem}.svg`)));
  }
});

test('new images use adaptive Chroma Parallax and dark initial setup', () => {
  const config = read('config.sh');
  const overlay = config.split("/etc/dconf/db/local.d/02-infinityos-wallpaper << 'EOF'\n")[1]?.split('\nEOF')[0];
  assert.ok(overlay, 'missing image-only wallpaper defaults');
  const dark = "'file:///usr/share/backgrounds/infinityos/dark-chroma-parallax.png'";
  const light = "'file:///usr/share/backgrounds/infinityos/light-chroma-parallax.png'";
  const background = text => text.split('[org/gnome/desktop/background]\n')[1].split('\n[')[0];
  const setup = read('root/etc/dconf/db/infinityos-initial-setup.d/00-infinityos');
  for (const [source, normal] of [[overlay, light], [setup, dark]]) {
    const keys = background(source).split('\n');
    assert.ok(keys.includes(`picture-uri=${normal}`));
    assert.ok(keys.includes(`picture-uri-dark=${dark}`));
  }
  assert.ok(overlay.includes(`[org/gnome/desktop/screensaver]\npicture-uri=${dark}`));
});

test('Chroma offers six paired 4K PNG wallpapers in the GNOME catalog', () => {
  const catalog = read('root/usr/share/infinityos/background-catalog.xml');
  const chroma = catalog.split('<wallpaper deleted="false">')
    .filter(entry => entry.includes('Infinity OS — Chroma '));
  const names = ['Continuum', 'Solstice', 'Tide', 'Parallax', 'Iris', 'Horizon'];
  assert.equal(chroma.length, names.length);
  for (const [index, name] of names.entries()) {
    const entry = chroma[index];
    assert.ok(entry.includes(`<name>${19 + index} Infinity OS — Chroma ${name}</name>`));
    for (const [mode, tag] of [['light', 'filename'], ['dark', 'filename-dark']]) {
      const file = `${mode}-chroma-${name.toLowerCase()}.png`;
      assert.ok(entry.includes(`<${tag}>/usr/share/backgrounds/infinityos/${file}</${tag}>`), file);
      const png = readFileSync(join(repo, folder, file));
      assert.equal(png.toString('hex', 0, 8), '89504e470d0a1a0a', file);
      assert.equal(png.readUInt32BE(16), 3840, file);
      assert.equal(png.readUInt32BE(20), 2160, file);
    }
  }
});
