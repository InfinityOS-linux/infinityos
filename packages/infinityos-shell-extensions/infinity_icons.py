#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build a self-contained InfinityIcons theme from the pinned Kora source."""
import argparse
import xml.etree.ElementTree as ET
import runpy
import shutil
import subprocess
import tempfile
from pathlib import Path

# Symbols use a common 26-unit grid centred at the origin.
MARKS = {
    'plain': '',
    'home': 'M-13 0 -2 -10Q0 -12 2 -10L13 0M-10 -2V9Q-10 11 -8 11H-3V4Q-3 3 -2 3H2Q3 3 3 4V11H8Q10 11 10 9V-2',
    'data': 'M-11 -7C-11 -13 11 -13 11 -7S-11 -1 -11 -7V7C-11 13 11 13 11 7V-7M-11 0C-11 6 11 6 11 0',
    'ramdrive': 'M2 -13 -10 2H-1L-3 13 10 -3H1Z',
    'saved': 'M-8 11V-9Q-8 -11 -6 -11H6Q8 -11 8 -9V11L0 5.5Z',
    'documents': 'M-9 -12H3L10 -5V12H-9ZM3 -12V-5H10M-4 1H5M-4 6H2',
    'download': 'M0 -12V5M-7 -2 0 5 7 -2M-11 6V11H11V6',
    'upload': 'M0 5V-12M-7 -5 0 -12 7 -5M-11 6V11H11V6',
    'desktop': 'M-12 -10H12V6H-12ZM0 6V11M-6 11H6',
    'music': 'M-6 6V-8L11 -12V2M-6 -3 11 -7M-6 6a4.5 4 0 1 1-9 0 4.5 4 0 1 1 9 0M11 2a4.5 4 0 1 1-9 0 4.5 4 0 1 1 9 0',
    'pictures': 'M-12 -10H12V10H-12ZM-12 6 -5 -1 0 4 5 -1 12 6M4 -5H4.4',
    'videos': 'M-13 -9H4V9H-13ZM4 -2 13 -7V7L4 2',
    'projects': 'M-12 -7H12V10H-12ZM-5 -7V-11H5V-7M-12 0H12M0 -1V3',
    'publicshare': 'M-6 3a6 6 0 1 0 0 -12 6 6 0 1 0 0 12M-15 11Q-14 3 -6 3T3 11M5 -9Q14 -4 5 2M8 4Q13 5 14 11',
    'templates': 'M-12 -11H12V11H-12ZM-12 -4H12M-4 -4V11',
    'network': 'M-5 -11H5V-4H-5ZM0 -4V1M-9 5V1H9V5M-13 5H-5V12H-13ZM5 5H13V12H5Z',
    'remote': 'M-13 -9H13V9H-13ZM-7 -3 -3 0 -7 3M2 4H7',
    'cloud': 'M-8 8C-16 8 -17 -3 -9 -4C-6 -15 9 -12 9 -3C17 -2 15 8 9 8Z',
    'development': 'M-7 -7 -14 0 -7 7M7 -7 14 0 7 7M3 -11 -3 11',
    'git': 'M-7 -6a3 3 0 1 0 0 -6 3 3 0 1 0 0 6V6M-7 12a3 3 0 1 0 0 -6 3 3 0 1 0 0 6M-7 4Q7 4 7 -5M7 -5a3 3 0 1 0 0 -6 3 3 0 1 0 0 6',
    'favorites': 'M0 -13 4 -5 13 -4 6 3 8 12 0 7 -8 12 -6 3 -13 -4 -4 -5Z',
    'locked': 'M-10 -2H10V12H-10ZM-6 -2V-6A6 6 0 0 1 6 -6V-2M0 4V6',
    'unlocked': 'M-10 -2H10V12H-10ZM-6 -2V-6A6 6 0 0 1 6 -6M0 4V6',
    'mail': 'M-13 -9H13V9H-13ZM-13 -9 0 1 13 -9',
    'books': 'M-12 -9Q-6 -12 0 -8Q6 -12 12 -9V10Q6 7 0 11Q-6 7 -12 10ZM0 -8V11',
    'games': 'M-6 -8H6Q12 -8 14 7Q14 13 6 5H-6Q-14 13 -14 7Q-12 -8 -6 -8ZM-8 -1H-2M-5 -4V2M5 0H5.3M8 -3H8.3',
    'recent': 'M0 -12A12 12 0 1 1 0 12 12 12 0 1 1 0 -12M0 -7V0L5 3',
    'backup': 'M-12 -4A12 12 0 1 1 -11 6M-13 -11V-3H-5M0 -6V0L5 3',
    'sync': 'M-11 -4Q-3 -18 11 -6M11 -12V-5H4M11 4Q3 18 -11 6M-11 12V5H-4',
    'saved-search': 'M-2 -12A10 10 0 1 1 -2 8 10 10 0 1 1 -2 -12M5 5L12 12',
    'add': 'M0 -11V11M-11 0H11',
    'important': 'M0 -12V3M0 10V11',
    'applications': 'M-11 -11H-3V-3H-11ZM3 -11H11V-3H3ZM-11 3H-3V11H-11ZM3 3H11V11H3Z',
    'print': 'M-8 -4V-11H8V-4M-8 6H-13V-4H13V6H8M-8 2H8V12H-8Z',
    'tar': 'M-12 -11H12V-5H-12ZM-10 -5V11H10V-5M-3 1H3',
    'cd': 'M0 -12A12 12 0 1 1 0 12 12 12 0 1 1 0 -12M0 -3A3 3 0 1 1 0 3 3 3 0 1 1 0 -3',
    'cube': 'M0 -13 12 -6V6L0 13 -12 6V-6ZM-12 -6 0 1 12 -6M0 1V13',
    'root': 'M-5 -11H5M0 -11V11M-5 11H5M-10 -5H10M-10 5H10',
    'system': 'M-9 -9H9V9H-9ZM-3 -3H3V3H-3ZM-4 -9V-13M4 -9V-13M9 -4H13M9 4H13M4 9V13M-4 9V13M-9 4H-13M-9 -4H-13',
    'wine': 'M-9 -12H9Q12 2 0 3Q-12 2 -9 -12ZM-9 -6H9M0 3V12M-6 12H6',
    'infinity': 'M0 0C-18 -26 -18 26 0 0S18 26 0 0Z',
    'text': 'M-10 -8H10M-10 0H10M-10 8H3',
    'android': 'M-12 6A12 12 0 0 1 12 6ZM-7 -4 -10 -10M7 -4 10 -10M-5 1H-4.9M5 1H5.1',
    'java': 'M-10 -2H7V4Q7 11 -2 11Q-10 11 -10 4ZM7 0Q17 0 8 6M-4 -6Q-7 -9 -4 -12M2 -6Q-1 -9 2 -12',
}
GROUPS = {
    'home': 'home2', 'publicshare': 'image-people people users shared public',
    'saved': 'bookmark bookmarks saved-files', 'data': 'my-data database',
    'locked': 'private encrypted ecrypted', 'unlocked': 'decrypted',
    'development': 'html code script go', 'git': 'github gitlab',
    'network': 'share server', 'remote': 'remote-ftp remote-ssh remote-apf remote-nfs remote-smb',
    'cloud': 'CloudStation copy-cloud dropbox gdrive google-drive mail-cloud mega megasync meocloud nextcloud onedrive owncloud pcloud synology yandex-disk',
    'pictures': 'image images picture photos', 'videos': 'video video-alt movies',
    'music': 'audio sound', 'games': 'steam', 'cd': 'disc optical', 'templates': 'template',
    'sync': 'syncthing', 'system': 'linux kde gnome config settings', 'applications': 'apps',
    'cube': 'vbox 3dprint snap', 'recent': 'temp activities', 'infinity': 'arduino',
    'tar': 'archive compressed', 'download': 'downloads torrent', 'text': 'txt',
    'projects': 'work', 'favorites': 'starred', 'documents': 'docs', 'add': 'new',
    'plain': 'visiting drag-accept',
}
COLORS = dict(black='#515363', blue='#689dea', brown='#bb907e', cyan='#60c1cf',
              green='#65b594', grey='#9b9eaa', magenta='#d981b6', orange='#ed9b63',
              red='#e37683', violet='#ae8dec', yellow='#ebc16b')
