# Publishing the next Infinity OS release

Infinity OS has its own version (`/etc/infinityos-release`). Fedora's
`VERSION_ID=45` remains unchanged for DNF repositories and the installer.
The updater announces a newer signed `releases/stable.json` and installs it
after checking the installed updater. Regular app updates, held builds,
Flatpaks and firmware are independent.

For the 2.0 to 2.1 transition the Pages publisher restores the original 2.0
archive, checks its signatures and adds just the signed infinity-updater RPM
for each architecture. The archived release stays unchanged. Install the
updater first and restart if prompted. For an older client with an unavailable
third-party repository, use the signed channel directly:

```sh
sudo dnf --refresh --repo=infinityos --repo=fedora --repo=updates upgrade infinity-updater
rpm -q infinity-updater
```

With 1.1.3 or later, select the release in InfinityUpdater or run
`pkexec /usr/libexec/infinityos-upgrade-release 2.1 45`. Restart only after
the helper reports the release is prepared.

The current upgrade path is for releases based on **Fedora 45** on x86_64 and
aarch64. A Fedora base change requires a separate offline system-upgrade path;
the updater displays that a release exists but disables installation rather
than attempting an unsafe in-session transaction.

## Prepare 2.1

1. Wait for the current `main` RPM publication to succeed. Its draft GitHub
   Release `repo-2.0` stores the signed 2.0 repository, which remains available
   for existing installations when 2.1 is published.
2. In the source tree, run `scripts/set-infinityos-release 2.1`. Review the
   changed manifest, image version and both repository URLs.
3. Push the reviewed commit to `main`. The RPM workflow builds both architectures,
   signs packages and metadata, restores the frozen 1.0 and 2.0 repositories,
   signs the release manifest and deploys Pages.
4. Run **Build verified InfinityOS ISOs** on the same `main` revision. It waits
   for the matching RPM publication, checks each image and publishes both
   architectures together. See [ISO publishing](iso-publishing.md).
   Test live boot, installation, rEFInd recovery and a 2.0 upgrade on a
   disposable VM.
5. Confirm that `releases/stable.json` and its detached signature, both 2.1
   RPM repositories, and the legacy repositories for 1.0 and 2.0 are reachable. Verify
   package and repository signatures with the shipped Infinity OS key.

The updater never trusts a version or repository URL supplied by a local
user. It verifies the remote manifest signature and constructs a URL on the
fixed Infinity OS Pages host. The privileged helper checks the signature
again and checks for an updater update in the current signed channel. For
same-base upgrades it intersects installed name.arch pairs with the signed
target repository. DNF syncs just those pairs offline, with Fedora and
Updates available for dependencies. Unrelated local RPMs keep their vendor.
The helper rejects removals, unexpected sources and transactions without a
release package. A real dependency conflict can still stop the upgrade.
On restart the offline service creates a recovery point before installation.
Only a successful transaction with the expected digest updates the marker.

For 2.2, use the same script with `2.2`. The workflow keeps signed archives
for every version in `previous` and freezes each old channel automatically.
Never delete those draft repository archives while installed systems still
use the corresponding version.
