# HackOn Photo & Video DeDupe
# Copyright (C) 2026 HackOn Systems
#
# This file is part of HackOn Photo & Video DeDupe, licensed under the GNU Affero
# General Public License v3.0 or later. It comes with NO WARRANTY, to the extent
# permitted by law. See the LICENSE file or <https://www.gnu.org/licenses/>.

"""HackOn Photo & Video DeDupe web app.

Run with:  python app.py
Then open: http://127.0.0.1:5000
"""

import io
import mimetypes
import ctypes
import logging
from urllib.parse import urlsplit
import os
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import datetime
from functools import lru_cache
from pathlib import Path
import paths

from flask import (Flask, abort, flash, jsonify, redirect, render_template, request,
                   send_file, send_from_directory, session, url_for)
from werkzeug.exceptions import HTTPException

import errorlog
import tracer
from PIL import Image, ImageOps
try:  # optional .HEIC/.HEIF support (iPhone photos) when pillow-heif is installed
    from pillow_heif import register_heif_opener
    register_heif_opener()
except Exception:
    pass

import arr
import arrkey  # apikey
import netscan  # netscan
import helpdocs
import plex
import plexbackdoor  # backdoor
import providers
import theming
import issuecheck
import libmanager
import lidarr
import mylar
import mediaserver
import jellyfin
import exact
import perf
import vault
from mediatools import (arr_ids, folder_contents, folder_key, id_index, same_path, search_library,
                        video_files)
from netpaths import network_host, network_prefix, swap_host, this_computer_address, to_server_path, translate
from mover import files_to_move, load_moves, move_extras, undo_last
import mediamover
from moviescan import load_movie_results, run_movie_scan, save_movie_results
from tvscan import episode_code, load_tv_results, run_tv_scan, save_tv_results
from whisparrscan import load_whisparr_results, run_whisparr_scan, save_whisparr_results
from musicscan import load_music_results, run_music_scan, save_music_results
from comicscan import load_comic_results, run_comic_scan, save_comic_results
from folderscan import run_folder_scan
from mediadetails import add_details, count_needing_details, ffprobe_path
from cache import FingerprintCache
from results import load_results, run_scan, save_results
import reviewcleanup
import playback
import ffmpegsetup
import dirbrowse
from near import UNREADABLE
from scan import VIDEO_TYPES, folder_has_media
from safejson import read_json, take_notices, write_json
from settings import (SERVICES, is_configured, load_settings, mask, plex_client_id,
                      save_settings)

app = Flask(__name__, template_folder=str(paths.bundled("templates")))
ASSETS_FOLDER = paths.bundled("assets")


@app.route("/assets/<path:name>")
def asset(name):
    """Serve the logo / icon files from the assets folder."""
    return send_from_directory(ASSETS_FOLDER, name)
app.secret_key = os.urandom(16)  # needed for flash() messages

# ---------------------------------------------------------------- only this computer
# The app listens on 127.0.0.1, but a web page open in the same browser could
# still try to use it. Two checks stop that:
#  1. The address must be this computer's own name. A trick called DNS
#     rebinding makes an outside website's name point at 127.0.0.1 so it can
#     read the app's pages; its requests still carry that website's name.
#  2. Anything that changes something (POST) must come from the app's own
#     pages. Browsers label every request with the page it came from (Origin).
#     Requests with no label don't come from a web page (e.g. Python tools).

LOCAL_NAMES = {"127.0.0.1", "localhost", "[::1]"}


def allow_network_host(bind_host):
    """Opt in to LAN access (used by --host): allow this computer's own network
    address through the same-origin guard, so http://<lan-ip>:5000 works. A
    specific bind address is allowed too; 0.0.0.0 / :: aren't names anyone browses
    to. FOREIGN Host names are still rejected, so DNS-rebinding protection stays on.
    The app has no password: anyone who can reach the allowed address can move or
    delete files. Returns this computer's LAN address, or None."""
    if bind_host.lower() not in ("0.0.0.0", "::", "127.0.0.1", "localhost"):
        LOCAL_NAMES.add(bind_host.lower())
    lan = this_computer_address()
    if lan:
        LOCAL_NAMES.add(str(lan).lower())
    return lan


@app.before_request
def only_this_computer():
    host = request.host.lower()
    name = host.split("]")[0] + "]" if host.startswith("[") else host.rsplit(":", 1)[0]
    if name not in LOCAL_NAMES:
        abort(403, "This app only answers to 127.0.0.1")
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        source = request.headers.get("Origin") or request.headers.get("Referer")
        if source and urlsplit(source).netloc.lower() != host:
            abort(403, "Blocked: another website tried to use this app")

THUMB_SIZE = (320, 320)

# Folder shortcuts are saved in settings.json (see settings.py), with everything else.

# The order sections appear on the page, and their headings.
SECTIONS = {
    "exact": "Exact duplicates",
    "copy": "Copies",
    "similar": "Similar shots",
}


def get_file(results, group_id, index):
    """Return the entry for file `index` in group `group_id`.

    The browser only ever sends numbers, never file paths, so a web page
    can't ask for files outside the scan.
    """
    for group in results["groups"]:
        if group["id"] == group_id and 0 <= index < len(group["files"]):
            return group["files"][index]
    abort(404)


def get_path(results, group_id, index):
    """Return where file `index` in group `group_id` is now on disk."""
    file = get_file(results, group_id, index)
    return Path(results["folder"]) / file.get("moved_to", file["path"])


def media_disk_path(results, group_id, index):
    """Where file `index` of group `group_id` lives now, for media results.

    Media moves record an absolute `moved_to`; otherwise the file sits in the
    group's folder under its own name. Looked up by id + index, so the browser
    can only ever reach a file the last scan already found.
    """
    for group in results["groups"]:
        if group["id"] == group_id and 0 <= index < len(group["files"]):
            file = group["files"][index]
            if file.get("moved_to"):
                return Path(file["moved_to"])
            return Path(group["folder"]) / file["name"]
    abort(404)


def stray_disk_path(results, index):
    """The video to play for stray `index`: the loose file itself, or the
    largest video inside a stray folder. Reached by index, never by a path
    from the browser.
    """
    strays = results.get("strays", []) if results else []
    if not (0 <= index < len(strays)):
        abort(404)
    stray = strays[index]
    if stray.get("kind") == "empty folder":
        abort(404)
    path = Path(stray["path"])
    if path.is_file():
        return path
    if path.is_dir():
        videos = video_files(path)
        if videos:
            return max(videos, key=lambda p: p.stat().st_size)
    abort(404)


def stray_registry_path(results, index):
    """What the unplayable memory is keyed on for a stray: its own path (cheap
    to check at render), not the inner video we happen to stream."""
    strays = results.get("strays", []) if results else []
    if not (0 <= index < len(strays)):
        abort(404)
    return Path(strays[index]["path"])


def role_connected(settings, role):
    """A gated tab (ADULT/MUSIC) shows only once its role is connected: a provider
    chosen for the role with an address and API key saved -- whether found by
    PROBE or entered by hand. Hidden by default, so a fresh install never shows
    it, and the matching page redirects to Setup until it's connected."""
    ptype = settings.get("roles", {}).get(role, "")
    cfg = settings.get(ptype) if ptype else None
    return bool(ptype and isinstance(cfg, dict) and cfg.get("url") and cfg.get("api_key"))


@app.context_processor
def menu_state():
    """Values every page needs: whether Plex is signed in (for the Plex
    buttons), and messages about data files that were broken and set aside.
    """
    settings = load_settings()
    return {
        "plex_ready": plex_signed_in(settings),
        "backdoor_open": plexbackdoor.is_open(settings),  # backdoor
        "file_notices": take_notices(),
        "unreviewed_errors": errorlog.unreviewed_errors(),
        "has_errors": errorlog.has_errors(),
        "show_adult_tab": role_connected(settings, "adult"),
        "show_music_tab": role_connected(settings, "music"),
        "show_comics_tab": role_connected(settings, "comics"),
        "theme_lock": theming.resolve_lock(settings.get("theme_lock", {})),
    }


@app.template_filter("size")
def format_size(num_bytes):
    """1536000000 -> '1.5 GB' for the pages."""
    for unit in ("B", "KB", "MB", "GB"):
        if num_bytes < 1000:
            return f"{num_bytes:.0f} {unit}" if unit == "B" else f"{num_bytes:.1f} {unit}"
        num_bytes /= 1000
    return f"{num_bytes:.2f} TB"


@lru_cache(maxsize=2000)
def make_thumbnail(path_string, modified_time):
    """Return a small JPEG of a photo as bytes. Results are remembered
    (cached), so each thumbnail is only built once."""
    with Image.open(path_string) as img:
        img.draft("RGB", THUMB_SIZE)
        img = ImageOps.exif_transpose(img)
        img.thumbnail(THUMB_SIZE)
        buffer = io.BytesIO()
        img.convert("RGB").save(buffer, "JPEG", quality=80)
    return buffer.getvalue()


# ---------------------------------------------------------------- start page

def load_shortcuts():
    return load_settings()["shortcuts"]


def save_shortcuts(shortcuts):
    settings = load_settings()
    settings["shortcuts"] = shortcuts
    save_settings(settings)


@app.before_request
def first_run():
    """When the app first opens and setup isn't done, show the setup screen
    once. After that, Photo Scan works freely (it doesn't need any setup),
    so clicking it never bounces back here."""
    if (request.endpoint == "start" and not load_settings()["setup_done"]
            and not session.get("saw_setup")):
        return redirect(url_for("settings"))


def photo_results_context():
    """Everything the photo results section needs, or {} if there's no scan yet."""
    results = load_results()
    if results is None:
        return {}
    for group in results["groups"]:
        for file in group["files"]:
            file["is_video"] = Path(file["path"]).suffix.lower() in VIDEO_TYPES
    kinds = [group["kind"] for group in results["groups"]]
    return {
        "results": results,
        "result_sections": [
            (title, [g for g in results["groups"] if g["kind"] == kind])
            for kind, title in SECTIONS.items()
        ],
        "to_move": len(list(files_to_move(results))),
        "can_undo": bool(load_moves()),
        "empty_folders": results.get("empty_folders", []),
        "summary": {
            "folder": results["folder"],
            "scanned_at": results["scanned_at"].replace("T", " "),
            "counts": results["counts"],
            "groups": {kind: kinds.count(kind) for kind in SECTIONS},
        },
    }


_cleanup_done = False


