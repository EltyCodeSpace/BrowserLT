# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Counts background extension update checks, without any store.

Builds a minimal extension whose manifest has
"update_url": "http://127.0.0.1:<port>/update.xml", packs it into a signed
CRX3 file (key and signature from the openssl command line tool), and serves
that port locally, counting every request to it (any method, any path).

Run 1 (install): the CRX is installed into a fresh profile through
<user-data-dir>/External Extensions/<id>.json ("external_crx"), which is a
local file install: no network request is needed for it. Nothing seen in run 1
is counted.

Run 2 (measure): the same profile is started again and left alone for 60 s.
Then, in the default mode only, the manual "Update" button of
chrome://extensions is exercised (chrome.developerPrivate.autoUpdate, the call
behind the button).

Two things are counted, because on this base the network count alone cannot
tell a patched browser from an unpatched one:
  update_requests  requests that reach the local server. On ungoogled-chromium
                   157 this is 0 even without BrowserLT's patch:
                   disable-webstore-urls.patch removed the loop in
                   ExtensionDownloader::DoStartAllPending that starts its
                   fetches, and block-requests.patch makes update_client's
                   UpdateCheckerImpl::CheckForUpdates return at once. Kept so
                   the test catches it if either cut is ever undone.
  update_checks    update checks the browser starts, read from its own log
                   ("Starting update check", VLOG(2) in extension_updater.cc,
                   enabled with --vmodule). This is what BrowserLT's patch
                   changes.

The browser is driven by chromedriver with two of its default switches
removed: with --disable-background-networking the browser sends no update
requests at all, manual ones included; with --disable-default-apps it ignores
External Extensions, so nothing installs.

Usage: update_check_macos.py <app bundle> <chromedriver> [--opt-in]

  default   prints update_requests, update_checks (both automatic, run 2),
            manual_checks and manual_requests; exit 0 when there was no
            automatic request or check and the manual call started a check,
            else 1.
  --opt-in  sets browserlt.extensions.auto_update to true in the fresh
            profile's Preferences before the first launch; exit 0 when run 2
            started an automatic check or sent a request, else 1.