SYMBOLS = {name: key for key, names in GROUPS.items() for name in names.split()}
SYMBOLS.update({key: key for key in MARKS})
SYMBOLS.update(dict.fromkeys(COLORS, 'plain'))


def gradient(name, colors, x=0, y=1):
    stops = ''.join(f'<stop offset="{i/(len(colors)-1):.4g}" stop-color="{color}"/>'
                    for i, color in enumerate(colors))
    return f'<linearGradient id="{name}" x2="{x}" y2="{y}">{stops}</linearGradient>'


FRONT = gradient('front', ['#a09fb7', '#7e7e94', '#6e6887', '#776b98'], .68, .94)
RIM = gradient('rim', ['#d1cfe5', '#9090a8', '#777091'], .18, 1)
GLOW = ('<radialGradient id="glow" cx=".94" cy="1.16" r=".83">'
        '<stop stop-color="#a79aca" stop-opacity=".5"/>'
        '<stop offset="1" stop-color="#b7a0ec" stop-opacity="0"/></radialGradient>')
SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'


def folder(key, opened=False):
    accent = COLORS.get(key, '#b7a0ec')
    mark = MARKS[SYMBOLS[key]]
    tab = gradient('tab', [accent, '#826da9' if key not in COLORS else accent], .85, .44)
    front = FRONT if key not in COLORS else gradient('front', ['#9699a8', accent, '#4b4c5c'], .58, 1)
    lift = 1 if opened else 0
    face = '<rect x="5" y="21" width="54" height="35" rx="6"'
    return f'''{SVG}
  <defs>{front}{tab}{RIM}{GLOW}</defs>
  <path d="M5 50V17Q5 11 11 11H22C26 11 26 17 30 17H53Q59 17 59 23V50Q59 56 53 56H11Q5 56 5 50Z" fill="url(#tab)"/>
  <rect x="5" y="18" width="54" height="37" rx="5" fill="#504e60"/>
  <rect x="10" y="{19-11*lift}" width="43" height="30" rx="3" fill="{accent}" transform="rotate({-6*lift} 32 51)"/>
  <g transform="rotate({5*lift} 32 51) translate(0 {-12*lift})">
    <rect x="12" y="20" width="41" height="31" rx="3" fill="#f7f6fe"/>
    <path d="M17 25H29M17 28H41" fill="none" stroke="#aeafbf" stroke-linecap="round" stroke-width="1.3"/>
  </g>
  <g transform="translate(32 56) scale({1+.052*lift} {1-.225*lift}) translate(-32 -56)">
    {face} fill="url(#front)" stroke="url(#rim)" stroke-width=".55"/>
    {face} fill="url(#glow)"/>
    <path transform="translate(32 38.5) scale(.575)" d="{mark}" fill="none" stroke="#faf9ff" stroke-width="3.15" stroke-linejoin="round" stroke-linecap="round"/>
  </g>
</svg>
'''


