# InfinityOS beta updates

The stable repository ships InfinityUpdater and the DNF vendor policy. Beta is off by default. In InfinityUpdater open the top-right gear, select **Beta Updates**, authorize the change and restart when prompted. The setting affects system RPMs for all users. Normal repositories, firmware and Flatpak update checks remain in place. Finish any pending offline transaction before switching channels or upgrading the OS release.

Clearing the checkbox prepares a [targeted DNF distro-sync](https://dnf5.readthedocs.io/en/latest/commands/distro-sync.8.html) for the installed beta names and architectures only. The updater prefers the signed InfinityOS build when present. Fedora packages such as Mutter can return to Fedora. The updater rejects missing replacements, unapproved repositories and solver removals. Check for a restart prompt to complete the [offline transaction](https://dnf5.readthedocs.io/en/latest/commands/offline.8.html). User settings and application data are preserved.

If preparation fails the old channel stays selected. If installation fails, review the offline update log and return to the gear to retry. Builds held after an offline failure may need a corrected replacement. If the desktop cannot start, use the pre-update recovery snapshot in the boot menu. Recovery restores system files and /var. Home directories are preserved.

## Publish a beta for an existing noarch package

1. Edit the package payload under `packages/NAME/root/` on a development branch. Keep stable source available. Create a Git patch relative to the repository root. For example, from a clean branch based on main, after making the desired edits, run the following commands. Include new files with `git add -N` before generating the diff.

   ```sh
   git diff HEAD -- packages/infinity-config/root/ > packages/beta/infinity-config.patch
   git apply --stat packages/beta/infinity-config.patch
   ```

2. Commit just the patch for the beta and keep the original changes on the development branch. The existing noarch matrix builds the regular RPM first. For names with a matching `packages/beta/NAME.patch`, the workflow rebuilds the same staged tarball with the patch and a higher release. Use ordinary text patches supported by RPM's patch tool. Keep spec, dependency and generated-file changes in a dedicated build job.
3. Review the build on a `review/**` branch. Merge to main for the signed publication. To promote, apply the patch to normal source and remove the beta patch in one commit on a clean branch. The next run's higher release supersedes both previous builds. To withdraw without promoting, remove only the patch and publish the next stable build.

For other packages, upload a separate `beta-*` artifact containing RPMs with vendor `InfinityOS` and an RPM Release ending in `.infinityos.<run>.beta.1`. Every binary needs a regular build with the same name and architecture. Preserve the stable version and append the marker to that run's release. Make the publish job depend on the producer. Do not send beta RPMs through the `rpm-*` artifacts.

## GNOME HDR

The [Mutter fork](https://github.com/godorowski/mutter-hdr/tree/infinityos/hdr-51) and [Settings fork](https://github.com/godorowski/gnome-control-center-hdr/tree/infinityos/hdr-51) use cumulative patches against 51.2 and 51.2.1 respectively. The Fedora 45 source RPM must match each version. Review and rebase on a new upstream version. Keep MacCurves in both builds. Settings requires the matching Mutter build. The workflow checks both architectures and tests an x86_64 installation and downgrade before signing. Stable and beta repositories and their metadata are signed using the existing release key.

GNOME HDR is now in the stable channel. Install the latest normal updates, including
`infinity-setup` for [automatic Steam HDR](../../README.md#hdr-in-steam-games),
then restart. You can clear **Beta Updates** without losing the HDR compositor
or Settings once the promoted builds are available. Update before opting out
so that the launch integration is included as well.

The `packages/hdr/channel` file selects the destination for both GNOME builds.
Promotion to `stable` in a later run supersedes the older beta releases, replaces
the regular Settings packages and leaves a signed beta index available.
The publisher rejects missing architectures, mixed runs, incorrectly marked
HDR packages and beta releases in the normal input.

## Component updates on the beta branch

The main publisher checks out a reviewed commit from beta in isolated jobs. It runs the source and GNOME checks, builds both architectures and signs only the expected package set after validating release numbers, vendor and channel. Updating beta alone does not publish. Move the publisher pin after testing the new commit against the current stable desktop. Keep the two branches aligned when stable receives unrelated desktop changes.

The shell package retains the native rounded blur pipeline and display defaults. It also provides the beta Oh My Zsh and Powerlevel10k tree. Activation recognizes the unmodified 2.1 system loader by checksum and restores it when the beta package leaves. It never writes to home directories.

Setup and the Droidloom presenter share a release. The generator recognizes verified runtime binaries from releases 66 and 75, leaving unknown versions alone. Sushi uses the Fedora spec with 51.3 sources. Disabling beta returns Sushi to Fedora and the remaining packages to InfinityOS. Gamescope remains x86_64 only.
