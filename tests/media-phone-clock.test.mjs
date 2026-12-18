import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';

const source = readFileSync(new URL('../root/usr/share/gnome-shell/extensions/media-controller@infinityos.org/shellMediaControls.js', import.meta.url), 'utf8');

function fixture() {
    const timers = new Map();
    let next = 0;
    const GLib = {
        timeout_add(_priority, ms, callback) {
            assert.equal(ms, 30000);
            timers.set(++next, callback);
            return next;
        },
        Source: {remove(id) { assert.ok(timers.delete(id)); }},
    };
    const PhoneCard = new Function('GLib', source.slice(source.indexOf('const PHONE_PREFIX'), source.indexOf('export class')) + 'return PhoneCard;')(GLib);
    const messages = new Map();
    const view = {
        _playerToMessage: messages,
        _addPlayer(player) {
            assert.ok(!messages.has(player));
            messages.set(player, {
                _header: {closeButton: {show() {}, hide() {}}},
                connectObject(_signal, callback) { this.close = callback; },
                disconnectObject() { delete this.close; },
            });
        },
        _removePlayer(player) { assert.ok(messages.delete(player)); },
    };
    function phone() {
        const player = {
            status: 'Stopped',
            connectObject(_signal, callback) { this.changed = callback; },
            disconnectObject() { delete this.changed; },
            update(status) { this.status = status; this.changed(); },
        };
        const card = new PhoneCard(view, player);
        return {player, card};
    }
    return {messages, timers, phone};
}

test('repeated inactive phone updates cannot extend or resurrect a clock card', () => {
    const {messages, timers, phone} = fixture();
    const {player} = phone();
    assert.equal(messages.size, 0);
    player.update('Playing');
    player.update('Stopped');
    const [[id, expire]] = timers;
    player.update('Stopped');
    assert.deepEqual([...timers.keys()], [id]);
    timers.delete(id);
    expire();
    player.update('Stopped');
    assert.equal(messages.size, 0);
    player.update('Playing');
    assert.ok(messages.has(player));
});

test('each phone session cancels its own timeout on resume, dismissal or disconnect', () => {
    const {messages, timers, phone} = fixture();
    const a = phone(), b = phone(), c = phone();
    for (const {player} of [a, b, c]) {
        player.update('Playing');
        player.update('Stopped');
    }
    assert.equal(timers.size, 3);
    a.player.update('Playing');
    assert.equal(messages.get(a.player).close, undefined);
    messages.get(b.player).close();
    c.card.destroy();
    assert.equal(timers.size, 0);
    assert.ok(messages.has(a.player));
    assert.ok(!messages.has(b.player));
    assert.equal(c.player.changed, undefined);
});
