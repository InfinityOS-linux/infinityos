"""Exercise optional installs without modifying the host or downloading software."""

import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages/infinity-setup/root/usr/share/infinityos"))
sys.path.insert(0, str(ROOT / "packages/infinity-config/root/usr/share/infinityos"))
import launcher_android as android
import launcher_media as media
import launcher_backend as catalog
import config_tweaks as tweaks


class PortalTests(unittest.TestCase):
    def test_android_is_last_in_system_and_all_portal_media_are_present(self):
        self.assertEqual([a for a in catalog.APPS if a.category == "System"][-1].source, "waydroid")
        apps = [a for a in catalog.APPS if a.category == "Multimedia"]
        self.assertEqual({a.source for a in apps if a.kind == "streaming"}, set(media.SERVICES))
        self.assertEqual(len(media.SERVICES), 16)
        for source in ("rocks.shy.VacuumTube", "org.jellyfin.JellyfinDesktop", "tv.plex.PlexHTPC", "aarron-lee/crunchyroll-linux"):
            self.assertIn(source, {a.source for a in apps})

    def test_media_arm_is_rejected_before_installing_dependencies(self):
        app = next(a for a in catalog.APPS if a.kind == "streaming")
        with patch.object(catalog, "available", return_value=False), patch.object(catalog, "_run") as run:
            with self.assertRaises(RuntimeError):
                catalog.install(app)
        run.assert_not_called()

    def test_media_reuses_binary_and_removing_one_service_keeps_other_launchers(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            binary, _ = media.paths("netflix", home)
            binary.parent.mkdir(parents=True)
            binary.write_bytes(b"existing verified binary")
            binary.chmod(0o755)
            download = Mock()
            media.install("netflix", home, Mock(), download)
            media.install("hulu", home, Mock(), download)
            download.assert_not_called()
            self.assertTrue(media.installed("netflix", home))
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
            self.assertEqual(run.call_count, 1)  # Only install the detection tools.
            run.reset_mock()
            with patch.object(tweaks, "cec_device", return_value="/dev/cec0"):
                tweaks.system_action("cec-enable")
            commands = [call.args[0] for call in run.call_args_list]
            self.assertIn(["systemctl", "enable", tweaks.CEC_SERVICE], commands)
            self.assertFalse(any("--now" in command or "--standby" in command for command in commands))

    def test_android_images_must_include_both_nonempty_images(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory)
            (state / "rootfs").mkdir()
            images = state / "images"
            images.mkdir()
            (state / "waydroid.cfg").write_text(f"[waydroid]\nimages_path = {images}\n")
            (images / "system.img").write_bytes(b"system")
            self.assertFalse(android.images_ready(state))
            (images / "vendor.img").touch()
            self.assertFalse(android.images_ready(state))
            (images / "vendor.img").write_bytes(b"vendor")
            self.assertTrue(android.images_ready(state))

    def test_android_failed_initialization_never_exposes_launcher(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(RuntimeError, "download failed"):
                android.install(Path(directory), Mock(side_effect=RuntimeError("download failed")))
            self.assertFalse((Path(directory) / ".local/share/applications/Waydroid.desktop").exists())

    def test_android_success_requires_root_ready_marker(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(android, "READY", Path(directory) / "ready"):
            with self.assertRaisesRegex(RuntimeError, "did not finish"):
                android.install(directory, Mock())
            android.READY.write_text("initialized\n")
            android.install(directory, Mock())
            text = (Path(directory) / ".local/share/applications/Waydroid.desktop").read_text()
            self.assertIn("--launch", text)
            self.assertNotIn("pkexec", text)

    def test_android_reuses_existing_images_without_changing_variant(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(android, "READY", Path(directory) / "ready"), \
             patch.object(android.os, "geteuid", return_value=0), \
             patch.object(android, "images_ready", return_value=True), \
             patch.object(android.shutil, "which", return_value=None), \
             patch.object(android.subprocess, "run", return_value=Mock(returncode=0)), \
             patch.object(android, "run") as run:
            android.initialize()
            commands = [call.args[0] for call in run.call_args_list]
            self.assertEqual([command for command in commands if command[0] == "waydroid"],
                             [["waydroid", "upgrade", "-o"]])
            self.assertIn(["systemctl", "enable", "--now", "waydroid-container.service"], commands)
            self.assertTrue(android.READY.exists())

    def test_android_container_failure_does_not_mark_installation_ready(self):
        def fail_container(command):
            if command[0] == "systemctl":
                raise subprocess.CalledProcessError(1, command)
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(android, "READY", Path(directory) / "ready"), \
             patch.object(android.os, "geteuid", return_value=0), \
             patch.object(android, "images_ready", return_value=True), \
             patch.object(android.shutil, "which", return_value=None), \
             patch.object(android.subprocess, "run", return_value=Mock(returncode=0)), \
             patch.object(android, "run", side_effect=fail_container):
            with self.assertRaises(subprocess.CalledProcessError):
                android.initialize()
            self.assertFalse(android.READY.exists())

    def test_android_launch_rejects_x11_without_running_commands(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(android.subprocess, "run") as run:
            with self.assertRaisesRegex(RuntimeError, "Wayland"):
                android.launch()
        run.assert_not_called()

    def test_privileged_session_accepts_only_fixed_android_initialization(self):
        loader = importlib.machinery.SourceFileLoader("portal_install_session", str(ROOT / "root/usr/libexec/infinityos-install-session"))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        session = importlib.util.module_from_spec(spec)
        loader.exec_module(session)
        with patch.dict(os.environ, {"PKEXEC_UID": "1000"}):
            self.assertTrue(session.allowed(["/usr/bin/python3", android.HELPER, "--initialize"]))
            self.assertFalse(session.allowed(["/usr/bin/python3", android.HELPER, "--initialize", "/tmp/other"]))
            self.assertFalse(session.allowed(["/usr/bin/python3", android.HELPER, "--launch"]))


if __name__ == "__main__":
    unittest.main()
