# HackOn Photo & Video DeDupe
# Copyright (C) 2026 HackOn Systems
#
# This file is part of HackOn Photo & Video DeDupe, licensed under the GNU Affero
# General Public License v3.0 or later. It comes with NO WARRANTY, to the extent
# permitted by law. See the LICENSE file or <https://www.gnu.org/licenses/>.

"""Find comic duplicates using Mylar3. Read-only: nothing is moved.

For each comic series Mylar3 tracks, the issue files it knows are the "real"
ones; any other comic file in the series folder is a possible duplicate. One
group per series folder with extras. Folders in the library that belong to no
Mylar3 comic are listed as strays.

Mylar3's field names vary a little by version, so the parsing here is defensive
(ComicID / ComicName / ComicLocation, and issue file under Location/filename).
Stage 1: library cleanup + byte-identical, the same shape as the other scans.
"""

from datetime import datetime
from pathlib import Path
import paths

import libmanager
from mediatools import (COMIC_TYPES, comic_file_entry, comic_files, find_strays,
                        folder_key, title_key, unmapped_reason, valid_media_results)
from netpaths import translate
from safejson import read_json, write_json

COMIC_RESULTS_FILE = paths.user_data("comic_results.json")

COMIC_COUNTS = ("comics", "with_extra_files", "extra_files", "extra_bytes",
                "strays", "missing_folders", "unmapped")


def _field(source, *names):
    if isinstance(source, dict):
        for name in names:
            value = source.get(name)
            if value:
                return value
    return ""


def _comic_location(comic, detail):
    return _field(comic, "ComicLocation", "comiclocation", "location", "path") or \
        _field(detail, "ComicLocation", "comiclocation", "location", "path")


def _issue_list(detail):
    if isinstance(detail, dict):
        for key in ("issues", "Issues"):
            if isinstance(detail.get(key), list):
                return detail[key]
    if isinstance(detail, list):
        return detail
    return []


def run_comic_scan(settings, progress=print):
    """Compare Mylar3's comics with what's in their folders. Returns a dictionary."""
    config = libmanager.config(settings, "comics")
    path_map = config["path_map"]

    progress("Asking Mylar3 for its comics")
    comics = libmanager.comics(settings)
    progress(f"Mylar3 knows {len(comics)} comics")

    groups, missing_folders, unmapped = [], [], []
    comic_folders = set()
    comics_by_title = {}

    for number, comic in enumerate(comics, start=1):
        if number % 25 == 0:
            progress(f"Checked {number} of {len(comics)} comic folders")

        name = _field(comic, "ComicName", "name", "title") or "?"
        comic_id = _field(comic, "ComicID", "id", "comicid")
        info = {"title": name}

        loc = _comic_location(comic, {})
        detail = None
        if comic_id and not loc:                       # index entry had no path: fetch detail
            try:
                detail = libmanager.comic_detail(settings, comic_id)
            except Exception:
                detail = None
            loc = _comic_location(comic, detail or {})

        folder = translate(loc, path_map) if loc else None
        comics_by_title.setdefault(title_key(name), []).append(
            {**info, "folder": str(folder) if folder else loc})

        if folder is None:
            unmapped.append({**info, "server_path": loc, "reason": unmapped_reason(loc, path_map)})
            continue
        comic_folders.add(folder_key(folder))
        if not folder.is_dir():
            missing_folders.append({**info, "server_path": loc, "folder": str(folder)})
            continue

        files = comic_files(folder)
        if not files:
            continue

        if detail is None and comic_id:               # need the issue list now
            try:
                detail = libmanager.comic_detail(settings, comic_id)
            except Exception:
                detail = None

        tracked = {}
        for issue in _issue_list(detail or {}):
            fp = _field(issue, "Location", "location", "filename", "FileName", "file")
            if not fp:
                continue
            if "/" in fp or "\\" in fp or Path(fp).is_absolute():
                local = translate(fp, path_map) or (folder / Path(fp).name)
            else:
                local = folder / fp
            if local is not None:
                tracked[folder_key(local)] = issue

        untracked = [f for f in files if folder_key(f) not in tracked]
        if not untracked:
            continue

        entries = [comic_file_entry(f, folder, tracked=True, app_name="Mylar3")
                   for f in files if folder_key(f) in tracked]
        entries += [comic_file_entry(f, folder) for f in sorted(untracked)]
        groups.append({
            **info,
            "folder": str(folder),
            "has_tracked": any(e["tracked"] for e in entries),
            "files": entries,
        })

    progress(f"{len(groups)} comics have extra files")

    progress("Looking for stray folders")
    strays = find_strays(path_map, comic_folders, comics_by_title,
                         lister=comic_files, types=COMIC_TYPES)
    progress(f"{len(strays)} stray folders or loose files")

    for number, group in enumerate(groups, start=1):
        group["id"] = number

    progress("Comic scan complete")
    return {
        "scanned_at": datetime.now().isoformat(timespec="seconds"),
        "counts": {
            "comics": len(comics),
            "with_extra_files": len(groups),
            "extra_files": sum(len(g["files"]) - sum(f["tracked"] for f in g["files"]) for g in groups),
            "extra_bytes": sum(f["size"] for g in groups for f in g["files"] if not f["tracked"]),
            "strays": len(strays),
            "missing_folders": len(missing_folders),
            "unmapped": len(unmapped),
        },
        "groups": groups,
        "strays": strays,
        "missing_folders": missing_folders,
        "unmapped": unmapped,
    }


def save_comic_results(results):
    write_json(COMIC_RESULTS_FILE, results)


def valid_comic_results(data):
    return valid_media_results(data, COMIC_COUNTS)


def load_comic_results():
    return read_json(COMIC_RESULTS_FILE, default=lambda: None, valid=valid_comic_results)
