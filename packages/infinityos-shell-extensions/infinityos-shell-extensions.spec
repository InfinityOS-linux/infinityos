Name:           infinityos-shell-extensions
Version:        1.0.0
Release:        %{?infinity_release}%{!?infinity_release:1}%{?dist}
Summary:        Versioned Infinity OS GNOME Shell extensions and desktop defaults
License:        GPL-3.0-only AND GPL-3.0-or-later AND GPL-2.0-only AND GPL-2.0-or-later AND BSD-2-Clause AND Apache-2.0 AND CC0-1.0
URL:            https://github.com/InfinityOS-linux/infinityos
BuildRequires:  gettext
Source0:        infinityos-shell-extensions-%{version}.tar.gz
BuildArch:      noarch
BuildRequires:  python3-gobject, librsvg2, bsdtar
Provides:       infinityos-phone-panel = 3
Requires:       gnome-shell >= 51
Requires:       gnome-shell < 52
Requires:       gpaste-ui >= 51.3
Requires:       glib2
Requires:       dconf
Requires:       python3-gobject
Requires:       python3-tomlkit
Requires:       python3-websockets >= 15
Requires:       pulseaudio-utils
Requires:       SDL3
# Install alongside GameHelper on the first desktop upgrade. Keep it removable.
Recommends:     infinity-game-launcher-beta(x86-64)
# Desktop web launchers and the app menu depend on these native packages.
Requires:       chromium
Requires:       flatseal
Requires:       polkit
Requires:       librsvg2
Requires:       gettext
Requires:       gnome-rounded-blur
Requires:       infinityos-fluxcast >= 0.3.3
Requires:       libnice-gstreamer1
Requires:       libsoup3
Requires:       libadwaita
Requires:       gtk4
Requires:       infinityos-fluxcast-desktop = 1

# Adopt the six Fedora extension directories so that only an Infinity OS RPM
# may update their code. The GPaste service remains Fedora-managed.
Provides:       gnome-shell-extension-gpaste = 51.3-1.fc45
Provides:       gnome-shell-extension-appindicator = 66-1.fc45
Provides:       gnome-shell-extension-blur-my-shell = 81-1.infinityos.fc45
Provides:       gnome-shell-extension-caffeine = 61-1.infinityos.fc45
Provides:       gnome-shell-extension-user-theme = 51.0-1.fc45
Provides:       gnome-shell-extension-vertical-workspaces = 51.5-1.infinityos.fc45
Obsoletes:      gnome-shell-extension-gpaste < 9999
Obsoletes:      gnome-shell-extension-appindicator < 9999
Obsoletes:      gnome-shell-extension-blur-my-shell < 9999
Obsoletes:      gnome-shell-extension-caffeine < 9999
Obsoletes:      gnome-shell-extension-user-theme < 9999
Obsoletes:      gnome-shell-extension-vertical-workspaces < 9999

%description
Ships the GNOME extensions and desktop defaults tested together for Infinity
OS 45. Fedora updates cannot replace an enabled extension independently of
the matching Infinity OS package release.

%prep
%setup -q

%build

