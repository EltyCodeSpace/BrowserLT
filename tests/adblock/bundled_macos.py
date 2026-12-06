# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Proof that the browser blocks ads with the block list bundled in the app,
in a fresh profile, without install-blocklist.py (plan
2026-12-05-bundled-blocklist, Task 2).

Usage: bundled_macos.py <app bundle> <chromedriver>

The browser runs headless on temporary profiles with --use-mock-keychain
--no-first-run, and with every host except 127.0.0.1 unresolvable (one MAP
rule sends the tested host to the local server). Checks:
  - fresh_profile_indexes_bundled: within 60 s of the start, Local State under
    a fresh profile has subresource_filter.ruleset_version.content equal to
    the version in the app's bundled manifest.json;
  - blocks_listed_host: a local page loads <img src="http://<host>/pixel.gif">,
    <host> being the first plain ||<domain>^ rule (no $ options) in
    build/blocklist-cache/easylist.txt. The local server's log has no request
    for /pixel.gif from that host and the image's naturalWidth is 0, while a
    control image from 127.0.0.1 itself and one from another mapped host
    (proves the MAP rule works) are requested and load;
  - settings_line: chrome://settings/ltBrowser reads "Ads and trackers are
    blocked on all sites" (read through the shadow DOM, as lt_section_macos.py
    does; the page is reloaded until the browser has recorded the list);
  - existing_profile_moves_to_bundled: a second fresh profile first gets an
    older list from install-blocklist.py's install() (version 9.20260101.0000)
    and is started until Local State shows that version. That needs a copy of
    the app without its bundled list (a clone of the app in the work folder
    with Unindexed Rules removed; the real app would index its newer bundled
    list straight away, and --disable-component-update switches the profile's
    list off too). After the browser has quit, the same profile is started
    with the real app: Local State now shows the bundled version.

