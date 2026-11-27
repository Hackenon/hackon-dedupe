# HackOn Photo & Video DeDupe
# Copyright (C) 2026 HackOn Systems
#
# This file is part of HackOn Photo & Video DeDupe, licensed under the GNU Affero
# General Public License v3.0 or later. It comes with NO WARRANTY, to the extent
# permitted by law. See the LICENSE file or <https://www.gnu.org/licenses/>.

"""Tests for Mylar3 (comics) support: the SickBeard-style client, dispatch, and
the comic scan. Hard-coded fakes stand in for the network; the scan runs against
real temp folders so the tracked/untracked split and stray detection are real."""
import tempfile
import unittest
from pathlib import Path

import arr
import comicscan
import libmanager
import mediatools
import mylar


class TestMylarClient(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self._call = mylar._call
        # Record (cmd, params) and return a canned {"success":..., "data":...} wrapper.
        mylar._call = lambda url, key, cmd, **p: (
            self.calls.append((cmd, p)) or {"success": True, "data": self._fake(cmd, p)})

    def tearDown(self):
        mylar._call = self._call

    def _fake(self, cmd, params):
        if cmd == "getVersion":
            return {"version": "0.8.0"}
        if cmd == "getIndex":
            return [{"ComicID": "1", "ComicName": "Batman"}]
        if cmd == "getComic":
            return {"ComicID": params.get("id"), "issues": [{"Location": "001.cbz"}]}
        return {}

    def test_status_reads_version(self):
        self.assertEqual(mylar.status("u", "k")["version"], "0.8.0")
        self.assertEqual(self.calls[0], ("getVersion", {}))

    def test_comics_lists_series(self):
        series = mylar.comics("u", "k")
        self.assertEqual(self.calls[-1], ("getIndex", {}))
        self.assertEqual(series[0]["ComicName"], "Batman")

    def test_comic_passes_id(self):
        detail = mylar.comic("u", "k", "7")
        self.assertEqual(self.calls[-1], ("getComic", {"id": "7"}))
        self.assertEqual(detail["ComicID"], "7")


class TestPayloadShapes(unittest.TestCase):
    def test_payload_unwraps_data(self):
        self.assertEqual(mylar._payload({"success": True, "data": [1, 2]}), [1, 2])
        self.assertEqual(mylar._payload([1, 2]), [1, 2])        # older: direct value

    def test_as_list_coerces_every_shape(self):
        self.assertEqual(mylar._as_list([1, 2]), [1, 2])
        self.assertEqual(mylar._as_list({"comics": [1]}), [1])
        self.assertEqual(mylar._as_list({"a": {"x": 1}, "b": {"y": 2}}),
                         [{"x": 1}, {"y": 2}])                   # dict-of-dicts
        self.assertEqual(mylar._as_list("junk"), [])

    def test_errors_use_arrerror(self):
        with self.assertRaises(arr.ArrError):
            mylar._call("", "k", "getVersion")                  # no address
        with self.assertRaises(arr.ArrError):
            mylar._call("http://h:8090", "", "getVersion")      # no key


class TestComicsDispatch(unittest.TestCase):
    def setUp(self):
        self.settings = {"roles": {"comics": "mylar3"},
                         "mylar3": {"url": "http://host:8090", "api_key": "k",
                                    "path_map": {"/c": "/c"}}}
        self._c, self._d = mylar.comics, mylar.comic

    def tearDown(self):
        mylar.comics, mylar.comic = self._c, self._d

    def test_comics_and_detail_route_to_mylar(self):
        seen = {}
        mylar.comics = lambda url, key: seen.setdefault("comics", (url, key)) or []
        mylar.comic = lambda url, key, cid: seen.setdefault("comic", (url, key, cid)) or {}
        libmanager.comics(self.settings)
        libmanager.comic_detail(self.settings, "9")
        self.assertEqual(seen["comics"], ("http://host:8090", "k"))
        self.assertEqual(seen["comic"], ("http://host:8090", "k", "9"))

    def test_rescan_is_a_noop_note(self):
        note = libmanager.rescan(self.settings, "comics")
        self.assertIn("MYLAR3", note.upper())
        self.assertIn("NEXT SCAN", note.upper())   # no library-wide rescan command


class TestComicHelpers(unittest.TestCase):
    def test_comic_files_only_comics(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "001.cbz").write_bytes(b"a")
            (root / "002.cbr").write_bytes(b"b")
            (root / "cover.jpg").write_bytes(b"c")
            (root / "notes.txt").write_bytes(b"d")
            names = sorted(p.name for p in mediatools.comic_files(root))
            self.assertEqual(names, ["001.cbz", "002.cbr"])

    def test_comic_entry_is_simple(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            f = root / "001.cbz"; f.write_bytes(b"x" * 10)
            entry = mediatools.comic_file_entry(f, root, tracked=True)
            # comics carry only name/size/tracked/keep -- no resolution/codec columns
            self.assertEqual(set(entry), {"name", "size", "tracked", "keep"})
            self.assertTrue(entry["tracked"] and entry["keep"])


class TestComicScan(unittest.TestCase):
    """Real temp library: one series folder with a tracked issue + an untracked dupe."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.series = root / "Batman (2011)"
        self.series.mkdir(parents=True)
        (self.series / "Batman 001.cbz").write_bytes(b"k" * 100)       # tracked keeper
        (self.series / "Batman 001 (copy).cbz").write_bytes(b"d" * 40)  # untracked dupe
        self.settings = {
            "roles": {"comics": "mylar3"},
            "mylar3": {"url": "u", "api_key": "k", "path_map": {"/c": self.tmp.name}},
        }
        self._c, self._d = libmanager.comics, libmanager.comic_detail
        libmanager.comics = lambda s: [
            {"ComicID": "1", "ComicName": "Batman", "ComicLocation": "/c/Batman (2011)"}]
        libmanager.comic_detail = lambda s, cid: {
            "ComicID": cid, "issues": [{"Location": "/c/Batman (2011)/Batman 001.cbz"}]}

    def tearDown(self):
        libmanager.comics, libmanager.comic_detail = self._c, self._d
        self.tmp.cleanup()

    def test_untracked_dupe_is_flagged(self):
        results = comicscan.run_comic_scan(self.settings, lambda *a: None)
        self.assertEqual(len(results["groups"]), 1)
        group = results["groups"][0]
        self.assertEqual(group["title"], "Batman")
        self.assertTrue(group["has_tracked"])
        kept = [f for f in group["files"] if f["keep"]]
        extras = [f for f in group["files"] if not f["tracked"]]
        self.assertEqual([f["name"] for f in kept], ["Batman 001.cbz"])
        self.assertEqual([f["name"] for f in extras], ["Batman 001 (copy).cbz"])

    def test_counts_and_validation(self):
        results = comicscan.run_comic_scan(self.settings, lambda *a: None)
        self.assertEqual(results["counts"]["comics"], 1)
        self.assertEqual(results["counts"]["with_extra_files"], 1)
        self.assertEqual(results["counts"]["extra_files"], 1)
        self.assertTrue(comicscan.valid_comic_results(results))

    def test_no_untracked_means_no_group(self):
        libmanager.comic_detail = lambda s, cid: {"ComicID": cid, "issues": [
            {"Location": "/c/Batman (2011)/Batman 001.cbz"},
            {"Location": "/c/Batman (2011)/Batman 001 (copy).cbz"}]}
        results = comicscan.run_comic_scan(self.settings, lambda *a: None)
        self.assertEqual(results["groups"], [])
        self.assertEqual(results["counts"]["comics"], 1)


if __name__ == "__main__":
    unittest.main()
