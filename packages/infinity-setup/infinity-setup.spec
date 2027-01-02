Name:           infinity-setup
Version:        1.1.1
Release:        %{?infinity_release}%{!?infinity_release:1}%{?dist}
Summary:        InfinityOS Welcome and InfinityApps application chooser
License:        GPL-3.0-or-later
URL:            https://github.com/InfinityOS-linux/infinityos
Source0:        infinity-setup-%{version}.tar.gz
Provides:       infinityos-message-catalogs = 1
BuildArch:      noarch
Provides:       infinityos-launcher-surface = 2
Provides:       infinityos-loq-sleep-menu
Provides:       infinity-launcher = %{version}-%{release}
Provides:       infinityos-flatpak-ref-update
Provides:       infinityos-droidloom-update
Provides:       infinityos-proview-update
Obsoletes:      infinity-launcher < 1.0.1
Requires:       infinityos-phone-panel >= 3
Requires:       infinityos-droidloom-presenter = 0.1.0-75.%{release}
Requires:       python3-gobject
Requires:       libadwaita >= 1.7
Requires:       gnome-online-accounts
Requires:       gnome-control-center
Requires:       NetworkManager-libnm
Requires:       NetworkManager-wifi
Requires:       gstreamer1-plugins-base
Requires:       gstreamer1-plugins-good
Requires:       gtk4
Requires:       gdk-pixbuf2
Requires:       util-linux
Requires:       mtools
Requires:       cage
Requires:       dbus-daemon
Requires:       dbus-tools
Requires:       gvfs
Requires:       kbd
Requires:       kernel-modules-core
Requires:       efibootmgr
Requires:       snapper
Requires:       dracut
Requires:       dconf
Requires:       /usr/bin/curl
# Backfill nvidia-smi for existing RPM Fusion drivers on normal system updates.
# Keep offline upgrades possible when the matching driver repository is disabled.
Recommends:     (xorg-x11-drv-nvidia-cuda if xorg-x11-drv-nvidia)
Recommends:     (xorg-x11-drv-nvidia-580xx-cuda if xorg-x11-drv-nvidia-580xx)
Recommends:     (xorg-x11-drv-nvidia-470xx-cuda if xorg-x11-drv-nvidia-470xx)
Recommends:     (xorg-x11-drv-nvidia-390xx-cuda if xorg-x11-drv-nvidia-390xx)

%description
InfinityOS Welcome configures accounts, application runtimes and TV modes at first login.
InfinityApps shares its installation backend and remains available from the desktop.

%prep
%setup -q

%build

%install
cp -a usr etc %{buildroot}/
install -d -m 0755 %{buildroot}/etc/gamescope/scripts
mkdir -p %{buildroot}/usr/lib/systemd/user/graphical-session.target.wants
ln -s ../infinity-opencode-update.timer %{buildroot}/usr/lib/systemd/user/graphical-session.target.wants/
python3 -m py_compile %{buildroot}/usr/bin/infinity-local-ai %{buildroot}/usr/share/infinityos/launcher*.py

%posttrans
if [ -f /var/lib/infinityos-droidloom/ready.json ] && command -v selinuxenabled >/dev/null && selinuxenabled; then
    semodule -X 200 -i /usr/share/infinityos/infinityos_droidloom.cil ||
        printf '%s\n' 'InfinityApps could not refresh the Droidloom SELinux module.' >&2
