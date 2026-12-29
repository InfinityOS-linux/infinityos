#!/usr/bin/env bash
# Run as an unprivileged user on the disposable VM.
set -euo pipefail
cd /work
# Prefix tests require the desktop default, without group-writable directories.
umask 022
export RUSTUP_TOOLCHAIN=1.95.0
export INFINITY_RPM_BUILD=1
export GODOT_BIN=/work/.tools/godot/godot
export CI_COMMIT_SHA="$REVISION" CI_PIPELINE_ID="$BUILD_NUMBER"
export CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0
export CARGO_TERM_COLOR=never
# The public log gets fixed stage names only, even when a compiler emits source.
stage() {
    local title=$1
    shift
    printf 'Launcher Beta: %s\n' "$title"
    if ! "$@" > $HOME/launcher-stage.log 2>&1; then
        printf 'Failed at %s\n' "$title" >&2
        if [ -x /usr/bin/python3 ]; then
            python3 -I /opt/launcher-tools/diagnose.py < $HOME/launcher-stage.log 2>/dev/null || :
        fi
        exit 1
    fi
}
echo 'Launcher Beta: check test sandbox'
bwrap --unshare-user --unshare-pid --unshare-net \
    --unshare-ipc --unshare-uts --ro-bind /usr /usr --symlink usr/lib /lib \
    --symlink usr/lib64 /lib64 --proc /proc --dev /dev /usr/bin/true
stage 'install pinned toolchain' rustup toolchain install 1.95.0 --profile minimal --component clippy,rustfmt --no-self-update
stage 'download pinned engine' python3 tools/dev.py fetch-godot
stage 'build test fixtures' python3 tools/dev.py build-fixtures
stage 'run launcher checks' python3 tools/dev.py check
stage 'check module boundaries' python3 tools/check_module_boundaries.py --build
stage 'build release' python3 tools/dev.py build
stage 'test relocated release' python3 tools/check_module_package.py
stage 'package application' python3 packaging/rpm/build.py
stage 'package engine' python3 packaging/rpm/build.py --engine
stage 'export RPMs' install -m644 rpm/launcher.rpm rpm/engine.rpm /output/
