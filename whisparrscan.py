# HackOn Photo & Video DeDupe
# Copyright (C) 2026 HackOn Systems
#
# This file is part of HackOn Photo & Video DeDupe, licensed under the GNU Affero
# General Public License v3.0 or later. It comes with NO WARRANTY, to the extent
# permitted by law. See the LICENSE file or <https://www.gnu.org/licenses/>.

"""Find adult-library duplicates using Whisparr. Read-only: nothing is moved.

Whisparr is the adult member of the *arr family and fills its own role, so it
sits beside Radarr/Sonarr rather than competing for the movie slot. It ships in
two editions on the same /api/v3 dialect:

  * V3 "Eros" is Radarr-shaped (scene/movie)  -> the movie engine (moviescan)
  * V2         is Sonarr-shaped (studio/episode) -> the TV engine (tvscan)

This wrapper reads which edition is answering and runs the matching engine with
role="adult", app="Whisparr". Both engines already do the real work; nothing
here duplicates their logic. Results land in their own file so the Whisparr tab
keeps its own history, and a unified "scenes" count lets the page template stay
edition-agnostic.

Keeping it light-hearted: the copy on this tab is cheeky but clean. The scan is
exactly as read-only and boring-safe as the Movies and TV scans -- same engine.
"""

import paths
import arr
import libmanager
from mediatools import valid_media_results
from moviescan import run_movie_scan
from tvscan import run_tv_scan
from safejson import read_json, write_json

WHISPARR_RESULTS_FILE = paths.user_data("whisparr_results.json")

# "scenes" is the unified headline count (mirrors movies/shows below it).
WHISPARR_COUNTS = ("scenes", "with_extra_files", "extra_files", "extra_bytes",
                   "strays", "missing_folders", "unmapped")


def run_whisparr_scan(settings, progress=print):
    """Detect the Whisparr edition and run the matching dedupe engine."""
    try:
        model = libmanager.edition(settings, "adult")
    except arr.ArrError:
        model = None  # unreachable: let the engine below surface the real error

    if model == "v2":
        progress(">> WHISPARR V2 DETECTED :: STUDIO / EPISODE MODEL")
        results = run_tv_scan(settings, progress, role="adult", app="Whisparr")
    else:
        if model == "v3":
            progress(">> WHISPARR V3 (EROS) DETECTED :: SCENE / MOVIE MODEL")
        else:
            progress(">> COULDN'T READ WHISPARR'S EDITION :: ASSUMING V3 (EROS)")
        results = run_movie_scan(settings, progress, role="adult", app="Whisparr")

    counts = results.setdefault("counts", {})
    counts["scenes"] = counts.get("movies", counts.get("shows", 0))
    results["edition"] = model or "unknown"
    progress(">> WHISPARR CROSS-CHECK COMPLETE :: INTRUDER ACCEPTED")
    return results


def save_whisparr_results(results):
    write_json(WHISPARR_RESULTS_FILE, results)


def valid_whisparr_results(data):
    """Check whisparr_results.json has the shape the WHISPARR page relies on
    (either edition, thanks to the unified 'scenes' count)."""
    return valid_media_results(data, WHISPARR_COUNTS)


def load_whisparr_results():
    return read_json(WHISPARR_RESULTS_FILE, default=lambda: None, valid=valid_whisparr_results)
