Name:           infinityos-fluxcast
Version:        0.3.1
Release:        %{?infinity_release}%{!?infinity_release:1}%{?dist}
Summary:        Wireless display casting for Infinity OS
License:        GPL-3.0-or-later AND MIT AND LGPL-3.0-or-later
URL:            https://github.com/IlyaP358/fluxcast
Source0:        infinityos-fluxcast-%{version}.tar.gz
BuildArch:      noarch
Provides:       fluxcast = %{version}-%{release}
Requires:       python3
Requires:       python3-dbus-next
Requires:       python3-casttube
Requires:       python3-dateutil
Requires:       python3-gobject
Requires:       python3-ifaddr
Requires:       python3-lxml
Requires:       python3-pillow
Requires:       python3-protobuf
Requires:       python3-requests
Requires:       python3-six
Requires:       python3-tkinter
Requires:       python3-xlib
Requires:       python3-zeroconf
Requires:       gtk3
Requires:       libayatana-appindicator-gtk3
Requires:       libnotify
Requires:       NetworkManager-wifi
Requires:       wpa_supplicant
Requires:       iw
Requires:       iproute
Requires:       glib2
Requires:       ffmpeg
Requires:       gstreamer1
Requires:       gstreamer1-plugins-base
Requires:       gstreamer1-plugins-good
Requires:       gstreamer1-plugins-bad-free
Requires:       gstreamer1-plugins-ugly
Requires:       gstreamer1-plugin-libav
Requires:       pipewire-gstreamer
Requires:       pulseaudio-utils
Requires:       xdg-desktop-portal-gnome
Requires:       xrandr

%description
FluxCast mirrors the desktop over Miracast, DLNA or Google Cast. The Infinity
OS Cast submenu uses the GNOME ScreenCast portal to let the user choose the
display to share.

%prep
%setup -q

%build

%install
cp -a usr %{buildroot}/

%files
%{_bindir}/fluxcast
%{_datadir}/applications/fluxcast.desktop
%{_datadir}/icons/hicolor/512x512/apps/fluxcast.png
%{_datadir}/fluxcast/
%{_datadir}/infinityos/build-revisions/infinityos-fluxcast
%license %{_datadir}/licenses/infinityos-fluxcast/
