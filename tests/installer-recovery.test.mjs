import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';

const source = readFileSync(new URL('../root/usr/share/cockpit/anaconda-webui/infinityos-installer-report.js', import.meta.url), 'utf8');

function dialog(mediaCheck, signals = ['rsync-sender'], failure = 'rsync-23') {
    const app = { navigator: { onLine: false } };
    vm.runInNewContext(source, app);
    const state = [{ failure, signals, mediaCheck }, 'ready', null, false];
    const React = {
        useState: () => [state.shift()],
        useRef: () => ({}),
        useEffect() {},
        createElement: (_, props, ...children) => children.join(' '),
    };
    const render = app.createInstallerReport(React, { gettext: s => s, format: s => s });
    return render({ buttons: 'Quit installer' });
}

test('only source failures suggest Advanced Recovery Install', () => {
    assert.match(dialog('requested'), /Advanced Recovery Install/);
    assert.match(dialog('passed'), /Advanced Recovery Install/);
    assert.doesNotMatch(dialog('not-requested', ['rsync-sender', 'rsync-receiver']), /Advanced Recovery Install/);
    assert.doesNotMatch(dialog('requested', ['rsync-sender'], 'rsync-2'), /Advanced Recovery Install/);
});

test('failed verification or repeated source errors give a way out of recovery', () => {
    for (const status of ['recovery-requested', 'payload-verified', 'failed', 'payload-failed']) {
        const message = dialog(status);
        assert.doesNotMatch(message, /Advanced Recovery Install/);
        assert.match(message, /another USB drive/);
        assert.match(message, /Quit installer/);
    }
    assert.match(dialog('payload-failed', [], 'payload'), /another USB drive/);
});
