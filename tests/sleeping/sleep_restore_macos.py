# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Checks that a sleeping tab keeps its title and icon and comes back at its
scroll position (plan 2026-12-03-sleeping-tab-labels, Task 2; issue #16).

Memory Saver puts background tabs to sleep (discards them). The tab strip keeps
showing the title and the icon of a sleeping tab, and the page is loaded again
when the tab is shown. This test puts a tab to sleep with the Spaces debug
page's ?discard=<tab index> (the same discard Memory Saver does, but without
its eligibility rules and its wait) and reads what the browser holds for it.

A local server on 127.0.0.1 serves a page with the title "Sleep test", an icon
(<link rel="icon" href="/icon.png">, a valid PNG) and 5000 px of content; on
load it sets window.loadedAt = performance.timeOrigin. In a fresh profile:
  1. The page is opened in tab A, scrolled to y=3000, and its loadedAt is
     recorded. Tab B is opened and made the active tab, so that A is hidden.
  2. The icon of a page is set on its navigation entry only after the icon has
     loaded, so the test polls the debug page until A's favicon_url is set
     (and fails the check when it is not within 30 s).
  3. ?discard=<index of A>, run from B: the action reports discarded=true and
     A's `discarded` is true. While A sleeps, the debug page reports its
     `title` ("Sleep test") and its `favicon_url` (ends with /icon.png). Those
     are read from the action's own answer: chromedriver attaches to the new
     page of a sleeping tab soon after, and that can wake it.
  4. A is made the active tab again: its page loads again (its loadedAt is not
     the recorded one), `window.scrollY` ends within 50 px of 3000, and the
     debug page reports `discarded` false for A.

Usage: sleep_restore_macos.py [<app bundle> [<chromedriver>]]
Defaults: $LT_APP, else build/LT Browser-test.app; $LT_CHROMEDRIVER, else
third_party/ungoogled-chromium-macos/build/src/out/Default/chromedriver.

Exit 0 when every check passed, 1 when one failed, 2 when the test could not
run (the app is already running, the browser or chromedriver did not start, a
page did not answer).
"""

import http.server
import os
import pathlib
import plistlib
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "spaces"))
from spaces_macos import (Checks, Failed, Session, free_port,  # noqa: E402
                          wait_for_exit)

TARGET_Y = 3000
MARGIN = 50
TITLE = "Sleep test"

PAGE = f"""<!doctype html>
<html><head><meta charset="utf-8"><title>{TITLE}</title>
<link rel="icon" href="/icon.png">
<script>window.loadedAt = performance.timeOrigin;</script>
</head><body style="margin:0"><div style="height:5000px">Sleep test content</div>
</body></html>
""".encode()


def png():
    """A valid 16x16 PNG (one colour)."""
    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))
    rows = b"".join(b"\x00" + b"\x20\x80\xc0" * 16 for _ in range(16))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 16, 16, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


ICON = png()


def tab_of(st, url):
    """The window's tab with this address, with its index. None if not there."""
    found = [(i, t) for i, t in enumerate(st["window"]["tabs"]) if t["url"] == url]
    return found[0] if len(found) == 1 else (None, None)


