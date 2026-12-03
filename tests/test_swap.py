# HackOn Photo & Video DeDupe
# Copyright (C) 2026 HackOn Systems
#
# This file is part of HackOn Photo & Video DeDupe, licensed under the GNU Affero
# General Public License v3.0 or later. It comes with NO WARRANTY, to the extent
# permitted by law. See the LICENSE file or <https://www.gnu.org/licenses/>.

"""Tests for SWAP: promote an untracked copy over the file Radarr/Sonarr tracks."""
import tempfile
import unittest
from pathlib import Path

import arr
import mediamover


class SwapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "Movies"
        self.folder = self.root / "Film (2001)"
        self.folder.mkdir(parents=True)
        (self.folder / "Film.720p.mkv").write_bytes(b"old")
        (self.folder / "Film.1080p.mkv").write_bytes(b"new!")
        self.results = {"groups": [{
            "id": 1, "title": "Film", "folder": str(self.folder), "app_id": 7, "has_tracked": True,
            "files": [
                {"name": "Film.720p.mkv", "size": 3, "tracked": True, "keep": True},
                {"name": "Film.1080p.mkv", "size": 4, "tracked": False, "keep": False},
            ]}], "strays": []}
        self.roots = [self.root]
        # point the undo log at the temp folder and skip the media-server call
        self._files, self._ignore = mediamover.MOVES_FILES, mediamover.mediaserver.ignore_review
        mediamover.MOVES_FILES = {"movies": Path(self.tmp.name) / "moves.json",
                                  "tv": Path(self.tmp.name) / "tv.json"}
        mediamover.mediaserver.ignore_review = lambda settings, root: None

    def tearDown(self):
        mediamover.MOVES_FILES, mediamover.mediaserver.ignore_review = self._files, self._ignore
        self.tmp.cleanup()

    def test_plan_rejects_bad_requests(self):
        plan, error = mediamover.plan_swap(self.results, 1, 0, self.roots)   # the tracked file itself
        self.assertIsNone(plan)
        self.assertTrue(error)
        self.assertIsNotNone(mediamover.plan_swap(self.results, 9, 1, self.roots)[1])
        self.assertIsNotNone(mediamover.plan_swap(self.results, 1, 1, [Path("/elsewhere")])[1])

    def test_plan_needs_a_tracked_file(self):
        self.results["groups"][0]["files"][0]["moved_to"] = "x"
        self.assertIn("tracked", mediamover.plan_swap(self.results, 1, 1, self.roots)[1])

    def test_swap_moves_tracked_to_review_and_marks_new_one(self):
        plan, error = mediamover.plan_swap(self.results, 1, 1, self.roots)
        self.assertIsNone(error)
        self.assertEqual(plan["app_id"], 7)
        target, _ = mediamover.apply_swap(self.results, {}, "radarr", plan)
        self.assertTrue((self.root / "_review" / "Film (2001)" / "Film.720p.mkv").exists())
        self.assertFalse((self.folder / "Film.720p.mkv").exists())
        self.assertEqual(target, self.folder / "Film.1080p.mkv")
        self.assertTrue(target.exists())
        files = self.results["groups"][0]["files"]
        self.assertTrue(files[0]["moved_to"])
        self.assertTrue(files[1]["tracked"] and files[1]["keep"] and files[1]["swapped_in"])

    def test_swap_from_another_folder_and_rename(self):
        other = self.folder / "extras"
        other.mkdir()
        (other / "copy.mkv").write_bytes(b"x")
        group = self.results["groups"][0]
        group["files"][1] = {"name": "extras/copy.mkv", "size": 1, "tracked": False, "keep": False}
        plan, _ = mediamover.plan_swap(self.results, 1, 1, self.roots)
        target, _ = mediamover.apply_swap(self.results, {}, "radarr", plan, rename_to_tracked=True)
        self.assertEqual(target, self.folder / "Film.720p.mkv")   # tracked folder, tracked name
        self.assertEqual(group["files"][1]["name"], "Film.720p.mkv")

    def test_undo_puts_everything_back(self):
        plan, _ = mediamover.plan_swap(self.results, 1, 1, self.roots)
        mediamover.apply_swap(self.results, {}, "radarr", plan)
        restored, skipped = mediamover.undo_last(self.results, "radarr")
        self.assertEqual((restored, skipped), (2, 0))
        self.assertEqual((self.folder / "Film.720p.mkv").read_bytes(), b"old")
        self.assertEqual((self.folder / "Film.1080p.mkv").read_bytes(), b"new!")
        files = self.results["groups"][0]["files"]
        self.assertNotIn("moved_to", files[0])
        self.assertEqual((files[1]["name"], files[1]["tracked"], files[1]["keep"]),
                         ("Film.1080p.mkv", False, False))
        self.assertNotIn("swapped_in", files[1])


class RescanBodyTests(unittest.TestCase):
    def test_single_item_rescan_bodies(self):
        sent = []
        original = arr.call
        arr.call = lambda url, key, endpoint, app, body=None: sent.append(body) or {"id": 1}
        try:
            arr.rescan("u", "k", "Radarr", item_id=5)
            arr.rescan("u", "k", "Sonarr", item_id=6)
            arr.rescan("u", "k", "Radarr")
        finally:
            arr.call = original
        self.assertEqual(sent[0]["name"], "RescanMovie")
        self.assertEqual(sent[0]["movieIds"], [5])
        self.assertEqual(sent[1], {"name": "RescanSeries", "seriesId": 6})
        self.assertEqual(sent[2], {"name": "RescanMovie"})


class StraySwapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.root = base / "Movies"
        self.movie = self.root / "Film (2001)"
        self.movie.mkdir(parents=True)
        (self.movie / "Film (2001).mkv").write_bytes(b"tracked")
        self.stray = self.root / "Film.2001.1080p"
        self.stray.mkdir()
        (self.stray / "film.mkv").write_bytes(b"better")
        (self.stray / "film.nfo").write_text("x")
        self.entry = {"name": "Film.2001.1080p", "path": str(self.stray), "kind": "folder",
                      "suggestion": {"title": "Film", "year": 2001, "folder": str(self.movie), "app_id": 3,
                                     "confidence": "title + year"}}
        self.results = {"strays": [self.entry], "groups": []}
        self.tracked = [{"name": "Film (2001).mkv", "local": self.movie / "Film (2001).mkv"}]
        self._files, self._ignore = mediamover.MOVES_FILES, mediamover.mediaserver.ignore_review
        mediamover.MOVES_FILES = {"movies": base / "moves.json", "tv": base / "tv.json"}
        mediamover.mediaserver.ignore_review = lambda settings, root: None

    def tearDown(self):
        mediamover.MOVES_FILES, mediamover.mediaserver.ignore_review = self._files, self._ignore
        self.tmp.cleanup()

    def test_movie_swap_and_undo(self):
        plan, error = mediamover.plan_stray_swap(self.entry, self.tracked, [self.root], "movies")
        self.assertIsNone(error)
        target, _ = mediamover.apply_stray_swap(self.results, {}, "radarr", plan)
        self.assertEqual(target, self.movie / "film.mkv")
        self.assertEqual(target.read_bytes(), b"better")
        self.assertEqual((self.root / "_review" / "Film (2001)" / "Film (2001).mkv").read_bytes(), b"tracked")
        self.assertFalse((self.movie / "Film (2001).mkv").exists())
        self.assertTrue(self.entry["swapped_in"])
        self.assertEqual(mediamover.undo_last(self.results, "radarr"), (2, 0))
        self.assertEqual((self.movie / "Film (2001).mkv").read_bytes(), b"tracked")
        self.assertEqual((self.stray / "film.mkv").read_bytes(), b"better")
        self.assertNotIn("swapped_in", self.entry)

    def test_nothing_tracked_just_moves_into_place(self):
        plan, error = mediamover.plan_stray_swap(self.entry, [], [self.root], "movies")
        self.assertIsNone(error)
        self.assertEqual(plan["old_path"], "")
        mediamover.apply_stray_swap(self.results, {}, "radarr", plan)
        self.assertTrue((self.movie / "film.mkv").exists())

    def test_refuses_folder_with_several_videos_or_no_match(self):
        (self.stray / "second.mkv").write_bytes(b"x")
        self.assertIn("exactly one", mediamover.plan_stray_swap(self.entry, self.tracked, [self.root], "movies")[1])
        self.entry["suggestion"] = None
        self.assertTrue(mediamover.plan_stray_swap(self.entry, self.tracked, [self.root], "movies")[1])

    def test_tv_replaces_only_the_same_episode(self):
        show = self.root / "Show"
        season = show / "Season 01"
        season.mkdir(parents=True)
        (season / "Show - S01E01.mkv").write_bytes(b"e1")
        (season / "Show - S01E02.mkv").write_bytes(b"e2")
        loose = self.root / "show.s01e02.1080p.mkv"
        loose.write_bytes(b"better e2")
        entry = {"name": loose.name, "path": str(loose), "kind": "loose file",
                 "suggestion": {"title": "Show", "folder": str(show), "app_id": 9}}
        tracked = [{"name": "Show - S01E01.mkv", "local": season / "Show - S01E01.mkv"},
                   {"name": "Show - S01E02.mkv", "local": season / "Show - S01E02.mkv"}]
        plan, error = mediamover.plan_stray_swap(entry, tracked, [self.root], "tv")
        self.assertIsNone(error)
        self.assertTrue(plan["old_path"].endswith("Show - S01E02.mkv"))
        self.assertEqual(plan["dest_dir"], str(season))

    def test_tv_without_episode_number_is_refused(self):
        loose = self.root / "show-random.mkv"
        loose.write_bytes(b"x")
        entry = {"name": loose.name, "path": str(loose), "kind": "loose file",
                 "suggestion": {"title": "Show", "folder": str(self.root / "Show"), "app_id": 9}}
        self.assertIn("episode number", mediamover.plan_stray_swap(entry, [], [self.root], "tv")[1])


class ArrCallMethodTests(unittest.TestCase):
    def test_put_delete_and_empty_answer(self):
        import io
        seen = []

        class Reply(io.BytesIO):
            def __enter__(self): return self
            def __exit__(self, *a): return False

        original = arr.urllib.request.urlopen
        arr.urllib.request.urlopen = lambda request, timeout=0: seen.append((request.get_method(), request.full_url)) or Reply(b"")
        try:
            self.assertEqual(arr.call("http://h:7878", "k", "movie/5?deleteFiles=false", method="DELETE"), {})
            arr.call("http://h:7878", "k", "movie/5", body={"path": "x"}, method="PUT")
        finally:
            arr.urllib.request.urlopen = original
        self.assertEqual(seen[0][0], "DELETE")
        self.assertIn("deleteFiles=false", seen[0][1])
        self.assertEqual(seen[1][0], "PUT")


if __name__ == "__main__":
    unittest.main()
