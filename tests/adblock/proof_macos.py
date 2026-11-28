# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Proof that built-in request blocking works, without clicking anything.

Builds a three-line filter list that blocks ||example.org^, converts it with
Chromium's ruleset_converter, puts it where the browser looks for it inside a
fresh profile, then drives the browser with chromedriver and loads a local
page with one image from example.org and one from example.com (both mapped to
this machine, so nothing leaves it).

Usage: proof_macos.py <app bundle> <chromedriver> <ruleset_converter>
Prints "blocked=[a, b]" where 1 means the image loaded and 0 that it did not.
Exit 0 when example.org is blocked and example.com is not ([0, 1]), the
browser indexed the ruleset, and the local server never received a request
for example.org; 1 when not; 2 when the test could not run (the app is
already running, the page never loaded).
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

GIF = bytes.fromhex(
    "47494638396101000100800000000000ffffff21f90401000000002c00000000010001000002024401003b")
PAGE = """<!doctype html><title>BrowserLT blocking proof</title>
<script>window.a = null; window.b = null;</script>
<img src="http://example.org:{port}/x.gif" onload="window.a=1" onerror="window.a=0">
<img src="http://example.com:{port}/x.gif" onload="window.b=1" onerror="window.b=0">
"""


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
    if len(argv) != 4:
        print(__doc__, file=sys.stderr)
        return 2
    app, driver, converter = (pathlib.Path(p).resolve() for p in argv[1:])
    with open(app / "Contents" / "Info.plist", "rb") as f:
        binary = app / "Contents" / "MacOS" / plistlib.load(f)["CFBundleExecutable"]

    if subprocess.run(["pgrep", "-f", f"{app}/Contents/"], stdout=subprocess.DEVNULL).returncode == 0:
        print(f"proof_macos: {app} is already running; quit it first", file=sys.stderr)
        return 2
    work = pathlib.Path(tempfile.mkdtemp(prefix="browserlt-adblock-"))
    driver_proc = None
    server = None
    try:
        # 1. The ruleset, inside the fresh profile.
        rules = work / "profile" / "Subresource Filter" / "Unindexed Rules" / "9.99.0"
        rules.mkdir(parents=True)
        (work / "list.txt").write_text("[Adblock Plus 2.0]\n! BrowserLT proof list\n||example.org^\n")
        subprocess.run(
            [str(converter), "--input_format=filter-list", "--output_format=unindexed-ruleset",
             f"--input_files={work / 'list.txt'}", f"--output_file={rules / 'Filtering Rules'}"],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        (rules / "LICENSE").write_text("")
        (rules / "manifest.json").write_text(json.dumps({
            "manifest_version": 2, "name": "Subresource Filter Rules",
            "version": "9.99.0", "ruleset_format": 1}))

        # 2. A local web server for the page and the image.
        site = work / "site"
        site.mkdir()
        port = free_port()
        (site / "x.gif").write_bytes(GIF)
        (site / "t.html").write_text(PAGE.format(port=port))
        handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=str(site), **k)
        hosts_seen = []

        def log_host(handler_self, *a):
            hosts_seen.append(handler_self.headers.get("Host", "").split(":")[0])

        http.server.SimpleHTTPRequestHandler.log_message = log_host
        server = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()

        # 3. The browser, through chromedriver.
        dport = free_port()
        driver_proc = subprocess.Popen([str(driver), f"--port={dport}"],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(2)
        base = f"http://127.0.0.1:{dport}"
        session = call("POST", f"{base}/session", {"capabilities": {"alwaysMatch": {
            "goog:chromeOptions": {"binary": str(binary), "args": [
                f"--user-data-dir={work / 'profile'}", "--use-mock-keychain", "--no-first-run",
                "--host-resolver-rules=MAP example.org 127.0.0.1, MAP example.com 127.0.0.1",
            ]}}}})
        sid = session["sessionId"]
        try:
            # Wait until the browser has indexed the ruleset (at most 60 s).
            data_dir = work / "profile" / "Subresource Filter"
            for _ in range(120):
                if any(data_dir.rglob("Ruleset Data")):
                    break
                time.sleep(0.5)
            call("POST", f"{base}/session/{sid}/url", {"url": f"http://localhost:{port}/t.html"})
            result = None
            for _ in range(20):
                result = call("POST", f"{base}/session/{sid}/execute/sync",
                              {"script": "return [window.a, window.b]", "args": []})
                if None not in result:
                    break
                time.sleep(0.5)
        finally:
            call("DELETE", f"{base}/session/{sid}")

        indexed = sorted(str(p.relative_to(work / "profile"))
                         for p in (work / "profile" / "Subresource Filter").rglob("Ruleset Data"))
        print(f"blocked={result}")
        print(f"indexed ruleset: {indexed if indexed else 'none'}")
        print(f"hosts the server saw: {sorted(set(hosts_seen))}")
        if result is None or result == [None, None]:
            print("proof_macos: the page did not load", file=sys.stderr)
            return 2
        if result == [0, 1] and indexed and "example.org" not in hosts_seen:
            return 0
        return 1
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
        subprocess.run(["pkill", "-9", "-f", f"user-data-dir={work / 'profile'}"], check=False)
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