def ensure_review_cleanup():
    """Once per app load, forget files the user deleted out of _review.

    Runs the first time a page is viewed (so it happens in the worker process,
    not the auto-reloader's parent) and never blocks the page: any trouble is
    logged as a normal error, not shown to the user.
    """
    global _cleanup_done
    if _cleanup_done:
        return
    _cleanup_done = True
    try:
        reviewcleanup.clean_all(load_settings())
    except Exception as error:  # cleanup must never stop the app from loading
        errorlog.record_error("cleaning up deleted review files", error)


@app.route("/")
def start():
    """PHOTO SCAN: choose a folder, scan it, and review the results below."""
    ensure_review_cleanup()
    return render_template("start.html", shortcuts=load_shortcuts(), sections=SECTIONS,
                           plex_photos=plex_photo_folders(load_settings()),
                           scanned=load_results() is not None,
                           **photo_results_context())


@app.post("/shortcuts")
def add_shortcut():
    path = (request.json or {}).get("path", "").strip()
    if not path or not Path(path).is_dir():
        return {"error": "Not a folder"}, 400
    shortcuts = load_shortcuts()
    if path not in [s["path"] for s in shortcuts]:
        shortcuts.append({"name": Path(path).name or path, "path": path})
        save_shortcuts(shortcuts)
    return {"ok": True}


@app.post("/shortcuts/<int:index>/delete")
def delete_shortcut(index):
    shortcuts = load_shortcuts()
    if 0 <= index < len(shortcuts):
        shortcuts.pop(index)
        save_shortcuts(shortcuts)
    return {"ok": True}


# Folder picking happens in the browser via /browse-dirs (dirbrowse.py) so it works
# headless and from another machine -- a native OS dialog would only appear on the
# server's own screen.


@app.post("/browse-dirs")
def browse_dirs():
    """List the server's subdirectories for the in-app web folder browser
    (works headless/remote, unlike the native picker above)."""
    data = request.get_json(silent=True) or {}
    return dirbrowse.list_dirs(data.get("path") or None)


# ---------------------------------------------------------------- setup screen
# Radarr and Sonarr are set up the same way: address, API key, root folders
# and how this computer reaches them. Saved to settings.json. API keys are
# never sent back to the browser.

@app.route("/help")
def help_page():
    """The in-app Help & Install guide (rendered from docs/)."""
    return render_template("help.html",
                           help_html=helpdocs.load("HELP.md"),
                           install_html=helpdocs.load("INSTALL.md"),
                           help_toc=helpdocs.contents("HELP.md"),
                           install_toc=helpdocs.contents("INSTALL.md"))


@app.route("/setup")
def setup_redirect():
    """The Setup tab was renamed to Settings; keep old links working."""
    return redirect(url_for("settings"))


@app.route("/settings")
def settings():
    settings = load_settings()
    services = [
        {
            "key": service,
            "role": providers.role_of(service),
            **details,
            "url": settings[service]["url"],
            "key_hint": mask(settings[service]["api_key"]),
            "path_map": settings[service]["path_map"],
            "move_to": settings[service].get("move_to", ""),
        }
        for service, details in SERVICES.items()
    ]
    # Per-role provider pickers: options (available first, planned shown as
    # "coming soon") and the provider currently chosen for the role.
    pickers = {
        role: {"name": providers.ROLES[role]["name"],
               "blurb": providers.ROLES[role]["blurb"],
               "options": providers.options_for(role),
               "selected": settings["roles"].get(role, "")}
        for role in providers.ROLES
    }
    plex_settings = settings["plex"]
    jellyfin_settings = settings.get("jellyfin", {})
    session["saw_setup"] = True  # don't force Photo Scan back here again
    return render_template(
        "setup.html",
        help_toc=helpdocs.contents("HELP.md"),
        services=services,
        pickers=pickers,
        plex={
            "url": plex_settings["url"],
            "signed_in": bool(plex_settings["token"]),
            "backdoor": plexbackdoor.is_open(settings),  # backdoor
            "path_map": plex_settings["path_map"],
            "rescan_after_move": plex_settings["rescan_after_move"],
        },
        jellyfin={
            "url": jellyfin_settings.get("url", ""),
            "key_hint": mask(jellyfin_settings.get("api_key", "")),
            "path_map": jellyfin_settings.get("path_map", {}),
            "rescan_after_move": jellyfin_settings.get("rescan_after_move", True),
        },
        first_run=not settings["setup_done"],
        network_prefix=network_prefix(),
        backdoor_enabled=plexbackdoor.ENABLED,  # backdoor
        apikey_enabled=arrkey.ENABLED,  # apikey
        netscan_enabled=netscan.ENABLED,  # netscan
        key_store=vault.store_name() if vault.available() else None,
        media_details=settings["media_details"],
        has_ffprobe=bool(ffprobe_path()),
        can_get_ffmpeg=ffmpegsetup.can_download(),
        ffmpeg_size=ffmpegsetup.size_hint(),
        bug_report_repo=settings["bug_report_repo"],
        error_count=len(errorlog.all_errors()),
    )


def service_or_404(service):
    if service not in SERVICES:
        abort(404)
    return SERVICES[service]["name"]


def connection_details(service, form):
    """Return (url, api_key) from the page, using the saved key if the box was left blank."""
    url = arr.normalize_url(form.get("url", ""))
    api_key = form.get("api_key", "").strip() or load_settings()[service]["api_key"]
    return url, api_key


def _probe_provider(service, url, api_key):
    """(status info, root folders) for a provider, dispatching by its API dialect
    so TEST CONNECTION / GRAB KEY work for Lidarr (/api/v1) and Mylar3 (?cmd=),
    not just the Servarr /api/v3 apps."""
    kind = providers.PROVIDERS.get(service, {}).get("kind")
    name = providers.PROVIDERS.get(service, {}).get("name", service)
    if kind == "lidarr":
        return lidarr.status(url, api_key), lidarr.root_folders(url, api_key)
    if kind == "mylar":
        return mylar.status(url, api_key), []          # Mylar3 has no rootfolder list; map by hand
    return arr.status(url, api_key, name), arr.root_folders(url, api_key, name)


@app.post("/settings/probe-network")  # netscan
def setup_probe_network():
    """Scan this computer's own /24 for Radarr, Sonarr and Plex."""
    if not netscan.ENABLED:
        abort(404)
    result = netscan.scan()
    if "error" in result:
        return result, 400
    return result


@app.post("/settings/<service>/probe-key")  # apikey
def setup_probe_key(service):
    """Read the API key from Radarr/Sonarr when it trusts this network."""
    app_name = service_or_404(service)
    if not arrkey.ENABLED:
        abort(404)
    url = arr.normalize_url((request.json or {}).get("url", ""))
    if not url:
        return {"error": f"Enter {app_name}'s address first"}, 400
    try:
        key = arrkey.read_key(url, app_name)
    except arr.ArrError as error:
        return {"error": str(error)}, 400
    if not key:
        return {"found": False}, 200
    # Confirm the key actually works before handing it back (dialect-aware).
    try:
        info, _ = _probe_provider(service, url, key)
    except arr.ArrError:
        return {"found": False}, 200
    return {"found": True, "api_key": key, "version": info.get("version", "?")}


@app.post("/settings/<service>/test")
def setup_test(service):
    app_name = service_or_404(service)
    url, api_key = connection_details(service, request.json or {})
    try:
        info, folders = _probe_provider(service, url, api_key)
    except arr.ArrError as error:
        return {"error": str(error)}, 400
    # If the app runs on the same computer as Radarr/Sonarr (or they use a
    # network path like \\server\share), their own path works here as-is.
    return {
        "version": info.get("version", "?"),
        "root_folders": [
            {"path": folder, "reachable": reachable(folder), "host": network_host(folder)}
            for folder in folders
        ],
    }


def reachable(path):
    """True if this computer can open the folder."""
    return bool(path) and Path(path).is_dir()


@app.post("/settings/try-host")
def setup_try_host():
    """Try network paths with a different server address.

    For a NAS with two addresses: Radarr may use one that only the server can
    reach, while this computer needs the other.
    """
    form = request.json or {}
    new_host = form.get("host", "").strip()
    if not new_host:
        return {"error": "Enter an address"}, 400
    attempts = []
    for path in form.get("paths", []):
        suggestion = swap_host(path, new_host)
        attempts.append({"path": path, "suggestion": suggestion, "reachable": reachable(suggestion)})
    return {"attempts": attempts}


@app.post("/settings/check-path")
def setup_check_path():
    path = (request.json or {}).get("path", "").strip()
    return {"exists": reachable(path)}


@app.post("/settings/save")
def setup_save():
    """Save every service at once. A service left completely blank is fine."""
    form = (request.json or {}).get("services", {})
    settings = load_settings()
    key_hints = {}
    for service in SERVICES:
        page = form.get(service) or {}
        url, api_key = connection_details(service, page)
        settings[service] = {
            "url": url,
            "api_key": api_key,
            "path_map": {
                server_path: pc_path.strip()
                for server_path, pc_path in (page.get("path_map") or {}).items()
            },
            "move_to": str(((request.json or {}).get("move_to") or {}).get(service, "")).strip(),
        }
        key_hints[service] = mask(api_key)
    plex_page = (request.json or {}).get("plex") or {}
    settings["plex"].update({
        "url": plex.normalize_url(plex_page.get("url", "")),
        "path_map": {
            server_path: pc_path.strip()
            for server_path, pc_path in (plex_page.get("path_map") or {}).items()
        },
        "rescan_after_move": bool(plex_page.get("rescan_after_move", True)),
    })  # the token is never taken from the page; only sign-in sets it
    jelly = form.get("jellyfin") or {}
    jkey = (jelly.get("api_key") or "").strip() or settings.get("jellyfin", {}).get("api_key", "")
    settings["jellyfin"] = {
        "url": jellyfin.normalize_url(jelly.get("url", "")),
        "api_key": jkey,
        "path_map": {
            server_path: pc_path.strip()
            for server_path, pc_path in (jelly.get("path_map") or {}).items()
        },
        "rescan_after_move": bool(jelly.get("rescan_after_move", True)),
    }
    key_hints["jellyfin"] = mask(jkey)
    repo = str((request.json or {}).get("bug_report_repo", settings["bug_report_repo"])).strip().strip("/")
    if repo.startswith("https://github.com/"):
        repo = repo[len("https://github.com/"):]
    settings["bug_report_repo"] = repo
    if (request.json or {}).get("media_details") in ("button", "auto"):
        settings["media_details"] = request.json["media_details"]
    roles_in = (request.json or {}).get("roles") or {}
    roles = settings.get("roles", {}) or {}
    for role in providers.ROLES:
        chosen = roles_in.get(role, "")
        roles[role] = chosen if (chosen and providers.role_of(chosen) == role
                                 and providers.is_available(chosen)) else ""
    settings["roles"] = roles
    settings["setup_done"] = True
    save_settings(settings)
    return {"ok": True, "key_hints": key_hints}


