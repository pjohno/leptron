# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Phase 2g.2: app artwork rendered by the bundled APK reader, generated
Steam covers, and Steam artwork that never replaces someone else's files."""
import json
import os
from pathlib import Path
import subprocess
import zipfile
import zlib
from unittest import mock

from steam_home import SteamHome
from support import ROOT, HomeTestCase, built_helper, png_pixels

FIXTURES = ROOT / "tests/fixtures/artwork"
SIZES = {"icon.png": (512, 512), "logo.png": (400, 400), "portrait.png": (600, 900),
         "horizontal.png": (920, 430), "hero.png": (1920, 620)}


def close(colour, expected, tolerance=12):
    return all(abs(a - b) <= tolerance for a, b in zip(colour, expected))


class Extractor(HomeTestCase):
    def render(self, apk, *extra):
        out = self.work / ("out-" + Path(apk).stem)
        out.mkdir()
        result = subprocess.run([str(built_helper()), "--artwork", str(out), *map(str, extra), str(apk)],
                                capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        images = {}
        for name, size in SIZES.items():
            width, height, rows = png_pixels(out / name)
            self.assertEqual((width, height), size, name)
            images[name] = rows
        return report, images

    def replaced(self, apk, name, data):
        """A copy of APK with entry NAME replaced by DATA."""
        copy = self.work / ("changed-" + Path(apk).name)
        with zipfile.ZipFile(str(apk)) as source, zipfile.ZipFile(str(copy), "w") as out:
            for info in source.infolist():
                out.writestr(info, data if info.filename == name else source.read(info))
        return copy

    def test_bitmap_icons_use_the_densest_image(self):
        report, images = self.render(FIXTURES / "png.apk")
        self.assertEqual((report["icon"], report["icon_type"]), ("res/mipmap-xxxhdpi-v4/ic.png", "bitmap"))
        self.assertEqual(report["colors"][0], "#2050d0")
        icon = images["icon.png"]
        self.assertEqual(icon[5][5][3], 0, "the transparent border stays transparent")
        self.assertTrue(close(icon[256][256], (0x20, 0x50, 0xd0, 255)))
        self.assertTrue(close(images["portrait.png"][450][300], (0x20, 0x50, 0xd0, 255)), "icon centred")
        self.assertEqual(images["portrait.png"][0][0][3], 255, "covers are opaque")
        report, images = self.render(FIXTURES / "webp.apk")
        self.assertEqual((report["icon"], report["icon_type"]), ("res/drawable-xxhdpi-v4/ic.webp", "bitmap"))
        self.assertTrue(close(images["icon.png"][256][256], (0x20, 0xa0, 0x40, 255)))
        self.assertEqual(images["icon.png"][10][10][3], 0)

    def test_adaptive_vector_icons_and_tv_banners(self):
        report, images = self.render(FIXTURES / "adaptive.apk")
        self.assertEqual((report["icon"], report["icon_type"]), ("res/mipmap-anydpi-v26/ic.xml", "adaptive"))
        self.assertEqual(report["banner"], "res/drawable-xhdpi-v4/banner.png")
        icon = images["icon.png"]
        self.assertEqual(icon[0][0][3], 0, "masked to a rounded square")
        self.assertTrue(close(icon[256][20], (0xff, 0xcc, 0x00, 255)), "background layer")
        self.assertTrue(close(icon[300][200], (0x60, 0x20, 0xa0, 255)), "vector foreground")
        # The clipped, rotated gradient bar fades from white at its end.
        bar = [icon[y][x] for x, y in ((300, 210), (420, 90))]
        self.assertGreater(sum(bar[1][:3]), sum(bar[0][:3]) + 60)
        self.assertTrue(close(images["horizontal.png"][215][460], (0x20, 0xc0, 0xc0, 255)), "the banner")

    def test_unsupported_drawables_fall_back_to_the_next_candidate(self):
        report, images = self.render(FIXTURES / "fallback.apk")
        self.assertEqual((report["icon"], report["icon_type"]), ("res/drawable/shapes.xml", "drawable"))
        notes = " ".join(report["notes"])
        self.assertIn("<level-list>", notes)
        self.assertIn("nesting is too deep", notes)
        self.assertTrue(close(images["icon.png"][256][256], (0xf0, 0xf0, 0xf0, 255)), "the oval")
        self.assertTrue(close(images["icon.png"][40][256], (0x20, 0x40, 0x60, 255)), "the rectangle")

    def test_an_app_without_an_icon_gets_a_plain_one(self):
        first, images = self.render(FIXTURES / "noicon.apk")
        self.assertEqual((first["icon"], first["icon_type"]), (None, "generic"))
        self.assertEqual(images["icon.png"][0][0][3], 0)
        self.assertEqual(images["icon.png"][256][256][3], 255)
        again, _ = self.render(self.replaced(FIXTURES / "noicon.apk", "unused", b""))
        self.assertEqual(again["colors"], first["colors"], "colours come from the package name")

    def test_hostile_images_and_drawables_are_refused(self):
        header = b"IHDR" + (100000).to_bytes(4, "big") * 2 + b"\x08\x06\x00\x00\x00"
        huge = b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0d" + header + zlib.crc32(header).to_bytes(4, "big")
        report, _ = self.render(self.replaced(FIXTURES / "png.apk", "res/mipmap-xxxhdpi-v4/ic.png", huge))
        self.assertEqual(report["icon_type"], "generic")
        self.assertIn("outside the limits", " ".join(report["notes"]))
        broken = self.replaced(FIXTURES / "adaptive.apk", "res/mipmap-anydpi-v26/ic.xml", b"\x03\x00garbage")
        report, images = self.render(broken)
        self.assertEqual((report["icon"], report["icon_type"]), ("res/mipmap-xxxhdpi-v4/ic.png", "bitmap"))
        self.assertTrue(close(images["icon.png"][256][256], (0xd0, 0x20, 0x20, 255)), "the pre-adaptive icon")
        not_an_apk = self.work / "not.apk"
        not_an_apk.write_bytes(b"not a zip")
        out = self.work / "none"
        out.mkdir()
        result = subprocess.run([str(built_helper()), "--artwork", str(out), str(not_an_apk)],
                                capture_output=True, text=True, timeout=60)
        self.assertNotEqual(result.returncode, 0)

    def test_display_title(self):
        from leptron.artwork_text import display_title
        self.assertEqual(display_title(None), "")
        self.assertEqual(display_title("  Vampire   Survivors "), "Vampire\nSurvivors")
        self.assertEqual(display_title("Tanks of Freedom"), "Tanks of\nFreedom")
        self.assertEqual(display_title("12345678901234567890"), "12345678901234567890")
        self.assertEqual(display_title("123456789012345678901"), "12345678901234567...")
        self.assertEqual(display_title("A Very Long Game Title"), "A Very Long\nGame...")

    def test_oversized_asset_pack_is_skipped_but_base_limit_still_applies(self):
        from leptron import artwork
        apkm = self.work / "game.apkm"
        with zipfile.ZipFile(apkm, "w", compression=zipfile.ZIP_DEFLATED) as out:
            out.write(FIXTURES / "adaptive.apk", "base.apk")
            out.writestr("split_UnityDataAssetPack.apk", bytes(8193))
            out.write(FIXTURES / "png.apk", "split_config.xxxhdpi.apk")
        with mock.patch.object(artwork, "MAX_SPLIT_APK", 8192):
            base, splits = artwork.unpack_apkm(apkm, self.work / "in")
            self.assertEqual(base.read_bytes(), (FIXTURES / "adaptive.apk").read_bytes())
            self.assertEqual([p.read_bytes() for p in splits], [(FIXTURES / "png.apk").read_bytes()])
        with mock.patch.object(artwork, "MAX_SPLIT_APK", 4096):
            with self.assertRaisesRegex(artwork.ArtworkError, "base.apk .*too large"):
                artwork.unpack_apkm(apkm, self.work / "limited")

    def named(self, apk):
        from leptron import artwork
        with mock.patch.dict(os.environ, {"XDG_CACHE_HOME": str(self.home / ".cache")}), \
                mock.patch("leptron.artwork.helper", built_helper):
            plain, _ = artwork.render(FIXTURES / apk)
            named, report = artwork.render(FIXTURES / apk, title="Example Game")
        self.assertNotEqual(plain, named)
        if any("Pango/Cairo unavailable" in note for note in report["notes"]):
            self.skipTest("Pango/Cairo unavailable")
        return plain, named, report

    def test_named_artwork_keeps_the_original_icon_and_the_apps_own_banner(self):
        from leptron import artwork
        plain, named, report = self.named("adaptive.apk")
        self.assertTrue(report["banner"])
        for file in ("icon.png", "horizontal.png"):
            self.assertEqual((plain / file).read_bytes(), (named / file).read_bytes())
        self.assertEqual(artwork.png_size(named / "portrait.png"), (600, 900))
        self.assertNotEqual((plain / "portrait.png").read_bytes(), (named / "portrait.png").read_bytes())
        width, height, rows = png_pixels(named / "logo.png")
        self.assertGreater(width, 400)
        self.assertEqual(height, 400)
        self.assertTrue(any((255, 255, 255, 255) in row[400:] for row in rows))
        self.assertEqual([row[:400] for row in rows], png_pixels(plain / "logo.png")[2])

    def test_the_wide_cover_and_hero_show_the_phone(self):
        plain, named, report = self.named("png.apk")
        self.assertFalse(report["banner"])
        for file, size, left in (("horizontal.png", (920, 430), 540), ("hero.png", (1920, 620), 600)):
            width, height, rows = png_pixels(named / file)
            before = png_pixels(plain / file)[2]
            self.assertEqual((width, height), size)
            self.assertNotEqual([row[left:] for row in rows], [row[left:] for row in before])
            if file == "hero.png":  # Steam puts the logo, with the name, on the left
                self.assertEqual([row[:left] for row in rows], [row[:left] for row in before])
            else:
                self.assertTrue(any((255, 255, 255, 255) in row[240:540] for row in rows), "the name")
                self.assertTrue(close(rows[5][5], before[5][5]), "the same background")

    def test_the_monitor_runs_the_app(self):
        """A tile fills the screen; a loose shape stands on the lit one."""
        import ctypes
        from contextlib import ExitStack
        from leptron import artwork_phone as phone
        try:
            lib = ctypes.CDLL("libpangocairo-1.0.so.0")
        except OSError:
            self.skipTest("no Pango/Cairo")
        red = (255, 0, 0, 255)
        for name, box, filled, corner in (("tile", (8, 0, 48, 64), 1, red), ("bar", (28, 0, 8, 64), 1, red),
                                          ("cross", (0, 0, 64, 64), .23, (0, 0, 0, 0))):
            with self.subTest(name), ExitStack() as stack:
                cairo = phone.Cairo(lib, stack)
                icon, out = cairo.new(64, 64), cairo.new(1920, 620)
                cr = cairo.context(icon)
                cairo("set_source_rgba", cr, 1.0, 0.0, 0.0, 1.0)
                for part in ((0, 28, 64, 8), (28, 0, 8, 64)) if name == "cross" else (box,):
                    cairo("rectangle", cr, *map(float, part))
                cairo("fill", cr)
                found = cairo.bounds(icon)
                self.assertEqual(found[:4], box)
                self.assertAlmostEqual(found[4], filled, 2)
                phone.run(cairo, cairo.context(out), icon)
                cairo.save(out, self.work / "monitor.png")
                rows = png_pixels(self.work / "monitor.png")[2]
                self.assertEqual(rows[328][948], red)
                self.assertEqual(rows[230][825], corner)
                self.assertEqual(rows[328][790], (0, 0, 0, 0), "nothing beside the screen")

    def test_python_rendering_is_cached_and_reads_apkm(self):
        from leptron import artwork
        cache = self.home / ".cache"
        with mock.patch.dict(os.environ, {"XDG_CACHE_HOME": str(cache)}), \
                mock.patch("leptron.artwork.helper", built_helper):
            folder, report = artwork.render(FIXTURES / "webp.apk")
            self.assertEqual(report["icon_type"], "bitmap")
            stamp = (folder / "icon.png").stat().st_mtime_ns
            again, _ = artwork.render(FIXTURES / "webp.apk")
            self.assertEqual((again, (again / "icon.png").stat().st_mtime_ns), (folder, stamp))
            apkm = self.work / "app.apkm"
            with zipfile.ZipFile(str(apkm), "w") as out:
                out.write(str(FIXTURES / "adaptive.apk"), "base.apk")
                out.write(str(FIXTURES / "png.apk"), "split_config.xxxhdpi.apk")
            folder, report = artwork.render(apkm)
            self.assertEqual(report["icon_type"], "adaptive")
            self.assertEqual(folder.parent, cache / "leptron/artwork")


class SteamArtwork(SteamHome):
    payload = (FIXTURES / "adaptive.apk").read_bytes()

    def setUp(self):
        super().setUp()
        patcher = mock.patch("leptron.artwork.helper", built_helper)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.grid = self.user / "config/grid"
        self.prefer("0.5.0-dev.41")

    def appid(self):
        from leptron import steam_shortcuts as shortcuts
        return shortcuts.appid(self.apk, "Example Game")

    def shortcut_icon(self):
        from leptron import steam_shortcuts as shortcuts
        entries = shortcuts.shortcuts_of(self.user)[2]
        return next(entry for entry in entries.values() if entry.get("appid") == self.appid())["icon"]

    def test_steam_add_writes_generated_artwork_and_the_icon(self):
        code, out, err = self.main("steam", "add", "com.example.game")
        self.assertEqual(code, 0, err)
        self.assertIn("Added artwork: portrait, horizontal, hero, logo, icon.", out)
        appid = self.appid()
        names = sorted(path.name for path in self.grid.iterdir())
        self.assertEqual(names, sorted("{}{}.png".format(appid, s) for s in ("p", "", "_hero", "_logo", "_icon")))
        self.assertEqual(self.shortcut_icon(), str(self.grid / "{}_icon.png".format(appid)))
        record = json.loads((self.home / ".local/share/leptron/steam-artwork.json").read_text())
        self.assertEqual(sorted(record["{}:{}".format(os.path.realpath(str(self.user)), appid)]),
                         ["hero", "horizontal", "icon", "logo", "portrait"])

    def test_artwork_someone_else_made_is_kept(self):
        self.grid.mkdir(parents=True)
        theirs = self.grid / "{}p.jpg".format(self.appid())
        theirs.write_bytes(b"\xff\xd8\xff their cover")
        code, out, err = self.main("steam", "add", "com.example.game")
        self.assertEqual(code, 0, err)
        self.assertIn("Added artwork: horizontal, hero, logo, icon.", out)
        self.assertIn("Kept artwork that Leptron did not make: " + str(theirs), out)
        self.assertEqual(theirs.read_bytes(), b"\xff\xd8\xff their cover")
        self.assertFalse((self.grid / "{}p.png".format(self.appid())).exists())
        # A file of Leptron's that was edited since is no longer Leptron's.
        hero = self.grid / "{}_hero.png".format(self.appid())
        hero.write_bytes(hero.read_bytes() + b"edited")
        code, out, err = self.main("steam", "remove", "com.example.game")
        self.assertEqual(code, 0, err)
        self.assertIn("Removed the artwork Leptron added (3 files).", out)
        self.assertEqual(sorted(path.name for path in self.grid.iterdir()), sorted([theirs.name, hero.name]))

    def test_own_images_and_renewing(self):
        self.main("steam", "add", "com.example.game", "--no-artwork")
        self.assertFalse(self.grid.exists())
        self.assertEqual(self.shortcut_icon(), "")
        cover = self.work / "cover.png"
        cover.write_bytes((FIXTURES / "src/webp-source.png").read_bytes())
        code, out, err = self.main("steam", "artwork", "com.example.game", "--artwork", "portrait=" + str(cover))
        self.assertEqual(code, 0, err)
        self.assertIn("Added artwork for \"Example Game\" (Steam account ID 12345678): portrait, horizontal, hero, "
                      "logo, icon.", out)
        self.assertEqual((self.grid / "{}p.png".format(self.appid())).read_bytes(), cover.read_bytes())
        self.assertEqual(self.shortcut_icon(), str(self.grid / "{}_icon.png".format(self.appid())))
        code, out, err = self.main("steam", "artwork", "com.example.game", "--artwork", "portrait=" + str(cover))
        self.assertIn("is up to date", out)
        # Renewing keeps the person's own image.
        code, out, err = self.main("steam", "artwork", "com.example.game", "--refresh")
        self.assertEqual(code, 0, err)
        self.assertIn("is up to date", out)
        self.assertEqual((self.grid / "{}p.png".format(self.appid())).read_bytes(), cover.read_bytes())
        code, out, err = self.main("steam", "artwork", "com.example.game", "--artwork", "logo=" + str(self.work))
        self.assertEqual(code, 3)
        self.assertIn("Not a file", err)

    def test_artwork_waits_for_steam_to_close(self):
        self.main("steam", "add", "com.example.game", "--no-artwork")
        self.steam_running()
        code, out, err = self.main("steam", "artwork", "com.example.game")
        self.assertEqual(code, 3)
        self.assertIn("Steam is running", err)
        self.assertFalse(self.grid.exists())
        code, out, err = self.main("steam", "artwork", "com.example.game", "--dry-run")
        self.assertEqual(code, 0, err)
        self.assertIn("Would add artwork", out)
        self.assertFalse(self.grid.exists())
