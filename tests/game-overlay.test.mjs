import assert from 'node:assert/strict';
import test from 'node:test';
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
