"""Opt-in recovery for the Fedora 45 Anaconda live OS source and payload."""

import hashlib
import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


LOG = logging.getLogger("anaconda")
ICONS = "usr/share/icons/InfinityIcons"
ICON_IMAGE = Path("/run/initramfs/live/LiveOS/icons.erofs")
RAM = Path("/dev/shm")
STATUS = Path("/run/infinityos-recovery-check")
RESERVE = 4 * 1024**3


def recovery_hashes():
    flags = Path("/proc/cmdline").read_text().split()
    options = [flag for flag in flags if flag.startswith("rd.infinityos.recovery=")]
    if "rd.live.image" not in flags or not options:
        return None
    hashes = options[0].partition("=")[2]
    if len(options) != 1 or not re.fullmatch("[a-f0-9]{64}:[a-f0-9]{64}", hashes):
        raise RuntimeError("Invalid recovery checksums. Boot from a fresh InfinityOS USB.")
    return hashes.split(":")


def mount_live(task, device):
    from pyanaconda.modules.common.errors.payload import SourceSetupError

    try:
        hashes = recovery_hashes()
        if not hashes:
            return task._mount_device(device)
        STATUS.write_text("recovery-requested")
        task.report_progress("Checking the recovery image…")
        try:
            mount_verified(device, task._target_mount, hashes[0], task._mount_device)
        except (OSError, RuntimeError):
            STATUS.write_text("payload-failed")
            raise
        STATUS.write_text("payload-verified")
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        raise SourceSetupError(str(error)) from error


def copy_live(task, cmd, args, readlines):
    hashes = recovery_hashes()
    if not hashes:
        for line in readlines(cmd, args):
            task._parse_rsync_update(line)
        return
    try:
        recover(args, hashes[1], readlines, task._parse_rsync_update, task.report_progress)
    except subprocess.SubprocessError as error:
        raise RuntimeError(f"Recovery could not complete the copy. Check both drives. {error}") from error


def fits_in_ram(size):
    available = next((int(line.split()[1]) * 1024
                      for line in Path("/proc/meminfo").read_text().splitlines()
                      if line.startswith("MemAvailable:")), 0)
    return available >= size + RESERVE and shutil.disk_usage(RAM).free >= size + 64 * 1024**2


def mount_verified(device, target, expected, mount_device):
    with open(device, "rb") as source, tempfile.TemporaryDirectory(dir=RAM) as directory:
        size = source.seek(0, os.SEEK_END)
        cached = Path(directory) / "live.erofs" if fits_in_ram(size) else None
        for attempt in range(2):
            try:
                source.seek(0)
                if cached:
                    with cached.open("wb") as output:
                        shutil.copyfileobj(source, output, 4 * 1024**2)
                    with cached.open("rb") as image:
                        digest = hashlib.file_digest(image, "sha256")
                else:
                    digest = hashlib.file_digest(source, "sha256")
                if digest.hexdigest() == expected:
                    break
            except OSError:
                if attempt:
                    raise
                if cached:
                    cached.unlink(missing_ok=True)
                cached = None
            LOG.warning("Recovery image checksum mismatch or read error on attempt %d", attempt + 1)
        else:
            raise RuntimeError("Live image checksum mismatch. Recreate the USB from a verified ISO.")
        if cached:
            Path(target).mkdir(parents=True, exist_ok=True)
            subprocess.run(["mount", "-t", "erofs", "-o", "ro,loop", cached, target], check=True)
        else:
            mount_device(device)
        LOG.info("Verified recovery image (%s)", "RAM" if cached else "media")


def verify_copy(args):
    subprocess.run(["sync", "-f", args[-1]], check=True)
    options = [arg for arg in args if arg != "--stats" and not arg.startswith("--info=")]
    result = subprocess.run(["rsync", "--dry-run", "--checksum", "--out-format=%i", *options],
                            stdout=subprocess.PIPE, check=True)
    if result.stdout:
        raise RuntimeError("Recovery verification found incomplete files. Check the USB and destination drive.")


def copy_tree(args, readlines, progress):
    process = readlines("rsync", args, raise_on_nozero=False)
    sender = icons = other = False
    for line in process:
        line = line.rsplit("\r", 1)[-1].strip()
        if "to-chk=" in line:
            percent = re.match(r"\S+\s+(\d+)%", line)
            if percent and int(percent[1]) > 100:
                continue
        if line.startswith("rsync:") or "to-chk=" in line:
            progress(line)
        if line.startswith("rsync: [sender]"):
            sender = True
            icons |= f"/{ICONS}/" in line or f'/{ICONS}"' in line
        elif line.startswith("rsync:"):
            other = True
    if process.rc == 23 and sender and not other:
        return "icons" if icons else "source"
    if process.rc != 0 or sender or other:
        raise RuntimeError(f"rsync failed during recovery (status {process.rc}). Check the installation logs.")
    return None


def recover(args, icon_hash, readlines, progress, report):
    failure = copy_tree(args, readlines, progress)
    if failure:
        report("Retrying the live image copy with checksums…")
        args = ["--checksum", *args]
        if failure == "icons":
            args = [f"--exclude=/{ICONS}/", *args]
        if copy_tree(args, readlines, progress):
            raise RuntimeError("rsync source read failed again (code 23). Recreate the installation USB.")
    report("Verifying the installed files…")
    verify_copy(args)
    if failure != "icons":
        return
    report("Restoring InfinityIcons from the recovery image…")
    destination = Path(args[-1]) / ICONS
    if destination.resolve() != destination:
        raise RuntimeError("Unexpected icon destination. Check the destination drive.")
    with tempfile.TemporaryDirectory(dir=RAM) as directory:
        image = Path(directory) / "icons.erofs"
        shutil.copyfile(ICON_IMAGE, image)
        with image.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != icon_hash:
                raise RuntimeError("InfinityIcons checksum mismatch. Recreate the installation USB.")
        mount = Path(directory) / "icons"
        mount.mkdir()
        subprocess.run(["mount", "-t", "erofs", "-o", "ro,loop", image, mount], check=True)
        try:
            restore = ["-pogAXtlHrDx", "--checksum", f"{mount}/", str(destination)]
            subprocess.run(["rsync", *restore], check=True)
            verify_copy(restore)
        finally:
            subprocess.run(["umount", mount], check=True)