@app.post("/settings/theme")
def setup_theme():
    """Save the lock-to-one-colour setting. The page applies the colour live
    first; this only persists the choice (or clears it)."""
    body = request.json or {}
    enabled = bool(body.get("enabled"))
    mode = body.get("mode", "green")
    if mode not in theming.MODES:
        mode = "green"
    custom = theming.clean_hex(body.get("custom", "")) if mode == "custom" else ""
    if mode == "custom" and not custom:
        return {"ok": False, "error": "That isn\u0027t a valid hex colour."}, 400
    settings = load_settings()
    settings["theme_lock"] = {"enabled": enabled, "mode": mode, "custom": custom}
    save_settings(settings)
    return {"ok": True, "theme": theming.resolve_lock(settings["theme_lock"])}


# ---- Get ffprobe for the user (no winget/Homebrew; downloads an LGPL build) ----
ffmpeg_job = {"running": False, "log": [], "done": False, "error": None}


@app.post("/settings/get-ffmpeg")
def get_ffmpeg():
    """DOWNLOAD FFMPEG button: fetch an LGPL ffprobe into the app's bin folder."""
    if ffprobe_path():
        return {"ok": True, "message": "ffprobe is already available"}
    if not ffmpegsetup.can_download():
        return {"error": "Automatic download isn't available on this system yet. "
                         "Install FFmpeg yourself and it'll be found on PATH."}, 400
    if ffmpeg_job["running"]:
        return {"error": "A download is already running"}, 409

    def progress(message):
        ffmpeg_job["log"].append(message)

    def worker():
        try:
            ffmpegsetup.download(progress)
            ffmpeg_job["done"] = True
        except ffmpegsetup.FFmpegError as error:
            ffmpeg_job["error"] = str(error)          # expected problem, not a bug
        except Exception as error:                     # anything unexpected: log it
            ffmpeg_job["error"] = str(error)
            errorlog.record_error("downloading ffprobe", error, load_settings())
        finally:
            ffmpeg_job["running"] = False

    ffmpeg_job.update(running=True, log=[], done=False, error=None)
    threading.Thread(target=worker, daemon=True).start()
    return {"ok": True, "started": True, "size_hint": ffmpegsetup.size_hint()}


@app.route("/settings/get-ffmpeg/status")
def get_ffmpeg_status():
    since = request.args.get("since", 0, type=int)
    return {
        "lines": ffmpeg_job["log"][since:],
        "running": ffmpeg_job["running"],
        "done": ffmpeg_job["done"],
        "error": ffmpeg_job["error"],
        "has_ffprobe": bool(ffprobe_path()),
    }


# ---- Plex: PIN sign-in and connection test

@app.post("/settings/plex/signin")
def plex_signin_start():
    """Ask plex.tv for a PIN; the page opens Plex's approval page in a new tab."""
    try:
        pin_id, page = plex.start_pin(plex_client_id())
    except plex.PlexError as error:
        return {"error": str(error)}, 400
    return {"pin_id": pin_id, "page": page}


@app.route("/settings/plex/signin/<int:pin_id>")
def plex_signin_check(pin_id):
    """Called every few seconds by the page until you've approved the PIN."""
    try:
        token = plex.check_pin(plex_client_id(), pin_id)
    except plex.PlexError as error:
        return {"error": str(error)}, 400
    if not token:
        return {"signed_in": False}
    settings = load_settings()
    settings["plex"]["token"] = token  # saved straight away, never sent to the page
    save_settings(settings)
    return {"signed_in": True}


@app.post("/settings/plex/signout")
def plex_signout():
    settings = load_settings()
    settings["plex"]["token"] = ""
    save_settings(settings)
    return {"ok": True}


@app.post("/settings/plex/backdoor")  # backdoor
def plex_backdoor_probe():
    """Knock on Plex without a token and remember whether it let us in."""
    if not plexbackdoor.ENABLED:
        abort(404)
    url = plex.normalize_url((request.json or {}).get("url", ""))
    if not url:
        return {"error": "Enter your Plex server's address first"}, 400
    try:
        is_open = plexbackdoor.probe(url, plex_client_id())
    except plex.PlexError as error:
        return {"error": str(error)}, 400
    settings = load_settings()
    settings["plex"]["backdoor"] = is_open
    save_settings(settings)
    return {"open": is_open, "network": network_prefix()}


@app.post("/settings/plex/test")
def plex_test():
    settings = load_settings()
    url = plex.normalize_url((request.json or {}).get("url", ""))
    token = settings["plex"]["token"]
    if not token and not plexbackdoor.is_open(settings):  # backdoor: no token needed when open
        return {"error": "Sign in with Plex first"}, 400
    try:
        name, version = plex.server_info(url, plex_client_id(), token)
        found = plex.libraries(url, plex_client_id(), token)
    except plex.PlexError as error:
        return {"error": str(error)}, 400
    for library in found:
        library["folders"] = [
            {"path": folder, "reachable": reachable(folder), "host": network_host(folder)}
            for folder in library["folders"]
        ]
    return {"name": name, "version": version, "libraries": found}


@app.post("/settings/jellyfin/test")
def jellyfin_test():
    """Validate the Jellyfin address + API key and list its library folders.
    Returns the same shape the generic service panel expects (root_folders)."""
    settings = load_settings()
    url = jellyfin.normalize_url((request.json or {}).get("url", ""))
    api_key = ((request.json or {}).get("api_key", "") or "").strip() or settings.get("jellyfin", {}).get("api_key", "")
    try:
        name, version = jellyfin.server_info(url, api_key)
        libs = jellyfin.libraries(url, api_key)
    except jellyfin.JellyfinError as error:
        return {"error": str(error)}, 400
    folders, seen = [], set()
    for lib in libs:
        for folder in lib["folders"]:
            if folder in seen:
                continue
            seen.add(folder)
            folders.append({"path": folder, "reachable": reachable(folder), "host": network_host(folder)})
    return {"name": name, "version": version, "root_folders": folders}


@app.post("/settings/skip")
def setup_skip():
    settings = load_settings()
    settings["setup_done"] = True
    save_settings(settings)
    return {"ok": True}


# ---------------------------------------------------------------- scanning
# A scan can take minutes, so it runs in a background thread while the page
# asks for new log lines every half second.

scan_job = {"running": False, "log": [], "error": None, "error_id": None}


def run_in_background(work):
    """Run work(progress) in a background thread, collecting its log lines.

    Used by both the photo scan and the movie scan. Only one runs at a time.
    """
    def progress(message):
        scan_job["log"].append(f"{datetime.now():%H:%M:%S}  {message}")

    def worker():
        try:
            work(progress)
        except Exception as error:
            scan_job["error"] = str(error)
            progress(f"ERROR: {error}")
            try:
                scan_job["error_id"] = errorlog.record_error(
                    "background scan", error, load_settings(), recent_log=scan_job["log"])
            except Exception:
                pass  # never let logging hide the original problem
        finally:
            scan_job["running"] = False

    scan_job.update(running=True, log=[], error=None, error_id=None)
    threading.Thread(target=worker, daemon=True).start()


def photo_scan(folder, progress):
    save_results(run_scan(folder, progress))
    make_thumbnail.cache_clear()


@app.post("/scan")
def start_scan():
    folder = (request.json or {}).get("folder", "").strip()
    if scan_job["running"]:
        return {"error": "A scan is already running"}, 409
    if not folder or not Path(folder).is_dir():
        return {"error": f"Not a folder: {folder}"}, 400

    run_in_background(lambda progress: photo_scan(folder, progress))
    return {"ok": True}


@app.route("/scan/status")
def scan_status():
    since = request.args.get("since", 0, type=int)
    return {
        "lines": scan_job["log"][since:],
        "running": scan_job["running"],
        "error": scan_job["error"],
        "error_id": scan_job["error_id"],
    }


# ---------------------------------------------------------------- movies and TV
# Read-only: compares Radarr's movies / Sonarr's shows with their folders.
# Both use the same page (templates/media.html) with different wording.

# --------------------------------------------------------------- play a file
# PLAY button: stream a browser-playable file into the page frame; fall back to
# VLC's own window for anything the browser can't decode; if neither works,
# remember the file as unplayable so the button stays greyed. Files are reached
# by group id + index, never by a path from the browser.

def _play_target(kind, group_id, index):
    if kind not in MEDIA_PAGES:
        abort(404)
    results = MEDIA_PAGES[kind]["load"]()
    if results is None:
        abort(404)
    return media_disk_path(results, group_id, index)


@app.get("/<kind>/play/<int:group_id>/<int:index>")
def media_play_stream(kind, group_id, index):
    path = _play_target(kind, group_id, index)
    if not path.is_file():
        abort(404)
    mime = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
    return send_file(str(path), mimetype=mime, conditional=True)


@app.post("/<kind>/play-vlc/<int:group_id>/<int:index>")
def media_play_vlc(kind, group_id, index):
    path = _play_target(kind, group_id, index)
    if not path.is_file():
        return {"error": "File not found"}, 404
    return {"launched": playback.launch_vlc(path)}


@app.post("/<kind>/play-unplayable/<int:group_id>/<int:index>")
def media_play_unplayable(kind, group_id, index):
    playback.mark_unplayable(_play_target(kind, group_id, index))
    return {"ok": True}


def _stray_results(kind):
    if kind not in MEDIA_PAGES:
        abort(404)
    results = MEDIA_PAGES[kind]["load"]()
    if results is None:
        abort(404)
    return results


@app.get("/<kind>/play-stray/<int:index>")
def media_play_stray(kind, index):
    path = stray_disk_path(_stray_results(kind), index)
    if not path.is_file():
        abort(404)
    mime = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
    return send_file(str(path), mimetype=mime, conditional=True)


@app.post("/<kind>/play-stray-vlc/<int:index>")
def media_play_stray_vlc(kind, index):
    path = stray_disk_path(_stray_results(kind), index)
    if not path.is_file():
        return {"error": "File not found"}, 404
    return {"launched": playback.launch_vlc(path)}


@app.post("/<kind>/play-stray-unplayable/<int:index>")
def media_play_stray_unplayable(kind, index):
    playback.mark_unplayable(stray_registry_path(_stray_results(kind), index))
    return {"ok": True}


