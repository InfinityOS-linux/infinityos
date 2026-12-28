#!/usr/bin/python3 -I
"""Build a public-safe installer report locally. Never emit text from exceptions or logs."""

import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path


LOGS = ("anaconda", "packaging", "program", "storage", "journal")
SIGNALS = {
    "rsync-sender": r"rsync:.*\[sender\]|rsync could not read some files from the installation media",
    "rsync-receiver": r"rsync:.*\[(?:receiver|generator)\]",
    "io-error": r"input/output error|\bi/o error\b|medium error",
    "structure-needs-cleaning": r"structure needs cleaning|\bEUCLEAN\b",
    "operation-unsupported": r"operation not supported|\bEOPNOTSUPP\b",
    "live-source-error": (
        r"/run/install/sources/mount-[0-9]+-live_os_image/.*"
        r"(?:error|failed|structure needs cleaning|operation not supported)"
    ),
    "sos-read": r"\[sender\].*/usr/lib/python3\.[0-9]+/site-packages/sos/",
    "infinity-icons-read": r"\[sender\].*/usr/share/icons/InfinityIcons/",
    "boot-files-read": r"\[sender\].*-live_os_image/boot/",
    "system-files-read": r"\[sender\].*-live_os_image/(?:etc|usr/(?:s?bin|lib(?:64)?))/",
    "live-filesystem": r"(?:erofs|squashfs).*?(?:error|failed|corrupt)",
    "usb-reset": r"usb .*?(?:reset .*?usb device|device descriptor read.*?error)",
    "usb-disconnect": r"usb disconnect",
    "nvme-timeout": r"nvme.*?(?:timeout|timed out)",
    "disk-full": r"no space left on device|\bENOSPC\b",
    "read-only": r"read-only file system|\bEROFS\b.*?errno 30",
    "permission-denied": r"permission denied|operation not permitted",
    "out-of-memory": r"out of memory|oom-kill",
    "checksum": r"checksum (?:failed|mismatch)|media check failed",
}


def log_tail(path):
    # /tmp is shared. Never follow links, wait on pipes or read arbitrary user files.
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != 0:
                return ""
            size = 256 * 1024
            stream.seek(max(0, info.st_size - size))
            return stream.read(size).decode("utf-8", "replace")
    except OSError:
        return ""


def command(*args):
    try:
        return subprocess.check_output(args, timeout=3, stderr=subprocess.DEVNULL,
                                       encoding="utf-8", errors="replace").strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def metadata(path, pattern):
    try:
        value = Path(path).read_text().strip()
        if re.fullmatch(pattern, value):
            return value
    except (OSError, UnicodeError):
        pass
    return "unknown"


def classify(exception, logs):
    details = exception.get("frontendException") or exception.get("backendException") or {}
    message = " ".join(str(details.get(key, "")) for key in ("name", "message"))
    # Limit line lengths even for malformed logs or very long rsync progress lines.
    text = "\n".join(line[:2048] for line in (message + "\n" + logs).splitlines())
    signals = [name for name, pattern in SIGNALS.items() if re.search(pattern, text, re.I)]
    if exception.get("frontendException"):
        failure = "webui"
    elif re.search(r"\brsync\b.{0,4096}?\b(?:status|code) 2\b", message, re.I | re.S):
        failure = "rsync-2"
    elif (re.search(r"rsync.*\b23\b", message, re.I) or
          re.search(r"rsync.*(?:code |status )23\b", text, re.I)):
        failure = "rsync-23"
    elif re.search(r"\brsync\b.*\b(?:status|code) 2\b", text, re.I):
        failure = "rsync-2"
    elif re.search("rsync|payload|live image", message, re.I) or "rsync-sender" in signals:
        failure = "payload"
    elif re.search(r"grub|\b(?:u?efi)\b|bootloader|refind", message, re.I):
        failure = "bootloader"
    elif re.search("storage|partition|disk|mount|blivet", message, re.I):
        failure = "storage"
    elif re.search("kickstart|post.script", message, re.I):
        failure = "kickstart"
    else:
        failure = "unknown"
    return failure, signals


def live_environment():
    # Anaconda may have unmounted its source before the error dialog appears.
    # Only emit filesystem types and a boot flag, never paths or boot arguments.
    filesystem = "unknown"
    try:
        for line in Path("/proc/self/mountinfo").read_text(errors="replace").splitlines():
            mount, _, details = line.partition(" - ")
            target = mount.split()[4]
            kind = details.partition(" ")[0]
            if kind not in ("erofs", "squashfs", "ext4"):
                continue
            if re.fullmatch(r"/run/install/sources/mount-[0-9]+-live_os_image", target):
                filesystem = kind
                break
            if target in ("/run/rootfsbase", "/run/initramfs/squashfs"):
                filesystem = kind
    except (OSError, IndexError):
        pass
    try:
        flags = Path("/proc/cmdline").read_text(errors="replace").split()
        check = "not-requested"
        if any(flag.startswith("rd.infinityos.recovery=") for flag in flags):
            result = metadata("/run/infinityos-recovery-check", "payload-verified|payload-failed")
            check = result if result != "unknown" else "recovery-requested"
        elif "rd.live.check" in flags:
            check = "requested"
            journal = command("/usr/bin/journalctl", "-b", "-u", "checkisomd5@*.service",
                              "-n", "30", "--no-pager", "-o", "cat", "--quiet")
            results = re.findall(r"The media check is complete, the result is: (PASS|FAIL)\.", journal)
            if results:
                check = "passed" if results[-1] == "PASS" else "failed"
            elif "The media check was aborted." in journal:
                check = "aborted"
    except OSError:
        check = "unknown"
    return filesystem, check


def collect(exception):
    logs = [log_tail("/tmp/" + name + ".log") for name in LOGS]
    # The kernel can distinguish a bad source read from a failed target write.
    logs.append(command("/usr/bin/journalctl", "-k", "-b", "-n", "200",
                        "--no-pager", "-o", "cat", "--quiet"))
    failure, signals = classify(exception, "\n".join(logs))
    filesystem, check = live_environment()
    uname = os.uname()
    kernel = re.match(r"[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}\b", uname.release)
    version = command("/usr/bin/rpm", "-q", "--qf", "%{VERSION}", "anaconda-core")
    return {
        "infinityos": metadata("/etc/infinityos-release", r"[0-9]{1,3}(?:\.[0-9]{1,3}){1,2}"),
        "build": metadata("/usr/share/infinityos/build-revision", r"[0-9a-f]{40}")[:12],
        "arch": uname.machine if uname.machine in ("x86_64", "aarch64") else "unknown",
        "firmware": "uefi" if Path("/sys/firmware/efi").is_dir() else "bios",
        "kernel": kernel[0] if kernel else "unknown",
        "anaconda": version if re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,3}){1,2}", version) else "unknown",
        "webui": "90",
        "liveFilesystem": filesystem,
        "mediaCheck": check,
        "failure": failure,
        "signals": signals,
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["--local"]:
        # For an existing live session without the new WebUI, use logs alone.
        exception = {}
    elif len(sys.argv) == 1 and not sys.stdin.isatty():
        exception = json.load(sys.stdin)
    else:
        sys.exit("Run with --local for a read-only summary of this live session.")
    print(json.dumps(collect(exception), indent=2))