fi
if [ -f /etc/infinityos/refind-installed ] && mountpoint -q /boot/efi; then
    for destination in /boot/efi/EFI/refind/infinity-theme /boot/efi/EFI/BOOT/infinity-theme; do
        [ -d "$destination/icons" ] || continue
        install -m 0644 /usr/share/infinityos/refind-theme/theme.conf "$destination/theme.conf" || :
        install -D -m 0644 /usr/share/infinityos/refind-theme/background/solid-main.png "$destination/background/solid-main.png" || :
        install -m 0644 /usr/share/infinityos/refind-theme/icons/os_linux.png /usr/share/infinityos/refind-theme/icons/os_win.png /usr/share/infinityos/refind-theme/icons/os_infinityos*.png "$destination/icons/" || :
        install -m 0644 /usr/share/infinityos/refind-theme/icons/arrow_*.png "$destination/icons/" || :
    done
    case "$(uname -m)" in
        x86_64) efi_arch=x64 ;;
        aarch64) efi_arch=aa64 ;;
        *) efi_arch= ;;
    esac
    if [ -n "$efi_arch" ]; then
        for destination in /boot/efi/EFI/refind /boot/efi/EFI/BOOT; do
            install -d "$destination/drivers_$efi_arch" || :
            install -m 0644 "/usr/share/infinityos/efi-drivers/$efi_arch/UsbXbox360Dxe.efi" \
                "$destination/drivers_$efi_arch/UsbXbox360Dxe.efi" || :
        done
        install -d /boot/efi/EFI/Xbox360 || :
        if [ ! -e /boot/efi/EFI/Xbox360/config.ini ]; then
            install -m 0644 /usr/share/infinityos/efi-drivers/config.ini \
                /boot/efi/EFI/Xbox360/config.ini || :
        fi
    fi
    # Refresh already installed loaders as well as future installs.
    for loader in /boot/efi/EFI/refind/refind_x64.efi /boot/efi/EFI/refind/refind_aa64.efi /boot/efi/EFI/BOOT/BOOTX64.EFI /boot/efi/EFI/BOOT/BOOTAA64.EFI; do
        [ -f "$loader" ] || continue
        /usr/libexec/infinityos-refind-short-labels "$loader" || :
    done
    /usr/libexec/infinityos-refind-config || :
fi