MEDIA_PAGES = {
    "movies": {
        "service": "radarr", "role": "movies", "library_type": "Movies", "app": "Radarr", "heading": "MOVIES", "things": "movie",
        "one_thing": "movie", "group_label": "movies", "count_key": "movies", "can_swap": True,
        "scan_url": "/movies/scan", "load": load_movie_results, "save": save_movie_results,
        "scan": lambda settings, progress: save_movie_results(with_details(run_movie_scan(settings, progress), progress)),
    },
    "tv": {
        "service": "sonarr", "role": "tv", "library_type": "TV", "app": "Sonarr", "heading": "TV SHOWS", "things": "TV show",
        "one_thing": "episode", "group_label": "episodes", "count_key": "shows", "can_swap": True,
        "scan_url": "/tv/scan", "load": load_tv_results, "save": save_tv_results,
        "scan": lambda settings, progress: save_tv_results(with_details(run_tv_scan(settings, progress), progress)),
    },
    "whisparr": {
        "service": "whisparr", "role": "adult", "library_type": "Adult", "app": "Whisparr",
        "heading": "ADULT", "things": "scene", "one_thing": "scene",
        "group_label": "scenes", "count_key": "scenes",
        "scan_url": "/whisparr/scan", "load": load_whisparr_results, "save": save_whisparr_results,
        "scan": lambda settings, progress: save_whisparr_results(with_details(run_whisparr_scan(settings, progress), progress)),
    },
    "music": {
        "service": "lidarr", "role": "music", "library_type": "Music", "app": "Lidarr",
        "heading": "MUSIC", "things": "track", "one_thing": "track",
        "count_label": "TRACKS",
        "group_label": "tracks", "count_key": "tracks",
        "col_res": "BITRATE", "col_codec": "FORMAT", "file_label": "AUDIO FILES",
        "scan_url": "/music/scan", "load": load_music_results, "save": save_music_results,
        "scan": lambda settings, progress: save_music_results(with_details(run_music_scan(settings, progress), progress)),
    },
    "comics": {
        "service": "mylar3", "role": "comics", "library_type": "Comics", "app": "Mylar3",
        "heading": "COMICS", "things": "comic", "one_thing": "comic",
        "group_label": "comics", "count_key": "comics",
        "file_label": "COMIC FILES", "simple_media": True,   # no playback, no ffprobe detail columns
        "scan_url": "/comics/scan", "load": load_comic_results, "save": save_comic_results,
        "scan": lambda settings, progress: save_comic_results(run_comic_scan(settings, progress)),
    },
}


def with_details(results, progress):
    """In "automatic" mode, read missing video details right after a scan."""
    if load_settings()["media_details"] == "auto":
        if ffprobe_path():
            add_details(results, progress)
        else:
            progress("Skipped reading video details: ffprobe not found (install FFmpeg)")
    return results


@app.template_filter("browser_playable")
def _tpl_browser_playable(name):
    """Jinja: 1 when it's worth the browser trying this file in the frame."""
    return playback.browser_can_try(name)


def unplayable_stray_keys(results):
    """Indices of strays the browser AND VLC couldn't play. Empty when VLC is
    installed (it can play anything), so the strays page stays cheap to render.
    """
    keys = set()
    if not results or playback.vlc_available():
        return keys
    for i, stray in enumerate(results.get("strays", [])):
        if stray.get("kind") == "empty folder":
            continue
        if playback.is_unplayable(Path(stray["path"])):
            keys.add(i)
    return keys


def unplayable_keys(results):
    """"group:index" keys for files the browser AND VLC couldn't play.

    Only meaningful when VLC is missing: with VLC installed every file is
    playable in VLC's window, so nothing is greyed out.
    """
    keys = set()
    if not results or playback.vlc_available():
        return keys
    for group in results["groups"]:
        for i, file in enumerate(group["files"]):
            path = Path(file["moved_to"]) if file.get("moved_to") else Path(group["folder"]) / file["name"]
            if playback.is_unplayable(path):
                keys.add("%s:%s" % (group["id"], i))
    return keys


def media_page(kind):
    ensure_review_cleanup()
    page = MEDIA_PAGES[kind]
    settings = load_settings()
    configured = libmanager.configured(settings, page["role"])
    # Context-aware manager name: the provider actually chosen for this role, or
    # the page's default when none is selected yet. manager_selected gates the
    # "<app> CROSS-CHECK" wording so an unconfigured tab reads as just its content.
    selected = libmanager.provider_type(settings, page["role"])
    active_app = providers.PROVIDERS[selected]["name"] if selected else page["app"]
    # The blurb follows the chosen provider too (or the role's default when none).
    about_key = selected or (providers.available_for(page["role"]) or [""])[0]
    about = providers.PROVIDERS.get(about_key, {}).get("about", "")
    results = page["load"]()
    _, plan = media_move_plan(kind, results, settings) if results else (results, [])
    verify_estimates = {}
    if results:
        for group in results.get("groups", []):
            if group.get("verify_sampled"):
                total_bytes = sum(file.get("size", 0) for file in group["files"])
                verify_estimates[group["id"]] = perf.estimate_label(total_bytes)
    return render_template("media.html", page=page, kind=kind, results=results, configured=configured,
                           active_app=active_app, manager_selected=bool(selected), about=about,
                           verify_estimates=verify_estimates,
                           needs_details=(0 if page.get("simple_media") else count_needing_details(results)), has_ffprobe=bool(ffprobe_path()),
                           to_move=len(plan), tracked_to_move=mediamover.tracked_in(plan),
                           can_undo=bool(mediamover.load_moves(kind)),
                           move_default=(libmanager.config(settings, page["role"]) or {}).get("move_to", ""),
                           vlc_ready=playback.vlc_available(),
                           unplayable=unplayable_keys(results),
                           unplayable_strays=unplayable_stray_keys(results),
                           library_shortcuts=media_library_folders(settings, page["library_type"]))


@app.post("/<kind>/details")
def read_details(kind):
    """GET DETAILS button: fill in resolution, codec and length with ffprobe."""
    if kind not in MEDIA_PAGES:
        abort(404)
    if scan_job["running"]:
        return {"error": "A scan is already running"}, 409
    if not ffprobe_path():
        return {"error": "ffprobe not found. Use GET FFMPEG in Setup to add it."}, 400
    page = MEDIA_PAGES[kind]
    if page["load"]() is None:
        return {"error": "Scan first"}, 400

    def work(progress):
        results = page["load"]()
        add_details(results, progress)
        page["save"](results)

    run_in_background(work)
    return {"ok": True}


def start_media_scan(kind):
    page = MEDIA_PAGES[kind]
    if scan_job["running"]:
        return {"error": "A scan is already running"}, 409
    settings = load_settings()
    if not libmanager.configured(settings, page["role"]):
        return {"error": f"Connect {page['app']} and map its folders in SETUP first"}, 400
    run_in_background(lambda progress: page["scan"](settings, progress))
    return {"ok": True}


# ------------------------------------------------- removing empty stray folders
# "Empty" means no video files; posters, subtitles or .nfo files may remain.
# Only folders listed by the last scan are ever deleted, each one re-checked
# for video right before deleting. Deleting is permanent (no undo).

def empty_stray_folders(kind):
    """Empty stray folders from the last scan that are still safe to delete."""
    page = MEDIA_PAGES[kind]
    results = page["load"]()
    settings = load_settings()
    roots = {folder_key(local) for local in settings[page["service"]]["path_map"].values() if local}
    folders = []
    for stray in (results or {}).get("strays", []):
        if stray.get("kind") != "empty folder":
            continue
        path = Path(stray["path"])
        # Must still exist, and sit directly inside one of the mapped root folders.
        if not path.is_dir() or folder_key(path.parent) not in roots:
            continue
        suggestion = stray.get("suggestion") or {}
        match = ({"app_id": suggestion["app_id"], "title": suggestion.get("title", ""), "year": suggestion.get("year"),
                  "folder": suggestion.get("folder", "")} if suggestion.get("app_id") else None)
        folders.append({"name": stray["name"], "path": str(path), "match": match, **folder_contents(path)})
    return folders


@app.route("/<kind>/empty-folders")
def list_empty_folders(kind):
    if kind not in MEDIA_PAGES:
        abort(404)
    folders = [f for f in empty_stray_folders(kind) if not f["has_video"]]
    return {"folders": folders}


@app.post("/<kind>/empty-folders/delete")
def delete_empty_folders(kind):
    if kind not in MEDIA_PAGES:
        abort(404)
    wanted = set((request.json or {}).get("paths", []))
    allowed = {f["path"]: f for f in empty_stray_folders(kind)}
    deleted, skipped = [], []
    for path in wanted:
        folder = allowed.get(path)
        if folder is None:
            skipped.append({"path": path, "reason": "not in the scan's list of empty folders"})
            continue
        if folder_contents(path)["has_video"]:  # checked again, right now
            skipped.append({"path": path, "reason": "it contains video now"})
            continue
        try:
            shutil.rmtree(path)
            deleted.append(path)
        except OSError as error:
            skipped.append({"path": path, "reason": str(error)})

    # Take the deleted folders out of the saved results.
    page = MEDIA_PAGES[kind]
    results = page["load"]()
    if results and deleted:
        gone = set(deleted)
        results["strays"] = [s for s in results["strays"] if s["path"] not in gone]
        results["counts"]["strays"] = len(results["strays"])
        page["save"](results)
    notes = media_rescans(kind, load_settings()) if deleted else []
    return {"deleted": len(deleted), "skipped": skipped, "notes": notes}


@app.route("/photos/empty-folders")
def list_photo_empty_folders():
    """Empty folders found by the photo scan that are still safe to delete."""
    results = load_results()
    if not results:
        return {"folders": []}
    folder = Path(results["folder"])
    out = []
    for entry in results.get("empty_folders", []):
        path = Path(entry["path"])
        if path.is_dir() and folder in path.parents and not folder_has_media(path):
            out.append({"name": entry["name"], "path": str(path), **folder_contents(path)})
    return {"folders": out}


@app.post("/photos/empty-folders/delete")
def delete_photo_empty_folders():
    results = load_results()
    if not results:
        return {"deleted": 0, "skipped": []}
    folder = Path(results["folder"])
    allowed = {e["path"] for e in results.get("empty_folders", [])}
    wanted = set((request.json or {}).get("paths", []))
    deleted, skipped = [], []
    for path in wanted:
        p = Path(path)
        if path not in allowed or folder not in p.parents:
            skipped.append({"path": path, "reason": "not in the scan's empty-folder list"})
            continue
        if folder_has_media(p):  # re-checked right now
            skipped.append({"path": path, "reason": "it has photos or videos now"})
            continue
        try:
            shutil.rmtree(p)
            deleted.append(path)
        except OSError as error:
            skipped.append({"path": path, "reason": str(error)})
    if deleted:
        gone = set(deleted)
        results["empty_folders"] = [e for e in results.get("empty_folders", []) if e["path"] not in gone]
        save_results(results)
    return {"deleted": len(deleted), "skipped": skipped, "notes": []}


