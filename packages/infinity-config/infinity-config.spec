Name:           infinity-config
Version:        1.0.0
Release:        %{?infinity_release}%{!?infinity_release:1}%{?dist}
Summary:        Infinity OS desktop configuration
License:        GPL-3.0-or-later
URL:            https://github.com/InfinityOS-linux/infinityos
Source0:        infinity-config-%{version}.tar.gz
BuildArch:      noarch
Requires:       systemd
Requires:       python3-gobject
Requires:       gtk4
Requires:       gsettings-desktop-schemas
Requires:       gnome-extensions-app
Requires:       gnome-control-center
Requires:       infinity-setup >= 1.0.0-%{release}
Requires:       infinity-updater >= 1.1.0-%{release}
Requires:       infinityos-shell-extensions

%description
InfinityConfig adjusts Infinity OS desktop and dock settings.

%prep
%setup -q

%build

%install
cp -a usr %{buildroot}/
python3 -m py_compile %{buildroot}/usr/libexec/infinity-ai-storage %{buildroot}/usr/share/infinityos/config_tweaks*.py %{buildroot}/usr/share/infinityos/config_ai*.py %{buildroot}/usr/share/infinityos/config_proton*.py %{buildroot}/usr/share/infinityos/config_backups*.py %{buildroot}/usr/share/infinityos/config_backend.py %{buildroot}/usr/share/infinityos/diagnostics.py

%post
systemctl daemon-reload >/dev/null 2>&1 || :

%preun
if [ "$1" -eq 0 ]; then
    systemctl disable --now infinityos-cec-sleep.service >/dev/null 2>&1 || :
fi

%postun
systemctl daemon-reload >/dev/null 2>&1 || :

%files
%license /usr/share/licenses/infinity-config/COPYING
/usr/share/infinityos/build-revisions/infinity-config
/usr/bin/infinity-config
/usr/share/infinityos/config.py
/usr/share/infinityos/config_backend.py
/usr/share/infinityos/config_tweaks*.py
/usr/share/infinityos/__pycache__/config_tweaks*.pyc
/usr/lib/systemd/system/infinityos-cec-sleep.service
/usr/share/infinityos/config_ai*.py
/usr/share/infinityos/config_proton*.py
/usr/share/infinityos/config_backups*.py
/usr/share/infinityos/__pycache__/config_backups*.pyc
/usr/share/infinityos/__pycache__/config_proton*.pyc
/usr/share/infinityos/__pycache__/config_ai*.pyc
/usr/libexec/infinity-ai-storage
/usr/libexec/__pycache__/infinity-ai-storage*.pyc
/usr/share/infinityos/diagnostics.py
/usr/share/infinityos/__pycache__/config_backend*.pyc
/usr/share/infinityos/__pycache__/diagnostics*.pyc
/usr/share/applications/org.infinityos.Config.desktop
/usr/share/icons/hicolor/512x512/apps/infinity-config.png

%changelog
* Mon Oct 19 2026 Infinity OS Contributors <noreply@github.com> - 1.0.0-1
- Add desktop, dock and tweaks configuration interface
