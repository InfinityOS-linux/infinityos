#!/usr/bin/env bash
set -euo pipefail

repo=$(cd "$(dirname "$0")/../.." && pwd)
revision=$("$repo/scripts/infinityos-source-revision" "$repo")
name=infinityos-droidloom-presenter
work="$repo/.build/rpm/$name"
dest="$repo/.build/rpm-output"
mkdir -p "$work/SOURCES" "$dest"
spec="$repo/packages/$name/$name.spec"
commit=$(awk '$2 == "commit" {print $3}' "$spec")
archive="droidloom-$commit.tar.gz"
curl -fsSL --retry 3 "https://codeload.github.com/denialwm/droidloom/tar.gz/$commit" -o "$work/SOURCES/$archive"
echo "5b5b85715b78e54e8df2f37c311eea47e4d76e575ee663387cfe26688974f800  $work/SOURCES/$archive" | sha256sum -c -
cp "$repo/packages/$name/"{infinityos-droidloom-generator,nvidia-gnome.patch} "$work/SOURCES/"
docker run --rm -v "$work:/rpm" -v "$spec:/presenter.spec:ro" \
    -e "REVISION=$revision" -e "RELEASE=${INFINITY_PACKAGE_RELEASE:-1}" \
    fedora:45 bash -euc '
        dnf -qy install rpm-build cargo rust gcc pkgconf-pkg-config mesa-libgbm-devel libxkbcommon-devel wayland-devel patch
        rpmbuild -ba --define "_topdir /rpm" --define "infinity_revision $REVISION" \
            --define "infinity_release $RELEASE" /presenter.spec
    '
cp "$work"/RPMS/*/*.rpm "$dest/"
if [[ $(uname -m) == x86_64 ]]; then
    cp "$work"/SRPMS/*.src.rpm "$dest/"
fi
