#!/usr/bin/env bash
# Executed inside a disposable runner container with no credentials.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive INFINITY_RPM_BUILD=1
export GODOT_BIN=/work/.tools/godot/godot
export CI_COMMIT_SHA="$REVISION" CI_PIPELINE_ID="$BUILD_NUMBER"
export CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0
export CARGO_TERM_COLOR=never
# The public log gets fixed stage names only, even when a compiler emits source.
stage() {
    local title=$1
    shift
    printf 'Launcher Beta: %s\n' "$title"
    if ! "$@" > /tmp/launcher-stage.log 2>&1; then
        printf 'Failed at %s\n' "$title" >&2
        if [ -x /usr/bin/python3 ]; then
            python3 -I /diagnose.py < /tmp/launcher-stage.log 2>/dev/null || :
        fi
        exit 1
    fi
}
stage 'check nested test sandbox' bwrap --unshare-user --unshare-pid --unshare-net \
    --unshare-ipc --unshare-uts --ro-bind /usr /usr --symlink usr/lib /lib \
    --symlink usr/lib64 /lib64 --proc /proc --dev /dev /usr/bin/true
stage 'prepare source' cp -R /src/. /work/
stage 'download pinned engine' python3 tools/dev.py fetch-godot
stage 'build test fixtures' python3 tools/dev.py build-fixtures
stage 'run launcher checks' python3 tools/dev.py check
stage 'check module boundaries' python3 tools/check_module_boundaries.py --build
stage 'build release' python3 tools/dev.py build
stage 'test relocated release' python3 tools/check_module_package.py
stage 'package application' python3 packaging/rpm/build.py
stage 'package engine' python3 packaging/rpm/build.py --engine
stage 'export RPMs' install -m644 rpm/launcher.rpm rpm/engine.rpm /output/
