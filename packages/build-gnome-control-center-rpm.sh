#!/usr/bin/env bash
# Keep Fedora's panel and filesystem packages on the same release.
set -euo pipefail
repo=$(cd "$(dirname "$0")/.." && pwd)
output="$repo/.build/rpm-output"
mkdir -p "$output"
"${CONTAINER_ENGINE:-docker}" run --rm \
  -e INFINITY_PACKAGE_RELEASE="${INFINITY_PACKAGE_RELEASE:-1}" \
  -v "$repo/packages/gnome-control-center:/source:ro" -v "$output:/output" \
  registry.fedoraproject.org/fedora:45 bash -euo pipefail -c '
    dnf -qy install dnf5-plugins fedora-gpg-keys rpm-build gettext tar
    rpmkeys --import /usr/share/pki/rpm-gpg/RPM-GPG-KEY-fedora-45-primary
    top=/build/control-center
    mkdir -p "$top/SOURCES"
    dnf -qy download --srpm --destdir="$top" gnome-control-center
    shopt -s nullglob
    sources=("$top"/gnome-control-center-51.*.src.rpm)
    [[ ${#sources[@]} == 1 ]]
    rpmkeys --checksig "${sources[0]}" | grep -q "digests signatures OK"
    release=$(rpm -qp --qf "%{RELEASE}" "${sources[0]}")
    [[ $release =~ ^[[:alnum:].]+$ && $INFINITY_PACKAGE_RELEASE =~ ^[0-9]+$ ]]
    rpm -i --define "_topdir $top" "${sources[0]}"
    spec="$top/SPECS/gnome-control-center.spec"
    dnf -qy builddep "$spec"
    grep -Eq "^%autosetup .*(-p1)" "$spec"
    cp /source/{maccurves-touchpad.patch,wallpapers.patch,infinity-wallpapers.inc} "$top/SOURCES/"
    tar -C /source -cf "$top/SOURCES/infinityos-translations.tar" translations
    sed -i -e "/^Vendor:/d" \
      -e "/^Release:/cRelease: ${release}.infinityos.${INFINITY_PACKAGE_RELEASE}\nVendor: InfinityOS\nSource906: infinityos-translations.tar\nBuildRequires: gettext tar\nProvides: gnome-control-center-maccurves = 1\nPatch900: maccurves-touchpad.patch\nSource902: infinity-wallpapers.inc\nPatch902: wallpapers.patch" "$spec"
    sed -i "/^%autosetup /a install -m0644 %{SOURCE902} panels/background/infinity-wallpapers.inc" "$spec"
    # Keep upstream translations for existing GNOME messages.
    sed -i "/^%build/i tar -xf %{SOURCE906}\nfor catalog in translations/*.po; do\n    target=po/\$(basename \"\$catalog\")\n    msgcat --use-first \"\$target\" \"\$catalog\" -o merged.po\n    mv merged.po \"\$target\"\ndone" "$spec"
    rpmbuild -ba --define "_topdir $top" "$spec"
    cp "$top/SRPMS"/gnome-control-center-*.src.rpm /output/
    arch=$(uname -m)
    cp "$top/RPMS/$arch"/gnome-control-center-[0-9]*.rpm "$top/RPMS/noarch"/gnome-control-center-filesystem-[0-9]*.rpm /output/
  '
