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

import arr
import lidarr
import mylar
import providers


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


def rescan(settings, role):
    """Ask the role's manager to rescan its folders. Returns a page note, or None
    when the role isn't configured."""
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
        arr.rescan(cfg["url"], cfg["api_key"], name, command)
        return f"{name.upper()} IS RESCANNING ITS FOLDERS"
    if kind == "lidarr":
        lidarr.rescan(cfg["url"], cfg["api_key"])
        return f"{name.upper()} IS RESCANNING ITS FOLDERS"
    if kind == "mylar":
        # Mylar3 has no library-wide rescan API command; it re-reads folders on
        # its own schedule, so there's nothing to trigger here.
        return f"{name.upper()} WILL PICK UP THE CHANGES ON ITS NEXT SCAN"
    raise NotSupported(f"{ptype} rescans aren't supported yet")
