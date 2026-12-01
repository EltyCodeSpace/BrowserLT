# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Checks the command bar in a running browser (plan 1c Tasks 6 and 7).

Drives the browser with chromedriver and reads and steers the command bar
through the debug page chrome://lt-command-bar-internals/ (JSON). With
--lt-test-actions the page also acts on the window it is loaded in:
?open=new|edit opens the bar (what Cmd+T and Cmd+L open), ?type=<text> types
into it, ?key=down|up|tab|enter|esc presses a key in it. Each answer is the
state after the action; while the bar is open it also gives the bar's
"bounds", the page "area" it is centred on and the browser "window", all in
screen coordinates [x, y, width, height]. Spaces and their tabs are read from
chrome://lt-spaces-internals/. Pages come from a local server on 127.0.0.1;
nothing else is contacted by the test, and Enter is never pressed on a
search row.

Both pages are read without activating their window (page() below): the bar
closes when the browser window becomes active again after the bar had been
active, and chromedriver's use() activates. Tabs are made and closed with
DevTools (Target.createTarget / Target.closeTarget through chromedriver's
goog/cdp/execute; a window handle is the target id), which leaves the tab
chromedriver talks to alone, so a bar stays open while a tab or window goes
away under it.

Run 1, fresh profile, no --lt-test-actions: the page answers only
{"enabled", "test_actions": false}, and ?open=new runs nothing.

Run 2, fresh profile, --lt-test-actions: the bar opens in "new" mode, its
rows fill in, keys are pressed, text changes, Esc closes it. Its bounds: at
most 600 px wide and centred on the page area (±2 px), and centred again
after chromedriver resizes the window while it is open.

Run 3, fresh profile, --lt-test-actions, Spaces A (Personal: the debug tab and
two pages) and B (two pages): the empty bar lists A's tabs first; Esc adds no
tab; whitespace is the empty bar; Down/Up move the selection; plain words give
no search row (the default engine is ungoogled's "No Search", which counts as
none) and Enter on them loads nothing; a tab of B is found from A and Enter
shows B without a new tab; Cmd+L from a page tab starts with its URL, and a
javascript: input loads nothing in either mode; a new address opens one tab
in the shown Space and its storage; Cmd+L loads in the same tab; a closed tab
is found as recently closed and Enter brings it back; a tab row whose tab
closed after the list was built opens its address in a new tab; Cmd+L whose
tab closed opens the address in a new tab; the "new Space" action creates and
shows a Space; a second window closed while its bar is open leaves the
browser up.

Run 4, run 3's profile, --incognito: a window without Spaces. The empty bar
lists only that window's tabs (no history, no recently closed, no actions),
no Space action is offered when typing a Space's name, and a new tab opens.

Run 5, fresh profile, --disable-features=LtCommandBar: IDC_LT_COMMAND_BAR
(Cmd+T's command, run through the Spaces page's ?command=) adds a tab, as
IDC_NEW_TAB did, and IDC_LT_COMMAND_BAR_EDIT adds none.

Not covered: what the bar looks like, real key presses and clicks; a search
row from a real engine (the default engine cannot be changed from a test: the
preference is protected and reset, and a macOS policy would be written to the
bundle id that the owner's own copy shares). Its place, last, is checked by
the rows unit tests.

Usage: command_bar_macos.py <app bundle> <chromedriver>

Exit 0 when every check passed, 1 when one failed, 2 when the test could not
run (the app is already running, the browser or chromedriver did not start).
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
import urllib.parse

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "spaces"))
from spaces_macos import (Checks, Failed, Session, call, free_port,  # noqa: E402
                          wait_for_exit)

INTERNALS = "chrome://lt-command-bar-internals/"
SPACES = "chrome://lt-spaces-internals/"
IDC_LT_COMMAND_BAR = 34119
IDC_LT_COMMAND_BAR_EDIT = 34120


def page(s, address, query=""):
    """Loads `address` with `query` in the tab chromedriver last talked to,
    without activating it, and returns its JSON (None when the page is not
    JSON). The tab is left on the plain address: an action in a tab's
    address runs again whenever the tab is loaded again."""
    call("POST", f"{s.url}/url", {"url": address + query})
    text = call("POST", f"{s.url}/execute/sync",
                {"script": "return document.body.innerText;", "args": []})
    if query:
        call("POST", f"{s.url}/url", {"url": address})
    try:
        return json.loads(text)
    except ValueError:
        return None


