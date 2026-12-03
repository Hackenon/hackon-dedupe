# HackOn Photo & Video DeDupe
# Copyright (C) 2026 HackOn Systems
#
# This file is part of HackOn Photo & Video DeDupe, licensed under the GNU Affero
# General Public License v3.0 or later. It comes with NO WARRANTY, to the extent
# permitted by law. See the LICENSE file or <https://www.gnu.org/licenses/>.

"""Talk to Lidarr through its API (version 1).

Lidarr is a Servarr app like Radarr/Sonarr, but on **/api/v1/** (not v3) with an
Artist -> Album -> Track -> TrackFile model, so it can't share arr.py verbatim.
Same spirit though: the API key goes in the X-Api-Key header, and Lidarr tracks
each file **by path** in its TrackFile table -- so "which file is the real copy
to keep" works exactly as it does for the other managers.

Errors are raised as arr.ArrError so the rest of the app catches them the same
way it catches Radarr/Sonarr problems. Only Python's built-in urllib is used.
"""

import json
import urllib.error
import urllib.request

import arr  # reuse ArrError + normalize_url so error handling stays uniform

TIMEOUT_SECONDS = 10
APP = "Lidarr"

# Lidarr re-reads an artist's folder from disk with this command (the "Rescan
# Artist Folders" task). It updates the TrackFile table after a tidy-up.
RESCAN_COMMAND = "RescanFolders"


def call(url, api_key, endpoint, body=None):
    """Call one /api/v1 endpoint and return decoded JSON. POST when `body` is given."""
    url = arr.normalize_url(url)
    if not url:
        raise arr.ArrError(f"Enter {APP}'s address first")
    if not api_key:
        raise arr.ArrError(f"Enter {APP}'s API key first")

    request = urllib.request.Request(
        f"{url}/api/v1/{endpoint}",
        headers={"X-Api-Key": api_key, "Accept": "application/json",
                 "Content-Type": "application/json"},
        data=json.dumps(body).encode("utf-8") if body is not None else None,
        method="POST" if body is not None else "GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        if error.code == 401:
            raise arr.ArrError(f"{APP} rejected the API key") from None
        if error.code == 404:
            raise arr.ArrError(f"That address answered, but it doesn't look like {APP}") from None
        detail = ""
        try:  # Servarr apps explain a 400 in the response body
            detail = error.read().decode("utf-8", "replace").strip()[:300]
        except Exception:
            pass
        suffix = f": {detail}" if detail else ""
        raise arr.ArrError(f"{APP} answered with error {error.code}{suffix}") from None
    except urllib.error.URLError as error:
        raise arr.ArrError(f"Can't reach {url} ({error.reason})") from None
    except (TimeoutError, OSError):
        raise arr.ArrError(f"Can't reach {url} (no answer)") from None
    except json.JSONDecodeError:
        raise arr.ArrError(f"That address answered, but it doesn't look like {APP}") from None


def status(url, api_key):
    """Return Lidarr's status (name, version); raises ArrError if unreachable."""
    data = call(url, api_key, "system/status")
    if not isinstance(data, dict) or "version" not in data:
        raise arr.ArrError(f"That address answered, but it doesn't look like {APP}")
    return data


def root_folders(url, api_key):
    """Return the folder paths Lidarr stores music in, as the server sees them."""
    return [folder["path"] for folder in call(url, api_key, "rootfolder")]


def artists(url, api_key):
    """Return every artist Lidarr knows about, each with its folder (`path`)."""
    return call(url, api_key, "artist")


def track_files(url, api_key, artist_id):
    """Return the track files Lidarr tracks for one artist, with quality details."""
    return call(url, api_key, f"trackfile?artistId={int(artist_id)}")


def rescan(url, api_key):
    """Ask Lidarr to rescan its artist folders. Returns the queued job's id."""
    job = call(url, api_key, "command", body={"name": RESCAN_COMMAND})
    return job.get("id") if isinstance(job, dict) else None
