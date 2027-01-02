Name:           infinity-terminal
%global debug_package %{nil}
%global _build_id_links none
Version:        1.4.0
Release:        %{?infinity_release}%{!?infinity_release:1}%{?dist}
Summary:        Infinity OS drop-down terminal based on Ghostty
License:        MIT AND GPL-3.0-or-later
URL:            https://github.com/InfinityOS-linux/infinityos
BuildRequires:  gettext
Source0:        infinity-terminal-%{version}.tar.gz
ExclusiveArch:  aarch64 x86_64
Requires:       python3
Requires:       python3-gobject
Requires:       libnotify
Requires:       zsh
Requires:       fastfetch
Requires:       gnome-shell >= 51
Requires:       gnome-shell < 52

%description
InfinityTerminal combines a patched Ghostty renderer with an Infinity OS
GNOME Shell controller and a persistent user service.

%prep
%setup -q

%build

%install
cp -a usr etc %{buildroot}/
for catalog in po/*/*.po; do
    domain=$(basename "$(dirname "$catalog")")
    lang=$(basename "$catalog" .po)
    dir="%{buildroot}%{_datadir}/locale/$lang/LC_MESSAGES"
    mkdir -p "$dir"
    msgfmt --check-format "$catalog" -o "$dir/$domain.mo"
done
%find_lang infinity-terminal

%posttrans
glib-compile-schemas /usr/share/gnome-shell/extensions/ghostty@infinityos.org/schemas || :

%files -f infinity-terminal.lang
%license /usr/share/licenses/infinity-terminal/GHOSTTY-LICENSE
%license /usr/share/licenses/infinity-terminal/KORA-LICENSE
/usr/share/infinityos/build-revisions/infinity-terminal
/usr/bin/infinity-terminal
/usr/bin/ghostty
/usr/libexec/infinityos/codex-launch
/usr/libexec/infinityos/terminal-tab
/usr/libexec/infinityos/ghostty
/usr/lib/systemd/user/ghostty.service
/usr/share/applications/com.infinityos.GhosTTY.desktop
/usr/share/applications/com.infinityos.GhosTTY.Script.desktop
/usr/share/mime/packages/infinity-terminal.xml
/usr/share/gnome-shell/extensions/ghostty@infinityos.org/
/usr/share/icons/hicolor/512x512/apps/com.infinityos.GhosTTY.png
/usr/share/icons/hicolor/scalable/apps/infinity-ai.svg
/usr/share/icons/hicolor/scalable/apps/infinity-claude.svg
/usr/share/icons/hicolor/scalable/apps/infinity-codex.svg
/usr/share/icons/hicolor/scalable/apps/infinity-yolo-red.svg
/usr/share/infinityos/ghostty/
/etc/xdg/fastfetch/config.jsonc
/etc/profile.d/50-infinity-terminal-keybindings.sh
/usr/share/ghostty/
/usr/share/terminfo/

%changelog
* Wed Dec 23 2026 Infinity OS Contributors <noreply@infinityos.eu> - 1.4.0-1
- Port the Infinity OS window, tab and shell integration to Ghostty 1.4.0

* Mon Oct 12 2026 Infinity OS Contributors <noreply@gitlab.com> - 1.3.1-1
- Initial package
