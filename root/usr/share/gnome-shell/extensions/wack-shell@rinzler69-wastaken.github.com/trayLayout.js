// System indicators, including the updater, always stay in the top panel.
const SYSTEM_ROLES = new Set([
    'activities', 'appMenu', 'dateMenu', 'quickSettings', 'a11y', 'keyboard',
    'dwellClick', 'screenRecording', 'screenSharing', 'infinity-updater', 'infinity-media-controls', 'infinity-phone-connect',
]);

export function isUserIndicator(role, parent, panel) {
    // GSConnect uses the device's D-Bus object path as its status-area role.
    // Its actionable popup must keep the native panel menu manager and grab.
    return parent === panel._rightBox && !SYSTEM_ROLES.has(role) &&
        !role.startsWith('/org/gnome/Shell/Extensions/GSConnect/Device/');
}

function legacyPreferenceKey(role) {
    const wmClass = /^appindicator-legacy:(.+):\d+$/.exec(role)?.[1].toLowerCase();
    return wmClass && wmClass !== 'null' && wmClass !== 'undefined'
        ? `appindicator-legacy:${wmClass}` : null;
}

export function trayPreferenceKey(role, indicator) {
    const notifier = indicator._indicator;
    const id = notifier?.id;
    if (!id)
        return legacyPreferenceKey(role) ?? role;
    // Some Electron versions use the same ID in every application.
    if (/^chrome_status_icon(?:_\d+)?$/.test(id)) {
        const app = notifier.preferenceAppId;
        return app ? `appindicator:${app}:${id}` : role;
    }
    return id;
}

export function trayLocation(preferences, {key, role}) {
    if (Object.hasOwn(preferences, key))
        return preferences[key];
    if (Object.hasOwn(preferences, role))
        return preferences[role];

    // Older versions saved XEmbed choices under a role containing the PID.
    if (legacyPreferenceKey(role)) {
        const previous = Object.keys(preferences).findLast(saved => legacyPreferenceKey(saved) === key);
        if (previous)
            return preferences[previous];
    }
    return 'menu';
}

export function readPreferences(text) {
    try {
        const data = JSON.parse(text);
        return Object.fromEntries(Object.entries(data).filter(([key, value]) =>
            key && ['menu', 'panel', 'hidden'].includes(value)));
    } catch {
        return {};
    }
}

export function topItems(quickSettings, section, castItem = null, gridItems = []) {
    const dontSleep = castItem?.visible && gridItems.find(item =>
        item.visible && item.has_style_class_name?.('infinity-dont-sleep-toggle'));
    return [
        ...(quickSettings._system?.quickSettingsItems ?? []),
        ...(quickSettings._volumeOutput?.quickSettingsItems ?? []),
        ...(quickSettings._volumeInput?.quickSettingsItems ?? []),
        section,
        ...(dontSleep ? [dontSleep] : []),
        ...(castItem ? [castItem] : []),
    ];
}
