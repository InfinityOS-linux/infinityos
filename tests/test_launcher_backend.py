import importlib.util
import hashlib
import io
import json
import stat
import tarfile
import tempfile
import unittest
from xml.etree import ElementTree
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[1] / "packages/infinity-setup/root/usr/share/infinityos/launcher_backend.py"
SPEC = importlib.util.spec_from_file_location("launcher_backend", SOURCE)
backend = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(backend)
CATALOG_DIR = SOURCE.parent
I18N_SPEC = importlib.util.spec_from_file_location("launcher_i18n", CATALOG_DIR / "launcher_i18n.py")
i18n = importlib.util.module_from_spec(I18N_SPEC)
I18N_SPEC.loader.exec_module(i18n)


def epic_package():
    payload = io.BytesIO()
    with tarfile.open(fileobj=payload, mode='w:gz') as archive:
        for name, content in (
                ('usr/bin/EpicGamesLauncher', b'\x7fELF\x02' + b'0' * 13 + b'\x3e\x00'),
                ('usr/lib/epic-games-launcher/libEOSSDK-Linux-Shipping.so', b'runtime')):
            info = tarfile.TarInfo(name)
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
    data = payload.getvalue()
    header = f'{"data.tar.gz/":<16}{0:<12}{0:<6}{0:<6}{100644:<8}{len(data):<10}`\n'.encode()
    return b'!<arch>\n' + header + data