def act(s, query=""):
    return page(s, INTERNALS, query)


def spaces(s, query=""):
    return page(s, SPACES, query)


def typed(s, text):
    return act(s, "?type=" + urllib.parse.quote(text, safe=""))


def poll(s, ok, seconds=10):
    """Reads the page until `ok(state)` holds or time is up. Returns the last
    state."""
    st = None
    for _ in range(seconds * 4):
        st = act(s)
        if st is not None and ok(st):
            return st
        time.sleep(0.25)
    return st


def settled(s, ok=lambda st: True, seconds=10):
    """Like poll(), but also waits until the rows stop changing (they come in
    steps: open tabs at once, history and autocomplete later)."""
    last = None
    for _ in range(seconds * 2):
        st = act(s)
        if st is not None and st.get("open") and ok(st):
            if last is not None and st.get("rows") == last.get("rows"):
                return st
            last = st
        else:
            last = None
        time.sleep(0.5)
    return act(s)


def cdp(s, command, params):
    return call("POST", f"{s.url}/goog/cdp/execute", {"cmd": command, "params": params})


def targets(s):
    """The browser's tabs as DevTools lists them: id, url, title."""
    return [t for t in cdp(s, "Target.getTargets", {})["targetInfos"] if t["type"] == "page"]


def open_tab(s, url, background=False, seconds=15, context=None):
    """A tab made through DevTools; waits until its page is loaded. Returns
    its target id (also its chromedriver handle). Without `context` the tab
    is in the profile's own browser context, in a regular window."""
    params = {"url": url, "background": background}
    if context:
        params["browserContextId"] = context
    tid = cdp(s, "Target.createTarget", params)["targetId"]
    for _ in range(seconds * 4):
        if any(t["targetId"] == tid and t["url"] == url and t["title"] != url
               for t in targets(s)):
            break
        time.sleep(0.25)
    return tid


def close_tab(s, tid):
    cdp(s, "Target.closeTarget", {"targetId": tid})
    for _ in range(40):
        if all(t["targetId"] != tid for t in targets(s)):
            return
        time.sleep(0.25)


def debug_masked(rows):
    """The rows with the debug tab's own URL and title replaced: the test
    loads both debug pages in that tab, so they change between reads."""
    return [dict(r, url="<debug tab>", title="<debug tab>") if r["url"].startswith("chrome://lt-")
            else r for r in rows]


def space(st, sid):
    return next((x for x in st["spaces"] if x["id"] == sid), None)


def centred(st):
    """How far the bar's centre is from the centre of the page area, in px."""
    x, _, w, _ = st["bounds"]
    ax, _, aw, _ = st["area"]
    return abs((x + w / 2) - (ax + aw / 2))


def run_without_switch(c, s):
    # Talk to the tab once (this activates it), then only read it.
    s.use(s.handles()[0])
    st = act(s)
    c.need("without --lt-test-actions the page answers with JSON", st is not None, st)
    c.check("without --lt-test-actions the page reports test_actions=false",
            st.get("test_actions") is False, st)
    c.check("without --lt-test-actions the page reports only enabled and test_actions",
            set(st) == {"enabled", "test_actions"}, st)
    # The page does not describe the bar without the switch, so "open" is
    # never true here; what is checked is that the action did not run.
    st = act(s, "?open=new")
    c.check("without --lt-test-actions ?open=new runs nothing (no action, no bar state)",
            st is not None and set(st) == {"enabled", "test_actions"}
            and st.get("test_actions") is False, st)
    time.sleep(1)
    c.check("without --lt-test-actions the browser keeps its one tab",
            len(s.handles()) == 1)


