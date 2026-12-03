# HackOn Photo & Video DeDupe
# Copyright (C) 2026 HackOn Systems
#
# This file is part of HackOn Photo & Video DeDupe, licensed under the GNU Affero
# General Public License v3.0 or later. It comes with NO WARRANTY, to the extent
# permitted by law. See the LICENSE file or <https://www.gnu.org/licenses/>.

"""Piece 9: move extra movie/TV copies and stray folders into _review, with undo.

Like the photo mover, but files live under Radarr/Sonarr *root folders*, not
one scanned folder. A moved file or folder goes to `_review` inside the root
folder it came from, keeping the path below that root. Each move batch is saved
(one file per kind) so Undo can put everything back exactly.

SWAP: when Radarr/Sonarr tracks one copy but the better copy is an untracked
extra, `plan_swap` + `apply_swap` move the tracked file into `_review` and put the
extra in the tracked file's folder, ready for the app to rescan and import.
"""

import shutil
from datetime import datetime
from pathlib import Path

import mediaserver
import paths
from mediatools import same_path, video_files
from mover import free_path
from safejson import read_json, write_json
from scan import REVIEW_FOLDER
from tvscan import episode_code

# One undo log per kind, next to the results files.
MOVES_FILES = {
    "movies": paths.user_data("movie_moves.json"),
    "tv": paths.user_data("tv_moves.json"),
    "music": paths.user_data("music_moves.json"),
}


def valid_moves(data):
    return isinstance(data, list) and all(
        isinstance(b, dict) and isinstance(b.get("moves"), list)
        and all(isinstance(m, dict) and isinstance(m.get("from"), str)
                and isinstance(m.get("to"), str) for m in b["moves"])
        for b in data
    )


def load_moves(kind):
    return read_json(MOVES_FILES[kind], default=list, valid=valid_moves)


def save_moves(kind, moves):
    write_json(MOVES_FILES[kind], moves)


def root_folders(settings, service):
    """The mapped root folders for this service, as Paths (longest first, so the
    most specific root wins when one sits inside another)."""
    mapped = [local for local in settings[service]["path_map"].values() if local]
    return sorted((Path(p) for p in mapped), key=lambda p: len(str(p)), reverse=True)


def root_for(path, roots):
    """The root folder that contains `path`, or None."""
    target = str(path).replace("\\", "/").rstrip("/").lower()
    for root in roots:
        base = str(root).replace("\\", "/").rstrip("/").lower()
        if target == base or target.startswith(base + "/"):
            return root
    return None


def _review_target(source, root):
    """Where `source` goes inside `root`'s _review, keeping its path below root."""
    relative = Path(source).relative_to(root)
    return free_path(root / REVIEW_FOLDER / relative)


def things_to_move(results, roots):
    """Yield the moves the current ticks ask for, as dicts the page and the
    mover both understand. Nothing is touched here.

    - group files: any extra copy switched to MOVE (keep is False), as long as
      the group still keeps at least one file (never move every copy).
    - strays: any stray folder or loose file ticked to move.
    """
    for group in results.get("groups", []):
        files = group["files"]
        if not any(f["keep"] and not f.get("moved_to") for f in files):
            continue  # nothing kept: skip the whole group, like photos
        for index, file in enumerate(files):
            if file["keep"] or file.get("moved_to"):
                continue
            source = Path(group["folder"]) / file["name"]
            root = root_for(source, roots)
            if root is None:
                continue
            yield {"type": "file", "group": group["id"], "index": index,
                   "tracked": file.get("tracked", False),
                   "from": str(source), "root": str(root)}
    for stray in results.get("strays", []):
        if (not stray.get("move") or stray.get("moved_to") or stray.get("swapped_in")
                or stray.get("kind") == "empty folder"):
            continue
        source = Path(stray["path"])
        root = root_for(source, roots)
        if root is None:
            continue
        yield {"type": "stray", "path": stray["path"],
               "from": str(source), "root": str(root)}


def tracked_in(plan):
    """How many of the planned moves are files Radarr/Sonarr still tracks."""
    return sum(1 for move in plan if move.get("tracked"))


