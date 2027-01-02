#!/usr/bin/env -S gjs -m
// SPDX-License-Identifier: GPL-3.0-or-later
// Run GTK in its own process, outside the Shell compositor.
import Adw from 'gi://Adw?version=1';
import Gdk from 'gi://Gdk?version=4.0';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Gtk from 'gi://Gtk?version=4.0';
import {desktopBuild} from './buildInfo.mjs';

const tr = text => GLib.dgettext('infinityos-shell', text);

const REPO = 'https://github.com/InfinityOS-linux/infinityos';
const HERE = Gio.File.new_for_uri(import.meta.url).get_parent();
const LOGO = '/usr/share/icons/hicolor/256x256/apps/infinityos-logo.png';
const PACKAGE = 'infinityos-shell-extensions';

function readFile(name) {
    try {
        return new TextDecoder().decode(GLib.file_get_contents(`/usr/share/infinityos/${name}`)[1]).trim();
    } catch {
        return '';
    }
}

function query(...argv) {
    try {
        const proc = Gio.Subprocess.new(argv, Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE);
        const [, output] = proc.communicate_utf8(null, null);
        return proc.get_successful() ? output.trim() : '';
    } catch {
        return '';
    }
}

function systemInfo() {
    const version = GLib.get_os_info('INFINITYOS_VERSION_ID') || '';
    const base = GLib.get_os_info('VERSION_ID');
    const revision = readFile(`build-revisions/${PACKAGE}`);
    const original = readFile('build-revision');
    const build = desktopBuild(query('rpm', '-q', '--qf', '%{RELEASE}', PACKAGE));
    const join = (...items) => items.filter(Boolean).join(' · ');
    const commit = sha => /^[0-9a-f]{40}$/.test(sha) ? `${REPO}/commit/${sha}` : null;
    return {
        version: version === '2.1' ? '2.1 Chroma' : version,
        build,
        rows: [
            ['Desktop build', join(build.number, build.channel && tr(build.channel)), `${REPO}/actions/workflows/publish-rpm.yml`],
            ['Desktop revision', revision.slice(0, 7), commit(revision)],
            ['GNOME Shell', query('gnome-shell', '--version').replace(/^GNOME Shell /, '')],
            ['System base', join(base && `Fedora ${base}`, query('uname', '-m'))],
            ['Linux kernel', query('uname', '-r').replace(/\.(x86_64|aarch64)$/, '')],
            ['Original image', join(readFile('image-release-version'), original.slice(0, 7)), commit(original)],
        ],
    };
}

const css = `
window.about {
    backdrop-filter: blur(30px);
    border-radius: 26px;
    background: radial-gradient(ellipse at 50% 20%, alpha(#a480ff,.28), transparent 56%),
                linear-gradient(150deg, alpha(#faf9ff,.97), alpha(#e1e6fa,.92));
    color: #242138;
    box-shadow: inset 0 0 0 1px alpha(white,.62);
}
.about .caption { font-size: 13px; font-weight: 650; }
.about .brand { font-size: 33px; font-weight: 800; letter-spacing: -1px; }
.about .release { font-size: 16px; font-weight: 550; }
.about .beta { background: alpha(#9456ef,.2); border-radius: 12px; padding: 2px 9px; font-size: 12px; font-weight: bold; }
.about .accent { color: #6930b3; }
.about .build { font-size: 13px; min-height: 23px; padding: 2px 9px; }
.about .social { font-size: 14px; padding: 10px 6px; border-radius: 13px; }
.about .discord { background-color: #7040d5; color: white; }
.about .discord:hover { background-color: #8653ed; }
.about .names { font-size: 14px; font-weight: 600; }
.about .detail { font-size: 13px; }
.about .detail button { padding: 2px 0; min-height: 18px; }
window.about.night {
    background: radial-gradient(ellipse at 50% 20%, alpha(#8755ff,.32), transparent 58%),
                linear-gradient(150deg, alpha(#24223e,.96), alpha(#111324,.92));
    color: #fbfaff;
    box-shadow: inset 0 0 0 1px alpha(white,.17);
}
.about.night .accent { color: #c9abff; }`;

const center = Gtk.Align.CENTER;
const label = (text, ...classes) => new Gtk.Label({label: text, css_classes: classes});
const box = (spacing, vertical = false) => new Gtk.Box({
    spacing, orientation: vertical ? Gtk.Orientation.VERTICAL : Gtk.Orientation.HORIZONTAL,
});

function link(window, title, uri, icon = null) {
    const button = new Gtk.Button({tooltip_text: uri, css_classes: icon ? ['social'] : ['flat', 'accent']});
    const content = box(7);
    content.halign = center;
    if (icon)
        content.append(icon);
    content.append(label(title));
    if (!icon)
        content.append(label('↗'));
    button.child = content;
    button.connect('clicked', () => new Gtk.UriLauncher({uri}).launch(window, null, (launcher, result) => {
        try {
            launcher.launch_finish(result);
        } catch (e) {
            if (!e.matches(Gtk.DialogError, Gtk.DialogError.DISMISSED)) {
                const alert = new Adw.AlertDialog({heading: tr('Cannot open link'), body: e.message});
                alert.add_response('close', tr('Close'));
                alert.present(window);
            }
        }
    }));
    return button;
}