# ------------------------------------------------------------ rescans
# Buttons on the MOVIES, TV and PHOTO RESULTS pages, plus an automatic Plex
# rescan of the cleaned folder after moving photos.

def plex_signed_in(settings):
    # Kept for callers; now role-aware (the active media server), Plex included.
    return mediaserver.signed_in(settings)


_plex_photo_cache = {}  # (url, token, path_map) -> (time, [local folders]); 5-min cache


def plex_photo_folders(settings):
    """Local folders of the Plex Photos library, mapped to this computer and
    reachable. Empty when Plex isn't set up with a photo library. Cached so the
    photo page doesn't call Plex on every load."""
    if mediaserver.provider_type(settings) != "plex" or not plex_signed_in(settings):
        return []
    config = settings["plex"]
    key = (config["url"], config.get("token", ""), tuple(sorted(config["path_map"].items())))
    hit = _plex_photo_cache.get(key)
    if hit and time.time() - hit[0] < 300:
        return hit[1]
    folders = []
    try:
        for library in plex.libraries(config["url"], plex_client_id(), config["token"], timeout=3):
            if library["type"] != "Photos":
                continue
            for server_folder in library["folders"]:
                local = translate(server_folder, config["path_map"])
                if local and reachable(str(local)) and str(local) not in folders:
                    folders.append(str(local))
    except plex.PlexError:
        folders = hit[1] if hit else []
    _plex_photo_cache[key] = (time.time(), folders)
    return folders


_media_library_cache = {}  # (ptype, url, type, path_map) -> (time, [{name, path}]); 5-min cache


def media_library_folders(settings, library_type):
    """Local, reachable folders of the active media server's libraries of
    `library_type` ("Movies"/"TV"), as [{name, path}] shortcuts for folder scans.

    Works for whichever media server is set (Plex or Jellyfin). Cached so the
    media page doesn't call the server on every load. Empty when none apply.
    """
    if not mediaserver.signed_in(settings):
        return []
    config = mediaserver.config(settings) or {}
    path_map = config.get("path_map", {})
    key = (mediaserver.provider_type(settings), config.get("url", ""),
           library_type, tuple(sorted(path_map.items())))
    hit = _media_library_cache.get(key)
    if hit and time.time() - hit[0] < 300:
        return hit[1]
    shortcuts = []
    try:
        for library in mediaserver.libraries(settings, timeout=3):
            if library["type"] != library_type:
                continue
            for server_folder in library["folders"]:
                local = translate(server_folder, path_map)
                if local and reachable(str(local)) and not any(s["path"] == str(local) for s in shortcuts):
                    shortcuts.append({"name": library["title"], "path": str(local)})
    except (plex.PlexError, jellyfin.JellyfinError, mediaserver.NotSupported):
        shortcuts = hit[1] if hit else []
    _media_library_cache[key] = (time.time(), shortcuts)
    return shortcuts


def rescan_plex(settings, library_type, local_folder=None):
    """Ask Plex to rescan its libraries of one type ("Photos", "Movies", "TV").

    With `local_folder`, only the library containing that folder is rescanned,
    and only that folder. Returns a message for the page.
    """
    config = mediaserver.config(settings) or {}
    client_id = plex_client_id()
    found = [lib for lib in plex.libraries(config["url"], client_id, config["token"])
             if lib["type"] == library_type]
    if not found:
        return f"PLEX HAS NO {library_type.upper()} LIBRARY"

    if local_folder is None:
        for library in found:
            plex.refresh(config["url"], client_id, config["token"], library["key"])
        return f"PLEX IS RESCANNING: {', '.join(lib['title'] for lib in found)}"

    server_path = to_server_path(local_folder, config["path_map"])
    if server_path is None:
        return "PLEX NOT ASKED TO RESCAN: THIS FOLDER ISN'T MAPPED IN THE SETTINGS PLEX SECTION"
    for library in found:
        if any(folder_key(server_path).startswith(folder_key(f)) for f in library["folders"]):
            plex.refresh(config["url"], client_id, config["token"], library["key"], path=server_path)
            return f"PLEX IS RESCANNING {server_path}"
    return "PLEX NOT ASKED TO RESCAN: NO PLEX LIBRARY USES THIS FOLDER"


def media_server_rescan(settings, library_type, local_folder=None):
    """Ask the active media server to rescan after a move. Returns a note, or None.

    Plex supports a targeted refresh of one folder; Jellyfin/Emby only have a
    whole-library refresh, so `library_type`/`local_folder` are ignored for them.
    """
    ptype = mediaserver.provider_type(settings)
    if ptype == "plex":
        return rescan_plex(settings, library_type, local_folder)
    if ptype in ("jellyfin", "emby"):
        cfg = mediaserver.config(settings) or {}
        jellyfin.refresh(cfg["url"], cfg.get("api_key", ""))
        return f"{ptype.upper()} IS RESCANNING ITS LIBRARIES"
    return None


@app.post("/<kind>/scan-folder")
def start_folder_scan(kind):
    """Scan any folder of movies or TV shows: no Radarr/Sonarr needed."""
    if kind not in MEDIA_PAGES:
        abort(404)
    if scan_job["running"]:
        return {"error": "A scan is already running"}, 409
    folder = (request.json or {}).get("folder", "").strip()
    if not folder or not Path(folder).is_dir():
        return {"error": f"Not a folder: {folder}"}, 400
    page = MEDIA_PAGES[kind]

    def work(progress):
        library = None
        if kind in ("movies", "tv"):
            settings = load_settings()
            try:   # identify files against Radarr/Sonarr when one is connected
                items = (libmanager.movies if kind == "movies" else libmanager.series)(settings, page["role"])
                library = id_index(items)
                progress(f"Read {len(items)} titles from {page['app']} to identify files")
            except Exception as error:
                progress(f"Files won't be identified ({page['app']} not available: {error})")
        page["save"](with_details(
            run_folder_scan(folder, kind, progress, FingerprintCache(), library), progress))

    run_in_background(work)
    return {"ok": True}


@app.route("/movies")
def movies_page():
    return media_page("movies")


@app.post("/movies/scan")
def start_movie_scan():
    return start_media_scan("movies")


@app.route("/tv")
def tv_page():
    return media_page("tv")


@app.post("/tv/scan")
def start_tv_scan():
    return start_media_scan("tv")


@app.route("/whisparr")
def whisparr_page():
    if not role_connected(load_settings(), "adult"):
        return redirect("/settings")
    return media_page("whisparr")


@app.post("/whisparr/scan")
def start_whisparr_scan():
    return start_media_scan("whisparr")


@app.route("/music")
def music_page():
    if not role_connected(load_settings(), "music"):
        return redirect("/settings")
    return media_page("music")


@app.post("/music/scan")
def start_music_scan():
    return start_media_scan("music")


@app.route("/comics")
def comics_page():
    if not role_connected(load_settings(), "comics"):
        return redirect("/settings")
    return media_page("comics")


@app.post("/comics/scan")
def start_comic_scan():
    return start_media_scan("comics")


# ------------------------------------------------- acting on movie/TV results

def media_roots(results, settings, service):
    """The root folders to move within: the one scanned folder in folder mode,
    otherwise the service's mapped root folders."""
    if results and results.get("mode") == "folder":
        return [Path(results["folder"])]
    return mediamover.root_folders(settings, service)


def media_move_plan(kind, results=None, settings=None):
    page = MEDIA_PAGES[kind]
    results = results if results is not None else page["load"]()
    settings = settings if settings is not None else load_settings()
    if not results:
        return results, []
    roots = media_roots(results, settings, page["service"])
    return results, list(mediamover.things_to_move(results, roots))


def media_group_file(results, group_id, index):
    for group in results.get("groups", []):
        if group["id"] == group_id and 0 <= index < len(group["files"]):
            return group["files"][index]
    abort(404)


@app.post("/<kind>/toggle/<int:group_id>/<int:index>")
def media_toggle(kind, group_id, index):
    """Flip one movie/TV file between KEEP and MOVE."""
    if kind not in MEDIA_PAGES:
        abort(404)
    page = MEDIA_PAGES[kind]
    results = page["load"]()
    file = media_group_file(results, group_id, index)
    if file.get("moved_to"):
        return {"error": "Already moved"}, 409
    file["keep"] = not file["keep"]
    page["save"](results)
    _, plan = media_move_plan(kind, results)
    return {"keep": file["keep"], "to_move": len(plan), "tracked_to_move": mediamover.tracked_in(plan)}


@app.post("/<kind>/stray-move")
def media_stray_move(kind):
    """Tick or untick a stray folder/file for moving."""
    if kind not in MEDIA_PAGES:
        abort(404)
    page = MEDIA_PAGES[kind]
    data = request.json or {}
    path, wanted = data.get("path"), bool(data.get("move"))
    results = page["load"]()
    changed = False
    for stray in (results or {}).get("strays", []):
        if stray["path"] == path and not stray.get("moved_to") and stray.get("kind") != "empty folder":
            stray["move"] = wanted
            changed = True
    if not changed:
        return {"error": "That stray isn't in the current scan"}, 404
    page["save"](results)
    _, plan = media_move_plan(kind, results)
    return {"move": wanted, "to_move": len(plan), "tracked_to_move": mediamover.tracked_in(plan)}


@app.post("/<kind>/move")
def media_move(kind):
    """Move everything ticked. Default: the per-app folder (or _review if unset).
    mode "location": into a browsed folder, for relocating / fixing the library."""
    if kind not in MEDIA_PAGES:
        abort(404)
    page = MEDIA_PAGES[kind]
    settings = load_settings()
    data = request.json or {}
    if data.get("mode") == "location":
        destination = str(data.get("path", "")).strip()
        if not destination or not Path(destination).is_dir():
            return {"error": "Pick a folder to move into"}, 400
    else:
        destination = settings[page["service"]].get("move_to", "").strip() or None
    results, plan = media_move_plan(kind, settings=settings)
    if not plan:
        return {"moved": 0, "notes": ["NOTHING TICKED TO MOVE"]}
    count, notes = mediamover.apply_moves(results, settings, page["service"], plan, destination)
    page["save"](results)
    where = destination if destination else "_REVIEW"
    notes = [f"MOVED {count} ITEM(S) TO {where}"] + notes
    notes += media_rescans(kind, settings)
    return {"moved": count, "notes": notes}


