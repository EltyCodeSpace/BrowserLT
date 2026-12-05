# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Checks Chrome Web Store installs (patch 0018) without any request to Google.

Usage: webstore_install_macos.py [--control] [--idle=<seconds>] [--live]
                                 [<app bundle> [<chromedriver>]]
Defaults: $LT_APP, else build/LT Browser-test.app; $LT_CHROMEDRIVER, else
third_party/ungoogled-chromium-macos/build/src/out/Default/chromedriver.

Default mode (no request reaches Google, in any of its runs):

1. Idle runs. The binary is started directly (not through chromedriver, whose
   --disable-background-networking and --disable-default-apps defaults would
   hide what is measured), with a temporary profile, --use-mock-keychain,
   --no-first-run, --log-net-log and --net-log-duration, and with
   --host-resolver-rules="MAP * ~NOTFOUND" so that a request that would go to
   Google (the update address was restored by patch 0018) stops at the
   resolver instead of leaving the machine. Such a request is still written
   to the network log (a URL request event names its URL), and this test counts
   every outbound event of the log (URL requests, and the resolver and socket
   events listed in tests/phone_home/netlog_requests.py), not only Google's.
   Limits of that detector: with MAP * ~NOTFOUND a lookup is answered by the
   rule at once, so DNS-only or preconnect activity (a lookup or a speculative
   connection no URL request belongs to) may leave no event the detector
   counts. What --control proves is that a URL request for a Google address is
   seen; it does not prove that a DNS-only lookup would be. The 60 s idle
   window is also short (patch 0008 stops the update checks the window could
   otherwise miss).
   - run 1: a fresh profile, idle for --idle seconds (default 60).
   - run 2: the same profile, started with --load-extension=<unpacked probe
     extension> (a content script on <all_urls>) and with a second extension
     that counts as a store extension: a CRX whose manifest has the real store
     update_url (https://clients2.google.com/service/update2/crx), installed
     through <profile>/External Extensions (a local file install), idle for
     --idle seconds after start-up. The unpacked one is not from the store;
     the CRX one is (InstallVerifier::IsFromStore looks at the update URL), so
     the content verifier and the updater code see a store extension.
   The one event allowed is a "trk:https://chromewebstore.9oo91eapis.qjz9zk/
   v2/items/<id>..." URL (see BLOCKED_API): with the store's update URL the
   extension is a store extension, so CWSInfoService asks for its listing at
   the store API address, which patch 0018 leaves substituted; that address is
   a "trk:" URL that TrkProtocolHandler fails at once (ERR_BLOCKED_BY_CLIENT),
   so nothing is sent.
   After each run the log must be complete (the browser closed it itself after
   the duration) and have no outbound event. After run 2 both extensions
   must be in the profile's preference files, or the run measured nothing
   (exit 2).
2. Store protections without the network, in one chromedriver browser with
   the probe extension loaded and --host-resolver-rules="MAP * 127.0.0.1:<port>"
   (every host name goes to one local HTTPS server that answers with a marker
   title "LT-STORE-TEST host=<Host header>"; the address of the store has no
   port, so the page's origin is exactly https://chromewebstore.google.com).
   The server's certificate is self-signed; the browser trusts it only through
   --ignore-certificate-errors-spki-list=<hash of that one key> (narrower than
   --ignore-certificate-errors), and only this test browser has it. No
   --apps-gallery-url (that switch has its own test path in the API features
   and would hide a missing match). For each page the test first requires the
   marker with the expected host, so a page that did not load cannot pass:
   - https://control.test/ (a made-up host): the probe's content script runs
     (dataset.ltProbe is set) and window.chrome.webstorePrivate is undefined.
     This makes the next two sound: the same probe and the same check
     work here.
   - https://chromewebstore.google.com/ and .../detail/<id>: the content
     script does not run (PermissionsData::IsRestrictedUrl, through
     extension_urls::IsWebstoreDomain, which compares with the store address
     patch 0018 restored) and chrome.webstorePrivate is an object (the
     "matches" of the webstorePrivate API feature).
   - https://chrome.google.com/webstore (old store address): the content
     script does not run.
   - https://sub.chromewebstore.google.com/: chrome.webstorePrivate is
     undefined (the API match is the exact host, not its subdomains).
   - webRequest and declarativeNetRequest (WebRequestPermissions::HideRequest
     hides requests to the store from extensions: extension_urls::
     GetNewWebstoreLaunchURL and GetWebstoreLaunchURL, which patch 0018
     restored; the second one is the old store, chrome.google.com/webstore).
     Two more unpacked extensions are loaded:
     * a webRequest probe (webRequest, host permission <all_urls>) reports
       every request it observes to the local server
       (https://lt-report.test/seen?u=<url>). It must observe
       https://control.test/ (before and after the store pages, so a listener
       that stopped cannot make the next check pass) and must not observe a
       request to the store hosts. On its own this does not tell whether
       HideRequest works: an extension's host permissions already stop at
       PermissionsData::IsRestrictedUrl for the store (it passed on a build
       without the HideRequest change).
     * a declarativeNetRequest probe (permission declarativeNetRequest only: a
       "block" rule needs no host permission, so only HideRequest keeps the
       store out of its reach) with block rules for
       https://control.test/dnr-block,
       https://chrome.google.com/webstore/dnr-block and
       https://chromewebstore.google.com/dnr-block. The control URL must be
       blocked (else the rules are not live: exit 2) and
       https://control.test/dnr-allow must load; the two store URLs must load
       (the server shows its marker), i.e. the rule never applied.
   Then the browser quits (chromedriver DELETE session) and the hosts the
   local server was asked for are listed: any Google host other than the three
   store ones is a failure (it would mean the page load made the browser ask
   for something else). That check only sees what reaches the local server,
   that is HTTPS page loads whose handshake succeeded: a plain-HTTP request,
   or a connection that failed its handshake (the server counts a request
   only after the handshake and a full HTTP request), is not counted.

--control: the detector's positive control, run 1 only, with
https://clients2.google.com/service/update2/crx given as the address to
open; the run must FAIL (exit 1), with the request in the log. It also stops at
the resolver (nothing is sent to Google). Without it a log that names nothing
could be an empty log.

--live (opt-in, contacts Google, run only with the owner's OK): opens the real
store page of uBlock Origin Lite
(https://chromewebstore.google.com/detail/ddkjiahejlhfcafbddmgiahcphecmpfh) in
a fresh profile with the real network, waits up to LIVE_PAGE_WAIT (60) seconds
for window.chrome.webstorePrivate (if Google shows its cookie consent page on
consent.google.com first, the test clicks "Reject all" once), checks it, and
clicks the page's "Add to ..." button. The build has no test-only
auto-confirm switch for the install dialog (ScopedTestDialogAutoConfirm is C++
only), so a person has to click "Add extension" once; the test waits up to
LIVE_WAIT (180) seconds for the extension's folder to appear in the profile,
then checks that chrome://extensions lists it. Written, not run by default.

Exit 0 every check passed, 1 one failed, 2 the test could not run (the app is
already running, a browser, chromedriver or openssl did not start, a page did
not show the server's marker, an extension did not install, a log is
incomplete).
"""

import base64
import http.server
import json
import os
import pathlib
import plistlib
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "spaces"))
sys.path.insert(0, str(ROOT / "tests" / "phone_home"))
sys.path.insert(0, str(ROOT / "tests" / "extensions"))
sys.path.insert(0, str(ROOT / "tests"))
from lt_test_env import extra_browser_args  # noqa: E402
from netlog_requests import NetLogError, outbound_requests  # noqa: E402
from spaces_macos import (Checks, Failed, browser_pid, call,  # noqa: E402
                          free_port, wait_for_exit)
from update_check_macos import pack_crx3  # noqa: E402

STORE = "chromewebstore.google.com"
OLD_STORE = "chrome.google.com"
SUB_STORE = "sub.chromewebstore.google.com"
CONTROL = "control.test"
UBOL = "ddkjiahejlhfcafbddmgiahcphecmpfh"
STORE_UPDATE_URL = "https://clients2.google.com/service/update2/crx"
MARKER = "LT-STORE-TEST host="
LIVE_WAIT = 180
LIVE_PAGE_WAIT = 60  # seconds for the real store page (and a consent page before it)
IDLE_DEFAULT = 60
START_UP = 25       # seconds of an idle run before the idle time (start, installs)
GOOGLE_STORE_HOSTS = {STORE, OLD_STORE, SUB_STORE}
GOOGLE_SUFFIXES = (
    "google.com", "googleapis.com", "googleusercontent.com", "gstatic.com",
    "gvt1.com", "gvt2.com", "ggpht.com", "youtube.com", "ytimg.com", "goo.gl",
    "doubleclick.net", "googlesyndication.com", "googleadservices.com",
    "google-analytics.com", "googletagmanager.com", "withgoogle.com",
    "chromium.org", "9oo91e.qjz9zk", "9oo91eapis.qjz9zk",
    "9oo91eusercontent.qjz9zk")


# The one outbound event that is allowed: a store extension (one whose update
# URL is the store's) makes CWSInfoService ask for its store listing at
# kChromeWebstoreApiURL, which patch 0018 leaves substituted on purpose. The
# address is unresolvable and ungoogled's rewrite makes it a "trk:" URL, which
# TrkProtocolHandler fails at once (ERR_BLOCKED_BY_CLIENT): the event is in
# the log, nothing is sent.
BLOCKED_API = re.compile(r"^trk:https://chromewebstore\.9oo91eapis\.qjz9zk/v2/items/")


class NotRun(Exception):
    """The test itself could not run."""


def is_google(host):
    host = host.lower().rstrip(".")
    return any(host == d or host.endswith("." + d) for d in GOOGLE_SUFFIXES)


def app_binary(app):
    with open(app / "Contents" / "Info.plist", "rb") as f:
        return app / "Contents" / "MacOS" / plistlib.load(f)["CFBundleExecutable"]


# ---------------------------------------------------------------- extensions

def make_probe(work):
    """The unpacked probe extension: a content script on <all_urls>."""
    d = work / "probe"
    d.mkdir(exist_ok=True)
    (d / "manifest.json").write_text(json.dumps({
        "manifest_version": 3, "name": "LT store probe (unpacked)", "version": "1.0",
        "content_scripts": [{"matches": ["<all_urls>"], "js": ["probe.js"],
                             "run_at": "document_idle"}]}))
    (d / "probe.js").write_text('document.documentElement.dataset.ltProbe = "ran";\n')
    return d


REPORT_HOST = "lt-report.test"


def make_request_probe(work):
    """The unpacked webRequest probe: reports every request it observes to
    https://lt-report.test/seen?u=<url> (a host the test maps to its server).
    Requests to the report host itself are not reported."""
    d = work / "request-probe"
    d.mkdir(exist_ok=True)
    (d / "manifest.json").write_text(json.dumps({
        "manifest_version": 3, "name": "LT webRequest probe (unpacked)", "version": "1.0",
        "permissions": ["webRequest"], "host_permissions": ["<all_urls>"],
        "background": {"service_worker": "background.js"}}))
    (d / "background.js").write_text(f"""
chrome.webRequest.onBeforeRequest.addListener((details) => {{
  if (new URL(details.url).hostname === '{REPORT_HOST}') return;
  fetch('https://{REPORT_HOST}/seen?u=' + encodeURIComponent(details.url)).catch(() => {{}});
}}, {{urls: ['<all_urls>']}});
""")
    return d


def make_dnr_probe(work):
    """The unpacked declarativeNetRequest probe: block rules (main frame) for
    one control URL and one URL on each store. No host permission."""
    d = work / "dnr-probe"
    d.mkdir(exist_ok=True)
    (d / "manifest.json").write_text(json.dumps({
        "manifest_version": 3, "name": "LT DNR probe (unpacked)", "version": "1.0",
        "permissions": ["declarativeNetRequest"],
        "declarative_net_request": {"rule_resources": [
            {"id": "block", "enabled": True, "path": "rules.json"}]}}))
    filters = [f"|https://{CONTROL}/dnr-block",
               f"|https://{OLD_STORE}/webstore/dnr-block",
               f"|https://{STORE}/dnr-block"]
    (d / "rules.json").write_text(json.dumps([
        {"id": i + 1, "priority": 1, "action": {"type": "block"},
         "condition": {"urlFilter": f, "resourceTypes": ["main_frame"]}}
        for i, f in enumerate(filters)]))
    return d


def make_store_like(work, profile):
    """A CRX whose manifest names the real store update URL, put into
    <profile>/External Extensions. Returns its id."""
    d = work / "storelike"
    d.mkdir()
    (d / "manifest.json").write_text(json.dumps({
        "manifest_version": 3, "name": "LT store-like probe", "version": "1.0",
        "update_url": STORE_UPDATE_URL}))
    crx, ext_id = pack_crx3(d, work)
    external = profile / "External Extensions"
    external.mkdir(parents=True, exist_ok=True)
    (external / f"{ext_id}.json").write_text(json.dumps(
        {"external_crx": str(crx), "external_version": "1.0"}))
    return ext_id


def extension_settings(profile):
    """extensions.settings of the profile's preference files, merged."""
    found = {}
    for name in ("Secure Preferences", "Preferences"):
        f = profile / "Default" / name
        if f.exists():
            try:
                found.update(json.loads(f.read_text()).get("extensions", {}).get("settings", {}))
            except ValueError:
                pass
    return found


# ------------------------------------------------------------------ idle runs

def idle_run(binary, profile, work, label, seconds, extra=(), urls=()):
    """Starts the browser directly, leaves it alone, quits it and returns the
    outbound events of its network log ("<kind> <what>" lines)."""
    netlog = work / f"{label}-netlog.json"
    duration = START_UP + seconds
    cmd = [str(binary), f"--user-data-dir={profile}", "--use-mock-keychain", "--no-first-run",
           "--host-resolver-rules=MAP * ~NOTFOUND",
           f"--log-net-log={netlog}", f"--net-log-duration={duration}", *extra,
           *extra_browser_args(), *urls]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(3)
        if browser_pid(profile) is None:
            raise NotRun(f"{label}: the browser did not start")
        end = time.time() + duration + 8        # the log closes itself at `duration`
        while time.time() < end:
            if proc.poll() is not None:
                raise NotRun(f"{label}: the browser exited during the run")
            time.sleep(1)
    finally:
        subprocess.run(["pkill", "-TERM", "-f", f"user-data-dir={profile}"], check=False)
        if not wait_for_exit(profile):
            subprocess.run(["pkill", "-9", "-f", f"user-data-dir={profile}"], check=False)
    if not netlog.exists():
        raise NotRun(f"{label}: no network log was written")
    return outbound_requests(netlog.read_text(encoding="utf-8"), strict=True)


def idle_runs(binary, work, checks, seconds):
    profile = work / "profile"
    print(f"== idle runs ({seconds} s idle after {START_UP} s of start-up each)")
    # Run 1: fresh profile.
    outbound = idle_run(binary, profile, work, "run1", seconds)
    for line in outbound:
        print(f"     outbound: {line}")
    checks.check(f"run 1 (fresh profile): no outbound event in the network log "
                 f"({len(outbound)} found)", not outbound)

    # Run 2: the same profile, the unpacked probe and the store-like extension.
    probe = make_probe(work)
    store_like = make_store_like(work, profile)
    outbound = idle_run(binary, profile, work, "run2", seconds,
                        extra=(f"--load-extension={probe}",))
    settings = extension_settings(profile)
    # A --load-extension extension is recorded with its folder, not its manifest.
    unpacked = [i for i, s in settings.items()
                if s.get("path") and os.path.realpath(s["path"]) == os.path.realpath(probe)]
    print(f"     unpacked probe in the profile: {unpacked}; store-like {store_like}: "
          f"{'in the profile' if store_like in settings else 'NOT in the profile'}")
    if not unpacked or store_like not in settings:
        raise NotRun("run 2: an extension is not in the profile, so the run measured nothing")
    blocked = [l for l in outbound if BLOCKED_API.match(l)]
    outbound = [l for l in outbound if not BLOCKED_API.match(l)]
    for line in blocked:
        print(f"     blocked by the trk: scheme, never sent (allowed): {line}")
    for line in outbound:
        print(f"     outbound: {line}")
    checks.check(f"run 2 (unpacked probe + store-like CRX with update_url "
                 f"{STORE_UPDATE_URL}): no outbound event besides the blocked store "
                 f"API listing ({len(outbound)} found)", not outbound)


def control_run(binary, work, seconds):
    """The detector's positive control: an address of Google given on the
    command line must show up as an outbound event."""
    print("== control: the detector must see a request for a Google address")
    outbound = idle_run(binary, work / "profile", work, "control", min(seconds, 10),
                        urls=(STORE_UPDATE_URL,))
    for line in outbound:
        print(f"     outbound: {line}")
    google = [l for l in outbound if "clients2.google.com" in l]
    if not google:
        print("ERROR: the control did not show a request for clients2.google.com; "
              "the detector is blind")
        return 2
    print(f"FAIL (expected for --control): the log names clients2.google.com ({len(google)} events)")
    return 1


# ------------------------------------------------------------ store run

def make_certificate(work):
    """A self-signed certificate. Returns (cert, key, base64 SHA-256 of its
    SubjectPublicKeyInfo, the form --ignore-certificate-errors-spki-list takes)."""
    cert, key = work / "cert.pem", work / "key.pem"
    try:
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                        "-keyout", str(key), "-out", str(cert), "-days", "2",
                        "-subj", "/CN=lt-webstore-test"],
                       check=True, capture_output=True)
        pub = subprocess.run(["openssl", "x509", "-in", str(cert), "-pubkey", "-noout"],
                             check=True, capture_output=True).stdout
        der = subprocess.run(["openssl", "pkey", "-pubin", "-outform", "der"], input=pub,
                             check=True, capture_output=True).stdout
        digest = subprocess.run(["openssl", "dgst", "-sha256", "-binary"], input=der,
                                check=True, capture_output=True).stdout
    except (OSError, subprocess.CalledProcessError) as e:
        raise NotRun(f"openssl could not make the certificate: {e}")
    return cert, key, base64.b64encode(digest).decode()


class StoreServer:
    """One local HTTPS server; answers every host and path with a marker page
    and records the Host header of every request."""

    def __init__(self, cert, key):
        self.hosts = []
        self.paths = []
        self.lock = threading.Lock()
        owner = self
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(str(cert), str(key))

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                host = (self.headers.get("Host") or "").split(":")[0].lower()
                with owner.lock:
                    owner.hosts.append(host)
                    owner.paths.append((host, self.path))
                body = (f"<!doctype html><meta charset=utf-8><title>{MARKER}{host}</title>"
                        f"<p>{host}{urllib.parse.quote(self.path)}</p>").encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_HEAD = do_GET

            def log_message(self, *a):
                pass

        class Server(http.server.ThreadingHTTPServer):
            daemon_threads = True

            def get_request(self):
                sock, addr = super().get_request()
                # Handshake in the handler's thread, so an idle connection
                # (a preconnect) does not block the accept loop.
                return context.wrap_socket(sock, server_side=True,
                                           do_handshake_on_connect=False), addr

            def handle_error(self, request, client_address):
                pass        # failed handshakes and reset connections

        self.port = free_port()
        self.httpd = Server(("127.0.0.1", self.port), Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def script(base, sid, source):
    return call("POST", f"{base}/session/{sid}/execute/sync", {"script": source, "args": []})


def load(base, sid, url, host):
    """Opens `url`; requires the server's marker with `host` in the title."""
    call("POST", f"{base}/session/{sid}/url", {"url": url})
    title = ""
    for _ in range(40):
        title = script(base, sid, "return document.title;")
        if title.startswith(MARKER):
            break
        time.sleep(0.25)
    if title != f"{MARKER}{host}":
        raise NotRun(f"{url} did not show the test server's page (title {title!r}); "
                     "a page that did not load proves nothing")


def navigate(base, sid, url, host):
    """Opens `url` and says what happened: "loaded" (the server's marker with
    `host` is the title), "blocked: ..." (the navigation failed) or
    "title ...". Unlike load(), none of these stops the test."""
    try:
        call("POST", f"{base}/session/{sid}/url", {"url": url})
    except RuntimeError as e:
        return f"blocked: {e}"[:200]
    title = ""
    for _ in range(40):
        title = script(base, sid, "return document.title;")
        if title.startswith(MARKER):
            break
        time.sleep(0.25)
    return "loaded" if title == f"{MARKER}{host}" else f"title {title!r}"


def probe_ran(base, sid, wait_for_it):
    """Whether the probe's content script has run. When it is expected to run,
    waits for it; when not, waits a fixed time first (document_idle runs soon
    after load; the control page shows how soon)."""
    if wait_for_it:
        for _ in range(60):
            if script(base, sid, "return document.documentElement.dataset.ltProbe || '';") == "ran":
                return True
            time.sleep(0.25)
        return False
    time.sleep(4)
    return script(base, sid, "return document.documentElement.dataset.ltProbe || '';") == "ran"


def api_type(base, sid):
    return script(base, sid, "return typeof (window.chrome && window.chrome.webstorePrivate);")


def observed_urls(server):
    """The URLs the webRequest probe reported to the local server."""
    with server.lock:
        paths = list(server.paths)
    found = []
    for host, path in paths:
        if host == REPORT_HOST and path.startswith("/seen?"):
            found.extend(urllib.parse.parse_qs(urllib.parse.urlsplit(path).query).get("u", []))
    return found


def request_observed(server, host, path, wait=20):
    """Waits until the probe reported a request to https://<host><path>."""
    want = f"https://{host}{path}"
    end = time.time() + wait
    while time.time() < end:
        if want in observed_urls(server):
            return True
        time.sleep(0.5)
    return False


def store_run(binary, driver, work, checks):
    print("== store protections on the real store origins, served locally")
    cert, key, spki = make_certificate(work)
    server = StoreServer(cert, key)
    probe = make_probe(work)
    request_probe = make_request_probe(work)
    dnr_probe = make_dnr_probe(work)
    profile = work / "store-profile"
    dport = free_port()
    driver_proc = subprocess.Popen([str(driver), f"--port={dport}"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{dport}"
    sid = None
    try:
        time.sleep(2)
        options = {"binary": str(binary), "args": [
            f"--user-data-dir={profile}", "--use-mock-keychain", "--no-first-run",
            f"--host-resolver-rules=MAP * 127.0.0.1:{server.port}",
            f"--ignore-certificate-errors-spki-list={spki}",
            f"--load-extension={probe},{request_probe},{dnr_probe}",
            *extra_browser_args()]}
        caps = {"capabilities": {"alwaysMatch": {"goog:chromeOptions": options}}}
        sid = call("POST", f"{base}/session", caps)["sessionId"]
        pid = browser_pid(profile)
        command = subprocess.run(["ps", "-ww", "-o", "command=", "-p", str(pid)],
                                 capture_output=True, text=True).stdout if pid else ""
        if "apps-gallery-url" in command:
            raise NotRun("the browser was started with --apps-gallery-url")
        if "load-extension" not in command:
            raise NotRun("the browser has no --load-extension switch")

        # Control host: the harness works (probe runs, API absent).
        load(base, sid, f"https://{CONTROL}/", CONTROL)
        ran = probe_ran(base, sid, True)
        if not ran:
            raise NotRun(f"the probe extension did not run on https://{CONTROL}/; "
                         "the store checks would prove nothing")
        checks.check(f"https://{CONTROL}/ (control): content script ran", ran)
        checks.check(f"https://{CONTROL}/ (control): chrome.webstorePrivate is undefined",
                     api_type(base, sid) == "undefined", api_type(base, sid))

        # webRequest control: the probe extension must see this page's request.
        load(base, sid, f"https://{CONTROL}/wr-before", CONTROL)
        if not request_observed(server, CONTROL, "/wr-before"):
            raise NotRun("the webRequest probe did not observe https://control.test/wr-before; "
                         "the webRequest check would prove nothing")
        checks.check(f"webRequest probe observed https://{CONTROL}/wr-before (control)", True)

        # declarativeNetRequest control: the block rule must be live, and a
        # URL it does not name must load.
        for _ in range(20):
            if navigate(base, sid, f"https://{CONTROL}/dnr-block", CONTROL) != "loaded":
                break
            time.sleep(1)
        else:
            raise NotRun("the declarativeNetRequest probe's block rule never applied to "
                         "https://control.test/dnr-block; its silence about the store would "
                         "prove nothing")
        checks.check(f"declarativeNetRequest probe blocked https://{CONTROL}/dnr-block (control)",
                     True)
        result = navigate(base, sid, f"https://{CONTROL}/dnr-allow", CONTROL)
        checks.check(f"https://{CONTROL}/dnr-allow loads (control, no rule names it)",
                     result == "loaded", result)

        for url, host, what in (
                (f"https://{STORE}/", STORE, "store"),
                (f"https://{STORE}/detail/{UBOL}", STORE, "store detail page")):
            load(base, sid, url, host)
            checks.check(f"{url} ({what}): content script did not run",
                         not probe_ran(base, sid, False))
            api = api_type(base, sid)
            checks.check(f"{url} ({what}): chrome.webstorePrivate is an object",
                         api == "object", api)
            if api == "object":
                status = webstore_private_status(base, sid)
                checks.check(f"{url} ({what}): webstorePrivate.getExtensionStatus answers "
                             f"\"installable\" for an unknown id", status == "installable", status)

        load(base, sid, f"https://{OLD_STORE}/webstore/detail/{UBOL}", OLD_STORE)
        checks.check(f"https://{OLD_STORE}/webstore/... (old store): content script did not run",
                     not probe_ran(base, sid, False))

        load(base, sid, f"https://{SUB_STORE}/", SUB_STORE)
        api = api_type(base, sid)
        checks.check(f"https://{SUB_STORE}/: chrome.webstorePrivate is undefined "
                     "(the API match is the exact host)", api == "undefined", api)

        # declarativeNetRequest: block rules naming a store URL never apply
        # (the control URL was blocked above, so the rules are live).
        for url, host in ((f"https://{OLD_STORE}/webstore/dnr-block", OLD_STORE),
                          (f"https://{STORE}/dnr-block", STORE)):
            result = navigate(base, sid, url, host)
            checks.check(f"declarativeNetRequest block rule for {url} did not apply "
                         "(the page loads)", result == "loaded", result)

        # webRequest: the listener must still work (control host), and must not
        # have seen the store requests.
        load(base, sid, f"https://{CONTROL}/wr-after", CONTROL)
        if not request_observed(server, CONTROL, "/wr-after"):
            raise NotRun("the webRequest probe did not observe https://control.test/wr-after; "
                         "its silence about the store would prove nothing")
        time.sleep(3)       # reports of the store requests, if any, are in flight
        observed = observed_urls(server)
        print(f"requests the webRequest probe reported: {len(observed)}")
        checks.check(f"webRequest probe observed https://{CONTROL}/wr-after (control, after the "
                     "store pages)", True)
        store_seen = [u for u in observed if urllib.parse.urlsplit(u).hostname in (STORE, OLD_STORE)]
        checks.check(f"webRequest probe did not observe a request to https://{STORE}/ or "
                     f"https://{OLD_STORE}/webstore", not store_seen, str(store_seen))

        isolated = isolated_origins(base, sid)
        if isolated is None:
            print("note: chrome://process-internals could not be read; the dedicated "
                  "process for the store origins is not checked by this test")
        else:
            for origin in (f"https://{STORE}", f"https://{OLD_STORE}"):
                checks.check(f"chrome://process-internals lists {origin} as an isolated origin",
                             origin in isolated, f"{len(isolated)} origins listed")
    finally:
        if sid:
            try:
                call("DELETE", f"{base}/session/{sid}")
            except RuntimeError:
                pass
        if not wait_for_exit(profile):
            subprocess.run(["pkill", "-9", "-f", f"user-data-dir={profile}"], check=False)
        driver_proc.terminate()
        try:
            driver_proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            driver_proc.kill()
        server.stop()

    seen = sorted(set(server.hosts))
    print(f"hosts the local server was asked for: {seen}")
    other = [h for h in seen if is_google(h) and h not in GOOGLE_STORE_HOSTS]
    checks.check("no Google host other than the store ones was asked for", not other, str(other))


def webstore_private_status(base, sid):
    """webstorePrivate.getExtensionStatus for an id nothing has installed: a
    call the browser answers by itself, so it shows the API works from this page."""
    unknown = "a" * 32
    return call("POST", f"{base}/session/{sid}/execute/async", {"script": f"""
        const done = arguments[arguments.length - 1];
        try {{
          chrome.webstorePrivate.getExtensionStatus('{unknown}', status => {{
            done(chrome.runtime.lastError ? 'error: ' + chrome.runtime.lastError.message : status);
          }});
        }} catch (e) {{ done('exception: ' + e.message); }}
    """, "args": []})


def isolated_origins(base, sid):
    """The origins chrome://process-internals (Site Isolation tab) lists as
    isolated by default for all users, or None when the page cannot be read.
    The built-in ones come from GetOriginsRequiringDedicatedProcess, the hunk
    of ChromeContentBrowserClientExtensionsPart that patch 0018 restores."""
    try:
        call("POST", f"{base}/session/{sid}/url",
             {"url": "chrome://process-internals/#site-isolation"})
        text = ""
        for _ in range(20):
            text = script(base, sid, "return document.body.innerText;")
            if "isolated by default" in text:
                break
            time.sleep(0.5)
    except RuntimeError:
        return None
    if "isolated by default" not in text:
        return None
    return set(re.findall(r"https://[A-Za-z0-9.-]+", text))


# ---------------------------------------------------------------- live run

def live_run(binary, driver, work, checks):
    print("== LIVE: contacts Google; a person must click \"Add extension\" once")
    profile = work / "live-profile"
    dport = free_port()
    driver_proc = subprocess.Popen([str(driver), f"--port={dport}"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{dport}"
    sid = None
    try:
        time.sleep(2)
        options = {"binary": str(binary),
                   "excludeSwitches": ["disable-background-networking"],
                   "args": [f"--user-data-dir={profile}", "--use-mock-keychain", "--no-first-run"]}
        caps = {"capabilities": {"alwaysMatch": {"goog:chromeOptions": options}}}
        sid = call("POST", f"{base}/session", caps)["sessionId"]
        call("POST", f"{base}/session/{sid}/url", {"url": f"https://{STORE}/detail/{UBOL}"})
        # The real page can take a while, and in some countries Google first
        # shows a cookie consent page (consent.google.com): poll up to
        # LIVE_PAGE_WAIT seconds, click "Reject all" there once (the
        # privacy-preserving choice) and report where the browser ended up.
        api, where, rejected = None, None, False
        for _ in range(LIVE_PAGE_WAIT):
            time.sleep(1)
            try:
                api = api_type(base, sid)
                where = script(base, sid, "return location.href + ' | ' + document.readyState;")
                if api == "object":
                    break
                if not rejected and script(base, sid, "return location.host;") == "consent.google.com":
                    rejected = script(base, sid, """
                        const candidates = [...document.querySelectorAll(
                            'button, [role=button], input[type=submit]')];
                        const b = candidates.find(e => /reject all/i.test(
                            (e.getAttribute('aria-label') || e.innerText || e.value || '').trim()));
                        if (!b) return false;
                        b.click();
                        return true;
                    """) is True
                    print(f"Google consent page: clicked \"Reject all\": {rejected}")
            except RuntimeError:
                pass  # the page is navigating
        checks.need("the real store page has chrome.webstorePrivate", api == "object",
                    f"{api} at {where}")
        clicked = script(base, sid, """
            const candidates = [...document.querySelectorAll('button, [role=button]')];
            const b = candidates.find(e => /^(add to|install)/i.test(
                (e.getAttribute('aria-label') || e.innerText || '').trim()));
            if (!b) return false;
            b.click();
            return true;
        """)
        checks.need("the page has an \"Add to ...\" button and it was clicked", clicked is True)
        print(f"Click \"Add extension\" in the dialog now (waiting up to {LIVE_WAIT} s) ...")
        folder = profile / "Default" / "Extensions" / UBOL
        for _ in range(LIVE_WAIT):
            if folder.is_dir():
                break
            time.sleep(1)
        checks.need("the extension's folder appeared in the profile", folder.is_dir())
        time.sleep(5)
        call("POST", f"{base}/session/{sid}/url", {"url": "chrome://extensions/"})
        names = call("POST", f"{base}/session/{sid}/execute/async", {"script": """
            const done = arguments[arguments.length - 1];
            chrome.developerPrivate.getExtensionsInfo(list => done(list.map(e => e.id + ' ' + e.name)));
        """, "args": []})
        print(f"chrome://extensions lists: {names}")
        checks.check("chrome://extensions lists uBlock Origin Lite",
                     any(n.startswith(UBOL) for n in names), str(names))
    finally:
        if sid:
            try:
                call("DELETE", f"{base}/session/{sid}")
            except RuntimeError:
                pass
        if not wait_for_exit(profile):
            subprocess.run(["pkill", "-9", "-f", f"user-data-dir={profile}"], check=False)
        driver_proc.terminate()
        try:
            driver_proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            driver_proc.kill()


# -------------------------------------------------------------------- main

def main(argv):
    flags = [a for a in argv[1:] if a.startswith("--")]
    args = [a for a in argv[1:] if not a.startswith("--")]
    idle = IDLE_DEFAULT
    known = []
    for f in flags:
        if f.startswith("--idle="):
            try:
                idle = int(f.split("=", 1)[1])
            except ValueError:
                print(__doc__, file=sys.stderr)
                return 2
        else:
            known.append(f)
    if len(args) > 2 or not set(known) <= {"--control", "--live"} or len(known) > 1:
        print(__doc__, file=sys.stderr)
        return 2
    app = pathlib.Path(args[0] if args else os.environ.get(
        "LT_APP", ROOT / "build" / "LT Browser-test.app")).resolve()
    driver = pathlib.Path(args[1] if len(args) > 1 else os.environ.get(
        "LT_CHROMEDRIVER",
        ROOT / "third_party/ungoogled-chromium-macos/build/src/out/Default/chromedriver")).resolve()
    try:
        binary = app_binary(app)
    except OSError as e:
        print(f"webstore install: no app at {app}: {e}", file=sys.stderr)
        return 2
    if not driver.exists():
        print(f"webstore install: no chromedriver at {driver}", file=sys.stderr)
        return 2
    if subprocess.run(["pgrep", "-f", f"{app}/Contents/"], stdout=subprocess.DEVNULL).returncode == 0:
        print(f"webstore install: {app} is already running; quit it first", file=sys.stderr)
        return 2
    sys.stdout.reconfigure(line_buffering=True)
    print(f"app: {app}")

    work = pathlib.Path(tempfile.mkdtemp(prefix="browserlt-webstore-"))
    checks = Checks()
    try:
        if "--control" in known:
            return control_run(binary, work, idle)
        if "--live" in known:
            live_run(binary, driver, work, checks)
        else:
            idle_runs(binary, work, checks, idle)
            store_run(binary, driver, work, checks)
        print(f"{'PASS' if not checks.failed else 'FAIL'}: {checks.failed} check(s) failed")
        return 1 if checks.failed else 0
    except Failed as e:
        print(f"FAIL: {e}")
        return 1
    except (NotRun, NetLogError, RuntimeError, OSError) as e:
        print(f"webstore install: the test could not run: {e}", file=sys.stderr)
        return 2
    finally:
        subprocess.run(["pkill", "-9", "-f", f"user-data-dir={work}"], check=False)
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
