"""Run the theme in Plymouth's interpreter with a simulated changing display."""
import ctypes
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Result(ctypes.Structure):
    _fields_ = [('type', ctypes.c_int), ('object', ctypes.c_void_p)]


class State(ctypes.Structure):
    _fields_ = [(name, ctypes.c_void_p) for name in ('user_data', 'global_', 'local', 'this')]


class PlymouthAnimationTests(unittest.TestCase):
    def test_frames_are_preloaded_and_finished_animation_follows_display(self):
        libraries = list(Path('/usr/lib').glob('*/plymouth/script.so'))
        libraries += list(Path('/usr/lib64/plymouth').glob('script.so'))
        if not libraries:
            self.skipTest('Plymouth script plugin is required')
        lib = ctypes.CDLL(str(libraries[0]))
        pointer = ctypes.c_void_p
        for name, args, result in (
            ('script_state_new', [pointer], ctypes.POINTER(State)),
            ('script_lib_math_setup', [pointer], pointer),
            ('script_lib_string_setup', [pointer], pointer),
            ('script_lib_string_destroy', [pointer], None),
            ('script_parse_string', [ctypes.c_char_p, ctypes.c_char_p], pointer),
            ('script_obj_unref', [pointer], None),
            ('script_execute', [pointer, pointer], Result),
            ('script_obj_hash_get_number', [pointer, ctypes.c_char_p], ctypes.c_double),
            ('script_parse_op_free', [pointer], None),
            ('script_lib_math_destroy', [pointer], None),
            ('script_state_destroy', [pointer], None),
        ):
            function = getattr(lib, name)
            function.argtypes, function.restype = args, result
        state = lib.script_state_new(None)
        math = lib.script_lib_math_setup(state)
        strings = lib.script_lib_string_setup(state)
        source = (ROOT / 'tests/fixtures/plymouth-renderer.script').read_text()
        source += (ROOT / 'root/usr/share/plymouth/themes/infinityos/infinityos.script').read_text()
        source += '''
message("Running %posttrans scriptlet: infinity-updater-1.1.0...");
post_ok=(message_sprite.image.text == "Finalizing updates...");
message("Running post-transaction scriptlet: package...");
legacy_post_ok=(message_sprite.image.text == "Finalizing updates...");
message("Running %pretrans scriptlet: package...");
pre_ok=(message_sprite.image.text == "Preparing updates...");
message("Running pre-transaction scriptlet: package...");
legacy_pre_ok=(message_sprite.image.text == "Preparing updates...");
message("Error in %posttrans scriptlet: package");
error_ok=(message_sprite.image.text == "Error in %posttrans scriptlet: package");
message("[1/3] Upgrading package...");
progress_ok=(message_sprite.image.text == "[1/3] Upgrading package...");
loaded_before_refresh=loads;
progress(5, 0);
for(tick=0;tick<60;tick++) refresh();
line_center=logo.y+logo.image.height/2;
refresh();
mark_center=logo.y+logo.image.height/2;
desktop_width=logo.image.width;
progress(7, 0.1);
catch_up=frame;
progress(6, 0.2);
no_rewind=frame;
progress(8, 0.25);
three_seconds=frame;
password("Unlock",3);
password_ok=(logo.opacity==0 && answer_sprite.image.text=="***" && answer_sprite.opacity==1);
for(tick=0;tick<150;tick++) refresh();
normal();
normal_ok=(logo.opacity==1 && answer_sprite.opacity==0 && prompt_sprite.opacity==0);
held_frame=last_frame;
screen_width=1920; screen_height=1080; refresh();
result_x=logo.x; result_y=logo.y;
screen_width=400; screen_height=800; refresh();
narrow_width=logo.image.width;
screen_width=320; screen_height=240; refresh();
small_x=logo.x; small_y=logo.y; small_width=logo.image.width;
'''
        operation = lib.script_parse_string(source.encode(), b'infinityos-test')
        self.assertTrue(operation)
        try:
            result = lib.script_execute(state, operation)
            lib.script_obj_unref(result.object)
            self.assertEqual(result.type, 0)
            for key, expected in dict(post_ok=1, legacy_post_ok=1, pre_ok=1, legacy_pre_ok=1,
                                      error_ok=1, progress_ok=1, loaded_before_refresh=180, loads=180,
                                      catch_up=120, no_rewind=120, three_seconds=179,
                                      refresh_rate=60, frame=179, held_frame=179, password_ok=1, normal_ok=1,
                                      line_center=384, mark_center=384, desktop_width=410, narrow_width=300,
                                      result_x=680, result_y=444, small_x=78,
                                      small_y=92, small_width=164).items():
                with self.subTest(key=key):
                    self.assertAlmostEqual(lib.script_obj_hash_get_number(state.contents.global_, key.encode()), expected)
        finally:
            # Global functions reference the script and its native libraries.
            lib.script_state_destroy(state)
            lib.script_lib_math_destroy(math)
            lib.script_lib_string_destroy(strings)
            lib.script_parse_op_free(operation)
