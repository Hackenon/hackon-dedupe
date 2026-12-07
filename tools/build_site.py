#!/usr/bin/env python3
# HackOn Photo & Video DeDupe
# Copyright (C) 2026 HackOn Systems
#
# This file is part of HackOn Photo & Video DeDupe, licensed under the GNU Affero
# General Public License v3.0 or later. It comes with NO WARRANTY, to the extent
# permitted by law. See the LICENSE file or <https://www.gnu.org/licenses/>.

"""Rebuild the HackOn Systems website (site/) from the docs. Dev tool.

Pages:
  index.html     company hub (tools/site_pages/index.html)
  dedupe.html    the HackOn Photo & Video DeDupe product page
  install.html / help.html   rendered from docs/INSTALL.md and docs/HELP.md
  about.html     company/personal story, rendered from docs/ABOUT.md
  buzzybox.html  the BuzzyBox project page (tools/site_pages/buzzybox.html)

All pages share a CRT-themed shell: a top bar (HOME, DeDupe, BuzzyBox, ABOUT) and,
on the DeDupe pages, a product menu under it. Docs are rendered with the app's own
dependency-free Markdown renderer.

    python tools/build_site.py      # overwrites site/*.html
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import helpdocs  # noqa: E402

SITE = ROOT / "site"
PAGES = ROOT / "tools" / "site_pages"
GITHUB = "https://github.com/Hackenon"            # the user's GitHub profile
REPO = GITHUB + "/hackon-dedupe"                   # the project repo
DOWNLOAD = REPO + "/releases"
BASE = "https://hackonsystems.com/assets/"
DEDUPE_DESC = ("A retro desktop app that finds duplicate photos and videos and cleans up "
               "extra movie/TV copies, safely and locally.")


def topnav(active):
    items = [("index.html", "HOME", "home"), ("dedupe.html", "PHOTO &amp; VIDEO DEDUPE", "dedupe"),
             ("buzzybox.html", "BUZZYBOX", "buzzy"), ("about.html", "ABOUT", "about")]
    links = "".join('<a href="%s"%s>%s</a>' % (h, ' aria-current="page"' if k == active else "", n)
                    for h, n, k in items)
    return ('<header class="site"><div class="wrap">\n'
            '  <a class="brand" href="index.html"><img class="brandlogo" src="assets/logo-hackon-systems.svg" alt="HackOn Systems"></a>\n'
            '  <nav aria-label="Site">' + links + '</nav>\n</div></header>')


def dedupe_sub(cur):
    items = [("dedupe.html", "OVERVIEW", "overview"), ("install.html", "INSTALL", "install"),
             ("help.html", "HELP", "help"), (REPO, "GITHUB", "gh")]
    out = '<nav class="sub" aria-label="Photo &amp; Video DeDupe">'
    for h, n, k in items:
        extra = ' target="_blank" rel="noopener"' if k == "gh" else ""
        c = ' aria-current="page"' if k == cur else ""
        out += '<a href="%s"%s%s>%s</a>' % (h, c, extra, n)
    return out + "</nav>\n"


def og(title, desc, img):
    return ('<meta property="og:type" content="website">\n<meta property="og:site_name" content="HackOn Systems">\n'
            '<meta property="og:title" content="%s">\n<meta property="og:description" content="%s">\n'
            '<meta property="og:image" content="%s%s">\n<meta name="twitter:card" content="summary_large_image">\n'
            % (title, desc, BASE, img))


FOOT_CO = ('<footer class="site"><div class="wrap">\n  <div>&copy; <span id="yr">2026</span> HackOn Systems</div>\n</div></footer>\n'
           '<script>document.getElementById("yr").textContent=new Date().getFullYear();</script>')
FOOT_APP = ('<footer class="site"><div class="wrap">\n'
            '  <div>&copy; 2026 HackOn Systems &middot; AGPLv3 &middot; <a href="' + REPO + '" target="_blank" rel="noopener">Source on GitHub</a></div>\n'
            '  <div class="fine">Not affiliated with Plex, Jellyfin, Radarr or Sonarr. Works alongside them.</div>\n'
            '</div></footer>')


def shell(title, desc, body, active, sub="", foot=FOOT_APP, meta=""):
    return ("<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
            "<title>" + title + "</title>\n"
            "<meta name=\"description\" content=\"" + desc + "\">\n"
            "<link rel=\"icon\" href=\"assets/icon.svg\">\n" + meta +
            "<link rel=\"stylesheet\" href=\"style.css\">\n</head>\n<body>\n"
            + topnav(active) + "\n" + sub + body + "\n" + foot + "\n</body>\n</html>\n")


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
        "  <img class=\"logo\" src=\"assets/logo-hackon.svg\" alt=\"HackOn Photo & Video DeDupe\">\n"
        "  <div class=\"tag\">// FREE &amp; OPEN SOURCE &mdash; NO ACCOUNT, NO CLOUD</div>\n"
        "  <p class=\"pitch\">A retro, terminal-styled desktop app that hunts down duplicate and near-duplicate\n"
        "  photos and videos &mdash; and cleans up the extra movie and TV copies hiding in your Radarr, Sonarr,\n"
        "  Plex and Jellyfin libraries. Safely: nothing is deleted, everything can be undone.</p>\n"
        "  <div class=\"btns\">\n"
        "    <a class=\"btn primary\" href=\"" + DOWNLOAD + "\">&#9654; DOWNLOAD</a>\n"
        "    <a class=\"btn\" href=\"install.html\">INSTALL GUIDE</a>\n"
        "    <a class=\"btn\" href=\"" + REPO + "\" target=\"_blank\" rel=\"noopener\">VIEW ON GITHUB</a>\n"
        "  </div>\n</section>\n"
        "<section><div class=\"wrap\">\n  <h2>" + prompt + " WHAT IT DOES</h2>\n"
        "  <div class=\"features\">" + cards + "</div>\n</div></section>\n"
        "<section><div class=\"wrap\">\n  <h2>" + prompt + " GET STARTED</h2>\n"
        "  <p>Read the <a href=\"install.html\">install guide</a> to set it up on Windows or Mac, then the\n"
        "  <a href=\"help.html\">help guide</a> for a walkthrough of every page and scan. When you're ready,\n"
        "  grab the latest build from the <a href=\"" + DOWNLOAD + "\">releases page</a>.</p>\n</div></section>\n")


def about():
    """The About page: the on-brand avatar above the bio (docs/ABOUT.md)."""
    html = helpdocs.render((ROOT / "docs/ABOUT.md").read_text(encoding="utf-8"))
    html = re.sub(r"\*([^*<]+)\*", r"<em>\1</em>", html)                     # *italics*
    html = html.replace("<p>That was my first lesson", '<p class="quote">That was my first lesson')
    portrait = ("<img class=\"portrait\" src=\"assets/Billhacker-avatar.svg\" "
                "alt=\"The developer behind HackOn Systems\">\n")
    return "<div class='wrap doc about'>" + portrait + html + "</div>"


def main():
    dd = "HackOn Photo &amp; Video DeDupe"
    (SITE / "index.html").write_text(shell(
        "HackOn Systems", "HackOn Systems: HackOn Photo &amp; Video DeDupe, a free desktop app, and BuzzyBox, a new modular project taking shape.",
        (PAGES / "index.html").read_text(encoding="utf-8"), "home", foot=FOOT_CO,
        meta=og("HackOn Systems", "Photo &amp; Video DeDupe and BuzzyBox, projects from HackOn Systems.", "logo-hackon-systems.svg")),
        encoding="utf-8", newline="\n")
    (SITE / "dedupe.html").write_text(shell(
        "HackOn Photo & Video DeDupe", dd + " \u2014 " + DEDUPE_DESC.replace("A retro", "a retro").replace("&", "&amp;"), landing(), "dedupe",
        sub=dedupe_sub("overview"), meta=og(dd, DEDUPE_DESC, "logo-hackon.svg")), encoding="utf-8", newline="\n")
    for src, out, cur, title in [
        ("docs/INSTALL.md", "install.html", "install", "Install \u2014 HackOn Photo & Video DeDupe"),
        ("docs/HELP.md", "help.html", "help", "Help \u2014 HackOn Photo & Video DeDupe"),
    ]:
        html = helpdocs.render((ROOT / src).read_text(encoding="utf-8"))
        (SITE / out).write_text(shell(title, dd + " \u2014 " + DEDUPE_DESC.replace("A retro", "a retro").replace("&", "&amp;"),
                                      "<div class='wrap doc'>" + html + "</div>", "dedupe", sub=dedupe_sub(cur)),
                                encoding="utf-8", newline="\n")
    (SITE / "about.html").write_text(shell(
        "About | HackOn Systems", "The story behind HackOn Systems and the person building it.", about(), "about",
        foot=FOOT_CO), encoding="utf-8", newline="\n")
    (SITE / "buzzybox.html").write_text(shell(
        "BuzzyBox | HackOn Systems", "BuzzyBox is a new HackOn Systems project, taking shape. Soft launch placeholder page.",
        (PAGES / "buzzybox.html").read_text(encoding="utf-8"), "buzzy", foot=FOOT_CO,
        meta=og("BuzzyBox | HackOn Systems", "A new project from HackOn Systems, taking shape. More soon.", "buzzybox/buzzybox-intro.png")),
        encoding="utf-8", newline="\n")
    print("built:", ", ".join(sorted(p.name for p in SITE.glob("*.html"))))


if __name__ == "__main__":
    main()
