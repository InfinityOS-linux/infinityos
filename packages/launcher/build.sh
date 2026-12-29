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
stage 'prepare source' cp -a /src/. /work/
stage 'refresh packages' apt-get update
stage 'install build tools' apt-get install -y --no-install-recommends \
    python3 python3-venv rpm desktop-file-utils binutils ca-certificates openssl \
    gcc-mingw-w64-x86-64 libfontconfig1 libwayland-client0 libxkbcommon0 libx11-6 \
    libxcursor1 libxinerama1 libxrandr2 libxi6 libgl1 libasound2t64 libpulse0 \
    libglib2.0-0t64 libnspr4 libnss3 libxcomposite1 libcups2t64 libdbus-1-3 libdrm2 \
    libegl1 libxdamage1 libxfixes3 libgbm1 libatk-bridge2.0-0t64 libgtk-3-0t64 libxss1 \
    libxcb-cursor0 libxkbcommon-x11-0 libxtst6 libxshmfence1 libvulkan1 libx11-xcb1 libxkbfile1 libopengl0 libxcb-icccm4 libxcb-keysyms1 libxcb-shape0 libxcb-xinerama0 libxcb-xkb1 dbus-x11 xdg-utils chromium
stage 'install pinned Rust components' rustup component add clippy rustfmt
stage 'download pinned engine' python3 tools/dev.py fetch-godot
stage 'build test fixtures' python3 tools/dev.py build-fixtures
stage 'run launcher checks' python3 tools/dev.py check
stage 'check module boundaries' python3 tools/check_module_boundaries.py --build
stage 'build release' python3 tools/dev.py build
stage 'test relocated release' python3 tools/check_module_package.py
stage 'package application' python3 packaging/rpm/build.py
stage 'package engine' python3 packaging/rpm/build.py --engine
stage 'export RPMs' install -m644 rpm/launcher.rpm rpm/engine.rpm /output/
