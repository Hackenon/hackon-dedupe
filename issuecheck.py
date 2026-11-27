# HackOn Photo & Video DeDupe
# Copyright (C) 2026 HackOn Systems
#
# This file is part of HackOn Photo & Video DeDupe, licensed under the GNU Affero
# General Public License v3.0 or later. It comes with NO WARRANTY, to the extent
# permitted by law. See the LICENSE file or <https://www.gnu.org/licenses/>.

"""Check a reported bug's GitHub issue status, from inside the app.

Uses GitHub's public Search API, **unauthenticated** -- so it works only for
public repositories and is rate-limited (about 10 searches a minute). No token
is ever used or stored (the whole app keeps secrets out of the shipped code).

Every bug report embeds its unique error id in the issue body, so we find the
issue by searching the repo for that id -- no need to know the issue number in
advance. Returns a plain dict the page can render; it never raises.
"""

import json
import urllib.error
import urllib.parse
import urllib.request

TIMEOUT_SECONDS = 10
SEARCH_API = "https://api.github.com/search/issues"


def normalize_repo(repo):
    """'https://github.com/owner/repo' or 'owner/repo' -> 'owner/repo'."""
    repo = (repo or "").strip().rstrip("/")
    for prefix in ("https://github.com/", "http://github.com/", "github.com/"):
        if repo.lower().startswith(prefix):
            repo = repo[len(prefix):]
            break
    return repo


def check_issue_status(repo, error_id, timeout=TIMEOUT_SECONDS):
    """Find this bug's GitHub issue by its error id and report its state.

    Returns one of:
      {"status": "found", "number": 1, "state": "closed",
       "reason": "completed", "url": "https://github.com/.../issues/1"}
      {"status": "none"}                      -- no matching issue (yet)
      {"status": "error", "error": "<message safe to show>"}
    """
    repo = normalize_repo(repo)
    if not repo or "/" not in repo:
        return {"status": "error", "error": "No repository is set for bug reports"}

    query = f'repo:{repo} in:body type:issue "{error_id}"'
    url = f"{SEARCH_API}?q={urllib.parse.quote(query)}&per_page=5"
    request = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "HackOn-Photo-Video-DeDupe",
    })
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        if error.code == 403:
            return {"status": "error",
                    "error": "GitHub rate-limited this check -- wait a minute and try again"}
        if error.code == 422:
            return {"status": "error",
                    "error": "Couldn't search that repository (status checks only work on public repos)"}
        return {"status": "error", "error": f"GitHub answered with error {error.code}"}
    except (urllib.error.URLError, TimeoutError, OSError):
        return {"status": "error", "error": "Couldn't reach GitHub (no internet, or it's offline)"}
    except (json.JSONDecodeError, ValueError):
        return {"status": "error", "error": "GitHub sent an unexpected answer"}

    items = data.get("items") if isinstance(data, dict) else None
    issue = items[0] if items else None
    if not issue:
        return {"status": "none"}
    return {
        "status": "found",
        "number": issue.get("number"),
        "state": issue.get("state"),            # "open" / "closed"
        "reason": issue.get("state_reason"),    # "completed" / "not_planned" / None
        "url": issue.get("html_url"),
    }