def dock_downloads():
    """Split the regular Downloads artwork so the fan can pass behind its cover."""
    ET.register_namespace('', 'http://www.w3.org/2000/svg')
    icon = ET.fromstring(folder('download'))
    cover = icon[-1]
    cover.set('id', 'cover')
    back = ET.Element('g', id='back')
    for child in list(icon)[1:-1]:
        icon.remove(child)
        back.append(child)
    icon.insert(1, back)
    return ET.tostring(icon, encoding='unicode') + '\n'


def drive():
    return f'''{SVG}
  <defs>{FRONT}{RIM}{GLOW}</defs>
  <rect x="6" y="9" width="52" height="47" rx="8" fill="#4a485a" stroke="url(#rim)"/>
  <rect x="6" y="9" width="52" height="35" rx="8" fill="url(#front)" stroke="url(#rim)" stroke-width=".7"/>
  <rect x="6" y="9" width="52" height="35" rx="8" fill="url(#glow)"/>
  <circle cx="31" cy="26.5" r="11" fill="none" stroke="#f8f6ff" stroke-width="2"/>
  <circle cx="31" cy="26.5" r="3" fill="#f8f6ff"/>
  <path d="M45 35L36 30M14 50H28" stroke="#d3c4f6" stroke-width="2.4" stroke-linecap="round"/>
  <circle cx="50" cy="50" r="2" fill="#d3c4f6"/>
</svg>
'''


