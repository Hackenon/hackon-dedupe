import unittest

from musicscan import duplicate_key, related_tracked


def entry(name, size):
    return {"name": name, "size": size}


class DuplicateKeyTests(unittest.TestCase):
    def test_copy_endings_are_ignored(self):
        base = duplicate_key("01-song.mp3")
        for name in ("01-song - Copy.mp3", "01-song - Copy (2).mp3", "01-song (2).mp3", "01-song (copy).mp3"):
            self.assertEqual(duplicate_key(name), base)

    def test_different_songs_differ(self):
        self.assertNotEqual(duplicate_key("01-song.mp3"), duplicate_key("02-song.mp3"))


class RelatedTrackedTests(unittest.TestCase):
    def test_only_matching_tracked_files_are_kept(self):
        extra = [entry("01-song - Copy.mp3", 100), entry("01-song.mp3", 100)]
        tracked = [entry("01-song - Copy (2).mp3", 100), entry("02-other.flac", 999),
                   entry("03-third.flac", 555)]
        self.assertEqual([e["name"] for e in related_tracked(extra, tracked)],
                         ["01-song - Copy (2).mp3"])

    def test_same_size_matches_even_with_a_different_name(self):
        extra = [entry("renamed.mp3", 42)]
        tracked = [entry("original.mp3", 42), entry("unrelated.mp3", 7)]
        self.assertEqual([e["name"] for e in related_tracked(extra, tracked)], ["original.mp3"])


if __name__ == "__main__":
    unittest.main()
