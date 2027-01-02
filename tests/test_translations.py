"""Keep first-party message catalogs in step with Chroma's language menu."""
import ast
import importlib.util
import json
from pathlib import Path
import re
import runpy
import shutil
import string
import subprocess
import sys
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
CHROMA = ROOT / 'installer/beta'
SETUP, CONFIG, UPDATER = (ROOT / 'packages' / name / 'root/usr/share/infinityos'
                          for name in ('infinity-setup', 'infinity-config', 'infinity-updater'))
LOCALES = runpy.run_path(str(CHROMA / 'locale_data.py'))['LANGUAGES']
CODES = {code if code == 'pt_BR' else code.split('_')[0] for code, *_ in LOCALES.values()} - {'en'}


def polish_keys(path):
    tree = ast.parse(path.read_text())
    return next(set(ast.literal_eval(node.value)) for node in tree.body
                if isinstance(node, ast.Assign) and node.targets[0].id == 'POLISH')


def fields(text):
    return sorted((name, spec, conv) for _, name, spec, conv in string.Formatter().parse(text)
                  if name is not None)


class Translations(unittest.TestCase):
    def check_message(self, source, value):
        self.assertTrue(value.strip(), source)
        self.assertEqual(fields(source), fields(value), (source, value))
        self.assertEqual(source.count('%s'), value.count('%s'), source)
        self.assertEqual(source.endswith('\n'), value.endswith('\n'), source)
        for extension in re.findall(r'\[[^\]]+@[^\]]+\]', source):
            self.assertIn(extension, value)
        if '<' in source:
            original = ElementTree.fromstring(f'<root>{source}</root>')
            translated = ElementTree.fromstring(f'<root>{value}</root>')
            self.assertEqual([(n.tag, n.attrib) for n in original.iter()],
                             [(n.tag, n.attrib) for n in translated.iter()], source)
            self.assertEqual([n.text for n in original.iter('tt')],
                             [n.text for n in translated.iter('tt')], source)

    def test_application_messages(self):
        for directory, modules in (
            (SETUP / 'setup-locales', [SETUP / 'launcher_i18n.py', SETUP / 'welcome/welcome_i18n.py']),
            (CONFIG / 'config-locales', list(CONFIG.glob('config_*_i18n.py'))),
            (UPDATER / 'updater/locales', [UPDATER / 'updater/i18n.py']),
        ):
            keys = set().union(*(polish_keys(module) for module in modules))
            for code in CODES - {'pl'}:
                with self.subTest(package=directory, language=code):
                    catalog = json.loads((directory / f'{code}.json').read_text())
                    self.assertEqual(keys, set(catalog))
                    for key, text in catalog.items():
                        self.check_message(key, text)

    def test_language_priority_and_fallback(self):
        spec = importlib.util.spec_from_file_location('launcher_i18n', SETUP / 'launcher_i18n.py')
        app = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(app)
        with patch.dict(sys.modules, launcher_i18n=app), patch.object(sys, 'path', sys.path.copy()):
            updater = runpy.run_path(str(UPDATER / 'updater/i18n.py'))
            config = runpy.run_path(str(CONFIG / 'config_security_i18n.py'))
        for code, *_ in LOCALES.values():
            with self.subTest(code=code), patch.dict('os.environ', LANGUAGE=f'{code}.UTF-8:en'):
                self.assertIn('21', updater['update_count'](21))
                self.assertEqual(app.tr('Unknown message'), 'Unknown message')
                for tr, key in [(app.tr, 'Apply'), (config['tr'], 'Delete permanently?'),
                                (updater['tr'], 'No internet connection')]:
                    self.assertEqual(tr(key) == key, code.startswith('en_'), (key, code))
        with patch.dict('os.environ', LANGUAGE='zz:pt-BR.UTF-8@variant:pt:en'):
            self.assertEqual(app.language(), 'pt_BR')
            self.assertEqual(app.tr('Back'), 'Voltar')
        self.assertEqual(app.language(['pt_PT']), 'pt')
        self.assertEqual(app.language(['en_GB', 'pl']), 'en')
        self.assertEqual(app.language(['C.UTF-8', 'de']), 'en')
        self.assertEqual(app.language(['xx', 'fr_CA']), 'fr')
        self.assertEqual(app.language(['xx']), 'en')

    def test_installer_defaults(self):
        initial = runpy.run_path(str(CHROMA / 'locale_data.py'))['initial_language']
        for name, (code, *_) in LOCALES.items():
            self.assertEqual(initial([code + '.UTF-8', 'en']), name)
        self.assertEqual(initial(['pt']), 'Português')
        self.assertEqual(initial(['fr_CA']), 'Français')
        self.assertEqual(initial(['xx', 'C']), 'English (US)')

    def test_desktop_entries_and_authorization_prompts(self):
        for directory in (CHROMA, ROOT / 'packages', ROOT / 'root'):
            for path in directory.rglob('*.desktop'):
                for section in re.split(r'^\[.+\]$', path.read_text(), flags=re.M):
                    for key in ('Name', 'GenericName', 'Comment', 'Keywords'):
                        values = dict(re.findall(rf'^{key}\[([\w@-]+)\]=(.+)$', section, re.M))
                        original = re.search(rf'^{key}=(.+)$', section, re.M)
                        if values and original and any(v != original[1] for v in values.values()):
                            self.assertFalse(CODES - values.keys(), (path, key, CODES - values.keys()))
                            if key == 'Keywords':
                                self.assertTrue(all(values[c].endswith(';') for c in CODES), path)
        for path in (ROOT / 'root/usr/share/polkit-1/actions').glob('org.infinityos.*.policy'):
            for action in ElementTree.parse(path).findall('action'):
                for tag in ('message', 'description'):
                    languages = {node.get('{http://www.w3.org/XML/1998/namespace}lang')
                                 for node in action.findall(tag) if node.text and node.text.strip()}
                    self.assertFalse(CODES - languages, (path, tag, CODES - languages))

    def test_installer_labels_and_slides(self):
        keys = set()
        for filename in ['ui.py', 'disk_view.py', 'profile_view.py', 'pad.py', 'slides.py']:
            for node in ast.walk(ast.parse((CHROMA / filename).read_text())):
                if isinstance(node, ast.Call) and ast.unparse(node.func).split('.')[-1] in ('t', 'tr'):
                    if node.args and isinstance(node.args[0], ast.Constant):
                        keys.add(node.args[0].value)
                if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == 'STORIES':
                    for english, _ in ast.literal_eval(node.value):
                        keys.update(english)
        for code in CODES:
            catalog = json.loads((CHROMA / 'locales' / f'{code}.json').read_text())
            if code != 'pl':
                self.assertFalse(keys - catalog.keys(), (code, keys - catalog.keys()))
            self.assertIn('Storage changed. Restart the live session.', catalog)
            for key, text in catalog.items():
                self.check_message(key, text)

    def test_extension_catalogs(self):
        for domain in (ROOT / 'packages').glob('*/po/*'):
            if not domain.is_dir():
                continue
            keys = None
            for code in sorted(CODES):
                path = domain / f'{code}.po'
                with self.subTest(path=path):
                    if shutil.which('msgfmt'):
                        subprocess.run(['msgfmt', '--check-format', '-o', '/dev/null', path], check=True)
                    entries = re.findall(r'^msgid (".+")\nmsgstr (".+")$', path.read_text(), re.M)
                    self.assertTrue(entries)
                    messages = {json.loads(k): json.loads(v) for k, v in entries}
                    if keys is None:
                        keys = set(messages)
                    self.assertEqual(keys, set(messages))
                    for key, text in messages.items():
                        self.check_message(key, text)
