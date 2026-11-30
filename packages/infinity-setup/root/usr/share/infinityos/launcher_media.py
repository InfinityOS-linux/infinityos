"""Bazzite Portal's media catalog, with desktop launchers for InfinityApps."""

import os
from pathlib import Path
import sys

# Service identifiers are the upstream StreamingServiceLauncher --appname values.
SERVICES = {
    "amazonLuna": "Amazon Luna",
    "amazonPrimeVideo": "Amazon Prime Video",
    "appleTv": "Apple TV",
    "curiosityStream": "Curiosity Stream",
    "disneyPlus": "Disney Plus",
    "hboMax": "HBO Max",
    "hulu": "Hulu",
    "netflix": "Netflix",
    "paramountPlus": "Paramount Plus",
    "peacock": "Peacock",
    "slingTV": "Sling TV",
    "spotify": "Spotify (TV)",
    "vimeo": "Vimeo",
    "xboxGamePassStreaming": "Xbox Cloud Gaming",
    "youtubeMusic": "YouTube Music",
    "youTubeTV": "YouTube TV",
}
REPOSITORY = "aarron-lee/StreamingServiceLauncher"


def icon_path(service):
    if service not in SERVICES:
        raise ValueError("Unknown streaming service.")
    return f"/usr/share/infinityos/launcher-icons/media-{service}.svg"


def paths(service, home=None):
    if service not in SERVICES:
        raise ValueError("Unknown streaming service.")
    home = Path(home or Path.home())
    return (home / ".local/bin/StreamingServiceLauncher.AppImage",
            home / f".local/share/applications/infinityos-media-{service}.desktop")


def installed(service, home=None):
    binary, desktop = paths(service, home)
    return os.access(binary, os.X_OK) and desktop.is_file()


def install(service, home, run, download):
    import shutil
    import tempfile
    from launcher_backend import App

    binary, desktop = paths(service, home)
    run(["pkexec", "dnf", "-y", "install", "gtk3", "nss", "alsa-lib", "libXtst"])
    if not os.access(binary, os.X_OK):
        binary.parent.mkdir(parents=True, exist_ok=True)
        app = App("Multimedia", "Streaming Service Launcher", "github-appimage", REPOSITORY, "", True)
        with tempfile.TemporaryDirectory(prefix="infinity-media-") as directory:
            package = download(app, os.uname().machine, directory)
            temporary = binary.with_suffix(".tmp")
            shutil.copyfile(package, temporary)
            temporary.chmod(0o755)
            temporary.replace(binary)
    desktop.parent.mkdir(parents=True, exist_ok=True)
    desktop.write_text(
        f"[Desktop Entry]\nType=Application\nName={SERVICES[service]}\n"
        f"Exec=/usr/bin/python3 /usr/share/infinityos/launcher_media.py {service}\n"
        f"Icon={icon_path(service)}\nTerminal=false\nCategories=AudioVideo;\n",
        encoding="utf-8",
    )


def uninstall(service, home=None):
    # Other services share the same executable. Keep it and all account profiles.
    paths(service, home)[1].unlink(missing_ok=True)


def launch(service):
    binary, _desktop = paths(service)
    os.environ["APPIMAGE_EXTRACT_AND_RUN"] = "1"
    # Upstream now redirects this service ID to a software listing. Keep the
    # Portal entry useful by using its supported custom-URL option.
    if service == "youTubeTV":
        os.environ["APP_URL"] = "https://tv.youtube.com/"
    else:
        os.environ.pop("APP_URL", None)
    os.execv(str(binary), [str(binary), f"--appname={service}"])


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in SERVICES:
        raise SystemExit("Unknown streaming service.")
    launch(sys.argv[1])
