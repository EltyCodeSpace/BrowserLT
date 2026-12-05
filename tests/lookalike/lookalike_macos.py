# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Checks the Cyrillic lookalike warning in a running browser (plan
2026-12-01-lookalike-warning, Task 6).

The browser is started directly (not by chromedriver) with a temporary
profile, in Dutch for this process only (-AppleLanguages "(nl)", never a
`defaults` write), with --remote-debugging-port, and chromedriver attaches to
it. -AppleLanguages "(nl)" also opens a tab for the address "(nl)"; the test
closes it. Every host name is sent to one local server with
--host-resolver-rules="MAP * 127.0.0.1:<port>", so the test loads
http://xn--pple-43d.com:<port>/ and the like without touching the network.
(The port is in every address: without it the browser first tries https,
and that would be mapped to the http server too.) The
server logs the host and path of every request it gets. Preferences are read
from chrome://prefs-internals, the mode is set through the radio group in
chrome://settings/ltBrowser, and allowed sites are removed there with their
.lt-lookalike-remove button. The warning page's buttons are found by id:
#primary-button (the safe way out) and #proceed-button ("Toch doorgaan").

Hosts: аpple.com = xn--pple-43d.com and аррӏе.com = xn--80ak6aa92e.com (both
warn with the suggestion apple.com), ѕсоре.com = xn--e1argc3h.com (warns in
the default mode without a top-domain match: the variant without a
suggestion, see WarnsWithoutSuggestionWhenNoTopDomainMatches in
lookalike_unittest.cc), пример.рф = xn--e1afmkfd.xn--p1ai (all Cyrillic, no
lookalike letter mix: loads in the default mode, warns in "Elke Cyrillische
letter").

Run 1, fresh profile, a normal window:
  - example.com, пример.рф and ѕсоре.ru (xn--e1argc3h.ru) load; аpple.com and аррӏе.com warn with the
    suggestion apple.com; ѕсоре.com warns without a suggestion. While a
    warning is shown the server has had no request for that host.
  - The safe button of the variant without a suggestion goes back to the
    page before and stays there.
  - "Toch doorgaan" loads the page and stores the host with its Unicode form
    in browserlt.lookalike_warning.allowed_sites; the next visit loads
    without a warning.
  - Removing the host in Settings makes the next visit warn again, without a
    restart.
  - Mode "Nooit": аpple.com loads. Mode "Elke Cyrillische letter": пример.рф
    warns ("Dit adres gebruikt Cyrillische letters"). Back to the default
    mode: пример.рф loads.
  - example.com/r answers 302 to аpple.com/landed: a warning before any
    request to аpple.com; "Toch doorgaan" asks for example.com/r again and
    lands on аpple.com/landed.
  - Reloading a warning warns again. The same for a redirect's warning, and
    "Toch doorgaan" after that reload still starts at example.com/r.
  - Control: a plain page comes back from the back/forward cache on Back.
    Going back to an аpple.com entry after the host was removed in Settings
    warns again (not restored from that cache), and its safe button
    ("Naar apple.com") goes to https://apple.com/ and stays there (an error
    page here: the local server speaks only http).
  - A lookalike that redirects to the real site it imitates
    (аpple.com/r -> apple.com) warns at its first hop, before any request.
  - A link on a page (example.com/link, clicked by script: a navigation the
    page starts) to ѕсоре.com warns before any request; "Toch doorgaan"
    lands on the link's target, and the page with the link is not asked for
    again.
  - Forward to a ѕсоре.com entry after the host was removed in Settings
    warns again (the page is not restored from the back/forward cache).
  - Client-side redirects to аpple.com: a page with
    <meta http-equiv=refresh content="0;url=..."> (example.com/meta) and one
    that runs location.replace(...) while it loads (example.com/js). Both
    warn before any request to аpple.com. For a client-side redirect the
    navigation's redirect chain starts at the redirecting page, so "Toch
    doorgaan" asks for that page again (a second request), and the user
    reaches аpple.com only because that page redirects a second time.
    example.com/meta-once redirects only the first time it is asked for:
    after "Toch doorgaan" the tab stays on that page and аpple.com is never
    asked for (pinned, as the current behaviour; see the final fix report
    of 2026-12-02).
  - After the browser quit, the host removed last is not in the preference
    file, and аррӏе.com, allowed by "Toch doorgaan" in this run, still is
    (allowed sites survive a restart).

Run 2, fresh profile, --incognito, plus a normal window made through DevTools:
  - In incognito "Toch doorgaan" allows аpple.com there: the next visit
    loads. The normal profile's preference does not have the host, and
    аpple.com still warns in the normal window.
  - The incognito window is closed. A new incognito window (the executable
    started a second time with --incognito and the URL: it hands both to the
    running browser) is a new browser context, and аpple.com warns there
    again.
  - After the browser quit, the preference file does not have the host.

Not covered: what the warning looks like, real key presses and clicks (the
buttons and the link are clicked by script); DNS and preconnect before the
choice (no_network_macos.py checks those with a net log, also with
"Preload pages" on).

Usage: lookalike_macos.py [<app bundle> [<chromedriver>]]
Defaults: $LT_APP, else build/LT Browser-test.app; $LT_CHROMEDRIVER, else
third_party/ungoogled-chromium-macos/build/src/out/Default/chromedriver.

