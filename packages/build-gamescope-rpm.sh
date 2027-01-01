#!/usr/bin/env bash
set -euo pipefail

repo=$(cd "$(dirname "$0")/.." && pwd)
work=${INFINITY_GAMESCOPE_WORK_DIR:-"$repo/.build/rpm/gamescope"}
rm -rf "$work"
mkdir -p "$work/RPMS"

docker run --rm --platform linux/amd64 -e INFINITY_BETA_RUN \
  -v "$repo/packages/gamescope:/source:ro" \
  -v "$work/RPMS:/output" \
  fedora:45 bash -euo pipefail -c '
    dnf -y install curl dnf5-plugins fedora-gpg-keys rpm-build
    rpmkeys --import /usr/share/pki/rpm-gpg/RPM-GPG-KEY-fedora-45-primary
    mkdir -p /build/rpmbuild/SOURCES
    version=$(sed -n "s/^Version:[[:blank:]]*//p" /source/gamescope.spec)
    cp /source/*.patch /source/stb.pc /build/rpmbuild/SOURCES/
    while read -r checksum filename url; do
      # The upstream libdisplay-info archive URL can return a different release.
      if [[ $filename == libdisplay-info-c67a3e9.tar.gz ]]; then
        cp "/source/$filename" "/build/rpmbuild/SOURCES/$filename"
      else
        curl -fsSL --retry 3 "$url" -o "/build/rpmbuild/SOURCES/$filename"
      fi
      printf "%s  %s\n" "$checksum" "/build/rpmbuild/SOURCES/$filename" | sha512sum -c -
    done < /source/sources
    dnf -y builddep /source/gamescope.spec
    dist=.fc45${INFINITY_BETA_RUN:+.infinityos.$INFINITY_BETA_RUN.beta.1}
    rpmbuild -ba --define "dist $dist" --define "_topdir /build/rpmbuild" /source/gamescope.spec
    rpmfile=(/build/rpmbuild/RPMS/x86_64/gamescope-"$version"-*.x86_64.rpm)
    [[ ${#rpmfile[@]} -eq 1 ]]
    [[ $(rpm -qp --qf "%{NAME} %{VERSION}-%{RELEASE} %{ARCH}" "${rpmfile[0]}") == "gamescope $version-2.infinityos$dist x86_64" ]]
    rpm_files=$(rpm -qpl "${rpmfile[0]}")
    grep -qx /usr/bin/gamescope <<< "$rpm_files"
    cp -a "${rpmfile[0]}" /output/
    cp /build/rpmbuild/SRPMS/*.rpm /output/
  '

mkdir -p "$repo/.build/rpm-output"
find "$work/RPMS" -name '*.rpm' -exec cp -f {} "$repo/.build/rpm-output/" \;
