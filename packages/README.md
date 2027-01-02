# Infinity OS RPM packages

`infinity-config`, `infinity-setup`, `infinity-updater`, `infinityos-repos`, `infinityos-wallpapers`, `infinityos-ramdrive`, and `infinityos-shell-extensions` are `noarch` RPMs. `infinity-terminal` includes the patched Ghostty binary and is built separately for `aarch64` and `x86_64`. InfinityApps replaces the previous application RPM through RPM Obsoletes/Provides. Hidden desktop aliases keep existing user favorites working, while the first-run marker stays in place so an update does not repeat onboarding. The package ships **InfinityApps** (`infinity-setup`) and **InfinityOS Welcome** (`infinity-welcome`). GNOME autostarts the wizard with `infinity-welcome --first-run`.

Each RPM contains the source commit in `/usr/share/infinityos/build-revisions/`.
Commit changes before packaging and publish all source-stamped RPMs from the same commit.
The image build refuses an RPM from a different commit, including an older
published package with the same version number. Build a new image from the
repository's `kiwi-build` wrapper, which uses a fresh source archive.

Edit the app files under `packages/infinity-config/root/`, `packages/infinity-setup/root/`, `packages/infinity-terminal/root/`, or `packages/infinity-updater/root/`. Terminal engine changes belong in `ghostty/ghostty-1.4.0-infinity.patch`. `packages/build-rpm.sh` builds one package locally with Docker. For example:

```sh
packages/build-rpm.sh infinity-config
packages/infinityos-droidloom-presenter/build.sh
packages/build-rpm.sh infinity-setup
packages/build-rpm.sh infinity-updater
packages/build-rpm.sh infinityos-repos
packages/build-rpm.sh infinityos-wallpapers
packages/build-rpm.sh infinityos-ramdrive
packages/build-rpm.sh infinityos-shell-extensions
packages/build-rpm.sh infinityos-fluxcast
INFINITY_GHOSTTY_INSTALL_DIR=/path/to/prebuilt/ghostty/install packages/build-rpm.sh infinity-terminal
```

Without `INFINITY_GHOSTTY_INSTALL_DIR`, the terminal script builds Ghostty from
its pinned upstream source. A prebuilt Ghostty directory must contain
`usr/share/infinityos/ghostty-build-revision` from `ghostty/build-and-stage.sh`
for the same commit, so an old renderer cannot be stamped as new. Set
`INFINITY_TARGET_PLATFORM=linux/arm64` or `linux/amd64` to target the other
architecture. The RPMs are written to `.build/rpm-output/`. Building these
packages does not build an OS image.

To publish another Infinity OS application, add its RPM spec and source, add a job or matrix entry in [the GitHub Actions workflow](../.github/workflows/publish-rpm.yml), and include its name in [the required RPM manifest](source-stamped-rpms.txt) when it becomes required. The publisher automatically places all `noarch` RPMs in both repositories and architecture-specific RPMs in the matching repository. The publisher checks every manifest entry before replacing the repository. Wallpaper sources and the GNOME catalog live in `root/usr/share/backgrounds/infinityos/` and `root/usr/share/infinityos/background-catalog.xml`.

`infinityos-shell-extensions` owns the modified extensions in `root/usr/share/gnome-shell/extensions/` and the GNOME 51 sources in `vendor/gnome-shell/fedora-45/`. Its RPM obsoletes the six matching Fedora extension packages and owns the GNOME/Blur dconf defaults. This keeps extension code and settings at a tested Infinity OS revision during ordinary Fedora updates. Bump the snapshots and RPM together after checking them against the current GNOME Shell, GPaste service, and both supported architectures. GNOME Shell itself is still updated by Fedora, so a new Shell version must be tested before an Infinity OS release.

`gamescope` is built for x86_64 on Fedora 45 from the pinned 3.17.4 upstream archive and matching vkroots, ReShade, libdisplay-info and libliftoff sources. The Infinity OS RPM reverses upstream commit `e383171`, which causes graphical corruption in Steam Big Picture on NVIDIA. `packages/build-gamescope-rpm.sh` verifies SHA-512 checksums for all source archives before building. The pinned libdisplay-info archive is stored beside the spec because the upstream URL has returned a different archive. Its original URL and checksum remain in `packages/gamescope/sources`. The automatic native Steam hook also opts into `infinityos-hdr.patch`. It populates the virtual display’s CTA collection from Wayland target feedback and requests Windows BT.2100 for an unmodified Proton PQ layer when color management v3 advertises the feature. Older hosts retain generic PQ. When rebasing the NVIDIA fix, retain the HDR patch until both paths have equivalent upstream coverage.