Exit 0 and a last line PASS when every check passed; 1 when one failed; 2 when
the test could not run.
"""

import datetime
import http.server
import importlib.util
import json
import pathlib
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "settings"))
sys.path.insert(0, str(ROOT / "tests" / "spaces"))
sys.path.insert(0, str(ROOT / "tests"))
from lt_section_macos import AD_BLOCK_TEXT, COPY, SETTINGS, Browser  # noqa: E402
from spaces_macos import Checks, Failed, free_port  # noqa: E402

GIF = bytes.fromhex(
    "47494638396101000100800000000000ffffff21f90401000000002c00000000010001000002024401003b")
CONTROL_HOST = "lt-control.test"
EASYLIST = ROOT / "build" / "blocklist-cache" / "easylist.txt"
PLAIN_RULE = re.compile(r"^\|\|([a-z0-9][a-z0-9.-]*\.[a-z]+)\^$")
OLD_VERSION = "9.20260101.0000"
FIXTURE = "[Adblock Plus 2.0]\n! Title: bundled_macos fixture\n||old-list-fixture.example^\n"
WAIT = 60  # seconds the browser gets to index a list


def normalised(version):
    """The version as the browser records it (no leading zeros)."""
    return ".".join(str(int(x)) for x in version.split("."))


def bundled_manifest(app):
    found = [p for p in app.glob("Contents/Frameworks/*Framework.framework/Versions/*/Libraries/"
                                 "Subresource Filter/Unindexed Rules/manifest.json")
             if p.parents[3].name != "Current"]
    if len(found) != 1:
        raise RuntimeError(f"expected one bundled manifest.json in {app}, found {found}")
    return json.loads(found[0].read_text())["version"]


def first_plain_host():
    for line in EASYLIST.read_text(errors="replace").splitlines():
        m = PLAIN_RULE.match(line.strip())
        if m:
            return m.group(1)
    raise RuntimeError(f"no plain ||domain^ rule in {EASYLIST}")


def local_state_version(profile):
    try:
        state = json.loads((profile / "Local State").read_text())
        return state["subresource_filter"]["ruleset_version"]["content"]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def wait_for_version(profile, want, seconds=WAIT):
    """Seconds until Local State shows `want`, or None."""
    start = time.monotonic()
    while time.monotonic() - start < seconds:
        if local_state_version(profile) == want:
            return time.monotonic() - start
        time.sleep(0.5)
    return None


def load_install_blocklist():
    spec = importlib.util.spec_from_file_location(
        "install_blocklist", ROOT / "scripts" / "install-blocklist.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def serve(host, requests_seen):
    """The local server; every request is recorded as (Host header, path)."""
    port = free_port()
    pages = {
        "/page.html": ("text/html", (
            "<!doctype html><title>bundled</title>"
            f'<img id="listed" src="http://{host}/pixel.gif">'
            f'<img id="local" src="http://127.0.0.1:{port}/control.gif">'
            f'<img id="mapped" src="http://{CONTROL_HOST}/control.gif">').encode()),
        "/control.gif": ("image/gif", GIF),
        "/pixel.gif": ("image/gif", GIF),
    }

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            requests_seen.append((self.headers.get("Host", "").split(":")[0], self.path))
            kind, body = pages.get(self.path, ("text/plain", b""))
            self.send_response(200 if self.path in pages else 404)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, port


def run(c, ctx):
    app, binary, base, work = ctx["app"], ctx["binary"], ctx["base"], ctx["work"]
    want = normalised(ctx["bundled"])
    host = ctx["host"]
    requests_seen = ctx["requests"]
    port = ctx["port"]
    # Hosts are unresolvable except the two mapped ones and 127.0.0.1; this
    # switch comes after the one the Browser class sets, so it wins.
    resolver = (f"--host-resolver-rules=MAP {host} 127.0.0.1:{port}, "
                f"MAP {CONTROL_HOST} 127.0.0.1:{port}, MAP * ~NOTFOUND, EXCLUDE 127.0.0.1")
    print(f"bundled version {ctx['bundled']} (Local State: {want}); tested host {host}")

    # 1. A fresh profile indexes the bundled list.
    profile = work / "profile-fresh"
    ctx["profiles"].append(profile)
    started = time.monotonic()
    b = Browser(base, binary, profile, "en", [resolver])
    try:
        took = wait_for_version(profile, want, max(1, WAIT - (time.monotonic() - started)))
        c.need(f"fresh_profile_indexes_bundled: Local State has {want} within {WAIT} s of the "
               f"start (took {time.monotonic() - started:.0f} s)", took is not None,
               local_state_version(profile))

        # 2. The listed host is blocked, the controls are not.
        b.go(f"http://127.0.0.1:{port}/page.html")
        state = b.poll(
            "return ['listed','local','mapped'].map(i => {const e = document.getElementById(i);"
            " return e ? [e.complete, e.naturalWidth] : null});",
            lambda v: all(x and x[0] for x in v), seconds=20)
        time.sleep(1)  # a request that was not blocked would be logged by now
        c.check(f"blocks_listed_host: the image from {host} did not load (naturalWidth 0)",
                state[0] == [True, 0], state)
        c.check(f"blocks_listed_host: the server never saw /pixel.gif from {host}",
                (host, "/pixel.gif") not in requests_seen, requests_seen)
        c.check("blocks_listed_host: the control image from 127.0.0.1 loaded and was requested",
                state[1] == [True, 1] and ("127.0.0.1", "/control.gif") in requests_seen,
                (state[1], requests_seen))
        c.check(f"blocks_listed_host: the control image from {CONTROL_HOST} (same mapping, not "
                "on the list) loaded and was requested",
                state[2] == [True, 1] and (CONTROL_HOST, "/control.gif") in requests_seen,
                (state[2], requests_seen))

        # 3. Settings says so.
        text = None
        for _ in range(30):
            b.go(SETTINGS)
            text = b.poll(AD_BLOCK_TEXT, lambda v: v is not None, seconds=10)
            if text == COPY["en"]["adblock_list"]:
                break
            time.sleep(1)
        c.check(f"settings_line: Settings reads {COPY['en']['adblock_list']!r}",
                text == COPY["en"]["adblock_list"], text)
    finally:
        b.quit()

    # 4. An existing profile that indexed an older list moves to the bundled one.
    install = load_install_blocklist()
    old_profile = work / "profile-existing"
    ctx["profiles"].append(old_profile)
    old_profile.mkdir()
    fixture = work / "fixture-list.txt"
    fixture.write_text(FIXTURE)
    version, size = install.install(old_profile, ctx["converter"], [fixture],
                                    now=datetime.datetime(2026, 1, 1, 0, 0))
    c.need(f"existing_profile_moves_to_bundled: install() wrote {OLD_VERSION}",
           version == OLD_VERSION and size > 0, (version, size))
    old = normalised(version)
    # A clone of the app without its bundled list (an APFS clone, so it is
    # quick and takes no space); only the clone's data changes, the app itself
    # is not touched.
    clone = work / "app-without-list" / app.name
    clone.parent.mkdir()
    subprocess.run(["cp", "-cR", str(app), str(clone)], check=True)
    for rules in clone.glob("Contents/Frameworks/*Framework.framework/Versions/*/Libraries/"
                            "Subresource Filter/Unindexed Rules"):
        shutil.rmtree(rules)
    clone_binary = clone / binary.relative_to(app)
    c.need("existing_profile_moves_to_bundled: the app clone has no bundled list",
           not list(clone.glob("Contents/Frameworks/*Framework.framework/Versions/*/Libraries/"
                               "Subresource Filter/Unindexed Rules")), clone)
    b = Browser(base, clone_binary, old_profile, "en")
    try:
        took = wait_for_version(old_profile, old)
        c.need("existing_profile_moves_to_bundled: first start (app clone without the list), "
               f"Local State shows the older list {old}", took is not None, local_state_version(old_profile))
    finally:
        b.quit()
    started = time.monotonic()
    b = Browser(base, binary, old_profile, "en")
    try:
        took = wait_for_version(old_profile, want, max(1, WAIT - (time.monotonic() - started)))
        c.check(f"existing_profile_moves_to_bundled: second start, Local State shows the bundled "
                f"{want} (took {time.monotonic() - started:.0f} s)", took is not None,
                local_state_version(old_profile))
    finally:
        b.quit()


def main(argv):
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    app, driver = (pathlib.Path(p).resolve() for p in argv[1:3])
    converter = driver.parent / "ruleset_converter"
    try:
        with open(app / "Contents" / "Info.plist", "rb") as f:
            binary = app / "Contents" / "MacOS" / plistlib.load(f)["CFBundleExecutable"]
        bundled = bundled_manifest(app)
        host = first_plain_host()
    except (OSError, RuntimeError) as e:
        print(f"bundled_macos: {e}", file=sys.stderr)
        return 2
    for path in (driver, converter):
        if not path.exists():
            print(f"bundled_macos: not found: {path}", file=sys.stderr)
            return 2
    if subprocess.run(["pgrep", "-f", f"{app}/Contents/"], stdout=subprocess.DEVNULL).returncode == 0:
        print(f"bundled_macos: {app} is already running; quit it first", file=sys.stderr)
        return 2
    sys.stdout.reconfigure(line_buffering=True)

    work = pathlib.Path(tempfile.mkdtemp(prefix="browserlt-bundled-"))
    requests_seen = []
    server, port = serve(host, requests_seen)
    profiles = []
    driver_proc = None
    c = Checks()
    try:
        dport = free_port()
        driver_proc = subprocess.Popen([str(driver), f"--port={dport}"],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(2)
        try:
            run(c, {"app": app, "binary": binary, "base": f"http://127.0.0.1:{dport}",
                    "work": work, "bundled": bundled, "host": host, "requests": requests_seen,
                    "port": port, "profiles": profiles, "converter": converter})
        except Failed:
            pass
        print("PASS" if not c.failed else f"FAIL ({c.failed} checks failed)")
        return 0 if not c.failed else 1
    except Exception as e:  # the test itself failed to run
        print(f"bundled_macos: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    finally:
        if driver_proc is not None:
            driver_proc.terminate()
            try:
                driver_proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                driver_proc.kill()
        server.shutdown()
        # Only this run's browsers: their processes carry this run's profile paths.
        for profile in profiles:
            subprocess.run(["pkill", "-9", "-f", f"user-data-dir={profile}"], check=False)
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
