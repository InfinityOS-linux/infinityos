"""Model laptop display controllers without using host devices or installing drivers."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'packages/infinity-setup/root/usr/share/infinityos'))
import launcher_android as android
sys.path.pop(0)


class GraphicsTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.pci = self.base / "pci"
        self.drm = self.base / "drm"
        self.pci.mkdir()
        self.drm.mkdir()
        available = android.supported_gpu_available
        displays = android.nvidia_displays
        self.enterContext(patch.object(android, "supported_gpu_available", lambda: available(self.drm)))
        self.enterContext(patch.object(android, "nvidia_displays", lambda: displays(self.pci)))

    def device(self, driver, kind="0x030200", vendor="0x10de", render=None, version=None):
        slot = self.pci / f"0000:01:00.{len(list(self.pci.iterdir()))}"
        slot.mkdir()
        (slot / "class").write_text(kind)
        (slot / "vendor").write_text(vendor)
        (slot / "device").write_text("0x25a2")
        if driver:
            target = self.base / driver
            target.mkdir(exist_ok=True)
            (slot / "driver").symlink_to(target)
            if version:
                (target / "module").mkdir()
                (target / "module/version").write_text(version)
        if render:
            node = self.drm / f"renderD{render}"
            node.mkdir()
            (node / "device").symlink_to(slot)
        return slot

    def test_loq_3050_nouveau_and_unbound_display_are_recognized(self):
        self.device("nouveau", render=128)
        self.device(None, kind="0x030000")
        self.device("snd_hda_intel", kind="0x040300")
        self.assertEqual(len(android.nvidia_displays()), 2)
        self.assertTrue(android.nvidia_setup_needed())
        with self.assertRaisesRegex(RuntimeError, "NVIDIA detected"):
            android.require_gpu()

    def test_no_driver_offer_for_audio_only_or_passthrough(self):
        self.device("snd_hda_intel", kind="0x040300")
        self.assertFalse(android.nvidia_setup_needed())
        self.device("vfio-pci")
        self.assertFalse(android.nvidia_setup_needed())

    def test_hybrid_uses_native_render_node(self):
        self.device("nouveau", render=128)
        self.device("amdgpu", vendor="0x1002", render=129)
        self.assertFalse(android.nvidia_setup_needed())
        android.require_gpu()

    def test_installed_module_can_create_missing_render_node(self):
        slot = self.device("nvidia", version="615.78.08")
        self.assertFalse(android.nvidia_setup_needed())
        def ready(command, **_):
            if command[0] == "modprobe":
                node = self.drm / "renderD130"
                node.mkdir()
                (node / "device").symlink_to(slot)
        with patch.object(android.subprocess, "run", side_effect=ready) as run:
            android.require_gpu()
            self.assertEqual(run.call_args_list[0].args[0], ["modprobe", "nvidia_drm"])

    def test_old_nvidia_module_does_not_pass_for_a_working_render_node(self):
        self.device("nvidia", version="550.23", render=128)
        self.assertTrue(android.nvidia_setup_needed())
        self.assertFalse(android.supported_gpu_available())
