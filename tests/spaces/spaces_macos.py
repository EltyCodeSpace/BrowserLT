# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Checks Spaces in a running browser (plan 1b Task 3 Step 3).

Drives the browser with chromedriver and reads and steers Spaces through the
debug page chrome://lt-spaces-internals (JSON; ?create=<name>, ?switch=<id>,
?newtab=1, ?pin=<tab index>, ?unpin=<tab index>, ?restore=1, ?command=<id>,
?rename=<id>:<name>, ?colour=<id>:<RRGGBB>, ?press=<dot index|plus> and
?menu=<dot index>:<colour:<n>|delete> act on the window the page is in).
Pages come from a local server on 127.0.0.1; nothing else is contacted by the
test.

Run 1, fresh profile:
  1. Before anything: one Space "Personal", the window untouched.
  2. Create "Work" and switch to it: focus mode is on Work's group, Work has
     one tab (a new tab page), the tab that was there is in Personal.
  3. Open tabs in Work in four ways and load pages in them: the tab Work
     started with, a tab made by chromedriver (DevTools Target.createTarget),
     a tab made by chrome::NewTab() (what Cmd+T runs; the key itself is not
     pressed: that needs screen access), and window.open() from a page.
  4. Switch back to Personal, open one page there.
  5. Each Space lists only its own pages. Activating a tab of the other
     Space shows that Space.
  6. Open a URL from outside, as another app does when it opens a link
     (`open -g -a <app> <url>`: macOS hands the URL to the running browser;
     starting the executable a second time is not that path on macOS, the
     second process stops on the profile lock). The page lands in the Space
     that is shown, and that Space stays shown. Done once with Personal shown
     and once with Work.
  7. Close every tab of Work: the Space is still listed, without tabs, and
     the window shows Personal again. Switching to Work gives it a new tab.
  8. Pinned tabs belong to their Space: a tab pinned in Work is an ordinary,
     hidden tab of Work while Personal is shown and is pinned again, in the
     same order, when Work is shown; the same for a tab pinned in Personal.
     Switching away while the pinned tab is the active one works. A Space
     whose tabs are all pinned stays in focus mode, and keeps a new tab page
     next to its pinned tabs when it is shown again.

Run 2, fresh profile, --disable-features=TabGroupsFocusing: the page reports
enabled=false, switching does nothing and the browser stays up (entering
focus mode with the feature off would crash it on purpose).

