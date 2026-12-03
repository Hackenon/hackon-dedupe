# HackOn Photo & Video DeDupe
# Copyright (C) 2026 HackOn Systems
#
# This file is part of HackOn Photo & Video DeDupe, licensed under the GNU Affero
# General Public License v3.0 or later. It comes with NO WARRANTY, to the extent
# permitted by law. See the LICENSE file or <https://www.gnu.org/licenses/>.

"""Dispatch for the library-manager roles (movies / TV / adult).

The library manager is the app that says authoritatively which file on disk is
the real copy to keep. Radarr (movies), Sonarr (TV) and Whisparr (adult) share
one API dialect ("arr"). Lidarr (music) speaks a different dialect (/api/v1,
Artist->Album->Track) through its own client; it's the "lidarr" kind here.
Future managers such as Medusa/SickGear will add their own branch too. Everything routes through whichever provider fills the role in
settings, so the scans never name a specific app.

Whisparr has two editions on the same API: V3 "Eros" is Radarr-shaped (the
adult scan runs the movie engine) and V2 is Sonarr-shaped (it runs the TV
engine). `edition()` reads which one is answering; the adult scan dispatches on
that. The app name ("Whisparr") flows into every call so on-screen messages
name the right app.
"""

import time
from pathlib import Path
from urllib.parse import quote

import arr
import lidarr
import mylar
import providers
from netpaths import translate


class NotSupported(Exception):
    """The configured provider's library-manager support isn't built yet."""


def _resolve(settings, role):
    ptype = settings.get("roles", {}).get(role, "")
    config = settings.get(ptype) if ptype else None
    kind = providers.PROVIDERS.get(ptype, {}).get("kind")
    return ptype, kind, config


def provider_type(settings, role):
    return _resolve(settings, role)[0]


def display_name(settings, role):
    ptype = provider_type(settings, role)
    return providers.PROVIDERS.get(ptype, {}).get("name", ptype or "library manager")


def config(settings, role):
    """The active provider's config block for the role, or None."""
    return _resolve(settings, role)[2]


def configured(settings, role):
    """True when the role has a provider with an address, key and a mapped folder."""
    ptype, kind, cfg = _resolve(settings, role)
    if not (ptype and isinstance(cfg, dict)):
        return False
    return bool(cfg.get("url") and cfg.get("api_key")
                and any(cfg.get("path_map", {}).values()))


def _app_name(ptype, fallback):
    return providers.PROVIDERS.get(ptype, {}).get("name", fallback)


def edition(settings, role):
    """Which Whisparr edition fills `role` ("v3"/"v2"), or None. Reads the
    server's reported version once; raises arr.ArrError if it can't be reached."""
    ptype, kind, cfg = _resolve(settings, role)
    if kind != "arr" or not isinstance(cfg, dict):
        return None
    info = arr.status(cfg["url"], cfg["api_key"], _app_name(ptype, "Whisparr"))
    return arr.edition(info.get("version"))


def movies(settings, role="movies"):
    ptype, kind, cfg = _resolve(settings, role)
    if kind == "arr":
        return arr.movies(cfg["url"], cfg["api_key"], _app_name(ptype, "Radarr"))
    raise NotSupported(f"{ptype or 'no movie manager'} isn't supported yet")


def series(settings, role="tv"):
    ptype, kind, cfg = _resolve(settings, role)
    if kind == "arr":
        return arr.series(cfg["url"], cfg["api_key"], _app_name(ptype, "Sonarr"))
    raise NotSupported(f"{ptype or 'no TV manager'} isn't supported yet")


def episode_files(settings, series_id, role="tv"):
    ptype, kind, cfg = _resolve(settings, role)
    if kind == "arr":
        return arr.episode_files(cfg["url"], cfg["api_key"], series_id,
                                 _app_name(ptype, "Sonarr"))
    raise NotSupported(f"{ptype or 'no TV manager'} isn't supported yet")


def artists(settings, role="music"):
    ptype, kind, cfg = _resolve(settings, role)
    if kind == "lidarr":
        return lidarr.artists(cfg["url"], cfg["api_key"])
    raise NotSupported(f"{ptype or 'no music manager'} isn't supported yet")


