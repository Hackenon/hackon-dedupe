# HackOn Photo & Video DeDupe
# Copyright (C) 2026 HackOn Systems
#
# This file is part of HackOn Photo & Video DeDupe, licensed under the GNU Affero
# General Public License v3.0 or later. It comes with NO WARRANTY, to the extent
# permitted by law. See the LICENSE file or <https://www.gnu.org/licenses/>.

"""Tests for the API client parsers (pure logic only; no network)."""
import json
import unittest
from unittest import mock

import jellyfin
import arr
import netscan


class TestJellyfin(unittest.TestCase):
    def test_auth_header_is_modern_mediabrowser_token(self):
        h = jellyfin._auth_header("SECRET123")
        self.assertIn('Token="SECRET123"', h)
        self.assertIn("MediaBrowser", h)
        self.assertIn(jellyfin.PRODUCT, h)
        self.assertNotIn("X-Emby-Token", h)     # legacy header must not be used

    def test_normalize_url(self):
        self.assertEqual(jellyfin.normalize_url("192.168.1.10:8096"), "http://192.168.1.10:8096")
        self.assertEqual(jellyfin.normalize_url("http://host:8096/"), "http://host:8096")
        self.assertEqual(jellyfin.normalize_url("https://host"), "https://host")

    def test_parse_libraries_maps_and_filters(self):
        folders = [
            {"CollectionType": "movies", "Name": "Movies", "ItemId": "1",
             "Locations": ["/m", "", None]},
            {"CollectionType": "tvshows", "Name": "TV", "ItemId": "2", "Locations": ["/t"]},
            {"CollectionType": "homevideos", "Name": "Home", "Locations": ["/h"]},
            {"CollectionType": "music", "Name": "Music", "Locations": ["/mus"]},   # skipped
            {"CollectionType": None, "Name": "Weird"},                              # skipped
        ]
        libs = jellyfin._parse_libraries(folders)
        self.assertEqual([l["type"] for l in libs], ["Movies", "TV", "Photos"])
        self.assertEqual(libs[0]["key"], "1")
        self.assertEqual(libs[0]["folders"], ["/m"])          # blank/None dropped
        self.assertEqual(libs[2]["key"], "Home")              # falls back to Name

    def test_parse_libraries_empty(self):
        self.assertEqual(jellyfin._parse_libraries(None), [])
        self.assertEqual(jellyfin._parse_libraries([]), [])


class TestArr(unittest.TestCase):
    def test_normalize_url(self):
        self.assertEqual(arr.normalize_url("10.0.0.2:7878"), "http://10.0.0.2:7878")
        self.assertEqual(arr.normalize_url("http://x:7878/"), "http://x:7878")

    def test_status_requires_version(self):
        with mock.patch.object(arr, "call", return_value={"version": "5.2"}):
            self.assertEqual(arr.status("u", "k"), {"version": "5.2"})
        with mock.patch.object(arr, "call", return_value={}):
            with self.assertRaises(arr.ArrError):
                arr.status("u", "k")

    def test_root_folders_extracts_paths(self):
        with mock.patch.object(arr, "call", return_value=[{"path": "/a"}, {"path": "/b"}]):
            self.assertEqual(arr.root_folders("u", "k"), ["/a", "/b"])


class TestNetscanConfirmEmby(unittest.TestCase):
    def _confirm(self, payload):
        m = mock.MagicMock()
        m.return_value.__enter__.return_value.read.return_value = json.dumps(payload).encode()
        with mock.patch("netscan.urllib.request.urlopen", m):
            return netscan._confirm_emby("http://host:8096")

    def test_jellyfin_by_product(self):
        self.assertEqual(self._confirm({"ProductName": "Jellyfin Server", "Id": "abc", "Version": "10.9"}),
                         ("jellyfin", "Jellyfin", "abc"))

    def test_emby_by_product(self):
        self.assertEqual(self._confirm({"ProductName": "Emby Server", "Id": "xyz"}),
                         ("emby", "Emby", "xyz"))

    def test_jellyfin_by_heuristic(self):
        self.assertEqual(self._confirm({"Version": "10.9", "ServerName": "Home", "Id": "h1"}),
                         ("jellyfin", "Jellyfin", "h1"))

    def test_unknown_is_none(self):
        self.assertIsNone(self._confirm({"ProductName": "Plex Media Server"}))