Push changes to `main` to run GitHub Actions. It builds the manifest packages and upstream overrides, including the patched x86_64 Gamescope, signs the RPMs and `repomd.xml` with the repository's `RPM_SIGNING_KEY_B64` Actions secret, and publishes each architecture to [Infinity OS GitHub Pages](https://infinityos-linux.github.io/infinityos/rpm/45/). The Infinity OS package release number is 10,000,000 plus the workflow run number, which keeps upgrades newer than packages published by the former GitLab pipeline. The public key fingerprint is `0CEB C668 0F0E F50B D376 CBB0 3471 5734 8035 14AC`. The public key is bundled with the image in `root/etc/pki/rpm-gpg/`. Existing installations configured for GitLab Pages receive a final signed repository configuration update from that repository, which switches them to GitHub Pages; keep the GitLab repository online until this bridge has reached them.

Infinity OS installs `infinityos-repos`, which owns the DNF configuration and public key. A timer initializes trust for signed repository metadata after boot and retries while the network is unavailable. InfinityUpdater checks system RPMs, Flatpaks, and available device firmware through fwupd, then offers installation from its GNOME panel icon. Its window shows live download and installation stages, with item counts when the underlying tool reports them. GNOME Software is included for browsing and installing applications, with its own update checks disabled in the system defaults. Existing installations can add the same repo file and key from this source tree, then run:

```sh
sudo dnf -y --refresh makecache --repo infinityos
sudo dnf install infinityos-repos infinity-config infinity-setup infinity-terminal infinityos-ramdrive infinity-updater infinityos-shell-extensions
sudo dnf upgrade
```

InfinityApps downloads the latest GitHub release RPMs for Storytold apps and OpenGamepadUI when selected. InfinityUpdater checks these directly installed RPMs and supported GitHub AppImages against upstream releases. The streaming services share one launcher update while at least one service is installed. Updating the launcher preserves individual shortcuts. Docker CE is installed from Docker's official Fedora repository, which stays disabled until Docker is selected.

The shell RPM also ships the updated Oh My Zsh and Powerlevel10k tree under `/usr/share/infinityos/zsh-runtime`. On older 2.1 installations it redirects only the original, checksum-matched system loader. Removing the package restores that loader. Edited loaders and home directories are left alone. New images already include the updated tree.

The Sushi build uses the signed Fedora 45 source RPM and verified upstream 51.3 archive. Both architectures use the same source with the existing InfinityOS preview overlays.

See [Beta updates](beta/README.md) for staging packages, promoting changes and restoring stable versions.

## Unitek Y-247A USB audio

`infinity-config` ships a WirePlumber rule for the C-Media USB Audio Device
(`0d8c:0014`) tested on the Unitek Y-247A. Its generic S/PDIF profile leaves
the speaker mixer at its previous level even at 100% desktop volume.
PipeWire's `analog-only.conf` keeps stereo playback and mono microphone input
and lets the volume keys adjust the speaker mixer. The rule takes effect at
the next login without changing saved volume levels. To override this default
for a variant with a digital output, place an empty `61-unitek-y247a-analog.conf`
in `~/.config/wireplumber/wireplumber.conf.d/` and log in again.

## Application maintenance

Run `scripts/check-infinity-catalog` with a user Flathub remote for a live check of both supported architectures. It checks release metadata, the shared streaming launcher, Flatpak IDs and Droidloom feeds. The separate catalog workflow runs weekly, on relevant pushes to main or on request. Network failures are reported separately from the offline source tests.

InfinityUpdater recognizes npm-managed Codex and Claude CLI links under the user's local prefix. It only offers stable newer versions, checks the selected version again before installation and leaves other CLI installations alone. The setup package provides the fixed Proview update helper. The helper accepts the known original 1.19 checksum on each architecture and verifies 1.21 before replacing the old executable. Future releases must refresh the old and new checksum pairs together. The original image manifest records build-time versions.

InfinityTerminal 1.4.0 uses Zig 0.17.0. Apply the consolidated patch with zero fuzz and regenerate GTK resources. Verify the pinned shell and assistant tabs, command and script tabs, pane close confirmation, preferences, split prompt redraw and the Shell pin and hide controls before promotion on each architecture.