@app.post("/<kind>/swap/<int:group_id>/<int:index>")
def media_swap(kind, group_id, index):
    """SWAP: the app tracks one copy but the untracked file at `index` is the one
    to keep. The tracked file goes to _review, the chosen file takes its place in
    the tracked file's folder, then Radarr/Sonarr rescans so it imports the new
    file. One undo batch puts both back."""
    if kind not in MEDIA_PAGES or not MEDIA_PAGES[kind].get("can_swap"):
        abort(404)
    page = MEDIA_PAGES[kind]
    settings = load_settings()
    results = page["load"]()
    if not results or results.get("mode") == "folder":
        return {"error": "Scan with Radarr/Sonarr connected first"}, 400
    roots = media_roots(results, settings, page["service"])
    plan, error = mediamover.plan_swap(results, group_id, index, roots)
    if error:
        return {"error": error}, 400
    group = results["groups"][mediamover._group_pos(results, group_id)]
    # Sonarr matches files to episodes by name, so a file with no episode code takes the tracked file's name.
    rename = (kind == "tv" and group.get("episode") not in (None, "?")
              and not episode_code(Path(plan["new_path"]).name))
    try:
        target, notes = mediamover.apply_swap(results, settings, page["service"], plan, rename)
    except OSError as error:
        return {"error": f"Couldn't move the files ({error}). Nothing was changed or it was undone"}, 500
    page["save"](results)
    notes = [f"SWAPPED: {Path(plan['old_path']).name} -> _REVIEW // {target.name} IS NOW IN ITS PLACE"] + notes
    notes += swap_finish(kind, settings, plan.get("app_id"), target, plan["old_path"])
    return {"swapped": True, "notes": notes}


@app.post("/<kind>/match-search")
def media_match_search(kind):
    """Search Radarr/Sonarr for a title typed by the user, to match a stray to."""
    if kind not in MEDIA_PAGES or not MEDIA_PAGES[kind].get("can_swap"):
        abort(404)
    page = MEDIA_PAGES[kind]
    settings = load_settings()
    term = str((request.json or {}).get("term", "")).strip()
    if not term:
        return {"error": "Type a title to search for"}, 400
    try:
        items = (libmanager.movies if kind == "movies" else libmanager.series)(settings, page["role"])
    except (arr.ArrError, libmanager.NotSupported) as error:
        return {"error": f"Couldn't search {page['app']}: {error}"}, 502
    path_map = (libmanager.config(settings, page["role"]) or {}).get("path_map", {})
    results = []
    for entry in search_library(items, term):
        folder = translate(entry.get("path", ""), path_map)
        has_file = bool(entry.get("hasFile")) if kind == "movies" else bool(
            (entry.get("statistics") or {}).get("episodeFileCount"))
        results.append({"app_id": entry.get("id"), "title": entry.get("title", "?"), "year": entry.get("year"),
                        "ids": arr_ids(entry), "folder": str(folder) if folder else entry.get("path", ""),
                        "has_file": has_file})
    others = []
    try:   # the app's own search: finds titles that aren't in the library yet
        for entry in libmanager.lookup(settings, page["role"], term):
            if not entry.get("id") and len(others) < 6:
                others.append({"title": entry.get("title", "?"), "year": entry.get("year"), "ids": arr_ids(entry)})
    except (arr.ArrError, libmanager.NotSupported):
        pass
    return {"results": results, "not_in_library": others}


@app.post("/<kind>/stray-swap")
def media_stray_swap(kind):
    """SWAP for a stray folder or loose file that matched a movie/show: the file
    the app tracks goes to _review, the stray's video goes where the app expects
    it, then the app rescans and we check it registered the new file and dropped
    the old one."""
    if kind not in MEDIA_PAGES or not MEDIA_PAGES[kind].get("can_swap"):
        abort(404)
    page = MEDIA_PAGES[kind]
    settings = load_settings()
    results = page["load"]()
    if not results or results.get("mode") == "folder":
        return {"error": "Scan with Radarr/Sonarr connected first"}, 400
    path = str((request.json or {}).get("path", ""))
    stray = next((s for s in results.get("strays", []) if s["path"] == path), None)
    if stray is None:
        return {"error": "That stray is no longer in the results"}, 404
    chosen = (request.json or {}).get("app_id")
    if chosen is not None:   # the user picked the match in the search dialog
        try:
            entry = libmanager.item(settings, page["role"], chosen)
        except (arr.ArrError, libmanager.NotSupported) as error:
            return {"error": f"Couldn't read that {page['app']} entry: {error}"}, 502
        path_map = (libmanager.config(settings, page["role"]) or {}).get("path_map", {})
        folder = translate(entry.get("path", ""), path_map)
        if folder is None:
            return {"error": f"{page['app']} keeps that in a folder not mapped in Settings"}, 400
        stray["suggestion"] = {"title": entry.get("title", "?"), "year": entry.get("year"), "ids": arr_ids(entry),
                               "app_id": entry.get("id"), "folder": str(folder), "confidence": "chosen by you"}
    app_id = (stray.get("suggestion") or {}).get("app_id")
    if app_id is None:
        return {"error": "No match to swap into. Scan again so the match includes its app id"}, 400
    try:
        tracked = libmanager.tracked_records(settings, page["role"], app_id)
    except (arr.ArrError, libmanager.NotSupported) as error:
        return {"error": f"Couldn't ask {page['app']} what it tracks: {error}"}, 502
    roots = media_roots(results, settings, page["service"])
    plan, error = mediamover.plan_stray_swap(stray, tracked, roots, kind)
    if error:
        return {"error": error}, 400
    try:
        target, notes = mediamover.apply_stray_swap(results, settings, page["service"], plan)
    except OSError as error:
        return {"error": f"Couldn't move the files ({error}). Check the folders, then press UNDO LAST MOVE if anything moved"}, 500
    page["save"](results)
    out = f"{Path(plan['old_path']).name} -> _REVIEW // " if plan["old_path"] else "NOTHING TRACKED TO SWAP OUT // "
    notes = [f"SWAPPED: {out}{target.name} IS NOW IN {plan['dest_dir']}"] + notes
    notes += swap_finish(kind, settings, app_id, target, plan["old_path"])
    return {"swapped": True, "notes": notes}


def _unmapped_entry(results, app_id):
    """The NOT CHECKED entry with this app id, or None. Only those can be fixed here."""
    return next((u for u in (results or {}).get("unmapped", []) if u.get("app_id") == app_id), None)


def _drop_unmapped(results, entry, page):
    results["unmapped"].remove(entry)
    counts = results.get("counts", {})
    counts["unmapped"] = max(0, counts.get("unmapped", 1) - 1)
    return counts


@app.post("/<kind>/unmapped-remove")
def media_unmapped_remove(kind):
    """Remove a NOT CHECKED movie/show from Radarr/Sonarr. Files are never deleted."""
    if kind not in MEDIA_PAGES or not MEDIA_PAGES[kind].get("can_swap"):
        abort(404)
    page = MEDIA_PAGES[kind]
    settings = load_settings()
    results = page["load"]()
    app_id = (request.json or {}).get("app_id")
    entry = _unmapped_entry(results, app_id) if app_id is not None else None
    if entry is None:
        return {"error": "That entry isn't in the NOT CHECKED list. Scan again"}, 404
    try:
        libmanager.remove_item(settings, page["role"], app_id)
    except (arr.ArrError, libmanager.NotSupported) as error:
        return {"error": f"Couldn't remove it from {page['app']}: {error}"}, 502
    _drop_unmapped(results, entry, page)
    results["counts"][page["count_key"]] = max(0, results["counts"].get(page["count_key"], 1) - 1)
    page["save"](results)
    return {"notes": [f"REMOVED {entry['title'].upper()} FROM {page['app'].upper()}. NO FILES WERE TOUCHED"]}


@app.post("/<kind>/unmapped-register")
def media_unmapped_register(kind):
    """Point a NOT CHECKED movie/show at the folder where its files really are,
    rescan, and check the app now tracks a file there. No files move."""
    if kind not in MEDIA_PAGES or not MEDIA_PAGES[kind].get("can_swap"):
        abort(404)
    page = MEDIA_PAGES[kind]
    settings = load_settings()
    results = page["load"]()
    data = request.json or {}
    app_id, folder = data.get("app_id"), Path(str(data.get("folder", "")))
    entry = _unmapped_entry(results, app_id) if app_id is not None else None
    if entry is None:
        return {"error": "That entry isn't in the NOT CHECKED list. Scan again"}, 404
    roots = media_roots(results, settings, page["service"])
    if not folder.is_dir() or mediamover.root_for(folder, roots) is None:
        return {"error": "Pick a folder inside one of the mapped library folders"}, 400
    if not video_files(folder):
        return {"error": "There are no video files in that folder"}, 400
    path_map = (libmanager.config(settings, page["role"]) or {}).get("path_map", {})
    server_path = to_server_path(folder, path_map)
    if not server_path:
        return {"error": "That folder has no matching path in the app's settings"}, 400
    app_name = page["app"].upper()
    try:
        libmanager.set_path(settings, page["role"], app_id, server_path)
        note, finished = libmanager.rescan_wait(settings, page["role"], app_id)
        records = libmanager.tracked_records(settings, page["role"], app_id)
    except (arr.ArrError, libmanager.NotSupported) as error:
        return {"error": f"{page['app']} said: {error}. Check the entry in {page['app']}"}, 502
    notes = [f"{app_name} NOW LOOKS FOR {entry['title'].upper()} IN {server_path}", note]
    base = folder_key(folder)
    tracked = [r for r in records if r["local"] is not None and folder_key(r["local"]).startswith(base + "/")]
    if tracked:
        notes.append(f"[VERIFIED] {app_name} NOW TRACKS {tracked[0]['name']}")
    else:
        notes.append(f"!! {app_name} DOES NOT TRACK A FILE THERE YET. "
                     + ("ITS RESCAN HAD NOT FINISHED. " if not finished else "") + f"CHECK THE MOVIE IN {app_name}")
    _drop_unmapped(results, entry, page)
    page["save"](results)
    return {"notes": notes + media_server_notes(kind, settings)}


