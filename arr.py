# HackOn Photo & Video DeDupe
# Copyright (C) 2026 HackOn Systems
#
# This file is part of HackOn Photo & Video DeDupe, licensed under the GNU Affero
# General Public License v3.0 or later. It comes with NO WARRANTY, to the extent
# permitted by law. See the LICENSE file or <https://www.gnu.org/licenses/>.

"""Talk to Radarr, Sonarr and Whisparr through their APIs (version 3).

Radarr (movies), Sonarr (TV) and Whisparr (adult) are built the same way,
so one set of functions works for all three. Whisparr ships in two editions
that share this API: V3 "Eros" is Radarr-shaped (movies/scenes) and V2 is
Sonarr-shaped (series/episodes); `edition()` tells them apart. Uses only Python's built-in urllib, so there's
nothing extra to install. Every request sends the API key in the X-Api-Key
header.
"""

import json
import urllib.error
import urllib.request

TIMEOUT_SECONDS = 10


class ArrError(Exception):
    """A problem talking to Radarr or Sonarr, with a message that's safe to show on screen."""


def normalize_url(url):
    """Accept '192.168.1.10:7878' as well as 'http://192.168.1.10:7878/'."""
    url = url.strip().rstrip("/")
    if url and "://" not in url:
        url = "http://" + url
    return url


def call(url, api_key, endpoint, app="Radarr", body=None, method=None):
    """Call one API endpoint and return the decoded JSON. `app` is only used in messages.

    With `body` (a dictionary) it's a POST sending that body as JSON; otherwise a GET.
    `method` overrides that ("PUT" to edit, "DELETE" to remove).
    """
    url = normalize_url(url)
    if not url:
        raise ArrError(f"Enter {app}'s address first")
    if not api_key:
        raise ArrError(f"Enter {app}'s API key first")

    request = urllib.request.Request(
        f"{url}/api/v3/{endpoint}",
        headers={"X-Api-Key": api_key, "Accept": "application/json",
                 "Content-Type": "application/json"},
        data=json.dumps(body).encode("utf-8") if body is not None else None,
        method=method or ("POST" if body is not None else "GET"),
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            raw = response.read().decode("utf-8")
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as error:
        if error.code == 401:
            raise ArrError(f"{app} rejected the API key") from None
        if error.code == 404:
            raise ArrError(f"That address answered, but it doesn't look like {app}") from None
        raise ArrError(f"{app} answered with error {error.code}") from None
    except urllib.error.URLError as error:
        raise ArrError(f"Can't reach {url} ({error.reason})") from None
    except (TimeoutError, OSError):
        raise ArrError(f"Can't reach {url} (no answer)") from None
    except json.JSONDecodeError:
        raise ArrError(f"That address answered, but it doesn't look like {app}") from None


def status(url, api_key, app="Radarr"):
    """Return the app's status (name, version); raises ArrError if unreachable."""
    data = call(url, api_key, "system/status", app)
    if not isinstance(data, dict) or "version" not in data:
        raise ArrError(f"That address answered, but it doesn't look like {app}")
    return data


def root_folders(url, api_key, app="Radarr"):
    """Return the folder paths the app stores media in, as the server sees them."""
    return [folder["path"] for folder in call(url, api_key, "rootfolder", app)]


def movies(url, api_key, app="Radarr"):
    """Return every movie the app knows about (Radarr, or Whisparr V3).

    Each movie includes its folder (`path`) and, if the app has one, the file
    it tracks (`movieFile`) with quality and media details.
    """
    return call(url, api_key, "movie", app)


def series(url, api_key, app="Sonarr"):
    """Return every show the app knows about (Sonarr, or Whisparr V2), each
    with its folder (`path`)."""
    return call(url, api_key, "series", app)


def episode_files(url, api_key, series_id, app="Sonarr"):
    """Return the episode files the app tracks for one show, with quality details."""
    return call(url, api_key, f"episodefile?seriesId={int(series_id)}", app)


def edition(version):
    """Map a Whisparr `system/status` version to its data model.

    Returns "v3" (Radarr-shaped: movies/scenes), "v2" (Sonarr-shaped:
    series/episodes), or None when the version string isn't recognisable.
    Whisparr V2 and V3 are separate apps that both answer on /api/v3, so the
    only reliable tell is the major version the server reports.
    """
    head = str(version or "").strip().lstrip("vV").split(".", 1)[0]
    if head == "3":
        return "v3"
    if head == "2":
        return "v2"
    return None


# The command each app uses to re-read its library folders from disk. Whisparr
# borrows Radarr's or Sonarr's command depending on its edition (see rescan()).
RESCAN_COMMANDS = {"Radarr": "RescanMovie", "Sonarr": "RescanSeries"}


def rescan(url, api_key, app, command=None, item_id=None):
    """Ask the app to rescan its folders. Returns the queued job's id.

    `command` overrides the lookup (Whisparr passes RescanMovie/RescanSeries
    to match its detected edition). `item_id` limits the rescan to one movie
    (RescanMovie) or one series (RescanSeries) instead of the whole library."""
    command = command or RESCAN_COMMANDS[app]
    body = {"name": command}
    if item_id is not None:
        if command == "RescanMovie":
            # Radarr v3 reads movieId, v4+ reads movieIds; unknown fields are ignored.
            body.update(movieId=int(item_id), movieIds=[int(item_id)])
        else:
            body["seriesId"] = int(item_id)
    job = call(url, api_key, "command", app, body=body)
    return job.get("id") if isinstance(job, dict) else None
