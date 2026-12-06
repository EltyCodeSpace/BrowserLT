# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Proof that built-in request blocking works, without clicking anything.

Builds a three-line filter list that blocks ||example.org^, converts it with
Chromium's ruleset_converter, puts it where the browser looks for it inside a
fresh profile, then drives the browser with chromedriver and loads a local
page with one image from example.org and one from example.com (both mapped to
this machine, so nothing leaves it).

Usage: proof_macos.py [--profile=<dir>] <app bundle> <chromedriver> <ruleset_converter> [mode]

--profile=<dir>  use this profile, which already holds a block list (for
               example from scripts/install-blocklist.py) that blocks
               ||example.org^, instead of building one. Plain mode only. The
               profile is left in place afterwards.

Modes (default: plain):
  plain        load http://localhost/plain.html; expect [0, 1].
  allow-final  Ads setting "allow" for the final origin (localhost) only, page
               reached through a redirect from start.test; expect [1, 1].
  allow-start  Ads setting "allow" for the redirecting origin (start.test)
               only. First a page loaded directly on start.test must give
               [1, 1] (proves the seeded setting works), then the redirect to
               localhost must give [0, 1].
  file         the same page from a file:// URL; expect [1, 1] (only http(s)
               pages are filtered).

The Ads setting is seeded into the fresh profile's Preferences before launch.
After the browser has quit, its rewritten Preferences must hold no
subresource_filter_data (ADS_DATA) entry.

