"""Steam launch hook, including the host command shape used by Steam Runtime 4."""
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / 'root/usr/libexec/infinityos-steam-hdr'
hdr = runpy.run_path(str(HOOK))
ENV = dict(SteamAppId='123', SteamGameId='123', XDG_SESSION_TYPE='wayland',
           WAYLAND_DISPLAY='wayland-0')
CMD = ("/steam/steamrt64/steam-launch-wrapper -- /steam/steamrt64/reaper "
       "SteamLaunch AppId=123 -- '/Steam Library/SteamLinuxRuntime_4'/_v2-entry-point "
       "--verb=waitforexitandrun -- '/Steam Library/Proton - Experimental'/proton "
       "waitforexitandrun  '/Steam Library/Game Name/start.exe' --message 'a $ b'")
SHELL = ['/bin/sh', '-c', CMD]


class SteamHDR(unittest.TestCase):
    def test_selects_current_physical_mode_on_primary_only(self):
        spec = ('DP-1', 'A', 'B', 'C')
        modes = [('old', 1280, 720, 60, 1, [], {}),
                 ('now', 3440, 1440, 100, 1, [], {'is-current': True})]
        props = {'color-mode': 1}
        monitors = [(spec, modes, props)]
        def mode(transform=0, primary=True, screens=None):
            logical = [(0, 0, 1.5, transform, primary, screens or [spec], {})]
            return hdr['primary_mode']((0, monitors, logical, {}))
        self.assertEqual(mode(), (3440, 1440))
        self.assertEqual(mode(1), (1440, 3440))
        self.assertIsNone(mode(primary=False))
        self.assertIsNone(mode(screens=[spec, spec]))
        props.update({'color-mode': 0, 'supported-color-modes': [0, 1]})
        self.assertIsNone(mode())

    def test_no_nested_gamescope_or_custom_commands(self):
        for command in ('gamescope -f -- ' + CMD, 'MANGOHUD=1 ' + CMD, CMD + "'",
                        CMD.replace('/proton ', '/native '), CMD.replace('.exe', '.sh'),
                        CMD.replace('AppId=123', 'AppId=456')):
            self.assertFalse(hdr['proton_game'](command, ENV), command)
        for key, value in (('XDG_SESSION_TYPE', 'x11'), ('WAYLAND_DISPLAY', ''),
                           ('ENABLE_GAMESCOPE_WSI', '1'), ('INFINITYOS_TV_EXIT_REQUEST', '1'),
                           ('SteamGameId', '9999'), ('DXVK_HDR', '0'),
                           ('GAMESCOPE_PATCHED_EDID_FILE', '/custom'), ('INFINITYOS_STEAM_HDR', '0')):
            self.assertFalse(hdr['proton_game'](CMD, {**ENV, key: value}), key)

    def test_display_rechecked_and_original_command_preserved(self):
        launch = hdr['launch']
        with patch.object(os, 'access', return_value=True), patch.object(Path, 'is_file', return_value=True), \
                patch.dict(launch.__globals__, current_mode=lambda: (3440, 1440)):
            self.assertEqual(launch([CMD], ENV), [
                '/usr/bin/gamescope', '--backend', 'wayland', '--hdr-enabled', '-f',
                '-W', '3440', '-H', '1440', '-w', '3440', '-h', '1440', '--', *SHELL])
            launch.__globals__['current_mode'] = lambda: None
            self.assertEqual(launch([CMD], ENV), SHELL)
            launch.__globals__['current_mode'] = lambda: 1 / 0
            self.assertEqual(launch([CMD], ENV), SHELL)
        with patch.object(os, 'access', return_value=False):
            self.assertEqual(launch([CMD], ENV), SHELL)

    def test_private_proton_environment_and_cleanup(self):
        with tempfile.TemporaryDirectory() as home, patch.object(Path, 'home', return_value=Path(home)):
            log = Path(home) / 'paths'
            command = ['/bin/sh', '-ec', """
                test "$INFINITYOS_PROTON_HDR" = 1
                test "$(stat -c %a "$(dirname "$GAMESCOPE_PATCHED_EDID_FILE")")" = 700
                echo "$GAMESCOPE_PATCHED_EDID_FILE" >> "$LOG"
                touch "$GAMESCOPE_PATCHED_EDID_FILE"
                exit 23
            """]
            env = dict(ENV, LOG=str(log))
            for _ in range(2):
                self.assertEqual(hdr['run_game'](command, env), 23)
            paths = log.read_text().splitlines()
            self.assertEqual(len(set(paths)), 2)
            for path in paths:
                self.assertFalse(Path(path).parent.exists())
            self.assertNotIn('INFINITYOS_PROTON_HDR', env)
            self.assertNotIn('GAMESCOPE_PATCHED_EDID_FILE', env)

    def test_missing_gamescope_cleans_up_before_fallback(self):
        with tempfile.TemporaryDirectory() as home, patch.object(Path, 'home', return_value=Path(home)):
            self.assertIsNone(hdr['run_game'](['/nonexistent/gamescope'], ENV))
            self.assertEqual(list((Path(home) / '.cache').iterdir()), [])

    def test_passthrough_shell_quotes_and_exit_code(self):
        result = subprocess.run([HOOK, "printf '%s' 'space $HOME'; exit 17"],
                                capture_output=True, text=True)
        self.assertEqual(result.stdout, 'space $HOME')
        self.assertEqual(result.returncode, 17)