Exit 2 when the test could not run (the app is already running, the extension
did not install, a switch could not be removed).
"""

import hashlib
import http.server
import json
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
import urllib.error
import urllib.request
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from lt_test_env import extra_browser_args  # noqa: E402

MEASURE_SECONDS = 60
VERSION = "1.0"
CHECK_LINE = "Starting update check"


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


def proto_bytes(field, value):
    """One length-delimited protobuf field (wire type 2)."""
    def varint(n):
        out = bytearray()
        while True:
            b = n & 0x7F
            n >>= 7
            out.append(b | (0x80 if n else 0))
            if not n:
                return bytes(out)
    return varint((field << 3) | 2) + varint(len(value)) + value


def pack_crx3(ext_dir, work):
    """Packs ext_dir into a CRX3 file. Returns (crx path, extension id)."""
    key = work / "key.pem"
    subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt",
                    "rsa_keygen_bits:2048", "-out", str(key)],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    public_key = subprocess.run(["openssl", "pkey", "-in", str(key), "-pubout", "-outform", "DER"],
                                check=True, capture_output=True).stdout
    archive = work / "ext.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(ext_dir.iterdir()):
            z.write(f, f.name)
    zip_bytes = archive.read_bytes()
    crx_id = hashlib.sha256(public_key).digest()[:16]
    signed_data = proto_bytes(1, crx_id)                      # SignedData.crx_id
    to_sign = (b"CRX3 SignedData\x00" + struct.pack("<I", len(signed_data))
               + signed_data + zip_bytes)
    signature = subprocess.run(["openssl", "dgst", "-sha256", "-sign", str(key)],
                               input=to_sign, check=True, capture_output=True).stdout
    proof = proto_bytes(1, public_key) + proto_bytes(2, signature)  # AsymmetricKeyProof
    header = proto_bytes(2, proof) + proto_bytes(10000, signed_data)  # CrxFileHeader
    crx = work / "ext.crx"
    crx.write_bytes(b"Cr24" + struct.pack("<II", 3, len(header)) + header + zip_bytes)
    ext_id = "".join(chr(ord("a") + int(c, 16)) for c in crx_id.hex())
    return crx, ext_id


def browser_command_lines(profile):
    out = subprocess.run(["ps", "-axww", "-o", "command="], capture_output=True, text=True).stdout
    return [line for line in out.splitlines()
            if f"--user-data-dir={profile}" in line and "--type=" not in line]


def wait_for_exit(profile, seconds=30):
    for _ in range(seconds * 2):
        if subprocess.run(["pgrep", "-f", f"user-data-dir={profile}"],
                          stdout=subprocess.DEVNULL).returncode != 0:
            return True
        time.sleep(0.5)
    return False


def installed_in_prefs(profile, ext_id):
    for name in ("Secure Preferences", "Preferences"):
        f = profile / "Default" / name
        if f.exists():
            settings = json.loads(f.read_text()).get("extensions", {}).get("settings", {})
            if ext_id in settings:
                return settings[ext_id]
    return None


def checks_started(log):
    if not log.exists():
        return 0
    return sum(CHECK_LINE in line for line in log.read_text(errors="replace").splitlines())


def main(argv):
    if len(argv) not in (3, 4) or (len(argv) == 4 and argv[3] != "--opt-in"):
        print(__doc__, file=sys.stderr)
        return 2
    opt_in = len(argv) == 4
    app, driver = (pathlib.Path(p).resolve() for p in argv[1:3])
    with open(app / "Contents" / "Info.plist", "rb") as f:
        binary = app / "Contents" / "MacOS" / plistlib.load(f)["CFBundleExecutable"]
    if subprocess.run(["pgrep", "-f", f"{app}/Contents/"], stdout=subprocess.DEVNULL).returncode == 0:
        print(f"update_check: {app} is already running; quit it first", file=sys.stderr)
        return 2

    work = pathlib.Path(tempfile.mkdtemp(prefix="browserlt-extupdate-"))
    profile = work / "profile"
    driver_proc = None
    server = None
    try:
        # 1. The local update server: counts every request, answers "no update".
        port = free_port()
        hits = []  # (phase, method, path)
        phase = ["install"]
        ext_id_box = [""]

        class Handler(http.server.BaseHTTPRequestHandler):
            def answer(self):
                length = int(self.headers.get("Content-Length") or 0)
                if length:
                    self.rfile.read(length)
                hits.append((phase[0], self.command, self.path))
                body = ('<?xml version="1.0" encoding="UTF-8"?>'
                        '<gupdate xmlns="http://www.google.com/update2/response" protocol="2.0">'
                        f'<app appid="{ext_id_box[0]}" status="ok">'
                        '<updatecheck status="noupdate"/></app></gupdate>').encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/xml")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_GET = do_POST = do_HEAD = answer

            def log_message(self, *a):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()

        # 2. The extension, packed, and the external-extension file that installs it.
        ext_dir = work / "ext"
        ext_dir.mkdir()
        (ext_dir / "manifest.json").write_text(json.dumps({
            "manifest_version": 3, "name": "BrowserLT update check probe",
            "version": VERSION, "update_url": f"http://127.0.0.1:{port}/update.xml"}))
        crx, ext_id = pack_crx3(ext_dir, work)
        ext_id_box[0] = ext_id
        external = profile / "External Extensions"
        external.mkdir(parents=True)
        (external / f"{ext_id}.json").write_text(json.dumps(
            {"external_crx": str(crx), "external_version": VERSION}))
        print(f"extension id: {ext_id}")
        if opt_in:
            (profile / "Default").mkdir()
            seeded = {"browserlt": {"extensions": {"auto_update": True}}}
            (profile / "Default" / "Preferences").write_text(json.dumps(seeded))
            print(f"seeded Preferences: {json.dumps(seeded)}")

        dport = free_port()
        driver_proc = subprocess.Popen([str(driver), f"--port={dport}"],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(2)
        base = f"http://127.0.0.1:{dport}"

        def start(log):
            caps = {"capabilities": {"alwaysMatch": {"goog:chromeOptions": {
                "binary": str(binary),
                "excludeSwitches": ["disable-background-networking", "disable-default-apps"],
                "args": [f"--user-data-dir={profile}", "--use-mock-keychain", "--no-first-run",
                         "--enable-logging", f"--log-file={log}",
                         "--vmodule=extension_updater=2", *extra_browser_args()]}}}}
            sid = call("POST", f"{base}/session", caps)["sessionId"]
            lines = browser_command_lines(profile)
            if not lines or any(s in l for l in lines for s in (
                    "--disable-background-networking", "--disable-default-apps")):
                raise RuntimeError(f"browser command line has a removed switch or was not found: {lines}")
            return sid

        def stop(sid):
            call("DELETE", f"{base}/session/{sid}")
            if not wait_for_exit(profile):
                raise RuntimeError("the browser did not quit")

        # 3. Run 1: install.
        sid = start(work / "run1.log")
        ext_path = profile / "Default" / "Extensions" / ext_id
        for _ in range(120):
            if ext_path.is_dir():
                break
            time.sleep(0.5)
        time.sleep(5)  # let the install finish and the prefs be written
        stop(sid)
        settings = installed_in_prefs(profile, ext_id)
        print(f"run 1 (install, not counted): installed={ext_path.is_dir()} "
              f"location={settings.get('location') if settings else None} "
              f"requests={len(hits)} checks={checks_started(work / 'run1.log')}")
        if not ext_path.is_dir() or settings is None:
            print("update_check: the extension did not install", file=sys.stderr)
            return 2

        # 4. Run 2: measure.
        phase[0] = "measure"
        log = work / "run2.log"
        sid = start(log)
        time.sleep(MEASURE_SECONDS)
        auto = [h for h in hits if h[0] == "measure"]
        auto_checks = checks_started(log)
        print(f"run 2 automatic requests: {auto}")
        print(f"update_requests={len(auto)}")
        print(f"update_checks={auto_checks}")
        manual, manual_checks = [], 0
        if not opt_in:
            # 5. The manual "Update" button's call. Started, not awaited.
            phase[0] = "manual"
            call("POST", f"{base}/session/{sid}/url", {"url": "chrome://extensions"})
            result = call("POST", f"{base}/session/{sid}/execute/sync", {"script": """
                chrome.developerPrivate.autoUpdate();
                return 'started';
            """, "args": []})
            print(f"manual update call: {result}")
            for _ in range(40):
                manual = [h for h in hits if h[0] == "manual"]
                manual_checks = checks_started(log) - auto_checks
                if manual and manual_checks:
                    break
                time.sleep(0.5)
        stop(sid)

        if opt_in:
            return 0 if auto or auto_checks else 1
        print(f"manual_checks={manual_checks}")
        print(f"manual_requests={len(manual)}")
        return 0 if not auto and not auto_checks and manual_checks else 1
    except Exception as e:  # the test itself failed to run
        print(f"update_check: {type(e).__name__}: {e}", file=sys.stderr)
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
