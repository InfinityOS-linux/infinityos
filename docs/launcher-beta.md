# Infinity Launcher Beta

The game library uses the package name `infinity-game-launcher-beta` and desktop ID
`eu.infinityos.InfinityLauncher.desktop`. The legacy `infinity-launcher` name belongs
to Infinity Setup. Both Infinity GNOME images include the game library on x86_64.
After publication, existing users can install it from the normal signed repository
with `sudo dnf install infinity-game-launcher-beta`. The OS Beta Updates switch can
stay off. InfinityUpdater lists subsequent releases under **System packages**.

GNOME adds the icon once on first login or first launch. Unpinning survives upgrades.
GameHelper prefers that desktop ID, falling back to the debug app when absent.
Hold PS, Xbox or Steam for about a second to start or focus the launcher.
On the desktop, connecting a controller shows the matching mouse and keyboard
shortcuts once. The full tutorial is reserved for launcher sessions. Sign out and
back in after updating GameHelper. A locally installed extension with the same
UUID takes precedence over the system copy.

## Before merging the distribution change

1. Restrict changes to the GitLab project `matul/infinity-launcher` branch
   `feature/heroic-parity`, including its CI definition and runners, to trusted
   release maintainers. Code from that branch will run on users' computers.
   Confirm that the latest successful push retains both job artifacts and that
   the public payload, licenses and corresponding source are ready for release.
2. Configure **GITLAB_LAUNCHER_TOKEN** in the InfinityOS GitHub Actions repository
   secrets. Use a project-scoped read-only token with Reporter access and
   `read_api`. Keep the latest successful artifacts available beyond their normal
   expiration. No GitHub signing credentials belong in GitLab.
3. Check both jobs on the approved push. The `bootstrap` job exports
   `rpm/launcher.rpm` with release `1.infinityos.<pipeline ID>`. The
   `launcher-engine` job exports `rpm/engine.rpm`. Keep app versions
   nondecreasing. To upgrade Godot, update the pinned version, release and binary
   digest in the launcher packaging and in `packages/launcher/import.py` together.

## Update path

Only the main branch imports private artifacts or signs RPMs. Review branches run
the source tests without the GitLab secret. On main the repository workflow checks
for new successful push pipelines every two hours and on each repository build.
The daily Fedora desktop check keeps its own schedule. The x86_64
`launcher-build` marker records the published pipeline number for scheduling.
A check that finds no changes skips the scheduled rebuild.

The import job checks both job IDs against one pipeline and commit. A separate
step checks the package headers, file list, executable modes, pinned engine, app
revision and release before the signing job runs. The publisher requires both
packages, signs the RPMs and repository metadata, and includes them only in the
normal x86_64 repository. A missing token, expired artifact, invalid pair or lower
pipeline ID stops publication. The previous published repository remains in use.
After fixing a failed import, rerun the repository workflow on main.

Verify the signed repository before building the first image. Check an existing
installation with `dnf info infinity-game-launcher-beta`, then confirm the next
approved push appears in InfinityUpdater and leaves a manually removed dock icon
unpinned. The x86_64 ISO verifier also checks both RPMs, the executable, icon and
desktop file.
