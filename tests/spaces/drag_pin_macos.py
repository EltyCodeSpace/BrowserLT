# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Drag to pin (drag-to-pin plan, Task 1): the model step a live drag in the
sidebar calls when the pointer crosses between the tiles and the tab list.

The debug page chrome://lt-spaces-internals/ runs ?droppin=<n>[,<n>...]:<0|1>:<target>:
select only tabs n (the first active), pin (1) or unpin (0) them with
browserlt::SetSelectedTabsPinned,
then MoveSelectedTabsTo(target, group), group being the active Space's group
when unpinning in a window that shows Spaces: the two steps the drag makes. It
reports changed, pinned_after, index_after, group_after_is_space, active_after,
groups_destroyed and indices_after. Pages come from a local server on 127.0.0.1.

Run 1, fresh profile, Work shown with the debug tab and pages /w1../w4, /w1
and /w2 pinned (two tiles, three list tabs: /w3, /w4 and the debug tab):
  - /w4 dropped on the tiles at 0: pinned, at index 0, in no group, still the
    active tab; the model has three pinned tabs (/w4 /w1 /w2) and the sidebar
    draws three tiles; Work keeps two list tabs.
  - Nothing changes when the state already matches: pinning /w4 again, and
    "unpinning" a list tab; `changed` is false and the order is as it was.
  - The tile /w4 dropped on Work's second list tab (the target is that tab's
    index): unpinned, in Work's group (the Space's, as the debug page knows
    it), at exactly that index; two tiles again.
  - /w3 dropped in the tiles between /w1 and /w2: pinned at index 1.
  - Restart (a normal quit and start): the pins and their order (/w1 /w3 /w2)
    and the order of the pages (/w1 /w3 /w2 /w4) are the same.

Run 2, fresh profile, Work shown with ONE tab, that tab pinned by the drop's
step: it is pinned at once (the command reports one group left without tabs
and asks nothing), the Space keeps a new tab page next to its pinned tab, and
a tile is drawn.

Run 3, fresh profile, Work shown with the debug tab and pages /w1../w6, /w1
and /w2 pinned: several tabs at once, as a drag of a multi-selection does.
  - The list tabs /w3 and /w5 (not next to each other) dropped on the tiles at
    1: both pinned, at 1 and 2 in their order (/w1 /w3 /w5 /w2), /w3 still
    active.
  - The tiles /w1 and /w5 (not next to each other) dropped on the list right
    after /w4: both unpinned, there in their order, in Work's group; the pages
    are in the order /w3 /w2 /w4 /w1 /w5 /w6.

Every run in English and in Dutch (-AppleLanguages "(en)" / "(nl)", per
process; each starts a stray tab for the address "(en)" or "(nl)").

