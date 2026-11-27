# HackOn Photo & Video DeDupe
# Copyright (C) 2026 HackOn Systems
#
# This file is part of HackOn Photo & Video DeDupe, licensed under the GNU Affero
# General Public License v3.0 or later. It comes with NO WARRANTY, to the extent
# permitted by law. See the LICENSE file or <https://www.gnu.org/licenses/>.

"""Tests for Whisparr support: edition detection, scan dispatch, role threading.

Hard-coded fakes stand in for the network so nothing real is contacted."""
import unittest

import arr
import libmanager
import whisparrscan


class TestEdition(unittest.TestCase):
    def test_maps_major_version_to_model(self):
        self.assertEqual(arr.edition("3.3.2.604"), "v3")   # Eros, Radarr-shaped
        self.assertEqual(arr.edition("2.2.0.108"), "v2")   # Sonarr-shaped
        self.assertEqual(arr.edition("v3.0.0"), "v3")      # tolerate a leading v
        self.assertIsNone(arr.edition("1.0.0"))            # unknown major
        self.assertIsNone(arr.edition(""))
        self.assertIsNone(arr.edition(None))


def _fake_results(count_key, n):
    return {
        "scanned_at": "2026-11-26T00:00:00",
        "counts": {count_key: n, "with_extra_files": 0, "extra_files": 0,
                   "extra_bytes": 0, "strays": 0, "missing_folders": 0, "unmapped": 0},
        "groups": [], "strays": [], "missing_folders": [], "unmapped": [],
    }


class TestScanDispatch(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self._edition = libmanager.edition
        self._movie = whisparrscan.run_movie_scan
        self._tv = whisparrscan.run_tv_scan

        def fake_movie(settings, progress, role="movies", app="Radarr"):
            self.calls.append(("movie", role, app))
            progress("movie engine ran")
            return _fake_results("movies", 3)

        def fake_tv(settings, progress, role="tv", app="Sonarr"):
            self.calls.append(("tv", role, app))
            progress("tv engine ran")
            return _fake_results("shows", 5)

        whisparrscan.run_movie_scan = fake_movie
        whisparrscan.run_tv_scan = fake_tv

    def tearDown(self):
        libmanager.edition = self._edition
        whisparrscan.run_movie_scan = self._movie
        whisparrscan.run_tv_scan = self._tv

    def _run(self, edition_value):
        if isinstance(edition_value, Exception):
            libmanager.edition = lambda s, r: (_ for _ in ()).throw(edition_value)
        else:
            libmanager.edition = lambda s, r: edition_value
        lines = []
        results = whisparrscan.run_whisparr_scan({}, lines.append)
        return results, lines

    def test_v3_runs_movie_engine_as_adult_whisparr(self):
        results, _ = self._run("v3")
        self.assertEqual(self.calls, [("movie", "adult", "Whisparr")])
        self.assertEqual(results["edition"], "v3")
        self.assertEqual(results["counts"]["scenes"], 3)      # unified from "movies"

    def test_v2_runs_tv_engine(self):
        results, _ = self._run("v2")
        self.assertEqual(self.calls, [("tv", "adult", "Whisparr")])
        self.assertEqual(results["edition"], "v2")
        self.assertEqual(results["counts"]["scenes"], 5)      # unified from "shows"

    def test_unknown_edition_falls_back_to_movie_engine(self):
        results, _ = self._run(None)
        self.assertEqual(self.calls[0][0], "movie")
        self.assertEqual(results["edition"], "unknown")

    def test_unreachable_server_still_dispatches(self):
        results, _ = self._run(arr.ArrError("down"))
        self.assertEqual(self.calls[0][0], "movie")           # fallback, engine surfaces the error
        self.assertEqual(results["edition"], "unknown")

    def test_progress_is_cheeky_but_clean(self):
        _, lines = self._run("v3")
        joined = " ".join(lines)
        self.assertIn("INTRUDER ACCEPTED", joined)


class TestLibmanagerRoleThreading(unittest.TestCase):
    """The adult role must send Whisparr's own name into the arr calls."""
    def setUp(self):
        self.settings = {
            "roles": {"adult": "whisparr"},
            "whisparr": {"url": "http://host:6969", "api_key": "k", "path_map": {"/a": "/b"}},
        }
        self._status, self._movies, self._series = arr.status, arr.movies, arr.series

    def tearDown(self):
        arr.status, arr.movies, arr.series = self._status, self._movies, self._series

    def test_movies_passes_whisparr_app_name(self):
        seen = {}
        arr.movies = lambda url, key, app="Radarr": seen.setdefault("app", app) or []
        libmanager.movies(self.settings, "adult")
        self.assertEqual(seen["app"], "Whisparr")

    def test_edition_reads_version_via_status(self):
        arr.status = lambda url, key, app="Radarr": {"version": "3.3.4.794"}
        self.assertEqual(libmanager.edition(self.settings, "adult"), "v3")


if __name__ == "__main__":
    unittest.main()
