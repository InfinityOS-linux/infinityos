from pathlib import Path
import runpy
from subprocess import CalledProcessError, CompletedProcess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch


BACKEND = (Path(__file__).resolve().parents[1]
           / "packages/infinity-config/root/usr/share/infinityos/config_tweaks.py")
optimize_mirrors = runpy.run_path(str(BACKEND))["optimize_mirrors"]


class MirrorOptimizationTests(unittest.TestCase):
    def test_only_mirrored_repos_are_refreshed_and_configured(self):
        with TemporaryDirectory() as directory:
            cache = Path(directory) / "fastestmirror.cache"
            cache.write_text("Old mirror measurements")
            package = Path(directory) / "cached-package.rpm"
            package.touch()

            def dnf(command, **_kwargs):
                if "makecache" in command:
                    self.assertFalse(cache.exists())
                    self.assertTrue(package.exists())
                return CompletedProcess(command, 0)

            run = Mock(side_effect=dnf)
            sources = Mock(return_value=(["rpmfusion-free", "updates"], Path(directory)))
            with patch.dict(optimize_mirrors.__globals__, {"run": run, "mirror_sources": sources}):
                optimize_mirrors()
                self.assertEqual(run.call_args_list[-2].args[0], [
                    "/usr/bin/dnf5", "--assumeno", "--refresh", "--setopt=cacheonly=none",
                    "--repo=rpmfusion-free,updates", "--setopt=rpmfusion-free.fastestmirror=1",
                    "--setopt=updates.fastestmirror=1", "makecache",
                ])
                self.assertEqual(run.call_args.args[0], [
                    "/usr/bin/dnf5", "config-manager", "setopt", "rpmfusion-free.fastestmirror=1",
                    "updates.fastestmirror=1",
                ])

    def test_no_mirror_lists_or_failed_refresh_do_not_write_settings(self):
        with TemporaryDirectory() as directory:
            for repos, error in (([], RuntimeError), (["updates"], CalledProcessError)):
                with self.subTest(repos=repos):
                    run = Mock(side_effect=CalledProcessError(1, ["dnf5", "makecache"]))
                    sources = Mock(return_value=(repos, Path(directory)))
                    with patch.dict(optimize_mirrors.__globals__, {"run": run, "mirror_sources": sources}), \
                            self.assertRaises(error):
                        optimize_mirrors()
                    self.assertEqual(run.call_count, 1 if repos else 0)
