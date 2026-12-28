# Public installer reports for InfinityOS

This integration targets Anaconda WebUI 90 and uses a separate Cloudflare Worker.
Only the installer code under `root/` goes into the image.

## Existing InfinityOS 2.1 live session

The collector can run independently on WebUI 90. After a failure and before
rebooting, run `python3 -I installer-report.py --local` from the directory
containing a copy of `root/usr/libexec/infinityos-installer-report` named
`installer-report.py`. It reads available logs and prints JSON to the terminal.
It makes no network requests. Without permission to read root-owned logs,
some fields can be unknown. Review the output before sharing it voluntarily.
This mode has no access to the dialog's error text.

## Before releasing an ISO

1. Use the private [InfinityOS Installer Reports GitHub App](https://github.com/apps/infinityos-installer-reports).
   Its installation is limited to `InfinityOS-linux/infinityos` with Issues read/write
   and metadata read. No webhooks or end-user authorization are required.
   [GitHub documents installation tokens](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-an-installation-access-token-for-a-github-app).
2. The D1 database is `infinityos-installer-reports`. When creating a new instance,
   run `services/installer-reports/schema.sql` once in its SQL console.
3. Deploy `worker.mjs` as a JavaScript module with the D1 binding `REPORTS`.
   Keep the production-only `GITHUB_APP` secret encrypted. It contains JSON
   with `client` (the App client ID), `installation` (numeric installation ID)
   and `key` (base64 of the PKCS#8 DER private key). Rotate by generating a
   new App key, updating the secret, testing it and revoking the old key.
   Never store keys in git, deployment logs, preview settings or the ISO.
   The Worker obtains short-lived tokens after accepting a reservation.
   The legacy `GITHUB_TOKEN` fallback is unused in production. No external
   libraries are needed. Keep invocation logs and request tracing off.
4. Deploy the Worker as `installer-reports` on the InfinityOS workers.dev
   subdomain. Disable unused preview URLs. The installer only posts to
   `https://installer-reports.infinityos.workers.dev/v1/installer`. If changing it, update the UI
   asset, verification script and tests together. Restrict abusive traffic at
   the edge without requiring a browser challenge or user sign-in.
5. Check the service with an empty JSON object. The expected HTTP status is
   422 and no issue is created. This checks routing and validation only.
   Exercise a valid report against a separate staging tracker before release.
   A valid request against production can create a **public** issue.

   ```sh
   curl -q -i --header 'Content-Type: application/json' --data '{}' https://installer-reports.infinityos.workers.dev/v1/installer
   ```

6. Deploy the updated Worker before releasing an ISO with Advanced Recovery
   Install. Older Workers reject the new check results and file categories.
   Commit the changes and build a fresh live ISO using the repository's normal
   clean-commit and RPM workflow. Run `scripts/verify-infinity-iso` on that ISO.
   Test in a disposable VM with a simulated installer failure and verify the
   preview, offline retry, issue number and Quit. Previously downloaded ISOs
   keep their existing dialog.

## What becomes public

The installer scans the error locally, reads up to 256 KiB from the end of
each available root-owned Anaconda log and checks the latest 200 kernel
messages. The preview and upload use the same structured object. Only the
InfinityOS release, short image commit, architecture, firmware mode, numeric
kernel and Anaconda versions, WebUI version, live filesystem type, media check
status, failure category and recognized signals are allowed. `requested` and
`recovery-requested` mean the boot option was present without a confirmed result.
The media check can report `passed`, `failed` or `aborted` from the boot journal.
Recovery reports `payload-verified` or `payload-failed` for the live image check.
These results do not certify the destination disk or the installation. The file named
`LiveOS/squashfs.img` can contain EROFS. The collector reads the mount
type and recognizes source read errors such as EUCLEAN and EOPNOTSUPP.
For sender errors in SOS, InfinityIcons, boot and system files it records
fixed component labels only. Names, device identifiers, paths, raw logs, stack traces
and free text stay local. Unknown failures can require more information
through a separate private support channel.

The reporting service handles the sender's network address. The issue shows
the bot as the author and contains no sender IP. This is account-free
reporting, not a guarantee of network anonymity. Public issues remain
visible on GitHub until moderated. No upload happens until the user chooses
**Send public report**. The separate manual feedback flow is unchanged.

## Operations

The Worker accepts a maximum of 1 KiB of JSON and validates each field.
It creates the issue title and body itself. D1 stores the canonical report,
reservation time and resulting issue number. Identical confirmed submissions
return that issue number for 24 hours. Old rows are removed on the next
valid submission. A single [D1 transaction](https://developers.cloudflare.com/d1/worker-api/d1-database/#batch)
reserves capacity before contacting GitHub. Initial global limits allow one
new reservation per minute, 15 distinct reports per hour and 30 per day.
Adjust for release volume. Attackers can exhaust this budget. Review abuse
controls before increasing it.

A timeout after GitHub creates an issue but before the number is recorded
can lead to a duplicate on retry. The installer never retries automatically.
Remove the app secret and any fallback token to stop submissions.
Keep control of the domain while these ISOs are in circulation.

## Local verification

From the repository root, with Python 3 and Node.js 22 installed, run the
following checks. Miniflare is only needed for the Worker test. It intercepts
outbound requests and simulates GitHub with a dummy token.

```sh
python3 -m unittest discover -s tests -p 'test_installer*.py'
node --test tests/installer-*.test.mjs
npm install --prefix services/installer-reports --no-save --package-lock=false miniflare@4.20260730.0
node --test services/installer-reports/worker.test.mjs
```
