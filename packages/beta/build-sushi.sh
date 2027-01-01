#!/usr/bin/env bash
# Run in a disposable Fedora 45 builder. Retain the distro dependencies and checks.
set -euo pipefail
run=${GITHUB_RUN_NUMBER:?}
[[ $run =~ ^[1-9][0-9]*$ ]]
top=${1:?RPM build directory}
mkdir -p "$top"/{SOURCES,SPECS}
dnf -qy download --srpm --destdir="$top" sushi
srpm=("$top"/sushi-51.2-*.src.rpm)
[[ ${#srpm[@]} == 1 ]]
rpmkeys --checksig "${srpm[0]}" | grep -q 'digests signatures OK'
rpm -i --define "_topdir $top" "${srpm[0]}"
spec="$top/SPECS/sushi.spec"
grep -Eq '^Version: +51\.2$' "$spec"
sed -i -e '/^Vendor:/d' -e 's/^Version:.*/Version: 51.3/' \
    -e "s/^Release:.*/Release: 1.fc45.infinityos.$run.beta.1\nVendor: InfinityOS/" "$spec"
archive="$top/SOURCES/sushi-51.3.tar.xz"
curl -fsSL --retry 3 https://download.gnome.org/sources/sushi/51/sushi-51.3.tar.xz -o "$archive"
echo "c63d7e86eaa8f0a87b456c0f6d55c485b295f6d724289388d2822f79b9e489b5  $archive" | sha256sum -c -
dnf -qy builddep "$spec"
rpmbuild -ba --define "_topdir $top" "$spec"
