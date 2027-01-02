// SPDX-License-Identifier: GPL-3.0-or-later

// Use the ID from the Flatpak export, including for secondary .desktop launchers.
// A command containing "flatpak" can also be a native tool or a wrapper.
export function flatpakId(info) {
    const id = info?.get_string?.('X-Flatpak');
    return id && id.length <= 255 && /^[A-Za-z_][\w]*(?:\.[A-Za-z_][\w]*)+\.[A-Za-z_][\w-]*$/.test(id)
        ? id : null;
}

const labels = {
    en: 'Set Permissions', pl: 'Ustaw uprawnienia', de: 'Berechtigungen festlegen',
    fr: 'Définir les permissions', es: 'Establecer permisos', it: 'Imposta autorizzazioni',
    pt: 'Definir permissões', nl: 'Rechten instellen', cs: 'Nastavit oprávnění',
    sk: 'Nastaviť oprávnenia', uk: 'Налаштувати дозволи', ru: 'Настроить разрешения',
    be: 'Наладзіць дазволы', sv: 'Ställ in behörigheter', da: 'Indstil tilladelser',
    nb: 'Angi tillatelser', nn: 'Vel løyve', no: 'Angi tillatelser', fi: 'Aseta käyttöoikeudet',
    is: 'Stilla heimildir', et: 'Määra õigused', lv: 'Iestatīt atļaujas', lt: 'Nustatyti leidimus',
    hu: 'Jogosultságok beállítása', ro: 'Setează permisiunile', bg: 'Задаване на разрешения',
    sr: 'Подеси дозволе', 'sr@latin': 'Podesi dozvole', hr: 'Postavi dozvole', bs: 'Postavi dozvole',
    sl: 'Nastavi dovoljenja', mk: 'Постави дозволи', sq: 'Cakto lejet', el: 'Ρύθμιση δικαιωμάτων',
    tr: 'İzinleri ayarla', ca: 'Estableix els permisos', eu: 'Ezarri baimenak', gl: 'Definir permisos',
    ar: 'تعيين الأذونات', he: 'הגדרת הרשאות', fa: 'تنظیم مجوزها', ur: 'اجازتیں مقرر کریں',
    hi: 'अनुमतियाँ सेट करें', bn: 'অনুমতি নির্ধারণ করুন', ta: 'அனுமதிகளை அமை',
    th: 'ตั้งค่าสิทธิ์', vi: 'Đặt quyền', id: 'Atur izin', ms: 'Tetapkan kebenaran',
    ja: '権限を設定', ko: '권한 설정', zh: '设置权限', zh_TW: '設定權限', zh_HK: '設定權限',
    ka: 'ნებართვების დაყენება', hy: 'Սահմանել թույլտվությունները', az: 'İcazələri təyin et',
    kk: 'Рұқсаттарды орнату', af: 'Stel toestemmings in', eo: 'Agordi permesojn',
};

export function permissionsLabel(languages) {
    for (const locale of languages) {
        const normalized = locale.replace(/\.[^@]*/, '').replaceAll('-', '_');
        const [name, modifier] = normalized.split('@');
        const language = name.split('_')[0];
        const label = labels[normalized] ?? labels[language + '@' + modifier] ?? labels[language];
        if (label)
            return label;
    }
    return labels.en;
}
