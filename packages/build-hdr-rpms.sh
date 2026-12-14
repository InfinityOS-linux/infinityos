#!/usr/bin/env bash
set -euo pipefail
repo=$(cd "$(dirname "$0")/.." && pwd)
output="$repo/.build/hdr-output"
mkdir -p "$output"
"${CONTAINER_ENGINE:-docker}" run --rm \
  -e INFINITY_PACKAGE_RELEASE="${INFINITY_PACKAGE_RELEASE:?CI run number}" \
  -v "$repo/packages:/source:ro" -v "$output:/output" \
  registry.fedoraproject.org/fedora:45 bash -euo pipefail -c '
    dnf -qy install dnf5-plugins fedora-gpg-keys rpm-build git-core
    rpmkeys --import /usr/share/pki/rpm-gpg/RPM-GPG-KEY-fedora-45-primary
    arch=$(uname -m)
    shopt -s nullglob
    for name in mutter gnome-control-center gnome-shell; do
      top="/build/$name"
      mkdir -p "$top/SOURCES"
      dnf -qy download --srpm --destdir="$top" "$name"
      sources=("$top"/"$name"-51.*.src.rpm)
      [[ ${#sources[@]} == 1 ]]
      rpmkeys --checksig "${sources[0]}" | grep -q "digests signatures OK"
      release=$(rpm -qp --qf "%{RELEASE}" "${sources[0]}")
      rpm -i --define "_topdir $top" "${sources[0]}"
      /source/hdr/prepare-spec.sh "$top" "$name" "$release"
      spec="$top/SPECS/$name.spec"
      dnf -qy builddep "$spec"
      rpmbuild -ba --define "_topdir $top" "$spec"
      for file in "$top/RPMS/$arch/"*.rpm; do
        case "$file" in *-debugsource-*|*-debuginfo-*) continue ;; esac
        cp "$file" /output/
      done
      if [[ $arch == x86_64 ]]; then
        cp "$top/SRPMS/"*.src.rpm "$top/RPMS/noarch/"*.rpm /output/
      fi
    done
  '
