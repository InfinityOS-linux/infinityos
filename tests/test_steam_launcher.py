"""Desktop and TV Steam use the same launcher without losing first-run setup."""

import os
import runpy
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / 'root/usr/libexec/infinityos-steam'
DESKTOP = ROOT / 'packages/infinity-setup/steam-desktop.desktop'


class SteamLauncherTests(unittest.TestCase):
    def test_login_repairs_only_direct_runtime_shortcuts(self):
        repair = runpy.run_path(str(LAUNCHER.with_name('infinityos-enable-desktop-additions')))['repair_steam_shortcut']
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory) / 'Steam User'
            data = home / 'data'
            entry = data / 'applications/steam.desktop'
            entry.parent.mkdir(parents=True)
            steam = home / '.local/share/Steam'
            old = (f'Exec=/usr/bin/systemd-run --user --collect "--working-directory={steam}" '
                   f'--setenv=STEAM_STEAMRT_RECURSION_GUARD=1 '
                   f'"{steam}/steamrt64/pv-runtime/steam-runtime-steamrt/run" -- "{steam}/steamrt64/steam" ')
            original = (f'[Desktop Entry]\nName=Steam\n{old}%U\nActions=Library;Custom;\n'
                        f'[Desktop Action Library]\n{old}steam://open/games\n'
                        '[Desktop Action Custom]\nExec=custom-launcher -silent\n')
            self.assertFalse(repair(data, home, LAUNCHER))
            entry.write_text(original)
            entry.chmod(0o750)
            self.assertFalse(repair(data, home, home / 'missing'))
            self.assertTrue(repair(data, home, LAUNCHER))
            self.assertEqual(entry.read_text(), original.replace(old, f'Exec={LAUNCHER} '))
            self.assertEqual(entry.stat().st_mode & 0o777, 0o750)
            self.assertFalse(repair(data, home, LAUNCHER))
            for command in ('/usr/bin/steam', 'flatpak run com.valvesoftware.Steam', 'my-custom-steam'):
                custom = original.replace(old + '%U', f'Exec={command} %U')
                entry.write_text(custom)
                self.assertFalse(repair(data, home, LAUNCHER))
                self.assertEqual(entry.read_text(), custom)
            target = home / 'custom'
            target.write_text(original)
            entry.unlink()
            entry.symlink_to(target)
            self.assertFalse(repair(data, home, LAUNCHER))
            self.assertEqual(target.read_text(), original)

    def test_installed_runtime_bypasses_failing_handoff_and_forwards_arguments(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            runtime = home / '.local/share/Steam/steamrt64/pv-runtime/steam-runtime-steamrt/run'
            client = home / '.local/share/Steam/steamrt64/steam'
            runtime.parent.mkdir(parents=True)
            runtime.write_text('#!/bin/sh\nexit 0\n')
            runtime.chmod(0o755)
            client.write_text('#!/bin/sh\n')
            client.chmod(0o755)
            service = runtime.parent / 'pressure-vessel/bin/steam-runtime-launcher-service'
            service.parent.mkdir(parents=True)
            service.write_text('#!/bin/sh\nprintf "%s\n%s\n%s\n%s\n" "$PWD" "$STEAM_STEAMRT_RECURSION_GUARD" "$SRT_LAUNCHER_SERVICE_ALONGSIDE_STEAM" "$*" > "$STEAM_TEST_LOG"\n')
            service.chmod(0o755)
            log = home / 'launch.log'
            env = dict(os.environ, HOME=str(home), STEAM_TEST_LOG=str(log))
            subprocess.run(['bash', str(LAUNCHER), '-gamepadui', 'steam://open/games'], env=env, check=True)
            lines = log.read_text().splitlines()
            self.assertEqual(lines[0], str(home / '.local/share/Steam'))
            self.assertEqual(lines[1], '1')
            self.assertTrue(lines[2].startswith('com.steampowered.PressureVessel.LaunchAlongsideSteam.Instance'))
            self.assertEqual(lines[3], f'--alongside-steam --bus-name={lines[2]} -- {runtime} -- {client} -gamepadui steam://open/games')


    def test_first_run_falls_back_to_rpm_steam_updater(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            executable = home / 'steam'
            executable.write_text('#!/bin/sh\nprintf "%s\\n" "$*" > "$STEAM_TEST_LOG"\n')
            executable.chmod(0o755)
            log = home / 'launch.log'
            env = dict(os.environ, HOME=str(home), PATH=f'{home}:{os.environ["PATH"]}',
                       STEAM_TEST_LOG=str(log))
            subprocess.run(['bash', str(LAUNCHER), 'steam://open/games'], env=env, check=True)
            self.assertEqual(log.read_text(), 'steam://open/games\n')

    def test_desktop_menu_entry_uses_shared_launcher_only_when_rpm_exists(self):
        desktop = DESKTOP.read_text()
        self.assertIn('Exec=/usr/libexec/infinityos-steam %U\n', desktop)
        self.assertIn('TryExec=/usr/bin/steam\n', desktop)
        self.assertIn('Name=Steam (Desktop)\n', desktop)


if __name__ == '__main__':
    unittest.main()
