# HackOn Photo & Video DeDupe
# Copyright (C) 2026 HackOn Systems
#
# This file is part of HackOn Photo & Video DeDupe, licensed under the GNU Affero
# General Public License v3.0 or later. It comes with NO WARRANTY, to the extent
# permitted by law. See the LICENSE file or <https://www.gnu.org/licenses/>.

"""Tests for issuecheck.check_issue_status (GitHub status lookup).

urllib is mocked, so no network is touched. Covers found open/closed, no match,
and the error paths (rate limit, private repo, network, bad repo)."""
import json
import unittest
import urllib.error

import issuecheck


class _FakeResp:
    def __init__(self, payload):
        self._b = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self._b


class TestNormalizeRepo(unittest.TestCase):
    def test_strips_prefixes(self):
        self.assertEqual(issuecheck.normalize_repo("https://github.com/o/r"), "o/r")
        self.assertEqual(issuecheck.normalize_repo("github.com/o/r/"), "o/r")
        self.assertEqual(issuecheck.normalize_repo("o/r"), "o/r")
        self.assertEqual(issuecheck.normalize_repo("  o/r  "), "o/r")


class TestCheckIssueStatus(unittest.TestCase):
    def setUp(self):
        self._urlopen = issuecheck.urllib.request.urlopen

    def tearDown(self):
        issuecheck.urllib.request.urlopen = self._urlopen

    def _resp(self, payload):
        issuecheck.urllib.request.urlopen = lambda req, timeout=None: _FakeResp(payload)

    def _raise(self, exc):
        def boom(req, timeout=None):
            raise exc
        issuecheck.urllib.request.urlopen = boom

    def test_no_repo_is_error(self):
        self.assertEqual(issuecheck.check_issue_status("", "id")["status"], "error")
        self.assertEqual(issuecheck.check_issue_status("notarepo", "id")["status"], "error")

    def test_found_closed_completed(self):
        self._resp({"items": [{"number": 1, "state": "closed", "state_reason": "completed",
                               "html_url": "https://github.com/o/r/issues/1"}]})
        self.assertEqual(
            issuecheck.check_issue_status("o/r", "20261126-222225-780e"),
            {"status": "found", "number": 1, "state": "closed", "reason": "completed",
             "url": "https://github.com/o/r/issues/1"})

    def test_found_open(self):
        self._resp({"items": [{"number": 2, "state": "open", "state_reason": None, "html_url": "u"}]})
        d = issuecheck.check_issue_status("https://github.com/o/r", "x")
        self.assertEqual(d["state"], "open")
        self.assertEqual(d["number"], 2)

    def test_no_match(self):
        self._resp({"items": []})
        self.assertEqual(issuecheck.check_issue_status("o/r", "x"), {"status": "none"})

    def test_rate_limited(self):
        self._raise(urllib.error.HTTPError("u", 403, "rate limit", {}, None))
        d = issuecheck.check_issue_status("o/r", "x")
        self.assertEqual(d["status"], "error")
        self.assertIn("rate", d["error"].lower())

    def test_private_or_unsearchable(self):
        self._raise(urllib.error.HTTPError("u", 422, "validation", {}, None))
        self.assertIn("public", issuecheck.check_issue_status("o/r", "x")["error"].lower())

    def test_network_error(self):
        self._raise(urllib.error.URLError("down"))
        self.assertEqual(issuecheck.check_issue_status("o/r", "x")["status"], "error")


if __name__ == "__main__":
    unittest.main()
