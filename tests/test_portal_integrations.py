"""Exercise optional installs without modifying the host or downloading software."""

import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import Mock, patch
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
SETUP_DIR = ROOT / "packages/infinity-setup/root/usr/share/infinityos"
ICON_DIR = SETUP_DIR / "launcher-icons"
sys.path.insert(0, str(SETUP_DIR))
sys.path.insert(0, str(ROOT / "packages/infinity-config/root/usr/share/infinityos"))
import launcher_android as android
import launcher_media as media
import launcher_backend as catalog
import config_tweaks as tweaks


def _repo_db_bytes(arch="aarch64", runtime_ver="0.1.0-56", base_ver="0.1.0-49", gapps_ver="4.9.20260513-49"):
    entries = [
        ("droidloom-runtime", runtime_ver, f"droidloom-runtime-{runtime_ver}-{arch}.pkg.tar.zst",
         1024, "a" * 64, [f"droidloom-image={runtime_ver}"]),
        ("droidloom-image", runtime_ver, f"droidloom-image-{runtime_ver}-{arch}.pkg.tar.zst",
         2048, "b" * 64, [f"droidloom-base={base_ver}"]),
        ("droidloom-base", base_ver, f"droidloom-base-{base_ver}-{arch}.pkg.tar.zst",
         4096, "c" * 64, []),
        ("droidloom-gapps", gapps_ver, f"droidloom-gapps-{gapps_ver}-{arch}.pkg.tar.zst",
         3072, "d" * 64, ["droidloom-runtime", "droidloom-image"]),
    ]
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, ver, filename, size, sha, deps in entries:
            body = (
                f"%FILENAME%\n{filename}\n\n%NAME%\n{name}\n\n%VERSION%\n{ver}\n\n"
                f"%CSIZE%\n{size}\n\n%SHA256SUM%\n{sha}\n\n"
            )
            if deps:
                body += "%DEPENDS%\n" + "\n".join(deps) + "\n\n"
            raw = body.encode("utf-8")
            info = tarfile.TarInfo(f"{name}-{ver}/desc")
            info.size = len(raw)
            tar.addfile(info, io.BytesIO(raw))
    return buf.getvalue()


