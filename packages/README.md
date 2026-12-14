# Infinity OS RPM packages

`infinity-config`, `infinity-setup`, `infinity-updater`, `infinityos-repos`, `infinityos-wallpapers`, `infinityos-ramdrive`, and `infinityos-shell-extensions` are `noarch` RPMs. `infinity-terminal` includes the patched Ghostty binary and is built separately for `aarch64` and `x86_64`. InfinityApps replaces the previous application RPM through RPM Obsoletes/Provides. Hidden desktop aliases keep existing user favorites working, while the first-run marker stays in place so an update does not repeat onboarding. The package ships **InfinityApps** (`infinity-setup`) and **InfinityOS Welcome** (`infinity-welcome`). GNOME autostarts the wizard with `infinity-welcome --first-run`.

Each RPM contains the source commit in `/usr/share/infinityos/build-revisions/`.
Commit changes before packaging and publish all source-stamped RPMs from the same commit.
The image build refuses an RPM from a different commit, including an older
published package with the same version number. Build a new image from the
repository's `kiwi-build` wrapper, which uses a fresh source archive.

Edit the app files under `packages/infinity-config/root/`, `packages/infinity-setup/root/`, `packages/infinity-terminal/root/`, or `packages/infinity-updater/root/`. Terminal engine changes belong in `ghostty/ghostty-1.3.1-infinity.patch`. `packages/build-rpm.sh` builds one package locally with Docker. For example:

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

To publish another Infinity OS application, add its RPM spec and source, add a job or matrix entry in [the GitHub Actions workflow](../.github/workflows/publish-rpm.yml), and include its name in `publish-repo.sh` when it becomes required. The publisher automatically places all `noarch` RPMs in both repositories and architecture-specific RPMs in the matching repository. All eight RPMs remain required so a partial workflow cannot replace the published repository. Wallpaper sources and the GNOME catalog live in `root/usr/share/backgrounds/infinityos/` and `root/usr/share/infinityos/background-catalog.xml`.

`infinityos-shell-extensions` owns the modified extensions in `root/usr/share/gnome-shell/extensions/` and the GNOME 51 sources in `vendor/gnome-shell/fedora-45/`. Its RPM obsoletes the six matching Fedora extension packages and owns the GNOME/Blur dconf defaults. This keeps extension code and settings at a tested Infinity OS revision during ordinary Fedora updates. Bump the snapshots and RPM together after checking them against the current GNOME Shell, GPaste service, and both supported architectures. GNOME Shell itself is still updated by Fedora, so a new Shell version must be tested before an Infinity OS release.

`gamescope` is built for x86_64 on Fedora 45 from the signed 3.16.31 Fedora source RPM and pinned dependency archives. The Infinity OS RPM reverses upstream commit `e383171`, which causes graphical corruption in Steam Big Picture on NVIDIA. `packages/build-gamescope-rpm.sh` verifies the Fedora signature and the dependency archive checksums before building. The automatic native Steam hook also opts into `infinityos-hdr.patch`. It populates the virtual display’s CTA collection from Wayland target feedback and requests Windows BT.2100 for an unmodified Proton PQ layer when color management v3 advertises the feature. Older hosts retain generic PQ. When rebasing the NVIDIA fix, retain the HDR patch until both paths have equivalent upstream coverage.

Push changes to `main` to run GitHub Actions. It builds all eight Infinity OS packages plus the patched x86_64 Gamescope, signs the RPMs and `repomd.xml` with the repository's `RPM_SIGNING_KEY_B64` Actions secret, and publishes each architecture to [Infinity OS GitHub Pages](https://infinityos-linux.github.io/infinityos/rpm/45/). The Infinity OS package release number is 10,000,000 plus the workflow run number, which keeps upgrades newer than packages published by the former GitLab pipeline. The public key fingerprint is `0CEB C668 0F0E F50B D376 CBB0 3471 5734 8035 14AC`. The public key is bundled with the image in `root/etc/pki/rpm-gpg/`. Existing installations configured for GitLab Pages receive a final signed repository configuration update from that repository, which switches them to GitHub Pages; keep the GitLab repository online until this bridge has reached them.

Infinity OS installs `infinityos-repos`, which owns the DNF configuration and public key. A timer initializes trust for signed repository metadata after boot and retries while the network is unavailable. InfinityUpdater checks system RPMs, Flatpaks, and available device firmware through fwupd, then offers installation from its GNOME panel icon. Its window shows live download and installation stages, with item counts when the underlying tool reports them. GNOME Software is included for browsing and installing applications, with its own update checks disabled in the system defaults. Existing installations can add the same repo file and key from this source tree, then run:

```sh
sudo dnf -y --refresh makecache --repo infinityos
sudo dnf install infinityos-repos infinity-config infinity-setup infinity-terminal infinityos-ramdrive infinity-updater infinityos-shell-extensions
sudo dnf upgrade
```

InfinityApps downloads the latest GitHub release RPMs for Storytold apps and OpenGamepadUI when selected. These third-party RPMs are installed directly, so their future upgrades do not come from the Infinity OS repository. Docker CE is installed from Docker's official Fedora repository, which stays disabled until Docker is selected.

See [Beta updates](beta/README.md) for staging packages, promoting changes and restoring stable versions.