Exit 0 when every check passed, 1 when one failed, 2 when the test could not
run (the app is already running, the browser or chromedriver did not start, a
page did not answer).
"""

import base64
import html
import http.server
import json
import os
import pathlib
import plistlib
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "spaces"))
sys.path.insert(0, str(ROOT / "tests"))
from lt_test_env import (extra_browser_args, headless,  # noqa: E402
                         start_page_args)
from spaces_macos import (Checks, Failed, Session, call, free_port,  # noqa: E402
                          wait_for_exit)

APPLE = "xn--pple-43d.com"            # аpple.com
APPLE_U = "аpple.com"
APPLE_WS = "xn--80ak6aa92e.com"       # аррӏе.com
APPLE_WS_U = "\u0430\u0440\u0440\u04cf\u0435.com"
SCOPE = "xn--e1argc3h.com"            # ѕсоре.com
SCOPE_U = "\u0455\u0441\u043e\u0440\u0435.com"
SCOPE_RU = "xn--e1argc3h.ru"         # ѕсоре.ru: loads in the default mode (spec table)
PRIMER = "xn--e1afmkfd.xn--p1ai"      # пример.рф
EXAMPLE = "example.com"
REAL = "apple.com"

SITES = "allowed_sites"
SETTINGS = "chrome://settings/ltBrowser"
PREFS = "chrome://prefs-internals/"

H1_SUGGEST = "Bedoelde je apple.com?"
H1_ALL_CYRILLIC = "Dit adres gebruikt Cyrillische letters"
PROCEED_TEXT = "Toch doorgaan"
SAFE_SUGGEST = "Naar apple.com"

# Finds elements through open shadow roots (Settings is built of them).
DEEP = """
function deep(root, sel) {
  const r = root.querySelector(sel);
  if (r) return r;
  for (const el of root.querySelectorAll('*')) {
    if (el.shadowRoot) { const f = deep(el.shadowRoot, sel); if (f) return f; }
  }
  return null;
}
"""

# The LT Browser section, where the lookalike block lives (patch 0021).
LT_ROOT = """
function ltRoot() {
  const index = deep(document, 'settings-lt-page-index');
  return index && index.shadowRoot ? index.shadowRoot : null;
}
"""

LOG = []            # (host, path) of every request, in order
LOG_LOCK = threading.Lock()
ONCE_SEEN = set()   # paths of /meta-once already answered with the redirect


PORT = [0]     # the server's port, set in main()


def u(host, path="/"):
    # With the port in the address the browser does not try https first (an
    # upgrade to port 443 would also be mapped to the server and fail).
    return f"http://{host}:{PORT[0]}{path}"


def requests(host, since=0, favicons=True):
    """Paths asked of `host` since log entry `since`. With favicons=False
    the favicon is left out: after a page loads the browser asks for it on
    its own. Checks that a warned host got nothing keep it in."""
    with LOG_LOCK:
        return [p for h, p in LOG[since:]
                if h == host and (favicons or p != "/favicon.ico")]


def mark():
    with LOG_LOCK:
        return len(LOG)


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        host = (self.headers.get("Host") or "").split(":")[0].lower()
        with LOG_LOCK:
            LOG.append((host, self.path))
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/r":
            to = dict(urllib.parse.parse_qsl(parsed.query))["to"]
            self.send_response(302)
            self.send_header("Location", to)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        # Pages that send the browser on from the page itself. Their titles do
        # not start with "served ", so settle() waits past them.
        if parsed.path in ("/link", "/meta", "/js", "/meta-once"):
            to = dict(urllib.parse.parse_qsl(parsed.query))["to"]
            attr = html.escape(to, quote=True)
            once_done = False
            if parsed.path == "/meta-once":
                with LOG_LOCK:
                    once_done = self.path in ONCE_SEEN
                    ONCE_SEEN.add(self.path)
            if parsed.path == "/link":
                body = (f"<!doctype html><title>served {host}{parsed.path}</title>"
                        f"<p><a id=go href=\"{attr}\">go</a></p>")
            elif parsed.path == "/js":
                body = (f"<!doctype html><title>shim {host}{parsed.path}</title>"
                        f"<script>location.replace({json.dumps(to)});</script>")
            elif once_done:
                body = f"<!doctype html><title>served {host}{parsed.path}</title><p>no redirect</p>"
            else:
                body = (f"<!doctype html><meta http-equiv=refresh content=\"0;url={attr}\">"
                        f"<title>shim {host}{parsed.path}</title>")
            body = body.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        # pageshow tells whether the page came back from the back/forward
        # cache. "?ns" pages are sent with no-store, which keeps them out of
        # that cache.
        body = (f"<!doctype html><title>served {host}{parsed.path}</title>"
                f"<p>{host}{parsed.path}</p><script>addEventListener('pageshow',"
                f" e => {{ window.__ltPersisted = e.persisted; }});</script>").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        if "ns" in urllib.parse.parse_qs(parsed.query, keep_blank_values=True):
            self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


class BrowserCdp:
    """A DevTools connection to the browser itself, not to a tab (chromedriver's
    only reaches tabs, and Target.createBrowserContext is refused there). Browser
    contexts made here live as long as it stays open. Headless only: there
    --incognito cannot give a private window next to a normal one, and a second
    start of the executable does not hand over to the running browser. A bare
    WebSocket client, as no library for it is installed."""

    def __init__(self, port):
        info = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=5))
        path = urllib.parse.urlsplit(info["webSocketDebuggerUrl"]).path
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=30)
        self.sock.sendall((f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                           "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                           f"Sec-WebSocket-Key: {base64.b64encode(os.urandom(16)).decode()}\r\n"
                           "Sec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while not head.endswith(b"\r\n\r\n"):
            head += self.sock.recv(1)
        if b" 101 " not in head.split(b"\r\n")[0]:
            raise RuntimeError(f"no WebSocket on the browser's DevTools port: {head!r}")
        self.last_id = 0

    def read(self, n):
        data = b""
        while len(data) < n:
            part = self.sock.recv(n - len(data))
            if not part:
                raise RuntimeError("the browser's DevTools connection closed")
            data += part
        return data

    def call(self, method, params=None):
        self.last_id += 1
        body = json.dumps({"id": self.last_id, "method": method, "params": params or {}}).encode()
        mask = os.urandom(4)
        size = len(body)
        length = bytes([0x80 | size]) if size < 126 else bytes([0x80 | 126]) + struct.pack(">H", size)
        self.sock.sendall(b"\x81" + length + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(body)))
        message = b""
        while True:                      # the answer, after any events
            first, second = self.read(2)
            size = second & 0x7f
            if size == 126:
                size = struct.unpack(">H", self.read(2))[0]
            elif size == 127:
                size = struct.unpack(">Q", self.read(8))[0]
            message += self.read(size)
            if not first & 0x80:         # more fragments follow
                continue
            answer, message = json.loads(message), b""
            if answer.get("id") == self.last_id:
                if "error" in answer:
                    raise RuntimeError(f"{method}: {answer['error']}")
                return answer["result"]

    def close(self):
        self.sock.close()


class Browser:
    """One browser started from its executable, with chromedriver attached."""

    def __init__(self, base, binary, profile, port, extra=()):
        self.binary = binary
        self.profile = profile
        self.port = port
        dport = self.dport = free_port()
        subprocess.Popen([str(binary), f"--user-data-dir={profile}", "--use-mock-keychain",
                          "--no-first-run", f"--remote-debugging-port={dport}",
                          f"--host-resolver-rules=MAP * 127.0.0.1:{port}",
                          "--disable-backgrounding-occluded-windows",
                          "--disable-renderer-backgrounding",
                          *extra, *extra_browser_args(), *start_page_args(), "-AppleLanguages", "(nl)"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(120):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{dport}/json/version", timeout=2).read()
                break
            except OSError:
                time.sleep(0.5)
        else:
            raise RuntimeError("the browser did not open its DevTools port")
        time.sleep(2)
        self.s = Session(base, binary, profile, attach=dport)
        self.url = self.s.url
        # The about:blank tab is where pages load. The tab for "(nl)" goes:
        # wait until it is there, close it, then talk to the blank tab.
        self.token = 0
        self.main = None
        for _ in range(40):
            tabs = self.targets()
            blank = [t["targetId"] for t in tabs if t["url"] == "about:blank"]
            stray = [t["targetId"] for t in tabs if "(nl)" in t["url"]]
            if stray and not blank and headless():
                self.cdp("Target.createTarget", {"url": "about:blank"})
                continue
            if blank and stray:
                break
            time.sleep(0.25)
        if not blank:
            raise RuntimeError(f"no about:blank tab: {tabs}")
        self.main = blank[0]
        self.use(self.main)
        for tid in stray:
            self.cdp("Target.closeTarget", {"targetId": tid})

    # --- chromedriver and DevTools
    def use(self, handle):
        self.s.use(handle)
        self.current = handle

    def cdp(self, command, params=None):
        return call("POST", f"{self.url}/goog/cdp/execute",
                    {"cmd": command, "params": params or {}})

    def targets(self):
        return [t for t in self.cdp("Target.getTargets")["targetInfos"] if t["type"] == "page"]

    def js(self, source, *args):
        return call("POST", f"{self.url}/execute/sync", {"script": source, "args": list(args)})

    def try_js(self, source, *args):
        try:
            return self.js(source, *args)
        except RuntimeError:
            return None

    def open_tab(self, url, context=None, new_window=False):
        params = {"url": url}
        if context:
            params["browserContextId"] = context
        if new_window:
            params["newWindow"] = True
        tid = self.cdp("Target.createTarget", params)["targetId"]
        for _ in range(40):
            if tid in self.s.handles():
                break
            time.sleep(0.25)
        return tid

    def context(self, handle):
        for t in self.targets():
            if t["targetId"] == handle:
                return t.get("browserContextId")
        return None

    # --- pages
    def look(self):
        """The page in the current tab: whether it is the warning, its texts,
        its title, and the URL of the current history entry."""
        st = self.try_js("""
          const q = s => document.querySelector(s);
          const shown = e => !!e && !e.classList.contains('hidden') &&
                             getComputedStyle(e).display !== 'none';
          return {ready: document.readyState,
                  old: window.__ltMark !== undefined && window.__ltMark === arguments[0],
                  persisted: window.__ltPersisted === undefined ? null : window.__ltPersisted,
                  warn: !!(document.body && document.body.classList.contains('lookalike-url')),
                  title: document.title,
                  h1: q('#main-message h1') ? q('#main-message h1').innerText.trim() : null,
                  suggestion: shown(q('#dont-proceed-link')),
                  primary: shown(q('#primary-button')) ? q('#primary-button').innerText.trim() : null,
                  proceed: shown(q('#proceed-button')) ? q('#proceed-button').innerText.trim() : null};""",
                         self.token)
        if st is None:
            return None
        try:
            h = self.cdp("Page.getNavigationHistory")
            st["entry"] = h["entries"][h["currentIndex"]]["url"]
            st["index"] = h["currentIndex"]
        except RuntimeError:
            return None
        return st

    def settle(self, seconds=15, done=None):
        """Waits for the document that replaces the one marked by
        before_change(): loaded, and either the warning or a page from the
        server (or what `done` accepts). Returns its state; when nothing new
        came, the last state with "old" set."""
        done = done or (lambda st: st["warn"] or st["title"].startswith("served "))
        st = None
        for _ in range(seconds * 4):
            st = self.look()
            if st and not st["old"] and st["ready"] == "complete" and done(st):
                time.sleep(0.3)      # a redirect or a late replacement
                again = self.look()
                if again and not again["old"] and again == st:
                    return st
            time.sleep(0.25)
        return st or {"old": True, "ready": None, "persisted": None, "warn": None, "title": "", "h1": None,
                      "suggestion": None, "primary": None, "proceed": None, "entry": None}

    def before_change(self):
        """Marks the document that is shown with a new token. settle() then
        waits for a document without that token: a new one, or one that
        comes back from the back/forward cache with an older token."""
        self.token += 1
        self.js("window.__ltMark = arguments[0]; return 1;", self.token)

    def visit(self, url):
        self.before_change()
        self.cdp("Page.navigate", {"url": url})
        return self.settle()

    def reload(self):
        self.before_change()
        self.cdp("Page.reload", {})
        return self.settle()

    def back(self):
        h = self.cdp("Page.getNavigationHistory")
        entry = h["entries"][h["currentIndex"] - 1]
        self.before_change()
        self.cdp("Page.navigateToHistoryEntry", {"entryId": entry["id"]})
        return self.settle()

    def forward(self):
        h = self.cdp("Page.getNavigationHistory")
        entry = h["entries"][h["currentIndex"] + 1]
        self.before_change()
        self.cdp("Page.navigateToHistoryEntry", {"entryId": entry["id"]})
        return self.settle()

    def click_link(self):
        """Clicks the page's link #go by script: a navigation the page
        starts, as when a person clicks a link."""
        self.before_change()
        self.js("document.querySelector('#go').click(); return 1;")
        return self.settle()

    def press(self, button, done=None):
        """Clicks #primary-button or #proceed-button on the warning. The
        warning ignores clicks in its first moments (clickjacking guard), so
        wait a little first."""
        time.sleep(1.5)
        self.before_change()
        self.js(f"document.querySelector('#{button}').click(); return 1;")
        return self.settle(done=done)

    def stays(self, st, seconds=3):
        """The page is still `st` after a while: nothing navigates on its
        own (no loop back into the warning)."""
        time.sleep(seconds)
        now = self.look()
        return now is not None and now["entry"] == st["entry"] and now["warn"] == st["warn"] \
            and now["title"] == st["title"]

    # --- preferences and Settings
    def prefs(self, handle):
        """browserlt.lookalike_warning from chrome://prefs-internals, loaded
        in `handle`: {"mode": int, "allowed_sites": dict}."""
        self.use(handle)
        call("POST", f"{self.url}/url", {"url": PREFS})
        page = self.js("return [document.body.innerText, document.characterSet];")
        data = json.loads(page[0])
        node = data.get("browserlt", {}).get("lookalike_warning", {})
        values = {k: v.get("value") for k, v in node.items()}
        if page[1].lower() != "utf-8" and isinstance(values.get(SITES), dict):
            values[SITES] = {k: as_utf8(v) for k, v in values[SITES].items()}
        return values

    def settings_radio(self, value):
        """Clicks the mode radio button with name `value` in the Settings tab
        (current). Returns its label."""
        return self.js(DEEP + LT_ROOT + """
          const root = ltRoot();
          if (!root) return null;
          const g = deep(root, '#ltLookalikeMode');
          if (!g) return null;
          const r = [...g.querySelectorAll('controlled-radio-button')]
              .find(x => x.name === arguments[0]);
          if (!r) return null;
          r.click();
          return r.label;""", value)

    def settings_remove(self, host, seconds=10):
        """Clicks the remove button of `host` in the Settings tab (current).
        Returns the row's display text, or None when there is no row."""
        for _ in range(seconds * 4):
            shown = self.js(DEEP + LT_ROOT + """
              const root = ltRoot();
              if (!root) return null;
              const b = deep(root, '.lt-lookalike-remove[data-host="' + arguments[0] + '"]');
              if (!b) return null;
              const row = b.closest('[role=listitem]');
              const display = row && row.querySelector('.lt-lookalike-display');
              b.click();
              return display ? display.innerText.trim() : '';""", host)
            if shown is not None:
                return shown
            time.sleep(0.25)
        return None

    def quit(self):
        try:
            call("DELETE", self.url, timeout=10)
        except (RuntimeError, OSError):
            pass
        subprocess.run(["pkill", "-TERM", "-f", f"user-data-dir={self.profile}"], check=False)
        if not wait_for_exit(self.profile):
            raise RuntimeError("the browser did not quit")


