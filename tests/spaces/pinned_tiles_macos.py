# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Pinned tabs in the sidebar (pinned tiles plan, Task 1): does pinning through
the tab's right-click menu pin the tab, and is a tile drawn for it?

The debug page chrome://lt-spaces-internals/ runs ?tabmenu=<n>:togglepinned,
which is what the menu's "Pin tab" entry runs (TabStripModel::
ExecuteContextMenuCommand; ?pin= calls SetTabPinned, a different path, and is
what the older tests use), and describes the sidebar's tab views
("window"."ui"."chromium_views"."TabView": "views" with bounds and the pinned
or unpinned container each sits in). Pages come from a local server on
127.0.0.1; nothing else is contacted.

Run 1, fresh profile, the window untouched (no Spaces shown): three pages,
the second pinned through the menu command. The command is enabled and will
pin; the tab model has one pinned tab, the one pinned, in front; the sidebar's
pinned container holds exactly one tile for it, with a size, inside the
sidebar and above the first unpinned tab. The same command unpins it again.
Then all three pages are pinned: three tiles. The sizes and places of the
tiles are printed as notes (they are what Tasks 2 and 3 change).

Run 2, fresh profile, a window that shows Spaces (Work created and shown), Work
with three tabs: one of them pinned through the menu command, the same checks
(the tab leaves its Space's group, Work stays in focus mode).

Run 3 (pinned tiles plan, Task 2), fresh profile, an untouched window with ten
pages and the debug tab: 1, 3, 4 and then 10 tabs pinned through the menu
command (the debug tab, the active one, is the third to be pinned, so the
active tile is a pinned one). At each count, in the expanded sidebar: every
tile is 40 high, three per row (the last row may hold fewer), all tiles of a
row are as wide as every other tile and (A - 8) / 3 +- 1 (A = the width the
layout hands out: the pinned container's width minus the sidebar's horizontal
padding of 12, 216 in the 240 wide sidebar), 4 apart in a row and rows 4 apart,
inside the pinned container, the first unpinned tab below the last row, the
active tab's tile reported active. At three pinned tabs the collapse command
runs: one tile per row, still 40 high, rows 4 apart; and back again.

Run 4, fresh profile, default preferences, Work shown with ONE tab, that tab
pinned through the menu command: the tab is pinned at once, the Space keeps a
new tab page next to its pinned tab, and the pinned tile is drawn. Chromium
asks first before a command takes the last tab out of a saved tab group (every
Space's group is one), in a dialog that must be answered; the build skips it
for a Space's own group (OnRemovingAllTabsFromGroups, patch 0010). A FAIL here
with "groups_destroyed 1" and no change in "pinned_after" is that dialog (the
command may also hang the page's request; that is recorded as a failed check).
It runs last of the plain runs for that reason.

Run 5 (pinned tiles plan, Task 3), once with -AppleLanguages "(en)" and once
with "(nl)" (per process; both start a stray tab for the address "(en)" or
"(nl)", which stays an ordinary tab): the Space's name above the tiles, from the
debug page's "window"."ui"."title" (text, drawn, bounds, accessible role and
name, and the view right above it). Personal with one pinned tab, Work (a
second window of the profile checked too) with two. For the shown Space: the
title is drawn and reads its name, is a heading with that name, sits below the
separator and above the first tile, starts where the tiles start, inside the
sidebar on one line; the tiles are that Space's own. A rename shows at once,
also a very long name (still one line); switching to the other Space shows its
name and its tiles and back; collapsed the title is hidden and expanded again
it is back; a second window (no Spaces) draws none; after a restart both Spaces
keep their tiles and the title follows the shown Space, also after a switch.

Not covered: what anything looks like (colour, spacing, that a long name is
elided at its end: only that it is one line), real clicks, the menu as a person
opens it, dragging (no screen access; headless), the open tile's highlight
(checked in the tab model only, not in drawing), the tile's tooltip (its title)
is not checked.

Importable: pinned_tiles(state) -> list of dict(x, y, w, h, active, title),
the pinned tiles drawn in the sidebar, row by row (top to bottom, left to
right), from a debug page answer.

Usage: pinned_tiles_macos.py <app bundle> <chromedriver>

Exit 0 when every check passed, 1 when one failed, 2 when the test could not
run (the app is already running, the browser or chromedriver did not start, or
the build's debug page lacks ?tabmenu= or the tab views: a build is needed).
"""

import http.server
import json
import pathlib
import plistlib
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import spaces_macos as T  # noqa: E402
from lt_test_env import extra_browser_args  # noqa: E402

PINNED = "PinnedTabContainerView"
UNPINNED = "UnpinnedTabContainerView"


class NeedsBuild(Exception):
    """The build's debug page cannot do what the test needs."""


def tab_view_info(state):
    """The sidebar's tab views as the debug page reports them, or None."""
    try:
        return state["window"]["ui"]["chromium_views"]["TabView"]
    except (KeyError, TypeError):
        return None


def pinned_tiles(state):
    """The pinned tiles drawn in the sidebar, row by row: a list of
    dict(x, y, w, h, active, title). x and y are in the window, in points.
    `active` and `title` come from the tab model's pinned tabs in order (the
    container lays its tabs out row by row in that order); None when the two
    lists do not have the same length. Assumes the drawn order matches the model
    order."""
    info = tab_view_info(state)
    if not info or "views" not in info:
        raise NeedsBuild("the debug page does not list the tab views")
    views = [v for v in info["views"] if v["drawn"] and v["container"] == PINNED]
    views.sort(key=lambda v: (v["bounds"][1], v["bounds"][0]))
    model = [t for t in state["window"]["tabs"] if t["pinned"]]
    same = len(model) == len(views)
    return [dict(x=v["bounds"][0], y=v["bounds"][1], w=v["bounds"][2], h=v["bounds"][3],
                 active=model[i]["active"] if same else None,
                 title=model[i]["title"] if same else None)
            for i, v in enumerate(views)]


def unpinned_tops(state):
    """The top edge of every drawn unpinned tab view."""
    return [v["bounds"][1] for v in tab_view_info(state)["views"]
            if v["drawn"] and v["container"] == UNPINNED]


def settled(s, handle, seconds=15):
    """The debug page's answer once the sidebar stopped moving: tabs that are
    pinned or closed fade and slide for a moment, with one view more than
    tabs meanwhile. `handle` None: read from the tab chromedriver talked to
    last, without activating it (Session.peek), for a Space that was just
    switched away from."""
    last = None
    deadline = time.time() + seconds
    while True:
        st = s.state(handle) if handle else s.peek()
        info = tab_view_info(st)
        if not info or "views" not in info:
            raise NeedsBuild("the debug page does not list the tab views")
        signature = json.dumps(sorted(json.dumps(v, sort_keys=True) for v in info["views"]))
        pinned_views = [v for v in info["views"] if v["drawn"] and v["container"] == PINNED]
        model_pinned = [t for t in st["window"]["tabs"] if t["pinned"]]
        # Two equal readings a second apart, and no view more than tabs (a tab
        # that was just pinned or unpinned has a second view for a moment).
        if (signature == last and len(pinned_views) == len(model_pinned)) \
                or time.time() > deadline:
            return st
        last = signature
        time.sleep(1)


def tab_index(state, predicate):
    for i, tab in enumerate(state["window"]["tabs"]):
        if predicate(tab):
            return i
    raise RuntimeError(f"no such tab in {state['window']['tabs']}")


def menu(s, handle, index):
    """Runs the menu's pin command on tab `index` from `handle`. Returns the
    action's answer."""
    st = s.state(handle, f"?tabmenu={index}:togglepinned")
    action = st.get("action", {})
    if "tabmenu" not in action:
        raise NeedsBuild("the debug page does not know ?tabmenu=")
    return action


def note_tiles(label, st):
    ui = st["window"]["ui"]
    tiles = pinned_tiles(st)
    print(f"note {label}: sidebar {ui['sidebar']}, pinned container "
          f"{tab_view_info(st)['containers'].get(PINNED)}, tiles "
          + json.dumps([(t["x"], t["y"], t["w"], t["h"]) for t in tiles]))


def check_one_tile(c, st, title, label):
    """The checks every run makes after one tab was pinned."""
    tabs = st["window"]["tabs"]
    c.check(f"{label}: the model has exactly one pinned tab, in front, the one that was pinned",
            [t["pinned"] for t in tabs].count(True) == 1 and tabs[0]["pinned"]
            and tabs[0]["title"] == title, [(t["title"], t["pinned"]) for t in tabs])
    tiles = pinned_tiles(st)
    c.check(f"{label}: the sidebar draws exactly one pinned tile", len(tiles) == 1, tiles)
    if len(tiles) != 1:
        return
    tile = tiles[0]
    sidebar = st["window"]["ui"]["sidebar"]
    c.check(f"{label}: the tile has a size", tile["w"] > 0 and tile["h"] > 0, tile)
    c.check(f"{label}: the tile is inside the sidebar",
            T.inside([tile["x"], tile["y"], tile["w"], tile["h"]], sidebar), (tile, sidebar))
    tops = unpinned_tops(st)
    c.check(f"{label}: the tile is above the first unpinned tab",
            bool(tops) and tile["y"] + tile["h"] <= min(tops), (tile, tops))
    c.check(f"{label}: the tile is for the tab that was pinned",
            tile["title"] == title, tile)


def run_untouched(c, s, site):
    """Run 1."""
    h0 = s.handles()[0]
    s.go(h0, site + "/a")
    hb = s.new_tab(h0)
    s.go(hb, site + "/b")
    hd = s.new_tab(hb)
    st = settled(s, hd)
    c.need("the window shows no Spaces yet, three tabs, none pinned",
           st["window"]["shows_spaces"] is False and len(st["window"]["tabs"]) == 3
           and not any(t["pinned"] for t in st["window"]["tabs"]), st["window"]["tabs"])
    c.check("no pinned tile before anything is pinned", pinned_tiles(st) == [], pinned_tiles(st))

    index = tab_index(st, lambda t: t["url"] == site + "/b")
    action = menu(s, hd, index)
    c.check("the menu command is enabled and will pin",
            action.get("tabmenu") is True and action.get("enabled") is True
            and action.get("will_pin") is True, action)
    c.check("it leaves no group without tabs (the tabs are in no group)",
            action.get("groups_destroyed") == 0, action)
    c.check("it pinned the tab at once",
            action.get("pinned_after") == action.get("pinned_before", 0) + 1, action)
    st = settled(s, hd)
    check_one_tile(c, st, "/b", "untouched window")
    note_tiles("untouched window, one pinned tab", st)

    action = menu(s, hd, 0)
    c.check("the same command unpins it again",
            action.get("will_pin") is False and action.get("pinned_after") == 0, action)
    st = settled(s, hd)
    c.check("no pinned tile after unpinning", pinned_tiles(st) == [], pinned_tiles(st))

    # All three: the tab the page is read from is pinned too (it stays the one
    # chromedriver talks to).
    for _ in range(3):
        action = menu(s, hd, tab_index(st, lambda t: not t["pinned"]))
        st = settled(s, hd)
    tiles = pinned_tiles(st)
    c.check("three pinned tabs: three tiles, each with a size",
            len(tiles) == 3 and all(t["w"] > 0 and t["h"] > 0 for t in tiles), tiles)
    note_tiles("untouched window, three pinned tabs", st)


def spaces_window(c, s, site, pages):
    """Creates Work and shows it, opens `pages` in it. Returns (handle of a
    tab of Work to read from, the state)."""
    h0 = s.handles()[0]
    st = s.state(h0, "?create=Work&colour=1E8E3E")
    work = st["action"]["created"]
    known = set(s.handles())
    s.state(h0, f"?switch={work}")
    hw = s.new_handle(known)
    handles = [hw]
    for n, page in enumerate(pages):
        if n == 0:
            s.go(hw, site + page)
        else:
            h = s.new_tab(handles[-1])
            s.go(h, site + page)
            handles.append(h)
    return work, handles


def run_spaces_window(c, s, site):
    """Run 2."""
    work, handles = spaces_window(c, s, site, ["/w1", "/w2"])
    hd = s.new_tab(handles[-1])
    st = settled(s, hd)
    w = T.space(st, "Work")
    in_work = [t for t in st["window"]["tabs"] if t["group"] == w["group"]]
    c.need("Work is shown and has three tabs, none pinned",
           st["window"]["shows_spaces"] is True and st["window"]["active_space"] == work
           and len(w["tabs"]) == 3 and len(in_work) == 3 and not any(t["pinned"] for t in st["window"]["tabs"]),
           st["window"])
    index = tab_index(st, lambda t: t["url"] == site + "/w2")
    action = menu(s, hd, index)
    c.check("the menu command is enabled and will pin",
            action.get("tabmenu") is True and action.get("enabled") is True
            and action.get("will_pin") is True, action)
    c.check("it leaves no group without tabs (Work keeps two)",
            action.get("groups_destroyed") == 0, action)
    c.check("it pinned the tab at once",
            action.get("pinned_after") == action.get("pinned_before", 0) + 1, action)
    st = settled(s, hd)
    check_one_tile(c, st, "/w2", "window with Spaces")
    c.check("the window still shows Work, in focus mode",
            st["window"]["active_space"] == work
            and st["window"]["focused_group"] == T.space(st, "Work")["group"] != "", st["window"])
    pinned = [t for t in st["window"]["tabs"] if t["pinned"]]
    c.check("the pinned tab is in no group", len(pinned) == 1 and pinned[0]["group"] == "", pinned)
    note_tiles("window with Spaces, one pinned tab", st)


def run_last_tab(c, s, site):
    """Run 4."""
    label = "last tab of a Space"
    work, handles = spaces_window(c, s, site, [])
    hw = handles[0]
    st = settled(s, hw)
    w = T.space(st, "Work")
    c.need(f"{label}: Work is shown and has one tab", len(w["tabs"]) == 1
           and st["window"]["active_space"] == work, st["window"])
    index = tab_index(st, lambda t: t["active"])
    try:
        action = menu(s, hw, index)
    except NeedsBuild:
        raise
    except Exception as e:  # a dialog shown inside the page's request can hang it
        c.check(f"{label}: the menu command returned", False, f"{type(e).__name__}: {e}")
        raise T.Failed(label)
    c.check(f"{label}: the menu command is enabled and will pin",
            action.get("tabmenu") is True and action.get("enabled") is True
            and action.get("will_pin") is True, action)
    print(f"note {label}: the command's own report {json.dumps(action, sort_keys=True)}")
    c.check(f"{label}: the tab is pinned at once",
            action.get("pinned_after") == action.get("pinned_before", 0) + 1, action)
    time.sleep(2)
    st = settled(s, hw)
    pinned = [t for t in st["window"]["tabs"] if t["pinned"]]
    print(f"note {label}: two seconds later {len(pinned)} pinned tab(s), "
          f"{len(st['window']['tabs'])} tabs, shows_spaces {st['window']['shows_spaces']}")
    c.check(f"{label}: the tab is pinned (also after two seconds)", len(pinned) == 1, st["window"]["tabs"])
    others = [t for t in st["window"]["tabs"] if not t["pinned"] and t["group"]
              == T.space(st, "Work")["group"]]
    c.check(f"{label}: Work keeps a new tab page next to its pinned tab", len(others) == 1,
            st["window"]["tabs"])
    tiles = pinned_tiles(st)
    c.check(f"{label}: a tile is drawn for the pinned tab",
            len(tiles) == 1 and tiles[0]["w"] > 0 and tiles[0]["h"] > 0, tiles)
    note_tiles(label, st)


TOGGLE_COLLAPSE = 34061          # IDC_TOGGLE_VERTICAL_TABS_COLLAPSE
TILE_HEIGHT = 40                 # kVerticalTabPinnedHeight
GAP = 4                          # kTabPadding
PADDING = 12                     # kVerticalTabStripHorizontalPadding


def rows_of(tiles):
    """The tiles grouped by their top edge, top to bottom."""
    rows = {}
    for t in tiles:
        rows.setdefault(t["y"], []).append(t)
    return [sorted(rows[y], key=lambda t: t["x"]) for y in sorted(rows)]


def check_grid(c, st, count, label, columns):
    """The checks of run 3 at `count` pinned tabs; `columns` is 3 when the
    sidebar is expanded and 1 when it is collapsed."""
    tiles = pinned_tiles(st)
    c.check(f"{label}: {count} tiles are drawn", len(tiles) == count, tiles)
    if len(tiles) != count:
        return
    container = (tab_view_info(st)["containers"].get(PINNED) or {}).get("bounds")
    c.check(f"{label}: every tile is {TILE_HEIGHT} high",
            all(t["h"] == TILE_HEIGHT for t in tiles), [t["h"] for t in tiles])
    rows = rows_of(tiles)
    want = [min(columns, count - columns * i) for i in range((count + columns - 1) // columns)]
    c.check(f"{label}: {columns} tile(s) per row, the last row may hold fewer",
            [len(r) for r in rows] == want, ([len(r) for r in rows], want))
    c.check(f"{label}: rows are {GAP} apart",
            all(b[0]["y"] - (a[0]["y"] + a[0]["h"]) == GAP for a, b in zip(rows, rows[1:])),
            [(r[0]["y"], r[0]["h"]) for r in rows])
    c.check(f"{label}: tiles in a row are {GAP} apart",
            all(b["x"] - (a["x"] + a["w"]) == GAP for r in rows for a, b in zip(r, r[1:])),
            [[(t["x"], t["w"]) for t in r] for r in rows])
    widths = {t["w"] for t in tiles}
    c.check(f"{label}: all tiles are equally wide", len(widths) == 1, sorted(widths))
    if container and columns == 3:
        # The layout is handed the container's width less the sidebar's
        # horizontal padding (12): that is the area the three tiles and their
        # two gaps share.
        area = container[2] - PADDING
        expected = (area - 2 * GAP) / 3
        c.check(f"{label}: a tile is (area - {2 * GAP}) / 3 +- 1 wide (area {area}, so {expected:.1f})",
                all(abs(t["w"] - expected) <= 1 for t in tiles), [t["w"] for t in tiles])
    if container:
        c.check(f"{label}: the tiles are inside the pinned container",
                all(T.inside([t["x"], t["y"], t["w"], t["h"]], container) for t in tiles),
                (container, tiles))
    last_bottom = max(t["y"] + t["h"] for t in tiles)
    tops = unpinned_tops(st)
    c.check(f"{label}: the first unpinned tab starts below the last row",
            bool(tops) and min(tops) >= last_bottom, (min(tops) if tops else None, last_bottom))
    active = [t for t in tiles if t["active"]]
    tabs = st["window"]["tabs"]
    pinned_active = any(t["pinned"] and t["active"] for t in tabs)
    c.check(f"{label}: the active tab's tile is reported active (and no other)",
            len(active) == (1 if pinned_active else 0), (pinned_active, active))


def pin_next(c, s, hd, st, active):
    """Pins the first unpinned tab, or the active one when `active`."""
    if active:
        index = tab_index(st, lambda t: t["active"])
    else:
        index = tab_index(st, lambda t: not t["pinned"] and not t["active"])
    action = menu(s, hd, index)
    c.need(f"the menu pinned tab {index}",
           action.get("pinned_after") == action.get("pinned_before", 0) + 1, action)
    return settled(s, hd, 5)


def run_grid(c, s, site):
    """Run 3."""
    h0 = s.handles()[0]
    s.go(h0, site + "/p0")
    last = h0
    for n in range(1, 10):
        last = s.new_tab(last)
        s.go(last, site + f"/p{n}")
    hd = s.new_tab(last)
    st = settled(s, hd)
    c.need("eleven tabs, none pinned", len(st["window"]["tabs"]) == 11
           and not any(t["pinned"] for t in st["window"]["tabs"]), st["window"]["tabs"])
    wide = st["window"]["ui"]["sidebar"][2]
    note_tiles("grid, nothing pinned", st)
    pinned = 0
    for count in (1, 3, 4, 10):
        while pinned < count:
            # The debug tab (active) is the third tile, so that the active
            # tab's tile is a pinned one from then on.
            st = pin_next(c, s, hd, st, active=(pinned == 2))
            pinned += 1
        st = settled(s, hd)
        check_grid(c, st, count, f"{count} pinned", 3)
        note_tiles(f"grid, {count} pinned", st)
        if count == 3:
            # Chromium caps the collapsed pinned area at half the sidebar
            # height, so from 4 pins it scrolls.
            r = s.state(hd, f"?command={TOGGLE_COLLAPSE}")
            c.check("the collapse command ran", r["action"]["command"] is True, r["action"])
            time.sleep(2)
            st = settled(s, hd)
            c.check("the sidebar is narrower collapsed",
                    st["window"]["ui"]["sidebar"][2] < wide, st["window"]["ui"]["sidebar"])
            check_grid(c, st, count, f"{count} pinned, collapsed", 1)
            note_tiles(f"grid, {count} pinned, collapsed", st)
            s.state(hd, f"?command={TOGGLE_COLLAPSE}")
            time.sleep(2)
            st = settled(s, hd)
            check_grid(c, st, count, f"{count} pinned, expanded again", 3)


# Run 5: the Space's name above the tiles.

# Nothing reaches the network (the stray "(nl)" tab); local pages stay reachable.
NO_NETWORK = "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"
LONG_NAME = "A Space with a name far too long for the sidebar, on one line only"


def start_attached(base, binary, profile, lang):
    """Starts the browser from its executable for `lang` (this process only)
    and attaches chromedriver to it. A restart comes back with the pages of
    the session (the browser continues where it was)."""
    port = T.free_port()
    subprocess.Popen([str(binary), f"--user-data-dir={profile}", "--use-mock-keychain",
                      "--no-first-run", f"--remote-debugging-port={port}", NO_NETWORK,
                      *extra_browser_args(), "-AppleLanguages", f"({lang})"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(120):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=2).read()
            break
        except OSError:
            time.sleep(0.5)
    else:
        raise RuntimeError("the browser did not open its DevTools port")
    time.sleep(3)                             # let session restore finish
    return T.Session(base, binary, profile, attach=port)


def stop_browser(profile):
    """A normal quit (TERM) of this run's browser, found by its profile."""
    subprocess.run(["pkill", "-TERM", "-f", f"user-data-dir={profile}"], check=False)
    if not T.wait_for_exit(profile):
        raise RuntimeError("the browser did not stop")


def title_info(st):
    """window.ui.title as the debug page reports it; {} when the build has none."""
    return st["window"]["ui"].get("title") or {}


def pinned_pages(st, site):
    return [t["url"][len(site):] for t in st["window"]["tabs"] if t["pinned"]]


def space_name(st, space_id):
    return next(x["name"] for x in st["spaces"] if x["id"] == space_id)


def wait_state(s, handle, predicate, seconds=8):
    """The settled debug page's answer once `predicate(answer)` holds (the
    title is brought up to date a turn of the message loop after a change, the
    tabs of a switched Space a little later); the last answer when it does not
    in time. `handle` None reads without activating a tab (see settled)."""
    last = None
    for _ in range(seconds * 2):
        last = s.state(handle) if handle else s.peek()
        if predicate(last):
            break
        time.sleep(0.5)
    return settled(s, handle, 8) if predicate(last) else last


def shows(name, pages, site):
    """True when the window shows the Space called `name` with exactly `pages`
    pinned and the title says so."""
    return lambda st: (title_info(st).get("text") == name
                       and pinned_pages(st, site) == pages
                       and len(pinned_tiles(st)) == len(pages))


def check_title(c, st, label, name, pages, site):
    """The checks of run 5 for the Space that is shown: its name is `name` and
    `pages` (paths) are its pinned tabs."""
    ui = st["window"]["ui"]
    t = title_info(st)
    above = t.get("above") or {}
    bounds = t.get("bounds")
    tiles = pinned_tiles(st)
    c.check(f"{label}: the sidebar draws the title", t.get("visible") is True, t or "no title in the answer")
    c.check(f"{label}: it reads the Space's name {name!r}", t.get("text") == name, t.get("text"))
    c.check(f"{label}: it is a heading with that name",
            t.get("role") == "heading" and t.get("name") == name, (t.get("role"), t.get("name")))
    c.check(f"{label}: the view right above it is the separator",
            "Separator" in above.get("class", ""), above)
    c.check(f"{label}: it sits below the separator",
            bool(bounds) and bool(above.get("bounds"))
            and bounds[1] >= above["bounds"][1] + above["bounds"][3], (bounds, above))
    c.check(f"{label}: the Space's own pinned tabs {pages} are the tiles",
            pinned_pages(st, site) == pages and len(tiles) == len(pages), (pinned_pages(st, site), tiles))
    if tiles:
        c.check(f"{label}: it sits above the first tile",
                bool(bounds) and bounds[1] + bounds[3] <= min(tl["y"] for tl in tiles),
                (bounds, tiles[:1]))
        c.check(f"{label}: it starts where the tiles start",
                bool(bounds) and abs(bounds[0] - min(tl["x"] for tl in tiles)) <= 1,
                (bounds, [tl["x"] for tl in tiles]))
    c.check(f"{label}: it is inside the sidebar, on one line",
            bool(bounds) and T.inside(bounds, ui["sidebar"]) and 0 < bounds[3] <= 30,
            (bounds, ui["sidebar"]))


def run_title(c, base, binary, profile, site, lang):
    """Run 5, in `lang`."""
    s = start_attached(base, binary, profile, lang)
    try:
        h0 = s.handles()[0]
        st = s.state(h0)
        c.check(f"{lang}: the browser runs in {lang}",
                s.script(h0, "return navigator.language;").startswith(lang),
                s.script(h0, "return navigator.language;"))
        c.need(f"{lang}: a fresh profile has one Space, Personal",
               [x["name"] for x in st["spaces"]] == ["Personal"], st["spaces"])
        personal = st["spaces"][0]["id"]
        t = title_info(st)
        c.check(f"{lang}: untouched window: the title is drawn when the switcher is "
                "(same rule), and reads Personal",
                t.get("visible") is not None and t["visible"] == st["window"]["ui"]["switcher"]["visible"]
                and t.get("text") == "Personal", (t, st["window"]["ui"]["switcher"]["visible"]))

        # Personal with one pinned tab.
        hp1 = s.new_tab(h0)
        s.go(hp1, site + "/p1")
        hpd = s.new_tab(hp1)
        s.go(hpd, site + "/p2")
        st = settled(s, hpd)
        menu(s, hpd, tab_index(st, lambda x: x["url"] == site + "/p1"))
        st = settled(s, hpd)
        check_title(c, st, f"{lang}: Personal", "Personal", ["/p1"], site)

        # Work with two.
        work, handles = spaces_window(c, s, site, ["/w1", "/w2", "/w3"])
        hd = s.new_tab(handles[-1])
        st = settled(s, hd)
        for page in ("/w1", "/w2"):
            menu(s, hd, tab_index(st, lambda x: x["url"] == site + page))
            st = settled(s, hd)
        c.need(f"{lang}: Work is shown with two pinned tabs",
               st["window"]["active_space"] == work and pinned_pages(st, site) == ["/w1", "/w2"], st["window"])
        check_title(c, st, f"{lang}: Work", "Work", ["/w1", "/w2"], site)

        # A second window of the profile shows no Spaces: no title either.
        h2w = T.call("POST", f"{s.url}/window/new", {"type": "window"})["handle"]
        st2 = s.state(h2w)
        t2 = title_info(st2)
        c.check(f"{lang}: a second window (no Spaces) draws no title",
                st2["window"]["shows_spaces"] is False and t2.get("visible") is False, t2 or "no title in the answer")
        s.close(h2w)

        # Renaming shows at once; a very long name is still one line.
        for new in ("Team Blauw", LONG_NAME, "Team Blauw"):
            s.state(hd, f"?rename={work}:{new}")
            st = wait_state(s, hd, lambda x, n=new: title_info(x).get("text") == n)
            c.check(f"{lang}: renamed to {new[:20]!r}: the title follows",
                    title_info(st).get("text") == new and title_info(st).get("name") == new
                    and space_name(st, work) == new, (title_info(st).get("text"), space_name(st, work)))
            check_title(c, st, f"{lang}: Work renamed to {new[:20]!r}", new, ["/w1", "/w2"], site)

        # The other Space and back.
        s.state(hd, f"?switch={personal}")
        st = wait_state(s, hpd, shows("Personal", ["/p1"], site))
        check_title(c, st, f"{lang}: switched to Personal", "Personal", ["/p1"], site)
        s.state(hpd, f"?switch={work}")
        st = wait_state(s, hd, shows("Team Blauw", ["/w1", "/w2"], site))
        check_title(c, st, f"{lang}: back in Work", "Team Blauw", ["/w1", "/w2"], site)

        # Collapsed: hidden. Expanded again: back.
        r = s.state(hd, f"?command={TOGGLE_COLLAPSE}")
        c.check(f"{lang}: the collapse command ran", r["action"]["command"] is True, r["action"])
        time.sleep(2)
        st = settled(s, hd)
        c.check(f"{lang}: collapsed: the sidebar is narrow and the title is hidden",
                st["window"]["ui"]["sidebar"][2] < 100 and title_info(st).get("visible") is False,
                (st["window"]["ui"]["sidebar"], title_info(st) or "no title in the answer"))
        s.state(hd, f"?command={TOGGLE_COLLAPSE}")
        time.sleep(2)
        st = settled(s, hd)
        check_title(c, st, f"{lang}: expanded again", "Team Blauw", ["/w1", "/w2"], site)
        time.sleep(2)
    finally:
        stop_browser(profile)

    # Restart: Work is shown; both Spaces keep their tiles.
    s = start_attached(base, binary, profile, lang)
    try:
        hn = s.fresh_tab()
        st = wait_state(s, hn, shows("Team Blauw", ["/w1", "/w2"], site))
        c.check(f"{lang}: after a restart both Spaces are there, Work is shown",
                len(st["spaces"]) == 2 and st["window"]["active_space"] == work, st.get("spaces"))
        check_title(c, st, f"{lang}: after a restart, Work", "Team Blauw", ["/w1", "/w2"], site)
        s.state(hn, f"?switch={personal}")
        st = wait_state(s, None, shows("Personal", ["/p1"], site))
        c.check(f"{lang}: after a restart Personal can be shown", st["window"]["active_space"] == personal,
                st["window"]["active_space"])
        check_title(c, st, f"{lang}: after a restart, Personal", "Personal", ["/p1"], site)
    finally:
        stop_browser(profile)


def main(argv):
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    app, driver = (pathlib.Path(p).resolve() for p in argv[1:3])
    with open(app / "Contents" / "Info.plist", "rb") as f:
        binary = app / "Contents" / "MacOS" / plistlib.load(f)["CFBundleExecutable"]
    if subprocess.run(["pgrep", "-f", f"{app}/Contents/"], stdout=subprocess.DEVNULL).returncode == 0:
        print(f"pinned_tiles: {app} is already running; quit it first", file=sys.stderr)
        return 2

    work = pathlib.Path(tempfile.mkdtemp(prefix="browserlt-pinned-"))
    profiles = [work / f"profile{n}" for n in range(1, 7)]
    driver_proc = None
    server = None
    c = T.Checks()
    try:
        port = T.free_port()

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                body = f"<!doctype html><title>{self.path}</title><p>{self.path}</p>".encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        site = f"http://127.0.0.1:{port}"

        dport = T.free_port()
        driver_proc = subprocess.Popen([str(driver), f"--port={dport}"],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(2)
        base = f"http://127.0.0.1:{dport}"

        for number, (profile, run) in enumerate((
                (profiles[0], lambda s: run_untouched(c, s, site)),
                (profiles[1], lambda s: run_spaces_window(c, s, site)),
                (profiles[2], lambda s: run_grid(c, s, site)),
                (profiles[3], lambda s: run_last_tab(c, s, site)),
        ), 1):
            print(f"-- run {number}")
            s = T.Session(base, binary, profile, ())
            try:
                run(s)
            except T.Failed:
                pass
            finally:
                # A dialog that is still open can keep the browser from
                # quitting; this run's processes go with the profile's path.
                try:
                    s.quit()
                except Exception:  # a hung browser: it is killed below
                    pass
                if not T.wait_for_exit(profile, 10):
                    print(f"note run {number}: the browser did not quit by itself (a dialog?)")
                    subprocess.run(["pkill", "-f", f"user-data-dir={profile}"], check=False)
                    T.wait_for_exit(profile, 10)
        for lang, profile in (("en", profiles[4]), ("nl", profiles[5])):
            print(f"-- run 5 ({lang})")
            try:
                run_title(c, base, binary, profile, site, lang)
            except T.Failed:
                pass
        print(f"pinned_tiles: {'PASS' if not c.failed else f'FAIL ({c.failed} checks)'}")
        return 0 if not c.failed else 1
    except NeedsBuild as e:
        print(f"pinned_tiles: needs a newer build: {e}", file=sys.stderr)
        return 2
    except Exception as e:  # the test itself failed to run
        print(f"pinned_tiles: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    finally:
        if driver_proc is not None:
            driver_proc.terminate()
            try:
                driver_proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                driver_proc.kill()
        if server is not None:
            server.shutdown()
        for profile in profiles:
            subprocess.run(["pkill", "-9", "-f", f"user-data-dir={profile}"], check=False)
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