def run_with_switch(c, s):
    s.use(s.handles()[0])
    st = act(s)
    c.need("with --lt-test-actions the page answers with JSON", st is not None, st)
    c.check("the page reports the feature on and test_actions=true",
            st.get("enabled") is True and st.get("test_actions") is True, st)
    c.check("the bar is closed before anything", st.get("open") is False, st)

    st = act(s, "?open=new")
    c.need("?open=new opens the bar", st is not None and st.get("open") is True, st)
    c.check("the bar is in new-tab mode", st.get("mode") == "new", st)
    c.check("the action reports that the bar opened",
            st.get("action", {}).get("opened") is True, st.get("action"))
    st = poll(s, lambda x: x.get("open") is True and x.get("rows"))
    c.check("the rows fill in (polled)", st is not None and bool(st.get("rows")), st)
    if st and st.get("rows"):
        kinds = {"open_tab", "bookmark", "history", "recently_closed", "action",
                 "search", "url"}
        c.check("every row has a known kind and a title",
                all(r.get("kind") in kinds and "title" in r for r in st["rows"]), st["rows"])
        c.check("the empty bar lists the open tab first",
                st["rows"][0]["kind"] == "open_tab", st["rows"])
        c.check("the selection is the first row", st.get("selected") == 0, st)

    # Bounds (Task 7): at most 600 px wide, centred on the page area.
    c.need("the open bar reports its bounds, the page area and the window",
           all(isinstance(st.get(k), list) and len(st[k]) == 4 for k in ("bounds", "area", "window")),
           st)
    print(f"     bounds {st['bounds']} area {st['area']} window {st['window']}")
    c.check("bar width is at most 600 px and more than 0", 0 < st["bounds"][2] <= 600, st["bounds"])
    c.check("bar is centred horizontally on the page area (±2 px)", centred(st) <= 2,
            (st["bounds"], st["area"]))
    c.check("bar sits inside the window, near the top of the page area",
            st["window"][1] <= st["area"][1] <= st["bounds"][1] <= st["area"][1] + 100, st)
    before = st
    rect = call("GET", f"{s.url}/window/rect")
    call("POST", f"{s.url}/window/rect",
         {"x": rect["x"], "y": rect["y"], "width": rect["width"] - 300, "height": rect["height"]})
    st = poll(s, lambda x: x.get("open") is True and x.get("area") != before["area"])
    c.check("after a window resize the bar is still open",
            st is not None and st.get("open") is True, st)
    if st and st.get("open"):
        print(f"     resized: bounds {st['bounds']} area {st['area']} window {st['window']}")
        c.check("after a window resize the page area changed", st["area"] != before["area"],
                (before["area"], st["area"]))
        c.check("after a window resize the bar is centred again (±2 px)", centred(st) <= 2,
                (st["bounds"], st["area"]))
        c.check("after a window resize the bar is still at most 600 px wide",
                0 < st["bounds"][2] <= 600, st["bounds"])

    for key in ("down", "up", "tab"):
        st = act(s, f"?key={key}")
        c.check(f"?key={key} is pressed in the open bar",
                st is not None and st.get("action", {}).get("pressed") is True
                and st.get("open") is True, st)
    st = act(s, "?key=nonsense")
    c.check("an unknown ?key= presses nothing and leaves the bar open",
            st is not None and st.get("action", {}).get("pressed") is False
            and st.get("open") is True, st)

    st = act(s, "?type=example")
    c.check("?type=example changes the text",
            st is not None and st.get("text") == "example"
            and st.get("action", {}).get("typed") is True, st)
    # On a fresh profile "example" matches nothing (there is no search row:
    # the default engine is ungoogled's "No Search"). A word of the open
    # tab's address finds that tab.
    act(s, "?type=internals")
    st = poll(s, lambda x: x.get("open") is True and x.get("text") == "internals"
              and bool(x.get("rows")))
    c.check("typed text that matches the open tab has rows (polled)",
            st is not None and bool(st.get("rows")) and st["rows"][0]["kind"] == "open_tab", st)

    st = act(s, "?key=esc")
    c.check("?key=esc closes the bar", st is not None and st.get("open") is False, st)
    time.sleep(1)
    st = act(s)
    c.check("the bar stays closed", st is not None and st.get("open") is False, st)
    c.check("the browser is still up with its one tab", len(s.handles()) == 1)


