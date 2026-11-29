"""Initialize Fedora Waydroid before exposing its one-click Android launcher."""

import configparser
import os
from pathlib import Path
import shutil
import subprocess
import sys

STATE = Path("/var/lib/waydroid")
READY = Path("/var/lib/infinityos-waydroid/ready")
HELPER = "/usr/share/infinityos/launcher_android.py"


def images_ready(state=None):
    state = Path(state or STATE)
    cfg = configparser.ConfigParser()
    try:
        cfg.read(state / "waydroid.cfg")
        images = Path(cfg.get("waydroid", "images_path"))
        return ((state / "rootfs").is_dir() and
                all((images / name).is_file() and (images / name).stat().st_size > 0
                    for name in ("system.img", "vendor.img")))
    except (OSError, configparser.Error):
        return False


def installed(home=None):
    desktop = Path(home or Path.home()) / ".local/share/applications/Waydroid.desktop"
    return bool(shutil.which("waydroid") and READY.is_file() and desktop.is_file())


def install(home, run):
    run(["pkexec", "/usr/bin/python3", HELPER, "--initialize"])
    # No launcher or successful catalog state after a failed download/initialization.
    if not READY.is_file():
        raise RuntimeError("Android initialization did not finish. Press APPLY to retry.")
    desktop = Path(home) / ".local/share/applications/Waydroid.desktop"
    desktop.parent.mkdir(parents=True, exist_ok=True)
    desktop.write_text(
        "[Desktop Entry]\nType=Application\nName=Waydroid\n"
        "Comment=Start Android\n"
        f"Exec=/usr/bin/python3 {HELPER} --launch\n"
        "Icon=waydroid\nTerminal=false\nCategories=System;Emulator;\n",
        encoding="utf-8",
    )


def run(command):
    subprocess.run(command, check=True)


def needs_software_rendering():
    drivers = {node.resolve().name for node in Path("/sys/class/drm").glob("renderD*/device/driver")}
    # Intel, AMD and virtio can use Mesa. NVIDIA-only and unsupported VM GPUs
    # use Waydroid's documented SwiftShader fallback.
    return not drivers.intersection({"i915", "xe", "amdgpu", "radeon", "virtio_gpu", "panfrost", "msm", "asahi"})


def initialize():
    if os.geteuid() != 0:
        raise RuntimeError("Android setup requires administrator authorization.")
    os.umask(0o022)
    READY.unlink(missing_ok=True)
    run(["dnf", "-y", "install", "waydroid"])
    if subprocess.run(["modprobe", "binder_linux"], check=False).returncode:
        run(["dnf", "-y", "install", f"kernel-modules-extra-{os.uname().release}"])
        try:
            run(["modprobe", "binder_linux"])
        except subprocess.CalledProcessError as exc:
            raise RuntimeError("The running kernel lacks Android Binder support. Update the system, restart and retry.") from exc
    fresh = not images_ready()
    if fresh:
        if (STATE / "waydroid.cfg").is_file() and (STATE / "rootfs").is_dir():
            run(["waydroid", "upgrade"])
        else:
            run(["waydroid", "init", "-c", "https://ota.waydro.id/system",
                 "-v", "https://ota.waydro.id/vendor", "-s", "VANILLA"])
    if not images_ready():
        raise RuntimeError("Android images are incomplete. Check the connection and retry installation.")
    if fresh and needs_software_rendering():
        path = STATE / "waydroid.cfg"
        cfg = configparser.ConfigParser()
        cfg.read(path)
        if not cfg.has_section("properties"):
            cfg.add_section("properties")
        cfg["properties"]["ro.hardware.gralloc"] = "default"
        cfg["properties"]["ro.hardware.egl"] = "swiftshader"
        temporary = path.with_suffix(".tmp")
        with temporary.open("w", encoding="utf-8") as output:
            cfg.write(output)
        temporary.replace(path)
    # Reapply saved properties on retries too, including an interrupted first
    # SwiftShader setup. Offline mode preserves the installed image variant.
    run(["waydroid", "upgrade", "-o"])
    if shutil.which("restorecon"):
        run(["restorecon", "-R", str(STATE)])
    if shutil.which("firewall-cmd") and subprocess.run(
            ["firewall-cmd", "--state"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
        # Limit this exception to the Android bridge; never disable the firewall.
        for scope in (["--permanent"], []):
            run(["firewall-cmd", *scope, "--zone=trusted", "--add-interface=waydroid0"])
    run(["systemctl", "enable", "--now", "waydroid-container.service"])
    run(["systemctl", "is-active", "--quiet", "waydroid-container.service"])
    READY.parent.mkdir(parents=True, exist_ok=True)
    READY.write_text("initialized\n", encoding="utf-8")


def launch():
    if not os.environ.get("WAYLAND_DISPLAY"):
        raise RuntimeError("Android requires a Wayland desktop session. Sign in to the standard InfinityOS desktop and try again.")
    if not READY.is_file():
        raise RuntimeError("Finish installing Waydroid in InfinityApps before starting Android.")
    # Upstream starts the user session itself when show-full-ui is called.
    result = subprocess.run(["waydroid", "show-full-ui"], capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "Android could not start.")


def show_error(message):
    import gi
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk
    app = Gtk.Application(application_id="org.infinityos.AndroidError")

    def activate(application):
        window = Gtk.ApplicationWindow(application=application, title="Waydroid")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        for side in ("top", "bottom", "start", "end"):
            getattr(box, "set_margin_" + side)(24)
        label = Gtk.Label(label=message, wrap=True, max_width_chars=65)
        box.append(label)
        button = Gtk.Button(label="Close")
        button.connect("clicked", lambda *_: window.close())
        box.append(button)
        window.set_child(box)
        window.present()

    app.connect("activate", activate)
    app.run([])


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--initialize"]:
            initialize()
        elif sys.argv[1:] == ["--launch"]:
            launch()
        else:
            raise RuntimeError("Unknown Android action.")
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        if sys.argv[1:] == ["--launch"]:
            show_error(str(error))
        else:
            print(str(error), file=sys.stderr)
        sys.exit(1)
