import assert from 'node:assert/strict';
import test from 'node:test';
import {MicBlocks, adjacent, controls, oneLine, outputChoice} from '../root/usr/share/gnome-shell/extensions/wack-shell@rinzler69-wastaken.github.com/gameOverlay/audio.mjs';
import {WindowHistory, formattedTime, value} from '../root/usr/share/gnome-shell/extensions/wack-shell@rinzler69-wastaken.github.com/gameOverlay/history.mjs';

test('window timing coalesces duplicate surface changes and ignores idle gaps', () => {
    const history = new WindowHistory();
    for (const t of [0, .1, 10, 10.1, 20, 2000, 2010]) history.frame(t);
    history.sample(2200, {gpu: 57});
    assert.equal(history.samples[0].fps, 100);
    assert.equal(history.samples[0].gpu, 57);
    assert.equal(history.view(30).low, null);
    history.sample(3200, {});
    assert.equal(history.samples[1].fps, null);
    assert.equal(value(null, 'ms'), '—');
    assert.equal(value(0, '%'), '0%');
    assert.equal(formattedTime(3611), '01:00:11');
});

test('one and one-tenth percent lows use the slowest intervals in the selected window', () => {
    const history = new WindowHistory();
    history.frame(0);
    for (let n = 1; n <= 999; n++) history.frame(n * 10);
    history.frame(10040);
    history.sample(10040, {});
    assert.equal(history.view(60).rare, 20);
    assert.ok(Math.abs(history.view(60).low - 10000 / 140) < .001);
    history.sample(41000, {});
    assert.equal(history.view(30).average, null);
    assert.ok(history.view(60).average > 99);
    for (let i = 42; i < 500; i++) history.sample(i * 1000, {});
    assert.equal(history.samples.length, 300);
    assert.equal(history.view(60).samples.length, 60);
});

test('local mic blocks do not imply that a replacement stream is muted', () => {
    const blocks = new MicBlocks();
    const mic = {token: 'one', mute: true};
    blocks.observe({DiscordMic: mic});
    assert.equal(blocks.warning('Discord', mic), '');
    assert.equal(blocks.warning('Vesktop', undefined), '');
    assert.match(blocks.warning('Discord', undefined), /unconfirmed/);
    assert.match(blocks.warning('Discord', {ambiguous: true}), /unconfirmed/);
    assert.match(blocks.warning('Discord', {...mic, mute: false}), /removed/);
    const next = {token: 'two', mute: false};
    blocks.observe({DiscordMic: next}, 'one');
    assert.match(blocks.warning('Discord', next), /changed/);
    blocks.dismiss('Discord');
    assert.equal(blocks.warning('Discord', next), '');
    blocks.observe({DiscordMic: mic});
    blocks.observe({DiscordMic: {...mic, mute: false}}, mic.token);
    assert.equal(blocks.warning('Discord', undefined), '');
});

test('players gate transport, seek and volume independently', () => {
    const player = {ready: true, isPlaying: true, canPause: false, canPlay: true, canControl: true,
        canGoNext: true, canGoPrevious: false, canSeek: true, length: 0, canSetVolume: true, volume: .5};
    assert.deepEqual(controls(player), {playPause: false, next: true, previous: false, volume: true, seek: false});
    assert.equal(controls({...player, isPlaying: false}).playPause, true);
    assert.equal(controls({...player, length: 12000000}).seek, true);
    assert.equal(controls({...player, volume: null}).volume, false);
    for (const disabled of [null, {...player, ready: false}, {...player, canControl: false}])
        assert.ok(Object.values(controls(disabled)).every(v => v === false));
});

test('device browsing requires a current object even with a recycled ID', () => {
    const active = {id: 1}, preview = {id: 2}, devices = [active, preview];
    assert.equal(adjacent(devices, active, -1), preview);
    assert.equal(adjacent(devices, preview, 1), active);
    assert.equal(adjacent([], preview, 1), null);
    assert.equal(outputChoice(devices, active, preview).canApply, true);
    assert.equal(outputChoice(devices, active, active).canApply, false);
    assert.deepEqual(outputChoice([active, {id: 2}], active, preview), {selected: active, canApply: false});
    assert.deepEqual(outputChoice([], null, preview), {selected: null, canApply: false});
});

test('track and output labels stay on one line', () => {
    assert.equal(oneLine('  First\nSecond\t artist  '), 'First Second artist');
    assert.equal(oneLine('x'.repeat(10000)).length, 256);
    assert.equal(oneLine(undefined), '');
});