def run_spaces(c, s, site):
    h0 = s.handles()[0]
    s.use(h0)

    # Space A is Personal, with the debug tab and two pages; Space B gets two
    # pages.
    st = spaces(s)
    c.need("Spaces are on", st is not None and st.get("enabled") is True, st)
    a = st["spaces"][0]["id"]
    st = spaces(s, "?create=Bravo")
    b = st.get("action", {}).get("created")
    c.need("Space B is created", isinstance(b, int) and b != a, st.get("action"))
    known = set(s.handles())
    spaces(s, f"?switch={b}")
    hb = s.new_handle(known)
    s.go(hb, site + "/bravoone")             # B's first tab, shown
    open_tab(s, site + "/bravotwo")
    s.use(h0)                                # activating h0 shows A again
    open_tab(s, site + "/alphaone", background=True)
    open_tab(s, site + "/alphatwo", background=True)
    st = spaces(s)
    sa, sb = space(st, a), space(st, b)
    c.need("setup: A has 3 tabs (the debug tab and 2 pages), B has 2, A is shown",
           len(sa["tabs"]) == 3 and len(sb["tabs"]) == 2 and st["window"]["active_space"] == a,
           (sa["tabs"], sb["tabs"], st["window"]["active_space"]))
    a_urls = {"<debug tab>" if t["url"].startswith("chrome://lt-") else t["url"] for t in sa["tabs"]}

    # cmd_t_empty_lists_space_tabs
    count = len(s.handles())
    st = act(s, "?open=new")
    c.need("?open=new opens the bar", st is not None and st.get("open") is True, st)
    st = settled(s, lambda x: len(x.get("rows", [])) >= 3)
    rows = st.get("rows", [])
    c.check("cmd_t_empty_lists_space_tabs: the text is empty", st.get("text") == "", st.get("text"))
    c.check("cmd_t_empty_lists_space_tabs: the rows start with A's 3 tabs",
            len(rows) >= 3 and all(r["kind"] == "open_tab" and r["space"] == a for r in rows[:3])
            and {r["url"] for r in debug_masked(rows[:3])} == a_urls,
            ([(r["kind"], r["url"], r["space"]) for r in rows], a_urls))
    c.check("cmd_t_empty_lists_space_tabs: B's tabs are not in the empty bar",
            not any(r["kind"] == "open_tab" and r["space"] == b for r in rows),
            [(r["kind"], r["url"], r["space"]) for r in rows])
    empty_rows = debug_masked(rows)

    # selected moves with Down and Up.
    st = act(s, "?key=down")
    c.check("?key=down selects the second row", st.get("selected") == 1, st.get("selected"))
    st = act(s, "?key=up")
    c.check("?key=up selects the first row again", st.get("selected") == 0, st.get("selected"))

    # whitespace_is_empty
    typed(s, "   ")
    st = settled(s, lambda x: x.get("text") == "   ")
    c.check("whitespace_is_empty: '   ' gives the rows of the empty bar",
            st.get("text") == "   " and debug_masked(st.get("rows", [])) == empty_rows,
            (st.get("text"), st.get("rows"), empty_rows))

    # esc_leaves_no_tab
    st = act(s, "?key=esc")
    time.sleep(1)
    c.check("esc_leaves_no_tab: the bar closes and the tab count is the same",
            st.get("open") is False and len(s.handles()) == count, (st.get("open"), count, len(s.handles())))

    # no_search_row_for_no_search_engine: this build's default engine is
    # ungoogled's "No Search" (http://{searchTerms}), which counts as no
    # default engine. Plain words give no search row and no "go to" row, and
    # Enter loads nothing (no http://<words>/ host lookup).
    words = "lt command bar privacy"
    act(s, "?open=new")
    typed(s, words)
    st = settled(s, lambda x: x.get("text") == words)
    rows = st.get("rows", [])
    c.check("no_search_row_for_no_search_engine: plain words give no search row",
            not any(r["kind"] == "search" for r in rows), [(r["kind"], r["url"]) for r in rows])
    c.check("no_search_row_for_no_search_engine: and no row loads an address made of the words",
            not any(r["kind"] == "url" or "privacy" in urllib.parse.urlsplit(r["url"]).netloc
                    for r in rows), [(r["kind"], r["url"]) for r in rows])
    before = sorted((t["url"], t["title"]) for t in targets(s) if t["targetId"] != h0)
    st = act(s, "?key=enter")
    time.sleep(1.5)
    after = sorted((t["url"], t["title"]) for t in targets(s) if t["targetId"] != h0)
    c.check("no_search_row_for_no_search_engine: Enter adds no tab and loads nothing",
            st.get("action", {}).get("pressed") is False and len(s.handles()) == count
            and before == after and not any("privacy" in u for u, _ in after),
            (st.get("action"), count, len(s.handles()), before, after))
    act(s, "?key=esc")

    # type_finds_tab_in_other_space
    act(s, "?open=new")
    typed(s, "bravoone")
    st = settled(s, lambda x: x.get("text") == "bravoone" and x.get("rows"))
    rows = st.get("rows", [])
    c.check("type_finds_tab_in_other_space: the first row is B's tab",
            bool(rows) and rows[0]["kind"] == "open_tab" and rows[0]["space"] == b
            and rows[0]["url"] == site + "/bravoone", rows[:3])
    st = act(s, "?key=enter")
    c.check("type_finds_tab_in_other_space: Enter ran and closed the bar",
            st.get("action", {}).get("pressed") is True and st.get("open") is False, st)
    time.sleep(1)
    st = spaces(s)
    active = next((t for t in st["window"]["tabs"] if t["active"]), {})
    c.check("type_finds_tab_in_other_space: B is shown with its tab active, no tab added",
            st["window"]["active_space"] == b and active.get("url") == site + "/bravoone"
            and len(s.handles()) == count,
            (st["window"]["active_space"], active, count, len(s.handles())))

    # ?open=edit from a page tab (h0 is in A, hidden; the active tab is B's
    # bravoone).
    st = act(s, "?open=edit")
    c.check("?open=edit from a page tab: edit mode, the text is that tab's URL",
            st.get("open") is True and st.get("mode") == "edit"
            and st.get("text") == site + "/bravoone", st)

    # javascript_never_loaded, in edit mode (the current tab) and new mode.
    for mode in ("edit", "new"):
        act(s, f"?open={mode}")
        js = "javascript:document.title='pwned'"
        typed(s, js)
        st = settled(s, lambda x: x.get("text") == js)
        rows = st.get("rows", [])
        print(f"     javascript ({mode}): rows {[(r['kind'], r['url'][:40]) for r in rows]}")
        if rows and rows[min(st.get("selected", 0), len(rows) - 1)]["kind"] == "search":
            c.check(f"javascript_never_loaded ({mode}): the selected row is not a search row", False, rows)
            act(s, "?key=esc")
            continue
        selected = rows[st.get("selected", 0)] if 0 <= st.get("selected", 0) < len(rows) else None
        c.check(f"javascript_never_loaded ({mode}): the selected row is the javascript: address",
                selected is not None and selected["url"].startswith("javascript:"), (st.get("selected"), rows))
        before = {t["targetId"]: (t["url"], t["title"]) for t in targets(s)}
        st = act(s, "?key=enter")
        time.sleep(1.5)
        after = {t["targetId"]: (t["url"], t["title"]) for t in targets(s)}
        # The debug tab itself was reloaded by act(); compare the other tabs.
        before.pop(h0, None)
        after.pop(h0, None)
        c.check(f"javascript_never_loaded ({mode}): Enter runs nothing",
                st.get("action", {}).get("pressed") is False, st.get("action"))
        c.check(f"javascript_never_loaded ({mode}): no tab added, no title or URL changed",
                before == after and not any(v[1] == "pwned" for v in after.values()),
                (before, after))
        act(s, "?key=esc")

    # new_tab_lands_in_active_space
    act(s, "?open=new")
    typed(s, site + "/newpage")
    settled(s, lambda x: x.get("text") == site + "/newpage" and x.get("rows"))
    st = act(s, "?key=enter")
    time.sleep(1.5)
    st = spaces(s)
    sb = space(st, b)
    new = [t for t in st["window"]["tabs"] if t["url"] == site + "/newpage"]
    c.check("new_tab_lands_in_active_space: one more tab",
            len(s.handles()) == count + 1 and len(new) == 1, (count, len(s.handles()), new))
    c.check("new_tab_lands_in_active_space: it is in the shown Space B, active",
            st["window"]["active_space"] == b and site + "/newpage" in [t["url"] for t in sb["tabs"]]
            and new and new[0]["active"] and new[0]["group"] == sb["group"], (sb, new))
    c.check("new_tab_lands_in_active_space: it is in B's storage",
            st.get("space_storage") is True and new and new[0]["storage"] == sb["storage"]
            and sb["storage"] != "", (st.get("space_storage"), sb["storage"], new))
    count += 1

    # cmd_l_loads_in_same_tab
    st = act(s, "?open=edit")
    c.check("cmd_l_loads_in_same_tab: the text is the current URL",
            st.get("mode") == "edit" and st.get("text") == site + "/newpage", st.get("text"))
    typed(s, site + "/edited")
    settled(s, lambda x: x.get("text") == site + "/edited" and x.get("rows"))
    st = act(s, "?key=enter")
    time.sleep(1.5)
    st = spaces(s)
    active = next((t for t in st["window"]["tabs"] if t["active"]), {})
    c.check("cmd_l_loads_in_same_tab: same tab count, the current tab's URL changed",
            len(s.handles()) == count and active.get("url") == site + "/edited"
            and not any(t["url"] == site + "/newpage" for t in st["window"]["tabs"]),
            (count, len(s.handles()), active))

    # recently_closed_found
    zulu = open_tab(s, site + "/zuluclosed")
    close_tab(s, zulu)
    time.sleep(1)
    act(s, "?open=new")
    typed(s, "zuluclosed")
    st = settled(s, lambda x: x.get("text") == "zuluclosed"
                 and any(r["kind"] == "recently_closed" for r in x.get("rows", [])))
    rows = st.get("rows", [])
    index = next((i for i, r in enumerate(rows) if r["kind"] == "recently_closed"), None)
    c.check("recently_closed_found: a recently_closed row for the closed tab",
            index is not None and rows[index]["url"] == site + "/zuluclosed",
            [(r["kind"], r["url"]) for r in rows])
    if index is not None:
        for _ in range(index):
            act(s, "?key=down")
        st = act(s)
        c.check("recently_closed_found: the row is selected", st.get("selected") == index, st.get("selected"))
        st = act(s, "?key=enter")
        time.sleep(1.5)
        c.check("recently_closed_found: Enter brings the tab back",
                st.get("action", {}).get("pressed") is True and len(s.handles()) == count + 1
                and any(t["url"] == site + "/zuluclosed" for t in targets(s)),
                (st.get("action"), [t["url"] for t in targets(s)]))
        count = len(s.handles())

    # stale_tab_row (Review Focus 2)
    yankee = open_tab(s, site + "/yankeestale")
    count = len(s.handles())
    act(s, "?open=new")
    typed(s, "yankeestale")
    st = settled(s, lambda x: x.get("text") == "yankeestale" and x.get("rows")
                 and x["rows"][0]["kind"] == "open_tab")
    c.check("stale_tab_row: the first row is the open tab",
            st.get("rows") and st["rows"][0]["kind"] == "open_tab"
            and st["rows"][0]["url"] == site + "/yankeestale", st.get("rows"))
    time.sleep(1)
    close_tab(s, yankee)
    st = act(s)
    c.check("stale_tab_row: after the tab closed the bar is open and still lists it",
            st.get("open") is True and st.get("rows") and st["rows"][0]["kind"] == "open_tab"
            and st.get("selected") == 0, st)
    st = act(s, "?key=enter")
    time.sleep(1.5)
    c.check("stale_tab_row: Enter opens its address in a new tab",
            st.get("action", {}).get("pressed") is True and len(s.handles()) == count
            and sum(t["url"] == site + "/yankeestale" for t in targets(s)) == 1,
            (st.get("action"), count, [t["url"] for t in targets(s)]))
    count = len(s.handles())

    # cmd_l_tab_closed (Review Focus 1)
    xray = open_tab(s, site + "/xraytarget")
    count = len(s.handles())
    st = act(s, "?open=edit")
    c.check("cmd_l_tab_closed: edit mode on the new tab",
            st.get("mode") == "edit" and st.get("text") == site + "/xraytarget", st.get("text"))
    close_tab(s, xray)
    st = act(s)
    c.check("cmd_l_tab_closed: after its tab closed the bar is still open in edit mode",
            st.get("open") is True and st.get("mode") == "edit", st)
    typed(s, site + "/afterclose")
    settled(s, lambda x: x.get("text") == site + "/afterclose" and x.get("rows"))
    st = act(s, "?key=enter")
    time.sleep(1.5)
    c.check("cmd_l_tab_closed: Enter opens the address in a new tab",
            st.get("action", {}).get("pressed") is True and len(s.handles()) == count
            and sum(t["url"] == site + "/afterclose" for t in targets(s)) == 1,
            (st.get("action"), count, [t["url"] for t in targets(s)]))

    # actions
    n_spaces = len(spaces(s)["spaces"])
    act(s, "?open=new")
    typed(s, "new")
    st = settled(s, lambda x: x.get("text") == "new" and x.get("rows"))
    rows = st.get("rows", [])
    index = next((i for i, r in enumerate(rows)
                  if r["kind"] == "action" and r["action"] == "new-space"), None)
    c.check("actions: 'new' offers the new-space action", index is not None,
            [(r["kind"], r["action"], r["title"]) for r in rows])
    if index is not None:
        for _ in range(index):
            act(s, "?key=down")
        st = act(s, "?key=enter")
        time.sleep(1.5)
        st = spaces(s)
        newest = max(x["id"] for x in st["spaces"])
        c.check("actions: Enter creates a Space and shows it",
                len(st["spaces"]) == n_spaces + 1 and st["window"]["active_space"] == newest
                and newest not in (a, b), (st["spaces"], st["window"]["active_space"]))

    # window_closed_while_open (Review Focus 1)
    w2 = call("POST", f"{s.url}/window/new", {"type": "window"})["handle"]
    s.use(w2)
    st = act(s, "?open=new")
    c.check("window_closed_while_open: the bar opens in window 2",
            st is not None and st.get("open") is True, st)
    # Not close_tab(): chromedriver's current tab is w2, so after it closed
    # DevTools cannot be asked through it any more.
    cdp(s, "Target.closeTarget", {"targetId": w2})
    for _ in range(40):
        if w2 not in s.handles():
            break
        time.sleep(0.25)
    time.sleep(1)
    status = call("GET", f"{s.base}/status")
    c.check("window_closed_while_open: chromedriver and the browser are still up",
            status.get("ready") is not None and w2 not in s.handles() and len(s.handles()) >= 1,
            (status, s.handles()))
    s.use(h0)
    st = act(s)
    c.check("window_closed_while_open: window 1's debug page answers",
            st is not None and st.get("test_actions") is True, st)