def as_utf8(text):
    """chrome://prefs-internals is plain text without a charset, so the
    browser shows its UTF-8 bytes as windows-1252. This undoes that."""
    out = bytearray()
    for ch in text:
        try:
            out += ch.encode("cp1252")
        except UnicodeEncodeError:
            out.append(ord(ch))          # 0x81, 0x8d, ... pass through as is
    return out.decode("utf-8")


def disk_sites(profile):
    path = profile / "Default" / "Preferences"
    data = json.loads(path.read_text())
    return data.get("browserlt", {}).get("lookalike_warning", {}).get("allowed_sites", {})


def wait_pref(b, handle, ok, seconds=10):
    p = None
    for _ in range(seconds * 2):
        p = b.prefs(handle)
        if ok(p):
            return p
        time.sleep(0.5)
    return p


def warned(c, b, st, host, since, what, suggestion=True, h1=None):
    """The checks for a warning that is shown: it is the warning, with or
    without the suggestion, and the server had no request for `host`."""
    c.check(f"{what}: warning shown", st["warn"] is True and not st["old"], st)
    if suggestion:
        c.check(f"{what}: suggestion apple.com",
                st["suggestion"] and st["h1"] == H1_SUGGEST and st["primary"] == SAFE_SUGGEST, st)
    else:
        c.check(f"{what}: no suggestion" + (f' ("{h1}")' if h1 else ""),
                not st["suggestion"] and st["h1"] != H1_SUGGEST
                and (h1 is None or st["h1"] == h1), st)
    c.check(f"{what}: no request for {host} while warned", requests(host, since) == [],
            requests(host, since))


