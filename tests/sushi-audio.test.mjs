import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';

const source = readFileSync(new URL('../root/usr/share/infinityos/sushi-overlays/js/viewers/audio.js', import.meta.url), 'utf8')
    .replace(/^import .*;\n/gm, '').replace(/^export /gm, '').replace(/^Gio\._promisify.*;\n/gm, '');
const {Klass, formatDuration} = vm.runInNewContext(source + '\n({Klass, formatDuration})', {
    imports: {}, Adw: {Bin: class {}}, GObject: {registerClass() {}}, Renderer: {},
});

test('audio preview time keeps hours and short clips visible', () => {
    assert.equal(formatDuration(0), null);
    assert.equal(formatDuration(-1), null);
    assert.equal(formatDuration(600_000), '0:01');
    assert.equal(formatDuration(191_033_469), '3:11');
    assert.equal(formatDuration(3_599_999_999), '59:59');
    assert.equal(formatDuration(3_600_000_000), '1:00:00');
    assert.equal(formatDuration(3_905_208_000), '1:05:05');
});

test('audio error replaces the controls and late notifications cannot change a stopped preview', () => {
    const player = Object.assign(Object.create(Klass.prototype), {
        _stream: {error: new Error('test decoder failure')},
        _mediaControls: {}, _playbackError: {},
        cancellable: {is_cancelled: () => false},
    });
    player._syncPlaybackError();
    assert.equal(player._playbackError.visible, true);
    assert.equal(player._mediaControls.visible, false);
    player._stream.error = null;
    player._syncPlaybackError();
    assert.equal(player._playbackError.visible, false);
    assert.equal(player._mediaControls.visible, true);
    player.cancellable.is_cancelled = () => true;
    player._stream.error = new Error('late error');
    player._syncPlaybackError();
    assert.equal(player._playbackError.visible, false);
    assert.equal(player._mediaControls.visible, true);
});

test('stopping an audio preview releases the header style before another track opens', () => {
    const events = [];
    Klass.prototype.stop.call({
        get_root: () => ({remove_css_class: name => events.push(name)}),
        _stream: {clear: () => events.push('clear')},
    });
    assert.deepEqual(events, ['infinity-audio-window', 'clear']);
});