class PortalTests(unittest.TestCase):
    def test_droidloom_replaces_waydroid_and_all_portal_media_are_present(self):
        systems_apps = [a for a in catalog.APPS if a.category == "Systems"]
        self.assertNotIn("waydroid", {a.source for a in catalog.APPS})
        self.assertEqual([a.source for a in systems_apps], ["winboat-org/winboat", "droidloom", "droidloom-gapps"])
        for app in systems_apps[1:]:
            self.assertTrue(catalog.available(app, "x86_64"))
            self.assertTrue(catalog.available(app, "aarch64"))

        apps = [a for a in catalog.APPS if a.category == "Multimedia"]
        self.assertEqual({a.source for a in apps if a.kind == "streaming"}, set(media.SERVICES))
        self.assertEqual(len(media.SERVICES), 16)
        for source in ("rocks.shy.VacuumTube", "org.jellyfin.JellyfinDesktop", "tv.plex.PlexHTPC", "aarron-lee/crunchyroll-linux"):
            self.assertIn(source, {a.source for a in apps})

    def test_repair_setup_ancestors_tightens_root_owned_writable_dirs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            etc = root / "etc"
            droidloom_etc = etc / "droidloom"
            droidloom_etc.mkdir(parents=True)
            etc.chmod(0o775)
            droidloom_etc.chmod(0o775)
            fake_stat = lambda p: os.stat_result((0o40775, 0, 0, 1, 0, 0, 0, 0, 0, 0))
            chmods = []
            with patch("launcher_android.os.lstat", side_effect=fake_stat), \
                 patch("launcher_android.os.chmod", side_effect=lambda p, m: chmods.append((str(p), oct(m)))):
                repaired = android.repair_setup_ancestors(paths=("/etc/droidloom",), root=root)
            self.assertEqual(repaired, ["/", "/etc", "/etc/droidloom"])
            self.assertTrue(all(mode == "0o755" for _path, mode in chmods))

    def test_every_catalog_application_has_a_valid_bundled_icon(self):
        for app in catalog.APPS:
            with self.subTest(app=app.name):
                candidates = [app.source, app.icon] if app.kind == "flatpak" else [app.icon]
                icon_file = next(
                    (ICON_DIR / f"{name}{suffix}"
                     for name in candidates for suffix in (".png", ".svg")
                     if (ICON_DIR / f"{name}{suffix}").is_file()),
                    None,
                )
                self.assertIsNotNone(icon_file, f"Missing bundled icon for {app.name}")
                if icon_file.suffix == ".png":
                    self.assertEqual(icon_file.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
                else:
                    self.assertEqual(ElementTree.parse(icon_file).getroot().tag,
                                     "{http://www.w3.org/2000/svg}svg")

    def test_media_arm_is_rejected_before_installing_dependencies(self):
        app = next(a for a in catalog.APPS if a.kind == "streaming")
        with patch.object(catalog, "available", return_value=False), patch.object(catalog, "_run") as run:
            with self.assertRaises(RuntimeError):
                catalog.install(app)
        run.assert_not_called()

    def test_media_reuses_binary_assigns_brand_icons_and_removing_one_service_keeps_others(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            binary, netflix_desktop = media.paths("netflix", home)
            binary.parent.mkdir(parents=True)
            binary.write_bytes(b"existing verified binary")
            binary.chmod(0o755)
            download = Mock()
            media.install("netflix", home, Mock(), download)
            media.install("hulu", home, Mock(), download)
            download.assert_not_called()
            self.assertTrue(media.installed("netflix", home))
            self.assertIn("Icon=/usr/share/infinityos/launcher-icons/media-netflix.svg",
                          netflix_desktop.read_text(encoding="utf-8"))
            self.assertTrue((ICON_DIR / "media-hboMax.svg").is_file())
            self.assertTrue((ICON_DIR / "media-hulu.svg").is_file())
            media.uninstall("netflix", home)
            self.assertFalse(media.installed("netflix", home))
            self.assertTrue(media.installed("hulu", home))
            self.assertTrue(binary.exists())

    def test_failed_media_download_does_not_create_launcher(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(RuntimeError, "checksum"):
                media.install("netflix", Path(directory), Mock(), Mock(side_effect=RuntimeError("checksum")))
            self.assertFalse(media.installed("netflix", directory))
            self.assertFalse(media.paths("netflix", directory)[1].exists())

    def test_generic_appimage_filename_is_only_accepted_for_known_x64_sources(self):
        app = catalog.App("Multimedia", "Streaming", "github-appimage", media.REPOSITORY, "", True)
        payload = {"assets": [{"name": "StreamingServiceLauncher_v1_linux.AppImage",
                               "browser_download_url": f"https://github.com/{media.REPOSITORY}/releases/download/v1/app.AppImage",
                               "digest": "sha256:" + "a" * 64}]}

        def response(*_args, **_kwargs):
            return io.BytesIO(json.dumps(payload).encode())

        with patch.object(catalog.urllib.request, "urlopen", side_effect=response):
            self.assertEqual(catalog.latest_appimage_asset(app, "x86_64")[1], payload["assets"][0])
            with self.assertRaises(RuntimeError):
                catalog.latest_appimage_asset(app, "aarch64")

    def test_surround_download_failure_preserves_working_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            config, hrtf = tweaks.surround_paths(directory)
            tweaks.atomic_write(config, b"old config")
            tweaks.atomic_write(hrtf, b"old profile")
            with patch.object(tweaks.urllib.request, "urlopen", return_value=io.BytesIO(b"corrupted")):
                with self.assertRaisesRegex(RuntimeError, "verification"):
                    tweaks.set_surround(True, directory)
            self.assertEqual(config.read_bytes(), b"old config")
            self.assertEqual(hrtf.read_bytes(), b"old profile")

    def test_surround_routes_all_channels_to_stereo_and_escapes_paths(self):
        path = Path('/home/test name/"quoted"/hrtf.sofa')
        args = json.loads(tweaks.surround_config(path))["context.modules"][0]["args"]
        graph = args["filter.graph"]
        self.assertEqual(len(graph["inputs"]), 8)
        self.assertEqual(len(graph["links"]), 16)
        self.assertEqual(graph["outputs"], ["mixL:Out", "mixR:Out"])
        self.assertEqual(graph["nodes"][0]["config"]["filename"], str(path))
        self.assertEqual(args["capture.props"]["audio.position"], ["FL", "FR", "FC", "LFE", "RL", "RR", "SL", "SR"])

    def test_surround_refuses_duplicate_configuration_and_removes_only_own_files(self):
        with tempfile.TemporaryDirectory() as directory:
            config, hrtf = tweaks.surround_paths(directory)
            other = config.parent / "spatializer-7.1.conf"
            tweaks.atomic_write(other, b"custom")
            with self.assertRaisesRegex(RuntimeError, "existing surround"):
                tweaks.set_surround(True, directory)
            tweaks.atomic_write(config, b"managed")
            tweaks.atomic_write(hrtf, b"managed")
            tweaks.set_surround(False, directory)
            self.assertEqual(other.read_bytes(), b"custom")
            self.assertFalse(config.exists())

    def test_cec_enable_does_not_send_standby_or_enable_without_adapter(self):
        with patch.object(tweaks.os, "geteuid", return_value=0), patch.object(tweaks, "run") as run:
            with patch.object(tweaks, "cec_device", side_effect=RuntimeError("No adapter")):
                with self.assertRaisesRegex(RuntimeError, "No adapter"):
                    tweaks.system_action("cec-enable")
            self.assertEqual(run.call_count, 1)
            run.reset_mock()
            with patch.object(tweaks, "cec_device", return_value="/dev/cec0"):
                tweaks.system_action("cec-enable")
            commands = [call.args[0] for call in run.call_args_list]
            self.assertIn(["systemctl", "enable", tweaks.CEC_SERVICE], commands)
            self.assertFalse(any("--now" in command or "--standby" in command for command in commands))

    def test_builtin_binderfs_on_fedora_arm64_succeeds_without_modprobe(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            filesystems = root / "filesystems"
            filesystems.write_text("nodev\tsysfs\nnodev\tbinder\n\text4\n", encoding="utf-8")
            self.assertTrue(android.binder_available(filesystems, root / "dev"))
            with patch.object(android, "binder_available", return_value=True), \
                 patch.object(android.subprocess, "run") as subproc, \
                 patch.object(android, "run") as runner:
                android.ensure_binder()
            subproc.assert_not_called()
            runner.assert_not_called()

    def test_droidloom_repo_db_validates_matching_runtime_image_base_and_gapps(self):
        parsed = android.parse_repo_db(_repo_db_bytes("aarch64"), "aarch64")
        self.assertEqual(set(parsed), {"droidloom-runtime", "droidloom-image", "droidloom-base", "droidloom-gapps"})
        with self.assertRaisesRegex(RuntimeError, "does not match"):
            android.parse_repo_db(_repo_db_bytes("aarch64", runtime_ver="0.1.0-57", base_ver="0.1.0-50", gapps_ver="4.9.20260513-49"), "aarch64")

    def test_droidloom_failed_initialization_never_exposes_launcher(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(RuntimeError, "download failed"):
                android.install(Path(directory), Mock(side_effect=RuntimeError("download failed")))
            self.assertFalse((Path(directory) / ".local/share/applications/Droidloom.desktop").exists())

    def test_droidloom_success_requires_root_ready_marker_and_cell_spec(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            ready = base / "ready.json"
            spec = base / "cell.json"
            with patch.object(android, "READY", ready), patch.object(android, "CELL_SPEC", spec):
                with self.assertRaisesRegex(RuntimeError, "did not finish"):
                    android.install(base, Mock())
                ready.write_text("{}\n", encoding="utf-8")
                spec.write_text('{"host_uid": 1000}\n', encoding="utf-8")
                android.install(base, Mock())
                text = (base / ".local/share/applications/Droidloom.desktop").read_text(encoding="utf-8")
                self.assertIn("--launch", text)
                self.assertIn("droidloom.svg", text)
                self.assertNotIn("pkexec", text)

    def test_android_folder_groups_catalog_apps_and_seeds_settings(self):
        folders = Mock()
        folders.get_strv.return_value = ["Utilities"]
        folder = Mock()
        folder.get_strv.side_effect = {"apps": ["custom.desktop"], "categories": ["Custom"]}.get
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            with patch.object(android, "_gnome_settings", side_effect=[folders, folder]):
                self.assertTrue(android.sync_android_folder(home, True))
            entry = android.desktop_path(home).with_name(android.ANDROID_SETTINGS_DESKTOP)
            self.assertIn("Name=Android Settings", entry.read_text(encoding="utf-8"))
            self.assertIn("Categories=X-Droidloom;", entry.read_text(encoding="utf-8"))
        folder.set_strv.assert_any_call("apps", ["custom.desktop", "Droidloom.desktop"])
        folder.set_strv.assert_any_call("categories", ["Custom", "X-Droidloom"])
        folders.set_strv.assert_called_once_with("folder-children", ["Utilities", "Android"])

    def test_play_store_entry_is_created_only_after_gapps_setup(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            entry = android.desktop_path(home).with_name(android.PLAY_STORE_DESKTOP)
            with patch.object(android, "_gnome_settings", return_value=None), \
                 patch.object(android, "gapps_installed", side_effect=[False, True]):
                with self.assertRaisesRegex(RuntimeError, "did not finish"):
                    android.install_gapps(home, Mock())
                self.assertFalse(entry.exists())
                android.install_gapps(home, Mock())
                self.assertIn("--launch-play-store", entry.read_text(encoding="utf-8"))
                self.assertIn("Categories=X-Droidloom;", entry.read_text(encoding="utf-8"))
                android.uninstall_gapps(home, Mock())
                self.assertFalse(entry.exists())

    def test_upstream_gatekeeper_release_floor_allows_future_builds(self):
        for version in ("0.1.0-63", "0.1.0-64"):
            with self.assertRaisesRegex(RuntimeError, "Gatekeeper"):
                android.parse_repo_db(_repo_db_bytes("x86_64", version), "x86_64")
        for version in ("0.1.0-65", "0.1.0-100", "0.2.0-1"):
            android.parse_repo_db(_repo_db_bytes("x86_64", version), "x86_64")
        with patch.object(android, "_fetch_bytes", return_value=b"not a database"):
            with self.assertRaisesRegex(RuntimeError, "repository database"):
                android.resolve_packages("x86_64")

    def test_android_upgrade_never_downgrades_or_drops_play(self):
        state = dict(runtime_version="0.1.0-99", image_version="0.1.0-99", base_version="0.1.0-65")
        versions = {"droidloom-runtime": "0.1.0-100", "droidloom-image": "0.1.0-100",
                    "droidloom-base": "0.1.0-65"}
        self.assertEqual(android.update_version(state, versions), "0.1.0-100")
        with self.assertRaisesRegex(RuntimeError, "droidloom-gapps"):
            android.update_version(state, versions, {"version": "4.9.20260513-65"})
        versions["droidloom-base"] = "0.1.0-62"
        with self.assertRaisesRegex(RuntimeError, "downgrade"):
            android.update_version(state, versions)

    def test_android_upgrade_migrates_patched_install_and_preserves_play_preference(self):
        arch = os.uname().machine
        packages = android.parse_repo_db(_repo_db_bytes(arch, "0.1.0-66", "0.1.0-65", "4.9.20260513-65"), arch)
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for key in ("READY", "GAPPS_READY", "CELL_SPEC", "PACKAGE_HELPER"):
            self.enterContext(patch.object(android, key, home / key))
        android.PACKAGE_HELPER.touch()
        self.enterContext(patch.object(android, "_invoking_user", return_value=(os.getuid(), home)))
        self.enterContext(patch.object(android, "resolve_packages", return_value=packages))
        self.enterContext(patch.object(android.os, "umask"))
        self.enterContext(patch.object(android.shutil, "disk_usage", return_value=Mock(free=10**10)))
        for key in ("ensure_binder", "supported_gpu_available", "install_rpm_groups", "install_selinux_policy",
                    "_restore_selinux_labels", "_configure_user", "ensure_subordinate_ids"):
            self.enterContext(patch.object(android, key))
        run = self.enterContext(patch.object(android, "run"))
        download = self.enterContext(patch.object(android, "download_verified"))
        install = self.enterContext(patch.object(android, "install_archive", return_value=["new-file"]))
        with self.assertRaisesRegex(RuntimeError, "no longer installed"):
            android.initialize(update_only=True)
        android.atomic_write_json(android.CELL_SPEC, {"host_uid": os.getuid() + 1})
        with self.assertRaisesRegex(RuntimeError, "different desktop user"):
            android.initialize(update_only=True)
        download.assert_not_called()
        for play in (False, True):
            with self.subTest(play=play):
                state = dict(architecture=arch, image_version="0.1.0-63", runtime_version="0.1.0-63",
                             base_version="0.1.0-62", fallback_sha256="old")
                android.atomic_write_json(android.READY, state)
                spec = {"host_uid": os.getuid()}
                if play:
                    spec["gapps_dir"] = str(android.GAPPS_DIR)
                    android.atomic_write_json(android.GAPPS_READY, {"version": "4.9.20260513-62", "files": ["old"]})
                android.atomic_write_json(android.CELL_SPEC, spec)
                names = ["droidloom-base", "droidloom-image", "droidloom-runtime"]
                if play:
                    names.append("droidloom-gapps")
                run.reset_mock()
                install.reset_mock()
                download.side_effect = [*names[:-1], RuntimeError("verification failed")]
                with self.assertRaisesRegex(RuntimeError, "verification failed"):
                    android.initialize(update_only=True)
                run.assert_not_called()
                install.assert_not_called()
                self.assertEqual(android.read_json(android.READY), state)
                download.side_effect = lambda entry, directory: entry["name"]
                android.initialize(update_only=True)
                run.assert_any_call([str(android.PACKAGE_HELPER), "before-upgrade"])
                self.assertEqual([call.args[0] for call in install.call_args_list], names)
                updated = android.read_json(android.READY)
                self.assertNotIn("fallback_sha256", updated)
                self.assertEqual(updated["runtime_version"], "0.1.0-66")
                self.assertEqual(updated["base_version"], "0.1.0-65")
                self.assertEqual(android.GAPPS_READY.exists(), play)
                if play:
                    self.assertEqual(android.read_json(android.GAPPS_READY)["version"], "4.9.20260513-65")
                    self.assertNotIn("droidloom-gapps", updated["files"])
                run.reset_mock()
                download.reset_mock()
                android.initialize(update_only=True)
                run.assert_not_called()
                download.assert_not_called()

    def test_droidloom_and_gapps_are_removable_and_uninstall_delegates_to_helper(self):
        droidloom = next(a for a in catalog.APPS if a.kind == "droidloom")
        gapps = next(a for a in catalog.APPS if a.kind == "droidloom-gapps")
        self.assertTrue(catalog.removable(droidloom, known_installed=True))
        self.assertTrue(catalog.removable(gapps, known_installed=True))
        self.assertFalse(catalog.removable(droidloom, known_installed=False))
        with patch.object(catalog, "removable", return_value=True), \
             patch.object(android, "uninstall") as uninstall_android, \
             patch.object(android, "uninstall_gapps") as uninstall_gapps:
            catalog.uninstall(droidloom, Path("/tmp/home"))
            catalog.uninstall(gapps, Path("/tmp/home"))
        uninstall_android.assert_called_once()
        uninstall_gapps.assert_called_once()
        with patch.object(catalog, "removable", return_value=False), \
             patch.object(android, "uninstall_gapps") as uninstall_gapps_noop:
            catalog.uninstall(gapps, Path("/tmp/home"))
        uninstall_gapps_noop.assert_not_called()

    def test_subordinate_ids_detects_65536_default_adds_required_range_and_preserves_existing(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            spec = base / "cell.json"
            spec.write_text(json.dumps({
                "subordinate_uids": {"start": 100000, "count": 100000},
                "subordinate_gids": {"start": 100000, "count": 100000},
            }), encoding="utf-8")
            subuid = base / "subuid"
            subgid = base / "subgid"
            subuid.write_text("jack:524288:65536\n", encoding="utf-8")
            subgid.write_text("jack:524288:65536\n", encoding="utf-8")

            def fake_usermod(cmd):
                self.assertEqual(cmd, ["usermod", "--add-subuids", "100000-199999", "--add-subgids", "100000-199999", "jack"])
                subuid.write_text(subuid.read_text(encoding="utf-8") + "jack:100000:100000\n", encoding="utf-8")
                subgid.write_text(subgid.read_text(encoding="utf-8") + "jack:100000:100000\n", encoding="utf-8")

            android.ensure_subordinate_ids("jack", uid=1000, spec_path=spec, subuid_path=subuid, subgid_path=subgid, runner=fake_usermod)
            self.assertIn("jack:524288:65536", subuid.read_text(encoding="utf-8"))
            self.assertIn("jack:100000:100000", subuid.read_text(encoding="utf-8"))

            # Fails if usermod succeeds without adding the range
            subuid.write_text("jack:524288:65536\n", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "still missing"):
                android.ensure_subordinate_ids("jack", uid=1000, spec_path=spec, subuid_path=subuid, subgid_path=subgid, runner=lambda _c: None)

    def test_droidloom_loads_selinux_policy_and_labels_daemon(self):
        with patch.object(android, "selinux_enabled", return_value=True), \
             patch.object(android, "run") as run, \
             patch.object(android.os, "getxattr", return_value=b"system_u:object_r:infinityos_droidloom_exec_t:s0"):
            android.install_selinux_policy()
        self.assertEqual([call.args[0] for call in run.call_args_list], [
            ["semodule", "-X", "200", "-i", str(android.SELINUX_POLICY)],
            ["restorecon", "-F", str(android.DAEMON)],
        ])

    def test_droidloom_launch_repairs_existing_install_before_starting(self):
        with tempfile.TemporaryDirectory() as directory:
            ready = Path(directory) / "ready.json"
            spec = Path(directory) / "cell.json"
            ready.touch()
            spec.touch()
            success = subprocess.CompletedProcess([], 0, "", "")
            with patch.object(android, "READY", ready), patch.object(android, "CELL_SPEC", spec), \
                 patch.dict(os.environ, {"WAYLAND_DISPLAY": "wayland-0"}), \
                 patch.object(android, "selinux_enabled", return_value=True), \
                 patch.object(android, "droidloom_selinux_ready", side_effect=[False, True]), \
                 patch.object(android, "sync_android_folder", return_value=False), \
                 patch.object(android.subprocess, "run", return_value=success) as run:
                android.launch()
            self.assertEqual([call.args[0] for call in run.call_args_list], [
                ["pkexec", "/usr/bin/python3", "-I", android.HELPER, "--repair-selinux"],
                ["droidloomctl", "start"],
                ["droidloomctl", "launch", "com.android.settings"],
            ])

    def test_droidloom_refuses_selinux_repair_for_other_user(self):
        with tempfile.TemporaryDirectory() as directory:
            ready = Path(directory) / "ready.json"
            spec = Path(directory) / "cell.json"
            ready.touch()
            spec.write_text('{"host_uid": 1001}', encoding="utf-8")
            with patch.object(android, "READY", ready), patch.object(android, "CELL_SPEC", spec), \
                 patch.object(android, "_invoking_user", return_value=(1000, Path(directory))), \
                 patch.object(android, "install_selinux_policy") as install:
                with self.assertRaisesRegex(RuntimeError, "this desktop user"):
                    android.repair_selinux_policy()
                install.assert_not_called()

    def test_verify_first_boot_stops_crash_loop_and_preserves_user_data(self):
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory) / "1000/data/system"
            data_dir.mkdir(parents=True)
            marker = data_dir / "keep-me"
            marker.write_text("user-data\n", encoding="utf-8")

            calls = []
            def fake_ctl(_uid, _user, args, timeout=20):
                calls.append(args)
                if args == ["start", "--no-wait"]:
                    return subprocess.CompletedProcess(args, 0, "", "")
                if args == ["status"]:
                    return subprocess.CompletedProcess(
                        args, 0,
                        "waiting for Android to complete boot (Android runtime: restarting; boot animation: running)",
                        "",
                    )
                if args == ["crashes"]:
                    return subprocess.CompletedProcess(args, 0, "system_server aborted: Kernel configs could not be fetched", "")
                return subprocess.CompletedProcess(args, 0, "", "")

            with patch.object(android, "_user_droidloomctl", side_effect=fake_ctl), \
                 patch.object(android.subprocess, "run") as sys_run, \
                 patch.object(android.time, "sleep"):
                with self.assertRaisesRegex(RuntimeError, "crash loop during Android runtime restarting"):
                    android.verify_first_boot(1000, "jack", timeout=30, poll_interval=0.0, crash_limit=2)
            stop_calls = [c.args[0] for c in sys_run.call_args_list if c.args and c.args[0][:2] == ["systemctl", "stop"]]
            self.assertTrue(stop_calls)
            self.assertEqual(marker.read_text(encoding="utf-8"), "user-data\n")

    def test_droidloom_gapps_refuses_booted_non_gapps_storage_before_downloading(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            ready = base / "ready.json"
            ready.write_text(json.dumps({"base_version": "0.1.0-49"}), encoding="utf-8")
            helper = base / "helper"
            helper.write_text("", encoding="utf-8")
            data_dir = base / "user-data"
            (data_dir / "data/system").mkdir(parents=True)
            spec = base / "cell.json"
            spec.write_text(json.dumps({"host_uid": 1000, "data_dir": str(data_dir)}), encoding="utf-8")
            with patch.object(android, "READY", ready), \
                 patch.object(android, "PACKAGE_HELPER", helper), \
                 patch.object(android, "CELL_SPEC", spec), \
                 patch.object(android, "_invoking_user", return_value=(1000, base)), \
                 patch.object(android, "resolve_packages") as resolve:
                with self.assertRaisesRegex(RuntimeError, "already started without Google Play"):
                    android.initialize_gapps()
                resolve.assert_not_called()

    def test_gapps_download_failure_keeps_installed_marker_and_running_service(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            ready = base / "ready.json"
            ready.write_text('{"base_version": "0.1.0-62"}', encoding="utf-8")
            spec = base / "cell.json"
            spec.touch()
            helper = base / "helper"
            helper.touch()
            gapps = base / "gapps.json"
            gapps.write_text('{"version": "existing"}', encoding="utf-8")
            official = {"droidloom-base": {"version": "0.1.0-62"}, "droidloom-gapps": {}}
            with patch.object(android, "READY", ready), patch.object(android, "GAPPS_READY", gapps), \
                 patch.object(android, "CELL_SPEC", spec), patch.object(android, "PACKAGE_HELPER", helper), \
                 patch.object(android, "_invoking_user", return_value=(1000, base)), \
                 patch.object(android, "fresh_android_storage", return_value=True), \
                 patch.object(android, "resolve_packages", return_value=official), \
                 patch.object(android, "download_verified", side_effect=RuntimeError("download failed")), \
                 patch.object(android, "run") as run:
                with self.assertRaisesRegex(RuntimeError, "download failed"):
                    android.initialize_gapps()
            run.assert_not_called()
            self.assertEqual(gapps.read_text(encoding="utf-8"), '{"version": "existing"}')

    def test_droidloom_archive_validation_rejects_escape_and_unexpected_roots(self):
        with self.assertRaisesRegex(RuntimeError, "Unsafe path"):
            android._validate_archive_members("../etc/passwd\n")
        with self.assertRaisesRegex(RuntimeError, "Unexpected installation path"):
            android._validate_archive_members("etc/shadow\n")
        with self.assertRaisesRegex(RuntimeError, "Unexpected installation path"):
            android._validate_archive_members("etc/xdg/menus/applications-merged/other.menu\n")
        members = android._validate_archive_members(
            ".PKGINFO\nusr/share/libalpm/hooks/test.hook\nusr/bin/droidloomctl\nusr/lib/droidloom/droidloom-package-helper\n"
        )
        self.assertEqual(members, ["usr/bin/droidloomctl", "usr/lib/droidloom/droidloom-package-helper"])

    @unittest.skipUnless(shutil.which("bsdtar"), "requires bsdtar")
    def test_droidloom_runtime_installs_and_removes_its_xdg_menu(self):
        menu_path = "etc/xdg/menus/applications-merged/droidloom.menu"
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "runtime.tar"
            root = Path(directory) / "root"
            with tarfile.open(archive, "w") as tar:
                for parent in reversed(Path(menu_path).parents):
                    if parent.parts:
                        entry = tarfile.TarInfo(str(parent))
                        entry.type = tarfile.DIRTYPE
                        entry.mode = 0o755
                        tar.addfile(entry)
                menu = b"<Menu><Name>Droidloom</Name></Menu>"
                entry = tarfile.TarInfo(menu_path)
                entry.size = len(menu)
                tar.addfile(entry, io.BytesIO(menu))

            installed = android.install_archive(archive, root)
            self.assertEqual(installed, [menu_path])
            self.assertEqual((root / menu_path).read_bytes(), menu)
            android._remove_recorded_files(installed, root)
            self.assertFalse((root / menu_path).exists())
            self.assertTrue((root / menu_path).parent.is_dir())

    def test_droidloom_launch_rejects_x11_without_running_commands(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(android.subprocess, "run") as run:
            with self.assertRaisesRegex(RuntimeError, "Wayland"):
                android.launch()
        run.assert_not_called()

    def test_privileged_session_accepts_only_fixed_droidloom_initialization_commands(self):
        loader = importlib.machinery.SourceFileLoader("portal_install_session", str(ROOT / "root/usr/libexec/infinityos-install-session"))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        session = importlib.util.module_from_spec(spec)
        loader.exec_module(session)
        with patch.dict(os.environ, {"PKEXEC_UID": "1000"}):
            self.assertTrue(session.allowed(["/usr/bin/python3", android.HELPER, "--initialize"]))
            self.assertTrue(session.allowed(["/usr/bin/python3", android.HELPER, "--update"]))
            self.assertFalse(session.allowed(["/usr/bin/python3", android.HELPER, "--update", "/tmp/file"]))
            self.assertFalse(session.allowed(["/usr/bin/python3", android.HELPER, "--repair-fallback"]))
            self.assertTrue(session.allowed(["/usr/bin/python3", android.HELPER, "--initialize-gapps"]))
            self.assertTrue(session.allowed(["/usr/bin/python3", android.HELPER, "--uninstall"]))
            self.assertTrue(session.allowed(["/usr/bin/python3", android.HELPER, "--uninstall-gapps"]))
            self.assertFalse(session.allowed(["/usr/bin/python3", android.HELPER, "--initialize", "/tmp/other"]))
            self.assertFalse(session.allowed(["/usr/bin/python3", android.HELPER, "--launch"]))

    def test_droidloom_conflict_resolution_preserves_freeworld_and_escalates_flags(self):
        installed_set = {
            "mesa-dri-drivers", "mesa-vulkan-drivers-freeworld", "mesa-va-drivers-freeworld",
            "mesa-libgbm", "libdrm", "libwayland-client", "libxkbcommon", "pipewire",
            "pipewire-libs", "e2fsprogs", "iproute", "nftables", "iptables-legacy",
            "vulkan-loader", "tar", "zstd",
        }
        with patch.object(android, "rpm_installed", side_effect=lambda pkg: pkg in installed_set):
            missing, _unsatisfied = android.select_missing_packages()
        self.assertEqual(missing, ["erofs-utils", "android-tools", "bsdtar"])
        self.assertNotIn("mesa-vulkan-drivers", missing)
        self.assertNotIn("iptables-nft", missing)

        # If neither mesa-vulkan-drivers nor -freeworld is installed on a freeworld Mesa system,
        # prefer mesa-vulkan-drivers-freeworld first and escalate DNF flags automatically on conflict.
        installed_without_vulkan = installed_set - {"mesa-vulkan-drivers-freeworld"}
        calls = []

        def fake_dnf(flags, packages):
            calls.append((flags, list(packages)))
            if "--allowerasing" in flags:
                return subprocess.CompletedProcess(["dnf"], 0, stdout="ok\n")
            return subprocess.CompletedProcess(["dnf"], 1, stdout="package conflict\n")

        with patch.object(android, "rpm_installed", side_effect=lambda pkg: pkg in installed_without_vulkan), \
             patch.object(android, "_run_dnf_attempt", side_effect=fake_dnf):
            android.install_rpm_groups()

        self.assertEqual(len(calls), 3)
        self.assertEqual(calls[0], ((), ["mesa-vulkan-drivers-freeworld", "erofs-utils", "android-tools", "bsdtar"]))
        self.assertEqual(calls[1][0], ("--no-best", "--allow-vendor-change"))
        self.assertEqual(calls[2][0], ("--no-best", "--allow-vendor-change", "--allowerasing"))

        # If --skip-broken returns 0 without satisfying required groups, fail with diagnostic output.
        with patch.object(android, "rpm_installed", return_value=False), \
             patch.object(
                 android,
                 "_run_dnf_attempt",
                 side_effect=lambda flags, _pkgs: subprocess.CompletedProcess(
                     ["dnf"], 0 if "--skip-broken" in flags else 1, stdout="repo conflict details\n"
                 ),
             ):
            with self.assertRaisesRegex(RuntimeError, "repo conflict details"):
                android.install_rpm_groups([("bsdtar",)])


if __name__ == "__main__":
    unittest.main()
