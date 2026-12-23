#!/usr/bin/env bash
set -euo pipefail

description=${1:?Pass the prepared KIWI description directory}
repo=$(cd "$(dirname "$0")/.." && pwd)
revision=$("$repo/scripts/infinityos-source-revision" "$repo")
work=${INFINITY_GHOSTTY_WORK_DIR:-"$repo/../build/ghostty"}
mkdir -p "$work/source" "$work/install"
builder=${INFINITY_GHOSTTY_BUILDER_IMAGE:-infinityos-ghostty-builder:f45}
platform_args=()
if [[ -n ${INFINITY_TARGET_PLATFORM:-} ]]; then
	platform_args=(--platform "$INFINITY_TARGET_PLATFORM")
fi
if [[ -z ${INFINITY_GHOSTTY_BUILDER_IMAGE:-} ]]; then
	docker build ${platform_args[@]+"${platform_args[@]}"} -t "$builder" -f "$repo/ghostty/Dockerfile" "$repo/ghostty"
fi
image_id=$(docker image inspect --format '{{.Id}}' "$builder")
image_arch=$(docker image inspect --format '{{.Architecture}}' "$builder")
cache_key=$(python3 "$repo/ghostty/cache-key.py" "$image_id" "${INFINITY_TARGET_PLATFORM:-$image_arch}")
cache=${INFINITY_GHOSTTY_CACHE_DIR:-"$repo/.build/ghostty-cache"}/$cache_key
if [[ -x "$cache/usr/bin/ghostty" && -d "$cache/usr/share/ghostty" ]]; then
    rm -rf "$work/install/usr"
    cp -a "$cache/usr" "$work/install/usr"
    printf 'Reusing verified renderer identity %s\n' "$cache_key"
else
archive="$work/ghostty-1.4.0.tar.gz"
if [[ ! -f "$archive" ]]; then
	curl -fL --retry 3 'https://release.files.ghostty.org/1.4.0/ghostty-1.4.0.tar.gz' -o "$archive"
fi
python3 - "$archive" <<'PY'
import hashlib, pathlib, sys
actual = hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest()
assert actual == 'cb188ac6c3a8278d5fd7bfef15d8c017104c87f638b5560eb38024a71ae0f005', actual
PY

rm -rf "$work/source/ghostty-1.4.0" "$work/install/usr"
tar -xzf "$archive" -C "$work/source"
patch --batch --fuzz=0 -d "$work/source/ghostty-1.4.0" -p1 < "$repo/ghostty/ghostty-1.4.0-infinity.patch"
rm -f "$work/source/ghostty-1.4.0/src/apprt/gtk/ghostty_resources.c" \
	"$work/source/ghostty-1.4.0/src/apprt/gtk/ghostty_resources.h"

# translate-c normally clones Aro from Codeberg. The hosted builders can
# fail Git protocol negotiation there. Seed the exact Zig dependency from
# the checked-in source archive, preserving the manifest's package ID.
aro="$repo/ghostty/aro-d0c8c4d9.tar.xz"
printf '%s  %s\n' 4602b792836cb87379c1e834ebf1fcfb2a1e9a1466661d0a8aa841703804fa0c "$aro" | sha256sum --check
mkdir -p "$work/source/ghostty-1.4.0/zig-pkg"
tar -xJf "$aro" -C "$work/source/ghostty-1.4.0/zig-pkg"

docker run --rm ${platform_args[@]+"${platform_args[@]}"} \
	-v "$work/source/ghostty-1.4.0:/src" \
	-v "$work/install:/out" \
	-v infinityos-zig-017-cache:/root/.cache/zig \
	-w /src "$builder" \
	bash -lc 'DESTDIR=/out zig build --prefix /usr -Doptimize=ReleaseFast -Dcpu=baseline -Dversion-string=1.4.0'

mkdir -p "$(dirname "$cache")"
cache_stage=$(mktemp -d "${cache}.XXXXXX")
cp -a "$work/install/usr" "$cache_stage/usr"
chmod 755 "$cache_stage"
# A complete install tree becomes visible atomically.
if [[ ! -d "$cache" ]]; then
    mv "$cache_stage" "$cache"
else
    rm -rf "$cache_stage"
fi
fi

target="$description/usr"
install -d "$target/libexec/infinityos" "$target/share"
install -m 0755 "$work/install/usr/bin/ghostty" "$target/libexec/infinityos/ghostty"
cp -a "$work/install/usr/share/ghostty" "$target/share/ghostty"
if [[ -d "$work/install/usr/share/terminfo" ]]; then
	cp -a "$work/install/usr/share/terminfo" "$target/share/terminfo"
fi
install -d "$work/install/usr/share/infinityos"
printf '%s\n' "$revision" > "$work/install/usr/share/infinityos/ghostty-build-revision"
printf 'Staged InfinityTerminal from Ghostty 1.4.0 for %s\n' "$(docker run --rm ${platform_args[@]+"${platform_args[@]}"} "$builder" uname -m)"
