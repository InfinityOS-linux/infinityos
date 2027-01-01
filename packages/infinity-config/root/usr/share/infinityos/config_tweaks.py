"""Optional hardware and audio setup, adapted for conventional Fedora."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import urllib.request

HELPER = "/usr/share/infinityos/config_tweaks.py"
DNF = "/usr/bin/dnf5"
CEC_SERVICE = "infinityos-cec-sleep.service"
HRTF_URL = "https://raw.githubusercontent.com/ValveSoftware/steam-audio/480dd64f513cc8a6437e7d5b9eb0d3f1d30c2fac/core/data/hrtf/sadie_d1.sofa"
HRTF_SHA256 = "e6c72a84dd947b5ef75438ab96a9c2a32ed10f033472b9c4c11a49aff00a8a31"


def run(command, **kwargs):
    return subprocess.run(command, check=True, **kwargs)


def atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
        temporary = Path(output.name)
        try:
            output.write(data)
            output.flush()
            temporary.chmod(0o644)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def surround_paths(home=None):
    config = Path(home or Path.home()) / ".config/pipewire"
    return (config / "pipewire.conf.d/infinityos-headphone-surround.conf",
            config / "hrtf-sofa/infinityos-sadie_d1.sofa")


def surround_config(hrtf):
    positions = ["FL", "FR", "FC", "LFE", "RL", "RR", "SL", "SR"]
    angles = [30, 330, 0, 0, 150, 210, 90, 270]
    nodes = [{"type": "sofa", "label": "spatializer", "name": "sp" + channel,
              "config": {"filename": str(hrtf)},
              "control": {"Azimuth": angle, "Elevation": -60 if channel == "LFE" else 0, "Radius": 3}}
             for channel, angle in zip(positions, angles)]
    nodes += [{"type": "builtin", "label": "mixer", "name": "mix" + side} for side in ("L", "R")]
    links = [{"output": f"sp{channel}:Out {side}", "input": f"mix{side}:In {index}"}
             for index, channel in enumerate(positions, 1) for side in ("L", "R")]
    return json.dumps({"context.modules": [{"name": "libpipewire-module-filter-chain", "flags": ["nofail"], "args": {
        "node.description": "Virtual Headphone Surround", "media.name": "Virtual Headphone Surround",
        "filter.graph": {"nodes": nodes, "links": links,
                         "inputs": [f"sp{channel}:In" for channel in positions],
                         "outputs": ["mixL:Out", "mixR:Out"]},
        "capture.props": {"node.name": "infinityos.surround.input", "media.class": "Audio/Sink",
                          "audio.channels": 8, "audio.position": positions},
        "playback.props": {"node.name": "infinityos.surround.output", "node.passive": True,
                           "audio.channels": 2, "audio.position": ["FL", "FR"], "channelmix.max-volume": 0.255},
    }}]}, indent=2) + "\n"


def set_surround(enabled, home=None):
    config, hrtf = surround_paths(home)
    if not enabled:
        config.unlink(missing_ok=True)
        hrtf.unlink(missing_ok=True)
        return
    for other in ("spatializer-7.1.conf", "virtual-surround-71.conf"):
        if (config.parent / other).exists():
            raise RuntimeError("An existing surround configuration was found. Remove it before enabling another surround sink.")
    request = urllib.request.Request(HRTF_URL, headers={"User-Agent": "InfinityConfig"})
    with urllib.request.urlopen(request, timeout=60) as response:
        data = response.read(16 * 1024 * 1024 + 1)
    if hashlib.sha256(data).hexdigest() != HRTF_SHA256:
        raise RuntimeError("The surround profile download failed verification. Try again.")
    atomic_write(hrtf, data)
    atomic_write(config, surround_config(hrtf).encode())


def status():
    import config_tweaks_nvidia as nvidia
    config, hrtf = surround_paths()
    state = {
        "surround": config.is_file() and hrtf.is_file(),
        "cec": subprocess.run(["systemctl", "is-enabled", "--quiet", CEC_SERVICE],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0,
    }
    sleep = nvidia.status()
    if sleep is not None:
        state["nvidia"] = sleep
    if not sleep and nvidia.legacy_enabled():
        state["nvidia-reset"] = True
    return state


def repair_boot_menu():
    from launcher_i18n import tr
    result = subprocess.run(["pkexec", "/usr/libexec/infinityos-efi-entries", "--repair"],
                            text=True, capture_output=True)
    if result.returncode in (126, 127):
        return "Administrator approval is required to update the boot menu."
    if result.returncode == 3:
        return "Open InfinityConfig on an installed x64 InfinityOS system."
    if result.returncode:
        raise RuntimeError("Could not update the boot menu. Check the EFI partition and try again.")
    names = json.loads(result.stdout)
    if not names:
        return "No supported EFI loaders found on internal drives. The boot menu is unchanged."
    return tr("Boot menu updated for {systems}. Restart to see the entries.").format(systems=", ".join(names))


def apply(action, enabled=True):
    if action in ("nvidia", "nvidia-reset"):
        operation = "loq-enable" if enabled else "loq-disable"
        if action == "nvidia-reset":
            operation = "nvidia-reset"
        result = subprocess.run(["pkexec", "/usr/bin/python3", "-Es", HELPER, operation],
                                text=True, capture_output=True)
        if result.returncode in (126, 127):
            return "Administrator approval is required to change NVIDIA sleep settings."
        if result.returncode:
            raise RuntimeError(result.stderr.strip().splitlines()[-1] if result.stderr.strip()
                               else "Could not change NVIDIA sleep settings.")
        return ("Restart to apply the NVIDIA sleep fix." if enabled else
                "Restart to finish removing the NVIDIA sleep fix.")
    if action == "boot":
        return repair_boot_menu()
    from launcher_backend import _run
    if action == "surround":
        if enabled:
            _run(["pkexec", "dnf", "-y", "install", "pipewire-module-filter-chain-sofa"])
        set_surround(enabled)
        return "Sign out and back in, then select Virtual Headphone Surround in Sound settings. Close EasyEffects and JamesDSP before using it." if enabled else "Surround removed. Sign out and back in to finish."
    if action == "displaylink":
        _run(["pkexec", "/usr/bin/python3", HELPER, "displaylink"])
        return "DisplayLink is installed. Reconnect your dock or restart the computer."
    if action == "cec":
        _run(["pkexec", "/usr/bin/python3", HELPER, "cec-enable" if enabled else "cec-disable"])
        return "CEC synchronization enabled for sleep and wake." if enabled else "CEC synchronization disabled."
    if action == "mirrors":
        _run(["pkexec", "/usr/bin/python3", "-Es", HELPER, "mirrors"])
        return "RPM mirror optimization is enabled."
    raise ValueError("Unknown tweak.")


def mirror_sources():
    import libdnf5.base
    import libdnf5.repo

    base = libdnf5.base.Base()
    base.load_config()
    base.setup()
    base.get_repo_sack().create_repos_from_system_configuration()
    query = libdnf5.repo.RepoQuery(base)
    query.filter_enabled(True)
    repos = []
    for repo in query:
        config = repo.get_config()
        if config.metalink or config.mirrorlist:
            repos.append(repo.get_id())
    return sorted(repos), Path(base.get_config().cachedir)


def optimize_mirrors():
    repos, cachedir = mirror_sources()
    if not repos:
        raise RuntimeError("No enabled RPM repositories offer a mirror list.")

    # Refresh the connection timings while retaining package and metadata caches.
    (cachedir / "fastestmirror.cache").unlink(missing_ok=True)

    settings = [f"{repo}.fastestmirror=1" for repo in repos]
    run([DNF, "--assumeno", "--refresh", "--setopt=cacheonly=none", "--repo=" + ",".join(repos),
         *(f"--setopt={setting}" for setting in settings), "makecache"], timeout=180)
    run([DNF, "config-manager", "setopt", *settings], timeout=20)


def install_displaylink():
    # Use Bazzite's package source, restricted to this driver and its EVDI module.
    # Keeping it enabled permits future driver updates without replacing Mesa/codecs.
    repo = Path("/etc/yum.repos.d/infinityos-displaylink.repo")
    atomic_write(repo, b"""[infinityos-displaylink]
