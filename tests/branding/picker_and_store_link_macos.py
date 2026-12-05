# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Checks patch 0020 in a running browser: LT's logo on the profile picker and
the Chrome Web Store link on chrome://extensions.

One browser through chromedriver, with a fresh temporary profile
(--use-mock-keychain, --no-first-run). No page outside the browser is loaded.
  - chrome://profile-picker: <img id="pickerLogo"> (inside
    profile-picker-main-view's shadow root) has src picker_logo.png, has
    loaded, and is 128 px wide; its pixels, drawn on a canvas in the page,
    are those of branding/icon/logo_128.png (so the logo is LT's, not
    Chromium's). Needs Pillow to decode that file.
  - chrome://extensions, in a wide window (narrow ones move the sidebar into
    a drawer): extensions-sidebar has #moreExtensions, and the link in
    #discover-more-text goes to https://chromewebstore.google.com/category/
    extensions (exact host and path: a domain-substituted host fails) and
    opens in a new tab.

Usage: picker_and_store_link_macos.py [<app bundle> [<chromedriver>]]
Defaults: $LT_APP, else build/LT Browser-test.app; $LT_CHROMEDRIVER, else
third_party/ungoogled-chromium-macos/build/src/out/Default/chromedriver.

Exit 0 when every check passed, 1 when one failed, 2 when the test could not
run (the app is already running, the browser or chromedriver did not start, a
page did not answer).
"""

import base64
import os
import pathlib
import plistlib
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "spaces"))
from spaces_macos import Checks, Failed, Session, call, free_port  # noqa: E402

from PIL import Image  # python3 -m pip install pillow

LOGO = ROOT / "branding" / "icon" / "logo_128.png"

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

PICKER = DEEP + """
const img = deep(document, '#pickerLogo');
if (!img) return null;
return {src: img.getAttribute('src'), url: img.src, complete: img.complete,
        width: img.naturalWidth, height: img.naturalHeight};
"""

# The pixels of #pickerLogo as decoded by the page (RGBA, 128x128), base64.
# A canvas, because the page's CSP has no connect-src for fetch().
LOGO_PIXELS = DEEP + """
const img = deep(document, '#pickerLogo');
const c = document.createElement('canvas');
c.width = img.naturalWidth; c.height = img.naturalHeight;
const g = c.getContext('2d');
g.drawImage(img, 0, 0);
let s = '';
for (const x of g.getImageData(0, 0, c.width, c.height).data) s += String.fromCharCode(x);
return btoa(s);
"""


def same_pixels(got, want, tolerance=3):
    """RGBA bytes equal, colour within `tolerance` where the canvas's
    premultiplied alpha may round; colour is ignored where alpha is 0."""
    worst = 0
    for i in range(0, len(want), 4):
        if got[i + 3] != want[i + 3]:
            return False, f"alpha differs at pixel {i // 4}"
        if want[i + 3]:
            worst = max(worst, *(abs(got[i + k] - want[i + k]) for k in range(3)))
    return worst <= tolerance, f"largest colour difference {worst}"


STORE = DEEP + """
const bar = deep(document, 'extensions-sidebar');
if (!bar || !bar.shadowRoot) return null;
const more = bar.shadowRoot.querySelector('#moreExtensions');
if (!more) return {more: false};
const a = more.querySelector('#discover-more-text a');
return {more: true, visible: more.offsetParent !== null,
        text: more.textContent.replace(/\\s+/g, ' ').trim(),
        href: a ? a.href : null, target: a ? a.getAttribute('target') : null};
"""


def wait_for(s, source, until, seconds=30):
    last = None
    for _ in range(seconds * 4):
        last = call("POST", f"{s.url}/execute/sync", {"script": source, "args": []})
        if last is not None and until(last):
            return last
        time.sleep(0.25)
    return last


def run_picker(c, s):
    print("-- chrome://profile-picker")
    call("POST", f"{s.url}/url", {"url": "chrome://profile-picker"})
    seen = wait_for(s, PICKER, lambda v: v["complete"] and v["width"] > 0)
    c.need("the picker has #pickerLogo", seen is not None)
    c.check("#pickerLogo src is picker_logo.png", seen["src"] == "picker_logo.png", seen)
    c.check("#pickerLogo has loaded, 128 px wide", seen["complete"] and seen["width"] == 128
            and seen["height"] == 128, seen)
    got = base64.b64decode(call("POST", f"{s.url}/execute/sync",
                                {"script": LOGO_PIXELS, "args": []}))
    want = Image.open(LOGO).convert("RGBA").tobytes()
    ok, detail = (same_pixels(got, want) if len(got) == len(want)
                  else (False, f"{len(got)} bytes vs {len(want)}"))
    c.check("#pickerLogo shows branding/icon/logo_128.png (pixel for pixel)", ok, detail)


def run_store_link(c, s):
    print("-- chrome://extensions")
    call("POST", f"{s.url}/window/rect", {"width": 1400, "height": 900})
    call("POST", f"{s.url}/url", {"url": "chrome://extensions"})
    seen = wait_for(s, STORE, lambda v: v["more"] and v["href"])
    c.need("the sidebar has #moreExtensions with a link", bool(seen and seen["more"] and seen["href"]),
           seen)
    u = urllib.parse.urlsplit(seen["href"])
    c.check("the link goes to https://chromewebstore.google.com/category/extensions",
            (u.scheme, u.netloc, u.path) == ("https", "chromewebstore.google.com",
                                              "/category/extensions"), seen["href"])
    c.check("the link opens in a new tab", seen["target"] == "_blank", seen["target"])
    c.check("the line is visible and names the Chrome Web Store",
            seen["visible"] and "Chrome Web Store" in seen["text"], seen)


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
        print(f"picker_and_store_link: no app at {app}: {e}", file=sys.stderr)
        return 2
    if not driver.exists():
        print(f"picker_and_store_link: no chromedriver at {driver}", file=sys.stderr)
        return 2
    if subprocess.run(["pgrep", "-f", f"{app}/Contents/"], stdout=subprocess.DEVNULL).returncode == 0:
        print(f"picker_and_store_link: {app} is already running; quit it first", file=sys.stderr)
        return 2
    sys.stdout.reconfigure(line_buffering=True)
    print(f"app: {app}")

    work = pathlib.Path(tempfile.mkdtemp(prefix="browserlt-picker-store-"))
    profile = work / "profile"
    driver_proc = None
    s = None
    c = Checks()
    try:
        dport = free_port()
        driver_proc = subprocess.Popen([str(driver), f"--port={dport}"],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(2)
        s = Session(f"http://127.0.0.1:{dport}", binary, profile)
        for run in (run_picker, run_store_link):
            try:
                run(c, s)
            except Failed:
                pass
        print(f"picker_and_store_link: {'PASS' if not c.failed else f'FAIL ({c.failed})'}")
        return 0 if not c.failed else 1
    except Exception as e:  # the test itself failed to run
        print(f"picker_and_store_link: could not run: {type(e).__name__}: {e}")
        return 2
    finally:
        if s is not None:
            try:
                s.quit()
            except (RuntimeError, OSError):
                pass
        if driver_proc is not None:
            driver_proc.terminate()
            try:
                driver_proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                driver_proc.kill()
        # Only this run's browser: its processes carry this run's profile path.
        subprocess.run(["pkill", "-9", "-f", f"user-data-dir={profile}"], check=False)
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