%files
/usr/share/infinityos/setup-locales/
/usr/lib/modules-load.d/infinityos-ntsync.conf
%dir /etc/gamescope
%dir /etc/gamescope/scripts
%license /usr/share/licenses/infinity-setup/COPYING
%license /usr/share/licenses/infinity-setup/UsbXbox360Dxe-LICENSE
/usr/share/infinityos/build-revisions/infinity-setup
/usr/bin/infinity-setup
/usr/bin/infinity-welcome
/usr/share/infinityos/welcome/
/usr/share/applications/org.infinityos.Welcome.desktop
/usr/share/applications/org.infinityos.AndroidPhoneConnect.desktop
/usr/share/icons/hicolor/scalable/apps/org.infinityos.AndroidPhoneConnect.svg
/usr/bin/infinity-local-ai
/usr/bin/__pycache__/infinity-local-ai*.pyc
/usr/share/infinityos/launcher.py
/usr/share/infinityos/launcher_surface.py
/usr/share/infinityos/launcher_window.py
/usr/share/infinityos/crystal-apps.svg
/usr/share/infinityos/launcher_i18n.py
/usr/share/infinityos/launcher_backend.py
/usr/share/infinityos/launcher_permissions.py
/usr/share/infinityos/launcher_opencode.py
/usr/lib/systemd/user/infinity-opencode-update.service
/usr/lib/systemd/user/infinity-opencode-update.timer
/usr/lib/systemd/user/graphical-session.target.wants/infinity-opencode-update.timer
/usr/share/infinityos/launcher_engines.py
/usr/share/infinityos/launcher_llama.py
/usr/share/infinityos/launcher_tv.py
/usr/share/infinityos/launcher_media.py
/usr/share/infinityos/launcher_phone.py
/usr/share/infinityos/launcher_shared.py
/usr/share/infinityos/launcher_android.py
/usr/libexec/infinityos-install-nvidia
/usr/share/infinityos/nvidia-legacy-gpus.json
/usr/share/infinityos/infinityos_droidloom.cil
/usr/share/infinityos/__pycache__/launcher*.pyc
/usr/share/infinityos/launcher-icons/
/usr/share/infinityos/refind-theme/theme.conf
/usr/share/infinityos/refind-theme/background/solid-main.png
/usr/share/infinityos/refind-theme/icons/arrow_left.png
/usr/share/infinityos/refind-theme/icons/arrow_right.png
/usr/share/infinityos/refind-theme/icons/os_linux.png
/usr/share/infinityos/refind-theme/icons/os_win.png
/usr/share/infinityos/refind-theme/icons/os_infinityos.png
/usr/share/infinityos/refind-theme/icons/os_infinityos_check.png
/usr/share/infinityos/refind-theme/icons/os_infinityos_esde.png
/usr/share/infinityos/refind-theme/icons/os_infinityos_live.png
/usr/share/infinityos/refind-theme/icons/os_infinityos_recovery.png
/usr/share/infinityos/refind-theme/icons/os_infinityos_safe.png
/usr/share/infinityos/refind-theme/icons/os_infinityos_steam.png
/usr/share/infinityos/efi-drivers/x64/UsbXbox360Dxe.efi
/usr/share/infinityos/efi-drivers/aa64/UsbXbox360Dxe.efi
/usr/share/infinityos/efi-drivers/config.ini
/usr/libexec/infinityos-tv-control
/usr/libexec/infinityos-steam
/usr/libexec/infinityos-steam-hdr
/usr/lib/systemd/user-environment-generators/80-infinityos-steam-hdr
/usr/libexec/infinityos-install-session
/usr/libexec/infinityos-update-proview
/usr/libexec/infinityos-tv-enter
/usr/libexec/infinityos-tv-run
/usr/libexec/infinityos-tv-steam-splash
/usr/libexec/infinityos-tv-steam-exit
/usr/libexec/infinityos-tv-return-desktop
/usr/libexec/infinityos-efi-entries
/usr/libexec/infinityos-signed-menu
/usr/libexec/infinityos-refind-config
/usr/libexec/infinityos-refind-short-labels
/usr/libexec/infinityos-refind-install
/usr/libexec/infinityos-liveinstall-boot-setup
/usr/libexec/infinityos-remove-obsolete-efi-loaders
/usr/lib/systemd/system/infinityos-liveinstall-boot-setup.service
/usr/lib/systemd/system-generators/infinityos-tv-mode-generator
/usr/lib/systemd/system/infinityos-tv@.service
/usr/lib/systemd/system/infinityos-tv@.target
/usr/lib/systemd/system/infinityos-tv@esde.service.d/
/usr/share/polkit-1/actions/org.infinityos.tv-modes.policy
/usr/share/polkit-1/actions/org.infinityos.install-session.policy
/usr/share/polkit-1/actions/org.infinityos.tv-enter.policy
/usr/share/icons/hicolor/256x256/apps/org.infinityos.Welcome.png
/usr/share/icons/hicolor/512x512/apps/infinity-setup.png
/usr/share/infinityos/launcher.desktop
/usr/share/infinityos/launcher-appid.desktop
/usr/share/infinityos/launcher-autostart.desktop
/usr/share/applications/infinity-setup.desktop
/usr/share/applications/org.infinityos.Steam.desktop
/usr/share/applications/org.infinityos.Setup.desktop
/usr/share/applications/infinity-launcher.desktop
/usr/share/applications/org.infinityos.Launcher.desktop
/etc/xdg/autostart/infinity-setup.desktop

%changelog
* Wed Dec 23 2026 Infinity OS Contributors <noreply@infinityos.eu> - 1.1.1-1
- Add the packaged Welcome preview and Proview update helper, refresh the app catalog and xone driver.

* Sat Dec 05 2026 Infinity OS Contributors <noreply@infinityos.eu> - 1.1.0-1
- Ship the English and Polish first-login wizard with shared setup installers

* Sat Nov 14 2026 Infinity OS Contributors <noreply@infinityos.eu> - 1.0.2-1
- Launch desktop and TV Steam through the working RT3 runtime path

* Sat Nov 14 2026 Infinity OS Contributors <noreply@infinityos.eu> - 1.0.1-1
- Keep one authorization session for selected installations and TV modes

* Mon Oct 12 2026 Infinity OS Contributors <noreply@gitlab.com> - 1.0.0-1
- Initial package
