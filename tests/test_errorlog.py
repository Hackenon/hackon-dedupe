# HackOn Photo & Video DeDupe
# Copyright (C) 2026 HackOn Systems
#
# This file is part of HackOn Photo & Video DeDupe, licensed under the GNU Affero
# General Public License v3.0 or later. It comes with NO WARRANTY, to the extent
# permitted by law. See the LICENSE file or <https://www.gnu.org/licenses/>.

"""Tests for errorlog.delete_error (the Remove Bug Report action)."""
import os
import tempfile
import time
import unittest
from pathlib import Path

import errorlog


class TestDeleteError(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._folder = errorlog.LOG_FOLDER
        errorlog.LOG_FOLDER = Path(self.tmp.name)

    def tearDown(self):
        errorlog.LOG_FOLDER = self._folder
        self.tmp.cleanup()

    def _write(self, eid, reviewed=False):
        (errorlog.LOG_FOLDER / f"error-{eid}.txt").write_text("log", encoding="utf-8")
        if reviewed:
            (errorlog.LOG_FOLDER / f"error-{eid}.reviewed").write_text("", encoding="utf-8")

    def test_removes_log_and_reviewed_marker(self):
        eid = "20260101-000000-abcd"
        self._write(eid, reviewed=True)
        self.assertTrue(errorlog.delete_error(eid))
        self.assertFalse((errorlog.LOG_FOLDER / f"error-{eid}.txt").exists())
        self.assertFalse((errorlog.LOG_FOLDER / f"error-{eid}.reviewed").exists())

    def test_removes_open_log_without_marker(self):
        eid = "20260101-000001-ef01"
        self._write(eid, reviewed=False)
        self.assertTrue(errorlog.delete_error(eid))
        self.assertFalse((errorlog.LOG_FOLDER / f"error-{eid}.txt").exists())

    def test_missing_returns_false(self):
        self.assertFalse(errorlog.delete_error("20990101-000000-dead"))


class TestReportedMarker(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._folder = errorlog.LOG_FOLDER
        errorlog.LOG_FOLDER = Path(self.tmp.name)

    def tearDown(self):
        errorlog.LOG_FOLDER = self._folder
        self.tmp.cleanup()

    def _write(self, eid):
        (errorlog.LOG_FOLDER / f"error-{eid}.txt").write_text("log", encoding="utf-8")

    def test_mark_and_is_reported(self):
        eid = "20260101-120000-aa11"
        self._write(eid)
        self.assertFalse(errorlog.is_reported(eid))
        errorlog.mark_reported(eid)
        self.assertTrue(errorlog.is_reported(eid))

    def test_is_reported_false_for_missing_log(self):
        self.assertFalse(errorlog.is_reported("20990101-000000-dead"))

    def test_delete_also_removes_reported_marker(self):
        eid = "20260101-120001-bb22"
        self._write(eid)
        errorlog.mark_reported(eid)
        self.assertTrue(errorlog.delete_error(eid))
        self.assertFalse((errorlog.LOG_FOLDER / f"error-{eid}.reported").exists())


class TestReportCooldown(unittest.TestCase):
    # Ids must match log_path's format guard: \d{8}-\d{6}-[0-9a-f]{4}
    A = "20260101-120000-0a0a"
    B = "20260101-120001-0b0b"
    C = "20260101-120002-0c0c"
    D = "20260101-120003-0d0d"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._folder = errorlog.LOG_FOLDER
        errorlog.LOG_FOLDER = Path(self.tmp.name)

    def tearDown(self):
        errorlog.LOG_FOLDER = self._folder
        self.tmp.cleanup()

    def _reported(self, eid, seconds_ago=0):
        (errorlog.LOG_FOLDER / f"error-{eid}.txt").write_text("log", encoding="utf-8")
        errorlog.mark_reported(eid)
        if seconds_ago:
            when = time.time() - seconds_ago
            os.utime(errorlog.LOG_FOLDER / f"error-{eid}.reported", (when, when))

    def test_age_is_none_without_marker(self):
        (errorlog.LOG_FOLDER / f"error-{self.A}.txt").write_text("log", encoding="utf-8")
        self.assertIsNone(errorlog.reported_age_seconds(self.A))        # txt but no marker
        self.assertIsNone(errorlog.reported_age_seconds("20990101-000000-dead"))

    def test_fresh_report_stays_disabled(self):
        self._reported(self.A)                                          # just now
        self.assertFalse(errorlog.may_report_again(self.A, "none"))     # < 5 min

    def test_found_issue_stays_disabled_even_after_cooldown(self):
        self._reported(self.B, seconds_ago=errorlog.REPORT_COOLDOWN_SECONDS + 60)
        self.assertFalse(errorlog.may_report_again(self.B, "found"))

    def test_not_found_after_cooldown_reenables(self):
        self._reported(self.C, seconds_ago=errorlog.REPORT_COOLDOWN_SECONDS + 60)
        self.assertTrue(errorlog.may_report_again(self.C, "none"))

    def test_not_reported_is_never_reenabled(self):
        (errorlog.LOG_FOLDER / f"error-{self.D}.txt").write_text("log", encoding="utf-8")
        self.assertFalse(errorlog.may_report_again(self.D, "none"))


if __name__ == "__main__":
    unittest.main()
