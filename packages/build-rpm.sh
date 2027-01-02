#!/usr/bin/env bash
set -euo pipefail

package=${1:?Usage: packages/build-rpm.sh infinity-config|infinity-setup|infinity-terminal|infinity-updater|infinityos-fluxcast|infinityos-repos|infinityos-wallpapers|infinityos-ramdrive|infinityos-shell-extensions}
case "$package" in
  infinity-config) version=1.0.0 ;;
  infinity-setup) version=1.1.1 ;;
  infinity-terminal) version=1.4.0 ;;
  infinity-updater) version=1.1.4 ;;
  infinityos-fluxcast) version=0.3.3 ;;
  infinityos-repos) version=1.0.0 ;;
  infinityos-wallpapers) version=1.3.0 ;;
  infinityos-ramdrive) version=1.1.0 ;;
  infinityos-shell-extensions) version=1.0.0 ;;
  *) echo "Unknown package: $package" >&2; exit 2 ;;
esac

repo=$(cd "$(dirname "$0")/.." && pwd)
revision=$("$repo/scripts/infinityos-source-revision" "$repo")
work=${INFINITY_PACKAGE_WORK_DIR:-"$repo/.build/rpm/$package"}
rm -rf "$work"
mkdir -p "$work/source/$package-$version" "$work/rpmbuild/SOURCES" "$work/rpmbuild/RPMS"
if [[ -d "$repo/packages/$package/root" ]]; then
  cp -a "$repo/packages/$package/root/." "$work/source/$package-$version/"
fi
if [[ -d "$repo/packages/$package/po" ]]; then
  cp -a "$repo/packages/$package/po" "$work/source/$package-$version/"
fi
if [[ "$package" == infinity-terminal ]]; then
  extensions=usr/share/gnome-shell/extensions
  install -m 0644 "$repo/packages/infinity-updater/root/$extensions/infinity-updater@infinityos.org/panel-backdrop.js" \
    "$work/source/$package-$version/$extensions/ghostty@infinityos.org/panel-backdrop.js"
fi
install -d "$work/source/$package-$version/usr/share/infinityos/build-revisions"
printf '%s\n' "$revision" > "$work/source/$package-$version/usr/share/infinityos/build-revisions/$package"

if [[ "$package" == infinity-config ]]; then
  install -d "$work/source/$package-$version/usr/share/licenses/infinity-config"
  install -m 0644 "$repo/COPYING" \
    "$work/source/$package-$version/usr/share/licenses/infinity-config/COPYING"
elif [[ "$package" == infinity-updater ]]; then
  hook=usr/lib/kernel/install.d/96-infinityos-esp.install
  install -Dm 0755 "$repo/root/$hook" "$work/source/$package-$version/$hook"
  theme=usr/share/plymouth/themes/infinityos
  install -Dm 0644 -t "$work/source/$package-$version/$theme" \
    "$repo/root/$theme/infinityos.script" "$repo/root/$theme"/boot-*.png
  install -d "$work/source/$package-$version/usr/libexec" "$work/source/$package-$version/usr/lib/systemd/system"
  install -m 0755 "$repo"/root/usr/libexec/infinityos-backups-* "$work/source/$package-$version/usr/libexec/"
  install -m 0644 "$repo"/root/usr/lib/systemd/system/infinityos-backups* "$work/source/$package-$version/usr/lib/systemd/system/"
  install -m 0755 "$repo/root/usr/libexec/infinityos-snapper-setup" "$work/source/$package-$version/usr/libexec/"
  install -m 0644 "$repo/root/usr/lib/systemd/system/infinityos-snapper-setup.service" "$work/source/$package-$version/usr/lib/systemd/system/"
  install -Dm 0644 "$repo/root/usr/lib/systemd/system-preset/00-infinityos-backups.preset" \
    "$work/source/$package-$version/usr/lib/systemd/system-preset/00-infinityos-backups.preset"
  install -d "$work/source/$package-$version/usr/share/licenses/infinity-updater"
  install -m 0644 "$repo/COPYING" \
    "$work/source/$package-$version/usr/share/licenses/infinity-updater/COPYING"