def loaded(c, st, host, path, what):
    c.check(what, st["warn"] is False and not st["old"]
            and st["title"] == f"served {host}{path}", st)


def run_normal(c, b):
    main = b.main
    settings = b.open_tab(SETTINGS)
    prefs_tab = b.open_tab("about:blank")
    b.use(main)

    # Defaults.
    p = b.prefs(prefs_tab)
    c.need("default mode 1, no allowed sites", p.get("mode") == 1 and not p.get(SITES), p)
    b.use(main)

    # Hosts that load and hosts that warn.
    loaded(c, b.visit(u(EXAMPLE, "/start")), EXAMPLE, "/start", "example.com loads")
    loaded(c, b.visit(u(PRIMER, "/start")), PRIMER, "/start", "пример.рф loads")
    loaded(c, b.visit(u(SCOPE_RU, "/start")), SCOPE_RU, "/start", "ѕсоре.ru loads")
    for host, name in ((APPLE, "аpple.com"), (APPLE_WS, "аррӏе.com")):
        n = mark()
        warned(c, b, b.visit(u(host, "/first")), host, n, name)
    n = mark()
    st = b.visit(u(SCOPE, "/first"))
    warned(c, b, st, SCOPE, n, "ѕсоре.com", suggestion=False)
    c.check("ѕсоре.com: proceed button reads \"Toch doorgaan\"", st["proceed"] == PROCEED_TEXT, st)

    # The safe button of the variant without a suggestion goes back.
    loaded(c, b.visit(u(EXAMPLE, "/before-scope?ns")), EXAMPLE, "/before-scope",
           "example.com/before-scope loads")
    n = mark()
    st = b.visit(u(SCOPE, "/safe"))
    c.check("ѕсоре.com/safe: warning shown", st["warn"] is True, st)
    st = b.press("primary-button")
    loaded(c, st, EXAMPLE, "/before-scope", "ѕсоре.com safe button: back on example.com/before-scope")
    c.check("ѕсоре.com safe button: stays there (no loop into the warning)", b.stays(st))
    c.check("ѕсоре.com safe button: no request for ѕсоре.com", requests(SCOPE, n) == [],
            requests(SCOPE, n))

    # "Toch doorgaan" allows the host.
    n = mark()
    st = b.visit(u(APPLE, "/go"))
    c.check("аpple.com/go: warning shown", st["warn"] is True, st)
    c.check("аpple.com/go: no request before the choice", requests(APPLE, n) == [], requests(APPLE, n))
    c.check("аpple.com/go: proceed button reads \"Toch doorgaan\"", st["proceed"] == PROCEED_TEXT, st)
    st = b.press("proceed-button")
    loaded(c, st, APPLE, "/go", "Toch doorgaan: аpple.com/go loads")
    c.check("Toch doorgaan: the server got аpple.com/go", requests(APPLE, n, favicons=False) == ["/go"],
            requests(APPLE, n))
    p = wait_pref(b, prefs_tab, lambda p: APPLE in (p.get(SITES) or {}))
    c.check("Toch doorgaan: allowed_sites has xn--pple-43d.com -> аpple.com",
            p.get(SITES) == {APPLE: APPLE_U}, p)
    b.use(main)
    loaded(c, b.visit(u(APPLE, "/again")), APPLE, "/again", "allowed аpple.com: next visit loads")

    # Removing it in Settings applies to the next navigation.
    b.use(settings)
    shown = b.settings_remove(APPLE)
    c.check("Settings lists аpple.com and its remove button is clicked", shown == APPLE_U, shown)
    p = wait_pref(b, prefs_tab, lambda p: APPLE not in (p.get(SITES) or {}))
    c.check("after removal: allowed_sites is empty", p.get(SITES) == {}, p)
    b.use(main)
    n = mark()
    warned(c, b, b.visit(u(APPLE, "/removed")), APPLE, n, "removed аpple.com (no restart)")

    # Modes, set through the Settings radio group.
    b.use(settings)
    label = b.settings_radio("0")
    c.check('mode radio "Nooit" clicked', label == "Nooit", label)
    p = wait_pref(b, prefs_tab, lambda p: p.get("mode") == 0)
    c.check("mode pref is 0", p.get("mode") == 0, p)
    b.use(main)
    loaded(c, b.visit(u(APPLE, "/never")), APPLE, "/never", 'mode "Nooit": аpple.com loads')
    loaded(c, b.visit(u(APPLE_WS, "/never")), APPLE_WS, "/never", 'mode "Nooit": аррӏе.com loads')
    b.use(settings)
    label = b.settings_radio("2")
    c.check('mode radio "Elke Cyrillische letter" clicked', label == "Elke Cyrillische letter", label)
    p = wait_pref(b, prefs_tab, lambda p: p.get("mode") == 2)
    c.check("mode pref is 2", p.get("mode") == 2, p)
    b.use(main)
    n = mark()
    warned(c, b, b.visit(u(PRIMER, "/every")), PRIMER, n, 'mode "Elke Cyrillische letter": пример.рф',
           suggestion=False, h1=H1_ALL_CYRILLIC)
    b.use(settings)
    label = b.settings_radio("1")
    p = wait_pref(b, prefs_tab, lambda p: p.get("mode") == 1)
    c.check("mode radio 1 clicked, mode pref is 1", p.get("mode") == 1, (label, p))
    b.use(main)
    loaded(c, b.visit(u(PRIMER, "/default")), PRIMER, "/default", "default mode again: пример.рф loads")

    # A normal site that redirects to a lookalike.
    target = u(APPLE, "/landed")
    start = u(EXAMPLE, "/r?to=" + urllib.parse.quote(target, safe=""))
    n = mark()
    st = b.visit(start)
    c.check("redirect example.com/r -> аpple.com: warning shown", st["warn"] is True, st)
    c.check("redirect: example.com/r was requested once", len(requests(EXAMPLE, n)) == 1,
            requests(EXAMPLE, n))
    c.check("redirect: no request for аpple.com before the choice", requests(APPLE, n) == [],
            requests(APPLE, n))
    st = b.press("proceed-button")
    loaded(c, st, APPLE, "/landed", "redirect, Toch doorgaan: lands on аpple.com/landed")
    c.check("redirect, Toch doorgaan: the chain starts again at example.com/r",
            len(requests(EXAMPLE, n)) == 2
            and requests(APPLE, n, favicons=False) == ["/landed"],
            {"example.com": requests(EXAMPLE, n), APPLE: requests(APPLE, n)})

    # Reload of a warning.
    n = mark()
    st = b.visit(u(APPLE_WS, "/reload"))
    c.check("аррӏе.com/reload: warning shown", st["warn"] is True, st)
    st = b.reload()
    c.check("reloading the warning warns again", st["warn"] is True and not st["old"], st)
    c.check("reloading the warning: no request for аррӏе.com", requests(APPLE_WS, n) == [],
            requests(APPLE_WS, n))

    # Reload of a redirect's warning, then "Toch doorgaan": the chain still
    # starts again at its first URL.
    start = u(EXAMPLE, "/r?to=" + urllib.parse.quote(u(APPLE_WS, "/landed2"), safe=""))
    n = mark()
    st = b.visit(start)
    c.check("redirect example.com/r -> аррӏе.com: warning shown", st["warn"] is True, st)
    st = b.reload()
    c.check("reloading the redirect's warning warns again", st["warn"] is True and not st["old"], st)
    c.check("reloading the redirect's warning: no request for аррӏе.com",
            requests(APPLE_WS, n) == [], requests(APPLE_WS, n))
    clicked = mark()
    st = b.press("proceed-button")
    loaded(c, st, APPLE_WS, "/landed2", "after the reload, Toch doorgaan: lands on аррӏе.com/landed2")
    c.check("after the reload, Toch doorgaan: the chain starts again at example.com/r",
            requests(EXAMPLE, clicked) == [start[len(u(EXAMPLE, "")):]]
            and requests(APPLE_WS, clicked, favicons=False) == ["/landed2"],
            {"example.com": requests(EXAMPLE, clicked), APPLE_WS: requests(APPLE_WS, clicked)})

    # The back/forward cache is live in this harness: a plain page comes
    # back from it. (Otherwise the Back check below would prove nothing.)
    loaded(c, b.visit(u(EXAMPLE, "/cache-a")), EXAMPLE, "/cache-a", "example.com/cache-a loads")
    loaded(c, b.visit(u(EXAMPLE, "/cache-b")), EXAMPLE, "/cache-b", "example.com/cache-b loads")
    n = mark()
    st = b.back()
    c.check("control: Back to example.com/cache-a comes from the back/forward cache",
            st["persisted"] is True and st["title"] == f"served {EXAMPLE}/cache-a"
            and requests(EXAMPLE, n) == [], (st, requests(EXAMPLE, n)))

    # History: back to an entry of a host that is no longer allowed. The
    # pages are cacheable like the control's.
    loaded(c, b.visit(u(APPLE, "/history")), APPLE, "/history",
           "аpple.com/history loads (allowed by the redirect's Toch doorgaan)")
    loaded(c, b.visit(u(EXAMPLE, "/after-history")), EXAMPLE, "/after-history",
           "example.com/after-history loads")
    b.use(settings)
    shown = b.settings_remove(APPLE)
    p = wait_pref(b, prefs_tab, lambda p: APPLE not in (p.get(SITES) or {}))
    c.check("аpple.com removed in Settings again (аррӏе.com stays allowed)",
            shown == APPLE_U and p.get(SITES) == {APPLE_WS: APPLE_WS_U}, (shown, p))
    b.use(main)
    n = mark()
    st = b.back()
    c.check("Back to аpple.com/history: entry is that page, not restored from the cache",
            st["entry"] == u(APPLE, "/history") and st["persisted"] is not True, st)
    warned(c, b, st, APPLE, n, "Back to removed аpple.com")
    # The suggestion is https://apple.com/: the local server speaks only
    # http, so that lands on an error page for apple.com. What counts is
    # where the tab went and that it stays there.
    st = b.press("primary-button",
                 done=lambda st: st["warn"] or urllib.parse.urlparse(st["entry"]).hostname == REAL)
    c.check('"Naar apple.com": leaves the warning for apple.com',
            st["warn"] is False and not st["old"]
            and urllib.parse.urlparse(st["entry"]).hostname == REAL, st)
    c.check('"Naar apple.com": stays there (no loop into the warning)', b.stays(st))
    c.check('"Naar apple.com": no request for аpple.com', requests(APPLE, n) == [], requests(APPLE, n))
    run_more(c, b, settings, prefs_tab)


