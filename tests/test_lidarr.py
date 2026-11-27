# HackOn Photo & Video DeDupe
# Copyright (C) 2026 HackOn Systems
#
# This file is part of HackOn Photo & Video DeDupe, licensed under the GNU Affero
# General Public License v3.0 or later. It comes with NO WARRANTY, to the extent
# permitted by law. See the LICENSE file or <https://www.gnu.org/licenses/>.

"""Tests for Lidarr (music) support: client endpoints, dispatch, the music scan.

Hard-coded fakes stand in for the network; the music scan runs against real
temp folders so the album grouping and tracked/untracked split are exercised."""
import tempfile
import unittest
from pathlib import Path

import lidarr
import libmanager
import mediadetails
import mediatools
import musicscan


class TestLidarrClient(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self._call = lidarr.call
        lidarr.call = lambda url, key, endpoint, body=None: (
            self.calls.append((endpoint, body)) or {"id": 1})

    def tearDown(self):
        lidarr.call = self._call

    def test_endpoints_and_rescan_command(self):
        lidarr.artists("u", "k")
        lidarr.track_files("u", "k", 7)
        lidarr.rescan("u", "k")
        self.assertEqual(self.calls[0], ("artist", None))
        self.assertEqual(self.calls[1], ("trackfile?artistId=7", None))
        self.assertEqual(self.calls[2], ("command", {"name": "RescanFolders"}))
        self.assertEqual(lidarr.RESCAN_COMMAND, "RescanFolders")

    def test_track_files_coerces_artist_id_to_int(self):
        lidarr.track_files("u", "k", "7")   # a string must not reach the URL raw
        self.assertEqual(self.calls[0][0], "trackfile?artistId=7")


class TestLibmanagerMusicDispatch(unittest.TestCase):
    def setUp(self):
        self.settings = {"roles": {"music": "lidarr"},
                         "lidarr": {"url": "http://host:8686", "api_key": "k", "path_map": {"/m": "/m"}}}
        self._a, self._t, self._r = lidarr.artists, lidarr.track_files, lidarr.rescan

    def tearDown(self):
        lidarr.artists, lidarr.track_files, lidarr.rescan = self._a, self._t, self._r

    def test_artists_and_track_files_route_to_lidarr(self):
        seen = {}
        lidarr.artists = lambda url, key: seen.setdefault("artists", (url, key)) or []
        lidarr.track_files = lambda url, key, aid: seen.setdefault("tf", (url, key, aid)) or []
        libmanager.artists(self.settings)
        libmanager.track_files(self.settings, 3)
        self.assertEqual(seen["artists"], ("http://host:8686", "k"))
        self.assertEqual(seen["tf"], ("http://host:8686", "k", 3))

    def test_rescan_routes_to_lidarr(self):
        seen = {}
        lidarr.rescan = lambda url, key: seen.setdefault("rescan", (url, key))
        note = libmanager.rescan(self.settings, "music")
        self.assertEqual(seen["rescan"], ("http://host:8686", "k"))
        self.assertIn("LIDARR", note.upper())


class TestAudioHelpers(unittest.TestCase):
    def test_kbps(self):
        self.assertEqual(mediatools._kbps(320000), "320 kbps")
        self.assertEqual(mediatools._kbps(1000000), "1000 kbps")
        self.assertEqual(mediatools._kbps(0), "")
        self.assertEqual(mediatools._kbps(None), "")

    def test_audio_files_only_audio(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "song.flac").write_bytes(b"a")
            (root / "song.mp3").write_bytes(b"b")
            (root / "cover.jpg").write_bytes(b"c")
            (root / "notes.txt").write_bytes(b"d")
            names = sorted(p.name for p in mediatools.audio_files(root))
            self.assertEqual(names, ["song.flac", "song.mp3"])

    def test_audio_file_entry_reads_lidarr_details(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            f = root / "track.flac"; f.write_bytes(b"x" * 10)
            track_file = {"mediaInfo": {"audioBitrate": 900000, "audioCodec": "flac"},
                          "quality": {"quality": {"name": "FLAC"}}}
            entry = mediatools.audio_file_entry(f, root, tracked=True, app_file=track_file)
            self.assertEqual(entry["resolution"], "900 kbps")
            self.assertEqual(entry["codec"], "FLAC")
            self.assertEqual(entry["source"], "FLAC")
            self.assertTrue(entry["tracked"] and entry["keep"])

    def test_audio_file_entry_without_manager(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            f = root / "track.mp3"; f.write_bytes(b"x")
            entry = mediatools.audio_file_entry(f, root)
            self.assertEqual(entry["resolution"], "")
            self.assertFalse(entry["tracked"])


class TestProbeDispatch(unittest.TestCase):
    def test_probe_sends_audio_files_to_probe_audio(self):
        orig = mediadetails.probe_audio
        mediadetails.probe_audio = lambda path: {"codec": "FLAC", "marker": True}
        try:
            self.assertEqual(mediadetails.probe("album/track.flac")["marker"], True)
        finally:
            mediadetails.probe_audio = orig


class TestMusicScan(unittest.TestCase):
    """Real temp library: one album, one tracked file + one untracked extra."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        album = root / "Artist" / "Album (2001)"
        album.mkdir(parents=True)
        (album / "01 - Song.flac").write_bytes(b"k" * 100)      # tracked keeper
        (album / "01 - Song (copy).mp3").write_bytes(b"d" * 50)  # untracked dupe
        self.settings = {
            "roles": {"music": "lidarr"},
            "lidarr": {"url": "u", "api_key": "k", "path_map": {"/m": self.tmp.name}},
        }
        self._a, self._t = libmanager.artists, libmanager.track_files
        libmanager.artists = lambda s: [
            {"artistName": "Artist", "path": "/m/Artist", "id": 1, "statistics": {"trackFileCount": 1}}]
        libmanager.track_files = lambda s, aid: [
            {"path": "/m/Artist/Album (2001)/01 - Song.flac",
             "mediaInfo": {"audioBitrate": 900000, "audioCodec": "flac"},
             "quality": {"quality": {"name": "FLAC"}}}]

    def tearDown(self):
        libmanager.artists, libmanager.track_files = self._a, self._t
        self.tmp.cleanup()

    def test_untracked_extra_is_flagged(self):
        results = musicscan.run_music_scan(self.settings, lambda *a: None)
        self.assertEqual(len(results["groups"]), 1)
        group = results["groups"][0]
        self.assertEqual(group["title"], "Artist")
        self.assertEqual(group["album"], "Album (2001)")
        self.assertTrue(group["has_tracked"])
        kept = [f for f in group["files"] if f["keep"]]
        extras = [f for f in group["files"] if not f["tracked"]]
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0]["name"], "01 - Song.flac")
        self.assertEqual(len(extras), 1)
        self.assertEqual(extras[0]["name"], "01 - Song (copy).mp3")

    def test_counts_and_validation(self):
        results = musicscan.run_music_scan(self.settings, lambda *a: None)
        self.assertEqual(results["counts"]["tracks"], 1)
        self.assertEqual(results["counts"]["with_extra_files"], 1)
        self.assertEqual(results["counts"]["extra_files"], 1)
        self.assertTrue(musicscan.valid_music_results(results))

    def test_no_extras_means_no_group(self):
        # Mark the mp3 as tracked too -> nothing untracked -> no groups.
        libmanager.track_files = lambda s, aid: [
            {"path": "/m/Artist/Album (2001)/01 - Song.flac"},
            {"path": "/m/Artist/Album (2001)/01 - Song (copy).mp3"}]
        results = musicscan.run_music_scan(self.settings, lambda *a: None)
        self.assertEqual(results["groups"], [])
        self.assertEqual(results["counts"]["tracks"], 2)


if __name__ == "__main__":
    unittest.main()