function overview(window) {
    const page = box(0, true);
    page.valign = center;
    const buttons = box(10);
    buttons.homogeneous = true;
    const mark = name => Gtk.Image.new_from_gicon(new Gio.FileIcon({
        file: HERE.resolve_relative_path(`icons/infinity-${name}-symbolic.svg`),
    }));
    buttons.append(link(window, tr('Website'), 'https://infinityos.eu/', mark('website')));
    buttons.append(link(window, 'GitHub', REPO, mark('github')));
    const discord = link(window, 'Discord', 'https://discord.gg/QA8N3XKsH8', mark('discord'));
    discord.add_css_class('discord');
    buttons.append(discord);
    page.append(buttons);
    page.append(new Gtk.Separator({margin_top: 20, margin_bottom: 15}));
    const thanks = box(7);
    thanks.halign = center;
    const heart = label('♡', 'accent');
    thanks.append(heart);
    thanks.append(label(tr('Special thanks to:'), 'caption'));
    page.append(thanks);
    const names = label('matej_0042    ·    DEMON    ·    ќячќ۵s', 'names');
    names.selectable = true;
    names.margin_top = 8;
    page.append(names);
    return page;
}

function details(window, rows) {
    const page = box(4, true);
    page.add_css_class('detail');
    for (const [title, text, uri] of rows) {
        const row = box(12);
        const key = label(tr(title), 'dim-label');
        key.hexpand = true;
        key.xalign = 0;
        row.append(key);
        if (uri && text) {
            row.append(link(window, text, uri));
        } else {
            const value = label(text || tr('Unavailable'));
            value.selectable = true;
            row.append(value);
        }
        page.append(row);
    }
    return page;
}

function createWindow(application) {
    const info = systemInfo();
    const window = new Adw.ApplicationWindow({
        application, title: tr('About InfinityOS'), default_width: 452, resizable: false,
        css_classes: ['about'],
    });
    const updateStyle = () => {
        if (application.style_manager.dark)
            window.add_css_class('night');
        else
            window.remove_css_class('night');
    };
    updateStyle();
    const id = application.style_manager.connect('notify::dark', updateStyle);
    window.connect('close-request', () => {
        application.style_manager.disconnect(id);
        return false;
    });
    const main = box(0, true);
    window.content = main;
    const header = new Gtk.CenterBox({margin_top: 8, margin_end: 10, margin_start: 10});
    header.center_widget = label(window.title, 'caption');
    const close = new Gtk.Button({icon_name: 'window-close-symbolic', tooltip_text: tr('Close'),
        css_classes: ['flat', 'circular']});
    close.connect('clicked', () => window.close());
    header.end_widget = close;
    main.append(new Gtk.WindowHandle({child: header}));
    const keys = new Gtk.EventControllerKey();
    keys.connect('key-pressed', (_controller, key) => {
        if (key !== Gdk.KEY_Escape)
            return false;
        window.close();
        return true;
    });
    window.add_controller(keys);
    const glow = new Gtk.Overlay({height_request: 108});
    const logo = new Gtk.Image({file: LOGO, pixel_size: 184, valign: center, halign: center});
    glow.add_overlay(logo);
    glow.set_clip_overlay(logo, true);
    main.append(glow);
    main.append(label('InfinityOS', 'brand'));
    const release = box(8);
    release.halign = center;
    release.margin_top = 4;
    release.append(label(info.version, 'release'));
    if (info.build.channel === 'Beta')
        release.append(label('Beta', 'beta', 'accent'));
    main.append(release);
    const build = new Gtk.Button({halign: center, margin_top: 5, css_classes: ['flat', 'build']});
    const title = box(4);
    title.append(label(info.build.number ? tr('Build {number}').replace('{number}', info.build.number) : tr('Build details')));
    const arrow = Gtk.Image.new_from_icon_name('go-next-symbolic');
    arrow.pixel_size = 12;
    title.append(arrow);
    build.child = title;
    main.append(build);
    const pages = new Gtk.Stack({margin_start: 28, margin_end: 28, margin_top: 14, margin_bottom: 26,
        transition_type: Gtk.StackTransitionType.CROSSFADE, vhomogeneous: false});
    pages.add_named(overview(window), 'overview');
    pages.add_named(details(window, info.rows), 'details');
    build.connect('clicked', () => {
        const expand = pages.visible_child_name === 'overview';
        arrow.icon_name = expand ? 'go-down-symbolic' : 'go-next-symbolic';
        pages.visible_child_name = expand ? 'details' : 'overview';
    });
    main.append(pages);
    return window;
}

const app = new Adw.Application({application_id: 'org.infinityos.About'});
app.connect('startup', () => {
    const provider = new Gtk.CssProvider();
    provider.load_from_string(css);
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION);
});
app.connect('activate', () => (app.active_window ?? createWindow(app)).present());
app.run([]);
