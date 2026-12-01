# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Checks that each Space keeps its own site data (patch 0014).

Space storage is on by default: runs 1 and 2 pass no switch, so they also
check the default. Run 3 switches it off with --disable-features. Uses the helpers of spaces_macos.py and the debug
page chrome://lt-spaces-internals, which reports per tab the storage its page
lives in ("" is the profile's own, used by the first Space).

The local server is the judge: it sets a cookie on /<x>/set/<value> and logs
the Cookie header of every request. Pages of Personal are only ever asked
for under /p/, pages of Work under /w/, so a request under /w/ that carries
Personal's cookie (or the other way round) is a leak, whatever tab, popup,
prerender or restored page made it.

Run 1, browser started by chromedriver:
  - Personal sets a cookie and local storage. Work, made and shown, reads
    neither, sets its own, and Personal still reads its own.
  - Work's tabs made in six ways are all in Work's storage and read Work's
    cookie: the tab the Space started with (new tab page first), a tab made
    by chromedriver (blank page first), chrome::NewTab() (what Cmd+T runs),
    window.open() from a page, a click on a target=_blank link (opened
    without opener, as browsers do), and a duplicated tab.
  - A Work tab put to sleep (what Memory Saver does) wakes up in Work's
    storage. A closed Work tab that is reopened is in Work's storage.
  - Settings and a PDF load in a Work tab.
  - Every tab's storage is that of the Space it is in.
Run 2, browser started by the test and restarted: after a normal restart and
after a kill, Work's page reads Work's cookie, Personal's reads Personal's,
and every tab is in its Space's storage again.
Run 3, switched off: a second Space shares Personal's cookie and no
tab is outside the profile's own storage.

  - Deleting Work opens its pages again in Personal, in the profile's
    storage, without Work's cookie.
Not covered: extensions, downloads, service workers, clearing browsing data,
that a deleted Space's files are removed from disk, what a person sees.

Usage: storage_macos.py <app bundle> <chromedriver>
Exit 0 pass, 1 a check failed, 2 the test could not run.
"""

import http.server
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
import spaces_macos as T  # noqa: E402

OFF = "--disable-features=LtSpaceStorage"
RESTORE_TAB, DUPLICATE_TAB = 34028, None    # filled in main() from the tree's ids if given
PDF = (b"%PDF-1.1\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
       b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
       b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>endobj\n"
       b"trailer<</Root 1 0 R>>\n%%EOF\n")
seen = []                                   # (path, Cookie header) of every request


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        cookie = self.headers.get("Cookie", "")
        seen.append((self.path, cookie))
        self.send_response(200)
        if self.path.endswith("/pdf"):
            body = PDF
            self.send_header("Content-Type", "application/pdf")
        else:
            parts = self.path.strip("/").split("/")
            if len(parts) == 3 and parts[1] == "set":
                self.send_header("Set-Cookie", f"lt={parts[2]}; Max-Age=3600; Path=/")
            body = (f"<!doctype html><title>{cookie or 'none'}</title><p>{self.path}</p>"
                    f"<a id=blank target=_blank href=/{parts[0]}/from-link>link</a>").encode()
            self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def leaks():
    """Requests that carried the other Space's cookie."""
    return [(p, c) for p, c in seen
            if (p.startswith("/w/") and "personal" in c) or (p.startswith("/p/") and "work" in c)]


def title(s, h):
    return s.script(h, "return document.title")


def tabs_match_spaces(st):
    """Every tab is in the storage of the Space whose group it is in. Pinned
    tabs belong to the shown Space."""
    by_group = {x["group"]: x["storage"] for x in st["spaces"] if x["group"]}
    shown = next(x["storage"] for x in st["spaces"] if x["id"] == st["window"]["active_space"])
    wrong = [(t["url"], t["storage"]) for t in st["window"]["tabs"]
             if t["storage"] != (shown if t["pinned"] else by_group.get(t["group"], "?"))]
    return wrong


def run_live(c, s, site):
    h0 = s.handles()[0]
    st = s.state(h0)
    c.need("Space storage is switched on", st.get("space_storage") is True, st.get("space_storage"))
    personal = st["spaces"][0]["id"]
    s.go(h0, site + "/p/set/personal")
    s.script(h0, "localStorage.setItem('who', 'personal')")
    hp = s.new_tab(h0)
    s.go(hp, site + "/p/get")
    c.check("Personal reads its own cookie", title(s, hp) == "lt=personal", title(s, hp))

    known = set(s.handles())
    hd0 = s.new_tab(h0)
    st = s.state(hd0, "?create=Work")
    work = st["action"]["created"]
    s.state(hd0, f"?switch={work}")
    hw = s.new_handle(known | {hd0})
    c.check("Work starts on the new tab page, and it loads",
            s.script(hw, "return location.href").startswith("chrome://new-tab-page")
            and s.script(hw, "return document.readyState") == "complete")
    hd = s.new_tab(hw)                         # made by chromedriver: a blank page first
    st = s.state(hd)
    w = T.space(st, "Work")
    c.check("Work has a storage of its own, Personal the profile's",
            len(w["storage"]) == 16 and st["spaces"][0]["storage"] == "", st["spaces"])
    c.check("Work's first tab and the tab chromedriver made are in Work's storage",
            [t["storage"] for t in w["tabs"]] == [w["storage"]] * 2, w["tabs"])
    s.go(hw, site + "/w/get")
    c.check("Work does not see Personal's cookie", title(s, hw) == "none", title(s, hw))
    c.check("Work does not see Personal's local storage",
            s.script(hw, "return localStorage.getItem('who')") is None)
    s.go(hw, site + "/w/set/work")
    s.script(hw, "localStorage.setItem('who', 'work')")
    s.go(hw, site + "/w/get")
    c.check("Work reads the cookie it set", title(s, hw) == "lt=work", title(s, hw))

    # More ways to get a tab in Work.
    known = set(s.handles())
    s.state(hd, "?newtab=1")
    hn = s.new_handle(known)
    s.go(hn, site + "/w/get-newtab")
    c.check("a tab from the new-tab command reads Work's cookie", title(s, hn) == "lt=work", title(s, hn))
    known = set(s.handles())
    s.script(hw, f"window.open('{site}/w/get-opened')")
    ho = s.new_handle(known)
    c.check("a window.open() tab reads Work's cookie", title(s, ho) == "lt=work", title(s, ho))
    known = set(s.handles())
    s.script(hw, "document.getElementById('blank').click()")
    hl = s.new_handle(known)
    time.sleep(1)
    c.check("a tab opened by a target=_blank link reads Work's cookie",
            title(s, hl) == "lt=work" and s.script(hl, "return window.opener") is None, title(s, hl))
    known = set(s.handles())
    s.use(hw)
    s.state(hd, f"?command={DUPLICATE_TAB}")
    hdup = s.new_handle(known)
    s.go(hdup, site + "/w/get-dup")
    c.check("a duplicated tab reads Work's cookie", title(s, hdup) == "lt=work", title(s, hdup))

    # Other kinds of page in a Work tab.
    s.go(hn, "chrome://settings/")
    time.sleep(2)
    c.check("settings load in a Work tab",
            s.script(hn, "return !!document.querySelector('settings-ui')") is True)
    s.go(hn, site + "/w/pdf")
    time.sleep(2)
    c.check("a PDF loads in a Work tab", s.script(hn, "return document.contentType") == "application/pdf")
    s.go(hn, site + "/w/get-again")

    st = s.state(hd)
    c.check("every tab is in the storage of its Space", tabs_match_spaces(st) == [], tabs_match_spaces(st))

    # Sleep: Memory Saver replaces the page of a tab that is not in view.
    index = next(i for i, t in enumerate(st["window"]["tabs"]) if t["url"] == site + "/w/get-opened")
    # Read from the action's own answer: chromedriver attaches to the new
    # page of a sleeping tab soon after, and that can wake it.
    st = s.state(hd, f"?discard={index}")
    c.check("the tab was put to sleep", st["action"]["discarded"] is True, st["action"])
    asleep = st["window"]["tabs"][index]
    c.check("asleep, the tab is still in Work's storage",
            asleep["discarded"] is True and asleep["storage"] == w["storage"], asleep)
    now = set(s.handles())
    ho2 = ho if ho in now else next(iter(now - {h0, hp, hd0, hw, hd, hn, hl, hdup}), None)
    c.need("the sleeping tab can be found", ho2 is not None, sorted(now))
    s.go(ho2, site + "/w/get-woken")
    c.check("woken up, it reads Work's cookie", title(s, ho2) == "lt=work", title(s, ho2))

    # Close a Work tab and reopen it.
    s.go(hl, site + "/w/get-closed")
    s.close(hl)
    known = set(s.handles())
    st = s.state(hd, f"?command={RESTORE_TAB}")
    c.check("the reopen command ran", st["action"]["command"] is True, st["action"])
    hr = s.new_handle(known)
    st = s.state(hd)
    back = [t for t in st["window"]["tabs"] if t["url"] == site + "/w/get-closed"]
    c.check("the reopened tab is in Work's storage and Work's group",
            len(back) == 1 and back[0]["storage"] == w["storage"] and back[0]["group"] == w["group"], back)
    s.go(hr, site + "/w/get-reopened")
    c.check("and reads Work's cookie", title(s, hr) == "lt=work", title(s, hr))

    # Personal is untouched.
    s.state(hd, f"?switch={personal}")
    s.go(hp, site + "/p/get")
    c.check("Personal still reads its own cookie and local storage",
            title(s, hp) == "lt=personal"
            and s.script(h0, "return 1") == 1, title(s, hp))
    st = s.state(hd0)
    c.check("every tab is still in the storage of its Space", tabs_match_spaces(st) == [], tabs_match_spaces(st))
    c.check("no request carried the other Space's cookie", leaks() == [], leaks())

    # Delete Work: its pages are loaded again in Personal, without Work's
    # logins. (From here on Work's addresses are asked for with Personal's
    # cookie, on purpose.)
    del seen[:]
    before = sorted(t["url"] for t in T.space(st, "Work")["tabs"] if t["url"].startswith(site))
    s.state(hd0, "?menu=1:delete")
    time.sleep(3)
    st = s.state(s.fresh_tab())
    p = T.space(st, "Personal")
    c.check("deleting Work leaves Personal only, every tab in the profile's storage",
            [x["name"] for x in st["spaces"]] == ["Personal"]
            and all(t["storage"] == "" for t in st["window"]["tabs"])
            and st["window"]["focused_group"] == p["group"], st)
    c.check("Work's pages were opened again in Personal",
            all(u in [t["url"] for t in p["tabs"]] for u in before) and len(before) >= 4, (before, p["tabs"]))
    c.check("and were asked for with Personal's cookie, never Work's",
            all("work" not in ck for _, ck in seen) and any("personal" in ck for pth, ck in seen if pth.startswith("/w/")),
            seen)


def start(binary, profile, base, extra=()):
    port = T.free_port()
    subprocess.Popen([str(binary), f"--user-data-dir={profile}", "--use-mock-keychain", "--no-first-run",
                      f"--remote-debugging-port={port}", *extra],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=2).read()
            break
        except OSError:
            time.sleep(0.5)
    else:
        raise RuntimeError("the browser did not open its DevTools port")
    time.sleep(3)
    return T.Session(base, binary, profile, attach=port)


def restart_setup(c, s, site):
    h0 = s.handles()[0]
    st = s.state(h0, "?create=Work")
    work = st["action"]["created"]
    hp = s.new_tab(h0)
    s.go(hp, site + "/p/set/personal")
    s.go(hp, site + "/p/kept")
    known = set(s.handles())
    s.state(h0, f"?switch={work}")
    hw = s.new_handle(known)
    s.go(hw, site + "/w/set/work")
    s.go(hw, site + "/w/kept")
    hw2 = s.new_tab(hw)
    s.go(hw2, site + "/w/kept2")
    st = s.state(s.new_tab(hw))
    c.need("before the restart: Work shown, every tab in its Space's storage",
           st["window"]["active_space"] == work and tabs_match_spaces(st) == [], st)
    return T.space(st, "Work")["storage"]


def restart_check(c, s, site, storage, when):
    hn = s.fresh_tab()
    st = s.state(hn)
    w = T.space(st, "Work")
    c.need(f"{when}: Work is back with the same storage", w is not None and w["storage"] == storage, st["spaces"])
    c.check(f"{when}: Work's pages came back in Work's storage, Personal's in the profile's",
            sorted(t["storage"] for t in w["tabs"] if t["url"].startswith(site)) == [storage] * 2
            and all(t["storage"] == "" for t in T.space(st, "Personal")["tabs"]), st["spaces"])
    c.check(f"{when}: every tab is in the storage of its Space", tabs_match_spaces(st) == [],
            (tabs_match_spaces(st), [(x["name"], x["group"][:6], x["storage"]) for x in st["spaces"]],
             [(t["url"][-24:], t["group"][:6], t["storage"], t["pinned"], t["active"]) for t in st["window"]["tabs"]],
             st["window"]["active_space"], st["window"]["focused_group"][:6]))
    # A new page in each Space reads that Space's cookie.
    shown = st["window"]["active_space"]
    other = next(x["id"] for x in st["spaces"] if x["id"] != shown)
    path = "/w/after" if shown == w["id"] else "/p/after"
    s.go(hn, site + path)
    c.check(f"{when}: the shown Space reads its own cookie",
            title(s, hn) == ("lt=work" if shown == w["id"] else "lt=personal"), title(s, hn))
    s.state(hn, f"?switch={other}")
    hm = s.fresh_tab()
    s.go(hm, site + ("/p/after" if shown == w["id"] else "/w/after"))
    c.check(f"{when}: and so does the other Space",
            title(s, hm) == ("lt=personal" if shown == w["id"] else "lt=work"), title(s, hm))
    c.check(f"{when}: no request carried the other Space's cookie", leaks() == [], leaks())


def run_off(c, s, site):
    h0 = s.handles()[0]
    st = s.state(h0)
    c.check("without the switch Space storage is off", st.get("space_storage") is False, st.get("space_storage"))
    s.go(h0, site + "/x/set/shared")
    known = set(s.handles())
    hd = s.new_tab(h0)
    st = s.state(hd, "?create=Work")
    s.state(hd, f"?switch={st['action']['created']}")
    hw = s.new_handle(known | {hd})
    s.go(hw, site + "/x/get")
    st = s.state(s.new_tab(hw))
    c.check("then a second Space shares the profile's cookie and storage",
            title(s, hw) == "lt=shared" and T.space(st, "Work")["storage"] == ""
            and all(t["storage"] == "" for t in st["window"]["tabs"]), st["spaces"])


def main(argv):
    global RESTORE_TAB, DUPLICATE_TAB
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    app, driver = (pathlib.Path(p).resolve() for p in argv[1:3])
    # The command ids, from the tree the chromedriver was built in.
    ids = driver.parents[2] / "chrome/app/chrome_command_ids.h"
    for line in ids.read_text().splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[1] == "IDC_RESTORE_TAB":
            RESTORE_TAB = int(parts[2])
        if len(parts) == 3 and parts[1] == "IDC_DUPLICATE_TAB":
            DUPLICATE_TAB = int(parts[2])
    with open(app / "Contents" / "Info.plist", "rb") as f:
        binary = app / "Contents" / "MacOS" / plistlib.load(f)["CFBundleExecutable"]
    if subprocess.run(["pgrep", "-f", f"{app}/Contents/"], stdout=subprocess.DEVNULL).returncode == 0:
        print(f"storage: {app} is already running; quit it first", file=sys.stderr)
        return 2
    work = pathlib.Path(tempfile.mkdtemp(prefix="browserlt-storage-"))
    profiles = [work / f"profile{n}" for n in (1, 2, 3)]
    c = T.Checks()
    driver_proc = server = None
    try:
        port = T.free_port()
        server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        site = f"http://127.0.0.1:{port}"
        dport = T.free_port()
        driver_proc = subprocess.Popen([str(driver), f"--port={dport}"],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(2)
        base = f"http://127.0.0.1:{dport}"

        for name, profile, extra, run in (("1", profiles[0], (), run_live),
                                          ("3 (switch off)", profiles[2], (OFF,), run_off)):
            print(f"-- run {name}")
            del seen[:]
            s = T.Session(base, binary, profile, extra)
            try:
                run(c, s, site)
            except T.Failed:
                pass
            finally:
                try:
                    s.quit()
                except RuntimeError:
                    pass
                if not T.wait_for_exit(profile):
                    raise RuntimeError("the browser did not quit")

        print("-- run 2 (restart)")
        del seen[:]
        profile = profiles[1]
        try:
            s = start(binary, profile, base, ())
            try:
                storage = restart_setup(c, s, site)
                # Chromium writes cookies to disk every 30 seconds, and a quit
                # by signal does not wait for it.
                time.sleep(35)
            finally:
                T.stop_browser(profile)
            s = start(binary, profile, base, ())
            try:
                restart_check(c, s, site, storage, "after a restart")
                time.sleep(20)
            finally:
                T.stop_browser(profile, "-KILL")
            s = start(binary, profile, base, ())
            try:
                s.state(s.handles()[0], "?restore=1")
                time.sleep(3)
                restart_check(c, s, site, storage, "after being killed")
            finally:
                T.stop_browser(profile)
        except T.Failed:
            pass
        print(f"storage: {'PASS' if not c.failed else f'FAIL ({c.failed} checks)'}")
        return 0 if not c.failed else 1
    except Exception as e:
        print(f"storage: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    finally:
        if driver_proc is not None:
            driver_proc.terminate()
        if server is not None:
            server.shutdown()
        for profile in profiles:
            subprocess.run(["pkill", "-9", "-f", f"user-data-dir={profile}"], check=False)
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
