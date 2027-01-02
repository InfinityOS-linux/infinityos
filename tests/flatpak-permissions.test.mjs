import test from 'node:test';
import assert from 'node:assert/strict';
import {flatpakId, permissionsLabel} from '../root/usr/share/gnome-shell/extensions/globalmenu@ShiroOSL.github.io/permissions.mjs';

test('Flatpak exports supply the app ID, even for secondary desktop launchers', () => {
    for (const id of ['app.drey.Warp', 'org.kde.kdenlive', 'org.example.My-App', 'org.example._2App']) {
        const info = {
            get_id: () => 'org.example.OtherLauncher.desktop',
            get_string: key => key === 'X-Flatpak' ? id : null,
        };
        assert.equal(flatpakId(info), id);
    }
});

test('native applications and invalid exports have no permissions shortcut', () => {
    assert.equal(flatpakId(null), null);
    assert.equal(flatpakId({get_commandline: () => 'flatpak list'}), null);
    for (const value of [null, '', 'app', 'com.example', 'org..app', 'org.example.app --extra',
        'org.example.app/foo', 'org.example.' + 'x'.repeat(250)])
        assert.equal(flatpakId({get_string: () => value}), null);
});

test('permissions label follows the desktop language and locale fallback order', () => {
    assert.equal(permissionsLabel(['pl_PL.UTF-8', 'en']), 'Ustaw uprawnienia');
    assert.equal(permissionsLabel(['en_GB', 'pl']), 'Set permissions');
    assert.equal(permissionsLabel(['xx', 'pt_BR']), 'Definir permissões');
    assert.equal(permissionsLabel(['zh-TW']), '設定權限');
    assert.equal(permissionsLabel(['sr_RS.UTF-8@latin']), 'Podesi dozvole');
    assert.equal(permissionsLabel(['C']), 'Set permissions');
    for (const lang of ['de', 'fr', 'es', 'it', 'pt', 'nl', 'cs', 'uk', 'sv', 'tr', 'ja'])
        assert.notEqual(permissionsLabel([lang]), 'Set permissions');
});
