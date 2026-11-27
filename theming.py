# HackOn Photo & Video DeDupe
# Copyright (C) 2026 HackOn Systems
#
# This file is part of HackOn Photo & Video DeDupe, licensed under the GNU Affero
# General Public License v3.0 or later. It comes with NO WARRANTY, to the extent
# permitted by law. See the LICENSE file or <https://www.gnu.org/licenses/>.

"""The "lock to one colour" setting.

Normally the app changes phosphor colour per tab -- green everywhere, pink on
Whisparr, indigo on Lidarr, yellow on Mylar3 -- and flips green<->amber as an
easter egg. When the user locks the theme, every page uses one colour instead.

Preset modes reuse the exact body classes already defined in layout.html, so a
locked preset renders identically to that tab's colour. A custom colour is
turned into the same six CSS variables those classes set, scaled down from the
chosen phosphor colour.
"""

# The preset lock modes map straight onto the body classes in layout.html.
# "green" is the default look, which carries no body class.
PRESET_CLASS = {
    "green":  "",
    "amber":  "amber",
    "pink":   "pink",
    "indigo": "indigo",
    "yellow": "yellow",
}

MODES = tuple(PRESET_CLASS) + ("custom",)

# How the darker variables scale down from the main phosphor colour. Matched to
# the hand-tuned preset palettes in layout.html (e.g. yellow #e8e24e -> dim
# #8f8c30 is ~0.62, dark #2e2d0f ~0.21, bg #141407 ~0.09).
_DIM, _DARK, _BG = 0.62, 0.21, 0.09

# Commands flip to green on every non-green theme (see layout.html); a custom
# colour follows the same rule so command text stays readable on any backdrop.
_COMMAND_GREEN = "#33ff66"


def clean_hex(value):
    """Return a '#rrggbb' string, or '' if value isn't a usable hex colour.

    Accepts '#abc', 'abc', '#aabbcc', 'aabbcc' in any case.
    """
    if not isinstance(value, str):
        return ""
    text = value.strip().lstrip("#").lower()
    if len(text) == 3 and all(c in "0123456789abcdef" for c in text):
        text = "".join(c + c for c in text)
    if len(text) == 6 and all(c in "0123456789abcdef" for c in text):
        return "#" + text
    return ""


def _rgb(hex6):
    return tuple(int(hex6[i:i + 2], 16) for i in (1, 3, 5))


def _scaled_hex(rgb, factor):
    return "#" + "".join(f"{min(255, round(c * factor)):02x}" for c in rgb)


def palette_from_hex(value):
    """The six CSS variables for a custom colour, or None if it isn't usable.

    Returns {phos, rgb, dim, dark, bg, amber}.
    """
    hex6 = clean_hex(value)
    if not hex6:
        return None
    rgb = _rgb(hex6)
    return {
        "phos": hex6,
        "rgb": "{}, {}, {}".format(*rgb),
        "dim": _scaled_hex(rgb, _DIM),
        "dark": _scaled_hex(rgb, _DARK),
        "bg": _scaled_hex(rgb, _BG),
        "amber": _COMMAND_GREEN,
    }


def css_vars(palette):
    """A palette as the declaration body for `body.customtheme { ... }`."""
    return ("--phos:{phos};--rgb:{rgb};--dim:{dim};--dark:{dark};"
            "--bg:{bg};--amber:{amber};").format(**palette)


def resolve_lock(theme_lock):
    """Turn a stored theme_lock dict into render data for the templates:

    {enabled, mode, class, custom_css, custom_hex}
      enabled    -- whether the lock is on
      mode       -- green/amber/pink/indigo/yellow/custom (cleaned)
      class      -- body class to force ('' for green, 'customtheme' for custom)
      custom_css -- declaration body for body.customtheme (custom mode only)
      custom_hex -- the chosen hex, so the picker can show it
    """
    data = theme_lock if isinstance(theme_lock, dict) else {}
    enabled = bool(data.get("enabled"))
    mode = data.get("mode", "green")
    custom_hex = clean_hex(data.get("custom", ""))
    if mode == "custom":
        palette = palette_from_hex(custom_hex)
        if palette:
            return {"enabled": enabled, "mode": "custom", "class": "customtheme",
                    "custom_css": css_vars(palette), "custom_hex": custom_hex}
        mode = "green"   # unusable custom colour: fall back rather than break the page
    if mode not in PRESET_CLASS:
        mode = "green"
    return {"enabled": enabled, "mode": mode, "class": PRESET_CLASS[mode],
            "custom_css": "", "custom_hex": custom_hex}


def valid_theme_lock(data):
    """True when a stored theme_lock block has the right shape."""
    if not isinstance(data, dict):
        return False
    if not isinstance(data.get("enabled", False), bool):
        return False
    if data.get("mode", "green") not in MODES:
        return False
    custom = data.get("custom", "")
    if not isinstance(custom, str):
        return False
    return custom == "" or bool(clean_hex(custom))
