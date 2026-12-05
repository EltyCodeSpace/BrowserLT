# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Checks which tabs are put to sleep when Spaces are in use (plan 1b Task 3
Step 4).

Background tabs are put to sleep (Memory Saver discard) after 15 idle minutes
(patch 0003). Pinned tabs belong to the Space that is shown: the pinned tabs
of a hidden Space are ordinary tabs of its group until it is shown again. The
profile preference browserlt.spaces.keep_pinned_tabs_awake (off by default)
marks those tabs as "never put to sleep".

Two browsers run at the same time, each on its own fresh temporary profile,
so the test takes one wait and not two. Both get the same layout:

  Work (hidden):     /w1 (ordinary), /w-pin (pinned in Work), a debug tab
  Personal (shown):  /p1 (ordinary), /p-pin (pinned), the active tab

Run A, preference off. After the wait: /w1, /w-pin and /p1 are asleep,
/p-pin (really pinned) and the active tab are not.
Run B, preference on. After the wait: /w-pin is awake and still marked
auto_discardable=false, /w1 is asleep.
Before the wait the same reading must show the layout above and no tab
asleep, so a pass means something.

How the test keeps itself from spoiling the result
--------------------------------------------------
Found in the Chromium 157 source (paths under src/):

* A tab that DevTools is attached to is never put to sleep:
  chrome/browser/performance_manager/policies/discard_eligibility_policy.cc
  :416-423 (kDevToolsOpen). The flag is set when the first DevTools session
  attaches to the tab's page target and cleared when the last one detaches:
  .../decorators/helpers/page_live_state_decorator_helper.cc:354-371,
  content/browser/devtools/devtools_agent_host_impl.cc:330-331 and :373-376.
* chromedriver attaches to every tab it knows of, not only the one it
  drives: each listing of the windows (window handles, switch to window, new
  window, session start) attaches to all tab targets
  (chrome/test/chromedriver/chrome/chrome_impl.cc:163-240), and a tab target
  auto-attaches its page (chrome/devtools_client_impl.cc:559-564). So opening
  the pages with window.open() or `open -g -a` would not help: the next
  listing attaches to them anyway. (`open -g -a` is also unusable here: with
  two browsers from one app bundle macOS may hand the URL to either.)
* The sleep timer of a tab runs once: it starts when the tab is hidden and
  checks 15 minutes later whether the tab may be discarded. A tab that is
  protected at that moment is not tried again until it is shown and hidden
  again (policies/memory_saver_mode_policy.cc:38-53 and :188-217). What
  counts is therefore what is attached when the timer fires, not during
  setup.

So: chromedriver builds the layout (attached to everything), and then every
DevTools attachment is ended before the wait. The browsers are started with
chromedriver's "detach" option and chromedriver is shut down through its
/shutdown command, the only quit path that leaves a detached browser running
(chrome/test/chromedriver/server/http_handler.cc:301 and :1131-1142,
session_commands.cc:759-766). chromedriver's exit closes its connection, the
browser destroys that client and with it all its sessions
(content/browser/devtools/devtools_http_handler.cc:352-356 and :924-925).
The test checks that chromedriver is gone and both browsers are still up.

The state is then read, before and after the wait, without chromedriver:
the test asks the browser's DevTools port for its list of pages (plain HTTP,
attaches to nothing), opens one DevTools connection to the page target of the
active Personal tab only, loads chrome://lt-spaces-internals there, reads the
JSON and closes the connection. That tab is the active tab of its window and
is never put to sleep anyway (discard_eligibility_policy.cc:405-408), no
other tab is touched, activated or attached to. The wait starts after the
first reading; all tabs under test were hidden before it.

Other things that keep a tab awake and how the test avoids them: a title or
favicon that changes in the background (pages are loaded while shown, given a
moment to settle, and /favicon.ico answers 404), form input (none), more than
15 revisits of a tab (memory_saver_mode_policy.cc:161, :233-243; a tab is
shown at most three times here).

What remains uncertain
----------------------
* The wait is counted on a clock that stands still while the Mac sleeps, as
  the browser's timer does (LiveTicks), but a Mac that sleeps during the run
  has not been tried.
* The margin is the wait minus 15 minutes (60 s by default). The discard is
  done right when the timer fires; a heavily loaded machine could be later.
* chromedriver starts the browser with its own switches (test-type=webdriver,
  disable-background-networking and others, and a DevTools port). Nothing in
  the performance manager reads them, but the earlier measurement that saw
  tabs sleep (docs/phase0/memory-baseline.md) started the browser without
  them.
