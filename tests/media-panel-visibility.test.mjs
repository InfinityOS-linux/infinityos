import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';

const source = readFileSync(new URL('../root/usr/share/gnome-shell/extensions/media-controller@infinityos.org/extension.js', import.meta.url), 'utf8');
const sync = new Function('_', 'playPauseIconName', 'loopIconName', 'setToggleStyle', 'return function () {' + source.slice(source.indexOf('    sync() {') + 12, source.indexOf('\n    _setSensitive(')).replace(/}\s*$/, '') + '}')(text => text, () => '', () => '', () => {});

for (const [status, hideWhenInactive, visible] of [
  ['Stopped', true, false], ['Paused', true, true], [null, true, false],
  ['Playing', true, true], ['Paused', false, true], [null, false, true],
]) {
  test(`panel visibility for ${status}, hideWhenInactive=${hideWhenInactive}`, () => {
    const player = status ? {isPlaying: status === 'Playing', status, canPlay: true, busName: 'org.mpris.MediaPlayer2.local', appIcon: 'local-icon'} : null;
    let closed = false;
    const indicator = {
      _manager: {activePlayer: player, controllablePlayers: [player]},
      _prefs: {hideWhenInactive, showPlayerIcon: true},
      _panelIcons: new Map(),
      _card: {setPlayer() {}, setPlayers() {}},
      _label: {setText() {}, setWidth() {}, setScrolling() {}},
      menu: {isOpen: true, close() { closed = true; }},
      container: {visible: true},
      _panelText: () => '', _applyOrder() {}, _setSensitive() {},
      ...Object.fromEntries(['_playerIcon', '_textBox', '_controlsBox', '_prevButton',
        '_playButton', '_nextButton', '_backButton', '_forwardButton', '_shuffleButton',
        '_loopButton'].map(name => [name, {child: {}}])),
    };
    sync.call(indicator);
    assert.equal(indicator.container.visible, visible);
    assert.equal(closed, !visible);
    if (player && visible)
      assert.equal(indicator._playerIcon.gicon, player.appIcon);
  });
}