def remove_allowed(c, b, settings, prefs_tab, host, display, what):
    """Removes `host` in Settings; afterwards only аррӏе.com is allowed."""
    b.use(settings)
    shown = b.settings_remove(host)
    p = wait_pref(b, prefs_tab, lambda p: host not in (p.get(SITES) or {}))
    c.check(f"{what}: {host} removed in Settings, only аррӏе.com left allowed",
            shown == display and p.get(SITES) == {APPLE_WS: APPLE_WS_U}, (shown, p))
    b.use(b.main)


def run_more(c, b, settings, prefs_tab):
    """Final review 2026-12-02 (I2, Minor 2). On entry only аррӏе.com is
    allowed; so it is on exit."""
    main = b.main
    p = b.prefs(prefs_tab)
    c.need("before the link and client-redirect checks: only аррӏе.com allowed",
           p.get(SITES) == {APPLE_WS: APPLE_WS_U}, p)
    b.use(main)

    # A lookalike that redirects to the real site still warns: its first hop
    # is a request to the lookalike.
    n = mark()
    st = b.visit(u(APPLE, "/r?to=" + urllib.parse.quote(u(REAL, "/"), safe="")))
    warned(c, b, st, APPLE, n, "аpple.com/r -> apple.com")
    c.check("аpple.com/r -> apple.com: no request for apple.com either", requests(REAL, n) == [],
            requests(REAL, n))

    # A link on a page, clicked: a navigation the page starts.
    target = u(SCOPE, "/linked")
    link = "/link?to=" + urllib.parse.quote(target, safe="")
    n = mark()
    loaded(c, b.visit(u(EXAMPLE, link)), EXAMPLE, "/link", "example.com/link loads")
    st = b.click_link()
    warned(c, b, st, SCOPE, n, "link to ѕсоре.com", suggestion=False)
    c.check("link to ѕсоре.com: the warning's entry is the link's target", st["entry"] == target, st)
    st = b.press("proceed-button")
    loaded(c, st, SCOPE, "/linked", "link, Toch doorgaan: lands on ѕсоре.com/linked")
    c.check("link, Toch doorgaan: ѕсоре.com/linked asked for once, the page with the link not again",
            requests(SCOPE, n, favicons=False) == ["/linked"] and requests(EXAMPLE, n, favicons=False) == [link],
            {SCOPE: requests(SCOPE, n), EXAMPLE: requests(EXAMPLE, n, favicons=False)})

    # Forward to an entry of a host that is no longer allowed.
    loaded(c, b.visit(u(EXAMPLE, "/fwd-a")), EXAMPLE, "/fwd-a", "example.com/fwd-a loads")
    loaded(c, b.visit(u(SCOPE, "/fwd")), SCOPE, "/fwd", "allowed ѕсоре.com/fwd loads")
    st = b.back()
    c.check("Back to example.com/fwd-a", st["title"] == f"served {EXAMPLE}/fwd-a" and not st["warn"], st)
    remove_allowed(c, b, settings, prefs_tab, SCOPE, SCOPE_U, "forward")
    n = mark()
    st = b.forward()
    c.check("Forward to ѕсоре.com/fwd: entry is that page, not restored from the cache",
            st["entry"] == u(SCOPE, "/fwd") and st["persisted"] is not True, st)
    warned(c, b, st, SCOPE, n, "Forward to removed ѕсоре.com", suggestion=False)

    # Client-side redirects. Their redirect chain starts at the page that
    # redirects, so "Toch doorgaan" asks for that page again.
    for path, name in (("/meta", "meta refresh"), ("/js", "location.replace")):
        landed = f"/landed{path.replace('/', '-')}"
        shim = path + "?to=" + urllib.parse.quote(u(APPLE, landed), safe="")
        n = mark()
        st = b.visit(u(EXAMPLE, shim))
        warned(c, b, st, APPLE, n, f"{name} example.com{path} -> аpple.com")
        c.check(f"{name}: example.com{path} asked for once before the choice",
                requests(EXAMPLE, n, favicons=False) == [shim], requests(EXAMPLE, n, favicons=False))
        st = b.press("proceed-button")
        loaded(c, st, APPLE, landed, f"{name}, Toch doorgaan: lands on аpple.com{landed}")
        c.check(f"{name}, Toch doorgaan: example.com{path} asked for again, then аpple.com{landed} once",
                requests(EXAMPLE, n, favicons=False) == [shim, shim]
                and requests(APPLE, n, favicons=False) == [landed],
                {EXAMPLE: requests(EXAMPLE, n, favicons=False), APPLE: requests(APPLE, n)})
        remove_allowed(c, b, settings, prefs_tab, APPLE, APPLE_U, name)

    # A client-side redirect that happens only once: "Toch doorgaan" asks for
    # the redirecting page again, it does not redirect this time, and the
    # tab stays there (current behaviour, pinned).
    shim = "/meta-once?to=" + urllib.parse.quote(u(APPLE, "/once"), safe="")
    n = mark()
    st = b.visit(u(EXAMPLE, shim))
    warned(c, b, st, APPLE, n, "one-shot meta refresh -> аpple.com")
    st = b.press("proceed-button")
    loaded(c, st, EXAMPLE, "/meta-once",
           "one-shot meta refresh, Toch doorgaan: the tab is on example.com/meta-once")
    c.check("one-shot meta refresh: stays there", b.stays(st))
    c.check("one-shot meta refresh: example.com/meta-once asked for twice, аpple.com never",
            requests(EXAMPLE, n, favicons=False) == [shim, shim] and requests(APPLE, n) == [],
            {EXAMPLE: requests(EXAMPLE, n, favicons=False), APPLE: requests(APPLE, n)})
    p = wait_pref(b, prefs_tab, lambda p: APPLE in (p.get(SITES) or {}))
    c.check("one-shot meta refresh: Toch doorgaan allowed аpple.com all the same",
            APPLE in (p.get(SITES) or {}), p)
    b.use(main)
    remove_allowed(c, b, settings, prefs_tab, APPLE, APPLE_U, "one-shot meta refresh")