class LauncherBackendTests(unittest.TestCase):
    def test_every_catalog_description_has_a_polish_translation(self):
        missing = [app.name for app in backend.APPS if app.description not in i18n.POLISH]
        self.assertEqual(missing, [])
        winboat = next(app for app in backend.APPS if app.kind == "winboat-rpm")
        self.assertEqual(winboat.name, "Windows")
        self.assertEqual(i18n.POLISH[winboat.description],
                         "Uruchamiaj Microsoft Windows na tym komputerze za pomocą Winboat.")

    def test_spotify_is_not_offered_for_unsupported_arm(self):
        app = next(a for a in backend.APPS if a.name == 'Spotify')
        self.assertTrue(backend.available(app, 'x86_64'))
        self.assertFalse(backend.available(app, 'aarch64'))

    def test_thunderbird_uses_current_id_and_recognizes_existing_profiles(self):
        app = next(a for a in backend.APPS if a.name == 'Thunderbird')
        self.assertEqual(app.source, 'org.mozilla.thunderbird')
        for source in ('org.mozilla.thunderbird', 'org.mozilla.Thunderbird', 'org.mozilla.thunderbird_esr'):
            self.assertTrue(backend.installed(app, flatpak_ids={source}))
        self.assertFalse(backend.installed(app, flatpak_ids=set()))
        with patch.object(backend, '_run') as run:
            backend.install(app)
        self.assertEqual(run.call_args.args[0][-1], 'org.mozilla.thunderbird')

    def test_craft_suite_copy_is_localized(self):
        self.assertEqual(i18n.POLISH['Install the complete CraftSuite office suite.'],
                         'Zainstaluj cały pakiet biurowy CraftSuite.')

    def test_game_store_brands_have_bundled_icons(self):
        icons = CATALOG_DIR / "launcher-icons"
        for name in ("Epic Games Launcher", "Blizzard Battle.net"):
            app = next(app for app in backend.APPS if app.name == name)
            with self.subTest(name=name):
                icon = icons / f"{app.icon}.svg"
                self.assertTrue(icon.is_file())
                self.assertEqual(ElementTree.parse(icon).getroot().tag,
                                 "{http://www.w3.org/2000/svg}svg")

    def test_gaming_launchers_follow_steam(self):
        names = [app.name for app in backend.APPS if app.category == "Gaming"]
        self.assertEqual(names[:3], ["Steam", "Epic Games Launcher", "Blizzard Battle.net"])
        self.assertNotIn("GOG Galaxy", names)
        epic = next(app for app in backend.APPS if app.name == "Epic Games Launcher")
        self.assertEqual(epic.website, "https://launcher.epicgames.com/")
        self.assertFalse(backend.available(epic, "aarch64"))

    def test_nexus_uses_verified_appimages_and_upstream_icon(self):
        app = next(a for a in backend.APPS if a.name == 'Nexus Launcher (Gamepass)')
        self.assertEqual(app.kind, 'github-appimage')
        self.assertEqual(app.source, 'domsvoboda/nexus-launcher')
        self.assertTrue((CATALOG_DIR / 'launcher-icons/nexus-launcher.png').is_file())
        for arch, asset_arch in (('aarch64', 'arm64'), ('x86_64', 'x86_64')):
            asset = {'name': f'Xodus-Nexus-0.4.3-{asset_arch}.AppImage',
                     'browser_download_url': f'https://github.com/{app.source}/releases/download/v0.4.3/app',
                     'digest': 'sha256:' + '1' * 64}
            release = {'assets': [asset]}
            payload = ([{'assets': []}, {'prerelease': True, 'assets': [asset, asset]}, release]
                       if arch == 'aarch64' else release)
            response = io.BytesIO(json.dumps(payload).encode())
            with patch.object(backend.urllib.request, 'urlopen', return_value=response):
                self.assertEqual(backend.latest_appimage_asset(app, arch)[1], asset)

    def test_epic_native_uses_official_download_and_creates_launcher(self):
        epic = next(app for app in backend.APPS if app.name == "Epic Games Launcher")
        response = io.BytesIO(epic_package())
        response.geturl = lambda: "https://content-download-egs.distro.on.epicgames.com/EpicGamesLauncher-x86_64.deb"
        response.headers = {"Content-Length": str(len(response.getvalue()))}
        with tempfile.TemporaryDirectory() as directory, patch.object(backend.urllib.request, "urlopen", return_value=response), patch.object(backend, "_run"):
            home = Path(directory)
            self.assertFalse(backend.installed(epic, home))
            backend.install(epic, home)
            self.assertTrue(backend.installed(epic, home))
            self.assertIn("current/usr/bin/EpicGamesLauncher", (home / ".local/share/applications/epic-games-launcher.desktop").read_text())

    def test_epic_incomplete_download_does_not_install(self):
        epic = next(app for app in backend.APPS if app.name == "Epic Games Launcher")
        response = io.BytesIO(epic_package())
        response.geturl = lambda: "https://content-download-egs.distro.on.epicgames.com/EpicGamesLauncher-x86_64.deb"
        response.headers = {"Content-Length": str(len(response.getvalue()) + 1)}
        with tempfile.TemporaryDirectory() as directory, patch.object(backend.urllib.request, "urlopen", return_value=response):
            home = Path(directory)
            with self.assertRaisesRegex(RuntimeError, "size did not match"):
                backend.install(epic, home)
            self.assertFalse(backend.installed(epic, home))

    def test_battlenet_opens_system_lutris_installer(self):
        battlenet = next(app for app in backend.APPS if app.name == "Blizzard Battle.net")
        with patch.object(backend.shutil, "which", return_value="/usr/bin/lutris"), \
             patch.object(backend.subprocess, "Popen") as popen:
            backend.open_lutris_installer(battlenet)
        self.assertEqual(popen.call_args.args[0], ["/usr/bin/lutris", "lutris:install/battlenet-standard"])

    def test_architecture_and_unavailable_sources(self):
        steam = next(app for app in backend.APPS if app.name == "Steam")
        photocraft = next(app for app in backend.APPS if app.name == "PhotoCraft")
        self.assertTrue(backend.available(steam, "aarch64"))
        self.assertTrue(backend.available(steam, "x86_64"))
        self.assertFalse(backend.available(steam, "riscv64"))
        self.assertTrue(backend.available(photocraft, "aarch64"))

    def test_arm_steam_uses_valve_manifest_and_verified_archive(self):
        steam = next(app for app in backend.APPS if app.name == "Steam")
        archive = io.BytesIO()
        with __import__("zipfile").ZipFile(archive, "w") as client:
            client.writestr("steamrtarm64/steam", b"native arm client")
            client.writestr("steamrtarm64\\libs\\libcurl.so", b"runtime library")
            link = __import__("zipfile").ZipInfo("steamrtarm64\\libs\\libcurl.so.4")
            link.create_system = 3
            link.external_attr = (stat.S_IFLNK | 0o755) << 16
            client.writestr(link, "libcurl.so")
        payload = archive.getvalue()
        filename = "bins_linuxarm64_linuxarm64.zip." + "a" * 40
        digest = hashlib.sha256(payload).hexdigest()
        manifest = (f'"bins_linuxarm64_linuxarm64"\n{{\n"file" "{filename}"\n'
                    f'"size" "{len(payload)}"\n"sha2" "{digest}"\n}}').encode()
        download = io.BytesIO(payload)
        download.geturl = lambda: f"https://client-update.steamstatic.com/{filename}"
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(backend.os, "uname", return_value=SimpleNamespace(machine="aarch64")), \
             patch.object(backend.urllib.request, "urlopen", side_effect=[io.BytesIO(manifest), download]), \
             patch.object(backend, "_run") as run:
            home = Path(directory)
            self.assertFalse(backend.installed(steam, home))
            backend.install(steam, home)
            self.assertTrue(backend.installed(steam, home))
            client = home / ".local/share/Steam/steamrtarm64/steam"
            client.chmod(0o644)
            self.assertFalse(backend.installed(steam, home))
            client.chmod(0o755)
            self.assertEqual((home / ".local/share/Steam/steamrtarm64/libs/libcurl.so").read_bytes(),
                             b"runtime library")
            self.assertTrue((home / ".local/share/Steam/steamrtarm64/libs/libcurl.so.4").is_symlink())
            self.assertTrue((home / ".local/share/Steam/steamrtarm64/steam").stat().st_mode & stat.S_IXUSR)
            self.assertIn("Steam ARM64", (home / ".local/share/applications/steam-arm64.desktop").read_text())
        run.assert_called_once_with(["pkexec", "dnf", "-y", "install", "libva", "libvpx", "ibus-libs"])

    def test_arm_steam_rejects_changed_archive_before_installing_packages(self):
        steam = next(app for app in backend.APPS if app.name == "Steam")
        payload = b"not the declared archive"
        filename = "bins_linuxarm64_linuxarm64.zip." + "a" * 40
        zero_digest = "0" * 64
        manifest = (f'"bins_linuxarm64_linuxarm64"\n{{\n"file" "{filename}"\n'
                    f'"size" "{len(payload)}"\n"sha2" "{zero_digest}"\n}}').encode()
        download = io.BytesIO(payload)
        download.geturl = lambda: f"https://client-update.steamstatic.com/{filename}"
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(backend.os, "uname", return_value=SimpleNamespace(machine="aarch64")), \
             patch.object(backend.urllib.request, "urlopen", side_effect=[io.BytesIO(manifest), download]), \
             patch.object(backend, "_run") as run:
            home = Path(directory)
            with self.assertRaisesRegex(RuntimeError, "SHA-256"):
                backend.install(steam, home)
            self.assertFalse(backend.installed(steam, home))
        run.assert_not_called()

    def test_live_image_keeps_steam_and_lutris_optional(self):
        image = Path(__file__).resolve().parents[1] / "teams/workstation.xml"
        root = ElementTree.parse(image).getroot()
        packages = root.find("./packages[@profiles='Infinity-GNOME-Live,Infinity-GNOME-Disk']")
        self.assertIsNotNone(packages)
        self.assertFalse({"steam", "lutris"} & {item.get("name") for item in packages.findall("package")})

    def test_new_catalog_entries_and_order(self):
        gaming = [app.name for app in backend.APPS if app.category == "Gaming"]
        office = [app.name for app in backend.APPS if app.category == "Office"]
        creative = [app.name for app in backend.APPS if app.category == "Creative"]
        self.assertEqual(gaming[gaming.index("OpenGamepadUI") + 1], "ProtonPlus")
        self.assertEqual(office[office.index("WordCraft") + 1], "GridCraft")
        self.assertIn("SoundCraft", creative)
        self.assertIn("FigCraft", creative)
        self.assertNotIn("ArtCraft Launcher", creative)
        for name in ("GridCraft", "SoundCraft", "FigCraft", "ProtonPlus"):
            app = next(app for app in backend.APPS if app.name == name)
            self.assertTrue(backend.available(app, "aarch64"))

    def test_all_craft_apps_have_their_section_description_and_icon(self):
        expected = {
            "PDFCraft": ("Office", "Documents", "The open-source PDF workbench."),
            "PhotoCraft": ("Creative", "Image", "The image editor you already know how to use."),
            "VectorCraft": ("Creative", "Image", "Vector illustration, with familiar tools and editable effects."),
            "CADCraft": ("Creative", "Design", "Computer-aided drafting, with a familiar workflow."),
            "Craft Anything": ("Code", "Development tools", "See how any website, app or game works, then build your own."),
            "DeckCraft": ("Office", "Documents", "Create slides, tell stories and present."),
            "DesignCraft": ("Creative", "Design", "Page layout and publishing."),
            "EffectCraft": ("Creative", "Video", "Motion graphics and visual effects."),
            "FigCraft": ("Creative", "Design", "Interface design and prototyping."),
            "FilmCraft": ("Creative", "Video", "Professional video editing, rebuilt from scratch."),
            "GridCraft": ("Office", "Documents", "Spreadsheets you already know how to use."),
            "LightCraft": ("Creative", "Image", "Your photos. Your pixels. Your machine."),
            "MaterialCraft": ("Creative", "3D", "Build materials with node graphs."),
            "SolidCraft": ("Creative", "3D", "Parametric 3D CAD, with editable sketches and solids."),
            "SoundCraft": ("Creative", "Audio", "Record, edit and mix your audio."),
            "TextureCraft": ("Creative", "3D", "Paint textures on 3D models."),
            "WordCraft": ("Office", "Documents", "The familiar word processor, native and offline."),
        }
        craft = [app for app in backend.APPS if app.name in expected]
        self.assertEqual({app.name for app in craft}, set(expected))
        for app in craft:
            with self.subTest(app=app.name):
                self.assertEqual((app.category, app.group, app.description), expected[app.name])
                self.assertEqual(app.kind, "github-rpm")
                self.assertIn(app.description, i18n.POLISH)
                icon = CATALOG_DIR / "launcher-icons" / f"{app.icon}.png"
                self.assertEqual(icon.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")

    def test_solidcraft_duplicate_release_alias_selects_one_rpm(self):
        app = next(app for app in backend.APPS if app.name == "SolidCraft")
        assets = [{"name": name, "digest": "sha256:" + "a" * 64,
                   "browser_download_url": f"https://github.com/{app.source}/releases/download/v1/{name}"}
                  for name in ("solidcraft-1-linux-aarch64.rpm", "solidcraft-linux-aarch64.rpm")]
        response = io.BytesIO(json.dumps({"assets": assets}).encode())
        with patch.object(backend.urllib.request, "urlopen", return_value=response):
            _release, asset = backend.latest_rpm_asset(app, "aarch64")
        self.assertEqual(asset["name"], "solidcraft-1-linux-aarch64.rpm")

    def test_winboat_is_x86_only_and_installs_runtime_with_rpm(self):
        app = next(app for app in backend.APPS if app.kind == "winboat-rpm")
        self.assertFalse(backend.available(app, "aarch64"))
        self.assertTrue(backend.available(app, "x86_64"))
        self.assertEqual((app.category, app.group), ("Systems", "Windows"))
        self.assertNotIn(app, [item for item in backend.APPS if item.category == "Gaming"])
        user = backend.pwd.getpwuid(backend.os.getuid())
        with patch.object(backend, "installed", return_value=False), \
             patch.object(backend, "available", return_value=True), \
             patch.object(backend, "_docker_available", return_value=False), \
             patch.object(backend.grp, "getgrnam", return_value=SimpleNamespace(gr_gid=123)), \
             patch.object(Path, "stat", return_value=SimpleNamespace(st_mode=stat.S_IFSOCK | 0o660, st_gid=123)), \
             patch.object(backend.os, "getgrouplist", side_effect=[[], [123]]), \
             patch.object(backend, "_latest_rpm", return_value=Path("/tmp/winboat-0.9.2-x86_64.rpm")) as latest, \
             patch.object(backend, "_run") as run:
            backend.install(app)
        self.assertEqual(latest.call_args.args[0], app)
        commands = [c.args[0] for c in run.call_args_list]
        self.assertIn("docker-compose-plugin", commands[0])
        self.assertIn("docker-ce", commands[0])
        self.assertEqual(commands[1:], [
            ["/usr/bin/docker", "compose", "version"],
            ["pkexec", "systemctl", "enable", "--now", "docker.service"],
            ["systemctl", "is-enabled", "docker.service"],
            ["systemctl", "is-active", "docker.service"],
            ["pkexec", "dnf", "-y", "install", "freerdp", "/tmp/winboat-0.9.2-x86_64.rpm"],
            ["pkexec", "gpasswd", "-a", user.pw_name, "docker"]])

    def test_winboat_repair_reuses_existing_install_and_checks_access(self):
        app = next(app for app in backend.APPS if app.kind == "winboat-rpm")
        socket = SimpleNamespace(st_mode=stat.S_IFSOCK | 0o660, st_gid=123)
        with patch.object(backend, "installed", return_value=True), \
             patch.object(backend, "_docker_available", return_value=True), \
             patch.object(backend.grp, "getgrnam", return_value=SimpleNamespace(gr_gid=123)) as lookup, \
             patch.object(Path, "stat", return_value=socket), \
             patch.object(backend.shutil, "which", return_value="/usr/bin/xfreerdp"), \
             patch.object(backend.os, "getgrouplist", return_value=[123]) as groups, \
             patch.object(backend, "_latest_rpm") as latest, patch.object(backend, "_run") as run:
            backend._setup_winboat(app)
            self.assertEqual([c.args[0] for c in run.call_args_list if c.args[0][0] == "pkexec"],
                             [["pkexec", "systemctl", "enable", "--now", "docker.service"]])
            run.reset_mock()
            lookup.side_effect = [KeyError("docker"), SimpleNamespace(gr_gid=123)]
            backend._setup_winboat(app)
            self.assertEqual(run.call_args_list[0].args[0], ["pkexec", "groupadd", "--system", "-f", "docker"])
            lookup.side_effect = None
            groups.return_value = []
            with self.assertRaisesRegex(RuntimeError, "membership"):
                backend._setup_winboat(app)
            socket.st_gid = 999
            run.reset_mock()
            with self.assertRaisesRegex(RuntimeError, "socket"):
                backend._setup_winboat(app)
            self.assertFalse(any("gpasswd" in c.args[0] for c in run.call_args_list))
            latest.assert_not_called()

    def test_winboat_release_asset_matches_upstream_rpm_name(self):
        app = next(app for app in backend.APPS if app.kind == "winboat-rpm")
        release = {"assets": [{"name": "winboat-0.9.2-x86_64.rpm", "size": 3,
                               "digest": "sha256:" + hashlib.sha256(b"rpm").hexdigest(),
                               "browser_download_url": "https://github.com/winboat-org/winboat/releases/download/v0.9.2/winboat-0.9.2-x86_64.rpm"}]}
        responses = (io.BytesIO(json.dumps(release).encode()), io.BytesIO(b"rpm"))
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(backend.urllib.request, "urlopen", side_effect=responses):
            package = backend._latest_rpm(app, "x86_64", directory)
            self.assertEqual(package.name, "winboat-0.9.2-x86_64.rpm")

    def test_safe_disk_cleaner_release_on_both_architectures(self):
        app = next(app for app in backend.APPS if app.name == "Safe Disk Cleaner")
        self.assertEqual((app.category, app.group), ("System", "System maintenance"))
        for arch, machine in (("x86_64", 62), ("aarch64", 183)):
            with self.subTest(arch=arch):
                payload = (b"\x7fELF\x02\x01\x01\x00AI\x02" + b"\x00" * 7 +
                           machine.to_bytes(2, "little") + b"\x00" * 4096)
                name = f"Safe_Disk_Cleaner-1.1.1-{arch}.AppImage"
                release = {"assets": [{"name": name, "size": len(payload),
                                       "digest": "sha256:" + hashlib.sha256(payload).hexdigest(),
                                       "browser_download_url": f"https://github.com/{app.source}/releases/download/v1.1.1/{name}"}]}
                responses = (io.BytesIO(json.dumps(release).encode()), io.BytesIO(payload))
                with tempfile.TemporaryDirectory() as directory, \
                     patch.object(backend.urllib.request, "urlopen", side_effect=responses):
                    package = backend._latest_appimage(app, arch, directory)
                    self.assertEqual(package.read_bytes(), payload)
                release["assets"][0]["digest"] = "sha256:" + "0" * 64
                responses = (io.BytesIO(json.dumps(release).encode()), io.BytesIO(payload))
                with tempfile.TemporaryDirectory() as directory, \
                     patch.object(backend.urllib.request, "urlopen", side_effect=responses):
                    with self.assertRaisesRegex(RuntimeError, "checksum"):
                        backend._latest_appimage(app, arch, directory)

    def test_appimage_rejects_missing_or_invalid_digest(self):
        app = next(app for app in backend.APPS if app.name == "TwinDesk")
        name = "TwinDesk-2.4.0-x86_64.AppImage"
        for digest in (None, 123, "", "sha256:invalid"):
            with self.subTest(digest=digest):
                release = {"assets": [{"name": name, "digest": digest,
                    "browser_download_url": f"https://github.com/{app.source}/releases/download/v2.4.0/{name}"}]}
                with patch.object(backend.urllib.request, "urlopen",
                                  return_value=io.BytesIO(json.dumps(release).encode())):
                    with self.assertRaisesRegex(RuntimeError, "SHA256"):
                        backend.latest_appimage_asset(app, "x86_64")

    def test_safe_disk_cleaner_install_creates_desktop_entry(self):
        app = next(app for app in backend.APPS if app.name == "Safe Disk Cleaner")
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            source = home / "source.AppImage"
            source.write_bytes(b"appimage")
            with patch.object(backend, "_latest_appimage", return_value=source):
                backend.install(app, home)
            self.assertTrue(backend.installed(app, home))
            desktop = home / ".local/share/applications/io.github.cyb3rl00m.SafeDiskCleaner.desktop"
            self.assertIn("APPIMAGE_EXTRACT_AND_RUN=1", desktop.read_text())

    def test_twindesk_is_x86_only_and_installs_from_verified_appimage(self):
        app = next(app for app in backend.APPS if app.name == "TwinDesk")
        self.assertEqual((app.category, app.group, app.kind),
                         ("System", "Device tools", "github-appimage"))
        self.assertFalse(backend.available(app, "aarch64"))
        self.assertTrue(backend.available(app, "x86_64"))
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            source = home / "TwinDesk-source.AppImage"
            source.write_bytes(b"appimage")
            with patch.object(backend, "_latest_appimage", return_value=source):
                backend.install(app, home)
            binary, desktop = backend.appimage_paths(app, home)
            self.assertEqual(binary.read_bytes(), b"appimage")
            self.assertIn("Name=TwinDesk", desktop.read_text())
            self.assertTrue(backend.installed(app, home))

    def test_twindesk_release_selects_x86_appimage(self):
        app = next(app for app in backend.APPS if app.name == "TwinDesk")
        name = "TwinDesk-2.4.0-x86_64.AppImage"
        release = {"tag_name": "v2.4.0", "assets": [{"name": name,
            "digest": "sha256:" + "a" * 64,
            "browser_download_url": f"https://github.com/{app.source}/releases/download/v2.4.0/{name}"}]}
        release["assets"].append(dict(release["assets"][0], name="TwinDesk-FullKVM-2.4.0-x86_64.AppImage"))
        with patch.object(backend.urllib.request, "urlopen",
                          return_value=io.BytesIO(json.dumps(release).encode())):
            selected, asset = backend.latest_appimage_asset(app, "x86_64")
        self.assertEqual((selected["tag_name"], asset["name"]), ("v2.4.0", name))

    def test_protected_desktop_apps_are_never_removable(self):
        chromium = next(app for app in backend.APPS if app.source == "org.chromium.Chromium")
        with patch.object(backend, "_run") as run:
            for source in ("org.chromium.Chromium", "com.github.tchx84.Flatseal", "chromium", "flatseal"):
                app = chromium._replace(source=source, kind="flatpak" if "." in source else "dnf")
                self.assertFalse(backend.removable(app, known_installed=True))
                with self.assertRaises(ValueError):
                    backend.uninstall(app)
            run.assert_not_called()

    def test_only_offer_matching_unenrolled_controller_certificate(self):
        for state, key, result, expected in [
            ("enabled", "00:AB:CD", "is not enrolled", True),
            ("enabled", "AB:CD", "is already enrolled", False),
            ("enabled", "DE:AD", "is not enrolled", False),
            ("disabled", "AB:CD", "is not enrolled", False),
        ]:
            def query(args, **kwargs):
                text = {"--sb-state": "SecureBoot " + state, "-F": key, "x509": "serial=ABCD",
                        "--test-key": backend.DKMS_CERT + " " + result}[args[1]]
                return SimpleNamespace(stdout=text, stderr="", returncode=0)
            with self.subTest(state=state, key=key, result=result), patch.object(Path, "is_file", return_value=True), \
                    patch.object(backend.subprocess, "run", side_effect=query):
                self.assertEqual(backend._needs_controller_key("xone_dongle"), expected)

    def test_controller_rejection_and_retry_reuse_built_modules(self):
        for driver, module in (("xone", "xone_dongle"), ("xpadneo", "hid_xpadneo")):
            app = next(a for a in backend.APPS if a.source == driver)
            def run(args):
                if args == ["modprobe", module]:
                    raise RuntimeError("Key was rejected by service")
            with self.subTest(driver=driver), patch.object(backend.os, "geteuid", return_value=0), \
                    patch.object(backend, "_driver_module_installed", return_value=True), \
                    patch.object(backend, "_xone_firmware_valid", return_value=True), \
                    patch.object(backend, "_needs_controller_key", return_value=True) as blocked, \
                    patch.object(backend, "_run", side_effect=run) as command, \
                    patch.object(Path, "is_file", return_value=True), patch.object(Path, "is_dir", return_value=False), \
                    patch.object(backend.shutil, "copyfile") as blacklist, patch.object(Path, "glob", return_value=[]), \
                    patch.object(backend, "_verified_driver_source") as download:
                self.assertFalse(backend.installed(app))
                with self.assertRaisesRegex(RuntimeError, "Enroll MOK"):
                    backend._install_driver_as_root(driver)
                blacklist.assert_not_called()
                blocked.return_value = False
                with self.assertRaisesRegex(RuntimeError, "Key was rejected"):
                    backend._install_driver_as_root(driver)
                command.side_effect = None
                backend._install_driver_as_root(driver)
                self.assertTrue(backend.installed(app))
                download.assert_not_called()
                self.assertFalse(any(c.args[0][0] in ("dnf", "dkms") for c in command.call_args_list))

    def test_enrollment_error_is_localized_without_progress_noise(self):
        app = next(a for a in backend.APPS if a.source == "xone")
        with patch.object(backend, "_run", side_effect=RuntimeError("building\n" + backend.CONTROLLER_MOK)):
            with self.assertRaises(RuntimeError) as error:
                backend.install(app)
        self.assertEqual(str(error.exception), backend.CONTROLLER_MOK)
        for lang in (*i18n.LANGUAGES, "pt_BR"):
            text = i18n.messages(i18n.CATALOGS, i18n.POLISH, [lang])[backend.CONTROLLER_MOK]
            self.assertIn("sudo mokutil --import /var/lib/dkms/mok.pub", text)
            self.assertIn("Enroll MOK", text)

    def test_controller_install_uses_packaged_root_helper(self):
        app = next(app for app in backend.APPS if app.source == "xone")
        with patch.object(backend, "_run") as run:
            backend.install(app)
        self.assertEqual(run.call_args.args[0][-2:], ["--install-driver", "xone"])
        self.assertEqual(run.call_args.args[0][:2], ["pkexec", "/usr/bin/python3"])

    def test_controller_is_available_before_dkms_is_installed(self):
        app = next(app for app in backend.APPS if app.source == "xpadneo")
        with patch.object(backend.shutil, "which", return_value=None):
            self.assertFalse(backend.installed(app))

    def test_controller_source_checksum_and_safe_extraction(self):
        archive_buffer = io.BytesIO()
        with tarfile.open(fileobj=archive_buffer, mode="w:gz") as archive:
            data = b"driver source"
            info = tarfile.TarInfo("xone-pinned/install.sh")
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
        archive_bytes = archive_buffer.getvalue()
        pinned = ("dlundqvist/xone", "pinned", hashlib.sha256(archive_bytes).hexdigest(), "xone", "0.5.8")
        with tempfile.TemporaryDirectory() as directory, \
             patch.dict(backend.DRIVERS, {"xone": pinned}), \
             patch.object(backend.urllib.request, "urlopen", return_value=io.BytesIO(archive_bytes)):
            source = backend._verified_driver_source("xone", directory)
            self.assertEqual((source / "install.sh").read_bytes(), b"driver source")
        bad_pin = (*pinned[:2], "0" * 64, *pinned[3:])
        with tempfile.TemporaryDirectory() as directory, \
             patch.dict(backend.DRIVERS, {"xone": bad_pin}), \
             patch.object(backend.urllib.request, "urlopen", return_value=io.BytesIO(archive_bytes)):
            with self.assertRaisesRegex(RuntimeError, "checksum"):
                backend._verified_driver_source("xone", directory)

    def test_xone_claims_only_supported_adapters_that_need_a_driver(self):
        with tempfile.TemporaryDirectory() as directory:
            usb = Path(directory).resolve()
            devices = usb / "devices"
            drivers = usb / "drivers"
            for name in ("mt76x2u", "xone-dongle", "usbip-host"):
                (drivers / name).mkdir(parents=True)
            devices.mkdir()

            def adapter(port, usb_id, owner):
                interface = devices / port
                interface.mkdir()
                (interface / "modalias").write_text(f"usb:{usb_id}d0100dc00")
                if owner:
                    (interface / "driver").symlink_to(drivers / owner)
                return interface

            claimed = adapter("1-1:1.0", "v045Ep02FE", "mt76x2u")
            wifi = adapter("1-2:1.0", "v0846p9053", "mt76x2u")
            active = adapter("1-3:1.0", "v045Ep02E6", "xone-dongle")
            exported = adapter("1-4:1.0", "v045Ep02F9", "usbip-host")
            unclaimed = adapter("1-5:1.0", "v045Ep091E", None)
            writes = []

            def write(path, interface_name):
                interface = devices / interface_name
                link = interface / "driver"
                writes.append((path.parent.name, path.name, interface_name))
                if path.name == "unbind":
                    self.assertEqual(link.resolve(), path.parent)
                    link.unlink()
                else:
                    link.symlink_to(path.parent)

            with patch.object(backend, "_run") as run, patch.object(Path, "write_text", write):
                backend._activate_xone(usb)
                backend._activate_xone(usb)
            self.assertEqual([call.args[0] for call in run.call_args_list[:2]],
                             [["modprobe", "xone_gip_gamepad"], ["modprobe", "xone_dongle"]])
            self.assertCountEqual(writes, [
                ("mt76x2u", "unbind", claimed.name), ("xone-dongle", "bind", claimed.name),
                ("xone-dongle", "bind", unclaimed.name)])
            for unchanged, owner in ((wifi, "mt76x2u"), (active, "xone-dongle"),
                                     (exported, "usbip-host")):
                self.assertEqual((unchanged / "driver").resolve(), drivers / owner)

    def test_xone_bind_failure_restores_previous_driver(self):
        with tempfile.TemporaryDirectory() as directory:
            usb = Path(directory).resolve()
            interface = usb / "devices/2-1:1.0"
            previous = usb / "drivers/mt76x2u"
            previous.mkdir(parents=True)
            interface.mkdir(parents=True)
            (interface / "modalias").write_text("usb:v045Ep02FEd0100")
            link = interface / "driver"
            link.symlink_to(previous)

            def fail_bind(path, _name):
                if path.name == "unbind":
                    link.unlink()
                elif path.parent == previous:
                    link.symlink_to(previous)
                else:
                    raise PermissionError("bind failed")

            with patch.object(backend, "_run"), patch.object(Path, "write_text", fail_bind):
                with self.assertRaisesRegex(PermissionError, "bind failed"):
                    backend._activate_xone(usb)
            self.assertEqual(link.resolve(), previous)

    def test_xone_old_version_requires_upgrade(self):
        app = next(app for app in backend.APPS if app.source == "xone")
        status = "xone/v0.3, 6.0.0, x86_64: installed\n"
        with patch.object(backend.shutil, "which", return_value="/usr/bin/dkms"), \
             patch.object(backend.os, "uname", return_value=SimpleNamespace(release="6.0.0")), \
             patch.object(backend.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout=status)):
            self.assertFalse(backend.installed(app))
            self.assertEqual(backend._old_xone_versions(), ["v0.3"])
        status = "xone/0.5.8, 6.0.0, x86_64: installed\n"
        with patch.object(backend.shutil, "which", return_value="/usr/bin/dkms"), \
             patch.object(backend.os, "uname", return_value=SimpleNamespace(release="6.0.0")), \
             patch.object(backend.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout=status)):
            self.assertTrue(backend._driver_module_installed("xone", "0.5.8"))

    def test_xone_requires_all_new_dongle_firmware_files(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(backend.XONE_FIRMWARES, clear=True):
            backend.XONE_FIRMWARES.update({
                "02e6": ("https://example.com/02e6.cab", "firmware.bin", hashlib.sha256(b"first").hexdigest()),
                "02fe": ("https://example.com/02fe.cab", "firmware.bin", hashlib.sha256(b"second").hexdigest()),
            })
            firmware_dir = Path(directory) / "firmware"
            self.assertFalse(backend._xone_firmware_valid(firmware_dir))
            responses = (io.BytesIO(b"cab1"), io.BytesIO(b"cab2"))
            outputs = (SimpleNamespace(returncode=0, stdout=b"first"),
                       SimpleNamespace(returncode=0, stdout=b"second"))
            with patch.object(backend.urllib.request, "urlopen", side_effect=responses), \
                 patch.object(backend.subprocess, "run", side_effect=outputs):
                backend._install_xone_firmware(directory, firmware_dir)
            self.assertTrue(backend._xone_firmware_valid(firmware_dir))

    def test_steam_rpm_installs_freeworld_multilib_before_removing_flatpak(self):
        steam = next(app for app in backend.APPS if app.name == "Steam")
        self.assertEqual((steam.kind, steam.package), ("dnf", "steam"))
        with patch.object(backend.os, "uname", return_value=SimpleNamespace(machine="x86_64")), \
             patch.object(backend.subprocess, "run", return_value=SimpleNamespace(returncode=1)), \
             patch.object(backend, "_flatpak_scopes", return_value=["--user", "--system"]), \
             patch.object(backend, "_run") as run:
            backend.install(steam)
        commands = [call.args[0] for call in run.call_args_list]
        self.assertEqual(commands[0][:6], ["pkexec", "dnf", "--refresh", "-y", "install", "steam"])
        for package in ("mesa-dri-drivers", "mesa-va-drivers-freeworld", "mesa-vulkan-drivers-freeworld"):
            for arch in ("i686", "x86_64"):
                self.assertIn(f"{package}.{arch}", commands[0])
        self.assertEqual(commands[1], ["flatpak", "uninstall", "--user", "--noninteractive", "--assumeyes", steam.source])
        self.assertEqual(commands[2], ["pkexec", "flatpak", "uninstall", "--system", "--noninteractive", "--assumeyes", steam.source])

    def test_steam_rpm_failure_does_not_remove_flatpak(self):
        steam = next(app for app in backend.APPS if app.name == "Steam")
        with patch.object(backend.subprocess, "run", return_value=SimpleNamespace(returncode=1)), \
             patch.object(backend, "_flatpak_scopes") as scopes, \
             patch.object(backend, "_run", side_effect=RuntimeError("download failed")):
            with self.assertRaisesRegex(RuntimeError, "download failed"):
                backend._install_steam_rpm(steam)
        scopes.assert_not_called()

    def test_steam_rpm_uses_installed_nvidia_branch(self):
        steam = next(app for app in backend.APPS if app.name == "Steam")
        for driver in ("xorg-x11-drv-nvidia-libs", "xorg-x11-drv-nvidia-470xx-libs"):
            with self.subTest(driver=driver), \
                 patch.object(backend.subprocess, "run", side_effect=lambda args, **kw:
                              SimpleNamespace(returncode=0 if args[-1] == driver + ".x86_64" else 1)), \
                 patch.object(backend, "_flatpak_scopes", return_value=[]), \
                 patch.object(backend, "_run") as run:
                backend._install_steam_rpm(steam)
            self.assertEqual([p for p in run.call_args.args[0] if p.startswith("xorg-")],
                             [driver + ".x86_64", driver + ".i686"])

    def test_flatpak_alone_does_not_count_as_native_steam(self):
        steam = next(app for app in backend.APPS if app.name == "Steam")
        with patch.object(backend.os, "uname", return_value=SimpleNamespace(machine="x86_64")), \
             patch.object(backend.subprocess, "run", return_value=SimpleNamespace(returncode=1)) as run:
            self.assertFalse(backend.installed(steam, flatpak_ids={steam.source}))
        self.assertEqual(run.call_args.args[0], ["rpm", "-q", "steam"])

    def test_bundled_mpv_is_recognized_as_system_package(self):
        mpv = next(app for app in backend.APPS if app.name == "mpv")
        self.assertEqual((mpv.kind, mpv.source), ("dnf", "mpv"))
        with patch.object(backend.subprocess, "run", return_value=SimpleNamespace(returncode=0)) as run:
            self.assertTrue(backend.installed(mpv, flatpak_ids=set()))
        self.assertEqual(run.call_args.args[0], ["rpm", "-q", "mpv"])
        with patch.object(backend, "_run") as install_command:
            backend.install(mpv)
        install_command.assert_called_once_with(["pkexec", "dnf", "-y", "install", "mpv"])

    def test_steam_rpm_removal_does_not_remove_dependencies(self):
        steam = next(app for app in backend.APPS if app.name == "Steam")
        with patch.object(backend.os, "uname", return_value=SimpleNamespace(machine="x86_64")), \
             patch.object(backend.subprocess, "run", return_value=SimpleNamespace(returncode=0)), \
             patch.object(backend, "_run") as run:
            self.assertTrue(backend.removable(steam))
            backend.uninstall(steam)
        run.assert_called_once_with(["pkexec", "rpm", "-e", "--", "steam"])

    def test_arm_steam_removal_preserves_games(self):
        steam = next(app for app in backend.APPS if app.name == "Steam")
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(backend.os, "uname", return_value=SimpleNamespace(machine="aarch64")):
            home = Path(directory)
            client = home / ".local/share/Steam/steamrtarm64/steam"
            client.parent.mkdir(parents=True)
            client.write_bytes(b"client")
            client.chmod(0o755)
            desktop = home / ".local/share/applications/steam-arm64.desktop"
            desktop.parent.mkdir(parents=True)
            desktop.write_text("Steam")
            game = home / ".local/share/Steam/steamapps/game.dat"
            game.parent.mkdir(parents=True)
            game.write_bytes(b"game")
            self.assertTrue(backend.removable(steam, home))
            backend.uninstall(steam, home)
            self.assertFalse(backend.installed(steam, home))
            self.assertTrue(game.is_file())

    def test_catalog_reads_flatpak_installations_once_per_scope(self):
        vlc = next(app for app in backend.APPS if app.name == "VLC")
        responses = (
            SimpleNamespace(returncode=0, stdout="org.videolan.VLC\n"),
            SimpleNamespace(returncode=0, stdout="org.gimp.GIMP\n"),
        )
        with patch.object(backend.subprocess, "run", side_effect=responses) as run:
            installed_ids = backend.installed_flatpaks()
            self.assertTrue(backend.installed(vlc, flatpak_ids=installed_ids))
            self.assertFalse(backend.installed(vlc._replace(source="org.videolan.Other"),
                                               flatpak_ids=installed_ids))
        self.assertEqual(run.call_count, 2)

    def test_flatpak_catalog_falls_back_to_individual_checks_on_list_error(self):
        vlc = next(app for app in backend.APPS if app.name == "VLC")
        with patch.object(backend.subprocess, "run", side_effect=[
                SimpleNamespace(returncode=1, stdout=""),
                SimpleNamespace(returncode=0)]) as run:
            self.assertIsNone(backend.installed_flatpaks())
            self.assertTrue(backend.installed(vlc))
        self.assertEqual(run.call_count, 2)

    def test_cli_shortcut_is_created_after_successful_install(self):
        claude = next(app for app in backend.APPS if "Claude Code CLI" in app.name)
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(backend.shutil, "which", side_effect=lambda name: "/usr/bin/npm" if name == "npm" else None), patch.object(backend, "_run") as run:
                backend.install(claude, directory)
            self.assertEqual(run.call_args.args[0][-1], claude.source)
            shortcut = Path(directory) / ".local/share/applications/infinityos-claude.desktop"
            self.assertIn(claude.website, shortcut.read_text())

    def test_codex_installs_official_chatgpt_for_each_architecture(self):
        codex = next(app for app in backend.APPS if app.source == '@openai/codex')
        for arch in ('x86_64', 'aarch64'):
            with self.subTest(arch=arch), tempfile.TemporaryDirectory() as directory:
                shortcut = Path(directory) / backend.LEGACY_CODEX_SHORTCUT
                if arch == 'x86_64':
                    shortcut.parent.mkdir(parents=True)
                    shortcut.write_text('Exec=firefox --new-window https://chatgpt.com/codex\n')
                with patch.object(backend.os, 'uname', return_value=SimpleNamespace(machine=arch)), \
                     patch.object(backend.shutil, 'which', return_value='/usr/bin/npm'), \
                     patch.object(backend, '_run') as run, patch.object(backend.subprocess, 'run') as refresh:
                    backend.install(codex, directory)
                self.assertEqual(run.call_args_list[0].args[0], ['pkexec', 'dnf', '-y', 'install',
                    f'https://persistent.oaistatic.com/codex-app-prod/linux/rpm/latest/chatgpt.{arch}.rpm'])
                self.assertIn('@openai/codex', run.call_args_list[1].args[0])
                self.assertFalse(shortcut.exists())
                refresh.assert_called_once()
                self.assertIn('refresh-cli-tabs', refresh.call_args.args[0])

    def test_chatgpt_rejects_unsupported_architecture_before_installing(self):
        codex = next(app for app in backend.APPS if app.source == '@openai/codex')
        with patch.object(backend.os, 'uname', return_value=SimpleNamespace(machine='riscv64')), \
             patch.object(backend, '_run') as run:
            with self.assertRaisesRegex(RuntimeError, 'x64 or ARM64'):
                backend.install(codex)
            run.assert_not_called()

    def test_chatgpt_failure_stops_before_codex_install(self):
        codex = next(app for app in backend.APPS if app.source == '@openai/codex')
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(backend.os, 'uname', return_value=SimpleNamespace(machine='x86_64')), \
             patch.object(backend, '_run', side_effect=RuntimeError('download failed')) as run:
            with self.assertRaisesRegex(RuntimeError, 'download failed'):
                backend.install(codex, directory)
            self.assertEqual(run.call_count, 1)
            self.assertFalse((Path(directory) / '.local/share/applications/infinityos-codex.desktop').exists())

    def test_cli_failure_does_not_create_shortcut(self):
        claude = next(app for app in backend.APPS if "Claude Code CLI" in app.name)
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(backend.shutil, "which", return_value="/usr/bin/npm"), patch.object(backend, "_run", side_effect=RuntimeError("offline")):
                with self.assertRaisesRegex(RuntimeError, "offline"):
                    backend.install(claude, directory)
            self.assertFalse((Path(directory) / ".local/share/applications/infinityos-claude.desktop").exists())

    def test_user_cli_can_be_removed_without_touching_system_install(self):
        claude = next(app for app in backend.APPS if "Claude Code CLI" in app.name)
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            binary = home / ".local/bin/claude"
            binary.parent.mkdir(parents=True)
            binary.touch()
            shortcut = home / ".local/share/applications/infinityos-claude.desktop"
            shortcut.parent.mkdir(parents=True)
            shortcut.touch()
            self.assertTrue(backend.removable(claude, home))
            with patch.object(backend, "_run") as run, \
                 patch.object(backend.shutil, "which", return_value=None):
                backend.uninstall(claude, home)
            self.assertEqual(run.call_args.args[0], ["npm", "uninstall", "--global",
                                                     "--prefix", str(home / ".local"), claude.source])
            self.assertFalse(shortcut.exists())
            binary.unlink()
            with self.assertRaises(ValueError):
                backend.uninstall(claude, home)

    def test_local_model_can_be_deselected_without_deleting_weights(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            config = home / ".config/infinityos/local-ai-model"
            config.parent.mkdir(parents=True)
            config.write_text("infinity-qwen-9b\n")
            with patch.object(backend.shutil, "which", return_value=None):
                backend.deactivate_local_model(home)
            self.assertIsNone(backend.active_local_model(home))

    def test_latest_storytold_rpm_uses_target_arch_and_checks_size(self):
        app = next(app for app in backend.APPS if app.name == "PhotoCraft")
        release = {"assets": [{"name": "photocraft-1-linux-aarch64.rpm", "size": 3,
                               "digest": "sha256:" + hashlib.sha256(b"rpm").hexdigest(),
                               "browser_download_url": "https://github.com/storytold/photocraft/releases/download/v1/photocraft-1-linux-aarch64.rpm"},
                              {"name": "photocraft-1-linux-x86_64.rpm", "size": 4,
                               "digest": "sha256:" + hashlib.sha256(b"rpmx").hexdigest(),
                               "browser_download_url": "https://github.com/storytold/photocraft/releases/download/v1/photocraft-1-linux-x86_64.rpm"}]}
        responses = (io.BytesIO(json.dumps(release).encode()), io.BytesIO(b"rpm"))
        with tempfile.TemporaryDirectory() as directory, patch.object(backend.urllib.request, "urlopen", side_effect=responses):
            package = backend._latest_rpm(app, "aarch64", directory)
            self.assertEqual(package.name, "photocraft-1-linux-aarch64.rpm")
            self.assertEqual(package.read_bytes(), b"rpm")

    def test_latest_storytold_rpm_rejects_wrong_github_digest(self):
        app = next(app for app in backend.APPS if app.name == "PhotoCraft")
        release = {"assets": [{"name": "photocraft-1-linux-aarch64.rpm", "size": 3,
                               "digest": "sha256:" + "0" * 64,
                               "browser_download_url": "https://github.com/storytold/photocraft/releases/download/v1/photocraft-1-linux-aarch64.rpm"}]}
        responses = (io.BytesIO(json.dumps(release).encode()), io.BytesIO(b"rpm"))
        with tempfile.TemporaryDirectory() as directory, patch.object(
                backend.urllib.request, "urlopen", side_effect=responses):
            with self.assertRaisesRegex(RuntimeError, "checksum verification failed"):
                backend._latest_rpm(app, "aarch64", directory)

    def test_latest_storytold_rpm_rejects_path_in_asset_name(self):
        app = next(app for app in backend.APPS if app.name == "PhotoCraft")
        release = {"assets": [{"name": "../photocraft-1-linux-aarch64.rpm"}]}
        with patch.object(backend.urllib.request, "urlopen",
                          return_value=io.BytesIO(json.dumps(release).encode())):
            with self.assertRaisesRegex(RuntimeError, "Unexpected release filename"):
                backend.latest_rpm_asset(app, "aarch64")

    def test_latest_storytold_rpm_requires_digest(self):
        app = next(app for app in backend.APPS if app.name == "PhotoCraft")
        release = {"assets": [{"name": "photocraft-1-linux-aarch64.rpm"}]}
        with patch.object(backend.urllib.request, "urlopen",
                          return_value=io.BytesIO(json.dumps(release).encode())):
            with self.assertRaisesRegex(RuntimeError, "SHA-256 checksum"):
                backend.latest_rpm_asset(app, "aarch64")

    def test_openlogi_arm_release_asset(self):
        app = next(app for app in backend.APPS if app.name == "OpenLogi")
        release = {"assets": [{"name": "openlogi-v1-linux-arm64.rpm", "size": 3,
                               "digest": "sha256:" + hashlib.sha256(b"rpm").hexdigest(),
                               "browser_download_url": "https://github.com/AprilNEA/OpenLogi/releases/download/v1/openlogi-v1-linux-arm64.rpm"}]}
        responses = (io.BytesIO(json.dumps(release).encode()), io.BytesIO(b"rpm"))
        with tempfile.TemporaryDirectory() as directory, patch.object(backend.urllib.request, "urlopen", side_effect=responses):
            package = backend._latest_rpm(app, "aarch64", directory)
            self.assertEqual(package.name, "openlogi-v1-linux-arm64.rpm")

    def test_github_rpm_accepts_canonical_owner_case(self):
        app = next(app for app in backend.APPS if app.name == "OpenGamepadUI")
        release = {"assets": [{"name": "opengamepadui-1.aarch64.rpm", "size": 3,
                               "digest": "sha256:" + hashlib.sha256(b"rpm").hexdigest(),
                               "browser_download_url": "https://github.com/ShadowBlip/OpenGamepadUI/releases/download/v1/opengamepadui-1.aarch64.rpm"}]}
        responses = (io.BytesIO(json.dumps(release).encode()), io.BytesIO(b"rpm"))
        with tempfile.TemporaryDirectory() as directory, patch.object(
                backend.urllib.request, "urlopen", side_effect=responses):
            self.assertEqual(backend._latest_rpm(app, "aarch64", directory).read_bytes(), b"rpm")

    def test_eurooffice_release_and_installed_package_name(self):
        app = next(app for app in backend.APPS if app.name == "EuroOffice")
        release = {"assets": [{"name": "euro-office-euro-office-9.3.5-2.aarch64.rpm", "size": 3,
                               "digest": "sha256:" + hashlib.sha256(b"rpm").hexdigest(),
                               "browser_download_url": "https://github.com/Euro-Office/DesktopEditors/releases/download/v9.3.5-2/euro-office-euro-office-9.3.5-2.aarch64.rpm"}]}
        responses = (io.BytesIO(json.dumps(release).encode()), io.BytesIO(b"rpm"))
        with tempfile.TemporaryDirectory() as directory, patch.object(backend.urllib.request, "urlopen", side_effect=responses):
            package = backend._latest_rpm(app, "aarch64", directory)
        self.assertEqual(package.name, "euro-office-euro-office-9.3.5-2.aarch64.rpm")
        with patch.object(backend.subprocess, "run", return_value=SimpleNamespace(returncode=0)) as run:
            self.assertTrue(backend.installed(app))
        self.assertEqual(run.call_args.args[0], ["rpm", "-q", "euro-office-euro-office"])

    def test_openrazer_uses_its_repo_and_driver_packages(self):
        app = next(app for app in backend.APPS if app.name == "OpenRazer")
        with patch.object(backend, "_run") as run:
            backend.install(app)
        self.assertEqual([call.args[0] for call in run.call_args_list], [
            ["pkexec", "dnf", "config-manager", "addrepo", "--from-repofile=https://openrazer.github.io/hardware:razer.repo"],
            ["pkexec", "dnf", "-y", "install", "kernel-devel", "openrazer-meta"],
            ["pkexec", "groupadd", "-f", "plugdev"],
            ["pkexec", "gpasswd", "-a", backend.pwd.getpwuid(backend.os.getuid()).pw_name, "plugdev"],
        ])

    def test_temporary_dns_failure_is_actionable(self):
        result = type("Result", (), {"returncode": 1, "stdout": "npm ERR! EAI_AGAIN registry.npmjs.org"})()
        with patch.object(backend.subprocess, "run", return_value=result):
            with self.assertRaisesRegex(RuntimeError, "press APPLY to retry"):
                backend._run(["npm", "install"])

    def test_terminal_control_codes_are_removed_from_install_error(self):
        result = SimpleNamespace(returncode=1, stdout="Download failed\x1b[?25h\x07")
        with patch.object(backend.subprocess, "run", return_value=result):
            with self.assertRaisesRegex(RuntimeError, "^Download failed$"):
                backend._run(["flatpak", "install"])

    def test_local_model_install_configures_runtime_and_activates_after_check(self):
        app = next(app for app in backend.APPS if app.source == "infinity-qwen-9b")
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            binary = home / ".local/bin/opencode"
            binary.parent.mkdir(parents=True)
            binary.touch()

            def which(command):
                return "/usr/local/bin/ollama" if command == "ollama" else None

            with patch.object(backend.shutil, "which", side_effect=which), \
                 patch.object(backend.shutil, "disk_usage", return_value=SimpleNamespace(free=50_000_000_000)), \
                 patch.object(backend.subprocess, "run", return_value=SimpleNamespace(returncode=1)), \
                 patch.object(backend.urllib.request, "urlopen", return_value=io.BytesIO(b"#!/bin/sh\n")), \
                 patch.object(backend, "_run") as run:
                backend.install(app, home)
            commands = [call.args[0] for call in run.call_args_list]
            self.assertTrue(any(command[:2] == ["pkexec", "sh"] for command in commands))
            self.assertIn(["pkexec", "systemctl", "enable", "--now", "ollama.service"], commands)
            self.assertIn(["/usr/local/bin/ollama", "pull", backend.LOCAL_MODELS[app.source].remote], commands)
            self.assertTrue(any(command[:3] == ["/usr/local/bin/ollama", "create", app.source]
                                for command in commands))
            self.assertIn(["/usr/bin/infinity-local-ai", "--check"], commands)
            self.assertEqual(backend.active_local_model(home), app.source)

    def test_local_model_insufficient_disk_does_not_install_tools(self):
        app = next(app for app in backend.APPS if app.source == "infinity-qwen-9b")
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(backend.shutil, "which", return_value=None), \
             patch.object(backend.shutil, "disk_usage", return_value=SimpleNamespace(free=1_000_000_000)), \
             patch.object(backend, "_run") as run:
            with self.assertRaisesRegex(RuntimeError, "10 GB"):
                backend.install(app, directory)
            run.assert_not_called()

    def test_local_model_failed_ready_check_restores_previous_choice(self):
        app = next(app for app in backend.APPS if app.source == "infinity-qwen-9b")
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            config = home / ".config/infinityos/local-ai-model"
            config.parent.mkdir(parents=True)
            config.write_text("infinity-gemma-12b\n")
            binary = home / ".local/bin/opencode"
            binary.parent.mkdir(parents=True)
            binary.touch()

            def run(command):
                if command == ["/usr/bin/infinity-local-ai", "--check"]:
                    raise RuntimeError("agent unavailable")

            with patch.object(backend.shutil, "which", side_effect=lambda name: "/usr/local/bin/ollama" if name == "ollama" else None), \
                 patch.object(backend.subprocess, "run", return_value=SimpleNamespace(returncode=0)), \
                 patch.object(backend, "_run", side_effect=run):
                with self.assertRaisesRegex(RuntimeError, "agent unavailable"):
                    backend.install(app, home)
            self.assertEqual(config.read_text(), "infinity-gemma-12b\n")

    def test_model_inventory_recognizes_aliases_and_raw_weights_once(self):
        names = ('custom:q4', 'infinity-qwen-9b:latest', backend.LOCAL_MODELS['infinity-gemma-12b'].remote)
        states = {a.source: backend.installed(a, model_names=names) for a in backend.APPS if a.kind == "local-model"}
        self.assertEqual(states, {'infinity-qwen-9b': True, 'infinity-gemma-12b': True, 'infinity-qwen-35b': False})

    def test_download_progress_and_incomplete_body(self):
        received = []
        for length in ('10', '11', ''):
            source = io.BytesIO(b'0123456789')
            source.headers = {'Content-Length': length}
            output = io.BytesIO()
            with backend.progress_reporting(None, lambda done, total: received.append((done, total))):
                if length == '11':
                    with self.assertRaisesRegex(RuntimeError, 'Incomplete'):
                        backend._copy_download(source, output)
                else:
                    backend._copy_download(source, output)
                    self.assertEqual(output.getvalue(), b'0123456789')
        self.assertEqual(received, [(10, 10), (10, 11)])
        self.assertIsNone(backend._download_reporter.get())

    def test_streamed_ollama_file_progress_verification_and_errors(self):
        progress, messages = [], []
        events = b'{"status":"pulling weights","completed":12,"total":30}\n{"status":"verifying"}\n'
        with patch.dict(backend.os.environ, OLLAMA_HOST=''), \
                patch.object(backend.urllib.request, 'build_opener') as opener, \
                backend.progress_reporting(messages.append, lambda done, total: progress.append((done, total))):
            request = opener.return_value.open
            request.return_value = io.BytesIO(events + b'{"status":"success"}\n')
            backend._pull_model('ollama', 'example')
            self.assertEqual(progress, [(12, 30)])
            self.assertEqual(messages, ['verifying'])
            self.assertEqual(request.call_args.args[0].full_url, 'http://127.0.0.1:11434/api/pull')
            for data, error in [(events, 'ended before completion'), (b'{"error":"no space"}', 'no space')]:
                request.return_value = io.BytesIO(data)
                with self.assertRaisesRegex(RuntimeError, error):
                    backend._pull_model('ollama', 'example')

    def test_existing_weights_only_need_an_alias(self):
        model = next(a for a in backend.APPS if a.source == 'infinity-qwen-9b')
        with tempfile.TemporaryDirectory() as home, \
             patch.object(backend, 'ollama_binary', return_value='ollama'), \
             patch.object(backend.shutil, 'which', side_effect=lambda name: name if name == 'opencode' else None), \
             patch.object(backend.subprocess, 'run', side_effect=[SimpleNamespace(returncode=1), SimpleNamespace(returncode=0)]), \
             patch.object(backend, '_run') as run:
            backend.install(model, home)
            commands = [call.args[0] for call in run.call_args_list]
            self.assertTrue(any(c[:2] == ['ollama', 'create'] for c in commands))
            self.assertFalse(any(c[:2] == ['ollama', 'pull'] for c in commands))
            self.assertEqual(backend.active_local_model(home), model.source)

    def test_antigravity_installs_both_clients_and_refreshes_terminal(self):
        app = next(app for app in backend.APPS if app.kind == "antigravity")
        self.assertFalse(backend.available(app, "ppc64le"))
        for arch, archive_arch in (("x86_64", "linux-x64"), ("aarch64", "linux-arm")):
            with self.subTest(arch=arch), tempfile.TemporaryDirectory(prefix="antigravity home ") as directory:
                home = Path(directory)
                binary, desktop = backend.antigravity_paths(home)
                cli = home / ".local/bin/agy"
                self.assertTrue(backend.available(app, arch))

                def run(command):
                    if command[0] == "bash":
                        cli.parent.mkdir(parents=True)
                        cli.write_text("#!/bin/sh\n")
                        cli.chmod(0o755)
                        return
                    target = Path(command[command.index("--output") + 1])
                    if command[-1] == backend.ANTIGRAVITY_CLI_INSTALLER:
                        target.write_text("#!/bin/sh\n")
                    else:
                        self.assertTrue(command[-1].endswith(f"/{archive_arch}/Antigravity.tar.gz"))
                        with tarfile.open(target, "w:gz") as archive:
                            member = tarfile.TarInfo("Antigravity-linux/Antigravity")
                            member.mode = 0o755
                            member.size = 1
                            archive.addfile(member, io.BytesIO(b"X"))

                with patch.object(backend.os, "uname", return_value=SimpleNamespace(machine=arch)), \
                     patch.object(backend, "_run", side_effect=run) as commands, \
                     patch.object(backend, "_refresh_cli_tabs") as refresh:
                    self.assertFalse(backend.installed(app, home))
                    backend.install(app, home)
                    self.assertTrue(backend.installed(app, home))
                    self.assertIn(f'Exec="{binary}"', desktop.read_text())
                    self.assertIn('Icon=/usr/share/infinityos/launcher-icons/google-g.svg', desktop.read_text())
                    self.assertEqual([call.args[0][0] for call in commands.call_args_list], ["curl", "curl", "bash"])
                    refresh.assert_called_once_with()
                    commands.reset_mock()
                    backend.install(app, home)
                    commands.assert_not_called()
                    binary.chmod(0o644)
                    self.assertFalse(backend.installed(app, home))
                    backend.install(app, home)
                    self.assertTrue(backend.installed(app, home))
                    commands.assert_called_once()

    def test_craft_member_removal_never_requests_other_packages(self):
        for app in (a for a in backend.APPS if a.source in backend.CRAFT_SUITE):
            with patch.object(backend, "installed", return_value=True), patch.object(backend, "_run") as run:
                self.assertTrue(backend.removable(app))
                backend.uninstall(app)
                run.assert_called_once_with(["pkexec", "rpm", "-e", "--", app.source.rsplit("/", 1)[-1]])

    def test_craft_dependency_failure_is_not_forced_or_cascaded(self):
        app = next(a for a in backend.APPS if a.name == "PDFCraft")
        with patch.object(backend, "installed", return_value=True), \
             patch.object(backend, "_run", side_effect=RuntimeError("dependency required")) as run:
            with self.assertRaises(RuntimeError):
                backend.uninstall(app)
            self.assertEqual(run.call_count, 1)


if __name__ == "__main__":
    unittest.main()

class DiscordRpmTests(unittest.TestCase):
    def setUp(self):
        self.app = next(app for app in backend.APPS if app.name == 'Discord')

    def test_install_migrates_launchers_after_rpm_and_keeps_profile(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            profile = home / '.var/app/com.discordapp.Discord/config/discord/settings.json'
            profile.parent.mkdir(parents=True)
            profile.write_text('{"keep": true}')
            with patch.object(backend.os, 'uname', return_value=SimpleNamespace(machine='x86_64')), \
                 patch.object(backend, '_flatpak_scopes', return_value=['--user', '--system']), \
                 patch.object(backend, '_run') as run:
                backend.install(self.app, home)
            commands = [call.args[0] for call in run.call_args_list]
            self.assertEqual(commands[0], ['pkexec', 'dnf', '-y', 'install',
                'https://discord.com/api/download?platform=linux&format=rpm'])
            self.assertEqual(commands[1], ['flatpak', 'uninstall', '--user', '--noninteractive', '--assumeyes', self.app.source])
            self.assertEqual(commands[2], ['pkexec', 'flatpak', 'uninstall', '--system', '--noninteractive', '--assumeyes', self.app.source])
            self.assertEqual(profile.read_text(), '{"keep": true}')
            self.assertIn('--ozone-platform=wayland', (home / '.local/share/applications/discord.desktop').read_text())

    def test_download_failure_leaves_flatpak_untouched(self):
        with patch.object(backend.os, 'uname', return_value=SimpleNamespace(machine='x86_64')), \
             patch.object(backend, '_run', side_effect=RuntimeError('download failed')), \
             patch.object(backend, '_flatpak_scopes') as scopes:
            with self.assertRaisesRegex(RuntimeError, 'download failed'):
                backend.install(self.app)
            scopes.assert_not_called()

    def test_detects_rpm_not_old_flatpak_and_rejects_arm(self):
        with patch.object(backend.subprocess, 'run', return_value=SimpleNamespace(returncode=1)) as run:
            self.assertFalse(backend.installed(self.app, flatpak_ids={self.app.source}))
            self.assertEqual(run.call_args.args[0], ['rpm', '-q', 'discord'])
        with patch.object(backend.os, 'uname', return_value=SimpleNamespace(machine='aarch64')), \
             patch.object(backend, '_run') as run:
            with self.assertRaisesRegex(RuntimeError, 'requires x64'):
                backend.install(self.app)
            run.assert_not_called()

    def test_uninstall_removes_rpm_and_managed_launcher_only(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            desktop = home / '.local/share/applications/discord.desktop'
            desktop.parent.mkdir(parents=True)
            desktop.write_text('[Desktop Entry]\nName=Discord\n')
            profile = home / '.config/discord/settings.json'
            profile.parent.mkdir(parents=True)
            profile.write_text('{}')
            with patch.object(backend, 'installed', return_value=True), \
                 patch.object(backend, '_run') as run:
                backend.uninstall(self.app, home)
            run.assert_called_once_with(['pkexec', 'rpm', '-e', '--', 'discord'])
            self.assertFalse(desktop.exists())
            self.assertTrue(profile.exists())