%install
python3 infinity_icons.py usr usr/share/icons/InfinityIcons
rm usr/share/infinityos/kora-v2.0.6.tar.gz
cp -a usr etc %{buildroot}/
for catalog in po/*/*.po; do
    domain=$(basename "$(dirname "$catalog")")
    lang=$(basename "$catalog" .po)
    dir="%{buildroot}%{_datadir}/locale/$lang/LC_MESSAGES"
    mkdir -p "$dir"
    msgfmt --check-format "$catalog" -o "$dir/$domain.mo"
done
%find_lang infinityos-shell
%find_lang media-controller

%preun
# Restore the image loader only on removal. Upgrades keep a valid symlink.
if [ "$1" -eq 0 ]; then
    /usr/share/infinityos/zsh-runtime/channel restore || exit 1
fi

%posttrans
/usr/share/infinityos/zsh-runtime/channel enable || exit 1
/usr/libexec/infinityos-bin-label || :
glib-compile-schemas /usr/share/glib-2.0/schemas || :
for uuid in \
    raccoonlauncher@shimafallah.github.io \
    media-controller@infinityos.org \
    ding@rastersoft.com \
    wack-shell@rinzler69-wastaken.github.com \
    globalmenu@ShiroOSL.github.io \
    tilingshell@ferrarodomenico.com \
    dash2dock-animated@infinityos.org; do
    glib-compile-schemas "/usr/share/gnome-shell/extensions/$uuid/schemas" || :
done
# Older RPMs generated this cache without recording it in the file list.
retired_media=/usr/share/gnome-shell/extensions/nowplay@LalaloyXyz
if test -d "$retired_media" && ! test -e "$retired_media/metadata.json"; then
    rm -f "$retired_media/schemas/gschemas.compiled"
    rmdir "$retired_media/schemas" "$retired_media" 2>/dev/null || :
fi
dconf update || :
gtk-update-icon-cache -f -q /usr/share/icons/InfinityIcons || :
gtk-update-icon-cache -f -q /usr/share/icons/hicolor || :

%transfiletriggerin -- /usr/share/locale/en_GB/LC_MESSAGES
/usr/libexec/infinityos-bin-label || :

%files -f infinityos-shell.lang -f media-controller.lang
%config(noreplace) /etc/dnf/protected.d/infinityos-desktop.conf
%config(noreplace) /etc/mpv/scripts/infinity-chroma.lua
/usr/share/infinityos/zsh-runtime/
/usr/share/gnome-shell/extensions/launcher@infinityos.eu/
/usr/libexec/infinityos-game-overlay/
/usr/libexec/infinityos-share.py
/usr/share/infinityos/smoked-share.svg
/usr/libexec/infinityos-enable-desktop-additions
/usr/lib/systemd/user/org.gnome.Shell@user.service.d/55-infinityos-dock.conf
/usr/libexec/infinityos-theme-sync
/usr/bin/infinityos-firefox-theme
/usr/lib/systemd/user/infinityos-firefox-theme.service
/usr/lib/systemd/user/graphical-session-pre.target.wants/infinityos-firefox-theme.service
/usr/share/infinityos/firefox/compact/
/usr/libexec/infinityos-automount
/usr/libexec/infinityos-configure-automount
/usr/share/polkit-1/actions/org.infinityos.automount.policy
/usr/share/icons/InfinityOS-Modern-Ice/
/etc/xdg/autostart/infinityos-enable-desktop-additions.desktop
/etc/xdg/autostart/infinityos-automount.desktop
/usr/share/gnome-shell/extensions/infinity-security@infinityos.org/
/usr/share/gnome-shell/extensions/media-controller@infinityos.org/
/usr/share/gnome-shell/extensions/gsconnect-panel@infinityos.org/
/usr/share/gnome-shell/extensions/recent-windows@infinityos.org/
/usr/share/gnome-shell/extensions/raccoonlauncher@shimafallah.github.io/
/usr/bin/infinityos-shell-recover
/usr/libexec/infinityos-enable-global-menu
/etc/xdg/autostart/infinityos-enable-global-menu.desktop
/usr/libexec/infinityos-tint-system-icons
/usr/libexec/infinityos-bin-label
/usr/share/infinityos/build-revisions/infinityos-shell-extensions
/usr/share/infinityos/gnome-defaults
/usr/share/infinityos/settings-overlays/
/usr/share/infinityos/gsconnect-overlays/
/usr/share/infinityos/sushi-overlays/
/etc/environment.d/91-infinityos-settings.conf
/usr/share/infinityos/nvidia-preview.service
/usr/share/infinityos/blur-defaults
/usr/share/infinityos/gtk4-adaptive.css
/usr/share/infinityos/gtk4-menus.css
/usr/share/infinityos/folder-icons/
/usr/share/infinityos/bin.desktop
/usr/share/icons/InfinityIcons/
/usr/share/icons/hicolor/scalable/apps/infinity-gamehub.svg
/usr/share/icons/hicolor/scalable/apps/infinityos-logo.svg
/usr/share/icons/hicolor/scalable/apps/infinityos-panel-mark.svg
/usr/share/icons/hicolor/scalable/apps/infinityos-panel-mark-v2.svg
/usr/share/icons/hicolor/scalable/apps/infinityos-symbolic.svg
/usr/share/icons/hicolor/256x256/apps/infinityos-logo.png
/etc/dconf/db/local.d/00-infinityos
/etc/dconf/db/local.d/01-infinity-blur
/usr/share/gnome-shell/extensions/GPaste@gnome-shell-extensions.gnome.org/
/usr/share/gnome-shell/extensions/appindicatorsupport@rgcjonas.gmail.com/
/usr/share/gnome-shell/extensions/blur-my-shell@aunetx/
/usr/share/gnome-shell/extensions/caffeine@patapon.info/
/usr/share/gnome-shell/extensions/dash2dock-animated@infinityos.org/
/usr/share/gnome-shell/extensions/ding@rastersoft.com/
/usr/share/gnome-shell/extensions/globalmenu@ShiroOSL.github.io/
/usr/share/gnome-shell/extensions/tilingshell@ferrarodomenico.com/
/usr/share/gnome-shell/extensions/user-theme@gnome-shell-extensions.gcampax.github.com/
/usr/share/gnome-shell/extensions/vertical-workspaces@G-dH.github.com/
/usr/share/gnome-shell/extensions/wack-shell@rinzler69-wastaken.github.com/
/usr/share/gnome-shell/extensions/windowIsReady_Remover@nunofarruca@gmail.com/
/usr/share/themes/Orchis-Purple-*-Compact/gnome-shell/gnome-shell.css
/usr/share/themes/Orchis-Purple-*-Compact/gnome-shell/assets/toggle-on.svg
/usr/share/themes/Orchis-Purple-*-Compact/gnome-shell/assets/more-results.svg
/usr/share/themes/Orchis-Purple-*-Compact/gtk-2.0/gtkrc
/usr/share/themes/Orchis-Purple-*-Compact/gtk-3.0/gtk*.css
/usr/share/themes/Orchis-Purple-*-Compact/gtk-4.0/gtk*.css
/usr/share/glib-2.0/schemas/org.gnome.shell.extensions.appindicator.gschema.xml
/usr/share/glib-2.0/schemas/org.gnome.shell.extensions.blur-my-shell.gschema.xml
/usr/share/glib-2.0/schemas/org.gnome.shell.extensions.caffeine.gschema.xml
/usr/share/glib-2.0/schemas/org.gnome.shell.extensions.user-theme.gschema.xml
/usr/share/glib-2.0/schemas/org.gnome.shell.extensions.vertical-workspaces.gschema.xml
/usr/share/glib-2.0/schemas/org.infinityos.automount.gschema.xml
%license /usr/share/licenses/infinityos-shell-extensions/*

%changelog
* Sun Oct 18 2026 Infinity OS Contributors <noreply@infinityos.eu> - 1.0.0-1
- Adopt tested GNOME extension snapshots and desktop defaults
