# HackOn Photo & Video DeDupe
# Copyright (C) 2026 HackOn Systems
#
# This file is part of HackOn Photo & Video DeDupe, licensed under the GNU Affero
# General Public License v3.0 or later. It comes with NO WARRANTY, to the extent
# permitted by law. See the LICENSE file or <https://www.gnu.org/licenses/>.

"""The apps HackOn can integrate with, and the two roles they fill.

This is the single source of truth for provider support. The setup screen's
type pickers, the network-discovery probe, the settings schema, and the
dispatch layer all read from here, so adding support for a new app is mostly a
matter of adding an entry below (and its implementation).

Two roles:

  * media_server  -- rescans its library after a move, and is told to ignore
                     the `_review` folder. One per setup. Today: Plex.
  * movies / tv   -- the *library manager* that says authoritatively which file
                     on disk is the real copy to keep. Today: Radarr / Sonarr.

A provider is `available` (fully implemented and testable today) or `planned`
(known and discoverable, support not built yet). The picker offers available
providers for selection and shows planned ones as "coming soon"; discovery
reports a planned app as found-but-not-yet-supported rather than pretending it
can be configured.
"""

# ------------------------------------------------------------------- roles

ROLES = {
    "media_server": {
        "name": "Media server",
        "blurb": "Rescans its library after a move and hides the _review folder.",
        "single": True,          # at most one media server
        "auth": "varies",        # Plex uses PIN sign-in; others use an API key
    },
    "movies": {
        "name": "Movie library manager",
        "blurb": "Says which movie file is the real copy to keep.",
        "single": True,
        "auth": "api_key",
    },
    "tv": {
        "name": "TV library manager",
        "blurb": "Says which episode file is the real copy to keep.",
        "single": True,
        "auth": "api_key",
    },
    "adult": {
        "name": "Adult library manager",
        "blurb": "Says which scene (or movie) file is the real copy to keep.",
        "single": True,
        "auth": "api_key",
    },
    "music": {
        "name": "Music library manager",
        "blurb": "Says which track file is the real copy to keep.",
        "single": True,
        "auth": "api_key",
    },
    "comics": {
        "name": "Comics library manager",
        "blurb": "Says which comic/issue file is the real copy to keep.",
        "single": True,
        "auth": "api_key",
    },
}

# ------------------------------------------------------------- providers

# status: "available" = built and testable now; "planned" = discoverable, not built yet.
# auth:   "pin" = Plex-style PIN sign-in (token); "api_key" = X-Api-Key / api_key.
# kind:   groups providers that share an API dialect, used by the dispatch layer.
# port:   default port, used by network discovery.
PROVIDERS = {
    # media server
    "plex": {
        "role": "media_server", "name": "Plex", "port": 32400,
        "status": "available", "auth": "pin", "kind": "plex",
    },
    "jellyfin": {
        "role": "media_server", "name": "Jellyfin", "port": 8096,
        "status": "available", "auth": "api_key", "kind": "jellyfin",
    },
    "emby": {
        "role": "media_server", "name": "Emby", "port": 8096,
        "status": "planned", "auth": "api_key", "kind": "emby",
    },
    # movie library manager
    "radarr": {
        "role": "movies", "name": "Radarr", "port": 7878,
        "status": "available", "auth": "api_key", "kind": "arr",
        "about": "Radarr (free, radarr.video) manages a movie collection: it downloads, renames and "
                 "sorts movies, and knows exactly which file belongs to each movie. Connected here, this "
                 "app can tell the real copy from leftovers with certainty, find stray and empty folders "
                 "Radarr doesn't know about, and ask Radarr to rescan after a clean-up.",
    },
    # TV library manager
    "sonarr": {
        "role": "tv", "name": "Sonarr", "port": 8989,
        "status": "available", "auth": "api_key", "kind": "arr",
        "about": "Sonarr (free, sonarr.tv) manages TV shows: it downloads, renames and sorts episodes, "
                 "and knows exactly which file belongs to each episode. Connected here, this app can tell "
                 "the real copy from leftovers with certainty, find stray and empty folders Sonarr doesn't "
                 "know about, and ask Sonarr to rescan after a clean-up.",
    },
    "medusa": {
        "role": "tv", "name": "Medusa", "port": 8081,
        "status": "planned", "auth": "api_key", "kind": "medusa",
    },
    "sickgear": {
        "role": "tv", "name": "SickGear", "port": 8081,
        "status": "planned", "auth": "api_key", "kind": "medusa",
    },
    # adult library manager -- same "arr" API dialect as Radarr/Sonarr, on its
    # own role so it sits beside them rather than fighting for the movie slot.
    # One app, two editions (auto-detected): V3 "Eros" is Radarr-shaped
    # (scene/movie), V2 is Sonarr-shaped (studio/episode). Both speak /api/v3.
    "whisparr": {
        "role": "adult", "name": "Whisparr", "port": 6969,
        "status": "available", "auth": "api_key", "kind": "arr",
        "about": "Whisparr (free, whisparr.com) is the adult member of the *arr family: it downloads, "
                 "renames and files your grown-up collection, and knows exactly which file is the real "
                 "one. Connected here, this app tells the keeper from the leftovers with certainty, finds "
                 "stray and empty folders Whisparr doesn't know about, and asks it to rescan after a tidy-up. "
                 "It auto-detects your edition -- V3 \"Eros\" (scenes) or V2 (studios) -- so you don't have to pick.",
    },
    # music library manager -- Lidarr is a Servarr app too, but on /api/v1 with
    # an Artist -> Album -> Track -> TrackFile model, so it gets its own client
    # (lidarr.py) and its own "lidarr" kind rather than the shared "arr" one.
    "lidarr": {
        "role": "music", "name": "Lidarr", "port": 8686,
        "status": "available", "auth": "api_key", "kind": "lidarr",
        "about": "Lidarr (free, lidarr.audio) manages a music collection: it downloads, renames and "
                 "sorts tracks, and knows exactly which file belongs to each track. Connected here, this "
                 "app tells the real copy from the leftovers with certainty, finds stray and empty folders "
                 "Lidarr doesn't know about, and asks it to rescan after a clean-up. Byte-identical dupes "
                 "are caught too; matching the same song across different formats or bitrates is a later add.",
    },
    # comics library manager -- Mylar3 is *arr-style but speaks the older
    # SickBeard "?cmd=" API (apikey in the query), not Servarr v1/v3, so it has
    # its own mylar.py client and its own "mylar" kind.
    "mylar3": {
        "role": "comics", "name": "Mylar3", "port": 8090,
        "status": "available", "auth": "api_key", "kind": "mylar",
        "about": "Mylar3 (free, github.com/mylar3/mylar3) is the comics manager of the *arr world: it "
                 "downloads, renames and files your comic and manga issues, and knows which file belongs "
                 "to each issue. Connected here, this app tells the real copy from the leftovers, finds "
                 "stray and empty folders Mylar3 doesn't know about, and flags byte-identical dupes. "
                 "(Mylar3 uses its own older API, so it's wired up separately from the Servarr apps.)",
    },
}


