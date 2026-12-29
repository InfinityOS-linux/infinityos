#!/usr/bin/env bash
# Provision only a disposable GitHub-hosted runner. No GitLab token in this step.
set -euo pipefail
[[ $GITHUB_ACTIONS == true && $RUNNER_OS == Linux ]]
sudo apt-get update -qq
sudo apt-get install -qy --no-install-recommends \
    apparmor bubblewrap python3-venv gcc-mingw-w64-x86-64 rpm desktop-file-utils \
    libxcb-cursor0 libxkbcommon-x11-0 libopengl0 libpulse0 libegl1 libnss3 \
    libasound2t64 libxinerama1 libxcursor1 libxi6 libxrandr2 libgl1
# The Ubuntu runner supplies Chrome. Keep the same executable interface that
# the RPM wrapper uses with Fedora Chromium, without installing a Snap.
if [[ ! -x /usr/bin/chromium && ! -x /usr/bin/chromium-browser ]]; then
    sudo ln -s "$(command -v google-chrome)" /usr/bin/chromium
fi
sudo useradd --create-home --shell /bin/bash launcherbuild
# Ubuntu 24.04 restricts capabilities inside new user namespaces. Allow
# just the distribution's Bubblewrap executable to construct test sandboxes.
# Keep the host-wide user namespace policy and all launcher checks intact.
if [[ -f /proc/sys/kernel/apparmor_restrict_unprivileged_userns &&
      $(< /proc/sys/kernel/apparmor_restrict_unprivileged_userns) == 1 ]]; then
    if [[ -f /etc/apparmor.d/bwrap ]]; then
        sudo apparmor_parser -r /etc/apparmor.d/bwrap
    else
        cat > "$RUNNER_TEMP/bwrap.profile" <<'PROFILE'
abi <abi/4.0>,
include <tunables/global>
profile infinityos-builder-bwrap /usr/bin/bwrap flags=(unconfined) {
    userns,
}
PROFILE
        sudo apparmor_parser -r "$RUNNER_TEMP/bwrap.profile"
    fi
fi
sudo install -d /opt/launcher-tools/bin
sudo install -m755 "$(command -v rustup)" /opt/launcher-tools/bin/rustup
for proxy in cargo rustc rustdoc rustfmt cargo-fmt clippy-driver cargo-clippy; do
    sudo ln -s rustup "/opt/launcher-tools/bin/$proxy"
done
sudo install -m644 packages/launcher/{build.sh,diagnose.py} /opt/launcher-tools/
sudo install -d -o launcherbuild -m755 /output
sudo mv "$RUNNER_TEMP/launcher-private" /work
sudo chown -R launcherbuild:launcherbuild /work
# An entirely separate user owns the checkout, has no sudo or docker group,
# and receives neither runner variables nor any checkout credentials.
sudo -u launcherbuild env -i HOME=/home/launcherbuild USER=launcherbuild LANG=C.UTF-8 \
    PATH=/opt/launcher-tools/bin:/usr/bin:/bin REVISION="$REVISION" BUILD_NUMBER="$BUILD_NUMBER" \
    /usr/bin/setpriv --no-new-privs /bin/bash /opt/launcher-tools/build.sh
mkdir -p .build/launcher-import
cp -P /output/launcher.rpm /output/engine.rpm .build/launcher-import/
