#!/usr/bin/env bash
# Isolated checkout and output, one job per native architecture. Never sign here.
set -euo pipefail
run=${GITHUB_RUN_NUMBER:?}
arch=$(uname -m)
[[ $run =~ ^[1-9][0-9]*$ && $arch =~ ^(x86_64|aarch64)$ ]]
export INFINITY_BETA_RUN=$run
mkdir -p .build/beta-output
if [[ $arch == x86_64 ]]; then
    for name in infinityos-shell-extensions infinity-setup infinityos-fluxcast; do
        packages/build-rpm.sh "$name"
    done
    docker run --rm -e GITHUB_RUN_NUMBER -v "$PWD:/work" -w /work fedora:45 bash -ec '
        dnf -qy install rpm-build python3 python3-gobject librsvg2 bsdtar gettext
        packages/beta/build-noarch.sh
    '
    packages/build-gamescope-rpm.sh
fi
INFINITY_PACKAGE_RELEASE="$((10000000 + run))" packages/infinityos-droidloom-presenter/build.sh
INFINITY_PACKAGE_RELEASE=$run packages/build-libinput-rpm.sh
docker run --rm -e GITHUB_RUN_NUMBER -v "$PWD:/work" -w /work fedora:45 bash -ec '
    dnf -qy install dnf5-plugins fedora-gpg-keys rpm-build curl
    rpmkeys --import /usr/share/pki/rpm-gpg/RPM-GPG-KEY-fedora-45-primary
    packages/build-sushi-rpm.sh /build beta
    arch=$(uname -m)
    cp /build/RPMS/"$arch"/sushi-[0-9]*."$arch".rpm .build/rpm-output/
    if [[ $arch == x86_64 ]]; then cp /build/SRPMS/*.src.rpm .build/rpm-output/; fi
'
cp .build/rpm-output/*."$arch".rpm .build/beta-output/
if [[ $arch == x86_64 ]]; then cp .build/rpm-output/*.src.rpm .build/beta-output/; fi
