#!/usr/bin/env bash
set -euo pipefail

repo=$(cd "$(dirname "$0")/../.." && pwd)
revision=$("$repo/scripts/infinityos-source-revision" "$repo")
name=infinityos-droidloom-presenter
work="$repo/.build/rpm/$name"
dest="$repo/.build/rpm-output"
mkdir -p "$work/SOURCES" "$dest"
spec="$repo/packages/$name/$name.spec"
commit=$(awk '$1 == "%global" && $2 == "commit" {print $3}' "$spec")
[[ $commit =~ ^[0-9a-f]{40}$ ]]
archive="droidloom-$commit.tar.gz"
curl -fsSL --retry 3 "https://codeload.github.com/denialwm/droidloom/tar.gz/$commit" -o "$work/SOURCES/$archive"
echo "81a6364557e39f006d0c6c3b6056a5980e219ed976f16b57b51b657e9e4e694d  $work/SOURCES/$archive" | sha256sum -c -
legacy=$(awk '$1 == "%global" && $2 == "legacy" {print $3}' "$spec")
[[ $legacy =~ ^[0-9a-f]{40}$ ]]
archive="droidloom-$legacy.tar.gz"
curl -fsSL --retry 3 "https://codeload.github.com/denialwm/droidloom/tar.gz/$legacy" -o "$work/SOURCES/$archive"
echo "5b5b85715b78e54e8df2f37c311eea47e4d76e575ee663387cfe26688974f800  $work/SOURCES/$archive" | sha256sum -c -
cp "$repo/packages/$name/"{infinityos-droidloom-generator,nvidia-gnome.patch,nvidia-gnome-66.patch} "$work/SOURCES/"
docker run --rm -v "$work:/rpm" -v "$spec:/presenter.spec:ro" \
    -e INFINITY_BETA_RUN -e "REVISION=$revision" -e "RELEASE=${INFINITY_PACKAGE_RELEASE:-1}" \
    fedora:45 bash -euc '
        dnf -qy install rpm-build cargo rust gcc pkgconf-pkg-config mesa-libgbm-devel libxkbcommon-devel wayland-devel patch
        rpmbuild -ba --define "_topdir /rpm" --define "infinity_revision $REVISION" \
            --define "dist .fc45${INFINITY_BETA_RUN:+.infinityos.$INFINITY_BETA_RUN.beta.1}" --define "infinity_release $RELEASE" /presenter.spec
    '
cp "$work"/RPMS/*/*.rpm "$dest/"
if [[ $(uname -m) == x86_64 ]]; then
    cp "$work"/SRPMS/*.src.rpm "$dest/"
fi