class TestArrIds(unittest.TestCase):
    def test_only_present_identifiers_are_returned(self):
        from mediatools import arr_ids
        self.assertEqual(arr_ids({"imdbId": "tt0111161", "tmdbId": 278, "tvdbId": 0, "title": "x"}),
                         {"imdb": "tt0111161", "tmdb": 278})
        self.assertEqual(arr_ids({"foreignArtistId": "abc"}), {"musicbrainz": "abc"})
        self.assertEqual(arr_ids({}), {})


class TestIdLookup(unittest.TestCase):
    def setUp(self):
        from mediatools import id_index
        self.index = id_index([
            {"title": "Star Trek: Discovery", "year": 2017, "tvdbId": 328711},
            {"title": "Heat", "year": 1995, "imdbId": "tt0113277"},
            {"title": "Heat", "year": 2013, "imdbId": "tt1234567"},
            {"title": "Alien", "year": 1979, "imdbId": "tt0078748"},
        ])

    def test_punctuation_is_ignored(self):
        from mediatools import lookup_ids
        self.assertEqual(lookup_ids(self.index, "star trek discovery")["ids"], {"tvdb": 328711})

    def test_year_picks_between_same_titles(self):
        from mediatools import lookup_ids
        self.assertEqual(lookup_ids(self.index, "heat", 2013)["ids"], {"imdb": "tt1234567"})

    def test_ambiguous_title_without_year_is_not_guessed(self):
        from mediatools import lookup_ids
        self.assertIsNone(lookup_ids(self.index, "heat"))

    def test_single_title_matches_without_or_with_wrong_year(self):
        from mediatools import lookup_ids
        self.assertEqual(lookup_ids(self.index, "alien")["ids"], {"imdb": "tt0078748"})
        self.assertEqual(lookup_ids(self.index, "alien", 1986)["ids"], {"imdb": "tt0078748"})

    def test_unknown_title_and_empty_library(self):
        from mediatools import lookup_ids
        self.assertIsNone(lookup_ids(self.index, "nothing here"))
        self.assertIsNone(lookup_ids(None, "alien"))


class TestSearchLibrary(unittest.TestCase):
    ITEMS = [
        {"title": "Heat", "year": 1995},
        {"title": "Heat", "year": 2013},
        {"title": "The Lizard in a Woman's Skin", "year": 1971,
         "alternateTitles": [{"title": "A Lizard in a Woman's Skin"}]},
        {"title": "Star Trek: Discovery", "year": 2017},
        {"title": "Casablanca", "year": 1942},
    ]

    def titles(self, term):
        from mediatools import search_library
        return [(i["title"], i["year"]) for i in search_library(self.ITEMS, term)]

    def test_year_puts_the_right_one_first(self):
        self.assertEqual(self.titles("Heat 1995")[0], ("Heat", 1995))
        self.assertEqual(self.titles("heat.2013.1080p.bluray")[0], ("Heat", 2013))

    def test_alternate_titles_are_searched(self):
        self.assertEqual(self.titles("A Lizard in a Woman's Skin")[0][1], 1971)

    def test_words_in_any_part_of_the_title(self):
        self.assertEqual(self.titles("star trek discovery"), [("Star Trek: Discovery", 2017)])

    def test_small_typos_still_match_and_junk_does_not(self):
        self.assertEqual(self.titles("Casablanka")[0][0], "Casablanca")
        self.assertEqual(self.titles("zzzz qqqq"), [])
        self.assertEqual(self.titles(""), [])


if __name__ == "__main__":
    unittest.main()
