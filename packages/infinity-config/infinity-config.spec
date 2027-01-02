Name:           infinity-config
Version:        1.0.0
Release:        %{?infinity_release}%{!?infinity_release:1}%{?dist}
Summary:        Infinity OS desktop configuration
License:        GPL-3.0-or-later
URL:            https://github.com/InfinityOS-linux/infinityos
Source0:        infinity-config-%{version}.tar.gz
BuildArch:      noarch
Requires:       systemd
Requires:       upower
Requires:       python3-gobject
Requires:       gtk4
Requires:       lact >= 0.10.2
Requires:       gsettings-desktop-schemas
Requires:       libinput-maccurves >= 1
Requires:       gnome-extensions-app
Requires:       gnome-control-center-maccurves >= 1
Requires:       infinityos-launcher-surface >= 2
Requires:       infinityos-loq-sleep-menu
Requires:       infinityos-message-catalogs = 1
Requires:       infinity-setup >= 1.0.0-%{release}
Requires:       infinity-updater >= 1.1.0-%{release}
Requires:       infinityos-shell-extensions
Requires:       polkit
Requires:       dnf5-plugins
Requires:       python3-libdnf5
Requires:       clamav
Requires:       clamav-freshclam
Requires:       yara

%description
InfinityConfig adjusts Infinity OS desktop, dock, and security settings.

%prep
%setup -q

%build

%install
cp -a usr etc %{buildroot}/
install -d %{buildroot}/etc/tlp.d
ln -s /var/lib/infinityos-power-profiles/profiles.conf %{buildroot}/etc/tlp.d/00-infinityos-profiles.conf
python3 -m py_compile %{buildroot}/usr/share/infinityos/config_overclocking*.py
python3 -m py_compile %{buildroot}/usr/libexec/infinity-ai-storage %{buildroot}/usr/libexec/infinityos-security-helper %{buildroot}/usr/libexec/infinityos-security-monitor %{buildroot}/usr/share/infinityos/config_tweaks*.py %{buildroot}/usr/share/infinityos/config_ai*.py %{buildroot}/usr/share/infinityos/config_proton*.py %{buildroot}/usr/share/infinityos/config_backups*.py %{buildroot}/usr/share/infinityos/config_security*.py %{buildroot}/usr/share/infinityos/config_design*.py %{buildroot}/usr/share/infinityos/config_backend.py %{buildroot}/usr/share/infinityos/diagnostics.py

%post
systemctl daemon-reload >/dev/null 2>&1 || :
systemctl enable infinityos-security-init.service >/dev/null 2>&1 || :
systemctl enable --now infinityos-clamav-update.timer infinityos-yara-update.timer >/dev/null 2>&1 || :
systemctl --global enable infinity-security-monitor.service >/dev/null 2>&1 || :

%preun
if [ "$1" -eq 0 ]; then
    systemctl disable --now infinityos-cec-sleep.service infinityos-security-init.service infinityos-clamav-update.timer infinityos-yara-update.timer >/dev/null 2>&1 || :
    systemctl --global disable infinity-security-monitor.service >/dev/null 2>&1 || :
fi

%postun
systemctl daemon-reload >/dev/null 2>&1 || :

%posttrans
# InfinityUpdater installs LACT in the same offline transaction. Preserve
# deliberately stopped or masked services on systems already using LACT.
if [ ! -e /etc/lact/config.yaml ] && [ ! -e /var/lib/infinityos/lact-initialized ]; then
    mkdir -p /var/lib/infinityos
    systemctl enable lactd.service >/dev/null 2>&1 && touch /var/lib/infinityos/lact-initialized || :
fi
/usr/libexec/infinityos-repair-system-permissions >/dev/null 2>&1 || :
glib-compile-schemas /usr/share/glib-2.0/schemas >/dev/null 2>&1 || :
/usr/libexec/infinityos-security-helper compile-yara >/dev/null 2>&1 || :
systemctl start --no-block infinityos-security-init.service >/dev/null 2>&1 || :
gtk-update-icon-cache -f -q /usr/share/icons/hicolor >/dev/null 2>&1 || :

