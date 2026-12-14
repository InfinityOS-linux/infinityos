"""Test the production restore solver against actual RPMs in the Fedora CI container."""
import json
from pathlib import Path
import subprocess
import sys


def main():
    if not Path('/.dockerenv').exists() or not Path('/tmp/test-beta/repodata').exists():
        sys.exit('Only run in the disposable desktop RPM test container')
    import beta
    import pending
    targets = beta.installed()
    if {s.rsplit('.', 1)[0] for s in targets} != {
            'mutter', 'mutter-common', 'gnome-control-center', 'gnome-control-center-filesystem',
            'gnome-shell', 'gnome-shell-common'}:
        sys.exit(f'Incomplete HDR installation: {targets}')
    command = beta.restore_command(targets)
    subprocess.run(command, check=True)
    tx = json.loads((pending.OFFLINE / 'transaction.json').read_text())
    beta.validate_restore(targets, tx, pending.transaction_packages(tx))
    subprocess.run(['dnf', '-y', 'offline', 'clean'], check=True)
    # No systemd or reboot in this disposable container. Exercise the same
    # package selection live here only, after validating the offline solution.
    command.remove('--offline')
    subprocess.run(command, check=True)
    if beta.installed():
        sys.exit('Some HDR beta packages are still installed')


if __name__ == '__main__':
    main()
