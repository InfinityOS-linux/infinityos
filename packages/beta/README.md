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

## GameHelper for GNOME 51

The beta of `infinityos-shell-extensions` includes **InfinityOS GameHelper**.
Hold Guide for 750 ms to start Infinity Launcher. GameHelper checks for a
registered debug build (`eu.infinityos.InfinityLauncher.Debug.desktop`) first,
then the installed launcher (`eu.infinityos.InfinityLauncher.desktop`).
GNOME shows **Infinity Launcher is starting…** until the launcher window
appears or 15 seconds pass. GameHelper never starts Steam on a Guide hold.
If Steam Input raises its library or Big Picture during startup, GameHelper
minimizes that window. Sign-in prompts, dialogs and games stay available.
With neither launcher installed, GameHelper leaves Guide alone. A short tap
with the launcher closed does nothing in GameHelper.

Hold Steam, Xbox Guide or PS to bring an existing launcher forward. Tap Guide
during play for Resume and End Game. Ctrl+Shift+G opens GameHub.
You can disable GameHelper in GNOME Extensions.

### Controller mouse and keyboard

The instruction layer appears only while an Infinity Launcher window exists.
Closing the launcher hides it immediately. With Infinity closed, View / Share
and the keyboard chord still work on desktop windows, including Steam dialogs,
without automatic mouse actions.

With Infinity running and a controller connected, the guide appears on the
focused monitor above desktop windows and dialogs, including Steam. The guide
leaves focus and pointer input with the window. It shows the top half of the
controller and alternates the mouse and keyboard shortcuts every 3.75 seconds.
Steam Controller, original Steam Controller, Steam Deck, Xbox, PlayStation and
Switch layouts use different illustrations. Other devices use a generic layout.
GameHelper shares the kernel gamepad with Infinity. When the native Steam
client already owns a modern Steam Controller, the worker also reads its
physical reports in desktop and gamepad layouts. It never writes controller
settings. It releases those handles when Steam exits. Other pads rely on
Guide reaching SDL. If a driver exposes only a virtual gamepad, the picture
follows that mapping.

- Hold **View / Share** for one second to enter mouse mode and dismiss the guide.
  After dismissal, hold it again to toggle mouse mode.
- Press **View / Share + X** together to toggle the keyboard. Use **Square** on
  PlayStation or **Y** on a Switch Pro controller.
- Hold any other button for one second to close the guide for that window.
  The Steam / Guide shortcut still takes priority. GameHelper waits for release
  before sending a short A, B or X tap while the guide is visible. A dismissal
  hold sends no click. Changing focus or disconnecting the pad clears the guide.

GameHelper already allows pointing in recognized client sign-ins, installers
and dialogs. For other desktop windows use the explicit shortcut. Release the
controls after switching windows to prevent a held button from clicking a dialog.

| Control | Action |
| --- | --- |
| Left stick | Move the cursor |
| LT / L2 | Slow the cursor for precise movement |
| Right stick up or down | Scroll |
| A / Cross, B / Circle | Left click, right click |
| X / Square | Show or hide the keyboard in mouse mode |
| View / Share + X / Square | Open the keyboard directly and enable mouse controls |

Click the text field first. The GNOME keyboard opens on the focused window's
monitor and sends text to that field. Use the left stick and A to select keys.
The shortcut uses the controller's Back button and west face button.
It keeps the desktop accessibility preference unchanged.

Mouse mode is scoped to the current window. It resets on focus changes and
is disabled on the lock screen, in Infinity Launcher, in fullscreen windows,
and in recognized games. GameHelper does not grab the physical controller.
Applications that already read the pad can still receive its original inputs.