def apply_moves(results, settings, service, plan, destination=None):
    """Carry out `plan` (from things_to_move). Returns (count, notes).

    Marks moved things in `results` and records an undo batch.

    `destination` None moves each item into `_review` inside its own root folder
    (keeping the path below root) and hides `_review` from Plex — the default
    quarantine. A `destination` folder instead moves each item straight into that
    folder by name (used for a chosen default or a browsed relocation); nothing is
    hidden, since that location is meant to be seen.
    """
    notes = []
    touched_roots = set()
    dest_dir = Path(destination) if destination else None
    batch = {"time": datetime.now().isoformat(timespec="seconds"), "moves": []}

    for move in plan:
        source = Path(move["from"])
        if not source.exists():
            continue  # already gone
        root = Path(move["root"])
        if dest_dir is not None:
            target = free_path(dest_dir / source.name)
        else:
            target = _review_target(source, root)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(target))
        if dest_dir is None:
            touched_roots.add(root)
        record = {"type": move["type"], "from": move["from"], "to": str(target)}
        if move["type"] == "file":
            file = results["groups"][_group_pos(results, move["group"])]["files"][move["index"]]
            file["moved_to"] = str(target)
            record.update(group=move["group"], index=move["index"])
        else:
            for stray in results["strays"]:
                if stray["path"] == move["path"]:
                    stray["moved_to"] = str(target)
            record["path"] = move["path"]
        batch["moves"].append(record)

    if batch["moves"]:
        moves = load_moves(_kind_for(service))
        moves.append(batch)
        save_moves(_kind_for(service), moves)
        for root in touched_roots:
            note = mediaserver.ignore_review(settings, root)
            if note:
                notes.append(note)
    return len(batch["moves"]), notes


def plan_swap(results, group_id, index, roots):
    """Plan promoting the untracked file at `index` in group `group_id`.

    Returns (plan, error). `plan` is None when the swap can't be done and `error`
    says why. Nothing is touched here.
    """
    group = next((g for g in results.get("groups", []) if g["id"] == group_id), None)
    if group is None or not 0 <= index < len(group["files"]):
        return None, "That file is no longer in the results"
    extra = group["files"][index]
    if extra.get("tracked") or extra.get("moved_to"):
        return None, "Pick a file the app does not track"
    old_index = next((i for i, f in enumerate(group["files"])
                      if f.get("tracked") and not f.get("moved_to")), None)
    if old_index is None:
        return None, "There is no tracked file to swap out"
    folder = Path(group["folder"])
    old_path = folder / group["files"][old_index]["name"]
    new_path = folder / extra["name"]
    root = root_for(old_path, roots)
    if root is None or root_for(new_path, roots) is None:
        return None, "These files are outside the mapped library folders"
    if not old_path.exists() or not new_path.exists():
        return None, "A file is missing. Scan again"
    return {"group": group_id, "index": index, "old_index": old_index,
            "old_path": str(old_path), "new_path": str(new_path), "root": str(root),
            "app_id": group.get("app_id")}, None


def apply_swap(results, settings, service, plan, rename_to_tracked=False):
    """Carry out a `plan_swap` plan. Returns (new_path, notes).

    1. The tracked file goes to `_review` inside its root folder.
    2. The chosen extra moves into the folder the tracked file lived in. With
       `rename_to_tracked` it also takes the tracked file's name, so the app
       matches it to the same episode.
    Both moves go in one undo batch.
    """
    old_path, new_path, root = Path(plan["old_path"]), Path(plan["new_path"]), Path(plan["root"])
    group = results["groups"][_group_pos(results, plan["group"])]
    old_entry, new_entry = group["files"][plan["old_index"]], group["files"][plan["index"]]

    review = _review_target(old_path, root)
    review.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(old_path), str(review))

    name = old_path.stem + new_path.suffix if rename_to_tracked else new_path.name
    target = old_path.parent / name
    if target != new_path:
        target = free_path(target)   # the old name is free now; never overwrite anything else
        shutil.move(str(new_path), str(target))
    else:
        target = new_path

    batch = {"time": datetime.now().isoformat(timespec="seconds"), "moves": [
        {"type": "file", "from": str(old_path), "to": str(review),
         "group": plan["group"], "index": plan["old_index"]},
        {"type": "swap_in", "from": str(new_path), "to": str(target),
         "group": plan["group"], "index": plan["index"],
         "old_name": new_entry["name"], "old_tracked": bool(new_entry.get("tracked")),
         "old_keep": bool(new_entry.get("keep"))},
    ]}
    old_entry["moved_to"] = str(review)
    new_entry.update(name=str(target.relative_to(group["folder"])), tracked=True, keep=True, swapped_in=True)

    kind = _kind_for(service)
    moves = load_moves(kind)
    moves.append(batch)
    save_moves(kind, moves)
    notes = []
    note = mediaserver.ignore_review(settings, root)
    if note:
        notes.append(note)
    return target, notes