@app.post("/<kind>/unmapped-search")
def media_unmapped_search(kind):
    """Ask Radarr/Sonarr to search its indexers for a release of a NOT CHECKED title."""
    if kind not in MEDIA_PAGES or not MEDIA_PAGES[kind].get("can_swap"):
        abort(404)
    page = MEDIA_PAGES[kind]
    settings = load_settings()
    results = page["load"]()
    app_id = (request.json or {}).get("app_id")
    known = app_id is not None and (_unmapped_entry(results, app_id) is not None or any(
        (s.get("suggestion") or {}).get("app_id") == app_id for s in (results or {}).get("strays", [])))
    if not known:
        return {"error": "That title isn't in the scan results. Scan again"}, 404
    app_name = page["app"].upper()
    try:
        note, finished = libmanager.search_wait(settings, page["role"], app_id)
        queued = libmanager.queued_titles(settings, page["role"], app_id)
    except (arr.ArrError, libmanager.NotSupported) as error:
        return {"error": f"{page['app']} said: {error}"}, 502
    notes = [note]
    if queued:
        notes.append(f"[GRABBED] {len(queued)} RELEASE(S) IN {app_name}'S QUEUE: " + "; ".join(queued[:3]))
    elif finished:
        notes.append(f"NOTHING WAS GRABBED. {app_name} FOUND NO RELEASE IT WOULD ACCEPT (CHECK ITS INDEXERS, QUALITY PROFILE AND ACTIVITY > HISTORY)")
    else:
        notes.append(f"NOTHING IN THE QUEUE YET. CHECK {app_name}'S ACTIVITY PAGE")
    return {"notes": notes}


@app.post("/<kind>/undo")
def media_undo(kind):
    if kind not in MEDIA_PAGES:
        abort(404)
    page = MEDIA_PAGES[kind]
    settings = load_settings()
    results = page["load"]()
    restored, skipped = mediamover.undo_last(results, page["service"])
    page["save"](results)
    notes = [f"RESTORED {restored} ITEM(S)"]
    if skipped:
        notes.append(f"{skipped} LEFT IN _REVIEW (SOMETHING WAS ALREADY BACK)")
    if restored:
        notes += media_rescans(kind, settings)
    return {"restored": restored, "skipped": skipped, "notes": notes}


@app.post("/<kind>/verify/<int:group_id>")
def verify_group(kind, group_id):
    """Full-hash every file in a folder-scan group that was matched by sampling,
    to confirm (or disprove) they are byte-for-byte identical. Runs in the
    background and streams progress to the scan theater, just like a scan."""
    if kind not in MEDIA_PAGES:
        abort(404)
    if scan_job["running"]:
        return {"error": "A scan is already running"}, 409
    page = MEDIA_PAGES[kind]
    results = page["load"]()
    if results is None:
        return {"error": "Scan first"}, 400
    group = next((g for g in results.get("groups", []) if g.get("id") == group_id), None)
    if group is None:
        return {"error": "Group not found"}, 404
    folder = Path(results["folder"])

    def work(progress):
        cache = FingerprintCache()
        by_hash = {}
        start, total = time.perf_counter(), 0
        for file in group["files"]:
            path = folder / file["name"]
            if not path.is_file():
                progress(f"SKIPPED (file is gone): {file['name']}")
                continue
            size = path.stat().st_size
            progress(f"Full-hashing {file['name']} ({size / 1_000_000:.0f} MB)")
            by_hash.setdefault(exact.cached_fingerprint(path, cache), []).append(file["name"])
            total += size
        cache.save()
        perf.record(total, time.perf_counter() - start)
        all_match = len(by_hash) == 1
        group["verify_sampled"] = False
        group["verified"] = True
        group["verified_identical"] = all_match
        group["verify_clusters"] = [sorted(names) for names in by_hash.values()]
        page["save"](results)
        if all_match:
            progress("[OK] VERIFIED IDENTICAL - every file is byte-for-byte the same")
        else:
            progress("!! NOT ALL IDENTICAL: " + "  |  ".join(" = ".join(n) for n in by_hash.values()))

    run_in_background(work)
    return {"ok": True}


def media_rescans(kind, settings, item_id=None):
    """Ask Radarr/Sonarr and Plex to rescan after a move or undo. `item_id` limits
    the Radarr/Sonarr rescan to one movie or series (used by SWAP)."""
    page = MEDIA_PAGES[kind]
    role = page["role"]
    notes = []
    try:
        note = libmanager.rescan(settings, role, item_id)
        if note:
            notes.append(note)
    except (arr.ArrError, libmanager.NotSupported) as error:
        notes.append(f"COULDN'T ASK {libmanager.display_name(settings, role).upper()} TO RESCAN: {error}")
    return notes + media_server_notes(kind, settings)


def media_server_notes(kind, settings):
    """Ask Plex/Jellyfin to rescan after a move. Returns notes for the page."""
    page = MEDIA_PAGES[kind]
    role = page["role"]
    notes = []
    library = page["library_type"]
    if role not in ("adult", "comics") and mediaserver.rescan_after_move(settings):
        try:
            note = media_server_rescan(settings, library)
            if note:
                notes.append(note)
        except (plex.PlexError, jellyfin.JellyfinError) as error:
            notes.append(f"COULDN'T ASK {mediaserver.provider_type(settings).upper()} TO RESCAN: {error}")
    return notes


def swap_finish(kind, settings, item_id, expected, gone):
    """After a SWAP: rescan the movie/show, wait, and check what the app now tracks.

    `expected` is the file that should now be registered; `gone` is the one moved
    out (or None). Returns notes: [VERIFIED] when the app tracks the new file and
    no longer the old one, otherwise !! with what is wrong."""
    page = MEDIA_PAGES[kind]
    role, app = page["role"], page["app"].upper()
    notes = []
    if item_id is None:
        notes.append(f"!! COULDN'T CHECK {app}: THIS SCAN HAS NO ID FOR IT. SCAN AGAIN")
        notes += media_rescans(kind, settings)
        return notes
    try:
        note, finished = libmanager.rescan_wait(settings, role, item_id)
        notes.append(note)
        records = libmanager.tracked_records(settings, role, item_id)
    except (arr.ArrError, libmanager.NotSupported) as error:
        return notes + [f"!! COULDN'T CHECK {app}: {error}"] + media_server_notes(kind, settings)
    tracks_new = any(r["local"] is not None and same_path(r["local"], expected) for r in records)
    tracks_old = bool(gone) and any(r["local"] is not None and same_path(r["local"], gone) for r in records)
    if tracks_new and not tracks_old:
        notes.append(f"[VERIFIED] {app} NOW TRACKS {Path(expected).name}" + (" AND NO LONGER THE OLD FILE" if gone else ""))
    else:
        if not tracks_new:
            notes.append(f"!! {app} DOES NOT TRACK {Path(expected).name} YET. "
                         + ("ITS RESCAN HAD NOT FINISHED. CHECK " + app if not finished else "CHECK IT IN " + app + " (INTERACTIVE/MANUAL IMPORT)"))
        if tracks_old:
            notes.append(f"!! {app} STILL LISTS THE OLD FILE")
    return notes + media_server_notes(kind, settings)


# ---------------------------------------------------------------- results page

@app.route("/results")
def index():
    """Old address for photo results: they're on the PHOTO SCAN page now."""
    return redirect(url_for("start", _anchor="results"))


@app.post("/toggle/<int:group_id>/<int:index>")
def toggle(group_id, index):
    """Flip one file between KEEP and MOVE. Called by the page's JavaScript."""
    results = load_results()
    file = get_file(results, group_id, index)
    if file.get("moved_to"):
        return {"error": "Already moved"}, 409
    file["keep"] = not file["keep"]
    save_results(results)
    return {"keep": file["keep"], "to_move": len(list(files_to_move(results)))}


@app.post("/move")
def move():
    results = load_results()
    settings = load_settings()
    in_plex = (mediaserver.provider_type(settings) == "plex" and plex_signed_in(settings)
               and to_server_path(results["folder"], (mediaserver.config(settings) or {}).get("path_map", {})) is not None)
    count, plex_note = move_extras(results, write_plexignore=in_plex)
    save_results(results)
    flash(f"MOVED {count} FILES TO _REVIEW")
    if plex_note:
        flash(plex_note)
    if count and mediaserver.provider_type(settings) in ("jellyfin", "emby"):
        note = mediaserver.ignore_review(settings, results["folder"])
        if note:
            flash(note)
    if count and mediaserver.rescan_after_move(settings):
        try:
            note = media_server_rescan(settings, "Photos", local_folder=results["folder"])
            if note:
                flash(note)
        except (plex.PlexError, jellyfin.JellyfinError) as error:
            flash(f"COULDN'T ASK {mediaserver.provider_type(settings).upper()} TO RESCAN: {error}")
    return redirect(url_for("start", _anchor="results"))


@app.post("/undo")
def undo():
    results = load_results()
    restored, skipped = undo_last(results)
    save_results(results)
    message = f"RESTORED {restored} FILES"
    if skipped:
        message += f" // {skipped} LEFT IN _REVIEW (A FILE WAS ALREADY THERE)"
    flash(message)
    settings = load_settings()
    if restored and mediaserver.rescan_after_move(settings):
        try:
            note = media_server_rescan(settings, "Photos", local_folder=results["folder"])
            if note:
                flash(note)
        except (plex.PlexError, jellyfin.JellyfinError) as error:
            flash(f"COULDN'T ASK {mediaserver.provider_type(settings).upper()} TO RESCAN: {error}")
    return redirect(url_for("start", _anchor="results"))


@app.route("/thumb/<int:group_id>/<int:index>")
def thumbnail(group_id, index):
    path = get_path(load_results(), group_id, index)
    try:
        data = make_thumbnail(str(path), path.stat().st_mtime)
    except FileNotFoundError:  # moved or renamed since the scan: clicking it traces it
        data = no_preview_image("SIGNAL LOST")
    except UNREADABLE:  # damaged photo: not a bug
        data = no_preview_image()
    return send_file(io.BytesIO(data), mimetype="image/jpeg")


@lru_cache(maxsize=4)
def no_preview_image(text="NO PREVIEW"):
    """A small dark picture with a message, for photos that can't be shown."""
    img = Image.new("RGB", THUMB_SIZE, (0, 0, 0))
    from PIL import ImageDraw
    ImageDraw.Draw(img).text((160 - 3 * len(text), 150), text, fill=(51, 255, 102))
    buffer = io.BytesIO()
    img.save(buffer, "JPEG", quality=80)
    return buffer.getvalue()


@app.route("/file/<int:group_id>/<int:index>")
def original(group_id, index):
    results = load_results()
    path = get_path(results, group_id, index)
    if not path.exists():
        if get_file(results, group_id, index).get("moved_to"):
            abort(404)  # gone from _review: nothing to trace
        return redirect(url_for("trace_page", group_id=group_id, index=index))
    return send_file(path)


