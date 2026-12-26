#!/usr/bin/env bash
# Apply only to the matching Fedora 45 source trees. Never guess at a rebase.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
top=${1:?RPM build directory}
name=${2:?source package}
release=${3:?Fedora release}
run=${INFINITY_PACKAGE_RELEASE:?CI run number}
[[ $release =~ ^[[:alnum:].]+$ && $run =~ ^[1-9][0-9]*$ ]]
suffix=".infinityos.$run"
case $(<"$here/channel") in
  beta) suffix+=.beta.1 ;;
  stable) ;;
  *) exit 2 ;;
esac
spec="$top/SPECS/$name.spec"
case "$name" in
  mutter)
    version=51.2
    grep -q '^%autosetup -S git ' "$spec"
    grep -qx '%{_bindir}/mutter' "$spec"
    sed -i -e 's/^%global wayland_protocols_version 1.48$/%global wayland_protocols_version 1.49/' \
      -e '/^%{_bindir}\/mutter$/a%{_bindir}/mutter-hdr-calibrate\n%{_bindir}/mutter-hdr-capture\n%{_libexecdir}/mutter-hdr-reader' "$spec"
    cp "$here/mutter-window-coverage.patch" "$top/SOURCES/"
    extra="Patch900: mutter-window-coverage.patch\nProvides: infinityos-hdr-mutter = $run\nRequires: python3-gobject\nRequires: libportal\nRecommends: /usr/bin/ffmpeg" ;;
  gnome-shell)
    version=51.2
    grep -q '^%autosetup -S git ' "$spec"
    extra="BuildRequires: pkgconfig(libpng) >= 1.6.45\nRequires: infinityos-hdr-mutter = $run" ;;
  gnome-control-center)
    version=51.2.1
    grep -q '^%autosetup -p1 ' "$spec"
    cp "$here/../gnome-control-center/"{maccurves-touchpad.patch,wallpapers.patch,infinity-wallpapers.inc} "$top/SOURCES/"
    sed -i '/^%autosetup -p1 /a install -m0644 %{SOURCE902} panels/background/infinity-wallpapers.inc' "$spec"
    extra="Source902: infinity-wallpapers.inc\nPatch902: wallpapers.patch\nProvides: gnome-control-center-maccurves = 1\nPatch900: maccurves-touchpad.patch\nRequires: infinityos-hdr-mutter = $run" ;;
  *) exit 2 ;;
esac
[[ $(awk '/^Version:/ {print $2; exit}' "$spec") == "$version" ]]
patch="$name-$version-hdr.patch"
cp "$here/$patch" "$top/SOURCES/"
sed -i -e '/^Vendor:/d' \
  -e "/^Release:/cRelease: $release$suffix\nVendor: InfinityOS\n$extra\nPatch901: $patch" "$spec"