Prints "blocked=[a, b]" per step, where 1 means the image loaded and 0 that it
did not. Exit 0 when every step matches, the browser indexed the ruleset, the
local server never received a request for a blocked image and Preferences hold
no ADS_DATA; 1 when not; 2 when the test could not run (the app is already
running, the page never loaded).
"""

import http.server
import json
import pathlib
import plistlib
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from lt_test_env import extra_browser_args  # noqa: E402

GIF = bytes.fromhex(
    "47494638396101000100800000000000ffffff21f90401000000002c00000000010001000002024401003b")
# {tag} gives every step its own image URLs, so no step is served from cache
# and the server log tells the steps apart.
PAGE = """<!doctype html><title>BrowserLT blocking proof</title>
<script>window.a = null; window.b = null;</script>
<img src="http://example.org:{port}/x.gif?{tag}" onload="window.a=1" onerror="window.a=0">
<img src="http://example.com:{port}/x.gif?{tag}" onload="window.b=1" onerror="window.b=0">
"""
MODES = ("plain", "allow-final", "allow-start", "file")
ALLOW = 1  # CONTENT_SETTING_ALLOW


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def call(method, url, body=None, timeout=60):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())["value"]


def main(argv):
    given_profile = None
    if len(argv) > 1 and argv[1].startswith("--profile="):
        given_profile = pathlib.Path(argv[1].split("=", 1)[1]).resolve()
        argv = argv[:1] + argv[2:]
    if len(argv) not in (4, 5) or (len(argv) == 5 and argv[4] not in MODES):
        print(__doc__, file=sys.stderr)
        return 2
    mode = argv[4] if len(argv) == 5 else "plain"
    if given_profile is not None and (mode != "plain" or not given_profile.is_dir()):
        print("proof_macos: --profile needs plain mode and an existing directory", file=sys.stderr)
        return 2
    app, driver, converter = (pathlib.Path(p).resolve() for p in argv[1:4])
    with open(app / "Contents" / "Info.plist", "rb") as f:
        binary = app / "Contents" / "MacOS" / plistlib.load(f)["CFBundleExecutable"]

    if subprocess.run(["pgrep", "-f", f"{app}/Contents/"], stdout=subprocess.DEVNULL).returncode == 0:
        print(f"proof_macos: {app} is already running; quit it first", file=sys.stderr)
        return 2
    work = pathlib.Path(tempfile.mkdtemp(prefix="browserlt-adblock-"))
    profile = given_profile or work / "profile"
    driver_proc = None
    server = None
    try:
        # 1. The ruleset, inside the fresh profile (unless one was given).
        # Higher than the list bundled in the app (9.<yyyymmdd>.<hhmm>), which
        # would otherwise win and block the control image too (EasyPrivacy has
        # a generic /x.gif? rule).
        rules = profile / "Subresource Filter" / "Unindexed Rules" / "9.99999999.0"
        if given_profile is None:
            rules.mkdir(parents=True)
            (work / "list.txt").write_text(
                "[Adblock Plus 2.0]\n! BrowserLT proof list\n||example.org^\n")
            subprocess.run(
                [str(converter), "--input_format=filter-list", "--output_format=unindexed-ruleset",
                 f"--input_files={work / 'list.txt'}", f"--output_file={rules / 'Filtering Rules'}"],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            (rules / "LICENSE").write_text("")
            (rules / "manifest.json").write_text(json.dumps({
                "manifest_version": 2, "name": "Subresource Filter Rules",
                "version": "9.99999999.0", "ruleset_format": 1}))

        # The browser indexes the highest version folder, and names the indexed
        # copy by the version as it reads it (no leading zeros).
        unindexed = [p.name for p in rules.parent.iterdir()
                     if p.is_dir() and p.name.replace(".", "").isdigit()]
        if not unindexed:
            print(f"proof_macos: no ruleset in {rules.parent}", file=sys.stderr)
            return 2
        want = max(tuple(int(x) for x in v.split(".")) for v in unindexed)
        want_version = ".".join(map(str, want))
        indexed_dir = profile / "Subresource Filter" / "Indexed Rules"

        # 2. A local web server for the pages, the image and a redirect.
        site = work / "site"
        site.mkdir()
        port = free_port()
        (site / "x.gif").write_bytes(GIF)
        for tag in ("plain", "direct", "redirect", "file"):
            (site / f"{tag}.html").write_text(PAGE.format(port=port, tag=tag))
        requests_seen = []  # (host, path)

        class Handler(http.server.SimpleHTTPRequestHandler):
            def __init__(self, *a, **k):
                super().__init__(*a, directory=str(site), **k)

            def do_GET(self):
                if self.path == "/r":
                    self.send_response(302)
                    self.send_header("Location", f"http://localhost:{port}/redirect.html")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                super().do_GET()

            def log_message(self, *a):
                requests_seen.append((self.headers.get("Host", "").split(":")[0], self.path))

        server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()

        # 3. The Ads setting, seeded into the profile, and the steps to run.
        exceptions = {}
        if mode == "allow-final":
            exceptions = {f"http://localhost:{port},*": {"setting": ALLOW}}
        elif mode == "allow-start":
            exceptions = {f"http://start.test:{port},*": {"setting": ALLOW}}
        if exceptions:
            seeded = {"profile": {"content_settings": {"exceptions": {
                "subresource_filter": exceptions}}}}
            (profile / "Default").mkdir()
            (profile / "Default" / "Preferences").write_text(json.dumps(seeded))
            print(f"seeded Preferences: {json.dumps(seeded)}")
        steps = {  # (url, tag, expected)
            "plain": [(f"http://localhost:{port}/plain.html", "plain", [0, 1])],
            "allow-final": [(f"http://start.test:{port}/r", "redirect", [1, 1])],
            "allow-start": [(f"http://start.test:{port}/direct.html", "direct", [1, 1]),
                            (f"http://start.test:{port}/r", "redirect", [0, 1])],
            "file": [((site / "file.html").as_uri(), "file", [1, 1])],
        }[mode]

        # 4. The browser, through chromedriver.
        dport = free_port()
        driver_proc = subprocess.Popen([str(driver), f"--port={dport}"],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(2)
        base = f"http://127.0.0.1:{dport}"
        session = call("POST", f"{base}/session", {"capabilities": {"alwaysMatch": {
            "goog:chromeOptions": {"binary": str(binary), "args": [
                f"--user-data-dir={profile}", "--use-mock-keychain", "--no-first-run",
                "--host-resolver-rules=MAP example.org 127.0.0.1, MAP example.com 127.0.0.1, "
                "MAP start.test 127.0.0.1",
                *extra_browser_args(),
            ]}}}})
        sid = session["sessionId"]
        results = []
        try:
            # Wait until the browser has indexed this ruleset version (at most
            # 60 s); a given profile may still hold an older indexed version.
            for _ in range(120):
                if any(indexed_dir.glob(f"*/{want_version}/Ruleset Data")):
                    break
                time.sleep(0.5)
            for url, tag, _ in steps:
                call("POST", f"{base}/session/{sid}/url", {"url": url})
                result = None
                for _ in range(20):
                    result = call("POST", f"{base}/session/{sid}/execute/sync",
                                  {"script": "return [window.a, window.b]", "args": []})
                    if None not in result:
                        break
                    time.sleep(0.5)
                final = call("GET", f"{base}/session/{sid}/url")
                results.append((result, final))
        finally:
            call("DELETE", f"{base}/session/{sid}")

        # Let the browser quit on its own, so it writes its Preferences.
        for _ in range(30):
            if subprocess.run(["pgrep", "-f", f"user-data-dir={profile}"],
                              stdout=subprocess.DEVNULL).returncode != 0:
                break
            time.sleep(0.5)
        prefs_file = profile / "Default" / "Preferences"
        prefs = json.loads(prefs_file.read_text()) if prefs_file.exists() else {}
        stored = prefs.get("profile", {}).get("content_settings", {}).get("exceptions", {})
        ads_data = stored.get("subresource_filter_data", {})

        indexed = sorted(str(p.relative_to(profile))
                         for p in (profile / "Subresource Filter").rglob("Ruleset Data"))
        print(f"mode: {mode}")
        ok = True
        for (url, tag, expected), (result, final) in zip(steps, results):
            org_requested = ("example.org", f"/x.gif?{tag}") in requests_seen
            print(f"step {url} -> {final}: blocked={result} expected={expected} "
                  f"example.org requested={org_requested}")
            if result is None or result == [None, None]:
                print("proof_macos: the page did not load", file=sys.stderr)
                return 2
            if result != expected or (expected[0] == 0 and org_requested):
                ok = False
        print(f"indexed ruleset: {indexed if indexed else 'none'}")
        try:
            local_state = json.loads((profile / "Local State").read_text())
            content_version = local_state["subresource_filter"]["ruleset_version"]["content"]
        except (OSError, ValueError, KeyError, TypeError):
            content_version = None
        print(f"ruleset version in Local State: {content_version} (expected {want_version})")
        print(f"hosts the server saw: {sorted(set(h for h, _ in requests_seen))}")
        print(f"Preferences written by the browser: {prefs_file.exists()}")
        print(f"exit_type in Preferences: {prefs.get('profile', {}).get('exit_type')}")
        print(f"stored subresource_filter (Ads): {json.dumps(stored.get('subresource_filter', {}))}")
        print(f"stored subresource_filter_data (ADS_DATA): {json.dumps(ads_data)}")
        if not prefs_file.exists() or ads_data or content_version != want_version or not any(
                indexed_dir.glob(f"*/{want_version}/Ruleset Data")):
            ok = False
        return 0 if ok else 1
    except Exception as e:  # the test itself failed to run
        print(f"proof_macos: {type(e).__name__}: {e}", file=sys.stderr)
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
