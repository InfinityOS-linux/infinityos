#!/usr/bin/env bash
# Build the staged beta sources in Fedora. Keep Setup and its presenter in sync.
set -euo pipefail
run=${GITHUB_RUN_NUMBER:?}
[[ $run =~ ^[1-9][0-9]*$ ]]
mkdir -p .build/beta-output
for name in infinityos-shell-extensions infinity-setup infinityos-fluxcast; do
    top=$(mktemp -d)
    mkdir -p "$top"/{SOURCES,SPECS}
    cp ".build/rpm/$name/rpmbuild/SOURCES/"*.tar.gz "$top/SOURCES/"
    spec="$top/SPECS/$name.spec"
    sed -e '/^Vendor:/d' -e '/^Name:/a Vendor: InfinityOS' "packages/$name/$name.spec" > "$spec"
    rpmbuild -bb --define "_topdir $top" --define "beta_run $run" \
        --define "infinity_release $((10000000 + run))" \
        --define "dist .fc45.infinityos.$run.beta.1" "$spec"
    cp "$top/RPMS/noarch/"*.rpm .build/beta-output/
done