def plan_stray_swap(stray, tracked, roots, kind):
    """Plan putting a stray's video in the place Radarr/Sonarr expects it, moving
    out the file the app tracks there (if any). Returns (plan, error).

    `tracked` is libmanager.tracked_records() for the matched movie/show. A stray
    folder must hold exactly one video, so there's no doubt which file is meant.
    Nothing is touched here.
    """
    suggestion = stray.get("suggestion") or {}
    if not suggestion.get("app_id") or not suggestion.get("folder"):
        return None, "No match to swap into. Scan again so the match includes its app id"
    if stray.get("moved_to") or stray.get("swapped_in") or stray.get("kind") == "empty folder":
        return None, "That one is already handled or empty"
    source = Path(stray["path"])
    if stray.get("kind") == "folder":
        videos = video_files(source)
        if len(videos) != 1:
            return None, f"This folder holds {len(videos)} videos. SWAP needs exactly one"
        video = videos[0]
    else:
        video = source
    if not video.exists():
        return None, "The file is gone. Scan again"

    dest_dir = Path(suggestion["folder"])
    code = episode_code(video.name) if kind == "tv" else None
    if kind == "tv" and not code:
        return None, "The file name has no episode number (like S01E02), so Sonarr can't place it"
    old = None
    for record in tracked:
        if kind == "tv" and episode_code(record["name"]) != code:
            continue
        old = record["local"]
        break
    old_path = None
    if old is not None:
        dest_dir = Path(old).parent
        if Path(old).exists():
            old_path = Path(old)
    elif kind == "tv":
        season = int(code[1:3]) if code[:1] == "S" and code[1:3].isdigit() else None
        for label in ([f"Season {season:02d}", f"Season {season}"] if season is not None else []):
            if (dest_dir / label).is_dir():
                dest_dir = dest_dir / label
                break
    if root_for(dest_dir, roots) is None or root_for(video, roots) is None:
        return None, "These files are outside the mapped library folders"
    root_old = root_for(old_path, roots) if old_path else None
    if old_path and root_old is None:
        return None, "The tracked file is outside the mapped library folders"
    if same_path(video, Path(dest_dir) / video.name):
        return None, "That file is already in place"
    return {"stray_path": stray["path"], "video": str(video), "dest_dir": str(dest_dir),
            "old_path": str(old_path) if old_path else "", "root": str(root_old) if root_old else "",
            "app_id": suggestion["app_id"], "title": suggestion.get("title", "")}, None


def apply_stray_swap(results, settings, service, plan):
    """Carry out a `plan_stray_swap` plan. Returns (new_path, notes). One undo batch."""
    video, dest_dir = Path(plan["video"]), Path(plan["dest_dir"])
    batch = {"time": datetime.now().isoformat(timespec="seconds"), "moves": []}
    notes = []
    if plan["old_path"]:
        old_path, root = Path(plan["old_path"]), Path(plan["root"])
        review = _review_target(old_path, root)
        review.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(old_path), str(review))
        batch["moves"].append({"type": "swap_out", "from": str(old_path), "to": str(review)})
        note = mediaserver.ignore_review(settings, root)
        if note:
            notes.append(note)
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = free_path(dest_dir / video.name)
    shutil.move(str(video), str(target))
    batch["moves"].append({"type": "stray_swap_in", "from": str(video), "to": str(target),
                           "path": plan["stray_path"]})
    for stray in results.get("strays", []):
        if stray["path"] == plan["stray_path"]:
            stray["swapped_in"] = True
            stray["move"] = False
    kind = _kind_for(service)
    moves = load_moves(kind)
    moves.append(batch)
    save_moves(kind, moves)
    return target, notes


def undo_last(results, service):
    """Put the most recent batch back. Returns (restored, skipped)."""
    kind = _kind_for(service)
    moves = load_moves(kind)
    if not moves:
        return 0, 0
    batch = moves.pop()
    restored = skipped = 0
    for move in reversed(batch["moves"]):
        source = Path(move["to"])
        target = Path(move["from"])
        if move["type"] == "swap_in" and source == target:
            _clear_moved_mark(results, move)   # it never changed folders
            restored += 1
            continue
        if target.exists() or not source.exists():
            skipped += 1
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(target))
        _clear_moved_mark(results, move)
        restored += 1
    save_moves(kind, moves)
    return restored, skipped


def _group_pos(results, group_id):
    for pos, group in enumerate(results["groups"]):
        if group["id"] == group_id:
            return pos
    return None


def _clear_moved_mark(results, move):
    if move["type"] == "swap_in":
        pos = _group_pos(results, move.get("group"))
        if pos is not None and move.get("index", -1) < len(results["groups"][pos]["files"]):
            entry = results["groups"][pos]["files"][move["index"]]
            entry.update(name=move.get("old_name", entry["name"]),
                         tracked=move.get("old_tracked", False), keep=move.get("old_keep", False))
            entry.pop("swapped_in", None)
    elif move["type"] == "swap_out":
        pass   # the old tracked file just goes back; nothing on the page to reset
    elif move["type"] == "stray_swap_in":
        for stray in results.get("strays", []):
            if stray["path"] == move.get("path"):
                stray.pop("swapped_in", None)
    elif move["type"] == "file":
        pos = _group_pos(results, move.get("group"))
        if pos is not None and move.get("index", -1) < len(results["groups"][pos]["files"]):
            results["groups"][pos]["files"][move["index"]].pop("moved_to", None)
    else:
        for stray in results.get("strays", []):
            if stray["path"] == move.get("path"):
                stray.pop("moved_to", None)


# movies <-> radarr, tv <-> sonarr
_SERVICE_KIND = {"radarr": "movies", "sonarr": "tv"}


def _kind_for(service):
    return _SERVICE_KIND[service]