def run(c, s, site):
    page = site + "/page"
    hA = s.handles()[0]
    st = s.state(hA)
    c.need("debug page answers and Spaces are enabled", st.get("enabled") is True, st)

    s.go(hA, page)
    for _ in range(40):
        if s.script(hA, "return document.readyState === 'complete' && window.loadedAt !== undefined"):
            break
        time.sleep(0.25)
    else:
        raise RuntimeError("the test page did not load")
    s.script(hA, f"window.scrollTo(0, {TARGET_Y});")
    # The page state of the entry (with the scroll offset) reaches the browser
    # a little after the scroll; give it that moment before the tab is hidden.
    time.sleep(1.5)
    scrolled = s.script(hA, "return Math.round(window.scrollY)")
    c.need(f"the page is scrolled to {TARGET_Y} in tab A", abs(scrolled - TARGET_Y) <= MARGIN, scrolled)
    loaded_at = s.script(hA, "return window.loadedAt")

    hB = s.new_tab(hA)
    s.use(hB)
    time.sleep(1)

    # The icon is set on the entry once it has loaded: wait for it.
    entry = None
    for _ in range(120):
        st = s.state(hB)
        index, entry = tab_of(st, page)
        if entry is not None and entry.get("favicon_url"):
            break
        time.sleep(0.25)
    c.need("tab A is listed and, awake, reports title and favicon_url",
           entry is not None and "title" in entry and "favicon_url" in entry, entry)
    c.need("tab A's icon has loaded (favicon_url is set) before it is put to sleep",
           bool(entry.get("favicon_url")), entry)
    active = [t for t in st["window"]["tabs"] if t["active"]]
    c.check("tab A is awake and hidden; the active tab is tab B (the debug page)",
            entry["discarded"] is False and not entry["active"]
            and len(active) == 1 and active[0]["url"].startswith("chrome://lt-spaces-internals"),
            [(t["url"], t["active"]) for t in st["window"]["tabs"]])

    before = set(s.handles())
    st = s.state(hB, f"?discard={index}")
    c.check("the discard action reports discarded: true", st.get("action", {}).get("discarded") is True,
            st.get("action"))
    asleep = st["window"]["tabs"][index]
    c.check("tab A is asleep (discarded)", asleep["discarded"] is True, asleep)
    c.check(f"asleep, tab A's title is {TITLE!r}", asleep.get("title") == TITLE, asleep.get("title"))
    c.check("asleep, tab A's favicon_url ends with /icon.png",
            asleep.get("favicon_url", "").endswith("/icon.png"), asleep.get("favicon_url"))

    # A sleeping tab has a new page, so chromedriver may know it by a new handle.
    now = set(s.handles())
    hA2 = hA if hA in now else next(iter(now - before), None)
    c.need("the sleeping tab can be found again", hA2 is not None, sorted(now))

    s.use(hA2)                      # makes A the active tab: it wakes
    back = None
    for _ in range(120):
        try:
            back = s.script(hA2, "return document.readyState === 'complete' ? [window.loadedAt, Math.round(window.scrollY)] : null")
        except RuntimeError:
            back = None             # the page is being replaced
        if back and back[0] is not None and back[0] != loaded_at:
            break
        time.sleep(0.25)
    c.check("back awake, the page loaded again (loadedAt differs from before)",
            bool(back) and back[0] is not None and back[0] != loaded_at, (back, loaded_at))
    scroll = None
    for _ in range(40):             # restoring the position can come after load
        scroll = s.script(hA2, "return Math.round(window.scrollY)")
        if abs(scroll - TARGET_Y) <= MARGIN:
            break
        time.sleep(0.25)
    print(f"     measured window.scrollY after waking: {scroll}", flush=True)
    c.check(f"back awake, window.scrollY is within {MARGIN} px of {TARGET_Y}",
            abs(scroll - TARGET_Y) <= MARGIN, f"scrollY={scroll}")

    st = s.state(hB)
    _, entry = tab_of(st, page)
    c.check("back awake, tab A's discarded is false", entry is not None and entry["discarded"] is False, entry)


def main(argv):
    if len(argv) > 3:
        print(__doc__, file=sys.stderr)
        return 2
    app = pathlib.Path(argv[1] if len(argv) > 1 else
                       os.environ.get("LT_APP", ROOT / "build" / "LT Browser-test.app")).resolve()
    driver = pathlib.Path(argv[2] if len(argv) > 2 else os.environ.get(
        "LT_CHROMEDRIVER",
        ROOT / "third_party/ungoogled-chromium-macos/build/src/out/Default/chromedriver")).resolve()
    try:
        with open(app / "Contents" / "Info.plist", "rb") as f:
            binary = app / "Contents" / "MacOS" / plistlib.load(f)["CFBundleExecutable"]
    except OSError as e:
        print(f"sleep_restore: no app at {app}: {e}", file=sys.stderr)
        return 2
    if not driver.exists():
        print(f"sleep_restore: no chromedriver at {driver}", file=sys.stderr)
        return 2
    if subprocess.run(["pgrep", "-f", f"{app}/Contents/"], stdout=subprocess.DEVNULL).returncode == 0:
        print(f"sleep_restore: {app} is already running; quit it first", file=sys.stderr)
        return 2
    sys.stdout.reconfigure(line_buffering=True)
    print(f"app: {app}")

    work = pathlib.Path(tempfile.mkdtemp(prefix="browserlt-sleeping-restore-"))
    profile = work / "profile"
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
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/page":
                    body, kind, status = PAGE, "text/html", 200
                elif self.path == "/icon.png":
                    body, kind, status = ICON, "image/png", 200
                else:
                    body, kind, status = b"", "text/plain", 404
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        port = free_port()
        server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        site = f"http://127.0.0.1:{port}"

        dport = free_port()
        driver_proc = subprocess.Popen([str(driver), f"--port={dport}"],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(2)
        base = f"http://127.0.0.1:{dport}"

        s = Session(base, binary, profile)
        try:
            run(c, s, site)
        except Failed:
            pass
        finally:
            try:
                s.quit()
            except RuntimeError:
                pass
            if not wait_for_exit(profile):
                raise RuntimeError("the browser did not quit")

        print(f"sleep_restore: {f'PASS ({total[0]} checks)' if not c.failed else f'FAIL ({c.failed} of {total[0]} checks)'}")
        return 0 if not c.failed else 1
    except Exception as e:  # the test itself failed to run
        print(f"sleep_restore: could not run: {type(e).__name__}: {e}")
        print(f"sleep_restore: {type(e).__name__}: {e}", file=sys.stderr)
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
        # Only this run's browser: its processes carry this run's profile path.
        subprocess.run(["pkill", "-9", "-f", f"user-data-dir={profile}"], check=False)
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
