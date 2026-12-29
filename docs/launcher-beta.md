# Infinity Launcher Beta

The game library uses the package name `infinity-game-launcher-beta` and desktop ID
`eu.infinityos.InfinityLauncher.desktop`. The legacy `infinity-launcher` name belongs
to Infinity Setup. Both Infinity GNOME images include the game library on x86_64.

Chromium installs alongside Launcher Beta. Its shortcut appears in **System**
in the app grid. The separate Chromium Flatpak keeps its own placement.

On existing x86_64 desktops, the first update of `infinityos-shell-extensions`
that includes GameHelper recommends Launcher Beta. With the default DNF settings,
InfinityUpdater installs the launcher and its engine in that same transaction.
The OS Beta Updates switch can stay off. Later releases appear under **System
packages**. The launcher can be removed independently of the desktop.

DNF respects disabled weak dependencies and skips the launcher if its dependencies
cannot be resolved. In either case, or to reinstall after removal, run
`sudo dnf install infinity-game-launcher-beta` after publication.

GNOME adds the icon once on first login or first launch. Unpinning survives upgrades.
GameHelper prefers that desktop ID, falling back to the debug app when absent.
Hold PS, Xbox or Steam for about a second to start or focus the launcher.
Each controller connection shows a short card with the matching shortcuts,
including controllers already connected at login. Hold View or Share for one
second to toggle mouse mode. Use View + X or the equivalent shown on the card
for the keyboard. Desktop shortcuts work with the launcher closed. GameHelper
uses the gamepad profile while handling a Steam Controller on the desktop and
releases it for gameplay. The full tutorial is reserved for launcher sessions. Sign out and
back in after updating GameHelper. A locally installed extension with the same
UUID takes precedence over the system copy.

## Build and update path

GitLab remains the private source of the launcher. GitHub Actions reads the
head of `matul/infinity-launcher` on `master` and downloads the archive by full
commit ID. Merge launcher releases into that branch for the next scheduled
check. No GitLab runner, GitHub source mirror or GitLab job
artifacts are needed. Restrict changes to that branch to trusted release
maintainers. Its code runs during builds and ships to users.

Configure `GITLAB_LAUNCHER_TOKEN` in the InfinityOS Actions repository secrets
using a GitLab project token with Reporter access and only `read_api`. Renew it
before expiration. Only InfinityOS main and pushes to the exact `review/launcher-beta`
branch run this integration. Pull requests and other review branches skip it.
The integration preview builds and verifies the pair without uploading or
signing it. Only main can sign and publish.

The workflow checks every two hours on main and on each repository build.
The daily Fedora desktop check keeps its own schedule. The launcher job
extracts regular files in the runner's temporary directory. A dedicated non-admin
account on a disposable VM receives the source, commit ID and Actions run number. It runs the
launcher checks, builds the release, tests relocation and creates two RPMs.
The GitLab secret is scoped to the API steps. Compiler and test output is
discarded. Public logs identify the failing stage. Reproduce failures locally
from the same revision using the steps in `packages/launcher/build.sh`.
No source archives, build caches or private logs are uploaded.

A separate Fedora container checks headers, files, executable modes, pinned
engine, revision and release. A new launcher build uses
`1.infinityos.<GitHub workflow run number>`. The x86_64 `launcher-build`
marker stores the build number, commit ID and version. If the commit is
unchanged, other OS updates reuse the published RPMs after verifying their
signatures and payloads. Missing credentials, malformed archives, failed
checks, downgrades and invalid signatures stop publication. Fix the issue
and start a new workflow run on main. The previous repository remains live.

Keep app versions nondecreasing. To upgrade Godot, update the version,
release and binary digest in the private launcher packaging and in
`packages/launcher/import.py` together. Review the public binary payload,
licenses and corresponding source before enabling distribution.

Verify the signed repository before building the first image. On an existing
x86_64 system, check that `dnf upgrade --assumeno` proposes the launcher and
engine with the desktop update. Confirm the next approved push appears in
InfinityUpdater and leaves a manually removed dock icon unpinned. The x86_64 ISO verifier also checks both RPMs, the executable, icon and desktop file.