def run_incognito(c, s, site):
    """No Spaces in a private window (Review Focus 3). The profile is run 3's,
    with history, recently closed tabs and three Spaces."""
    # The private window's pages. DevTools (and chromedriver's new tab) make
    # tabs in the profile's own context, so in a regular window; window.open()
    # from a page of the private window keeps them in it. The tab at
    # /privdebug becomes the debug tab.
    first = s.handles()[0]
    s.use(first)
    call("POST", f"{s.url}/url", {"url": site + "/privone"})
    call("POST", f"{s.url}/execute/sync",
         {"script": "window.open(arguments[0]); window.open(arguments[1]); return 1;",
          "args": [site + "/privtwo", site + "/privdebug"]})
    found = {}
    for _ in range(40):
        found = {t["url"]: t["targetId"] for t in targets(s)}
        if site + "/privdebug" in found and site + "/privtwo" in found:
            break
        time.sleep(0.25)
    c.need("incognito: three pages are open in the private window",
           site + "/privdebug" in found and site + "/privtwo" in found
           and len({t["browserContextId"] for t in targets(s)}) == 1, targets(s))
    h0 = found[site + "/privdebug"]
    s.use(h0)
    st = act(s)
    c.need("incognito: the debug page answers with test actions",
           st is not None and st.get("test_actions") is True, st)
    # A page opened through DevTools goes to the profile's own context, so to
    # a regular window: it must not be listed.
    open_tab(s, site + "/regularother", background=True)
    window_urls = {INTERNALS, site + "/privone", site + "/privtwo"}
    count = len(s.handles())
    st = act(s, "?open=new")
    c.check("no_spaces_window: ?open=new opens the bar", st.get("open") is True, st)
    st = settled(s, lambda x: len(x.get("rows", [])) >= 3)
    rows = st.get("rows", [])
    c.check("no_spaces_window: the empty bar holds only this window's tabs",
            rows and all(r["kind"] == "open_tab" for r in rows)
            and {r["url"] for r in rows} == window_urls and len(rows) == 3,
            [(r["kind"], r["url"]) for r in rows])
    c.check("no_spaces_window: no row of the empty bar is an action or has a Space",
            not any(r["kind"] == "action" or r["space"] != 0 for r in rows), rows)
    for text in ("bravo", "new space", "space"):
        typed(s, text)
        st = settled(s, lambda x, t=text: x.get("text") == t)
        rows = st.get("rows", [])
        c.check(f"no_spaces_window: typing '{text}' offers no Space action",
                not any(r["kind"] == "action" and (r["action"] == "new-space"
                                                   or r["action"].startswith("space:"))
                        for r in rows),
                [(r["kind"], r["action"]) for r in rows])
    typed(s, site + "/privnew")
    settled(s, lambda x: x.get("text") == site + "/privnew" and x.get("rows"))
    st = act(s, "?key=enter")
    time.sleep(1.5)
    c.check("no_spaces_window: a new address opens one new tab",
            st.get("action", {}).get("pressed") is True and len(s.handles()) == count + 1
            and any(t["url"] == site + "/privnew" for t in targets(s)),
            (st.get("action"), [t["url"] for t in targets(s)]))


