# HackOn Photo & Video DeDupe
# Copyright (C) 2026 HackOn Systems
#
# This file is part of HackOn Photo & Video DeDupe, licensed under the GNU Affero
# General Public License v3.0 or later. It comes with NO WARRANTY, to the extent
# permitted by law. See the LICENSE file or <https://www.gnu.org/licenses/>.

"""Tests for settings.py role helpers and the one-time role migration.

All on crafted dicts; the live settings.json and the password vault are never
touched (these functions read only the dict and the provider registry)."""
import unittest
import settings


class TestProviderConfigured(unittest.TestCase):
    def test_media_server_needs_url_and_secret_only(self):
        self.assertTrue(settings.provider_configured({"plex": {"url": "u", "token": "t"}}, "plex"))
        self.assertFalse(settings.provider_configured({"plex": {"url": "u", "token": ""}}, "plex"))
        self.assertTrue(settings.provider_configured(
            {"jellyfin": {"url": "u", "api_key": "k"}}, "jellyfin"))

    def test_library_manager_also_needs_a_mapped_folder(self):
        self.assertFalse(settings.provider_configured(
            {"radarr": {"url": "u", "api_key": "k", "path_map": {}}}, "radarr"))
        self.assertTrue(settings.provider_configured(
            {"radarr": {"url": "u", "api_key": "k", "path_map": {"/a": "/b"}}}, "radarr"))
        self.assertFalse(settings.provider_configured(
            {"radarr": {"url": "u", "api_key": "", "path_map": {"/a": "/b"}}}, "radarr"))


class TestInferRoles(unittest.TestCase):
    def test_picks_configured_provider_per_role(self):
        s = {
            "roles": {"media_server": "", "movies": "", "tv": ""},
            "plex": {"url": "u", "token": "t"},
            "radarr": {"url": "u", "api_key": "k", "path_map": {"/a": "/b"}},
            "sonarr": {"url": "", "api_key": "", "path_map": {}},   # not configured
        }
        settings._infer_roles(s)
        self.assertEqual(s["roles"]["media_server"], "plex")
        self.assertEqual(s["roles"]["movies"], "radarr")
        self.assertEqual(s["roles"]["tv"], "")

    def test_does_not_override_existing_choice(self):
        s = {
            "roles": {"media_server": "jellyfin", "movies": "", "tv": ""},
            "plex": {"url": "u", "token": "t"},
        }
        settings._infer_roles(s)
        self.assertEqual(s["roles"]["media_server"], "jellyfin")


class TestRoleAccessors(unittest.TestCase):
    def test_active_type_and_role_config(self):
        s = {"roles": {"movies": "radarr"}, "radarr": {"url": "u"}}
        self.assertEqual(settings.active_type(s, "movies"), "radarr")
        self.assertEqual(settings.role_config(s, "movies"), ("radarr", {"url": "u"}))

    def test_unset_role_is_empty(self):
        self.assertEqual(settings.active_type({"roles": {}}, "tv"), "")
        self.assertEqual(settings.role_config({"roles": {}}, "tv"), ("", None))


class TestWhisparrSettings(unittest.TestCase):
    def test_defaults_include_adult_role_and_whisparr_block(self):
        self.assertIn("adult", settings.DEFAULTS["roles"])
        self.assertIn("whisparr", settings.SERVICES)
        self.assertIn("whisparr", settings.DEFAULTS)
        self.assertEqual(settings.DEFAULTS["whisparr"]["url"], "")
        self.assertIn(("whisparr", "api_key"), settings.SECRETS)

    def test_whisparr_needs_a_mapped_folder(self):
        self.assertFalse(settings.provider_configured(
            {"whisparr": {"url": "u", "api_key": "k", "path_map": {}}}, "whisparr"))
        self.assertTrue(settings.provider_configured(
            {"whisparr": {"url": "u", "api_key": "k", "path_map": {"/a": "/b"}}}, "whisparr"))

    def test_infer_roles_picks_whisparr_for_adult(self):
        s = {
            "roles": {r: "" for r in ("media_server", "movies", "tv", "adult")},
            "whisparr": {"url": "u", "api_key": "k", "path_map": {"/a": "/b"}},
        }
        settings._infer_roles(s)
        self.assertEqual(s["roles"]["adult"], "whisparr")


class TestLidarrSettings(unittest.TestCase):
    def test_defaults_include_music_role_and_lidarr_block(self):
        self.assertIn("music", settings.DEFAULTS["roles"])
        self.assertIn("lidarr", settings.SERVICES)
        self.assertIn("lidarr", settings.DEFAULTS)
        self.assertEqual(settings.DEFAULTS["lidarr"]["url"], "")
        self.assertIn(("lidarr", "api_key"), settings.SECRETS)

    def test_lidarr_needs_a_mapped_folder(self):
        self.assertFalse(settings.provider_configured(
            {"lidarr": {"url": "u", "api_key": "k", "path_map": {}}}, "lidarr"))
        self.assertTrue(settings.provider_configured(
            {"lidarr": {"url": "u", "api_key": "k", "path_map": {"/a": "/b"}}}, "lidarr"))

    def test_infer_roles_picks_lidarr_for_music(self):
        s = {
            "roles": {r: "" for r in ("media_server", "movies", "tv", "adult", "music")},
            "lidarr": {"url": "u", "api_key": "k", "path_map": {"/a": "/b"}},
        }
        settings._infer_roles(s)
        self.assertEqual(s["roles"]["music"], "lidarr")


if __name__ == "__main__":
    unittest.main()