* Tabs are looked up by their address. A sleeping tab keeps its entries and
  so its address (the debug page reports GetVisibleURL()), but no sleeping
  tab has been read by this test yet; should the address be gone the test
  stops with exit 2 after the wait. `discarded` is the live state
  (PageLiveStateDecorator::IsDiscarded), true while the tab is asleep.
* That ending the connection really clears the DevTools flag is taken from
  the source, not observed: a wrong assumption shows as /w1 and /p1 awake in
  both runs.

Usage: sleeping_macos.py <app bundle> <chromedriver> [seconds]

`seconds` is the wait, 960 by default (15 minutes and a margin).

Exit 0 when every check passed, 1 when one failed, 2 when the test could not
run (the app is already running, the browser or chromedriver did not start,
a browser went away, the debug page has no `discarded` field).
"""

import base64
import http.server
import json
import os
import pathlib
import plistlib
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from lt_test_env import extra_browser_args  # noqa: E402

INTERNALS = "chrome://lt-spaces-internals/"
DEFAULT_WAIT = 960
AWAKE_PREF = "browserlt.spaces.keep_pinned_tabs_awake"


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
        print(f"{'ok  ' if ok else 'FAIL'} {what}" + (f"  [{detail}]" if detail and not ok else ""),
              flush=True)
        if not ok:
            self.failed += 1

    def need(self, what, ok, detail=""):
        """A check the rest of the run depends on."""
        self.check(what, ok, detail)
        if not ok:
            raise Failed(what)


class Session:
    """One browser started through chromedriver. It is started detached: it
    stays up when chromedriver is shut down (see shut_down_driver)."""

    def __init__(self, base, binary, profile, extra_args=(), prefs=None):
        self.base = base
        options = {
            "binary": str(binary),
            "detach": True,
            "args": [f"--user-data-dir={profile}", "--use-mock-keychain",
                     "--no-first-run", *extra_args, *extra_browser_args()]}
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

    def state(self, handle, query=""):
        """Loads the debug page in `handle` (running the action in `query`,
        if any) and returns its JSON."""
        self.go(handle, INTERNALS + query)
        text = call("POST", f"{self.url}/execute/sync",
                    {"script": "return document.body.innerText;", "args": []})
        return json.loads(text)

    def new_handle(self, known, seconds=20):
        """The one window handle that is not in `known`."""
        for _ in range(seconds * 4):
            fresh = [h for h in self.handles() if h not in known]
            if len(fresh) == 1:
                return fresh[0]
            time.sleep(0.25)
        raise RuntimeError(f"expected one new tab, found {len(fresh)}")


class DevTools:
    """One DevTools connection to one page of the browser, without
    chromedriver: a WebSocket to the page's own address. Only that page gets
    DevTools attached, and only until close(). No Origin header is sent; the
    browser refuses connections that carry a foreign one."""

    def __init__(self, ws_url, timeout=30):
        parts = urllib.parse.urlsplit(ws_url)
        self.sock = socket.create_connection((parts.hostname, parts.port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET {parts.path} HTTP/1.1\r\nHost: {parts.netloc}\r\n"
                           "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                           f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            head += self._read(1)
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise RuntimeError(f"DevTools refused the connection: {head[:200]!r}")
        self.next_id = 0

    def _read(self, n):
        data = b""
        while len(data) < n:
            chunk = self.sock.recv(n - len(data))
            if not chunk:
                raise RuntimeError("DevTools closed the connection")
            data += chunk
        return data

    def _send(self, opcode, payload):
        n = len(payload)
        if n < 126:
            head = struct.pack("!BB", 0x80 | opcode, 0x80 | n)
        elif n < 65536:
            head = struct.pack("!BBH", 0x80 | opcode, 0x80 | 126, n)
        else:
            head = struct.pack("!BBQ", 0x80 | opcode, 0x80 | 127, n)
        mask = os.urandom(4)      # a client has to mask what it sends
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def _message(self):
        """The next text message, as JSON."""
        text = b""
        while True:
            first, second = self._read(2)
            n = second & 0x7F
            if n == 126:
                n = struct.unpack("!H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack("!Q", self._read(8))[0]
            payload = self._read(n)
            opcode = first & 0x0F
            if opcode == 0x8:
                raise RuntimeError("DevTools closed the connection")
            if opcode == 0x9:
                self._send(0xA, payload)
                continue
            if opcode in (0x0, 0x1):
                text += payload
                if first & 0x80:
                    return json.loads(text)

    def command(self, method, params=None):
        self.next_id += 1
        self._send(0x1, json.dumps({"id": self.next_id, "method": method,
                                    "params": params or {}}).encode())
        while True:
            message = self._message()
            if message.get("id") == self.next_id:
                if "error" in message:
                    raise RuntimeError(f"{method}: {message['error']}")
                return message["result"]

    def close(self):
        try:
            self._send(0x8, b"")
        except OSError:
            pass
        self.sock.close()


def space(state, name):
    for s in state["spaces"]:
        if s["name"] == name:
            return s
    return None


def browser_pid(profile):
    out = subprocess.run(["ps", "-axww", "-o", "pid=,command="], capture_output=True, text=True).stdout
    for line in out.splitlines():
        pid, _, command = line.strip().partition(" ")
        if f"--user-data-dir={profile}" in command and "--type=" not in command:
            return int(pid)
    return None


def set_up(c, s, site, keep_awake):
    """Builds the layout with chromedriver and leaves the active Personal tab
    on /p-active, where the test finds it again without chromedriver."""

    def index_of(st, path):
        return next(i for i, t in enumerate(st["window"]["tabs"]) if t["url"] == site + path)

    def load(from_handle, path):
        handle = s.new_tab(from_handle)
        s.go(handle, site + path)
        time.sleep(1)       # shown while its title and (missing) icon arrive
        return handle

    h0 = s.handles()[0]
    st = s.state(h0)
    c.need("debug page answers and Spaces are enabled", st.get("enabled") is True, st)
    c.need(f"the preference is {'on' if keep_awake else 'off'}",
           st.get("keep_pinned_tabs_awake") is keep_awake, st.get("keep_pinned_tabs_awake"))
    c.need("a fresh profile has exactly one Space, Personal",
           [x["name"] for x in st["spaces"]] == ["Personal"], st["spaces"])
    personal = st["spaces"][0]["id"]
    st = s.state(h0, "?create=Work")
    work = st.get("action", {}).get("created")
    c.need("Work is created", isinstance(work, int), st)

    known = set(s.handles())
    st = s.state(h0, f"?switch={work}")
    c.need("switching to Work reports success", st["action"]["switched"] is True, st)
    hw = s.new_handle(known)                  # the tab Work starts with: its debug tab
    load(hw, "/w1")
    load(hw, "/w-pin")
    st = s.state(hw)
    st = s.state(hw, f"?pin={index_of(st, '/w-pin')}")
    c.need("/w-pin is pinned in Work", st.get("action", {}).get("pinned") is True, st)
    st = s.state(hw, f"?switch={personal}")
    c.need("switching to Personal reports success", st["action"]["switched"] is True, st)

    load(h0, "/p1")
    load(h0, "/p-pin")
    st = s.state(h0)
    st = s.state(h0, f"?pin={index_of(st, '/p-pin')}")
    c.need("/p-pin is pinned in Personal", st.get("action", {}).get("pinned") is True, st)
    s.go(h0, site + "/p-active")              # h0 is the active tab from here on


def shut_down_driver(base, driver_proc):
    """Ends chromedriver through /shutdown. Browsers started detached stay
    up; chromedriver's DevTools connection to them, and with it every
    attachment it made, ends with its process."""
    try:
        urllib.request.urlopen(urllib.request.Request(f"{base}/shutdown", method="POST"),
                               timeout=30).read()
    except (urllib.error.URLError, OSError):
        pass            # it may go before it has answered
    try:
        driver_proc.wait(timeout=30)
    except subprocess.TimeoutExpired:
        raise RuntimeError("chromedriver did not shut down") from None


def active_tab_address(profile, site):
    """The DevTools address of the page that set_up left on /p-active. The
    list comes over plain HTTP and attaches DevTools to nothing."""
    port = int((profile / "DevToolsActivePort").read_text().splitlines()[0])
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=30) as resp:
        targets = json.loads(resp.read())
    found = [t for t in targets if t.get("type") == "page" and t.get("url") == site + "/p-active"]
    if len(found) != 1:
        raise RuntimeError(f"expected one page on /p-active, found {len(found)}")
    return found[0]["webSocketDebuggerUrl"]


def read_state(address):
    """Loads the debug page in the active Personal tab and returns its JSON.
    DevTools is attached to that one tab for the length of this call."""
    devtools = DevTools(address)
    try:
        # A mark on the document that is there now tells it from the new one.
        devtools.command("Runtime.evaluate", {"expression": "window.ltOld = 1"})
        result = devtools.command("Page.navigate", {"url": INTERNALS})
        if result.get("errorText"):
            raise RuntimeError(f"the debug page did not load: {result['errorText']}")
        for _ in range(80):
            value = devtools.command("Runtime.evaluate", {
                "expression": "window.ltOld === undefined && document.readyState === 'complete'"
                              " ? document.body.innerText : ''",
                "returnByValue": True})["result"].get("value")
            if value:
                return json.loads(value)
            time.sleep(0.25)
        raise RuntimeError("the debug page did not load")
    finally:
        devtools.close()


class Reading:
    """One reading of the debug page, with the tabs under test looked up."""

    def __init__(self, st, site):
        self.st = st
        self.tabs = st["window"]["tabs"]
        self.personal, self.work = space(st, "Personal"), space(st, "Work")
        by_url = {}
        for t in self.tabs:
            by_url.setdefault(t["url"], []).append(t)
        missing = [p for p in ("/w1", "/w-pin", "/p1", "/p-pin") if len(by_url.get(site + p, [])) != 1]
        if missing or self.personal is None or self.work is None:
            raise RuntimeError(f"the layout is gone: {missing} in {st}")
        self.w1, self.w_pin, self.p1, self.p_pin = (
            by_url[site + p][0] for p in ("/w1", "/w-pin", "/p1", "/p-pin"))
        self.active = [t for t in self.tabs if t["active"]]

    def has_discarded(self):
        return all(isinstance(t.get("discarded"), bool) for t in self.tabs)


def check_before(c, name, r, site, keep_awake):
    st, pgroup, wgroup = r.st, r.personal["group"], r.work["group"]
    c.check(f"{name}: Personal is shown, in focus mode",
            st["window"]["active_space"] == r.personal["id"] and pgroup != ""
            and st["window"]["focused_group"] == pgroup, st["window"])
    c.check(f"{name}: /w1 and /w-pin are ordinary tabs of the hidden Work",
            wgroup not in ("", pgroup) and r.w1["group"] == wgroup and r.w_pin["group"] == wgroup
            and not r.w1["pinned"] and not r.w_pin["pinned"], (r.w1, r.w_pin))
    c.check(f"{name}: /p1 is an ordinary tab of Personal, /p-pin is pinned",
            r.p1["group"] == pgroup and not r.p1["pinned"] and r.p_pin["pinned"] is True
            and [t["url"] for t in r.tabs if t["pinned"]] == [site + "/p-pin"], (r.p1, r.p_pin))
    c.check(f"{name}: the active tab is the debug page, in Personal",
            len(r.active) == 1 and r.active[0]["url"].startswith(INTERNALS)
            and r.active[0]["group"] == pgroup, r.active)
    marked = [t["url"] for t in r.tabs if t.get("auto_discardable") is not True]
    if keep_awake:
        c.check(f"{name}: the preference is on and only /w-pin is marked never-sleep",
                st.get("keep_pinned_tabs_awake") is True and marked == [site + "/w-pin"]
                and r.w_pin.get("auto_discardable") is False, marked)
    else:
        c.check(f"{name}: the preference is off and no tab is marked never-sleep",
                st.get("keep_pinned_tabs_awake") is False and marked == [], marked)
    if not r.has_discarded():
        raise RuntimeError("the debug page reports no `discarded` for its tabs: "
                           "this build cannot run the test")
    c.check(f"{name}: no tab is asleep before the wait",
            not any(t["discarded"] for t in r.tabs), [t["url"] for t in r.tabs if t["discarded"]])


def check_after(c, name, r, keep_awake):
    if not r.has_discarded():
        raise RuntimeError("the debug page reports no `discarded` for its tabs")
    if keep_awake:
        c.check(f"{name}: /w-pin, pinned in the hidden Work, is awake", r.w_pin["discarded"] is False, r.w_pin)
        c.check(f"{name}: /w-pin is still marked never-sleep",
                r.w_pin.get("auto_discardable") is False, r.w_pin)
        c.check(f"{name}: /w1, an ordinary tab of the hidden Work, is asleep",
                r.w1["discarded"] is True, r.w1)
        return
    c.check(f"{name}: /w1, an ordinary tab of the hidden Work, is asleep", r.w1["discarded"] is True, r.w1)
    c.check(f"{name}: /w-pin, pinned in the hidden Work, is asleep like an ordinary tab",
            r.w_pin["discarded"] is True and not r.w_pin["pinned"], r.w_pin)
    c.check(f"{name}: /p1, an ordinary background tab of Personal, is asleep",
            r.p1["discarded"] is True, r.p1)
    c.check(f"{name}: /p-pin, pinned in the Space that is shown, is awake",
            r.p_pin["discarded"] is False and r.p_pin["pinned"] is True, r.p_pin)
    c.check(f"{name}: the active tab is awake",
            len(r.active) == 1 and r.active[0]["url"].startswith(INTERNALS)
            and r.active[0]["discarded"] is False, r.active)


def wait(seconds, profiles):
    """Waits on a clock that, like the browser's sleep timer, stands still
    while the Mac sleeps."""
    print(f"-- waiting {seconds} s, until about "
          f"{time.strftime('%H:%M:%S', time.localtime(time.time() + seconds))}", flush=True)
    end = time.monotonic() + seconds
    while True:
        left = end - time.monotonic()
        if left <= 0:
            break
        time.sleep(min(left, 10))
        for profile in profiles:
            if browser_pid(profile) is None:
                raise RuntimeError(f"the browser on {profile.name} went away during the wait")


def _raise_interrupt(signum, frame):
    raise KeyboardInterrupt


def main(argv):
    if len(argv) not in (3, 4):
        print(__doc__, file=sys.stderr)
        return 2
    seconds = DEFAULT_WAIT
    if len(argv) == 4:
        if not argv[3].isdigit():
            print(f"sleeping: the wait must be a number of seconds, not {argv[3]!r}", file=sys.stderr)
            return 2
        seconds = int(argv[3])
    app, driver = (pathlib.Path(p).resolve() for p in argv[1:3])
    with open(app / "Contents" / "Info.plist", "rb") as f:
        binary = app / "Contents" / "MacOS" / plistlib.load(f)["CFBundleExecutable"]
    if subprocess.run(["pgrep", "-f", f"{app}/Contents/"], stdout=subprocess.DEVNULL).returncode == 0:
        print(f"sleeping: {app} is already running; quit it first", file=sys.stderr)
        return 2

    signal.signal(signal.SIGTERM, _raise_interrupt)  # still clean up on kill
    work = pathlib.Path(tempfile.mkdtemp(prefix="browserlt-sleeping-"))
    runs = (("A", work / "profileA", False), ("B", work / "profileB", True))
    profiles = [profile for _, profile, _ in runs]
    driver_proc = None
    server = None
    c = Checks()
    try:
        port = free_port()

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                # No icon: an icon that arrives in the background keeps a tab awake.
                found = self.path != "/favicon.ico"
                body = f"<!doctype html><title>{self.path}</title><p>{self.path}</p>".encode()
                self.send_response(200 if found else 404)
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

        try:
            for name, profile, keep_awake in runs:
                print(f"-- run {name}: layout" + (f" (preferences {{{AWAKE_PREF!r}: True}})"
                                                  if keep_awake else ""), flush=True)
                s = Session(base, binary, profile, (), {AWAKE_PREF: True} if keep_awake else None)
                set_up(c, s, site, keep_awake)
        except Failed:
            print(f"sleeping: FAIL ({c.failed} checks), not waiting")
            return 1

        # From here on nothing is attached to the browsers but, briefly and
        # to one tab each, read_state().
        shut_down_driver(base, driver_proc)
        for name, profile, _ in runs:
            if browser_pid(profile) is None:
                raise RuntimeError(f"the browser of run {name} did not outlive chromedriver")
        addresses = {name: active_tab_address(profile, site) for name, profile, _ in runs}

        print("-- before the wait", flush=True)
        for name, _, keep_awake in runs:
            check_before(c, name, Reading(read_state(addresses[name]), site), site, keep_awake)
        if c.failed:
            print(f"sleeping: FAIL ({c.failed} checks), not waiting")
            return 1

        wait(seconds, profiles)

        print("-- after the wait", flush=True)
        for name, _, keep_awake in runs:
            check_after(c, name, Reading(read_state(addresses[name]), site), keep_awake)
        print(f"sleeping: {'PASS' if not c.failed else f'FAIL ({c.failed} checks)'}")
        return 0 if not c.failed else 1
    except KeyboardInterrupt:
        print("sleeping: interrupted", file=sys.stderr)
        return 130
    except Exception as e:  # the test itself failed to run
        print(f"sleeping: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    finally:
        if driver_proc is not None and driver_proc.poll() is None:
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
