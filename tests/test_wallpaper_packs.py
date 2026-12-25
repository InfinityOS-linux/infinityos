import io
from pathlib import Path
import runpy
import struct
import tempfile
import unittest
from xml.etree import ElementTree


ROOT = Path(__file__).resolve().parents[1]
PACK = runpy.run_path(str(ROOT / "root/usr/libexec/infinityos-wallpaper-pack"))
ASSETS = ROOT / "assets/wallpaper-packs"


def jpeg_dimensions(path):
    with path.open("rb") as stream:
        if stream.read(2) != b"\xff\xd8":
            raise ValueError(path)
        while True:
            prefix, marker, size = struct.unpack(">BBH", stream.read(4))
            if prefix != 255 or size < 2:
                raise ValueError(path)
            if marker in (0xC0, 0xC1, 0xC2):
                height, width = struct.unpack(">xHH", stream.read(5))
                return width, height
            stream.seek(size - 2, 1)


class Wallpapers(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dest = Path(temp.name) / "wallpapers"

    def fetch(self, url, timeout):
        self.assertTrue(url.startswith(PACK["BASE"]))
        self.assertGreater(timeout, 0)
        return io.BytesIO((ASSETS / url.split("/")[-1]).read_bytes())

    def test_collections_match_release_checksums(self):
        for name in PACK["PACKS"]:
            PACK["install"](name, self.dest, self.fetch)
            PACK["install"](name, self.dest, lambda *a, **k: self.fail("unexpected download"))
        self.assertEqual(sorted(p.name for p in ASSETS.iterdir()), sorted(p.name for p in self.dest.iterdir()))
        for image in self.dest.iterdir():
            self.assertEqual(jpeg_dimensions(image), (3840, 2160))

    def test_bad_second_image_leaves_no_download(self):
        def damaged(url, timeout):
            if url.endswith("/umbra.jpg"):
                return io.BytesIO(b"broken")
            return self.fetch(url, timeout)

        with self.assertRaises(ValueError):
            PACK["install"]("planets", self.dest, damaged)
        self.assertEqual(list(self.dest.iterdir()), [])

    def test_preserve_local_changes(self):
        self.dest.mkdir()
        original = self.dest / "umbra.jpg"
        original.write_bytes(b"private")
        with self.assertRaises(ValueError):
            PACK["install"]("planets", self.dest, self.fetch)
        self.assertEqual(list(self.dest.iterdir()), [original])
        self.assertEqual(original.read_bytes(), b"private")

    def test_unknown_collection(self):
        with self.assertRaises(KeyError):
            PACK["install"]("../other", self.dest, self.fetch)
        self.assertFalse(self.dest.exists())

    def test_unique_catalog_pairs_and_4k_space_art(self):
        catalog = ElementTree.parse(ROOT / "root/usr/share/infinityos/background-catalog.xml")
        seen = set()
        for item in catalog.findall("wallpaper"):
            files = {item.findtext(tag) for tag in ("filename", "filename-dark")}
            self.assertTrue(seen.isdisjoint(files), files)
            seen.update(files)
            for name in files:
                image = ROOT / "root" / name.lstrip("/")
                self.assertTrue(image.is_file(), name)
                if image.name.startswith(("space-", "infinityos-orbits")):
                    self.assertEqual(jpeg_dimensions(image), (3840, 2160))
                if "-minimal-" in name or "-infinity-" in name:
                    svg = ElementTree.parse(image).getroot()
                    self.assertEqual((svg.get("width"), svg.get("height")), ("3840", "2160"))
        folder = ROOT / "root/usr/share/backgrounds/infinityos"
        self.assertEqual({Path(path).name for path in seen},
                         {p.name for p in folder.iterdir() if p.name != "infinityos-login.svg"})
