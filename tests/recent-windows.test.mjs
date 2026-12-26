import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {FocusHistory} from '../root/usr/share/gnome-shell/extensions/recent-windows@infinityos.org/history.mjs';

const win = title => ({title, is_attached_dialog: () => false});

test('each new Alt+Tab returns to the previous visible window despite stale Shell order', () => {
    const history = new FocusHistory();
    const [a, b, c] = ['A', 'B', 'C'].map(win);
    const windows = Object.freeze([c, a, b]);
    history.record(c);
    history.record(b);
    history.record(a);
    for (const target of [b, a, b, a]) {
        const popup = history.ordered(windows);
        assert.equal(popup[1], target);
        history.record(target);
        assert.equal(popup[1], target, 'open popup must stay in its original order');
    }
});

test('cycling past the first choice changes the pair only when focus changes', () => {
    const history = new FocusHistory();
    const [a, b, c] = ['A', 'B', 'C'].map(win);
    const windows = [a, c, b];
    for (const w of [c, b, a, null, a]) history.record(w);
    const popup = history.ordered(windows);
    assert.deepEqual(popup, [a, b, c]);
    assert.deepEqual(history.ordered(windows), popup, 'cancel leaves order intact');
    history.record(popup[2]);
    assert.deepEqual(history.ordered(windows), [c, a, b]);
});

test('Shell controls workspace and closed-window filtering, including on startup', () => {
    const history = new FocusHistory();
    const [a, b, c, d] = ['A', 'B', 'C', 'D'].map(win);
    assert.deepEqual(history.ordered([d, b, a]), [d, b, a]);
    history.record(a);
    history.record(c);
    history.record(b);
    assert.deepEqual(history.ordered([d, a, b]), [b, a, d]);
    assert.deepEqual(history.ordered([b]), [b]);
    assert.deepEqual(history.ordered([]), []);
});

test('attached dialogs represent their parent, while panels do not displace a minimized window', () => {
    const history = new FocusHistory();
    const [a, b, c] = ['A', 'B', 'C'].map(win);
    history.record(a);
    history.record(c);
    history.record({is_attached_dialog: () => true, get_transient_for: () => a});
    a.minimized = true;
    history.record(b);
    history.record({...win('panel'), skip_taskbar: true});
    history.record(null);
    assert.deepEqual(history.ordered([b, c, a]), [b, a, c]);
});

test('the default shortcuts still open the native window switcher in both directions', () => {
    const defaults = readFileSync(new URL('../root/usr/share/infinityos/gnome-defaults', import.meta.url), 'utf8');
    assert.match(defaults, /^switch-windows=\['<Alt>Tab'\]$/m);
    assert.match(defaults, /^switch-windows-backward=\['<Shift><Alt>Tab'\]$/m);
    assert.match(defaults, /^switch-applications=@as \[\]$/m);
});
