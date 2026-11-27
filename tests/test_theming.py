# HackOn Photo & Video DeDupe
# Copyright (C) 2026 HackOn Systems
#
# This file is part of HackOn Photo & Video DeDupe, licensed under the GNU Affero
# General Public License v3.0 or later. It comes with NO WARRANTY, to the extent
# permitted by law. See the LICENSE file or <https://www.gnu.org/licenses/>.

"""Tests for the "lock to one colour" setting (theming.py) and its settings wiring."""
import unittest

import settings
import theming


class TestCleanHex(unittest.TestCase):
    def test_accepts_and_normalises(self):
        self.assertEqual(theming.clean_hex("#abc"), "#aabbcc")
        self.assertEqual(theming.clean_hex("abc"), "#aabbcc")
        self.assertEqual(theming.clean_hex("#AABBCC"), "#aabbcc")
        self.assertEqual(theming.clean_hex("  aabbcc "), "#aabbcc")

    def test_rejects_junk(self):
        for bad in ("#12", "purple", "", "#gggggg", None, 123, "#1234567"):
            self.assertEqual(theming.clean_hex(bad), "")


class TestPalette(unittest.TestCase):
    def test_derives_six_variables(self):
        pal = theming.palette_from_hex("#55aaff")
        self.assertEqual(pal["phos"], "#55aaff")
        self.assertEqual(pal["rgb"], "85, 170, 255")
        # dim/dark/bg scale down from the phosphor colour
        self.assertEqual(pal["dim"], "#35699e")
        self.assertEqual(pal["dark"], "#122436")
        self.assertEqual(pal["bg"], "#080f17")
        # commands flip to green on any non-green theme, custom included
        self.assertEqual(pal["amber"], "#33ff66")

    def test_bad_colour_returns_none(self):
        self.assertIsNone(theming.palette_from_hex("nope"))

    def test_css_vars_round_trips_into_a_declaration(self):
        css = theming.css_vars(theming.palette_from_hex("#55aaff"))
        for token in ("--phos:#55aaff", "--rgb:85, 170, 255", "--amber:#33ff66"):
            self.assertIn(token, css)


class TestResolveLock(unittest.TestCase):
    def test_preset_reuses_body_class(self):
        r = theming.resolve_lock({"enabled": True, "mode": "pink", "custom": ""})
        self.assertEqual(r["class"], "pink")
        self.assertEqual(r["custom_css"], "")

    def test_green_has_no_class(self):
        r = theming.resolve_lock({"enabled": True, "mode": "green", "custom": ""})
        self.assertEqual(r["class"], "")

    def test_custom_produces_customtheme_and_css(self):
        r = theming.resolve_lock({"enabled": True, "mode": "custom", "custom": "55aaff"})
        self.assertEqual(r["class"], "customtheme")
        self.assertEqual(r["custom_hex"], "#55aaff")
        self.assertIn("--phos:#55aaff", r["custom_css"])

    def test_unusable_custom_falls_back_to_green(self):
        r = theming.resolve_lock({"enabled": True, "mode": "custom", "custom": "zzz"})
        self.assertEqual(r["mode"], "green")
        self.assertEqual(r["class"], "")
        self.assertEqual(r["custom_css"], "")

    def test_unknown_mode_falls_back(self):
        r = theming.resolve_lock({"enabled": True, "mode": "bogus", "custom": ""})
        self.assertEqual(r["mode"], "green")

    def test_disabled_still_resolves_its_stored_mode(self):
        r = theming.resolve_lock({"enabled": False, "mode": "indigo", "custom": ""})
        self.assertFalse(r["enabled"])
        self.assertEqual(r["class"], "indigo")   # ready to re-enable without re-picking

    def test_missing_or_nondict_is_safe(self):
        for bad in ({}, None, "nope", 5):
            r = theming.resolve_lock(bad)
            self.assertFalse(r["enabled"])
            self.assertEqual(r["class"], "")


class TestValidThemeLock(unittest.TestCase):
    def test_good_blocks(self):
        self.assertTrue(theming.valid_theme_lock({"enabled": True, "mode": "custom", "custom": "#fff"}))
        self.assertTrue(theming.valid_theme_lock({"mode": "custom", "custom": ""}))
        self.assertTrue(theming.valid_theme_lock({}))

    def test_bad_blocks(self):
        self.assertFalse(theming.valid_theme_lock({"mode": "nope"}))
        self.assertFalse(theming.valid_theme_lock({"enabled": "yes"}))
        self.assertFalse(theming.valid_theme_lock({"custom": "zzz"}))
        self.assertFalse(theming.valid_theme_lock("nope"))


class TestSettingsWiring(unittest.TestCase):
    def test_default_is_present_and_off(self):
        self.assertEqual(settings.DEFAULTS["theme_lock"],
                         {"enabled": False, "mode": "green", "custom": ""})

    def test_valid_settings_checks_theme_lock(self):
        self.assertTrue(settings.valid_settings(
            {"shortcuts": [], "theme_lock": {"enabled": True, "mode": "custom", "custom": "#abc"}}))
        self.assertFalse(settings.valid_settings(
            {"shortcuts": [], "theme_lock": {"mode": "nope"}}))


if __name__ == "__main__":
    unittest.main()