def run_feature_off(c, s):
    h0 = s.handles()[0]
    s.use(h0)
    st = act(s)
    c.need("feature_off: the page answers", st is not None, st)
    c.check("feature_off: the page reports the feature off", st.get("enabled") is False, st)
    count = len(s.handles())
    st = spaces(s, f"?command={IDC_LT_COMMAND_BAR}")
    c.check("feature_off: IDC_LT_COMMAND_BAR ran", st.get("action", {}).get("command") is True,
            st.get("action"))
    time.sleep(1.5)
    c.check("feature_off: IDC_LT_COMMAND_BAR added a tab, as Cmd+T did before",
            len(s.handles()) == count + 1, (count, len(s.handles())))
    count = len(s.handles())
    s.use(h0)
    st = spaces(s, f"?command={IDC_LT_COMMAND_BAR_EDIT}")
    time.sleep(1)
    c.check("feature_off: IDC_LT_COMMAND_BAR_EDIT ran and added no tab",
            st.get("action", {}).get("command") is True and len(s.handles()) == count,
            (st.get("action"), count, len(s.handles())))
    st = act(s)
    c.check("feature_off: no bar is open", st is not None and "open" in st and st["open"] is False, st)


def main(argv):
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    app, driver = (pathlib.Path(p).resolve() for p in argv[1:3])
    with open(app / "Contents" / "Info.plist", "rb") as f:
        binary = app / "Contents" / "MacOS" / plistlib.load(f)["CFBundleExecutable"]
    if subprocess.run(["pgrep", "-f", f"{app}/Contents/"], stdout=subprocess.DEVNULL).returncode == 0:
        print(f"command bar: {app} is already running; quit it first", file=sys.stderr)
        return 2

    work = pathlib.Path(tempfile.mkdtemp(prefix="browserlt-command-bar-"))
    profiles = [work / f"profile{n}" for n in range(1, 5)]
    driver_proc = None
    server = None
    c = Checks()
    total = [0]
    check = c.check

    def counted(*args, **kwargs):
        total[0] += 1
        return check(*args, **kwargs)

    c.check = counted
    try:
        port = free_port()

        class Handler(http.server.BaseHTTPRequestHandler):
            # Titles are plain words ("page bravoone"): a title that starts
            # with "/" may be taken for a path when typed.
            def do_GET(self):
                name = self.path.strip("/") or "root"
                body = f"<!doctype html><title>page {name}</title><p>{name}</p>".encode()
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

        dport = free_port()
        driver_proc = subprocess.Popen([str(driver), f"--port={dport}"],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(2)
        base = f"http://127.0.0.1:{dport}"

        test = ("--lt-test-actions",)
        for number, (profile, extra, run) in enumerate((
                (profiles[0], (), lambda s: run_without_switch(c, s)),
                (profiles[1], test, lambda s: run_with_switch(c, s)),
                (profiles[2], test, lambda s: run_spaces(c, s, site)),
                (profiles[2], test + ("--incognito",), lambda s: run_incognito(c, s, site)),
                (profiles[3], test + ("--disable-features=LtCommandBar",),
                 lambda s: run_feature_off(c, s)),
        ), start=1):
            print(f"-- run {number}" + (f" ({' '.join(extra)})" if extra else ""))
            s = Session(base, binary, profile, extra)
            try:
                run(s)
            except Failed:
                pass
            finally:
                try:
                    s.quit()
                except RuntimeError:
                    pass
                if not wait_for_exit(profile):
                    raise RuntimeError("the browser did not quit")
        print(f"command bar: {f'PASS ({total[0]} checks)' if not c.failed else f'FAIL ({c.failed} of {total[0]} checks)'}")
        return 0 if not c.failed else 1
    except Exception as e:  # the test itself failed to run
        print(f"command bar: {type(e).__name__}: {e}", file=sys.stderr)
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
        # Only this run's browsers: their processes carry this run's profile paths.
        for profile in profiles:
            subprocess.run(["pkill", "-9", "-f", f"user-data-dir={profile}"], check=False)
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