name=DisplayLink (negativo17)
baseurl=https://negativo17.org/repos/multimedia/fedora-$releasever/$basearch/
enabled=1
gpgcheck=1
gpgkey=https://negativo17.org/repos/RPM-GPG-KEY-slaanesh
includepkgs=displaylink libevdi dkms-evdi evdi-kmod* xorg-x11-displaylink
""")
    run(["dnf", "-y", "install", "displaylink", "dkms-evdi", f"kernel-devel-{os.uname().release}"])
    run(["dkms", "autoinstall", "-k", os.uname().release])
    try:
        run(["modprobe", "evdi"])
    except subprocess.CalledProcessError as exc:
        raise RuntimeError("DisplayLink was installed, but its kernel module could not load. With Secure Boot, enroll the DKMS signing key, restart and retry. Otherwise check the EVDI build log.") from exc
    run(["systemctl", "start", "displaylink.service"])


def cec_device():
    devices = sorted(Path("/dev").glob("cec[0-9]*"))
    if devices:
        return str(devices[0])
    result = subprocess.run(["cec-client", "-l"], capture_output=True, text=True, timeout=10, check=True)
    if "com port:" in result.stdout.lower():
        return None  # libCEC's USB adapter
    raise RuntimeError("No CEC adapter found. Connect a compatible HDMI-CEC or USB-CEC adapter and try again.")


def cec_event(wake):
    device = cec_device()
    if device:
        run(["cec-ctl", "-d", device, "--playback"], timeout=5)
        run(["cec-ctl", "-d", device, "--to", "0", "--image-view-on" if wake else "--standby"], timeout=5)
    else:
        run(["cec-client", "-s", "-d", "1"], input="on 0\n" if wake else "standby 0\n", text=True, timeout=10)


def system_action(action):
    if os.geteuid() != 0:
        raise RuntimeError("Administrator authorization is required.")
    if action == "displaylink":
        install_displaylink()
    elif action == "mirrors":
        optimize_mirrors()
    elif action in ("loq-enable", "loq-disable", "nvidia-reset"):
        import config_tweaks_nvidia as nvidia
        nvidia.change(action == "loq-enable", atomic_write, legacy=action == "nvidia-reset")
    elif action == "cec-enable":
        run(["dnf", "-y", "install", "libcec", "v4l-utils"])
        cec_device()
        run(["systemctl", "daemon-reload"])
        # Do not start the sleep service now: that would turn the TV off.
        run(["systemctl", "enable", CEC_SERVICE])
    elif action == "cec-disable":
        run(["systemctl", "disable", CEC_SERVICE])
    elif action in ("cec-sleep", "cec-wake"):
        cec_event(action == "cec-wake")
    else:
        raise ValueError("Unknown system tweak.")


if __name__ == "__main__":
    try:
        if len(sys.argv) != 2:
            raise ValueError("Expected one action.")
        system_action(sys.argv[1])
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
