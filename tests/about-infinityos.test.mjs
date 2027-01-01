import assert from 'node:assert/strict';
import test from 'node:test';
import {desktopBuild} from '../root/usr/share/gnome-shell/extensions/globalmenu@ShiroOSL.github.io/buildInfo.mjs';

test('About reports the installed shell build and channel independently of the image', () => {
    assert.deepEqual(desktopBuild('10000868.fc45.infinityos.868.beta.1'), {number: '868', channel: 'Beta'});
    assert.deepEqual(desktopBuild('10000869.fc45'), {number: '869', channel: 'Stable'});
});

test('About never guesses a published channel for local or missing packages', () => {
    for (const number of ['1.fc45', 'local', ''])
        assert.deepEqual(desktopBuild(number), {number, channel: ''});
});