def track_files(settings, artist_id, role="music"):
    ptype, kind, cfg = _resolve(settings, role)
    if kind == "lidarr":
        return lidarr.track_files(cfg["url"], cfg["api_key"], artist_id)
    raise NotSupported(f"{ptype or 'no music manager'} isn't supported yet")


def comics(settings, role="comics"):
    ptype, kind, cfg = _resolve(settings, role)
    if kind == "mylar":
        return mylar.comics(cfg["url"], cfg["api_key"])
    raise NotSupported(f"{ptype or 'no comics manager'} isn't supported yet")


def comic_detail(settings, comic_id, role="comics"):
    ptype, kind, cfg = _resolve(settings, role)
    if kind == "mylar":
        return mylar.comic(cfg["url"], cfg["api_key"], comic_id)
    raise NotSupported(f"{ptype or 'no comics manager'} isn't supported yet")


def item(settings, role, item_id):
    """One movie or show as the app describes it (Radarr movie / Sonarr series)."""
    ptype, kind, cfg = _resolve(settings, role)
    if kind != "arr":
        raise NotSupported(f"{ptype or 'no manager'} can't look up items yet")
    endpoint = "movie" if role == "movies" else "series"
    return arr.call(cfg["url"], cfg["api_key"], f"{endpoint}/{int(item_id)}", _app_name(ptype, "Radarr"))


def remove_item(settings, role, item_id):
    """Remove a movie/show from Radarr/Sonarr WITHOUT deleting any files and without
    adding an import exclusion, so it can be added back later."""
    ptype, kind, cfg = _resolve(settings, role)
    if kind != "arr":
        raise NotSupported(f"{ptype or 'no manager'} can't remove items yet")
    endpoint = "movie" if role == "movies" else "series"
    arr.call(cfg["url"], cfg["api_key"],
             f"{endpoint}/{int(item_id)}?deleteFiles=false&addImportExclusion=false",
             _app_name(ptype, "Radarr"), method="DELETE")


def set_path(settings, role, item_id, server_path):
    """Point a movie/show at a different folder (as the app sees it) without moving files."""
    ptype, kind, cfg = _resolve(settings, role)
    if kind != "arr":
        raise NotSupported(f"{ptype or 'no manager'} can't change a folder yet")
    endpoint = "movie" if role == "movies" else "series"
    name = _app_name(ptype, "Radarr")
    entry = arr.call(cfg["url"], cfg["api_key"], f"{endpoint}/{int(item_id)}", name)
    entry["path"] = server_path
    arr.call(cfg["url"], cfg["api_key"], f"{endpoint}/{int(item_id)}?moveFiles=false", name,
             body=entry, method="PUT")


def search_wait(settings, role, item_id, timeout=90):
    """Ask Radarr/Sonarr to search its indexers for a release of one movie/show and
    wait for the search to finish. Returns (note, finished)."""
    ptype, kind, cfg = _resolve(settings, role)
    if kind != "arr":
        raise NotSupported(f"{ptype or 'no manager'} can't search for downloads yet")
    name = _app_name(ptype, "Radarr")
    if role == "movies":
        body = {"name": "MoviesSearch", "movieIds": [int(item_id)]}
    else:
        body = {"name": "SeriesSearch", "seriesId": int(item_id)}
    job = arr.call(cfg["url"], cfg["api_key"], "command", name, body=body)
    job = job.get("id") if isinstance(job, dict) else None
    deadline = time.monotonic() + timeout
    while job is not None and time.monotonic() < deadline:
        state = arr.call(cfg["url"], cfg["api_key"], f"command/{job}", name)
        status = (state.get("status") or "").lower() if isinstance(state, dict) else ""
        if status == "completed":
            return f"{name.upper()} FINISHED SEARCHING", True
        if status in ("failed", "aborted", "cancelled"):
            return f"{name.upper()}'S SEARCH {status.upper()}", False
        time.sleep(1)
    return f"{name.upper()} IS STILL SEARCHING", False


def queued_titles(settings, role, item_id):
    """The release titles in Radarr/Sonarr's download queue for one movie/show."""
    ptype, kind, cfg = _resolve(settings, role)
    if kind != "arr":
        raise NotSupported(f"{ptype or 'no manager'} has no download queue to read")
    param = "movieId" if role == "movies" else "seriesId"
    rows = arr.call(cfg["url"], cfg["api_key"], f"queue/details?{param}={int(item_id)}", _app_name(ptype, "Radarr"))
    return [row.get("title", "?") for row in rows] if isinstance(rows, list) else []


