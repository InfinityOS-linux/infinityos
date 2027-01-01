"""Opt-in suspend workaround for the Lenovo LOQ 15ARP9 (83JC)."""

import fcntl
import os
from pathlib import Path
import re
import subprocess


CONFIG = "etc/infinityos/loq-sleep"
CONTENT = b"loq-15arp9-v1\n"
MENU = "/usr/libexec/infinityos-refind-config"
OPTION = "NVreg_EnableS0ixPowerManagement"
LIMIT = "NVreg_S0ixPowerManagementVideoMemoryThreshold"
OPTIONS = {"pcie_aspm": "off", "nvme_core.default_ps_max_latency_us": "0",
           "nvidia." + OPTION: "1", "nvidia." + LIMIT: "8192"}
LEGACY = "etc/modprobe.d/90-infinityos-nvidia-sleep.conf"
LEGACY_CONTENT = f"# Managed by InfinityConfig\noptions nvidia {OPTION}=1\n".encode()
SYNC = "/usr/libexec/infinityos-sync-initramfs"
UNAVAILABLE = "NVIDIA sleep settings changed. Reopen Tweaks and try again."
FAILED = "Could not update the boot files. The previous settings were restored."
REPAIR = "Could not restore the boot files. Check free space on the boot partitions and repair the boot files before restarting."


def field(text, label):
    match = re.search(r"^[ \t]*" + re.escape(label) + r":[ \t]*(.*)$", text, re.M)
    return match[1].strip() if match else None


def compatible(root):
    dmi = root / "sys/class/dmi/id"
    if (dmi / "sys_vendor").read_text().strip().upper() != "LENOVO":
        return False
    product = (dmi / "product_name").read_text().strip().upper()
    if (product not in {"83JC", "LOQ 15ARP9"} and
            (dmi / "product_version").read_text().strip().upper() != "LOQ 15ARP9"):
        return False
    if ("[s2idle]" not in (root / "sys/power/mem_sleep").read_text().split() or
            not any((root / "sys/class/nvme").glob("nvme[0-9]*"))):
        return False
    nv = root / "proc/driver/nvidia"
    params = (nv / "params").read_text()
    s0ix_state = {"0": "Disabled", "1": "Enabled"}.get(field(params, "EnableS0ixPowerManagement"))
    if not s0ix_state or field(params, "S0ixPowerManagementVideoMemoryThreshold") not in {"256", "8192"}:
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
                field(s0ix, "Status") != s0ix_state or
                field(power, "Video Memory Self Refresh") != "Supported" or
                not re.match(r"^Enabled\b", field(power, "Runtime D3 status") or "")):
            return False
        found = True
    return found


def conflicts(args):
    for arg in args:
        key, _, value = arg.partition("=")
        key = key.replace("-", "_")
        if key in {"pcie_ports", "pcie_aspm.policy"} or (key in OPTIONS and OPTIONS[key] != value):
            return True
    return False


def live(root):
    return (root / "run/initramfs/live").exists() or "rd.live.image" in (root / "proc/cmdline").read_text()


def status(root=Path("/")):
    """Recognize our switch independently of the options on this boot."""
    try:
        if live(root):
            return None
        path = root / CONFIG
        if path.is_symlink():
            return None
        if path.exists():
            return True if path.is_file() and path.read_bytes() == CONTENT else None
        if not (root / "etc/infinityos/refind-installed").is_file() or not compatible(root):
            return None
        defaults = (root / "etc/kernel/cmdline").read_text().split()
        if not defaults or all(f"{key}={value}" in defaults for key, value in OPTIONS.items()):
            return None
        if conflicts(defaults + (root / "proc/cmdline").read_text().split()):
            return None
        config = subprocess.check_output(["/usr/bin/modprobe", "--showconfig"], text=True, timeout=5)
        for line in config.splitlines():
            parts = line.split()
            if len(parts) > 2 and parts[0] == "options" and parts[1] in {"nvidia", "nvme_core", "nvme-core"}:
                if conflicts(parts[1] + "." + arg for arg in parts[2:]):
                    return None
        return False
    except (OSError, UnicodeError, subprocess.SubprocessError):
        return None


def legacy_enabled(root=Path("/")):
    """Keep removal available for the retired, S0ix-only tweak."""
    path = root / LEGACY
    try:
        return not live(root) and not path.is_symlink() and path.is_file() and path.read_bytes() == LEGACY_CONTENT
    except (OSError, UnicodeError):
        return False


def refresh_legacy(restore):
    command = ["/usr/bin/dracut", "--regenerate-all", "--force"]
    if restore:
        command.extend(["--install", "/" + LEGACY])
    subprocess.run(command, check=True)
    subprocess.run([SYNC], check=True)


def change(enabled, atomic_write, root=Path("/"), *, legacy=False):
    with (root / "run/infinityos-nvidia-sleep.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        installed = (root / "etc/infinityos/refind-installed").is_file()
        if legacy:
            if enabled or not legacy_enabled(root):
                raise RuntimeError(UNAVAILABLE)
            path, content = root / LEGACY, LEGACY_CONTENT
            ready = ((root / f"boot/initramfs-{os.uname().release}.img").is_file() and
                     os.access(root / SYNC.lstrip("/"), os.X_OK))
        else:
            current = status(root)
            if current is None or current == enabled:
                raise RuntimeError(UNAVAILABLE)
            path, content = root / CONFIG, CONTENT
            ready = installed and os.access(root / MENU.lstrip("/"), os.X_OK)
        if os.path.lexists(root / "system-update"):
            raise RuntimeError("Restart to finish the pending update before changing sleep settings.")
        if not ready or (installed and not (root / "boot/efi").is_mount()):
            raise RuntimeError("Check that InfinityOS is up to date and the boot partitions are mounted.")

        def set_config(value):
            if value:
                atomic_write(path, content)
            else:
                path.unlink()

        def refresh(value):
            if legacy:
                refresh_legacy(value)
            else:
                subprocess.run([MENU], check=True)

        set_config(enabled)
        try:
            refresh(enabled)
        except (OSError, subprocess.SubprocessError) as error:
            try:
                set_config(not enabled)
                refresh(not enabled)
            except (OSError, subprocess.SubprocessError) as recovery:
                raise RuntimeError(REPAIR) from recovery
            raise RuntimeError(FAILED) from error