%files
/usr/share/infinityos/config-locales/
%config(noreplace) /etc/tlp.d/00-infinityos-profiles.conf
/usr/libexec/infinityos-tlp-profiles
/usr/lib/systemd/system/tlp-pd.service.d/50-infinityos-profiles.conf
/usr/share/wireplumber/wireplumber.conf.d/61-unitek-y247a-analog.conf
/etc/xdg/autostart/infinityos-review-threats.desktop
/usr/libexec/infinityos-review-threats
%license /usr/share/licenses/infinity-config/COPYING
/usr/share/infinityos/build-revisions/infinity-config
/usr/bin/infinity-config
/usr/share/infinityos/config.py
/usr/share/infinityos/crystal-backups.svg
/usr/share/infinityos/crystal-security.svg
/usr/share/infinityos/crystal-ai.svg
/usr/share/infinityos/crystal-proton.svg
/usr/share/infinityos/crystal-overclocking.svg
/usr/share/infinityos/config_overclocking*.py
/usr/share/infinityos/__pycache__/config_overclocking*.pyc
/usr/share/infinityos/crystal-tweaks.svg
/usr/share/infinityos/config_backend.py
/usr/share/infinityos/config_design*.py
/usr/share/infinityos/__pycache__/config_design*.pyc
/usr/share/infinityos/config_tweaks*.py
/usr/share/infinityos/__pycache__/config_tweaks*.pyc
/usr/lib/systemd/system/infinityos-cec-sleep.service
/usr/lib/systemd/system/infinityos-security-init.service
/usr/lib/systemd/system/infinityos-clamav-update.service
/usr/lib/systemd/system/infinityos-clamav-update.timer
/usr/lib/systemd/system/infinityos-yara-update.service
/usr/lib/systemd/system/infinityos-yara-update.timer
/usr/lib/systemd/user/infinity-security-monitor.service
/usr/share/infinityos/config_ai*.py
/usr/share/infinityos/config_proton*.py
/usr/share/infinityos/config_backups*.py
/usr/share/infinityos/config_security*.py
/usr/share/infinityos/__pycache__/config_backups*.pyc
/usr/share/infinityos/__pycache__/config_proton*.pyc
/usr/share/infinityos/__pycache__/config_ai*.pyc
/usr/share/infinityos/__pycache__/config_security*.pyc
/usr/libexec/infinity-ai-storage
/usr/libexec/infinityos-repair-system-permissions
/usr/libexec/infinityos-security-helper
/usr/libexec/infinityos-security-monitor
/usr/libexec/__pycache__/infinity-ai-storage*.pyc
/usr/libexec/__pycache__/infinityos-security-*.pyc
/usr/share/infinityos/diagnostics.py
/usr/share/infinityos/__pycache__/config_backend*.pyc
/usr/share/infinityos/__pycache__/diagnostics*.pyc
/usr/share/infinityos/security/
/usr/share/glib-2.0/schemas/org.infinityos.security.gschema.xml
/usr/share/glib-2.0/schemas/org.infinityos.touchpad.gschema.xml
/usr/libexec/infinityos-touchpad-environment
/usr/lib/systemd/user/org.gnome.Shell@.service.d/50-infinityos-touchpad.conf
/usr/share/polkit-1/rules.d/49-infinityos-security.rules
/usr/share/applications/org.infinityos.Config.desktop
/usr/share/applications/org.infinityos.ClamAV.desktop
/usr/share/applications/org.infinityos.Yara.desktop
/usr/share/icons/hicolor/512x512/apps/infinity-config.png
/usr/share/icons/hicolor/512x512/apps/infinity-clamav.png
/usr/share/icons/hicolor/512x512/apps/infinity-yara.png

%changelog
* Mon Oct 19 2026 Infinity OS Contributors <noreply@github.com> - 1.0.0-1
- Add desktop, dock and tweaks configuration interface