# Desktop launchers and the smaller InfinityApps navigation symbols share
# the same light source and optical centre. Preserve vendor catalog logos.
APP_MARKS = {
    'infinity-setup': 'M-12 -11H-3V-2H-12ZM-12 3H-3V12H-12ZM3 3H12V12H3Z',
    'infinity-config': 'M-13 -7H-8M0 -7H13M-8 -7a4 4 0 1 1 8 0 4 4 0 1 1 -8 0M-13 7H0M8 7H13M0 7a4 4 0 1 1 8 0 4 4 0 1 1 -8 0',
    'infinity-clamav': 'M0 -13Q5 -10 11 -9V-2Q11 8 0 13Q-11 8 -11 -2V-9Q-5 -10 0 -13ZM-5 0 -1 4 6 -4',
    'infinity-yara': 'M-12 -5V-12H-5M5 -12H12V-5M12 5V12H5M-5 12H-12V5M-7 0H7M0 -6V6',
    'org.infinityos.Updater': 'M0 -13A13 13 0 1 1 0 13 13 13 0 1 1 0 -13ZM0 -6V6M-5.5 .5 0 6 5.5 .5',
    'com.infinityos.GhosTTY': 'M-12 -9 -3 0 -12 9M1 9H12',
    'org.infinityos.Welcome': MARKS['infinity'],
    'proview': 'M-14 0Q0 -20 14 0Q0 20 -14 0ZM-4 0a4 4 0 1 0 8 0 4 4 0 1 0 -8 0',
    'infinity-installer': MARKS['download'],
    'org.infinityos.AndroidPhoneConnect': 'M-7 -12H7V12H-7ZM-1 8H1M-12 -5Q-14 0 -12 5M12 -5Q14 0 12 5',
}
NAV_MARKS = {
    'folder': 'M-13 10V-10H-4L0 -6H13V10Z',
    'system-search': MARKS['saved-search'],
    'preferences-system': APP_MARKS['infinity-config'],
    'computer': 'M-12 -10H3V7H-12ZM-5 7V11M-9 11H-1M7 -4H14V11H7Z',
    'applications-multimedia': 'M-8 -12 12 0 -8 12Z',
    'applications-games': MARKS['games'],
    'video-display': MARKS['desktop'],
    'applications-graphics': 'M-11 11 -8 2 6 -12 12 -6 -2 8ZM3 -9 9 -3M-8 2 -2 8',
    'applications-office': MARKS['documents'],
    'applications-development': MARKS['development'],
    'utilities-terminal': 'M0 -13Q2 -2 12 0Q2 2 0 13Q-2 2 -12 0Q-2 -2 0 -13Z',
}


def launcher(name, mark, compact=False):
    if name == 'infinity-config' and not compact:
        return Path(__file__).with_name('infinity-config.svg').read_text()
    motif = ('<rect x="2.5" y="-12" width="10" height="10" rx="2.3" transform="rotate(18 7.5 -7)" '
             'fill="#ddd0ff" stroke="none"/>') if name == 'infinity-setup' else ''
    x, w, radius = (2, 60, 16) if compact else (5, 54, 14)
    tile = f'<rect x="{x}" y="{x}" width="{w}" height="{w}" rx="{radius}"'
    return f'''{SVG}
  <defs>{FRONT}{RIM}{GLOW}</defs>
  {tile} transform="translate(0 1.4)" fill="#47455b"/>
  {tile} fill="url(#front)" stroke="url(#rim)" stroke-width=".75"/>
  {tile} fill="url(#glow)"/>
  <g transform="translate(32 32) scale({1.55 if compact else 1.22})" fill="none" stroke="#fcfbff" stroke-width="{3.3 if compact else 2.45}" stroke-linejoin="round" stroke-linecap="round">
    <path d="{mark}"/>
    {motif}
  </g>
</svg>
'''


