"""Install and launch Droidloom Android runtime and optional Google Play add-on."""

import fcntl
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import pwd
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request

STATE = Path("/var/lib/infinityos-droidloom")
READY = STATE / "ready.json"
GAPPS_READY = STATE / "gapps.json"
CELL_SPEC = Path("/etc/droidloom/cell.json")
GAPPS_DIR = Path("/usr/lib/droidloom/addons/gapps")
IMAGES_DIR = Path("/usr/lib/droidloom/images")
PACKAGE_HELPER = Path("/usr/lib/droidloom/droidloom-package-helper")
DAEMON = Path("/usr/bin/droidloomd")
HELPER = "/usr/share/infinityos/launcher_android.py"
ICON_PATH = "/usr/share/infinityos/launcher-icons/droidloom.svg"
PLAY_STORE_COMPONENT = "com.android.vending/com.android.vending.AssetBrowserActivity"
# Match Droidloom's catalog ID for this launcher activity and Android user 0.
PLAY_STORE_DESKTOP = "droidloom-ee1c6a3d850841b23d498460f894f6e4.desktop"
PLAY_STORE_ICON = "/usr/share/infinityos/launcher-icons/droidloom-gapps.svg"
ANDROID_SETTINGS_DESKTOP = "droidloom-5cf79f9d6ba0121521071b65313798c2.desktop"
ANDROID_FOLDER = "Android"
ANDROID_FOLDER_PATH = "/org/gnome/desktop/app-folders/folders/Android/"
ANDROID_CATEGORY = "X-Droidloom"
SELINUX_POLICY = Path(__file__).with_name("infinityos_droidloom.cil")

DB_URL = "https://denialwm.github.io/droidloom/{arch}/droidloom.db"
RELEASES_API = "https://api.github.com/repos/denialwm/droidloom/releases/tags/packages"
DOWNLOAD_PREFIX = "https://github.com/denialwm/droidloom/releases/download/packages/"
SUPPORTED_ARCHES = ("x86_64", "aarch64")
SUPPORTED_GPUS = {
    "amdgpu", "i915", "xe", "nvidia",
    "msm", "msm_dpu", "msm_mdp5", "adreno", "panthor", "panfrost",
}
HOST_DEPENDENCY_GROUPS = (
    ("mesa-dri-drivers", "mesa-dri-drivers-freeworld"),
    ("mesa-vulkan-drivers", "mesa-vulkan-drivers-freeworld"),
    ("mesa-libgbm",),
    ("libdrm",),
    ("libwayland-client",),
    ("libxkbcommon",),
    ("pipewire",),
    ("pipewire-libs",),
    ("e2fsprogs",),
    ("erofs-utils",),
    ("iproute",),
    ("nftables",),
    ("iptables-nft", "iptables-legacy"),
    ("android-tools",),
    ("vulkan-loader",),
    ("tar",),
    ("zstd",),
    ("bsdtar",),
)
HOST_DEPENDENCIES = tuple(group[0] for group in HOST_DEPENDENCY_GROUPS)
SKIPPED_MEMBER_PREFIXES = (".BUILDINFO", ".MTREE", ".PKGINFO", ".INSTALL", "usr/share/libalpm")
ALLOWED_MEMBER_PREFIXES = ("usr/bin/", "usr/lib/", "usr/share/")
MENU_FILE = PurePosixPath("etc/xdg/menus/applications-merged/droidloom.menu")
ARCHIVE_ROOT_DIRECTORIES = {"usr", "usr/bin", "usr/lib", "usr/share",
                            *(str(parent) for parent in MENU_FILE.parents if parent.parts)}


def rpm_installed(package):
    return subprocess.run(
        ["rpm", "-q", package],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    ).returncode == 0


def select_missing_packages(groups=HOST_DEPENDENCY_GROUPS):
    prefer_freeworld = any(
        rpm_installed(pkg)
        for pkg in (
            "mesa-vulkan-drivers-freeworld",
            "mesa-va-drivers-freeworld",
            "mesa-vdpau-drivers-freeworld",
        )
    )
    missing = []
    unsatisfied = []
    for group in groups:
        if any(rpm_installed(candidate) for candidate in group):
            continue
        unsatisfied.append(group)
        if prefer_freeworld and "mesa-vulkan-drivers-freeworld" in group:
            missing.append("mesa-vulkan-drivers-freeworld")
        else:
            missing.append(group[0])
    return missing, unsatisfied