# --------------------------------------------------------------- helpers

def get(key):
    """The provider record for `key`, or None."""
    return PROVIDERS.get(key)


def exists(key):
    return key in PROVIDERS


def is_available(key):
    return PROVIDERS.get(key, {}).get("status") == "available"


def role_of(key):
    return PROVIDERS.get(key, {}).get("role")


def secret_field(key):
    """The settings field that holds this provider's secret ('token' or 'api_key')."""
    return "token" if PROVIDERS.get(key, {}).get("auth") == "pin" else "api_key"


def for_role(role, status=None):
    """Provider keys for a role, in registry order. Optionally filter by status."""
    return [k for k, p in PROVIDERS.items()
            if p["role"] == role and (status is None or p["status"] == status)]


def available_for(role):
    return for_role(role, "available")


def planned_for(role):
    return for_role(role, "planned")


def options_for(role):
    """Picker options for a role: [{key, name, status, port, auth}], available first."""
    out = []
    for status in ("available", "planned"):
        for key in for_role(role, status):
            p = PROVIDERS[key]
            out.append({"key": key, "name": p["name"], "status": status,
                        "port": p["port"], "auth": p["auth"]})
    return out


def discovery_targets():
    """What network discovery should probe: one entry per (name, port), with
    the lowest-status providers folded in. Available apps first.

    Returns [{"keys": [...], "name": ..., "port": ..., "kind": ..., "status": ...}].
    Providers that share a port (Jellyfin/Emby on 8096, Medusa/SickGear on 8081)
    are reported together, since a bare port can't tell them apart.
    """
    by_port = {}
    for key, p in PROVIDERS.items():
        slot = by_port.setdefault(p["port"], {
            "keys": [], "names": [], "port": p["port"],
            "kind": p["kind"], "status": p["status"],
        })
        slot["keys"].append(key)
        slot["names"].append(p["name"])
        # a port is "available" if any provider on it is available
        if p["status"] == "available":
            slot["status"] = "available"
    targets = []
    for port, slot in by_port.items():
        targets.append({
            "keys": slot["keys"],
            "name": " / ".join(slot["names"]),
            "port": port,
            "kind": slot["kind"] if len(slot["keys"]) == 1 else "shared",
            "status": slot["status"],
        })
    return sorted(targets, key=lambda t: (t["status"] != "available", t["port"]))
