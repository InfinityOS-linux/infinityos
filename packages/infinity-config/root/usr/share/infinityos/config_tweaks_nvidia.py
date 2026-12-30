"""Opt-in NVIDIA S0ix support. Never switch sleep modes or start sleep units."""

import fcntl
import os
from pathlib import Path
import re
import subprocess


CONFIG = "etc/modprobe.d/90-infinityos-nvidia-sleep.conf"
OPTION = "NVreg_EnableS0ixPowerManagement"
CONTENT = f"# Managed by InfinityConfig\noptions nvidia {OPTION}=1\n".encode()
SYNC = "/usr/libexec/infinityos-sync-initramfs"
PORTABLE = {"8", "9", "10", "14", "30", "31", "32"}
UNAVAILABLE = "NVIDIA sleep settings changed. Reopen Tweaks and try again."
FAILED = "Could not update the boot images. The previous settings were restored."
REPAIR = "Boot image recovery failed. Check free space on the boot partitions and repair the boot images before restarting."


def field(text, label):
    match = re.search(r"^[ \t]*" + re.escape(label) + r":[ \t]*(.*)$", text, re.M)
    return match[1].strip() if match else None


def compatible(root):
    if (root / "sys/class/dmi/id/chassis_type").read_text().strip() not in PORTABLE:
        return False
    if "[s2idle]" not in (root / "sys/power/mem_sleep").read_text().split():
        return False
    nv = root / "proc/driver/nvidia"
    if field((nv / "params").read_text(), "EnableS0ixPowerManagement") != "0":
        return False
    # The option is global. Do not rely on the first adapter alone.
    found = False
    for device in (root / "sys/bus/pci/devices").iterdir():
        if ((device / "vendor").read_text().strip() != "0x10de" or
                not (device / "class").read_text().startswith("0x03")):
            continue
        if (device / "driver").resolve(strict=True).name != "nvidia":
            return False
        power = (nv / "gpus" / device.name / "power").read_text()
        s0ix = power.partition("S0ix Power Management:")[2]
        if (field(s0ix, "Platform Support") != "Supported" or
                field(s0ix, "Status") != "Disabled" or
                field(power, "Video Memory Self Refresh") != "Supported" or
                not re.match(r"^Enabled\b", field(power, "Runtime D3 status") or "") or
                (device / "power/control").read_text().strip() != "auto"):
            return False
        found = True
    return found


def status(root=Path("/")):
    """Return configured state, or None to hide an unavailable action."""
    try:
        cmdline = (root / "proc/cmdline").read_text()
        if (root / "run/initramfs/live").exists() or "rd.live.image" in cmdline:
            return None
        # Always allow removal of our own file after a driver or hardware change.
        path = root / CONFIG
        if path.is_symlink():
            return None
        if path.exists():
            return True if path.is_file() and path.read_bytes() == CONTENT else None
        if not compatible(root) or f"nvidia.{OPTION}=" in cmdline:
            return None
        config = subprocess.check_output(["/usr/bin/modprobe", "--showconfig"], text=True, timeout=5)
        if not re.search(r"^options\s+nvidia\s+.*\b" + OPTION + "=", config, re.M):
            return False
    except (OSError, UnicodeError, subprocess.SubprocessError):
        pass
    return None


def rebuild(enabled):
    command = ["/usr/bin/dracut", "--regenerate-all", "--force"]
    if enabled:
        # Non-hostonly images can omit /etc/modprobe.d.
        command.extend(["--install", "/" + CONFIG])
    subprocess.run(command, check=True)
    subprocess.run([SYNC], check=True)


def change(enabled, atomic_write, root=Path("/")):
    with (root / "run/infinityos-nvidia-sleep.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        current = status(root)
        if current is None or current == enabled:
            raise RuntimeError(UNAVAILABLE)
        if (not (root / f"boot/initramfs-{os.uname().release}.img").is_file() or
                not os.access(root / SYNC.lstrip("/"), os.X_OK) or
                ((root / "etc/infinityos/refind-installed").exists() and
                 not (root / "boot/efi").is_mount())):
            raise RuntimeError("Check that InfinityOS is up to date and the boot partitions are mounted.")
        if enabled:
            atomic_write(root / CONFIG, CONTENT)
        else:
            (root / CONFIG).unlink()
        try:
            rebuild(enabled)
        except (OSError, subprocess.SubprocessError) as error:
            # dracut and EFI sync can fail after updating only some kernels.
            try:
                if enabled:
                    (root / CONFIG).unlink()
                else:
                    atomic_write(root / CONFIG, CONTENT)
                rebuild(not enabled)
            except (OSError, subprocess.SubprocessError) as recovery:
                raise RuntimeError(REPAIR) from recovery
            raise RuntimeError(FAILED) from error