elif [[ "$package" == infinityos-fluxcast ]]; then
  bash "$repo/packages/$package/stage.sh" "$work" "$work/source/$package-$version" "$version"
elif [[ "$package" == infinityos-wallpapers ]]; then
  install -d "$work/source/$package-$version/usr/share/backgrounds/infinityos" \
    "$work/source/$package-$version/usr/share/gnome-background-properties" \
    "$work/source/$package-$version/usr/share/licenses/infinityos-wallpapers" \
    "$work/source/$package-$version/usr/libexec" \
    "$work/source/$package-$version/etc/dconf/db/gdm.d"
  cp -a "$repo/root/usr/share/backgrounds/infinityos/." \
    "$work/source/$package-$version/usr/share/backgrounds/infinityos/"
  install -Dm 0644 "$repo/root/usr/share/infinityos/login-logo.svg" \
    "$work/source/$package-$version/usr/share/infinityos/login-logo.svg"
  install -m 0644 "$repo/root/etc/dconf/db/gdm.d/00-infinityos" \
    "$work/source/$package-$version/etc/dconf/db/gdm.d/00-infinityos"
  install -m 0755 "$repo/root/usr/libexec/infinityos-wallpaper-pack" "$work/source/$package-$version/usr/libexec/"
  install -m 0755 "$repo/root/usr/libexec/infinityos-style-gdm" \
    "$work/source/$package-$version/usr/libexec/infinityos-style-gdm"
  install -m 0644 "$repo/root/usr/share/infinityos/background-catalog.xml" \
    "$work/source/$package-$version/usr/share/gnome-background-properties/00-infinityos.xml"
  install -m 0644 "$repo/COPYING" \
    "$work/source/$package-$version/usr/share/licenses/infinityos-wallpapers/COPYING"
elif [[ "$package" == infinityos-repos ]]; then
  install -d "$work/source/$package-$version/etc/yum.repos.d" \
    "$work/source/$package-$version/etc/pki/rpm-gpg" \
    "$work/source/$package-$version/usr/share/licenses/infinityos-repos"
  install -m 0644 "$repo/root/usr/share/infinityos/repos/infinityos.repo" \
    "$work/source/$package-$version/etc/yum.repos.d/infinityos.repo"
  install -m 0644 "$repo/root/etc/pki/rpm-gpg/RPM-GPG-KEY-infinityos" \
    "$work/source/$package-$version/etc/pki/rpm-gpg/RPM-GPG-KEY-infinityos"
  install -D -m 0644 "$repo/packages/infinityos-repos/root/usr/share/dnf5/vendors.d/40-infinityos.conf" \
    "$work/source/$package-$version/usr/share/dnf5/vendors.d/40-infinityos.conf"
  install -m 0644 "$repo/COPYING" \
    "$work/source/$package-$version/usr/share/licenses/infinityos-repos/COPYING"
  install -Dm 0644 "$repo/TRADEMARKS.md" \
    "$work/source/$package-$version/usr/share/doc/infinityos-repos/TRADEMARKS.md"
elif [[ "$package" == infinityos-ramdrive ]]; then
  install -d "$work/source/$package-$version/usr/libexec" \
    "$work/source/$package-$version/usr/lib/systemd/system" \
    "$work/source/$package-$version/etc/xdg/autostart" \
    "$work/source/$package-$version/usr/share/licenses/infinityos-ramdrive"
  install -Dm0644 "$repo/root/usr/share/icons/hicolor/scalable/places/infinityos-ramdrive.svg" "$work/source/$package-$version/usr/share/icons/hicolor/scalable/places/infinityos-ramdrive.svg"
  install -m 0755 "$repo/root/usr/libexec/infinityos-ramdrive" \
    "$repo/root/usr/libexec/infinityos-ramdrive-shutdown" \
    "$repo/root/usr/libexec/infinityos-ramdrive-guard" \
    "$repo/root/usr/libexec/infinityos-ramdrive-prepare" \
    "$work/source/$package-$version/usr/libexec/"
  install -m 0644 "$repo/root/usr/lib/systemd/system/infinityos-ramdrive.service" \
    "$repo/root/usr/lib/systemd/system/infinityos-ramdrive-prepare.service" \
    "$repo/root/usr/lib/systemd/system/infinityos-ramdrive-prepare.path" \
    "$work/source/$package-$version/usr/lib/systemd/system/"
  install -m 0644 "$repo/root/etc/xdg/autostart/infinityos-ramdrive.desktop" \
    "$repo/root/etc/xdg/autostart/infinityos-ramdrive-guard.desktop" \
    "$work/source/$package-$version/etc/xdg/autostart/"
  install -m 0644 "$repo/COPYING" \
    "$work/source/$package-$version/usr/share/licenses/infinityos-ramdrive/COPYING"
