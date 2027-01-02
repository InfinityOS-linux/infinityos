Name:           infinity-updater
Version:        1.1.4
Release:        %{?infinity_release}%{!?infinity_release:1}%{?dist}
Summary:        Infinity OS update indicator and package updater
License:        GPL-3.0-or-later
URL:            https://github.com/InfinityOS-linux/infinityos
BuildRequires:  gettext
Source0:        infinity-updater-%{version}.tar.gz
BuildArch:      noarch
Requires:       python3-gobject
Requires:       gtk4
Requires:       dnf5
Requires:       flatpak
Requires:       flatpak-libs
Requires:       fwupd
Requires:       polkit
Requires:       snapper
Requires:       btrfs-progs
Requires:       util-linux-core
Requires:       gnupg2
Requires:       infinityos-repos >= 1.0.0
Requires:       infinityos-beta-repository-policy
Requires:       infinityos-shell-extensions >= 1.0.0
Requires:       infinityos-message-catalogs = 1
Requires:       infinity-setup >= 1.0.1
Requires:       infinityos-flatpak-ref-update
Requires:       infinityos-droidloom-update
Requires:       infinityos-proview-update
Requires:       python3-rpm
Requires:       python3-libdnf5
Requires:       /usr/bin/notify-send
Requires:       kmod
Requires:       dracut

%description
Checks Fedora, Infinity OS, Flatpak, and device firmware updates periodically and provides an
Infinity OS styled update window from the GNOME top panel.

%prep
%setup -q

%build

%install
cp -a usr %{buildroot}/
for catalog in po/*/*.po; do
    domain=$(basename "$(dirname "$catalog")")
    lang=$(basename "$catalog" .po)
    dir="%{buildroot}%{_datadir}/locale/$lang/LC_MESSAGES"
    mkdir -p "$dir"
    msgfmt --check-format "$catalog" -o "$dir/$domain.mo"
done
%find_lang infinity-updater
mkdir -p %{buildroot}/usr/lib/systemd/user/graphical-session.target.wants
ln -s ../infinity-nvidia-notice.timer %{buildroot}/usr/lib/systemd/user/graphical-session.target.wants/
python3 -m py_compile %{buildroot}/usr/libexec/infinityos-upgrade-release %{buildroot}/usr/libexec/infinityos-offline-update %{buildroot}/usr/libexec/infinityos-backups-manage

%post
systemctl daemon-reload >/dev/null 2>&1 || :
# Apply vendor policy only on first package installation. Upgrades must retain
# deliberate administrator choices; the installed preset covers fresh boots.
if [ "$1" -eq 1 ]; then
    systemctl preset infinityos-snapper-setup.service infinityos-backups-setup.service \
        infinityos-backups-entry.service infinityos-backups-entry.path >/dev/null 2>&1 || :
fi
# Install the timer on systems upgraded from versions without retention.
systemctl preset infinityos-backups-prune.timer >/dev/null 2>&1 || :
# Complete backups are made offline; hourly root-only snapshots cannot restore /var.
systemctl disable --now snapper-timeline.timer >/dev/null 2>&1 || :
systemctl enable dnf5-offline-transaction.service >/dev/null 2>&1 || :
# Previous releases enabled a one-shot Bazaar installer. Stop it during RPM upgrades.
systemctl disable --now infinityos-bazaar-install.timer >/dev/null 2>&1 || :
systemctl --global enable infinity-updater.timer >/dev/null 2>&1 || :

%posttrans
# Plymouth loads its theme from initramfs, so refresh existing boot images.
if ls /boot/initramfs-*.img >/dev/null 2>&1; then
    # On a crowded ESP, reclaim verified duplicates before staging larger images.
    /usr/libexec/infinityos-trim-efi || exit 1
    dracut --regenerate-all --force || exit 1
    /usr/libexec/infinityos-sync-initramfs || exit 1
    /usr/libexec/infinityos-trim-efi
fi

%files -f infinity-updater.lang
/usr/lib/kernel/install.d/96-infinityos-esp.install
/usr/share/plymouth/themes/infinityos/infinityos.script
/usr/share/plymouth/themes/infinityos/boot-*.png
%license /usr/share/licenses/infinity-updater/COPYING
/usr/share/infinityos/build-revisions/infinity-updater
/usr/bin/infinity-updater
/usr/share/polkit-1/rules.d/49-infinityos-updater.rules
/usr/libexec/infinityos-upgrade-system
/usr/libexec/infinityos-offline-update
/usr/libexec/infinityos-sync-initramfs
/usr/libexec/infinityos-trim-efi
/usr/libexec/infinityos-backups-*
/usr/libexec/infinityos-snapper-setup
/usr/lib/systemd/system/infinityos-snapper-setup.service
/usr/lib/systemd/system-preset/00-infinityos-backups.preset
/usr/lib/systemd/system/infinityos-backups*
/usr/lib/systemd/system/dnf5-offline-transaction.service.d/
/usr/lib/systemd/system/dnf5-offline-transaction-cleanup.service.d/
/usr/libexec/infinityos-upgrade-release
/usr/libexec/__pycache__/infinityos-upgrade-release*.pyc
/usr/libexec/__pycache__/infinityos-offline-update*.pyc
/usr/libexec/__pycache__/infinityos-backups-manage*.pyc
/usr/share/infinityos/updater/
/usr/share/dbus-1/services/org.infinityos.Updater.service
/usr/share/applications/org.infinityos.Updater.desktop
/usr/share/icons/hicolor/512x512/apps/org.infinityos.Updater.png
/usr/share/icons/hicolor/scalable/status/infinity-update-available-symbolic.svg
/usr/share/gnome-shell/extensions/infinity-updater@infinityos.org/
/usr/lib/systemd/user/infinity-updater.service
/usr/lib/systemd/user/infinity-updater.timer
/usr/lib/systemd/user/infinity-nvidia-notice.service
/usr/lib/systemd/user/infinity-nvidia-notice.timer
/usr/lib/systemd/user/graphical-session.target.wants/infinity-nvidia-notice.timer

%changelog
* Fri Dec 25 2026 Infinity OS Contributors <noreply@infinityos.eu> - 1.1.4-1
- Rotate automatic Btrfs recovery points according to available disk space.

* Fri Dec 25 2026 Infinity OS Contributors <noreply@infinityos.eu> - 1.1.3-1
- Isolate same-base release upgrades from unrelated application repositories.

* Wed Dec 23 2026 Infinity OS Contributors <noreply@infinityos.eu> - 1.1.2-1
- Check the shared streaming launcher, Proview and managed CLI tools for updates.

* Sat Nov 14 2026 Infinity OS Contributors <noreply@infinityos.eu> - 1.1.1-1
- Apply selected updates in one authorization session

* Tue Oct 20 2026 Infinity OS Contributors <noreply@infinityos.eu> - 1.1.0-1
- Detect signed Infinity OS releases and upgrade after current RPMs are installed

* Wed Oct 14 2026 Infinity OS Contributors <noreply@gitlab.com> - 1.0.0-1
- Initial daily update indicator