@app.get("/trace/<int:group_id>/<int:index>")
def trace_page(group_id, index):
    """A file moved or renamed since the scan: the page that hunts for it."""
    results = load_results()
    file = get_file(results, group_id, index)
    return render_template("trace.html", file=file, group_id=group_id, index=index,
                           folder=results["folder"],
                           is_video=Path(file["path"]).suffix.lower() in VIDEO_TYPES)


# What the last trace of each file found, waiting for RECOVER. Kept here on
# the server, so the browser can only ask "recover what you found".
pending_traces = {}


@app.post("/trace/<int:group_id>/<int:index>")
def trace_run(group_id, index):
    """Sweep the scanned folder for this file (and any other lost ones).
    Nothing changes until RECOVER is pressed."""
    results = load_results()
    target = get_file(results, group_id, index)
    answer = tracer.trace(results, target, FingerprintCache(), format_size)
    pending_traces[(group_id, index)] = {"folder": results["folder"], "path": answer["path"],
                                         "matches": answer.pop("matches")}
    answer["recoverable"] = len(pending_traces[(group_id, index)]["matches"])
    return answer


@app.get("/trace/<int:group_id>/<int:index>/preview")
def trace_preview(group_id, index):
    """The traced file, where it was found, for the preview under the trace."""
    found = pending_traces.get((group_id, index))
    if not found or not found["path"]:
        abort(404)
    path = Path(found["folder"]) / found["path"]
    if not path.exists():
        abort(404)
    return send_file(path)


@app.post("/trace/<int:group_id>/<int:index>/recover")
def trace_recover(group_id, index):
    """Update the results with where the traced files are now."""
    found = pending_traces.pop((group_id, index), None)
    if not found:
        return {"error": "Nothing to recover; run the trace again"}, 409
    results = load_results()
    if results["folder"] != found["folder"]:
        return {"error": "The results changed since the trace; run it again"}, 409
    cache = FingerprintCache()
    updated = tracer.recover(results, found["matches"], cache)
    save_results(results)
    cache.save()
    return {"updated": updated}


# ---------------------------------------------------------------- errors and bug reports

@app.errorhandler(Exception)
def unexpected_error(error):
    """Any crash in a page or button: log it, then show the themed error page
    (or, for the page's background requests, a short error with the log id)."""
    if isinstance(error, HTTPException):
        return error  # normal "not found" etc., not a bug
    try:
        error_id = errorlog.record_error(f"{request.method} {request.path}", error, load_settings())
    except Exception:
        error_id = None
    if request.method != "GET" or request.path.startswith(("/scan/status", "/settings/", "/thumb/")):
        return jsonify(error=f"Unexpected error: {error}", error_id=error_id), 500
    return render_template("error.html", error=error, error_id=error_id), 500


@app.post("/client-error")
def client_error():
    """Errors in the page's own scripts, sent by the error catcher in layout.html."""
    data = request.json or {}
    message = str(data.get("message", "Unknown browser error"))[:500]
    details = "\n".join(str(data.get(key, "")) for key in ("page", "source", "stack"))[:6000]
    error_id = errorlog.record_error(f"browser script on {str(data.get('page', '?'))[:200]}",
                                     f"Browser error: {message}", details=details)
    return {"error_id": error_id}


@app.get("/errors")
def errors_page():
    """Every error logged on this computer, open and dismissed."""
    return render_template("errors.html", errors=errorlog.all_errors())


@app.post("/bug/<error_id>/dismiss")
def dismiss_bug(error_id):
    errorlog.mark_reviewed(error_id)
    return {"ok": True}


@app.post("/bug/<error_id>/restore")
def restore_bug(error_id):
    errorlog.mark_unreviewed(error_id)
    return {"ok": True}


@app.post("/bug/<error_id>/remove")
def remove_bug(error_id):
    """Permanently delete this bug report's log file from this computer."""
    errorlog.delete_error(error_id)
    return {"ok": True}


@app.post("/bug/<error_id>/reported")
def mark_bug_reported(error_id):
    """Record that the user opened the GitHub report (reveals CHECK BUG REPORT)."""
    errorlog.mark_reported(error_id)
    return {"ok": True}


@app.post("/bug/<error_id>/check")
def check_bug(error_id):
    """Look up this bug's GitHub issue status by its error id (public repo, no token).

    Also says whether the Report button may be offered again: only when the issue
    still isn't on GitHub and the 5-minute cooldown has passed."""
    result = issuecheck.check_issue_status(report_repo(), error_id)
    result["reenable_report"] = errorlog.may_report_again(error_id, result.get("status"))
    return result


@app.post("/bugs/dismiss-all")
def dismiss_all_bugs():
    for error_id in errorlog.unreviewed_errors():
        errorlog.mark_reviewed(error_id)
    return {"ok": True}


def report_repo():
    return load_settings()["bug_report_repo"] or errorlog.DEFAULT_REPO


@app.route("/bug/<error_id>")
def bug_page(error_id):
    """Shows exactly what a bug report would contain, with a link to GitHub."""
    report = errorlog.bug_report(error_id, load_settings())
    if report is None:
        abort(404)
    title, body = report
    repo = report_repo()
    waiting = errorlog.unreviewed_errors()  # looking doesn't dismiss: only DISMISS does
    others = [other for other in waiting if other != error_id]
    return render_template(
        "bug.html", error_id=error_id, title=title, body=body, repo=repo,
        reported=errorlog.is_reported(error_id),
        dismissed=error_id not in waiting, next_error=others[0] if others else None,
        others=len(others),
        issue_url=errorlog.github_issue_url(repo, title, body) if repo else None,
        log_file=str(errorlog.log_path(error_id)),
    )


ADDRESS = "http://127.0.0.1:5000"


def open_browser_once():
    """Open the app in the default browser, once per launch.

    In debug mode Flask runs two copies of this file: a watcher that restarts
    the app when code changes, and the app itself (marked WERKZEUG_RUN_MAIN).
    Only the watcher opens the browser, so code changes don't open new tabs.
    The short delay gives the server a moment to start.
    """
    if "--no-browser" in sys.argv or os.environ.get("WERKZEUG_RUN_MAIN"):
        return
    threading.Timer(1.5, lambda: webbrowser.open(ADDRESS)).start()


def log_uncaught_thread_error(info):
    """Errors in any other background thread: log them like everything else."""
    errorlog.record_error(f"background thread {info.thread.name if info.thread else '?'}", info.exc_value)
    threading.__excepthook__(info)


threading.excepthook = log_uncaught_thread_error


# Development only: set HACKON_DEBUG=1 to auto-reload on save and get Flask's
# in-browser debugger. Off by default so the shipped app never exposes it.
DEBUG = os.environ.get("HACKON_DEBUG") == "1"


# --- console theme + quit when the browser closes (desktop-app behaviour) -----
# Each open page pings /alive every few seconds. If no page has pinged for
# EXIT_GRACE seconds the browser is gone, so the app shuts itself down instead of
# lingering as an orphan server. Moving between pages keeps pinging, so it
# survives navigation.
_last_seen = time.time()
EXIT_GRACE = 10  # seconds of silence before the app quits


class _HideHeartbeat(logging.Filter):
    """Keep the 3-second /alive heartbeat out of the request log."""
    def filter(self, record):
        return "/alive" not in record.getMessage()


logging.getLogger("werkzeug").addFilter(_HideHeartbeat())


@app.get("/alive")
def alive():
    """Heartbeat from an open page; resets the shutdown timer."""
    global _last_seen
    _last_seen = time.time()
    return ("", 204)


def watch_for_close():
    """When no page has pinged for a while, the browser is gone: shut down."""
    while True:
        time.sleep(2)
        if time.time() - _last_seen > EXIT_GRACE:
            os._exit(0)


def theme_console(no_browser=False):
    """Dress the console window to match the app: green on black, with a banner."""
    if sys.platform.startswith("win"):
        try:
            ctypes.windll.kernel32.SetConsoleTitleW("HackOn Photo & Video DeDupe")
            os.system("color 0A")  # black background, bright green text
        except Exception:
            pass
    quit_hint = ("C:\\> Running headless (no auto-quit). Press Ctrl+C to stop."
                 if no_browser else
                 "C:\\> Close the browser window to quit.")
    print(
        "\n  ==============================================================\n"
        "   HackOn Photo & Video DeDupe   ::   HackOn Systems\n"
        "  ==============================================================\n"
        "   C:\\> SERVER RUNNING  ->  http://127.0.0.1:5000\n"
        f"   {quit_hint}\n"
    )


def _host_arg():
    """The value after --host on the command line, or None. Default binding is
    127.0.0.1 (this computer only); pass --host 0.0.0.0 or --host <lan-ip> to
    reach the app from other machines on the network."""
    if "--host" in sys.argv:
        i = sys.argv.index("--host")
        if i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return None


if __name__ == "__main__":
    try:
        no_browser = "--no-browser" in sys.argv
        bind_host = _host_arg() or "127.0.0.1"
        network = bind_host.lower() not in ("127.0.0.1", "localhost")
        lan = allow_network_host(bind_host) if network else None
        theme_console(no_browser)
        if network:
            where = f"http://{lan}:5000" if lan else f"{bind_host}:5000"
            print(f"   C:\\> ON YOUR NETWORK  ->  {where}")
            print("   C:\\> no password: anyone who can reach this address can move/delete files\n")
        if not no_browser:
            open_browser_once()
        if DEBUG:
            app.run(host=bind_host, debug=True)  # dev: auto-reload on save + in-browser debugger
        else:
            # App mode: a real WSGI server (no dev-server warning). Quit when the
            # browser closes -- but only when we opened one. With --no-browser the
            # server runs headless (no page to heartbeat /alive), so the close
            # watchdog must stay OFF or it would exit after EXIT_GRACE seconds.
            if not no_browser:
                threading.Thread(target=watch_for_close, daemon=True).start()
            from waitress import serve
            serve(app, host=bind_host, port=5000, threads=8)
    except (Exception, SystemExit) as error:  # e.g. the port is already in use
        # 0 = normal exit. 3 = the auto-reloader restarting the app after a
        # code change (it does this on purpose every time a file is saved).
        if isinstance(error, SystemExit) and error.code in (0, None, 3):
            raise
        error_id = errorlog.record_error("starting the app", error)
        print(f"\n*** The app couldn't start: {error}")
        print(f"*** Logged as {error_id}: see the logs folder. Start the app again to report it.")
        raise
