#!/usr/bin/env bash
# Build the matching Fedora driver, tools and development files together.
set -euo pipefail
repo=$(cd "$(dirname "$0")/.." && pwd)
output="$repo/.build/rpm-output"
mkdir -p "$output"
"${CONTAINER_ENGINE:-docker}" run --rm \
  -e INFINITY_BETA_RUN -e INFINITY_PACKAGE_RELEASE="${INFINITY_PACKAGE_RELEASE:-1}" \
  -v "$repo/packages/libinput:/source:ro" -v "$output:/output" \
  registry.fedoraproject.org/fedora:45 bash -euo pipefail -c '
    dnf -qy install dnf5-plugins fedora-gpg-keys rpm-build
    rpmkeys --import /usr/share/pki/rpm-gpg/RPM-GPG-KEY-fedora-45-primary
    mkdir -p /build/rpmbuild/SOURCES
    dnf -qy download --srpm --destdir=/build libinput
    shopt -s nullglob
    sources=(/build/libinput-*.src.rpm)
    [[ ${#sources[@]} == 1 ]]
    rpmkeys --checksig "${sources[0]}" | grep -q "digests signatures OK"
    release=$(rpm -qp --qf "%{RELEASE}" "${sources[0]}")
    [[ $release =~ ^[[:alnum:].]+$ && $INFINITY_PACKAGE_RELEASE =~ ^[0-9]+$ ]]
    rpm -i --define "_topdir /build/rpmbuild" "${sources[0]}"
    spec=/build/rpmbuild/SPECS/libinput.spec
    cp /source/libinput-macos-touchpad-accel.patch /source/COPYING.maccurves /build/rpmbuild/SOURCES/
    grep -Eq "^%autosetup .*(-p1)" "$spec"
    sed -i -e "/^Vendor:/d" \
      -e "/^Release:/cRelease: ${release}.infinityos.${INFINITY_PACKAGE_RELEASE}${INFINITY_BETA_RUN:+.beta.1}\nVendor: InfinityOS\nProvides: libinput-maccurves = 1\nPatch900: libinput-macos-touchpad-accel.patch\nSource900: COPYING.maccurves" \
      -e "/^License:/s/$/ AND AGPL-3.0-only/" \
      -e "/^%autosetup /a cp %{SOURCE900} COPYING.maccurves" \
      -e "/^%files$/a %license COPYING.maccurves" "$spec"
    dnf -qy builddep "$spec"
    rpmbuild -ba --define "_topdir /build/rpmbuild" "$spec"
    arch=$(uname -m)
    for name in libinput libinput-devel libinput-utils libinput-test; do
      files=(/build/rpmbuild/RPMS/"$arch"/"$name"-[0-9]*."$arch".rpm)
      [[ ${#files[@]} == 1 ]]
      cp "${files[0]}" /output/
    done
    cp /build/rpmbuild/SRPMS/libinput-*.src.rpm /output/
  '