def lookup(settings, role, term):
    """Ask Radarr/Sonarr's own search for `term`. Titles already in the library come
    back with an `id`; the rest don't and can't be swapped into yet."""
    ptype, kind, cfg = _resolve(settings, role)
    if kind != "arr":
        raise NotSupported(f"{ptype or 'no manager'} can't search yet")
    endpoint = "movie/lookup" if role == "movies" else "series/lookup"
    return arr.call(cfg["url"], cfg["api_key"], f"{endpoint}?term={quote(term)}", _app_name(ptype, "Radarr"))


def tracked_records(settings, role, item_id):
    """The files Radarr/Sonarr tracks for one movie or show right now, as
    [{"server_path": ..., "local": Path or None, "name": file name}, ...].
    Asks the app live, so it reflects a rescan that just finished."""
    ptype, kind, cfg = _resolve(settings, role)
    if kind != "arr":
        raise NotSupported(f"{ptype or 'no manager'} can't list tracked files yet")
    name = _app_name(ptype, "Radarr")
    if role == "movies":
        movie = arr.call(cfg["url"], cfg["api_key"], f"movie/{int(item_id)}", name)
        records = [movie["movieFile"]] if movie.get("hasFile") and movie.get("movieFile") else []
    else:
        records = arr.episode_files(cfg["url"], cfg["api_key"], item_id, name)
    out = []
    for record in records:
        server_path = record.get("path", "")
        local = translate(server_path, cfg.get("path_map", {}))
        out.append({"server_path": server_path, "local": local,
                    "name": Path(server_path.replace("\\", "/")).name})
    return out


def rescan_wait(settings, role, item_id=None, timeout=60):
    """Rescan one movie/show (or everything when `item_id` is None) and wait for
    the app to finish. Returns (note, finished)."""
    ptype, kind, cfg = _resolve(settings, role)
    if kind != "arr":
        return rescan(settings, role, item_id), False
    name = _app_name(ptype, "Radarr")
    job = arr.rescan(cfg["url"], cfg["api_key"], name, None, item_id)
    deadline = time.monotonic() + timeout
    while job is not None and time.monotonic() < deadline:
        state = arr.call(cfg["url"], cfg["api_key"], f"command/{job}", name)
        status = (state.get("status") or "").lower() if isinstance(state, dict) else ""
        if status == "completed":
            return f"{name.upper()} FINISHED ITS RESCAN", True
        if status in ("failed", "aborted", "cancelled"):
            return f"{name.upper()}'S RESCAN {status.upper()}", False
        time.sleep(1)
    return f"{name.upper()} IS STILL RESCANNING", False


def rescan(settings, role, item_id=None):
    """Ask the role's manager to rescan its folders. Returns a page note, or None
    when the role isn't configured. `item_id` (a Radarr movie id or Sonarr series
    id) limits an *arr rescan to that one item."""
    ptype, kind, cfg = _resolve(settings, role)
    if not (ptype and isinstance(cfg, dict) and cfg.get("url") and cfg.get("api_key")):
        return None
    name = providers.PROVIDERS[ptype]["name"]
    if kind == "arr":
        command = None
        if role == "adult":
            # Match Whisparr's edition: V3 is Radarr-shaped, V2 Sonarr-shaped.
            command = "RescanSeries" if arr.edition(
                arr.status(cfg["url"], cfg["api_key"], name).get("version")) == "v2" else "RescanMovie"
        arr.rescan(cfg["url"], cfg["api_key"], name, command, item_id)
        return f"{name.upper()} IS RESCANNING " + ("THAT ITEM" if item_id is not None else "ITS FOLDERS")
    if kind == "lidarr":
        lidarr.rescan(cfg["url"], cfg["api_key"])
        return f"{name.upper()} IS RESCANNING ITS FOLDERS"
    if kind == "mylar":
        # Mylar3 has no library-wide rescan API command; it re-reads folders on
        # its own schedule, so there's nothing to trigger here.
        return f"{name.upper()} WILL PICK UP THE CHANGES ON ITS NEXT SCAN"
    raise NotSupported(f"{ptype} rescans aren't supported yet")
