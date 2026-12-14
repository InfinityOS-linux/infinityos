#!/usr/bin/env bash
# Called only for a noarch package with a matching overlay, after its stable build.
set -euo pipefail
name=${1:?package}
run=${GITHUB_RUN_NUMBER:?run number}
[[ $name =~ ^[a-z][a-z0-9-]*$ && $run =~ ^[1-9][0-9]*$ ]]
top=${2:?new build directory}
spec="$top/SPECS/$name.spec"
mkdir -p "$top"/{SOURCES,SPECS}
cp ".build/rpm/$name/rpmbuild/SOURCES/"*.tar.gz "$top/SOURCES/"
cp "packages/$name/$name.spec" "$spec"
cp "packages/beta/$name.patch" "$top/SOURCES/beta.patch"
grep -Eq '^BuildArch: +noarch$' "$spec"
grep -qx '%setup -q' "$spec"
# Keep lockstep dependencies (e.g. the native presenter) on this run's stable EVR.
stable="$((10000000 + run))%{?dist}"
sed -i -e '/^Vendor:/d' -e "/^Requires:/s/%{release}/$stable/g" \
  -e "/^Release:/cRelease: $stable.infinityos.$run.beta.1\nVendor: InfinityOS\nPatch901: beta.patch" \
  -e '/^%setup -q$/a%patch -P 901 -p4' "$spec"
# Share exists only in the beta overlay. The regular shell RPM needs no extra plugins.
if [[ $name == infinityos-shell-extensions && -f packages/beta/share/share.py ]]; then
  cp packages/beta/share/share.py "$top/SOURCES/infinityos-share.py"
  sed -i -e '/^Source0:/aSource902: infinityos-share.py\nRequires: libnice-gstreamer1, libsoup3, libadwaita, gtk4' \
    -e '/^%install$/ainstall -Dm644 %{SOURCE902} %{buildroot}/usr/libexec/infinityos-share.py' \
    -e '/^%files$/a/usr/libexec/infinityos-share.py' "$spec"
fi
rpmbuild -bb --define "_topdir $top" "$spec"
mkdir -p .build/beta-output
cp "$top/RPMS/noarch/"*.rpm .build/beta-output/
