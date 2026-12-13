#!/usr/bin/env python3
# HackOn Photo & Video DeDupe
# Copyright (C) 2026 HackOn Systems
#
# This file is part of HackOn Photo & Video DeDupe, licensed under the GNU Affero
# General Public License v3.0 or later. It comes with NO WARRANTY, to the extent
# permitted by law. See the LICENSE file or <https://www.gnu.org/licenses/>.

"""Build the DeDupe project's OWN website pages (site/). Dev tool.

Only about this project. Nothing here reads the company site (HackOn LLC\\Website).

Writes, into site/ next to this project:
  bodies/dedupe.html, install.html, help.html   the page bodies (what the company site adopts)
  dedupe.html, install.html, help.html          standalone local pages to preview in a browser

The bodies come from this code (overview) and docs/INSTALL.md and docs/HELP.md (rendered with the
app's own dependency-free Markdown renderer). To publish: the owner runs the company build (HackOn LLC\\Website\\tools\\build_site.py), which
checks site/bodies/ for updates, copies them into HackOn LLC\\Website\\source\\pages\\dedupe\\ and rebuilds. This project never
edits the live website.

    python tools/build_site.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import helpdocs  # noqa: E402

SITE = ROOT / "site"
GITHUB = "https://github.com/Hackenon"
REPO = GITHUB + "/hackon-dedupe"
DOWNLOAD = REPO + "/releases"
LIVE = "https://hackonsystems.com/"
DEDUPE_DESC = ("A retro desktop app that finds duplicate photos and videos and cleans up "
               "extra movie/TV copies, safely and locally.")
DD = "HackOn Photo &amp; Video DeDupe"


def landing():
    features = [
        ("PHOTO DUPLICATES", "Exact copies and look-alikes &mdash; resized, re-saved, or back-to-back burst shots &mdash; found with perceptual fingerprints. Empty folders are listed for cleanup too."),
        ("MOVIES &amp; TV", "Finds extra copies, stray folders and empty folders in your Radarr and Sonarr libraries. Move extras to a default or a browsed location; the file the manager tracks is always kept."),
        ("WORKS WITH PLEX &amp; JELLYFIN", "Hides the review folder from your media server (Plex or Jellyfin) and asks it to rescan after any change, so your library stays in sync."),
        ("SAFE BY DESIGN", "Nothing is ever deleted. Extras move to a <code>_review</code> folder with full undo, and a group is skipped unless something is kept."),
        ("LOCAL &amp; PRIVATE", "Runs on your own PC at <code>127.0.0.1</code>. Your files, API keys and server tokens never leave your machine."),
        ("FREE &amp; OPEN SOURCE", "On GitHub for anyone to read, run and improve. No account, no cloud, no tracking."),
    ]
    cards = "".join("<div class='card'><h3>" + t + "</h3><p>" + d + "</p></div>" for t, d in features)
    prompt = "<span class='prompt' aria-hidden='true'>C:\\&gt;</span>"
    return (
        "\n<section class=\"hero\">\n"
        "  <div class=\"badge\">DESKTOP APP &middot; WINDOWS &amp; MAC</div>\n"
        "  <h1>De<span class=\"amber\">Dupe</span><span class=\"cursor\" aria-hidden=\"true\"></span></h1>\n"
        "  <div class=\"tag\">// FREE &amp; OPEN SOURCE &mdash; NO ACCOUNT, NO CLOUD</div>\n"
        "  <p class=\"pitch\">A retro, terminal-styled desktop app that hunts down duplicate and near-duplicate\n"
        "  photos and videos &mdash; and cleans up the extra movie and TV copies hiding in your Radarr, Sonarr,\n"
        "  Plex and Jellyfin libraries. Safely: nothing is deleted, everything can be undone.</p>\n"
        "  <div class=\"btns\">\n"
        "    <a class=\"btn primary\" href=\"" + DOWNLOAD + "\">&#9654; DOWNLOAD</a>\n"
        "    <a class=\"btn\" href=\"install.html\">INSTALL GUIDE</a>\n"
        "    <a class=\"btn\" href=\"" + REPO + "\" target=\"_blank\" rel=\"noopener\">VIEW ON GITHUB</a>\n"
        "  </div>\n"
        "  <img class=\"logo\" src=\"assets/logo-hackon-static.svg\" alt=\"HackOn Photo & Video DeDupe\">\n</section>\n"
        "<section><div class=\"wrap\">\n  <h2>" + prompt + " WHAT IT DOES</h2>\n"
        "  <div class=\"features\">" + cards + "</div>\n</div></section>\n"
        "<section><div class=\"wrap\">\n  <h2>" + prompt + " GET STARTED</h2>\n"
        "  <p>Read the <a href=\"install.html\">install guide</a> to set it up on Windows or Mac, then the\n"
        "  <a href=\"help.html\">help guide</a> for a walkthrough of every page and scan. When you're ready,\n"
        "  grab the latest build from the <a href=\"" + DOWNLOAD + "\">releases page</a>.</p>\n</div></section>\n")


def local_nav(cur):
    items = [("dedupe.html", "OVERVIEW", "overview"), ("install.html", "INSTALL", "install"),
             ("help.html", "HELP", "help"), (REPO, "GITHUB", "gh"), (LIVE, "HACKONSYSTEMS.COM", "live")]
    out = '<nav class="sub" aria-label="Photo &amp; Video DeDupe">'
    for h, n, k in items:
        extra = ' target="_blank" rel="noopener"' if k in ("gh", "live") else ""
        c = ' aria-current="page"' if k == cur else ""
        out += '<a href="%s"%s%s>%s</a>' % (h, c, extra, n)
    return out + "</nav>\n"


FOOT = ('<footer class="site"><div class="wrap">\n'
        '  <div>&copy; 2026 HackOn Systems &middot; AGPLv3 &middot; <a href="' + REPO + '" target="_blank" rel="noopener">Source on GitHub</a></div>\n'
        '  <div class="fine">Not affiliated with Plex, Jellyfin, Radarr or Sonarr. Works alongside them.</div>\n'
        '</div></footer>')


def page(title, body, cur):
    """A standalone local page: logo header, the DeDupe menu, the body, a footer."""
    return ("<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
            "<title>" + title + "</title>\n"
            "<meta name=\"description\" content=\"" + DD + " &mdash; " + DEDUPE_DESC.replace("&", "&amp;") + "\">\n"
            "<link rel=\"icon\" href=\"assets/icon.svg\">\n"
            "<link rel=\"stylesheet\" href=\"style.css\">\n</head>\n<body>\n"
            '<header class="site"><div class="wrap">\n'
            '  <a class="brand" href="dedupe.html"><img class="brandlogo" src="assets/logo-hackon-systems-static.svg" alt="HackOn Systems"></a>\n'
            '</div></header>\n' + local_nav(cur) + body + "\n" + FOOT + "\n</body>\n</html>\n")


def static_logos():
    """Copies of the wordmarks with the cursor blink turned off (the pages have their own blinking hero)."""
    for name in ("logo-hackon-systems", "logo-hackon"):
        src = (SITE / "assets" / (name + ".svg")).read_text(encoding="utf-8")
        out = src.replace(".blink{animation:bl 1.1s steps(1) infinite}", ".blink{animation:none}")
        (SITE / "assets" / (name + "-static.svg")).write_text(out, encoding="utf-8", newline="\n")


def main():
    static_logos()
    (SITE / "bodies").mkdir(parents=True, exist_ok=True)
    docs = [("docs/INSTALL.md", "install.html", "install", "Install \u2014 " + "HackOn Photo & Video DeDupe"),
            ("docs/HELP.md", "help.html", "help", "Help \u2014 " + "HackOn Photo & Video DeDupe")]
    bodies = [("dedupe.html", landing(), "overview", "HackOn Photo & Video DeDupe")]
    for src, out, cur, title in docs:
        bodies.append((out, "<div class='wrap doc'>" + helpdocs.render((ROOT / src).read_text(encoding="utf-8")) + "</div>", cur, title))
    for out, body, cur, title in bodies:
        (SITE / "bodies" / out).write_text(body, encoding="utf-8", newline="\n")
        (SITE / out).write_text(page(title, body, cur), encoding="utf-8", newline="\n")
    print("built:", ", ".join(o for o, _, _, _ in bodies), "(bodies in site/bodies)")


if __name__ == "__main__":
    main()
