"""Locale, XKB layout, time zone and common country defaults for the installer."""
LANGUAGES = {
    'English (US)': ('en_US', 'us', 'America/New_York', 'US'),
    'Polski': ('pl_PL', 'pl', 'Europe/Warsaw', 'PL'),
    'English (UK)': ('en_GB', 'gb', 'Europe/London', 'GB'),
    'Deutsch': ('de_DE', 'de', 'Europe/Berlin', 'DE AT'),
    'Français': ('fr_FR', 'fr', 'Europe/Paris', 'FR'),
    'Español': ('es_ES', 'es', 'Europe/Madrid', 'ES'),
    'Italiano': ('it_IT', 'it', 'Europe/Rome', 'IT'),
    'Português (Brasil)': ('pt_BR', 'br', 'America/Sao_Paulo', 'BR'),
    'Português': ('pt_PT', 'pt', 'Europe/Lisbon', 'PT'),
    'Nederlands': ('nl_NL', 'us+intl', 'Europe/Amsterdam', 'NL'),
    'Čeština': ('cs_CZ', 'cz', 'Europe/Prague', 'CZ'),
    'Українська': ('uk_UA', 'ua', 'Europe/Kyiv', 'UA'),
    'Svenska': ('sv_SE', 'se', 'Europe/Stockholm', 'SE'),
    'Türkçe': ('tr_TR', 'tr', 'Europe/Istanbul', 'TR'),
    '日本語': ('ja_JP', 'jp', 'Asia/Tokyo', 'JP'),
}
KEYS = {'us':'English (US)', 'pl':'Polski (programisty)', 'gb':'English (UK)',
        'de':'Deutsch', 'fr':'Français', 'es':'Español', 'it':'Italiano',
        'br':'Português (Brasil)', 'pt':'Português', 'us+intl':'US International',
        'cz':'Čeština', 'ua':'Українська', 'se':'Svenska', 'tr':'Türkçe', 'jp':'日本語'}

def zones():
    with open('/usr/share/zoneinfo/zone.tab') as table:
        return {row.split()[2]:row.split()[0] for row in table if not row.startswith('#')}

def settings(lang, keyboard, zone, secondary):
    locale = LANGUAGES[lang][0]
    if keyboard not in KEYS or zone not in zones() or type(secondary) is not bool:
        raise ValueError('Invalid regional settings')
    extra = secondary and not locale.startswith('en_')
    sources = [keyboard]
    if extra and keyboard != 'us':
        sources.append('us')
    return [locale, zone, ','.join(sources), 'yes' if extra else 'no']