Not covered: a real drag (no screen access; headless). The drag itself (Task
2: routing by pointer, the drag controller's pin step, Esc) is checked by
hand. Only the model step.

Usage: drag_pin_macos.py <app bundle> <chromedriver> [en|nl]
(no language: both)

Exit 0 when every check passed, 1 when one failed, 2 when the test could not
run (the app is already running, the browser or chromedriver did not start, or
the build's debug page lacks ?droppin=: a build is needed).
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

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import spaces_macos as T  # noqa: E402
import pinned_tiles_macos as P  # noqa: E402


def droppin(s, handle, index, pin, target):
    """Runs the debug page's drop step from `handle` for tab `index` (or a list
    of tabs, the first one active). Returns the action's answer."""
    tabs = ",".join(str(i) for i in index) if isinstance(index, (list, tuple)) else index
    st = s.state(handle, f"?droppin={tabs}:{1 if pin else 0}:{target}")
    action = st.get("action", {})
    if "droppin" not in action:
        raise P.NeedsBuild("the debug page does not know ?droppin=")
    return action


def pages_in_order(st, site):
    return [t["url"][len(site):] for t in st["window"]["tabs"] if t["url"].startswith(site)]


def list_tabs(st):
    """(index, tab) of Work's unpinned tabs, in order."""
    group = T.space(st, "Work")["group"]
    return [(i, t) for i, t in enumerate(st["window"]["tabs"])
            if t["group"] == group and not t["pinned"]]


def index_of(st, site, page):
    return P.tab_index(st, lambda t: t["url"] == site + page)


def check_model(c, st, site, label, pinned, listed):
    """The pinned tabs are `pinned` (pages, in order), Work's list tabs among
    the pages are `listed`, and the sidebar draws one tile per pinned tab."""
    group = T.space(st, "Work")["group"]
    c.check(f"{label}: the pinned tabs are {pinned}", P.pinned_pages(st, site) == pinned,
            P.pinned_pages(st, site))
    c.check(f"{label}: Work's list holds {listed} (and the debug tab)",
            [t["url"][len(site):] for _, t in list_tabs(st) if t["url"].startswith(site)] == listed,
            [t["url"] for _, t in list_tabs(st)])
    c.check(f"{label}: no pinned tab is in a group",
            all(t["group"] == "" for t in st["window"]["tabs"] if t["pinned"]),
            [(t["url"], t["group"]) for t in st["window"]["tabs"] if t["pinned"]])
    c.check(f"{label}: the sidebar draws {len(pinned)} tiles", len(P.pinned_tiles(st)) == len(pinned),
            P.pinned_tiles(st))
    c.check(f"{label}: Work is still shown, in focus mode",
            st["window"]["focused_group"] == group != "", st["window"]["focused_group"])


def run_pages(c, base, binary, profile, site, lang):
    """Run 1."""
    label = f"{lang}"
    s = P.start_attached(base, binary, profile, lang)
    try:
        work, handles = P.spaces_window(c, s, site, ["/w1", "/w2", "/w3", "/w4"])
        hd = s.new_tab(handles[-1])
        st = P.settled(s, hd)
        for page in ("/w1", "/w2"):
            P.menu(s, hd, index_of(st, site, page))
            st = P.settled(s, hd)
        c.need(f"{label}: Work is shown with /w1 /w2 pinned and three list tabs",
               st["window"]["active_space"] == work and P.pinned_pages(st, site) == ["/w1", "/w2"]
               and len(list_tabs(st)) == 3, st["window"])

        # Pin /w4 by dropping it on the tiles at 0.
        action = droppin(s, hd, index_of(st, site, "/w4"), True, 0)
        c.check(f"{label}: pin /w4 at 0: the step changed it, it is pinned, at index 0",
                action.get("droppin") is True and action.get("changed") is True
                and action.get("pinned_after") is True and action.get("index_after") == 0, action)
        c.check(f"{label}: pin /w4 at 0: it is in no Space group and is still the active tab",
                action.get("group_after_is_space") is False and action.get("active_after") is True, action)
        st = P.settled(s, hd)
        check_model(c, st, site, f"{label}: after pinning /w4", ["/w4", "/w1", "/w2"], ["/w3"])
        c.check(f"{label}: Work keeps two list tabs", len(list_tabs(st)) == 2, list_tabs(st))

        # Nothing to do: already pinned; "unpinning" a tab that is a list tab.
        action = droppin(s, hd, index_of(st, site, "/w4"), True, 0)
        c.check(f"{label}: pinning /w4 again changes nothing",
                action.get("changed") is False and action.get("pinned_after") is True
                and action.get("index_after") == 0, action)
        w3 = index_of(st, site, "/w3")
        action = droppin(s, hd, w3, False, w3)
        c.check(f"{label}: unpinning the list tab /w3 changes nothing, and it stays in Work's group",
                action.get("changed") is False and action.get("pinned_after") is False
                and action.get("index_after") == w3 and action.get("group_after_is_space") is True, action)
        st = P.settled(s, hd)
        check_model(c, st, site, f"{label}: after the no-ops", ["/w4", "/w1", "/w2"], ["/w3"])

        # Unpin the /w4 tile onto Work's second list tab.
        target = list_tabs(st)[1][0]
        action = droppin(s, hd, index_of(st, site, "/w4"), False, target)
        c.check(f"{label}: unpin /w4 onto index {target}: changed, not pinned, at that index",
                action.get("changed") is True and action.get("pinned_after") is False
                and action.get("index_after") == target, action)
        c.check(f"{label}: unpin /w4: it is in Work's group and still the active tab",
                action.get("group_after_is_space") is True and action.get("active_after") is True, action)
        st = P.settled(s, hd)
        check_model(c, st, site, f"{label}: after unpinning /w4", ["/w1", "/w2"], ["/w3", "/w4"])
        c.check(f"{label}: /w4 is in Work's group at index {target}",
                index_of(st, site, "/w4") == target
                and st["window"]["tabs"][target]["group"] == T.space(st, "Work")["group"],
                st["window"]["tabs"][target])

        # Pin /w3 between the two tiles.
        action = droppin(s, hd, index_of(st, site, "/w3"), True, 1)
        c.check(f"{label}: pin /w3 at 1: changed, pinned, at index 1",
                action.get("changed") is True and action.get("pinned_after") is True
                and action.get("index_after") == 1 and action.get("group_after_is_space") is False, action)
        st = P.settled(s, hd)
        check_model(c, st, site, f"{label}: after pinning /w3", ["/w1", "/w3", "/w2"], ["/w4"])
        order = pages_in_order(st, site)
        c.need(f"{label}: the pages are in the order /w1 /w3 /w2 /w4", order == ["/w1", "/w3", "/w2", "/w4"], order)
        time.sleep(2)
    finally:
        P.stop_browser(profile)

    # Restart: pins, their order and the order of the pages survive.
    s = P.start_attached(base, binary, profile, lang)
    try:
        hn = s.fresh_tab()
        st = P.wait_state(s, hn, lambda x: P.pinned_pages(x, site) == ["/w1", "/w3", "/w2"])
        c.check(f"{label}: after a restart the pins and their order are the same",
                P.pinned_pages(st, site) == ["/w1", "/w3", "/w2"], P.pinned_pages(st, site))
        c.check(f"{label}: after a restart the pages are in the same order",
                pages_in_order(st, site) == ["/w1", "/w3", "/w2", "/w4"], pages_in_order(st, site))
        c.check(f"{label}: after a restart three tiles are drawn", len(P.pinned_tiles(st)) == 3,
                P.pinned_tiles(st))
    finally:
        P.stop_browser(profile)


def run_last_tab(c, base, binary, profile, site, lang):
    """Run 2."""
    label = f"{lang}, last tab"
    s = P.start_attached(base, binary, profile, lang)
    try:
        work, handles = P.spaces_window(c, s, site, [])
        hw = handles[0]
        st = P.settled(s, hw)
        c.need(f"{label}: Work is shown and has one tab",
               len(T.space(st, "Work")["tabs"]) == 1 and st["window"]["active_space"] == work, st["window"])
        index = P.tab_index(st, lambda t: t["active"])
        try:
            action = droppin(s, hw, index, True, 0)
        except P.NeedsBuild:
            raise
        except Exception as e:  # a dialog shown inside the page's request can hang it
            c.check(f"{label}: the step returned", False, f"{type(e).__name__}: {e}")
            raise T.Failed(label)
        print(f"note {label}: the step's own report {json.dumps(action, sort_keys=True)}")
        c.check(f"{label}: the step pinned the tab at once, at index 0",
                action.get("changed") is True and action.get("pinned_after") is True
                and action.get("index_after") == 0, action)
        c.check(f"{label}: the Space's only tab was the only tab of its group (no dialog was needed)",
                action.get("groups_destroyed") == 1, action)
        c.check(f"{label}: the pinned tab is still the active tab", action.get("active_after") is True, action)
        time.sleep(2)
        st = P.settled(s, hw)
        pinned = [t for t in st["window"]["tabs"] if t["pinned"]]
        c.check(f"{label}: the tab is pinned (also after two seconds)", len(pinned) == 1, st["window"]["tabs"])
        group = T.space(st, "Work")["group"]
        others = [t for t in st["window"]["tabs"] if not t["pinned"] and t["group"] == group != ""]
        c.check(f"{label}: Work keeps a new tab page next to its pinned tab", len(others) == 1,
                st["window"]["tabs"])
        tiles = P.pinned_tiles(st)
        c.check(f"{label}: a tile is drawn for the pinned tab",
                len(tiles) == 1 and tiles[0]["w"] > 0 and tiles[0]["h"] > 0, tiles)
    finally:
        P.stop_browser(profile)


def run_several(c, base, binary, profile, site, lang):
    """Run 3: several tabs at once, as a drag of a multi-selection."""
    label = f"{lang}, several tabs"
    s = P.start_attached(base, binary, profile, lang)
    try:
        work, handles = P.spaces_window(c, s, site, ["/w1", "/w2", "/w3", "/w4", "/w5", "/w6"])
        hd = s.new_tab(handles[-1])
        st = P.settled(s, hd)
        for page in ("/w1", "/w2"):
            P.menu(s, hd, index_of(st, site, page))
            st = P.settled(s, hd)
        c.need(f"{label}: Work is shown with /w1 /w2 pinned and five list tabs",
               st["window"]["active_space"] == work and P.pinned_pages(st, site) == ["/w1", "/w2"]
               and len(list_tabs(st)) == 5, st["window"])

        # Pin the list tabs /w3 and /w5 (not next to each other) together, between /w1 and /w2.
        action = droppin(s, hd, [index_of(st, site, "/w3"), index_of(st, site, "/w5")], True, 1)
        c.check(f"{label}: pin /w3 and /w5 at 1: the step knows a list of tabs and changed them",
                action.get("droppin") is True and action.get("changed") is True, action)
        c.check(f"{label}: pin /w3 and /w5 at 1: they are at 1 and 2, pinned, /w3 still active",
                action.get("indices_after") == [1, 2] and action.get("pinned_after") is True
                and action.get("group_after_is_space") is False and action.get("active_after") is True, action)
        st = P.settled(s, hd)
        check_model(c, st, site, f"{label}: after pinning /w3 and /w5",
                    ["/w1", "/w3", "/w5", "/w2"], ["/w4", "/w6"])

        # Unpin the tiles /w1 and /w5 (not next to each other) together, right
        # after /w4. Unpinned they come before /w4, so once they are taken out
        # /w4 is two places further up: the target is its index now, minus 1.
        target = index_of(st, site, "/w4") - 1
        action = droppin(s, hd, [index_of(st, site, "/w1"), index_of(st, site, "/w5")], False, target)
        c.check(f"{label}: unpin /w1 and /w5 to {target}: changed, there in their order, not pinned",
                action.get("droppin") is True and action.get("changed") is True
                and action.get("indices_after") == [target, target + 1]
                and action.get("pinned_after") is False, action)
        c.check(f"{label}: unpin /w1 and /w5: in Work's group, /w1 still active",
                action.get("group_after_is_space") is True and action.get("active_after") is True, action)
        st = P.settled(s, hd)
        check_model(c, st, site, f"{label}: after unpinning /w1 and /w5",
                    ["/w3", "/w2"], ["/w4", "/w1", "/w5", "/w6"])
        order = pages_in_order(st, site)
        c.check(f"{label}: the pages are in the order /w3 /w2 /w4 /w1 /w5 /w6",
                order == ["/w3", "/w2", "/w4", "/w1", "/w5", "/w6"], order)
        group = T.space(st, "Work")["group"]
        c.check(f"{label}: /w1 and /w5 are in Work's group",
                all(t["group"] == group for t in st["window"]["tabs"]
                    if t["url"] in (site + "/w1", site + "/w5")), st["window"]["tabs"])
    finally:
        P.stop_browser(profile)


def main(argv):
    if len(argv) not in (3, 4) or (len(argv) == 4 and argv[3] not in ("en", "nl")):
        print(__doc__, file=sys.stderr)
        return 2
    app, driver = (pathlib.Path(p).resolve() for p in argv[1:3])
    langs = [argv[3]] if len(argv) == 4 else ["en", "nl"]
    with open(app / "Contents" / "Info.plist", "rb") as f:
        binary = app / "Contents" / "MacOS" / plistlib.load(f)["CFBundleExecutable"]
    if subprocess.run(["pgrep", "-f", f"{app}/Contents/"], stdout=subprocess.DEVNULL).returncode == 0:
        print(f"drag_pin: {app} is already running; quit it first", file=sys.stderr)
        return 2

    work = pathlib.Path(tempfile.mkdtemp(prefix="browserlt-dragpin-"))
    runs = (run_pages, run_last_tab, run_several)
    profiles = [work / f"profile{n}" for n in range(1, len(runs) * len(langs) + 1)]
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

        for n, lang in enumerate(langs):
            for number, run in enumerate(runs, start=1):
                print(f"-- run {number} ({lang})")
                profile = profiles[len(runs) * n + number - 1]
                try:
                    run(c, base, binary, profile, site, lang)
                except T.Failed:
                    pass
                finally:
                    # A dialog that is still open can keep the browser from
                    # quitting; this run's processes go with the profile's path.
                    if not T.wait_for_exit(profile, 10):
                        print(f"note run {number} ({lang}): the browser did not quit by itself (a dialog?)")
                        subprocess.run(["pkill", "-f", f"user-data-dir={profile}"], check=False)
                        T.wait_for_exit(profile, 10)
        print(f"drag_pin: {'PASS' if not c.failed else f'FAIL ({c.failed} checks)'}")
        return 0 if not c.failed else 1
    except P.NeedsBuild as e:
        print(f"drag_pin: needs a newer build: {e}", file=sys.stderr)
        return 2
    except Exception as e:  # the test itself failed to run
        print(f"drag_pin: {type(e).__name__}: {e}", file=sys.stderr)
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