def launchers(destination):
    for name, mark in APP_MARKS.items():
        write(destination / (name + '.svg'), launcher(name, mark))
    for alias, name in [('org.infinityos.Setup', 'infinity-setup'), ('org.infinityos.Launcher', 'infinity-setup'),
                        ('infinity-launcher', 'infinity-setup'), ('org.infinityos.Config', 'infinity-config'),
                        ('org.infinityos.ClamAV', 'infinity-clamav'), ('org.infinityos.Yara', 'infinity-yara'),
                        ('org.infinityos.Proview', 'proview'), ('com.infinityos.GhosTTY.Script', 'com.infinityos.GhosTTY')]:
        write(destination / (alias + '.svg'), launcher(name, APP_MARKS[name]))
    for name, mark in NAV_MARKS.items():
        write(destination / ('infinityapps-' + name + '.svg'), launcher(name, mark, True))


def export_package_icons(repo):
    """Refresh the absolute PNG launchers owned by the individual RPMs."""
    import cairo
    import gi
    gi.require_version('Rsvg', '2.0')
    from gi.repository import Rsvg
    for name, package in [('infinity-setup', 'infinity-setup'), ('infinity-config', 'infinity-config'),
                          ('infinity-clamav', 'infinity-config'), ('infinity-yara', 'infinity-config'),
                          ('com.infinityos.GhosTTY', 'infinity-terminal'), ('org.infinityos.Updater', 'infinity-updater')]:
        share = repo / 'packages' / package / 'root/usr/share'
        directory = share / ('infinityos/launcher-icons' if package == 'infinity-setup' else 'icons/hicolor/512x512/apps')
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 512, 512)
        handle = Rsvg.Handle.new_from_data(launcher(name, APP_MARKS[name]).encode())
        box = Rsvg.Rectangle()
        box.width = box.height = 512
        handle.render_document(cairo.Context(surface), box)
        surface.write_to_png(str(directory / (name + '.png')))


def write(path, content):
    # Break upstream aliases before writing a newly independent design.
    if path.is_symlink():
        path.unlink()
    path.write_text(content)
    path.chmod(0o644)


def core(destination):
    for name in ['user-home', 'user-desktop', 'folder', 'folder-download', 'folder-documents',
                 'folder-publicshare', 'folder-music', 'folder-pictures', 'folder-projects',
                 'folder-templates', 'folder-videos', 'folder-my-data', 'folder-ramdrive',
                 'folder-saved-files']:
        key = name.split('-', 1)[1] if '-' in name else 'plain'
        write(destination / (name + '.svg'), folder(key))
        if (destination / (name + '-open.svg')).exists():
            write(destination / (name + '-open.svg'), folder(key, True))
    for key in ('download', 'documents'):
        write(destination / f'folder-{key}-dock.svg', folder(key))
    write(destination / 'drive-dock.svg', drive())


