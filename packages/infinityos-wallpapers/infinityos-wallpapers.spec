Name:           infinityos-wallpapers
Version:        1.3.0
Release:        %{?infinity_release}%{!?infinity_release:1}%{?dist}
Summary:        Infinity OS desktop wallpapers
License:        GPL-3.0-or-later
URL:            https://github.com/InfinityOS-linux/infinityos
Source0:        infinityos-wallpapers-%{version}.tar.gz
BuildArch:      noarch
BuildRequires:  ImageMagick
Requires:       dconf
Requires:       python3
Requires:       gnome-shell
Requires:       glib2-devel

%description
Infinity OS wallpapers and their GNOME Backgrounds catalog.

%prep
%setup -q

%build
# Match GNOME's unlock blur (radius 90, brightness 0.65) at 1920x1080.
# Cache a half-size backdrop so GDM never needs user files or a live blur.
magick usr/share/backgrounds/infinityos/dark-chroma-parallax.png \
  -resize 960x540 -virtual-pixel edge -blur 0x22.5 -evaluate multiply 0.65 \
  -strip -depth 8 PNG24:usr/share/infinityos/login-background.png

%install
cp -a usr etc %{buildroot}/

%posttrans
dconf update || :
/usr/libexec/infinityos-style-gdm

%transfiletriggerin -- /usr/share/gnome-shell/gnome-shell-theme.gresource
/usr/libexec/infinityos-style-gdm

%transfiletriggerin -- /usr/share/gnome-background-properties/adwaita.xml
# Keep only the blue Adwaita tile hidden, including after gnome-backgrounds updates.
rm -f /usr/share/gnome-background-properties/adwaita.xml

%files
%license /usr/share/licenses/infinityos-wallpapers/COPYING
/usr/share/infinityos/build-revisions/infinityos-wallpapers
/usr/share/backgrounds/infinityos/
/usr/share/infinityos/login-logo.svg
/usr/share/infinityos/login-background.png
/usr/share/gnome-background-properties/00-infinityos.xml
/etc/dconf/db/gdm.d/00-infinityos
/usr/libexec/infinityos-style-gdm
/usr/libexec/infinityos-wallpaper-pack

%changelog
* Fri Dec 25 2026 Infinity OS Contributors <noreply@infinityos.eu> - 1.3.0-1
- Pair adaptive backgrounds, add original 4K collections and verified optional downloads

* Fri Dec 25 2026 Infinity OS Contributors <noreply@infinityos.eu> - 1.2.0-1
- Add six 4K Chroma wallpapers with light and dark variants

* Tue Oct 20 2026 Infinity OS Contributors <noreply@infinityos.eu> - 1.1.0-1
- Add six 4K wallpapers and hide the blue GNOME Adwaita chooser tile

* Wed Oct 14 2026 Infinity OS Contributors <noreply@gitlab.com> - 1.0.0-1
- Add packaged 4K Infinity OS wallpapers