elif [[ "$package" == infinityos-shell-extensions ]]; then
  source_root="$work/source/$package-$version"
  install -Dm0644 "$repo/root/etc/mpv/scripts/infinity-chroma.lua" \
    "$source_root/etc/mpv/scripts/infinity-chroma.lua"
  fedora_snapshot="$repo/vendor/gnome-shell/fedora-45/usr/share"
  install -d "$source_root/usr/bin" \
    "$source_root/usr/libexec" \
    "$source_root/usr/share/gnome-shell/extensions" \
    "$source_root/usr/share/glib-2.0/schemas" \
    "$source_root/usr/share/infinityos" \
    "$source_root/usr/share/icons/hicolor/scalable/apps" \
    "$source_root/usr/share/icons/hicolor/256x256/apps" \
    "$source_root/usr/share/licenses/infinityos-shell-extensions" \
    "$source_root/etc/dconf/db/local.d" \
    "$source_root/etc/xdg/autostart"
  cp -a "$fedora_snapshot/gnome-shell/extensions/." \
    "$source_root/usr/share/gnome-shell/extensions/"
  cp -a "$repo/root/usr/share/gnome-shell/extensions/." \
    "$source_root/usr/share/gnome-shell/extensions/"
  install -m 0644 "$repo/root/usr/share/infinityos/bin.desktop" "$repo/root/usr/share/infinityos/nvidia-preview.service" "$source_root/usr/share/infinityos/"
  cp -a "$repo/root/usr/share/infinityos/folder-icons" \
    "$source_root/usr/share/infinityos/"
  install -m 0644 "$repo/root/usr/share/infinityos/kora-v2.0.6.tar.gz" "$source_root/usr/share/infinityos/"
  install -m 0644 "$repo/packages/$package/infinity_icons.py" "$source_root/"
  cp -a "$repo/packages/$package/app-icons" "$source_root/"
  install -m 0644 "$source_root/app-icons/infinity-gamehub.svg" \
    "$source_root/usr/share/icons/hicolor/scalable/apps/"
  install -m 0755 "$repo/root/usr/bin/infinityos-shell-recover" \
    "$source_root/usr/bin/infinityos-shell-recover"
  install -m 0755 "$repo/root/usr/libexec/infinityos-enable-desktop-additions" "$source_root/usr/libexec/"
  install -Dm 0644 "$repo/root/usr/lib/systemd/user/org.gnome.Shell@user.service.d/55-infinityos-dock.conf" \
    "$source_root/usr/lib/systemd/user/org.gnome.Shell@user.service.d/55-infinityos-dock.conf"
  install -m 0644 "$repo/packages/sharecast/smoked-share.svg" "$source_root/usr/share/infinityos/"
  install -m 0644 "$repo/packages/sharecast/share.py" "$source_root/usr/libexec/infinityos-share.py"
  install -Dm0644 -t "$source_root/usr/libexec/infinityos-game-overlay" "$repo"/packages/game-overlay/*.py
  install -m 0755 "$repo/root/usr/libexec/infinityos-theme-sync" "$source_root/usr/libexec/"
  install -Dm 0755 "$repo/root/usr/bin/infinityos-firefox-theme" "$source_root/usr/bin/infinityos-firefox-theme"
  install -Dm 0644 "$repo/root/usr/lib/systemd/user/infinityos-firefox-theme.service" \
    "$source_root/usr/lib/systemd/user/infinityos-firefox-theme.service"
  install -d "$source_root/usr/lib/systemd/user/graphical-session-pre.target.wants"
  ln -s ../infinityos-firefox-theme.service \
    "$source_root/usr/lib/systemd/user/graphical-session-pre.target.wants/infinityos-firefox-theme.service"
  install -Dm 0644 -t "$source_root/usr/share/infinityos/firefox/compact" \
    "$repo/root/usr/share/infinityos/firefox/compact/"{userChrome,userContent}.css
  install -m 0755 "$repo/root/usr/libexec/infinityos-automount" "$source_root/usr/libexec/"
  install -m 0755 "$repo/root/usr/libexec/infinityos-configure-automount" "$source_root/usr/libexec/"
  install -D -m 0644 "$repo/root/usr/share/polkit-1/actions/org.infinityos.automount.policy" \
    "$source_root/usr/share/polkit-1/actions/org.infinityos.automount.policy"
  install -d "$source_root/usr/share/icons"
  cp -a "$repo/root/usr/share/icons/InfinityOS-Modern-Ice" "$source_root/usr/share/icons/"
  install -m 0644 "$repo/root/etc/xdg/autostart/infinityos-enable-desktop-additions.desktop" "$source_root/etc/xdg/autostart/"
  install -m 0644 "$repo/root/etc/xdg/autostart/infinityos-automount.desktop" "$source_root/etc/xdg/autostart/"
  install -m 0644 "$repo/root/usr/share/gnome-shell/extensions/raccoonlauncher@shimafallah.github.io/LICENSE" "$source_root/usr/share/licenses/infinityos-shell-extensions/RaccoonLauncher-GPL-2.0"
  install -m 0644 "$repo/root/usr/share/gnome-shell/extensions/media-controller@infinityos.org/LICENSE" "$source_root/usr/share/licenses/infinityos-shell-extensions/MediaControls-GPL-2.0"
  install -m 0755 "$repo/root/usr/libexec/infinityos-enable-global-menu" \
    "$source_root/usr/libexec/infinityos-enable-global-menu"
  install -m 0644 "$repo/root/etc/xdg/autostart/infinityos-enable-global-menu.desktop" \
    "$source_root/etc/xdg/autostart/infinityos-enable-global-menu.desktop"
  install -m 0755 "$repo/root/usr/libexec/infinityos-bin-label" \
    "$source_root/usr/libexec/infinityos-bin-label"
  install -m 0755 "$repo/root/usr/libexec/infinityos-tint-system-icons" \
    "$source_root/usr/libexec/infinityos-tint-system-icons"
  install -m 0644 "$repo/root/usr/share/icons/hicolor/scalable/apps/infinityos-logo.svg" \
    "$source_root/usr/share/icons/hicolor/scalable/apps/infinityos-logo.svg"
  for mark in infinityos-panel-mark infinityos-panel-mark-v2 infinityos-symbolic; do
    install -m 0644 "$repo/root/usr/share/icons/hicolor/scalable/apps/$mark.svg" \
      "$source_root/usr/share/icons/hicolor/scalable/apps/$mark.svg"
  done
  install -m 0644 "$repo/root/usr/share/icons/hicolor/256x256/apps/infinityos-logo.png" \
    "$source_root/usr/share/icons/hicolor/256x256/apps/infinityos-logo.png"
  cp -a "$fedora_snapshot/glib-2.0/schemas/." \
    "$source_root/usr/share/glib-2.0/schemas/"
  install -m 0644 "$repo/root/usr/share/glib-2.0/schemas/org.infinityos.automount.gschema.xml" \
    "$source_root/usr/share/glib-2.0/schemas/"
  install -m 0644 "$repo/root/usr/share/infinityos/gnome-defaults" \
    "$repo/root/usr/share/infinityos/blur-defaults" \
    "$repo/root/usr/share/infinityos/gtk4-adaptive.css" \
    "$repo/root/usr/share/infinityos/gtk4-menus.css" \
    "$source_root/usr/share/infinityos/"
  cp -a "$repo/root/usr/share/infinityos/gsconnect-overlays" "$repo/root/usr/share/infinityos/settings-overlays" "$source_root/usr/share/infinityos/"
  cp -a "$repo/root/usr/share/infinityos/sushi-overlays" "$source_root/usr/share/infinityos/"
  install -m 0644 "$repo/packages/infinityos-shell-extensions/Sushi-COPYING" \
    "$source_root/usr/share/licenses/infinityos-shell-extensions/Sushi-COPYING"
  install -Dm 0644 "$repo/root/etc/dnf/protected.d/infinityos-desktop.conf" \
    "$source_root/etc/dnf/protected.d/infinityos-desktop.conf"
  install -Dm 0644 "$repo/root/etc/environment.d/91-infinityos-settings.conf" \
    "$source_root/etc/environment.d/91-infinityos-settings.conf"
  for variant in Light Dark; do
    theme_dir="usr/share/themes/Orchis-Purple-${variant}-Compact"
    for file in gnome-shell/gnome-shell.css gnome-shell/assets/{toggle-on,more-results}.svg \
                gtk-2.0/gtkrc gtk-{3,4}.0/{gtk,gtk-dark}.css; do
      install -Dm 0644 "$repo/root/$theme_dir/$file" "$source_root/$theme_dir/$file"
    done
  done
  ln -s /usr/share/infinityos/gnome-defaults \
    "$source_root/etc/dconf/db/local.d/00-infinityos"
  ln -s /usr/share/infinityos/blur-defaults \
    "$source_root/etc/dconf/db/local.d/01-infinity-blur"
  licenses="$fedora_snapshot/licenses"
  install -m 0644 "$licenses/gpaste-libs/COPYING" \
    "$source_root/usr/share/licenses/infinityos-shell-extensions/GPaste-BSD-2-Clause"
  install -m 0644 "$licenses/gnome-shell-extension-appindicator/LICENSE" \
    "$source_root/usr/share/licenses/infinityos-shell-extensions/AppIndicator-GPL-2.0"
  install -m 0644 "$licenses/gnome-shell-extension-blur-my-shell/LICENSE" \
    "$source_root/usr/share/licenses/infinityos-shell-extensions/BlurMyShell-GPL-3.0"
  install -m 0644 "$licenses/gnome-shell-extension-caffeine/COPYING" \
    "$source_root/usr/share/licenses/infinityos-shell-extensions/Caffeine-GPL-2.0"
  install -m 0644 "$licenses/gnome-shell-extension-common/COPYING" \
    "$source_root/usr/share/licenses/infinityos-shell-extensions/UserTheme-GPL-2.0"
  install -m 0644 "$licenses/gnome-shell-extension-vertical-workspaces/LICENSE" \
    "$source_root/usr/share/licenses/infinityos-shell-extensions/VerticalWorkspaces-GPL-3.0"
  install -m 0644 "$repo/COPYING" \
    "$source_root/usr/share/licenses/infinityos-shell-extensions/InfinityOS-GPL-3.0"
elif [[ "$package" == infinity-setup ]]; then
  install -d "$work/source/$package-$version/usr/bin" \
    "$work/source/$package-$version/usr/share/applications" \
    "$work/source/$package-$version/usr/share/icons/hicolor/scalable/apps" \
    "$work/source/$package-$version/usr/share/icons/hicolor/512x512/apps" \
    "$work/source/$package-$version/usr/share/infinityos/refind-theme/icons" \
    "$work/source/$package-$version/usr/share/infinityos/efi-drivers/x64" \
    "$work/source/$package-$version/usr/share/infinityos/efi-drivers/aa64" \
    "$work/source/$package-$version/usr/libexec" \
    "$work/source/$package-$version/usr/lib/systemd/system" \
    "$work/source/$package-$version/usr/lib/systemd/system-generators" \
    "$work/source/$package-$version/usr/share/polkit-1/actions" \
    "$work/source/$package-$version/etc/xdg/autostart" \
    "$work/source/$package-$version/usr/share/licenses/infinity-setup"
  install -m 0755 "$repo/root/usr/libexec/infinityos-install-proview" \
    "$work/source/$package-$version/usr/libexec/infinityos-update-proview"
  # App catalog artwork stays private so a future RPM can own its real icon.
  # Launcher catalog icons stay private; InfinityTerminal owns its tab icons.
  install -m 0644 "$repo/packages/infinity-setup/root/usr/share/infinityos/launcher-icons/infinity-setup.png" \
    "$work/source/$package-$version/usr/share/icons/hicolor/512x512/apps/infinity-setup.png"
  install -m 0644 "$repo/packages/infinityos-shell-extensions/app-icons/org.infinityos.AndroidPhoneConnect.svg" \
    "$work/source/$package-$version/usr/share/icons/hicolor/scalable/apps/"
  install -m 0755 "$repo/packages/infinity-setup/root/usr/bin/infinity-setup" \
    "$work/source/$package-$version/usr/bin/infinity-setup"
  install -m 0644 "$repo/packages/infinity-setup/root/usr/share/infinityos/launcher.desktop" \
    "$work/source/$package-$version/usr/share/applications/infinity-setup.desktop"
  install -m 0644 "$repo/packages/infinity-setup/steam-desktop.desktop" \
    "$work/source/$package-$version/usr/share/applications/org.infinityos.Steam.desktop"
  install -m 0644 "$repo/packages/infinity-setup/root/usr/share/infinityos/launcher-appid.desktop" \
    "$work/source/$package-$version/usr/share/applications/org.infinityos.Setup.desktop"
  # Existing user favorites may still point to either previous desktop ID.
  install -m 0644 "$repo/packages/infinity-setup/legacy.desktop" \
    "$work/source/$package-$version/usr/share/applications/infinity-launcher.desktop"
  install -m 0644 "$repo/packages/infinity-setup/legacy.desktop" \
    "$work/source/$package-$version/usr/share/applications/org.infinityos.Launcher.desktop"
  install -m 0644 "$repo/packages/infinity-setup/root/usr/share/infinityos/launcher-autostart.desktop" \
    "$work/source/$package-$version/etc/xdg/autostart/infinity-setup.desktop"
  install -m 0644 "$repo/COPYING" \
    "$work/source/$package-$version/usr/share/licenses/infinity-setup/COPYING"
  install -m 0644 "$repo/root/usr/share/licenses/infinity-setup/UsbXbox360Dxe-LICENSE" \
    "$work/source/$package-$version/usr/share/licenses/infinity-setup/UsbXbox360Dxe-LICENSE"
  install -m 0644 "$repo/root/usr/share/infinityos/nvidia-legacy-gpus.json" "$work/source/$package-$version/usr/share/infinityos/"
  install -m 0755 "$repo/root/usr/libexec/infinityos-install-nvidia" "$work/source/$package-$version/usr/libexec/"
  install -m 0755 "$repo/root/usr/libexec/infinityos-tv-control" \
    "$repo/root/usr/libexec/infinityos-steam" \
    "$repo/root/usr/libexec/infinityos-steam-hdr" \
    "$repo/root/usr/libexec/infinityos-install-session" \
    "$repo/root/usr/libexec/infinityos-tv-enter" \
    "$repo/root/usr/libexec/infinityos-tv-run" \
    "$repo/root/usr/libexec/infinityos-tv-steam-splash" \
    "$repo/root/usr/libexec/infinityos-tv-steam-exit" \
    "$repo/root/usr/libexec/infinityos-tv-return-desktop" \
    "$repo/root/usr/libexec/infinityos-refind-short-labels" \
    "$repo/root/usr/libexec/infinityos-efi-entries" \
    "$repo/installer/beta/secure/infinityos-signed-menu" \
    "$repo/root/usr/libexec/infinityos-refind-config" \
    "$repo/root/usr/libexec/infinityos-refind-install" \
    "$repo/root/usr/libexec/infinityos-liveinstall-boot-setup" \
    "$repo/root/usr/libexec/infinityos-remove-obsolete-efi-loaders" \
    "$work/source/$package-$version/usr/libexec/"
  install -m 0755 "$repo/root/usr/lib/systemd/system-generators/infinityos-tv-mode-generator" \
    "$work/source/$package-$version/usr/lib/systemd/system-generators/"
  install -m 0644 "$repo/root/usr/lib/systemd/system/infinityos-tv@.service" \
    "$repo/root/usr/lib/systemd/system/infinityos-tv@.target" \
    "$repo/root/usr/lib/systemd/system/infinityos-liveinstall-boot-setup.service" \
    "$work/source/$package-$version/usr/lib/systemd/system/"
  install -m 0644 "$repo/root/usr/share/infinityos/refind-theme/icons/"os_{linux,win}.png \
    "$repo/root/usr/share/infinityos/refind-theme/icons/"os_infinityos*.png \
    "$work/source/$package-$version/usr/share/infinityos/refind-theme/icons/"
  install -m 0644 "$repo/root/usr/share/infinityos/refind-theme/icons/"arrow_*.png \
    "$work/source/$package-$version/usr/share/infinityos/refind-theme/icons/"
  install -D -m 0644 "$repo/root/usr/share/infinityos/refind-theme/background/solid-main.png" \
    "$work/source/$package-$version/usr/share/infinityos/refind-theme/background/solid-main.png"
  install -m 0644 "$repo/root/usr/share/infinityos/refind-theme/theme.conf" \
    "$work/source/$package-$version/usr/share/infinityos/refind-theme/theme.conf"
  install -m 0644 "$repo/root/usr/share/infinityos/efi-drivers/config.ini" \
    "$work/source/$package-$version/usr/share/infinityos/efi-drivers/config.ini"
  for arch in x64 aa64; do
    install -m 0644 "$repo/root/usr/share/infinityos/efi-drivers/$arch/UsbXbox360Dxe.efi" \
      "$work/source/$package-$version/usr/share/infinityos/efi-drivers/$arch/UsbXbox360Dxe.efi"
  done
  install -m 0644 "$repo/root/usr/share/polkit-1/actions/org.infinityos.tv-modes.policy" \
    "$repo/root/usr/share/polkit-1/actions/org.infinityos.tv-enter.policy" \
    "$repo/root/usr/share/polkit-1/actions/org.infinityos.install-session.policy" \
    "$work/source/$package-$version/usr/share/polkit-1/actions/"
else
  if [[ -n ${INFINITY_GHOSTTY_INSTALL_DIR:-} ]]; then
    [[ -x "$INFINITY_GHOSTTY_INSTALL_DIR/usr/bin/ghostty" ]] || {
      echo 'INFINITY_GHOSTTY_INSTALL_DIR has no Ghostty binary' >&2; exit 2;
    }
    [[ -f "$INFINITY_GHOSTTY_INSTALL_DIR/usr/share/infinityos/ghostty-build-revision" ]] && \
      [[ $(<"$INFINITY_GHOSTTY_INSTALL_DIR/usr/share/infinityos/ghostty-build-revision") == "$revision" ]] || {
        echo 'Prebuilt Ghostty does not match this Infinity OS source revision' >&2; exit 2;
      }
    install -d "$work/source/$package-$version/usr/libexec/infinityos" \
      "$work/source/$package-$version/usr/share"
    install -m 0755 "$INFINITY_GHOSTTY_INSTALL_DIR/usr/bin/ghostty" \
      "$work/source/$package-$version/usr/libexec/infinityos/ghostty"
    cp -a "$INFINITY_GHOSTTY_INSTALL_DIR/usr/share/ghostty" \
      "$work/source/$package-$version/usr/share/ghostty"
    cp -a "$INFINITY_GHOSTTY_INSTALL_DIR/usr/share/terminfo" \
      "$work/source/$package-$version/usr/share/terminfo"
  else
    INFINITY_GHOSTTY_WORK_DIR="$work/ghostty" \
      "$repo/ghostty/build-and-stage.sh" "$work/source/$package-$version"
  fi
  install -m 0755 "$repo/packages/infinity-terminal/root/usr/bin/infinity-terminal" \
    "$work/source/$package-$version/usr/bin/infinity-terminal"
  ln -s infinity-terminal "$work/source/$package-$version/usr/bin/ghostty"
  install -d "$work/source/$package-$version/usr/share/licenses/infinity-terminal"
  install -m 0644 "$repo/ghostty/GHOSTTY-LICENSE" \
    "$work/source/$package-$version/usr/share/licenses/infinity-terminal/GHOSTTY-LICENSE"
  tar -xOf "$repo/root/usr/share/infinityos/kora-v2.0.6.tar.gz" kora-2.0.6/LICENSE \
    > "$work/source/$package-$version/usr/share/licenses/infinity-terminal/KORA-LICENSE"
fi

if [[ $package == infinityos-shell-extensions ]]; then
  runtime="$source_root/usr/share/infinityos/zsh-runtime"
  cp -a "$repo/root/usr/share/oh-my-zsh" "$runtime"
  chmod -R go-w "$runtime"
  # Both themes pin identical per-architecture gitstatusd releases and hashes.
  daemon=custom/themes/powerlevel10k/gitstatus/usrbin
  rm "$runtime/$daemon/.gitkeep"
  rmdir "$runtime/$daemon"
  ln -s "/usr/share/oh-my-zsh/$daemon" "$runtime/$daemon"
  install -m 0644 "$repo/packages/$package/zsh-entry.zsh" "$runtime/entry.zsh"
  install -m 0755 "$repo/packages/$package/zsh-channel" "$runtime/channel"
fi
# Do not package local Python caches left by source tests or development runs.
COPYFILE_DISABLE=1 tar --exclude='__pycache__' -czf "$work/rpmbuild/SOURCES/$package-$version.tar.gz" -C "$work/source" "$package-$version"
if [[ -n ${INFINITY_BETA_RUN:-} ]]; then
  # The beta builder supplies the release and vendor after staging.
  exit 0
fi
if [[ "$package" == infinityos-shell-extensions ]]; then
  # Build inside the container filesystem. Docker Desktop presents files on a
  # macOS bind mount as executable, which makes RPM's shebang check reject
  # upstream JavaScript modules that are data files rather than commands.
  docker run --rm ${INFINITY_TARGET_PLATFORM:+--platform "$INFINITY_TARGET_PLATFORM"} \
    -v "$work/rpmbuild/SOURCES:/source:ro" \
    -v "$work/rpmbuild/RPMS:/output" \
    -v "$repo/packages/$package/$package.spec:/build/$package.spec:ro" \
    fedora:45 sh -ec 'dnf -y --disablerepo="*" --enablerepo=fedora install rpm-build python3 python3-gobject librsvg2 bsdtar gettext && \
      mkdir -p /build/rpmbuild/SOURCES && cp -a /source/. /build/rpmbuild/SOURCES/ && \
      rpmbuild -bb --define "_topdir /build/rpmbuild" \
        --define "infinity_release '${INFINITY_PACKAGE_RELEASE:-1}'" \
        "/build/'"$package"'.spec" && \
      cp -a /build/rpmbuild/RPMS/. /output/'
else
  build_deps="rpm-build python3"
  if [[ -d "$repo/packages/$package/po" ]]; then
    build_deps+=" gettext"
  fi
  if [[ "$package" == infinityos-wallpapers ]]; then
    build_deps+=" ImageMagick"
  fi
  docker run --rm ${INFINITY_TARGET_PLATFORM:+--platform "$INFINITY_TARGET_PLATFORM"} \
    -v "$work/rpmbuild:/build/rpmbuild" \
    -v "$repo/packages/$package/$package.spec:/build/$package.spec:ro" \
    fedora:45 sh -ec 'dnf -y --disablerepo="*" --enablerepo=fedora install '"$build_deps"' && rpmbuild -bb \
      --define "_topdir /build/rpmbuild" \
      --define "infinity_release '${INFINITY_PACKAGE_RELEASE:-1}'" \
      "/build/'"$package"'.spec"'
fi

mkdir -p "$repo/.build/rpm-output"
find "$work/rpmbuild/RPMS" -name '*.rpm' -exec cp -f {} "$repo/.build/rpm-output/" \;
if [[ "$package" == infinity-config ]]; then
  # Stage both native dependencies alongside the noarch client before signing.
  bash "$repo/packages/infinity-config/stage-lact.sh" "$repo/.build/rpm-output"
fi