Run 3, fresh profile, preference browserlt.spaces.keep_pinned_tabs_awake set
(off by default): the pinned tab of a Space that is not shown is marked
"never put to sleep" (the page's auto_discardable is false for it), no other
tab is, and the mark is gone when its Space is shown again. Run 1 checks that
without the preference no tab gets the mark. That the mark really keeps a tab
awake for 15 minutes is not checked here.

Run 4, fresh profile, the browser started by the test itself, as a person
starts it, and chromedriver attached to it afterwards (a browser that
chromedriver starts never restores its session). No switch and no setting
asks for the restore: "continue where you left off" is the default (patch
0011), and this run fails without it. Two Spaces with pages, one pinned tab
each, Work shown. Quit and start again on the same profile: the same Spaces
with name and colour, the same pages per Space, Work shown, Work's pinned tab
pinned, and Personal's pinned tab pinned again once Personal is shown. Then
the browser is killed (SIGKILL) and started once more, with the same checks
for the state it was killed in.

Run 4 also gives Personal another colour before the restart and expects it
back afterwards, with Personal's pages: the tab group takes the Space's
colour, and the restart finds a Space's tabs by its group's title and colour.

Run 5, fresh profile: the Space switcher at the bottom of the sidebar, as the
debug page describes it ("ui": the view's place in the window, its dots with
their accessible names, colours and which one is the shown Space, and the
sidebar tint). The dots and the "+" are "pressed" by running the function
their click runs, and the menu entries by running the menu's command; no
mouse or key event is sent, nothing is seen. Checked: one dot for Personal;
"+" makes a Space with a free name and the next colour, shows it and opens
the rename bubble; a name that is taken gets a number, an empty name is
refused; pressing a dot shows that Space and the tint follows; the menu's
colour entry recolours the Space and its tab group (the dots themselves are
not coloured: the shown one is bright, the others dim); a narrow (collapsed)
sidebar still holds every dot; a second window shows no switcher; "Delete"
moves the tabs to Personal and Personal itself cannot be deleted.

Run 6, fresh profile, --incognito: a private window has no Spaces. A page
loads and the browser stays up (the sidebar paints without a Space service).

Not covered: what anything looks like, real clicks and key presses, the
context menu and the rename bubble as a person uses them, sleeping tabs
(tests/spaces/sleeping_macos.py).

Usage: spaces_macos.py <app bundle> <chromedriver>

Exit 0 when every check passed, 1 when one failed, 2 when the test could not
run (the app is already running, the browser or chromedriver did not start).
"""

import http.server
import json
import pathlib
import plistlib
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

INTERNALS = "chrome://lt-spaces-internals/"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def call(method, url, body=None, timeout=90):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read())["value"]
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {url}: {e.code} {e.read()[:500]!r}") from None


class Failed(Exception):
    """A check did not hold."""


class Checks:
    def __init__(self):
        self.failed = 0

    def check(self, what, ok, detail=""):
        print(f"{'ok  ' if ok else 'FAIL'} {what}" + (f"  [{detail}]" if detail and not ok else ""))
        if not ok:
            self.failed += 1

    def need(self, what, ok, detail=""):
        """A check the rest of the run depends on."""
        self.check(what, ok, detail)
        if not ok:
            raise Failed(what)


class Session:
    """One browser started through chromedriver."""

    def __init__(self, base, binary, profile, extra_args=(), prefs=None, attach=None):
        self.base = base
        if attach:
            # A browser that is running already, by its DevTools port.
            caps = {"capabilities": {"alwaysMatch": {"goog:chromeOptions": {
                "debuggerAddress": f"127.0.0.1:{attach}"}}}}
            self.sid = call("POST", f"{base}/session", caps)["sessionId"]
            self.url = f"{base}/session/{self.sid}"
            return
        options = {
            "binary": str(binary),
            "args": [f"--user-data-dir={profile}", "--use-mock-keychain",
                     "--no-first-run", *extra_args]}
        if prefs:
            options["prefs"] = prefs       # written to the profile before start
        caps = {"capabilities": {"alwaysMatch": {"goog:chromeOptions": options}}}
        self.sid = call("POST", f"{base}/session", caps)["sessionId"]
        self.url = f"{base}/session/{self.sid}"

    def handles(self):
        return call("GET", f"{self.url}/window/handles")

    def use(self, handle):
        """Makes `handle` the tab chromedriver talks to. chromedriver also
        activates that tab in the browser (Target.activateTarget), and a
        window that shows Spaces follows its active tab: activating a tab of
        another Space shows that Space. So after a ?switch the test only
        talks to tabs of the Space that is shown now."""
        call("POST", f"{self.url}/window", {"handle": handle})

    def go(self, handle, url):
        self.use(handle)
        call("POST", f"{self.url}/url", {"url": url})

    def new_tab(self, from_handle):
        """A tab made by chromedriver. Returns its handle."""
        self.use(from_handle)
        return call("POST", f"{self.url}/window/new", {"type": "tab"})["handle"]

    def close(self, handle):
        self.use(handle)
        call("DELETE", f"{self.url}/window")

    def script(self, handle, source):
        self.use(handle)
        return call("POST", f"{self.url}/execute/sync", {"script": source, "args": []})

    def state(self, handle, query=""):
        """Loads the debug page in `handle` (running the action in `query`,
        if any) and returns its JSON."""
        self.go(handle, INTERNALS + query)
        # Not through script(): that would switch to (and so activate) the tab
        # again, after the action. See the note on use().
        text = call("POST", f"{self.url}/execute/sync",
                    {"script": "return document.body.innerText;", "args": []})
        if query:
            # Do not leave the action in the tab's address: the action runs
            # again whenever the tab is loaded again, and session restore
            # loads tabs. (Same tab, so nothing is activated.)
            call("POST", f"{self.url}/url", {"url": INTERNALS})
        return json.loads(text)

    def fire(self, handle, query):
        """Runs the action in `query` from `handle` when the action may close
        that tab (deleting its Space with Space storage on reopens its pages
        in Personal and closes the old tabs). Afterwards chromedriver talks to
        a tab that is still there. The reopened copy of the tab carries the
        action too; the callers make sure it is refused there."""
        try:
            self.go(handle, INTERNALS + query)
        except RuntimeError as e:
            if "no such window" not in str(e):
                raise
        time.sleep(1)
        if handle not in self.handles():
            self.use(self.handles()[0])

    def peek(self):
        """The debug page's JSON, loaded in the tab chromedriver last talked
        to, without activating that tab or its window."""
        call("POST", f"{self.url}/url", {"url": INTERNALS})
        return json.loads(call("POST", f"{self.url}/execute/sync",
                               {"script": "return document.body.innerText;", "args": []}))

    def new_handle(self, known, seconds=20):
        """The one window handle that is not in `known`."""
        for _ in range(seconds * 4):
            fresh = [h for h in self.handles() if h not in known]
            if len(fresh) == 1:
                return fresh[0]
            time.sleep(0.25)
        raise RuntimeError(f"expected one new tab, found {len(fresh)}")

    def quit(self):
        call("DELETE", self.url)

    def fresh_tab(self):
        """A new tab made without choosing one of the tabs that are there
        (using one would activate it, and with it its Space)."""
        return call("POST", f"{self.url}/window/new", {"type": "tab"})["handle"]


def space(state, name):
    for s in state["spaces"]:
        if s["name"] == name:
            return s
    return None


def pages(space_or_tabs, site):
    """The local pages among the tabs of a Space, as sorted paths."""
    tabs = space_or_tabs["tabs"] if isinstance(space_or_tabs, dict) else space_or_tabs
    return sorted(t["url"][len(site):] for t in tabs if t["url"].startswith(site))


def wait_for_exit(profile, seconds=30):
    for _ in range(seconds * 2):
        if subprocess.run(["pgrep", "-f", f"user-data-dir={profile}"],
                          stdout=subprocess.DEVNULL).returncode != 0:
            return True
        time.sleep(0.5)
    return False


def browser_pid(profile):
    out = subprocess.run(["ps", "-axww", "-o", "pid=,command="], capture_output=True, text=True).stdout
    for line in out.splitlines():
        pid, _, command = line.strip().partition(" ")
        if f"--user-data-dir={profile}" in command and "--type=" not in command:
            return int(pid)
    return None


def open_from_outside(app, profile, url):
    """Opens a URL the way another app does: through macOS (LaunchServices),
    which hands it to the running browser as an "open URL" event. On macOS
    starting the executable a second time is not that path: the second process
    stops on the profile lock.

    macOS finds the running browser by the path of its app bundle. The test
    first makes sure that this run's browser is the one registered under
    `app`, so the URL cannot go to another copy of the browser. Should macOS
    start a new browser after all, the arguments after --args put it on this
    run's profile, where it is cleaned up with the rest."""
    pid = browser_pid(profile)
    listing = subprocess.run(["lsappinfo", "list"], capture_output=True, text=True).stdout
    # One entry per app, each starting with a line like: 12) "Name" ASN:...
    registered = any(f'bundle path="{app}"' in entry and f"pid = {pid} " in entry
                     for entry in re.split(r"(?m)^\s*\d+\) ", listing) if pid)
    if not registered:
        raise RuntimeError(f"this run's browser (pid {pid}) is not the app macOS knows at {app}")
    subprocess.run(["open", "-g", "-a", str(app), url, "--args",
                    f"--user-data-dir={profile}", "--use-mock-keychain"],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)


def run_spaces(c, s, app, profile, site):
    h0 = s.handles()[0]

    # 1. Before anything.
    st = s.state(h0)
    c.need("debug page answers and Spaces are enabled", st.get("enabled") is True, st)
    c.check("a fresh profile has exactly one Space, Personal",
            [x["name"] for x in st["spaces"]] == ["Personal"], st["spaces"])
    c.check("the window is untouched before the first switch",
            st["window"]["shows_spaces"] is False and st["window"]["focused_group"] == ""
            and all(t["group"] == "" for t in st["window"]["tabs"]), st["window"])
    personal = st["spaces"][0]["id"]
    c.check("the active Space of an untouched window is Personal",
            st["window"]["active_space"] == personal)

    # 2. Create Work and switch to it.
    st = s.state(h0, "?create=Work&colour=1E8E3E")
    work = st.get("action", {}).get("created")
    c.need("Work is created", isinstance(work, int) and space(st, "Work") is not None
           and space(st, "Work")["colour"] == "#1E8E3E", st)
    c.check("creating a Space changes nothing in the window",
            st["window"]["shows_spaces"] is False and len(st["window"]["tabs"]) == 1)
    known = set(s.handles())
    st = s.state(h0, f"?switch={work}")
    w, p = space(st, "Work"), space(st, "Personal")
    c.need("switching to Work reports success", st["action"]["switched"] is True, st)
    c.check("the window shows Work", st["window"]["active_space"] == work)
    c.check("focus mode is on Work's group",
            w["group"] != "" and st["window"]["focused_group"] == w["group"], st["window"])
    c.check("Work starts with one tab, the active one",
            len(w["tabs"]) == 1 and w["tabs"][0]["active"] is True, w)
    c.check("the tab that was there is in Personal",
            len(p["tabs"]) == 1 and p["tabs"][0]["url"].startswith(INTERNALS)
            and p["group"] not in ("", w["group"]), p)
    c.check("every tab of the window is in one of the two groups",
            all(t["group"] in (w["group"], p["group"]) for t in st["window"]["tabs"]))

    # 3. Tabs in Work, made in four ways.
    hw1 = s.new_handle(known)
    s.go(hw1, site + "/w1")
    known = set(s.handles())
    hc = s.new_tab(hw1)                       # chromedriver's own new tab
    s.go(hc, site + "/w-driver")
    known.add(hc)
    st = s.state(hc, "?newtab=1")             # chrome::NewTab(), what Cmd+T runs
    c.check("the new-tab command ran", st.get("action", {}).get("newtab") is True, st)
    hw2 = s.new_handle(known)
    s.go(hw2, site + "/w2")
    known = set(s.handles())
    s.script(hw1, f"window.open('{site}/w-popup'); return 1;")
    hpop = s.new_handle(known)
    s.script(hpop, "return document.readyState;")
    st = s.state(hc)
    w, p = space(st, "Work"), space(st, "Personal")
    c.check("Work has the tab it started with, the new-tab-command tab and the window.open tab",
            pages(w, site) == ["/w-popup", "/w1", "/w2"], pages(w, site))
    c.check("the tab chromedriver made is in Work too",
            sum(t["url"].startswith(INTERNALS) for t in w["tabs"]) == 1 and len(w["tabs"]) == 4, w)
    c.check("Personal got none of them", len(p["tabs"]) == 1, p)
    c.check("the window still shows Work, in focus mode",
            st["window"]["active_space"] == work and st["window"]["focused_group"] == w["group"],
            st["window"])

    # 4. Back to Personal, one page there.
    st = s.state(hc, f"?switch={personal}")
    c.check("switching back to Personal reports success", st["action"]["switched"] is True, st)
    c.check("focus mode is on Personal's group",
            st["window"]["active_space"] == personal
            and st["window"]["focused_group"] == space(st, "Personal")["group"], st["window"])
    hp1 = s.new_tab(h0)
    s.go(hp1, site + "/p1")

    # 5. Each Space lists only its own pages.
    st = s.state(h0)
    w, p = space(st, "Work"), space(st, "Personal")
    c.check("Personal lists only its own page", pages(p, site) == ["/p1"], pages(p, site))
    c.check("Work lists only its own pages",
            pages(w, site) == ["/w-popup", "/w1", "/w2"], pages(w, site))
    c.check("no tab is outside the two Spaces",
            len(st["window"]["tabs"]) == len(w["tabs"]) + len(p["tabs"])
            and all(t["group"] in (w["group"], p["group"]) for t in st["window"]["tabs"]))

    # Activating a tab of the other Space shows that Space (no ?switch here:
    # chromedriver activates the tab it is told to use).
    st = s.state(hc)
    c.check("activating a tab of Work shows Work",
            st["window"]["active_space"] == work
            and st["window"]["focused_group"] == space(st, "Work")["group"], st["window"])
    st = s.state(h0)
    c.check("activating a tab of Personal shows Personal",
            st["window"]["active_space"] == personal
            and st["window"]["focused_group"] == space(st, "Personal")["group"], st["window"])

    # 6. A link opened from outside lands in the Space that is shown.
    def outside(path, shown_handle, shown_name, other_name, shown_id):
        open_from_outside(app, profile, site + path)
        st = None
        for _ in range(40):
            st = s.state(shown_handle)
            if any(t["url"] == site + path for t in st["window"]["tabs"]):
                break
            time.sleep(0.5)
        shown, other = space(st, shown_name), space(st, other_name)
        c.check(f"a link from outside opens while {shown_name} is shown",
                any(t["url"] == site + path for t in st["window"]["tabs"]),
                [t["url"] for t in st["window"]["tabs"]])
        c.check(f"it lands in {shown_name}, not in {other_name}",
                path in pages(shown, site) and path not in pages(other, site),
                (pages(shown, site), pages(other, site)))
        c.check(f"{shown_name} stays shown, in focus mode",
                st["window"]["active_space"] == shown_id
                and st["window"]["focused_group"] == shown["group"], st["window"])

    outside("/ext-personal", h0, "Personal", "Work", personal)
    st = s.state(h0, f"?switch={work}")
    c.check("switching to Work a second time reports success",
            st["action"]["switched"] is True and len(space(st, "Work")["tabs"]) == 4, st)
    outside("/ext-work", hc, "Work", "Personal", work)

    # 7. Close every tab of Work.
    st = s.state(hc)
    count_before = len(st["window"]["tabs"])
    work_count = len(space(st, "Work")["tabs"])
    personal_handles = set()
    for h in s.handles():
        if h in (h0, hp1):
            personal_handles.add(h)
            continue
        url = s.script(h, "return location.href;")
        if url == site + "/ext-personal":
            personal_handles.add(h)
    for h in [h for h in s.handles() if h not in personal_handles]:
        s.close(h)
    time.sleep(1)
    st = s.state(h0)
    w, p = space(st, "Work"), space(st, "Personal")
    c.check("closing Work's tabs closed exactly those",
            len(st["window"]["tabs"]) == count_before - work_count,
            (count_before, work_count, len(st["window"]["tabs"])))
    c.check("Work is still a Space, without tabs", w is not None and w["tabs"] == [], w)
    c.check("the window shows Personal again, in focus mode",
            st["window"]["active_space"] == personal
            and st["window"]["focused_group"] == p["group"], st["window"])
    st = s.state(h0, f"?switch={work}")
    w = space(st, "Work")
    c.check("switching to the empty Work gives it a new tab",
            st["action"]["switched"] is True and len(w["tabs"]) == 1
            and st["window"]["focused_group"] == w["group"], st)
    c.check("Personal kept its tabs", pages(space(st, "Personal"), site) == ["/ext-personal", "/p1"],
            pages(space(st, "Personal"), site))

    # 8. Pinned tabs belong to their Space.
    def index_of(st, url):
        return next(i for i, t in enumerate(st["window"]["tabs"]) if t["url"].startswith(url))

    def pinned(st):
        return [t["url"] for t in st["window"]["tabs"] if t["pinned"]]

    def tab(st, url):
        return st["window"]["tabs"][index_of(st, url)]

    hw = s.new_handle(personal_handles)       # the tab Work was just given
    s.go(hw, site + "/w-pin")
    hd = s.new_tab(hw)                        # Work's debug page tab
    st = s.state(hd)
    st = s.state(hd, f"?pin={index_of(st, site + '/w-pin')}")
    c.need("the pin action ran", st.get("action", {}).get("pinned") is True, st)
    st = s.state(hd)
    wgroup = space(st, "Work")["group"]
    c.check("a tab pinned in Work is pinned, and Work stays in focus mode",
            pinned(st) == [site + "/w-pin"] and st["window"]["focused_group"] == wgroup != "",
            st["window"])
    st = s.state(hd, f"?switch={personal}")
    st = s.state(h0)
    pgroup = space(st, "Personal")["group"]
    c.check("with Personal shown no tab is pinned", pinned(st) == [], pinned(st))
    c.check("Work's pinned tab is an ordinary tab of Work meanwhile",
            tab(st, site + "/w-pin")["group"] == wgroup, tab(st, site + "/w-pin"))
    c.check("by default it may be put to sleep like any tab",
            st.get("keep_pinned_tabs_awake") is False
            and all(t.get("auto_discardable") is True for t in st["window"]["tabs"]),
            st["window"])
    st = s.state(h0, f"?pin={index_of(st, site + '/p1')}")
    st = s.state(h0)
    c.check("a tab pinned in Personal is pinned", pinned(st) == [site + "/p1"], pinned(st))
    st = s.state(h0, f"?switch={work}")
    st = s.state(hd)
    c.check("Work shows its own pinned tab again, and only that one",
            pinned(st) == [site + "/w-pin"] and st["window"]["active_space"] == work
            and st["window"]["focused_group"] == space(st, "Work")["group"], st["window"])
    c.check("Personal's pinned tab is an ordinary tab of Personal meanwhile",
            tab(st, site + "/p1")["group"] == pgroup, tab(st, site + "/p1"))
    # Pin Work's only other tab: every tab of Work is pinned now.
    st = s.state(hd, f"?pin={next(i for i, t in enumerate(st['window']['tabs']) if t['active'])}")
    st = s.state(hd)
    w = space(st, "Work")
    c.check("both tabs of Work are pinned, in the order they were pinned",
            len(pinned(st)) == 2 and pinned(st)[0] == site + "/w-pin"
            and pinned(st)[1].startswith(INTERNALS), pinned(st))
    c.check("a Space whose tabs are all pinned stays shown, in focus mode",
            st["window"]["active_space"] == work and w["group"] != ""
            and st["window"]["focused_group"] == w["group"]
            and all(t["pinned"] or t["group"] == w["group"] or t["group"] == pgroup
                    for t in st["window"]["tabs"]), st["window"])
    # Switching away while the active tab is a pinned one (hd).
    st = s.state(hd, f"?switch={personal}")
    st = s.state(h0)
    c.check("Personal shows its pinned tab again, and only that one",
            pinned(st) == [site + "/p1"] and st["window"]["active_space"] == personal
            and st["window"]["focused_group"] == space(st, "Personal")["group"], st["window"])
    st = s.state(h0, f"?switch={work}")
    st = s.state(hd)
    w = space(st, "Work")
    c.check("Work's two pinned tabs are pinned again, in the same order",
            len(pinned(st)) == 2 and pinned(st)[0] == site + "/w-pin"
            and pinned(st)[1].startswith(INTERNALS), pinned(st))
    c.check("Work is shown in focus mode with a tab next to its pinned ones",
            st["window"]["active_space"] == work and len(w["tabs"]) >= 1
            and st["window"]["focused_group"] == w["group"], st["window"])
    st = s.state(hd, f"?unpin={index_of(st, site + '/w-pin')}")
    st = s.state(hd)
    c.check("an unpinned tab becomes an ordinary tab of the Space that is shown",
            len(pinned(st)) == 1 and tab(st, site + "/w-pin")["group"] == space(st, "Work")["group"]
            and st["window"]["focused_group"] == space(st, "Work")["group"], st["window"])

    # 9. The commands behind the Arc shortcuts (the keys themselves cannot be
    # pressed from here): Ctrl+1 and Ctrl+2 show the first and second Space,
    # Cmd+Opt+Right the next one.
    st = s.state(hd, "?command=34110")        # IDC_LT_SWITCH_SPACE_1
    c.check("the Ctrl+1 command ran", st.get("action", {}).get("command") is True, st.get("action"))
    st = s.state(h0)
    c.check("Ctrl+1 shows the first Space, Personal",
            st["window"]["active_space"] == personal
            and st["window"]["focused_group"] == space(st, "Personal")["group"], st["window"])
    s.state(h0, "?command=34111")             # IDC_LT_SWITCH_SPACE_2
    st = s.state(hd)
    c.check("Ctrl+2 shows the second Space, Work",
            st["window"]["active_space"] == work
            and st["window"]["focused_group"] == space(st, "Work")["group"], st["window"])
    # IDC_NEW_WINDOW. (34119 was used here until the command bar's
    # IDC_LT_COMMAND_BAR took that id and joined the list, plan 1c.)
    st = s.state(hd, "?command=34000")
    c.check("a command that is not one of these is refused",
            st.get("action", {}).get("command") is False, st.get("action"))
    s.state(hd, "?command=34102")             # IDC_FOCUS_NEXT_TAB_GROUP
    time.sleep(1)
    st = s.state(s.fresh_tab())
    c.check("Cmd+Opt+Right goes to the other Space, in focus mode",
            st["window"]["active_space"] == personal
            and st["window"]["focused_group"] == space(st, "Personal")["group"], st["window"])


# The colours of the switcher's menu, in its order (space_service.cc).
PALETTE = ["#2A6FDB", "#A142F4", "#D01884", "#D93025", "#FA903E", "#F9AB00",
           "#188038", "#007B83", "#5F6368"]
GROUP_RED, GROUP_PINK = 2, 5                  # tab_groups::TabGroupColorId
TOGGLE_COLLAPSE = 34061                       # IDC_TOGGLE_VERTICAL_TABS_COLLAPSE


def inside(inner, outer):
    return (inner[2] > 0 and inner[3] > 0 and inner[0] >= outer[0] and inner[1] >= outer[1]
            and inner[0] + inner[2] <= outer[0] + outer[2]
            and inner[1] + inner[3] <= outer[1] + outer[3])


def run_switcher(c, s, site):
    h0 = s.handles()[0]
    st = s.state(h0)
    ui = st.get("window", {}).get("ui")
    c.need("the debug page describes the switcher", isinstance(ui, dict) and "switcher" in ui, st.get("window"))
    sw = ui["switcher"]
    personal = st["spaces"][0]["id"]
    c.check("the switcher is shown, inside the sidebar, at its bottom",
            sw["visible"] is True and inside(sw["bounds"], ui["sidebar"])
            and sw["bounds"][1] > ui["sidebar"][1] + ui["sidebar"][3] / 2, ui)
    c.check("it is named for screen readers", sw["name"] == "Spaces", sw["name"])
    c.check("one dot, for Personal, in its colour, marked as the shown Space",
            [(d["id"], d["name"], d["colour"], d["active"]) for d in sw["dots"]]
            == [(personal, "Personal", PALETTE[0], True)], sw["dots"])
    c.check("the dot and the + have a place inside the switcher",
            all(inside(d["bounds"], sw["bounds"]) for d in sw["dots"])
            and inside(sw["plus"]["bounds"], sw["bounds"]), sw)
    c.check("the + is named", sw["plus"]["name"] == "New Space", sw["plus"])
    c.check("the sidebar tint is Personal's colour", ui["tint"] == PALETTE[0], ui["tint"])
    c.check("nothing happened to the window yet", st["window"]["shows_spaces"] is False, st["window"])

    # "+": a new Space, shown at once, with the rename bubble.
    known = set(s.handles())
    st = s.state(h0, "?press=plus")
    c.check("the + ran", st.get("action", {}).get("pressed") is True, st.get("action"))
    time.sleep(2)
    # Read from the tab the test is in (h0, in the background now) so that
    # nothing is activated: activating a window closes its bubbles.
    opened = s.peek()["window"]["ui"]
    hw = s.new_handle(known)
    st = s.state(hw)
    ui, sw = st["window"]["ui"], st["window"]["ui"]["switcher"]
    c.need("+ made a second Space", len(st["spaces"]) == 2, st["spaces"])
    work = st["spaces"][1]["id"]
    c.check("the new Space has a free name and the next colour, and is shown",
            st["spaces"][1]["name"] == "New Space" and st["spaces"][1]["colour"] == PALETTE[1]
            and st["window"]["active_space"] == work and st["window"]["shows_spaces"] is True
            and st["window"]["focused_group"] == st["spaces"][1]["group"] != "", st)
    c.check("two dots, the new one marked", [(d["id"], d["active"]) for d in sw["dots"]]
            == [(personal, False), (work, True)], sw["dots"])
    c.check("the shown dot is drawn bright, the other dim, at the same size",
            sw["dots"][1]["opacity"] == 100 > sw["dots"][0]["opacity"] > 0
            and sw["dots"][0]["bounds"][2:] == sw["dots"][1]["bounds"][2:], sw["dots"])
    c.check("the tint follows the new Space", ui["tint"] == PALETTE[1], ui["tint"])
    # Whether it is still open is not asked: a bubble closes when its window
    # is not the active one, and the test's window need not be.
    c.check("the rename bubble was opened for it", ui["rename_bubble_last"] == work, ui)
    # Not a check: a bubble closes when its window is not the active one,
    # and whether the test's window is depends on what else the Mac is doing.
    print("note two seconds later, with nothing activated by the test, the bubble was "
          + ("still open" if opened["rename_bubble"] == work else "closed"))

    # Names: they are how a Space finds its tabs after a restart.
    s.state(hw, f"?rename={work}:Work")
    st = s.state(hw)
    c.check("renamed: the dot and the tab group carry the new name",
            st["window"]["ui"]["switcher"]["dots"][1]["name"] == "Work"
            and space(st, "Work")["group_title"] == "Work", st)
    s.state(hw, f"?rename={work}:Personal")
    st = s.state(hw)
    c.check("a name that is taken gets a number", st["spaces"][1]["name"] == "Personal 2", st["spaces"])
    st = s.state(hw, f"?rename={work}:%20%20")
    c.check("an empty name is refused", st["action"]["renamed"] is False
            and st["spaces"][1]["name"] == "Personal 2", st)
    s.state(hw, f"?rename={work}:Work")

    # A dot shows its Space.
    st = s.state(hw, "?press=0")
    st = s.state(h0)
    ui = st["window"]["ui"]
    c.check("pressing Personal's dot shows Personal, and the tint follows",
            st["window"]["active_space"] == personal
            and st["window"]["focused_group"] == space(st, "Personal")["group"]
            and [d["active"] for d in ui["switcher"]["dots"]] == [True, False]
            and ui["tint"] == PALETTE[0], st["window"])

    # The menu's colour entry: the Space and its tab group.
    s.state(h0, "?menu=1:colour:2")
    st = s.state(h0)
    c.check("the menu recolours a Space, its dot and its tab group",
            space(st, "Work")["colour"] == PALETTE[2]
            and st["window"]["ui"]["switcher"]["dots"][1]["colour"] == PALETTE[2]
            and space(st, "Work")["group_colour"] == GROUP_PINK, space(st, "Work"))
    st = s.state(h0, "?menu=1:colour:99")
    c.check("a colour that does not exist is refused", st["action"]["menu"] is False, st["action"])

    # A third Space, then a narrow sidebar.
    known = set(s.handles())
    s.state(h0, "?press=plus")
    h3 = s.new_handle(known)
    st = s.state(h3)
    c.check("a third Space: a free name again, the next colour that is not in use",
            len(st["spaces"]) == 3 and st["spaces"][2]["name"] == "New Space"
            and st["spaces"][2]["colour"] == PALETTE[1], st["spaces"])
    wide = st["window"]["ui"]["sidebar"][2]
    st = s.state(h3, f"?command={TOGGLE_COLLAPSE}")
    c.check("the collapse command ran", st["action"]["command"] is True, st["action"])
    time.sleep(2)
    st = s.state(h3)
    ui, sw = st["window"]["ui"], st["window"]["ui"]["switcher"]
    c.check("collapsed: the sidebar is narrow and still holds every dot and the +",
            ui["sidebar"][2] < wide and sw["visible"] is True and len(sw["dots"]) == 3
            and inside(sw["bounds"], ui["sidebar"])
            and all(inside(d["bounds"], sw["bounds"]) for d in sw["dots"])
            and inside(sw["plus"]["bounds"], sw["bounds"]), ui)
    s.state(h3, f"?command={TOGGLE_COLLAPSE}")
    time.sleep(2)

    # Another window of the profile: Spaces live in one window.
    h2w = call("POST", f"{s.url}/window/new", {"type": "window"})["handle"]
    st = s.state(h2w)
    c.check("a second window shows no switcher and the default tint",
            st["window"]["shows_spaces"] is False
            and st["window"]["ui"]["switcher"]["visible"] is False
            and st["window"]["ui"]["tint"] == PALETTE[0], st["window"])
    s.close(h2w)

    # Delete.
    st = s.state(h3)
    third = st["spaces"][2]["id"]
    s.go(h3, site + "/t1")
    hd = s.new_tab(h3)
    s.fire(hd, "?menu=2:delete")
    st = s.state(s.fresh_tab())
    c.check("Delete removes the Space and its dot; its page is Personal's now",
            [x["id"] for x in st["spaces"]] == [personal, work]
            and len(st["window"]["ui"]["switcher"]["dots"]) == 2
            and "/t1" in pages(space(st, "Personal"), site)
            and st["window"]["active_space"] == personal and third not in
            [d["id"] for d in st["window"]["ui"]["switcher"]["dots"]], st)
    st = s.state(s.handles()[0], "?menu=0:delete")
    c.check("Personal cannot be deleted", st["action"]["menu"] is False
            and len(st["spaces"]) == 2, st)

    def where(st, url):
        return next(i for i, t in enumerate(st["window"]["tabs"]) if t["url"] == url)

    def settled(st, pins):
        """Only Personal is left and shown, in focus mode; exactly `pins` are
        pinned and every other tab is in Personal's group."""
        p = space(st, "Personal")
        return ([x["id"] for x in st["spaces"]] == [personal]
                and st["window"]["active_space"] == personal
                and st["window"]["focused_group"] == p["group"] != ""
                and sorted(t["url"] for t in st["window"]["tabs"] if t["pinned"]) == sorted(pins)
                and all(t["group"] == p["group"] for t in st["window"]["tabs"] if not t["pinned"]))

    # Delete a Space that is not shown and has a pinned tab that was put away.
    s.state(s.fresh_tab(), "?press=1")
    hx = s.fresh_tab()
    s.go(hx, site + "/w-pin")
    hy = s.new_tab(hx)
    s.go(hy, site + "/w2")
    hz = s.new_tab(hx)
    st = s.state(hz)
    c.need("Work is shown with two pages", st["window"]["active_space"] == work
           and pages(space(st, "Work"), site) == ["/w-pin", "/w2"], st)
    s.state(hz, f"?pin={where(st, site + '/w-pin')}")
    s.state(hz, "?press=0")
    hp = s.fresh_tab()
    st = s.state(hp)
    c.need("Personal is shown and Work's pinned tab is put away",
           st["window"]["active_space"] == personal
           and not any(t["pinned"] for t in st["window"]["tabs"]), st["window"])
    s.state(hp, "?menu=1:delete")
    time.sleep(1)
    st = s.state(hp)
    c.check("deleting a hidden Space: its pages are Personal's, its pinned tab is pinned there",
            settled(st, [site + "/w-pin"])
            and {"/t1", "/w2"} <= set(pages(space(st, "Personal"), site))
            and "/w-pin" in pages(st["window"]["tabs"], site), st)

    # Delete the Space that is shown, with a pinned tab on screen.
    known = set(s.handles())
    s.state(hp, "?press=plus")
    hx = s.new_handle(known)
    s.go(hx, site + "/x-pin")
    hy = s.new_tab(hx)
    s.go(hy, site + "/x1")
    hz = s.new_tab(hx)
    st = s.state(hz)
    s.state(hz, f"?pin={where(st, site + '/x-pin')}")
    st = s.state(hz)
    c.need("the new Space is shown with its own pinned tab only",
           len(st["spaces"]) == 2 and st["window"]["active_space"] == st["spaces"][1]["id"]
           and [t["url"] for t in st["window"]["tabs"] if t["pinned"]] == [site + "/x-pin"], st)
    s.fire(hz, "?menu=1:delete")
    st = s.state(s.fresh_tab())
    c.check("deleting the shown Space: its pages are Personal's, both pinned tabs are pinned",
            settled(st, [site + "/w-pin", site + "/x-pin"])
            and {"/t1", "/w2", "/x1"} <= set(pages(space(st, "Personal"), site)), st)


def run_incognito(c, s, site):
    h0 = s.handles()[0]
    s.go(h0, site + "/private")
    time.sleep(3)
    c.check("a private window loads a page and the browser stays up",
            s.script(h0, "return document.title;") == "/private" and len(s.handles()) == 1)


def run_keep_awake(c, s, site):
    h0 = s.handles()[0]
    st = s.state(h0)
    c.need("the preference is on", st.get("keep_pinned_tabs_awake") is True, st)
    personal = st["spaces"][0]["id"]
    st = s.state(h0, "?create=Work")
    work = st["action"]["created"]
    known = set(s.handles())
    s.state(h0, f"?switch={work}")
    hw = s.new_handle(known)
    s.go(hw, site + "/w-pin")
    hd = s.new_tab(hw)
    s.go(hd, site + "/w-plain")
    hd2 = s.new_tab(hw)
    st = s.state(hd2)
    url = site + "/w-pin"
    st = s.state(hd2, f"?pin={next(i for i, t in enumerate(st['window']['tabs']) if t['url'] == url)}")
    st = s.state(hd2)
    c.check("while its Space is shown a pinned tab carries no mark",
            all(t.get("auto_discardable") is True for t in st["window"]["tabs"]), st["window"])
    s.state(hd2, f"?switch={personal}")
    st = s.state(h0)
    marked = [t["url"] for t in st["window"]["tabs"] if t.get("auto_discardable") is False]
    c.check("the pinned tab of the hidden Space is marked never-sleep, and only that tab",
            marked == [url] and not any(t["pinned"] for t in st["window"]["tabs"]), st["window"])
    s.state(h0, f"?switch={work}")
    st = s.state(hd2)
    c.check("shown again it is pinned and the mark is gone",
            [t["url"] for t in st["window"]["tabs"] if t["pinned"]] == [url]
            and all(t.get("auto_discardable") is True for t in st["window"]["tabs"]), st["window"])


def start_and_attach(base, binary, profile):
    """Starts the browser the way a person does and attaches chromedriver to
    it. Returns the Session."""
    port = free_port()
    subprocess.Popen([str(binary), f"--user-data-dir={profile}", "--use-mock-keychain",
                      "--no-first-run",
                      f"--remote-debugging-port={port}"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=2).read()
            break
        except OSError:
            time.sleep(0.5)
    else:
        raise RuntimeError("the browser did not open its DevTools port")
    time.sleep(3)                             # let session restore finish
    return Session(base, binary, profile, attach=port)


def stop_browser(profile, sig="-TERM"):
    """Stops this run's browser, found by its profile path. TERM is a normal
    quit, KILL a crash."""
    subprocess.run(["pkill", sig, "-f", f"user-data-dir={profile}"], check=False)
    if not wait_for_exit(profile):
        raise RuntimeError("the browser did not stop")


def restart_first(c, s, site):
    """Run 4, before the first restart. Leaves Work shown."""
    h0 = s.handles()[0]
    st = s.state(h0, "?create=Work&colour=1E8E3E")
    work, personal = st["action"]["created"], st["spaces"][0]["id"]
    s.state(h0, f"?colour={personal}:D93025")
    hp = s.new_tab(h0)
    s.go(hp, site + "/p1")
    hpp = s.new_tab(h0)
    s.go(hpp, site + "/p-pin")
    st = s.state(h0, f"?switch={personal}")
    st = s.state(h0, f"?pin={next(i for i, t in enumerate(st['window']['tabs']) if t['url'] == site + '/p-pin')}")
    known = set(s.handles())
    s.state(h0, f"?switch={work}")
    hw = s.new_handle(known)
    s.go(hw, site + "/w1")
    hwp = s.new_tab(hw)
    s.go(hwp, site + "/w-pin")
    hd = s.new_tab(hw)
    st = s.state(hd)
    st = s.state(hd, f"?pin={next(i for i, t in enumerate(st['window']['tabs']) if t['url'] == site + '/w-pin')}")
    st = s.state(hd)
    c.check("before the restart: Personal's tab group took Personal's new colour",
            space(st, "Personal")["group_colour"] == GROUP_RED, space(st, "Personal"))
    c.need("before the restart: Work shown with its pinned tab, Personal's pinned tab put away",
           st["window"]["active_space"] == work
           and [t["url"] for t in st["window"]["tabs"] if t["pinned"]] == [site + "/w-pin"]
           and pages(space(st, "Personal"), site) == ["/p-pin", "/p1"]
           and pages(space(st, "Work"), site) == ["/w1"], st)
    return personal, work


def check_restored(c, s, site, personal, work, shown, when):
    """After a restart: `shown` is the Space that must be on screen."""
    hn = s.fresh_tab()
    st = s.state(hn)
    w, p = space(st, "Work"), space(st, "Personal")
    c.need(f"{when}: both Spaces are there, with their ids",
           w is not None and p is not None and w["id"] == work and p["id"] == personal
           and len(st["spaces"]) == 2, st.get("spaces"))
    c.check(f"{when}: Work kept its colour", w["colour"] == "#1E8E3E", w["colour"])
    c.check(f"{when}: Personal kept its new colour, and so did its tab group",
            p["colour"] == "#D93025" and p["group_colour"] == GROUP_RED, p)
    c.check(f"{when}: the window shows Spaces, on the Space that was shown",
            st["window"]["shows_spaces"] is True and st["window"]["active_space"] == shown
            and st["window"]["focused_group"] == space(st, "Work" if shown == work else "Personal")["group"] != "",
            st["window"])
    ui = st["window"]["ui"]
    c.check(f"{when}: the switcher has both dots, marks the shown Space, and the tint is its colour",
            ui["switcher"]["visible"] is True
            and [(d["id"], d["active"]) for d in ui["switcher"]["dots"]]
            == [(personal, shown == personal), (work, shown == work)]
            and ui["tint"] == ("#1E8E3E" if shown == work else "#D93025"), ui)
    pins = [t["url"] for t in st["window"]["tabs"] if t["pinned"]]
    own, other = ("/w-pin", "/p-pin") if shown == work else ("/p-pin", "/w-pin")
    c.check(f"{when}: only the shown Space's pinned tab is pinned", pins == [site + own], pins)
    everything = pages(st["window"]["tabs"], site)
    c.check(f"{when}: every page is back", everything == ["/p-pin", "/p1", "/w-pin", "/w1"], everything)
    hidden = p if shown == work else w
    c.check(f"{when}: the hidden Space has its pages, its pinned tab among them",
            pages(hidden, site) == sorted([other, "/p1" if shown == work else "/w1"]), pages(hidden, site))
    st = s.state(hn, f"?switch={personal if shown == work else work}")
    st = s.state(s.fresh_tab())
    pins = [t["url"] for t in st["window"]["tabs"] if t["pinned"]]
    c.check(f"{when}: shown again, the other Space's pinned tab is pinned again",
            pins == [site + other], pins)


def run_feature_off(c, s):
    h0 = s.handles()[0]
    st = s.state(h0)
    c.check("with focus mode switched off the page reports enabled=false",
            st.get("enabled") is False, st)
    st = s.state(h0, "?create=Work")
    work = st.get("action", {}).get("created")
    st = s.state(h0, f"?switch={work}")
    c.check("switching then does nothing",
            st["action"]["switched"] is False and st["window"]["shows_spaces"] is False
            and len(st["window"]["tabs"]) == 1, st)
    time.sleep(2)
    c.check("the browser is still up", len(s.handles()) == 1)


def main(argv):
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    app, driver = (pathlib.Path(p).resolve() for p in argv[1:3])
    with open(app / "Contents" / "Info.plist", "rb") as f:
        binary = app / "Contents" / "MacOS" / plistlib.load(f)["CFBundleExecutable"]
    if subprocess.run(["pgrep", "-f", f"{app}/Contents/"], stdout=subprocess.DEVNULL).returncode == 0:
        print(f"spaces: {app} is already running; quit it first", file=sys.stderr)
        return 2

    work = pathlib.Path(tempfile.mkdtemp(prefix="browserlt-spaces-"))
    profiles = [work / f"profile{n}" for n in range(1, 7)]
    driver_proc = None
    server = None
    c = Checks()
    try:
        port = free_port()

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

        dport = free_port()
        driver_proc = subprocess.Popen([str(driver), f"--port={dport}"],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(2)
        base = f"http://127.0.0.1:{dport}"

        awake = {"browserlt.spaces.keep_pinned_tabs_awake": True}
        for number, (profile, extra, prefs, run) in zip((1, 2, 3, 5, 6), (
                (profiles[0], (), None, lambda s: run_spaces(c, s, app, profiles[0], site)),
                (profiles[1], ("--disable-features=TabGroupsFocusing",), None,
                 lambda s: run_feature_off(c, s)),
                (profiles[2], (), awake, lambda s: run_keep_awake(c, s, site)),
                (profiles[4], (), None, lambda s: run_switcher(c, s, site)),
                (profiles[5], ("--incognito",), None, lambda s: run_incognito(c, s, site)),
        )):
            print(f"-- run {number}" + (f" ({' '.join(extra)})" if extra else "")
                  + (f" (preferences {prefs})" if prefs else ""))
            s = Session(base, binary, profile, extra, prefs)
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
        # Restart, then kill and restart. (Run 4 in the text at the top.)
        print("-- restart run")
        profile = profiles[3]
        try:
            s = start_and_attach(base, binary, profile)
            try:
                personal, work_id = restart_first(c, s, site)
                time.sleep(3)
            finally:
                stop_browser(profile)
            s = start_and_attach(base, binary, profile)
            try:
                check_restored(c, s, site, personal, work_id, work_id, "after a restart")
                # Now Personal is shown. Give the browser time to write that
                # down, then kill it.
                time.sleep(20)
            finally:
                stop_browser(profile, "-KILL")
            s = start_and_attach(base, binary, profile)
            try:
                # After a crash the browser does not restore by itself: it
                # offers a "Restore" button. ?restore=1 runs what the button
                # runs.
                st = s.state(s.handles()[0], "?restore=1")
                c.check("after being killed: nothing is restored until asked, then the restore runs",
                        st.get("action", {}).get("restore") is True, st.get("action"))
                time.sleep(3)
                check_restored(c, s, site, personal, work_id, personal, "after being killed")
            finally:
                stop_browser(profile)
        except Failed:
            pass
        print(f"spaces: {'PASS' if not c.failed else f'FAIL ({c.failed} checks)'}")
        return 0 if not c.failed else 1
    except Exception as e:  # the test itself failed to run
        print(f"spaces: {type(e).__name__}: {e}", file=sys.stderr)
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