def build(usr, output):
    import gi
    gi.require_version('Rsvg', '2.0')
    source = usr / 'share/infinityos'
    archive = source / 'kora-v2.0.6.tar.gz'
    legacy = runpy.run_path(str(usr / 'libexec/infinityos-tint-system-icons'))
    output.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        subprocess.run(['bsdtar', '-xzf', archive, '-C', tmp, '--strip-components=1',
                        'kora-2.0.6/kora/', 'kora-2.0.6/LICENSE'], check=True)
        theme = Path(tmp) / 'kora'
        (theme / 'icon-theme.cache').unlink(missing_ok=True)
        (theme / 'create-new-icon-theme.cache.sh').unlink(missing_ok=True)
        shutil.copyfile(Path(tmp) / 'LICENSE', theme / 'COPYING')
        write(theme / 'AUTHORS', 'InfinityIcons by InfinityOS, based on Kora 2.0.6 by bikass and contributors.\n'
              'https://github.com/bikass/kora (GPL-3.0)\nModified artwork, palette and aliases by InfinityOS.\n')
        index = (theme / 'index.theme').read_text().replace('Name=Kora', 'Name=InfinityIcons')
        index = index.replace('Comment=Kora icon theme for GNU/Linux', 'Comment=Graphite and lilac desktop icons for InfinityOS')
        write(theme / 'index.theme', index.replace('Inherits=breeze,hicolor', 'Inherits=Adwaita,hicolor'))
        # Keep app identities and true monochrome symbolic masks intact. Retain
        # light/dark separation in multicolour system icons, including opacity.
        def graphite(match):
            raw = match['value']
            if not raw.startswith('#'):
                return match.group()
            digits = raw[1:]
            if len(digits) in (3, 4):
                digits = ''.join(c * 2 for c in digits)
            r, g, b = [int(digits[i:i+2], 16) for i in (0, 2, 4)]
            light = (.27*r + .57*g + .16*b) / 255
            if max(r, g, b) - min(r, g, b) < 12:
                return match['property'] + '#' + digits
            scale = min(1, light * 1.13)
            color = ''.join(f'{round(a + (b-a)*scale):02x}' for a, b in zip((44, 44, 57), (211, 205, 241)))
            return match['property'] + '#' + color + digits[6:]

        for section in legacy['SECTIONS']:
            for icon in (theme / section).rglob('*.svg'):
                if icon.is_symlink() or icon.name.endswith('-symbolic.svg'):
                    continue
                svg = legacy['COLOR'].sub(graphite, icon.read_text())
                if section == 'mimetypes' and icon.parent.name == 'scalable':
                    svg = legacy['white_file_glyphs'](svg).replace('#443456', '#393747')
                write(icon, svg)
        launchers(theme / 'apps/scalable')
        places = theme / 'places/scalable'
        write(places / 'infinityos-ramdrive.svg', folder('ramdrive'))
        for key in SYMBOLS:
            name = 'folder' if key == 'plain' else 'folder-' + key
            write(places / (name + '.svg'), folder(key, key in ('visiting', 'drag-accept')))
            write(places / (name + '-open.svg'), folder(key, True))
        for filename, key in [('user-home','home'), ('user-desktop','desktop'), ('user-share','publicshare')]:
            write(places / (filename + '.svg'), folder(key))
            write(places / (filename + '-open.svg'), folder(key, True))
        write(places / 'user-home-drag-accept.svg', folder('home', True))
        core(places)
        for name in ('org.gnome.Nautilus', 'file-manager', 'nautilus', 'system-file-manager'):
            write(theme / 'apps/scalable' / (name + '.svg'), folder('plain'))
        for name in ('drive-harddisk', 'drive-harddisk-system', 'drive-harddisk-root', 'drive-harddisk-gnome'):
            write(theme / 'devices/scalable' / (name + '.svg'), drive())
        bin_svg = (usr / 'share/gnome-shell/extensions/ding@rastersoft.com/bin.svg').read_text()
        ET.register_namespace('', 'http://www.w3.org/2000/svg')
        bin_tree = ET.fromstring(bin_svg)
        bin_tree.remove(bin_tree.find("./*[@id='contents']"))
        hinge = bin_tree.find("./*[@id='hinge']")
        del hinge.attrib['transform']
        empty = ET.tostring(bin_tree, encoding='unicode')
        hinge.set('transform', 'translate(5 -5) rotate(30 89 36)')
        opened = ET.tostring(bin_tree, encoding='unicode')
        for directory in (places, theme / 'status/scalable'):
            write(directory / 'user-trash.svg', empty)
            write(directory / 'user-trash-full.svg', bin_svg)
        for name in ('trash', 'trash-empty', 'user-trash-empty'):
            write(places / (name + '.svg'), empty)
        write(places / 'trash-full.svg', bin_svg)
        write(places / 'user-trash-open.svg', opened)
        for file in theme.rglob('*'):
            if file.is_symlink():
                if not file.resolve(strict=True).is_relative_to(theme):
                    raise ValueError(f'External link: {file}')
            else:
                file.chmod(0o755 if file.is_dir() else 0o644)
        theme.chmod(0o755)
        theme.rename(output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('usr', type=Path)
    parser.add_argument('output', type=Path, nargs='?')
    args = parser.parse_args()
    if args.output:
        build(args.usr, args.output)
    else:
        core(args.usr / 'share/infinityos/folder-icons')
        write(args.usr / 'share/icons/hicolor/scalable/places/infinityos-ramdrive.svg', folder('ramdrive'))
        dock = args.usr / 'share/gnome-shell/extensions/dash2dock-animated@infinityos.org'
        write(dock / 'apps/downloads.svg', dock_downloads())
        export_package_icons(args.usr.parent.parent)