def _run_dnf_attempt(flags, packages):
    return subprocess.run(
        ["dnf", "-y", "--setopt=install_weak_deps=False", *flags, "install", *packages],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def install_rpm_groups(groups=HOST_DEPENDENCY_GROUPS):
    """Install only missing packages, escalating conflict flags with minimal side effects."""
    missing, unsatisfied = select_missing_packages(groups)
    if not missing:
        return
    print(f"Installing host dependencies ({len(missing)} package(s))…", flush=True)
    fallback_packages = [group[0] for group in unsatisfied]
    attempts = [
        ((), missing),
        (("--no-best", "--allow-vendor-change"), missing),
        (("--no-best", "--allow-vendor-change", "--allowerasing"), missing),
    ]
    if fallback_packages != missing:
        attempts.append(
            (("--no-best", "--allow-vendor-change", "--allowerasing"), fallback_packages)
        )
    last_output = ""
    for flags, candidate_packages in attempts:
        result = _run_dnf_attempt(flags, candidate_packages)
        if result.returncode == 0:
            return
        if result.stdout and result.stdout.strip():
            last_output = result.stdout.strip()
    skip_result = _run_dnf_attempt(
        ("--no-best", "--allow-vendor-change", "--allowerasing", "--skip-broken"),
        fallback_packages,
    )
    if skip_result.returncode == 0 and all(
        any(rpm_installed(candidate) for candidate in group) for group in unsatisfied
    ):
        return
    if not last_output and skip_result.stdout:
        last_output = skip_result.stdout.strip()
    raise RuntimeError(last_output or "Could not resolve package conflicts for Android dependencies.")


def binder_available(filesystems=Path("/proc/filesystems"), dev=Path("/dev")):
    """Detect built-in Binderfs (Fedora x86_64/ARM64) or loaded binder device nodes."""
    try:
        if any(line.split()[-1:] == ["binder"]
               for line in Path(filesystems).read_text(encoding="utf-8").splitlines()):
            return True
    except OSError:
        pass
    dev = Path(dev)
    return any((dev / node).exists()
               for node in ("binder", "anbox-binder", "binderfs/binder-control"))


def ensure_binder():
    if binder_available():
        return
    subprocess.run(["modprobe", "binder_linux"], check=False,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if binder_available():
        return
    install_rpm_groups([(f"kernel-modules-extra-{os.uname().release}",)])
    subprocess.run(["modprobe", "binder_linux"], check=False,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if not binder_available():
        raise RuntimeError(
            "The running kernel lacks Android Binderfs support. Update the system, restart and retry."
        )


def _attribute(path):
    try:
        return path.read_text().strip().lower()
    except OSError:
        return ""


def _driver(device):
    try:
        return (device / "driver").resolve(strict=True).name
    except (OSError, RuntimeError):
        return ""


def supported_gpu_available(drm=Path("/sys/class/drm")):
    """Match the render drivers Droidloom itself can actually use."""
    for node in Path(drm).glob("renderD[0-9]*"):
        if not node.name[7:].isdigit():
            continue
        device = node / "device"
        driver = _driver(device)
        if driver == "nvidia":
            major = _attribute(device / "driver/module/version").split(".", 1)[0]
            if major.isdecimal() and int(major) < 555:
                continue
        if driver in SUPPORTED_GPUS:
            return True
    return False


def nvidia_displays(pci=Path("/sys/bus/pci/devices")):
    # Include 3D controllers on hybrid laptops, even without a render node.
    # A companion audio or USB function on the same board is not a GPU.
    return [dev for dev in Path(pci).glob("*")
            if _attribute(dev / "vendor") == "0x10de" and
            re.fullmatch(r"0x03[0-9a-f]{4}", _attribute(dev / "class"))]


def nvidia_setup_needed():
    if supported_gpu_available():
        return False
    devices = nvidia_displays()
    for dev in devices:
        driver = _driver(dev)
        if driver == "nvidia":
            major = _attribute(dev / "driver/module/version").split(".", 1)[0]
            if not major.isdecimal() or int(major) >= 555:
                return False  # Try the installed DRM module first.
        elif driver not in ("", "nouveau"):
            return False
    return bool(devices)


def require_gpu():
    if supported_gpu_available():
        return
    devices = nvidia_displays()
    if not devices:
        raise RuntimeError("Droidloom needs a supported graphics driver with an active render device.")
    if any(_driver(dev) == "nvidia" for dev in devices):
        # The PCI driver can be loaded before the DRM module creates its node.
        subprocess.run(["modprobe", "nvidia_drm"], check=False, capture_output=True)
        subprocess.run(["udevadm", "settle", "--timeout=5"], check=False, capture_output=True)
        if supported_gpu_available():
            return
    raise RuntimeError("NVIDIA detected. Droidloom needs NVIDIA driver 555 or newer and an active DRM render device. "
                       "Check the driver, restart, then retry Android in InfinityApps.")


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def atomic_write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.chmod(0o644)
    temporary.replace(path)


def desktop_path(home=None):
    return Path(home or Path.home()) / ".local/share/applications/Droidloom.desktop"


def installed(home=None):
    return bool(
        shutil.which("droidloomctl")
        and READY.is_file()
        and CELL_SPEC.is_file()
        and desktop_path(home).is_file()
    )


def gapps_installed(spec_path=None, addon_dir=None, marker_path=None):
    spec = read_json(spec_path or CELL_SPEC)
    addon = Path(addon_dir or GAPPS_DIR)
    marker = Path(marker_path or GAPPS_READY)
    return bool(
        isinstance(spec, dict)
        and spec.get("gapps_dir") == str(addon)
        and (addon / "manifest.json").is_file()
        and marker.is_file()
    )


def fresh_android_storage(uid, spec_path=None, addon_dir=None):
    """Google Play can only join Android storage that has not booted without it."""
    spec = read_json(spec_path or CELL_SPEC)
    addon = Path(addon_dir or GAPPS_DIR)
    if isinstance(spec, dict) and spec.get("gapps_dir") == str(addon):
        return True
    data_dir = (
        Path(spec["data_dir"])
        if isinstance(spec, dict) and isinstance(spec.get("data_dir"), str)
        else Path(f"/var/lib/droidloom/users/{uid}/data")
    )
    inner = data_dir / "data"
    try:
        return not inner.is_dir() or next(inner.iterdir(), None) is None
    except OSError:
        return False


def install(home, runner):
    runner(["pkexec", "/usr/bin/python3", HELPER, "--initialize"])
    if not READY.is_file() or not CELL_SPEC.is_file():
        raise RuntimeError("Droidloom setup did not finish. Press Apply to retry.")
    desktop = desktop_path(home)
    desktop.parent.mkdir(parents=True, exist_ok=True)
    temporary = desktop.with_suffix(".tmp")
    temporary.write_text(
        "[Desktop Entry]\nType=Application\nName=Droidloom\n"
        "Comment=Run Android applications as native Wayland windows\n"
        f"Exec=/usr/bin/python3 {HELPER} --launch\n"
        f"Icon={ICON_PATH}\n"
        f"Terminal=false\nCategories={ANDROID_CATEGORY};\n",
        encoding="utf-8",
    )
    temporary.replace(desktop)
    sync_android_folder(home, True)
    if shutil.which("systemctl"):
        subprocess.run(["systemctl", "--user", "daemon-reload"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


def _gnome_settings(schema_id, path=None):
    if "GNOME" not in os.environ.get("XDG_CURRENT_DESKTOP", "").split(":"):
        return None
    from gi.repository import Gio

    schema_source = Gio.SettingsSchemaSource.get_default()
    schema = schema_source.lookup(schema_id, True) if schema_source else None
    return Gio.Settings.new_full(schema, None, path) if schema else None


def _play_store_favorite(enabled):
    settings = _gnome_settings("org.gnome.shell")
    if settings is None or not settings.is_writable("favorite-apps"):
        return
    current = settings.get_strv("favorite-apps")
    if enabled and PLAY_STORE_DESKTOP not in current:
        settings.set_strv("favorite-apps", [*current, PLAY_STORE_DESKTOP])
    elif not enabled and PLAY_STORE_DESKTOP in current:
        settings.set_strv("favorite-apps", [entry for entry in current if entry != PLAY_STORE_DESKTOP])
    settings.sync()


def _seed_android_launcher(home, desktop_id, name, icon, action, package):
    desktop = desktop_path(home).with_name(desktop_id)
    if desktop.exists():
        return
    desktop.parent.mkdir(parents=True, exist_ok=True)
    # Droidloom's catalog will replace the entry with the Android app's own icon.
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=desktop.parent) as temporary:
        temporary.write(
            f"[Desktop Entry]\nType=Application\nName={name}\n"
            f"Exec=/usr/bin/python3 {HELPER} {action}\nIcon={icon}\n"
            f"Terminal=false\nCategories={ANDROID_CATEGORY};\nStartupWMClass={package}\n"
        )
        temporary.flush()
        try:
            os.link(temporary.name, desktop)
        except FileExistsError:
            pass


def sync_android_folder(home, enabled):
    if enabled:
        _seed_android_launcher(home, ANDROID_SETTINGS_DESKTOP, "Android Settings",
                               "preferences-system", "--launch", "com.android.settings")
    else:
        desktop_path(home).with_name(ANDROID_SETTINGS_DESKTOP).unlink(missing_ok=True)

    folders = _gnome_settings("org.gnome.desktop.app-folders")
    folder = _gnome_settings("org.gnome.desktop.app-folders.folder", ANDROID_FOLDER_PATH)
    if folders is None or folder is None:
        return False
    children = folders.get_strv("folder-children")
    apps = folder.get_strv("apps")
    categories = folder.get_strv("categories")
    added = enabled and ANDROID_FOLDER not in children
    if enabled:
        launcher = desktop_path(home).name
        if launcher not in apps:
            folder.set_strv("apps", [*apps, launcher])
        if ANDROID_CATEGORY not in categories:
            folder.set_strv("categories", [*categories, ANDROID_CATEGORY])
        if added:
            folder.set_string("name", ANDROID_FOLDER)
            folders.set_strv("folder-children", [*children, ANDROID_FOLDER])
    elif ANDROID_FOLDER in children:
        apps = [entry for entry in apps if entry != desktop_path(home).name]
        categories = [entry for entry in categories if entry != ANDROID_CATEGORY]
        folder.set_strv("apps", apps)
        folder.set_strv("categories", categories)
        if not apps and not categories:
            folders.set_strv("folder-children", [entry for entry in children if entry != ANDROID_FOLDER])
    folders.sync()
    return added


def sync_play_store_launcher(home, enabled):
    if enabled:
        _seed_android_launcher(home, PLAY_STORE_DESKTOP, "Play Store",
                               PLAY_STORE_ICON, "--launch-play-store", "com.android.vending")
    else:
        desktop = desktop_path(home).with_name(PLAY_STORE_DESKTOP)
        desktop.unlink(missing_ok=True)
    _play_store_favorite(enabled)


def install_gapps(home, runner):
    runner(["pkexec", "/usr/bin/python3", HELPER, "--initialize-gapps"])
    if not gapps_installed():
        raise RuntimeError("Google Play setup for Droidloom did not finish. Press Apply to retry.")
    sync_android_folder(home, True)
    sync_play_store_launcher(home, True)


def uninstall(home, runner):
    runner(["pkexec", "/usr/bin/python3", HELPER, "--uninstall"])
    desktop_path(home).unlink(missing_ok=True)
    sync_play_store_launcher(home, False)
    sync_android_folder(home, False)
    if shutil.which("systemctl"):
        subprocess.run(["systemctl", "--user", "daemon-reload"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


def uninstall_gapps(home, runner):
    runner(["pkexec", "/usr/bin/python3", HELPER, "--uninstall-gapps"])
    sync_play_store_launcher(home, False)


def _remove_recorded_files(files, root=Path("/")):
    for rel_posix in sorted(set(files or ()), reverse=True):
        if rel_posix == str(MENU_FILE) or rel_posix.startswith((
            "usr/bin/droidloom",
            "usr/lib/droidloom/",
            "usr/share/droidloom/",
            "usr/share/doc/droidloom/",
            "usr/share/licenses/droidloom-",
        )):
            (Path(root) / rel_posix).unlink(missing_ok=True)


def deinitialize():
    uid, _home = _invoking_user()
    if PACKAGE_HELPER.is_file():
        run([str(PACKAGE_HELPER), "before-remove"])
    else:
        run(["systemctl", "stop", "droidloomd.service"])
    subprocess.run(["systemctl", "disable", "droidloomd.service"], check=False, capture_output=True)
    remove_selinux_policy()
    state = read_json(READY) or {}
    prev_files = state.get("files") if isinstance(state.get("files"), dict) else {}
    for file_list in prev_files.values():
        _remove_recorded_files(file_list)
    gapps_state = read_json(GAPPS_READY) or {}
    _remove_recorded_files(gapps_state.get("files"))
    for path in (
        Path("/usr/lib/droidloom"),
        Path("/usr/share/droidloom"),
        Path("/etc/droidloom"),
    ):
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
    for file_path in (
        READY,
        GAPPS_READY,
        Path("/etc/polkit-1/rules.d/49-droidloom.rules"),
        Path("/usr/lib/systemd/system/droidloomd.service"),
        *Path("/usr/bin").glob("droidloom*"),
        *Path("/usr/lib/systemd/user").glob("droidloom*"),
    ):
        file_path.unlink(missing_ok=True)
    user_data = Path(f"/var/lib/droidloom/users/{uid}/data")
    if user_data.exists():
        backup = Path(f"/var/lib/droidloom/users/{uid}/data.backup")
        if backup.exists():
            backup = backup.with_name(f"data.backup-{time.time_ns()}")
        try:
            user_data.rename(backup)
        except OSError:
            pass
    subprocess.run(["systemctl", "daemon-reload"], check=False, capture_output=True)


def deinitialize_gapps():
    uid, home = _invoking_user()
    if PACKAGE_HELPER.is_file():
        run([str(PACKAGE_HELPER), "before-upgrade"])
    else:
        run(["systemctl", "stop", "droidloomd.service"])
    gapps_state = read_json(GAPPS_READY) or {}
    _remove_recorded_files(gapps_state.get("files"))
    if GAPPS_DIR.is_dir():
        shutil.rmtree(GAPPS_DIR, ignore_errors=True)
    GAPPS_READY.unlink(missing_ok=True)
    if PACKAGE_HELPER.is_file():
        _configure_user(uid, home)


def run(command):
    subprocess.run(command, check=True)


def _fetch_bytes(url, limit, timeout=60):
    request = urllib.request.Request(url, headers={"User-Agent": "InfinityApps"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = response.read(limit + 1)
    if len(payload) > limit:
        raise RuntimeError(f"Metadata from {url} exceeds the expected size limit.")
    return payload


def _parse_desc(text):
    fields = {}
    current = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            current = None
        elif line.startswith("%") and line.endswith("%") and len(line) > 2:
            current = line[1:-1]
            fields.setdefault(current, [])
        elif current is not None:
            fields[current].append(line)
    return fields


def version_key(version):
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]+(?:[.][0-9]+)*-[0-9]+", version):
        raise RuntimeError(f"Unrecognized Droidloom package version: {version}")
    upstream, release = version.split("-")
    return tuple(map(int, upstream.split("."))), int(release)


def parse_repo_db(archive_bytes, arch):
    if arch not in SUPPORTED_ARCHES:
        raise RuntimeError(f"Droidloom requires x86_64 or aarch64 (found {arch}).")
    packages = {}
    with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode="r:gz") as archive:
        for member in archive.getmembers():
            if not member.isfile() or not member.name.endswith("/desc"):
                continue
            if member.size > 65_536:
                raise RuntimeError("Droidloom repository entry is unexpectedly large.")
            with archive.extractfile(member) as handle:
                desc = _parse_desc(handle.read().decode("utf-8"))
            name = (desc.get("NAME") or [""])[0]
            version = (desc.get("VERSION") or [""])[0]
            filename = (desc.get("FILENAME") or [""])[0]
            sha256 = (desc.get("SHA256SUM") or [""])[0].lower()
            csize = int((desc.get("CSIZE") or ["0"])[0])
            depends = tuple(desc.get("DEPENDS", ()))
            if name not in {"droidloom-runtime", "droidloom-image", "droidloom-base", "droidloom-gapps"}:
                continue
            version_key(version)
            if (filename != f"{name}-{version}-{arch}.pkg.tar.zst"
                    or not re.fullmatch(r"[0-9a-f]{64}", sha256)
                    or not 0 < csize <= 2_000_000_000):
                raise RuntimeError(f"Invalid Droidloom package metadata for {name}.")
            packages[name] = {
                "name": name,
                "version": version,
                "filename": filename,
                "size": csize,
                "sha256": sha256,
                "depends": depends,
            }
    for required in ("droidloom-runtime", "droidloom-image", "droidloom-base"):
        if required not in packages:
            raise RuntimeError(f"Droidloom repository is missing {required} for {arch}.")
    runtime = packages["droidloom-runtime"]
    image = packages["droidloom-image"]
    base = packages["droidloom-base"]
    if arch == "x86_64" and version_key(image["version"]) < version_key("0.1.0-65"):
        raise RuntimeError("The x86_64 Android image predates the upstream Gatekeeper fix. Refresh and retry.")
    if f"droidloom-image={image['version']}" not in runtime["depends"]:
        raise RuntimeError("Droidloom runtime and image versions do not match.")
    if f"droidloom-base={base['version']}" not in image["depends"]:
        raise RuntimeError("Droidloom image and base versions do not match.")
    if "droidloom-gapps" in packages:
        base_rel = base["version"].rsplit("-", 1)[-1]
        gapps_rel = packages["droidloom-gapps"]["version"].rsplit("-", 1)[-1]
        if base_rel != gapps_rel:
            raise RuntimeError("Google Play add-on release does not match Droidloom base images.")
    return packages


def resolve_packages(arch, timeout=30):
    db_bytes = _fetch_bytes(DB_URL.format(arch=arch), 2_000_000, timeout=timeout)
    try:
        packages = parse_repo_db(db_bytes, arch)
    except (tarfile.TarError, EOFError, ValueError) as error:
        raise RuntimeError("Invalid Droidloom repository database.") from error
    release = json.loads(_fetch_bytes(RELEASES_API, 5_000_000, timeout=timeout).decode("utf-8"))
    if not isinstance(release, dict) or not isinstance(release.get("assets"), list):
        raise RuntimeError("Invalid Droidloom package release.")
    assets = {
        asset["name"]: asset
        for asset in release.get("assets", ())
        if isinstance(asset, dict) and isinstance(asset.get("name"), str)
    }
    for entry in packages.values():
        asset = assets.get(entry["filename"])
        expected_url = DOWNLOAD_PREFIX + entry["filename"]
        if (asset is None
                or asset.get("browser_download_url") != expected_url
                or asset.get("size") != entry["size"]
                or str(asset.get("digest", "")).lower() != f"sha256:{entry['sha256']}"):
            raise RuntimeError(f"GitHub release verification failed for {entry['filename']}.")
    return packages


def download_verified(entry, directory):
    destination = Path(directory) / entry["filename"]
    url = DOWNLOAD_PREFIX + entry["filename"]
    print(f"Downloading {entry['name']} ({entry['version']})…", flush=True)
    request = urllib.request.Request(url, headers={"User-Agent": "InfinityApps"})
    digest = hashlib.sha256()
    received = 0
    with urllib.request.urlopen(request, timeout=120) as response, destination.open("wb") as output:
        while chunk := response.read(1024 * 1024):
            received += len(chunk)
            if received > entry["size"]:
                raise RuntimeError(f"{entry['filename']} exceeded its verified download size.")
            digest.update(chunk)
            output.write(chunk)
    if received != entry["size"] or digest.hexdigest() != entry["sha256"]:
        raise RuntimeError(f"{entry['filename']} failed size or SHA-256 verification.")
    return destination


def _validate_archive_members(listing):
    members = []
    for raw in listing.splitlines():
        normalized = raw.strip()
        while normalized.startswith("./"):
            normalized = normalized.removeprefix("./")
        if not normalized:
            continue
        path = PurePosixPath(normalized.rstrip("/"))
        if not path.parts or path.is_absolute() or ".." in path.parts:
            raise RuntimeError(f"Unsafe path in Droidloom archive: {raw}")
        rel = str(path)
        if any(rel == prefix or rel.startswith(prefix + "/") for prefix in SKIPPED_MEMBER_PREFIXES):
            continue
        if rel in ARCHIVE_ROOT_DIRECTORIES:
            continue
        if path != MENU_FILE and not rel.startswith(ALLOWED_MEMBER_PREFIXES):
            raise RuntimeError(f"Unexpected installation path in Droidloom archive: {rel}")
        members.append(rel)
    if not members:
        raise RuntimeError("Droidloom package archive contained no installable files.")
    return members


def install_archive(archive_path, root=Path("/"), previous_files=()):
    root = Path(root)
    listing = subprocess.run(
        ["bsdtar", "-tf", str(archive_path)],
        capture_output=True, text=True, check=True,
    ).stdout
    _validate_archive_members(listing)
    with tempfile.TemporaryDirectory(prefix="droidloom-stage-", dir="/var/tmp") as staging_dir:
        staging = Path(staging_dir)
        subprocess.run(
            [
                "bsdtar", "--no-same-owner", "--no-same-permissions",
                "--exclude=.BUILDINFO", "--exclude=.MTREE",
                "--exclude=.PKGINFO", "--exclude=.INSTALL",
                "--exclude=usr/share/libalpm*",
                "-xf", str(archive_path), "-C", str(staging),
            ],
            check=True,
        )
        installed_files = []
        for item in sorted(staging.rglob("*")):
            rel = item.relative_to(staging)
            rel_posix = rel.as_posix()
            mode = item.lstat().st_mode
            if rel_posix in ARCHIVE_ROOT_DIRECTORIES:
                if not stat.S_ISDIR(mode):
                    raise RuntimeError(f"Expected a directory in Droidloom archive: {rel_posix}")
            elif rel == MENU_FILE:
                if not stat.S_ISREG(mode):
                    raise RuntimeError(f"Expected a regular file in Droidloom archive: {rel_posix}")
            elif not rel_posix.startswith(ALLOWED_MEMBER_PREFIXES):
                raise RuntimeError(f"Refusing unexpected staged path: {rel_posix}")
            target = root / rel
            if stat.S_ISLNK(mode):
                link_target = os.readlink(item)
                if os.path.isabs(link_target) or ".." in PurePosixPath(link_target).parts:
                    raise RuntimeError(f"Unsafe symlink in Droidloom archive: {rel_posix}")
                target.parent.mkdir(parents=True, exist_ok=True)
                temporary = target.parent / f".{target.name}.infinityos-tmp"
                temporary.unlink(missing_ok=True)
                temporary.symlink_to(link_target)
                temporary.replace(target)
                installed_files.append(rel_posix)
            elif stat.S_ISDIR(mode):
                if target.is_symlink():
                    raise RuntimeError(f"Refusing symlinked system directory: {target}")
                target.mkdir(parents=True, exist_ok=True)
            elif stat.S_ISREG(mode):
                permissions = 0o755 if mode & 0o111 else 0o644
                target.parent.mkdir(parents=True, exist_ok=True)
                temporary = target.parent / f".{target.name}.infinityos-tmp"
                shutil.copyfile(item, temporary)
                temporary.chmod(permissions)
                temporary.replace(target)
                installed_files.append(rel_posix)
            else:
                raise RuntimeError(f"Unsupported archive entry type: {rel_posix}")
    _remove_recorded_files(set(previous_files) - set(installed_files), root)
    return sorted(installed_files)


def _invoking_user():
    if os.geteuid() != 0:
        raise RuntimeError("Droidloom setup requires administrator authorization.")
    raw_uid = os.environ.get("PKEXEC_UID", "")
    if not raw_uid.isdecimal() or int(raw_uid) == 0:
        raise RuntimeError("Droidloom setup must be authorized by a desktop user account.")
    uid = int(raw_uid)
    account = pwd.getpwuid(uid)
    home = Path(account.pw_dir)
    if not home.is_absolute():
        raise RuntimeError("Desktop user home directory must be an absolute path.")
    return uid, home


def _restore_selinux_labels():
    if not shutil.which("restorecon"):
        return
    targets = [
        path for path in (
            "/usr/lib/droidloom",
            "/usr/share/droidloom",
            "/usr/lib/systemd/system/droidloomd.service",
            "/usr/share/polkit-1/actions/org.droidloom.setup.policy",
            f"/{MENU_FILE}",
            *(str(p) for p in Path("/usr/bin").glob("droidloom*")),
            *(str(p) for p in Path("/usr/lib/systemd/user").glob("droidloom*")),
        )
        if Path(path).exists()
    ]
    if targets:
        run(["restorecon", "-R", *targets])


SETUP_PATHS = (
    "/etc/droidloom",
    "/etc/polkit-1/rules.d",
    "/usr/lib/droidloom/addons",
    "/usr/share/droidloom",
    "/var/lib/droidloom",
)


def repair_setup_ancestors(paths=SETUP_PATHS, root=Path("/")):
    """Drop group/other write from root-owned ancestors the Droidloom helper validates.

    Earlier InfinityOS images copied their overlay with git-archive's default 0775
    directory mode, leaving /etc and /usr group-writable. The helper (correctly)
    refuses such paths, so tighten them before setup. Sticky directories such as
    /tmp and directories owned by other accounts are never touched.
    """
    root = Path(root)
    repaired = []
    for raw in paths:
        candidate = PurePosixPath(raw)
        chain = [candidate, *candidate.parents]
        for part in reversed(chain):
            target = root.joinpath(*part.parts[1:])
            try:
                info = os.lstat(target)
            except FileNotFoundError:
                break
            if not stat.S_ISDIR(info.st_mode):
                break
            if (info.st_uid == 0 and info.st_mode & 0o022
                    and not info.st_mode & stat.S_ISVTX):
                os.chmod(target, stat.S_IMODE(info.st_mode) & ~0o022)
                repaired.append(str(part))
    return repaired


DEFAULT_SUBORDINATE_START = 100000
DEFAULT_SUBORDINATE_COUNT = 100000


def parse_subordinate_ids(path, username, uid=None):
    """Return list of (start, count) allocations for username or uid from /etc/subuid or /etc/subgid."""
    entries = []
    targets = {username}
    if uid is not None:
        targets.add(str(uid))
    try:
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return entries
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(":")
        if len(parts) < 3 or parts[0] not in targets:
            continue
        if parts[1].isdecimal() and parts[2].isdecimal():
            entries.append((int(parts[1]), int(parts[2])))
    return entries


def has_subordinate_range(entries, req_start, req_count):
    req_end = req_start + req_count
    return any(start <= req_start and (start + count) >= req_end for start, count in entries)


def required_subordinate_ranges(spec_path=CELL_SPEC):
    spec = read_json(spec_path) or {}
    ranges = {}
    for key in ("subordinate_uids", "subordinate_gids"):
        block = spec.get(key) if isinstance(spec, dict) else None
        if isinstance(block, dict) and isinstance(block.get("start"), int) and isinstance(block.get("count"), int):
            ranges[key] = (block["start"], block["count"])
        else:
            ranges[key] = (DEFAULT_SUBORDINATE_START, DEFAULT_SUBORDINATE_COUNT)
    return ranges


def ensure_subordinate_ids(
    username,
    uid=None,
    spec_path=CELL_SPEC,
    subuid_path=Path("/etc/subuid"),
    subgid_path=Path("/etc/subgid"),
    runner=None,
):
    """Validate required subordinate UID/GID ranges and safely add them with usermod if absent."""
    runner = runner or run
    ranges = required_subordinate_ranges(spec_path)
    uid_start, uid_count = ranges["subordinate_uids"]
    gid_start, gid_count = ranges["subordinate_gids"]

    uid_entries = parse_subordinate_ids(subuid_path, username, uid)
    gid_entries = parse_subordinate_ids(subgid_path, username, uid)
    need_uid = not has_subordinate_range(uid_entries, uid_start, uid_count)
    need_gid = not has_subordinate_range(gid_entries, gid_start, gid_count)

    if need_uid or need_gid:
        cmd = ["usermod"]
        if need_uid:
            cmd.extend(["--add-subuids", f"{uid_start}-{uid_start + uid_count - 1}"])
        if need_gid:
            cmd.extend(["--add-subgids", f"{gid_start}-{gid_start + gid_count - 1}"])
        cmd.append(username)
        try:
            runner(cmd)
        except (OSError, subprocess.CalledProcessError) as exc:
            raise RuntimeError(
                f"Droidloom requires subordinate IDs {uid_start}-{uid_start + uid_count - 1} for {username} "
                f"(existing ranges alone are insufficient), and adding them with usermod failed: {exc}"
            ) from exc

        uid_entries = parse_subordinate_ids(subuid_path, username, uid)
        gid_entries = parse_subordinate_ids(subgid_path, username, uid)
        if not has_subordinate_range(uid_entries, uid_start, uid_count) or not has_subordinate_range(gid_entries, gid_start, gid_count):
            raise RuntimeError(
                f"Subordinate ID range {uid_start}:{uid_count} is still missing in /etc/subuid or /etc/subgid for {username} after usermod."
            )


def selinux_enabled():
    return Path("/sys/fs/selinux/enforce").is_file()


def droidloom_selinux_ready():
    try:
        context = os.getxattr(DAEMON, "security.selinux")
    except OSError:
        return False
    return context.split(b":", 3)[2:3] == [b"infinityos_droidloom_exec_t"]


def install_selinux_policy():
    if not selinux_enabled():
        return
    run(["semodule", "-X", "200", "-i", str(SELINUX_POLICY)])
    run(["restorecon", "-F", str(DAEMON)])
    if not droidloom_selinux_ready():
        raise RuntimeError("The Android service could not be labeled for the InfinityOS SELinux policy.")


def remove_selinux_policy():
    if not selinux_enabled():
        return
    modules = subprocess.run(["semodule", "-lfull"], capture_output=True, text=True, check=True)
    if any(line.split()[:2] == ["200", SELINUX_POLICY.stem] for line in modules.stdout.splitlines()):
        run(["semodule", "-X", "200", "-r", SELINUX_POLICY.stem])


def repair_selinux_policy():
    uid, _home = _invoking_user()
    spec = read_json(CELL_SPEC)
    if not READY.is_file() or not isinstance(spec, dict) or spec.get("host_uid") != uid:
        raise RuntimeError("Finish installing Droidloom for this desktop user before repairing its SELinux policy.")
    if not selinux_enabled() or droidloom_selinux_ready():
        return
    if subprocess.run(["systemctl", "is-active", "--quiet", "droidloomd.service"]).returncode == 0:
        try:
            result = _user_droidloomctl(uid, pwd.getpwuid(uid).pw_name, ["stop"], timeout=45)
        except subprocess.TimeoutExpired as error:
            raise RuntimeError("Droidloom timed out while stopping for the SELinux repair.") from error
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or "Stop Droidloom before repairing its SELinux policy.")
        run(["systemctl", "stop", "droidloomd.service"])
    install_selinux_policy()


def _user_droidloomctl(uid, username, args, timeout=20):
    env_cmd = [
        "runuser", "-u", username, "--", "env",
        f"XDG_RUNTIME_DIR=/run/user/{uid}",
        f"DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/{uid}/bus",
        "droidloomctl", *args,
    ]
    return subprocess.run(env_cmd, capture_output=True, text=True, timeout=timeout, check=False)


def _collect_boot_diagnostics(uid, username):
    lines = []
    crashes = _user_droidloomctl(uid, username, ["crashes"], timeout=10)
    if crashes.stdout and crashes.stdout.strip():
        lines.extend(crashes.stdout.strip().splitlines()[-8:])
    dlogs = _user_droidloomctl(uid, username, ["logs", "-n", "30"], timeout=10)
    if dlogs.stdout and dlogs.stdout.strip():
        lines.extend(dlogs.stdout.strip().splitlines()[-12:])
    jres = subprocess.run(
        ["journalctl", "-b", "-u", "droidloomd.service", "-n", "25", "--no-pager"],
        capture_output=True, text=True, timeout=10, check=False,
    )
    if jres.stdout and jres.stdout.strip():
        lines.extend(jres.stdout.strip().splitlines()[-10:])
    return "\n".join(lines[-25:])


def verify_first_boot(uid, username, timeout=90, poll_interval=3.0, crash_limit=3):
    """Start Droidloom, wait for Android readiness up to timeout, and stop crash loops on failure."""
    subprocess.run(["systemctl", "start", "droidloomd.service"], check=False, capture_output=True, text=True)
    start_res = _user_droidloomctl(uid, username, ["start", "--no-wait"], timeout=20)
    if start_res.returncode != 0:
        diag = _collect_boot_diagnostics(uid, username)
        subprocess.run(["systemctl", "stop", "droidloomd.service"], check=False, capture_output=True)
        detail = start_res.stderr.strip() or start_res.stdout.strip() or "droidloomctl start failed"
        raise RuntimeError(f"Droidloom failed to start cell ({detail}).\n{diag}".strip())

    deadline = time.monotonic() + timeout
    restarting_streak = 0
    last_stage = "starting cell"
    while time.monotonic() < deadline:
        status_res = _user_droidloomctl(uid, username, ["status"], timeout=10)
        status_text = (status_res.stdout or "") + "\n" + (status_res.stderr or "")
        lowered = status_text.lower()
        if "android is ready" in lowered or ("sys.boot_completed" in lowered and "1" in lowered):
            return
        if "android runtime: restarting" in lowered:
            restarting_streak += 1
            last_stage = "Android runtime restarting (boot animation running)" if "boot animation: running" in lowered else "Android runtime restarting"
            if restarting_streak >= crash_limit:
                diag = _collect_boot_diagnostics(uid, username)
                subprocess.run(["systemctl", "stop", "droidloomd.service"], check=False, capture_output=True)
                raise RuntimeError(
                    f"Droidloom entered a crash loop during {last_stage} (stopped after {crash_limit} restarts).\n{diag}".strip()
                )
        else:
            restarting_streak = 0
            for line in status_text.splitlines():
                if line.strip():
                    last_stage = line.strip()
                    break
        time.sleep(poll_interval)

    diag = _collect_boot_diagnostics(uid, username)
    subprocess.run(["systemctl", "stop", "droidloomd.service"], check=False, capture_output=True)
    raise RuntimeError(
        f"Droidloom timed out after {timeout}s at stage: {last_stage}.\n{diag}".strip()
    )


def _configure_user(uid, home):
    repair_setup_ancestors()
    run([
        str(PACKAGE_HELPER), "setup",
        "--uid", str(uid),
        "--data-home", str(home / ".local/share"),
        "--state-home", str(home / ".local/state"),
    ])


def update_version(state, versions, gapps=None):
    """Only offer complete upgrades. The base can lag the runtime by several builds."""
    installed_versions = {
        "droidloom-runtime": state.get("runtime_version"),
        "droidloom-image": state.get("image_version"),
        "droidloom-base": state.get("base_version"),
    }
    if gapps is not None:
        installed_versions["droidloom-gapps"] = gapps.get("version")
    newer = False
    for name, current in installed_versions.items():
        if name not in versions:
            raise RuntimeError(f"Upstream has no matching {name} package. Existing installation kept.")
        candidate = version_key(versions[name])
        installed = version_key(current)
        if candidate < installed:
            raise RuntimeError(f"Refusing a downgrade of {name}. Refresh the repository and retry.")
        newer |= candidate > installed
    return versions["droidloom-runtime"] if newer else None


def configured_addon(spec):
    """Keep Google Play opt-in across upgrades, including a change of Android base."""
    if not GAPPS_READY.is_file() and not spec.get("gapps_dir"):
        return None
    addon = read_json(GAPPS_READY)
    if not isinstance(addon, dict) or spec.get("gapps_dir") != str(GAPPS_DIR):
        raise RuntimeError("Check the existing Google Play installation in InfinityApps before updating.")
    return addon


def initialize(*, update_only=False):
    uid, home = _invoking_user()
    username = pwd.getpwuid(uid).pw_name
    os.umask(0o022)
    arch = os.uname().machine
    if arch not in SUPPORTED_ARCHES:
        raise RuntimeError("Droidloom is available on x64 and ARM64 computers.")
    previous = read_json(READY) if READY.exists() else {}
    spec = read_json(CELL_SPEC) if CELL_SPEC.exists() else {}
    if not isinstance(previous, dict) or not isinstance(spec, dict):
        raise RuntimeError("Cannot read the existing Droidloom installation records.")
    if spec and spec.get("host_uid") != uid:
        raise RuntimeError("Droidloom is configured for a different desktop user.")
    if update_only and (not previous or not spec or previous.get("architecture") != arch):
        raise RuntimeError("Droidloom is no longer installed for this desktop user.")
    addon = configured_addon(spec)
    packages = resolve_packages(arch)
    versions = {name: package["version"] for name, package in packages.items()}
    if addon is not None and not previous:
        raise RuntimeError("Cannot update the Google Play add-on without a Droidloom installation record.")
    if previous:
        available = update_version(previous, versions, addon)
        if update_only and not available:
            print("Droidloom is already up to date.", flush=True)
            return
    ensure_binder()
    require_gpu()
    prev_files = previous.get("files") if isinstance(previous.get("files"), dict) else {}
    reuse_base = (
        previous.get("base_version") == packages["droidloom-base"]["version"]
        and (IMAGES_DIR / "images").is_dir()
        and PACKAGE_HELPER.is_file()
        and bool(shutil.which("droidloomctl"))
        and bool(prev_files.get("droidloom-base"))
    )
    order = ["droidloom-image", "droidloom-runtime"]
    if not reuse_base:
        order.insert(0, "droidloom-base")
    if addon is not None and (not reuse_base or addon["version"] != versions["droidloom-gapps"]):
        order.append("droidloom-gapps")

    # Keep large archives off the session tmpfs. Even a small runtime update
    # replaces a 1 GiB vendor image. Fetch and verify the whole set before stop.
    required_free = 1_500_000_000 + sum(packages[name]["size"] for name in order)
    if not reuse_base:
        required_free += 1_500_000_000
    if "droidloom-gapps" in order:
        required_free += 750_000_000
    if shutil.disk_usage("/var/tmp").free < required_free:
        raise RuntimeError("Not enough free disk space in /var/tmp to update Droidloom.")

    recorded_files = dict(prev_files)
    addon_files = None
    with tempfile.TemporaryDirectory(prefix="infinity-droidloom-", dir="/var/tmp") as download_dir:
        downloaded = [(name, download_verified(packages[name], download_dir)) for name in order]
        install_rpm_groups()
        if PACKAGE_HELPER.is_file():
            run([str(PACKAGE_HELPER), "before-upgrade"])
        print("Installing Droidloom…", flush=True)
        for name, archive in downloaded:
            if name == "droidloom-gapps":
                addon_files = install_archive(archive, Path("/"), addon.get("files", ()))
            else:
                recorded_files[name] = install_archive(archive, Path("/"), prev_files.get(name, ()))

    _restore_selinux_labels()
    install_selinux_policy()
    run(["systemctl", "daemon-reload"])
    _configure_user(uid, home)
    if not CELL_SPEC.is_file():
        raise RuntimeError("Droidloom setup did not create /etc/droidloom/cell.json.")
    ensure_subordinate_ids(username, uid=uid, spec_path=CELL_SPEC)
    if addon is not None:
        updated = read_json(CELL_SPEC)
        if not isinstance(updated, dict) or updated.get("gapps_dir") != str(GAPPS_DIR):
            raise RuntimeError("Droidloom did not reactivate the installed Google Play add-on.")
        if addon_files is not None:
            atomic_write_json(GAPPS_READY, {
                "architecture": arch, "version": versions["droidloom-gapps"],
                "base_version": versions["droidloom-base"], "files": addon_files,
            })
    atomic_write_json(READY, {
        "architecture": arch,
        "runtime_version": packages["droidloom-runtime"]["version"],
        "image_version": packages["droidloom-image"]["version"],
        "base_version": packages["droidloom-base"]["version"],
        "files": recorded_files,
    })


def initialize_gapps():
    uid, home = _invoking_user()
    os.umask(0o022)
    arch = os.uname().machine
    state = read_json(READY)
    if not isinstance(state, dict) or not PACKAGE_HELPER.is_file() or not CELL_SPEC.is_file():
        raise RuntimeError("Install Droidloom before enabling Google Play for Droidloom.")
    if not fresh_android_storage(uid):
        raise RuntimeError(
            f"Android already started without Google Play. Stop Droidloom and move /var/lib/droidloom/users/{uid}/data aside before enabling Google Play."
        )
    packages = resolve_packages(arch)
    if "droidloom-gapps" not in packages:
        raise RuntimeError(f"Google Play for Droidloom is not published for {arch}.")
    if state.get("base_version") != packages["droidloom-base"]["version"]:
        raise RuntimeError("Update Droidloom first so its base Android images match Google Play.")
    if shutil.disk_usage("/var/lib").free < 1_500_000_000:
        raise RuntimeError("At least 1.5 GB of free disk space is required for Google Play.")

    previous = read_json(GAPPS_READY) or {}
    with tempfile.TemporaryDirectory(prefix="infinity-droidloom-gapps-") as download_dir:
        archive = download_verified(packages["droidloom-gapps"], download_dir)
        run([str(PACKAGE_HELPER), "before-upgrade"])
        GAPPS_READY.unlink(missing_ok=True)
        installed_files = install_archive(archive, Path("/"), previous.get("files", ()))
    _restore_selinux_labels()
    _configure_user(uid, home)
    spec = read_json(CELL_SPEC)
    if not isinstance(spec, dict) or spec.get("gapps_dir") != str(GAPPS_DIR):
        raise RuntimeError("Droidloom did not activate Google Play on the current Android storage.")
    atomic_write_json(GAPPS_READY, {
        "architecture": arch,
        "version": packages["droidloom-gapps"]["version"],
        "base_version": packages["droidloom-base"]["version"],
        "files": installed_files,
    })


def launch(play_store=False):
    if not os.environ.get("WAYLAND_DISPLAY"):
        raise RuntimeError(
            "Droidloom requires a Wayland desktop session. Sign in to the standard InfinityOS desktop and try again."
        )
    if not READY.is_file() or not CELL_SPEC.is_file():
        raise RuntimeError("Finish installing Droidloom in InfinityApps before starting Android.")
    if play_store and not gapps_installed():
        raise RuntimeError("Enable Google Play for Droidloom in InfinityApps before opening Play Store.")
    home = Path.home()
    if sync_android_folder(home, True) and gapps_installed():
        sync_play_store_launcher(home, True)
    if selinux_enabled() and not droidloom_selinux_ready():
        result = subprocess.run(
            ["pkexec", "/usr/bin/python3", "-I", HELPER, "--repair-selinux"],
            capture_output=True, text=True,
        )
        if result.returncode or not droidloom_selinux_ready():
            raise RuntimeError(
                result.stderr.strip() or
                "Droidloom needs administrator authorization to set up its SELinux policy."
            )
    target = (
        ["droidloomctl", "launch", "com.android.vending", "--component", PLAY_STORE_COMPONENT]
        if play_store else ["droidloomctl", "launch", "com.android.settings"]
    )
    for command in (["droidloomctl", "start"], target):
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError(
                result.stderr.strip() or result.stdout.strip() or "Droidloom could not start Android."
            )


def show_error(message):
    import gi
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk, Pango

    app = Gtk.Application(application_id="org.infinityos.AndroidError")

    def activate(application):
        window = Gtk.ApplicationWindow(
            application=application, title="Droidloom", default_width=520, resizable=False
        )
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        for side in ("top", "bottom", "start", "end"):
            getattr(box, "set_margin_" + side)(24)
        scroller = Gtk.ScrolledWindow(propagate_natural_height=True, max_content_height=260)
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        label = Gtk.Label(
            label=message, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
            max_width_chars=62, xalign=0, selectable=True,
        )
        scroller.set_child(label)
        box.append(scroller)
        button = Gtk.Button(label="Close", halign=Gtk.Align.END)
        button.connect("clicked", lambda *_: window.close())
        box.append(button)
        window.set_child(box)
        window.present()

    app.connect("activate", activate)
    app.run([])


def _run_maintenance(action):
    _invoking_user()
    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / "maintenance.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        action()


if __name__ == "__main__":
    maintenance = {
        "--initialize": initialize,
        "--initialize-gapps": initialize_gapps,
        "--uninstall": deinitialize,
        "--uninstall-gapps": deinitialize_gapps,
        "--repair-selinux": repair_selinux_policy,
        "--update": lambda: initialize(update_only=True),
    }
    try:
        args = sys.argv[1:]
        if len(args) == 1 and args[0] in maintenance:
            _run_maintenance(maintenance[args[0]])
        elif args == ["--launch"]:
            launch()
        elif args == ["--launch-play-store"]:
            launch(play_store=True)
        else:
            raise RuntimeError("Unknown Android action.")
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        if args in (["--launch"], ["--launch-play-store"]):
            show_error(str(error))
        else:
            print(str(error), file=sys.stderr)
        sys.exit(1)
