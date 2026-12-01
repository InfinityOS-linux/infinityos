import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import {test} from 'node:test';

let authorize;
runInNewContext(
    readFileSync(
        new URL('../packages/infinity-config/root/usr/share/polkit-1/rules.d/49-infinityos-security.rules', import.meta.url),
        'utf8'
    ),
    {polkit: {addRule: rule => { authorize = rule; }, Result: {YES: 'yes'}}}
);

const subject = {local: true, active: true, isInGroup: group => group === 'wheel'};
function action(program, command = program) {
    return {id: 'org.freedesktop.policykit.exec', lookup: key => ({program, command_line: command})[key]};
}

test('local wheel administrators can update ClamAV and YARA definitions both unlocked and locked', () => {
    const helper = '/usr/libexec/infinityos-security-helper';
    assert.equal(authorize(action(helper, `${helper} update-clamav`), subject), 'yes');
    assert.equal(authorize(action(helper, `${helper} update-yara`), subject), 'yes');
    // Locked desktop sessions may report active=false while initializing ClamAV DB
    assert.equal(authorize(action(helper, `${helper} update-clamav`), {...subject, active: false}), 'yes');
});

test('non-admin and remote sessions require normal authentication', () => {
    const helper = '/usr/libexec/infinityos-security-helper';
    for (const restriction of [{local: false}, {isInGroup: () => false}])
        assert.equal(authorize(action(helper, `${helper} update-clamav`), {...subject, ...restriction}), undefined);
});

test('unexpected arguments or other programs are not authorized passwordlessly', () => {
    const helper = '/usr/libexec/infinityos-security-helper';
    for (const badCmd of [helper, `${helper} compile-yara`, `${helper} update-clamav --extra`, '/bin/sh'])
        assert.equal(authorize(action(helper, badCmd), subject), undefined);
    assert.equal(authorize(action('/usr/bin/freshclam', '/usr/bin/freshclam'), subject), undefined);
});