def run_incognito(c, b, base, binary):
    if headless():
        # Headless has no window of its own for --incognito: it would make every
        # window private. So the browser is a normal one here and the private
        # window comes from a new off-the-record context.
        private = BrowserCdp(b.dport)

        def new_private_window(url):
            return b.open_tab(url, context=private.call("Target.createBrowserContext")["browserContextId"],
                              new_window=True)
        normal = b.main
        inc = new_private_window("about:blank")
    else:
        inc = b.main
        normal = b.open_tab("about:blank", new_window=True)
    inc_ctx = b.context(inc)
    normal_ctx = b.context(normal)
    c.need("incognito and normal windows are separate contexts",
           inc_ctx is not None and normal_ctx is not None and inc_ctx != normal_ctx,
           (inc_ctx, normal_ctx))

    b.use(inc)
    n = mark()
    st = b.visit(u(APPLE, "/inc"))
    c.check("incognito: аpple.com warns", st["warn"] is True, st)
    c.check("incognito: no request before the choice", requests(APPLE, n) == [], requests(APPLE, n))
    st = b.press("proceed-button")
    loaded(c, st, APPLE, "/inc", "incognito, Toch doorgaan: аpple.com/inc loads")
    loaded(c, b.visit(u(APPLE, "/inc2")), APPLE, "/inc2", "incognito: next visit loads")

    p = b.prefs(normal)
    c.check("normal profile's prefs: mode 1, allowed_sites empty",
            p.get("mode") == 1 and p.get(SITES) == {}, p)
    b.use(normal)
    n = mark()
    warned(c, b, b.visit(u(APPLE, "/normal")), APPLE, n, "normal window: аpple.com")

    # Close the incognito window, then open a new one.
    for t in b.targets():
        if t.get("browserContextId") == inc_ctx:
            b.cdp("Target.closeTarget", {"targetId": t["targetId"]})
    for _ in range(40):
        if all(t.get("browserContextId") != inc_ctx for t in b.targets()):
            break
        time.sleep(0.25)
    c.need("the incognito window is closed",
           all(t.get("browserContextId") != inc_ctx for t in b.targets()))
    time.sleep(2)
    known = {t["targetId"] for t in b.targets()}
    n = mark()
    url = u(APPLE, "/new-incognito")
    if headless():
        new_private_window(url)
    else:
        subprocess.run([str(binary), f"--user-data-dir={b.profile}", "--use-mock-keychain",
                        "--no-first-run", f"--host-resolver-rules=MAP * 127.0.0.1:{PORT[0]}",
                        "--incognito", url],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
    fresh = None
    for _ in range(40):
        fresh = [t for t in b.targets() if t["targetId"] not in known]
        if fresh:
            break
        time.sleep(0.25)
    c.need("a new incognito window opened", len(fresh) == 1, fresh)
    new = fresh[0]["targetId"]
    new_ctx = fresh[0].get("browserContextId")
    c.check("the new incognito window is a new context",
            new_ctx not in (None, inc_ctx, normal_ctx), (inc_ctx, normal_ctx, new_ctx))
    for _ in range(40):
        if new in b.s.handles():
            break
        time.sleep(0.25)
    b.use(new)
    st = b.settle()
    warned(c, b, st, APPLE, n, "new incognito window: аpple.com")
    c.check("new incognito window: the entry is аpple.com/new-incognito", st.get("entry") == url, st)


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
        print(f"lookalike: no app at {app}: {e}", file=sys.stderr)
        return 2
    if not driver.exists():
        print(f"lookalike: no chromedriver at {driver}", file=sys.stderr)
        return 2
    if subprocess.run(["pgrep", "-f", f"{app}/Contents/"], stdout=subprocess.DEVNULL).returncode == 0:
        print(f"lookalike: {app} is already running; quit it first", file=sys.stderr)
        return 2
    sys.stdout.reconfigure(line_buffering=True)
    print(f"app: {app}")

    work = pathlib.Path(tempfile.mkdtemp(prefix="browserlt-lookalike-"))
    profiles = [work / f"profile{n}" for n in range(1, 3)]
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
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        port = server.server_address[1]
        PORT[0] = port

        dport = free_port()
        driver_proc = subprocess.Popen([str(driver), f"--port={dport}"],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(2)
        base = f"http://127.0.0.1:{dport}"

        print("-- run 1 (normal window)")
        b = Browser(base, binary, profiles[0], port)
        try:
            run_normal(c, b)
        except Failed:
            pass
        finally:
            b.quit()
        sites = disk_sites(profiles[0])
        c.check("run 1, after quit: preference file has no xn--pple-43d.com", APPLE not in sites, sites)
        c.check("run 1, after quit: preference file still allows xn--80ak6aa92e.com -> аррӏе.com",
                sites.get(APPLE_WS) == APPLE_WS_U, sites)

        print("-- run 2 (--incognito, plus a normal window)")
        b = Browser(base, binary, profiles[1], port, () if headless() else ("--incognito",))
        try:
            run_incognito(c, b, base, binary)
        except Failed:
            pass
        finally:
            b.quit()
        sites = disk_sites(profiles[1])
        c.check("run 2, after quit: preference file has no xn--pple-43d.com", APPLE not in sites, sites)

        print(f"lookalike: {f'PASS ({total[0]} checks)' if not c.failed else f'FAIL ({c.failed} of {total[0]} checks)'}")
        return 0 if not c.failed else 1
    except Exception as e:  # the test itself failed to run
        print(f"lookalike: could not run: {type(e).__name__}: {e}")
        print(f"lookalike: {type(e).__name__}: {e}", file=sys.stderr)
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
