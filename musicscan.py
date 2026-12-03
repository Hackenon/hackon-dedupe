# HackOn Photo & Video DeDupe
# Copyright (C) 2026 HackOn Systems
#
# This file is part of HackOn Photo & Video DeDupe, licensed under the GNU Affero
# General Public License v3.0 or later. It comes with NO WARRANTY, to the extent
# permitted by law. See the LICENSE file or <https://www.gnu.org/licenses/>.

"""Find music duplicates using Lidarr. Read-only: nothing is moved.

Works like the movie/TV scans, but music lives Artist -> Album -> Track. For
each artist Lidarr knows, the files it tracks (by path, in its TrackFile table)
are the "real" ones; any other audio file in an album folder is a possible
duplicate. Groups are one per album folder with extra files. Folders in the
root folders that belong to no artist are listed separately as strays.

Stage 1 (library cleanup + byte-identical). "Same song, different bitrate/
format" matching needs acoustic fingerprinting and is a later, separate piece.
"""

import re
from datetime import datetime
import paths

import libmanager
from mediatools import (AUDIO_TYPES, arr_ids, audio_file_entry, audio_files, find_strays,
                        folder_key, title_key, unmapped_reason, valid_media_results)
from netpaths import translate
from safejson import read_json, write_json

MUSIC_RESULTS_FILE = paths.user_data("music_results.json")

MUSIC_COUNTS = ("tracks", "with_extra_files", "extra_files", "extra_bytes",
                "strays", "missing_folders", "unmapped")


# " - Copy", " - Copy (2)", " (2)", "_copy" ... the endings Windows and people add to a copy.
_COPY_SUFFIX = re.compile(
    r"(?:[\s_-]*\(?copy\)?)?(?:[\s_-]*\(\d+\))?(?:[\s_-]*\(?copy\)?)?$", re.IGNORECASE)


def duplicate_key(name):
    """A file name with its extension and any "- Copy (2)" ending removed, so that
    `song.mp3`, `song - Copy.mp3` and `song - Copy (2).mp3` compare equal."""
    stem = name.rsplit(".", 1)[0] if "." in name else name
    return _COPY_SUFFIX.sub("", stem).strip().lower()


def related_tracked(untracked_entries, tracked_entries):
    """Of Lidarr's tracked files in a folder, keep only those an untracked file looks
    like a copy of: the same size (byte-identical) or the same name apart from a
    copy ending. A flat artist folder can hold hundreds of tracked files, and
    showing all of them would bury the few real duplicates."""
    sizes = {e["size"] for e in untracked_entries}
    names = {duplicate_key(e["name"]) for e in untracked_entries}
    return [e for e in tracked_entries
            if e["size"] in sizes or duplicate_key(e["name"]) in names]


def run_music_scan(settings, progress=print):
    """Compare Lidarr's artists with what's in their folders. Returns a dictionary."""
    config = libmanager.config(settings, "music")
    path_map = config["path_map"]

    progress("Asking Lidarr for its artists")
    artists = libmanager.artists(settings)
    progress(f"Lidarr knows {len(artists)} artists")

    groups, missing_folders, unmapped = [], [], []
    artist_folders = set()
    artists_by_title = {}
    total_tracked = 0

    for number, artist in enumerate(artists, start=1):
        if number % 25 == 0:
            progress(f"Checked {number} of {len(artists)} artist folders")

        name = artist.get("artistName") or artist.get("title") or "?"
        info = {"title": name, "ids": arr_ids(artist)}
        folder = translate(artist.get("path", ""), path_map)
        artists_by_title.setdefault(title_key(name), []).append(
            {**info, "folder": str(folder) if folder else artist.get("path", "")})

        if folder is None:
            unmapped.append({**info, "server_path": artist.get("path", ""),
                             "reason": unmapped_reason(artist.get("path", ""), path_map)})
            continue
        artist_folders.add(folder_key(folder))
        if not folder.is_dir():
            if (artist.get("statistics") or {}).get("trackFileCount"):
                missing_folders.append({**info, "server_path": artist.get("path", ""), "folder": str(folder)})
            continue

        files = audio_files(folder)
        if not files:
            continue

        # Which of these files does Lidarr track? (One question per artist.)
        tracked = {}
        for record in libmanager.track_files(settings, artist["id"]):
            local = translate(record.get("path", ""), path_map)
            if local is not None:
                tracked[folder_key(local)] = record
        total_tracked += len(tracked)

        untracked = [f for f in files if folder_key(f) not in tracked]
        if not untracked:
            continue

        # Group every file by its album folder; keep only albums with an untracked file.
        by_album = {}
        for f in files:
            by_album.setdefault(f.parent, []).append(f)

        for albumfolder in sorted(by_album, key=lambda p: str(p).lower()):
            album_files = by_album[albumfolder]
            if all(folder_key(f) in tracked for f in album_files):
                continue
            extra = [audio_file_entry(f, albumfolder) for f in sorted(album_files) if folder_key(f) not in tracked]
            kept = [
                audio_file_entry(f, albumfolder, tracked=True, app_file=tracked[folder_key(f)], app_name="Lidarr")
                for f in album_files if folder_key(f) in tracked
            ]
            album_name = albumfolder.name if folder_key(albumfolder) != folder_key(folder) else ""
            # Show only the tracked files the extras duplicate, not the whole folder.
            # (An album folder is small, so with no match it still shows its tracks;
            # a flat artist folder can hold hundreds, so it shows just the matches.)
            related = related_tracked(extra, kept)
            if not related and album_name:
                related = kept
            entries = related + extra
            groups.append({
                **info,
                "album": album_name,
                "folder": str(albumfolder),
                "has_tracked": bool(kept),
                "files": entries,
            })

    progress(f"{len(groups)} albums have extra audio files")

    progress("Looking for stray folders")
    strays = find_strays(path_map, artist_folders, artists_by_title,
                         lister=audio_files, types=AUDIO_TYPES)
    progress(f"{len(strays)} stray folders or loose files")

    for number, group in enumerate(groups, start=1):
        group["id"] = number

    progress("Music scan complete")
    return {
        "scanned_at": datetime.now().isoformat(timespec="seconds"),
        "counts": {
            "tracks": total_tracked,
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


def save_music_results(results):
    write_json(MUSIC_RESULTS_FILE, results)


def valid_music_results(data):
    """Check music_results.json has the shape the MUSIC page relies on."""
    return valid_media_results(data, MUSIC_COUNTS)


def load_music_results():
    return read_json(MUSIC_RESULTS_FILE, default=lambda: None, valid=valid_music_results)
