# HackOn Photo & Video DeDupe
# Copyright (C) 2026 HackOn Systems
#
# This file is part of HackOn Photo & Video DeDupe, licensed under the GNU Affero
# General Public License v3.0 or later. It comes with NO WARRANTY, to the extent
# permitted by law. See the LICENSE file or <https://www.gnu.org/licenses/>.

"""Talk to Mylar3 (comics) through its API.

Mylar3 is *arr-style in spirit but older: it speaks the SickBeard command-dispatch
API -- `GET /api?apikey=<key>&cmd=<command>` returning `{"success": ..., "data": ...}`
-- not the Servarr `/api/v3` dialect, so it can't share arr.py/lidarr.py. Default
port 8090. The API must be enabled and a key generated in Mylar3 under
Configuration > Web Interface > API.

Errors are raised as arr.ArrError so the rest of the app handles them uniformly.
Field names (ComicID / ComicName / ComicLocation / issue Location) follow Mylar3's
responses; parsing is defensive since they vary a little by version.
"""

import json
import urllib.error
import urllib.parse
import urllib.request

import arr  # reuse ArrError + normalize_url

TIMEOUT_SECONDS = 10
APP = "Mylar3"


def _call(url, api_key, cmd, **params):
    """Call one Mylar3 API command and return the decoded JSON payload."""
    url = arr.normalize_url(url)
    if not url:
        raise arr.ArrError(f"Enter {APP}'s address first")
    if not api_key:
        raise arr.ArrError(f"Enter {APP}'s API key first")
    query = {"apikey": api_key, "cmd": cmd}
    query.update({k: v for k, v in params.items() if v is not None})
    full = f"{url}/api?{urllib.parse.urlencode(query)}"
    request = urllib.request.Request(full, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            body = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise arr.ArrError(f"{APP} rejected the API key") from None
        raise arr.ArrError(f"{APP} answered with error {error.code}") from None
    except urllib.error.URLError as error:
        raise arr.ArrError(f"Can't reach {url} ({error.reason})") from None
    except (TimeoutError, OSError):
        raise arr.ArrError(f"Can't reach {url} (no answer)") from None
    body = body.strip()
    if body.lower() in ("", "invalid apikey", "api not enabled"):
        raise arr.ArrError(f"{APP} rejected the request (is the API enabled, key correct?)")
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        raise arr.ArrError(f"That address answered, but it doesn't look like {APP}") from None
    if isinstance(data, dict) and data.get("success") is False:
        raise arr.ArrError(f"{APP} refused the request ({cmd})")
    return data


def _payload(data):
    """Mylar wraps results as {"success":..., "data":...} on newer versions, or
    returns the value directly on older ones. Return the inner payload."""
    if isinstance(data, dict) and "data" in data:
        return data["data"]
    return data


def _as_list(payload):
    """Coerce a comics/issues payload into a plain list, whatever the shape."""
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("comics", "series", "issues", "index"):
            if isinstance(payload.get(key), list):
                return payload[key]
        values = list(payload.values())
        if values and all(isinstance(v, dict) for v in values):
            return values
    return []


def status(url, api_key):
    """Return Mylar3's version info (proof it's reachable); raises ArrError if not."""
    data = _call(url, api_key, "getVersion")
    payload = _payload(data)
    if not isinstance(payload, (dict, list)):
        raise arr.ArrError(f"That address answered, but it doesn't look like {APP}")
    info = payload if isinstance(payload, dict) else {}
    info.setdefault("version", info.get("current_version") or "?")
    return info


def comics(url, api_key):
    """Every comic/series Mylar3 knows about (getIndex)."""
    return _as_list(_payload(_call(url, api_key, "getIndex")))


def comic(url, api_key, comic_id):
    """One comic's details, including its folder and issues (getComic)."""
    return _payload(_call(url, api_key, "getComic", id=comic_id))
