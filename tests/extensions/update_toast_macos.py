# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Checks the toast that the "Update" button of chrome://extensions ends with
(patch 0008). No update check reaches the network in this build, so the toast
must not say that extensions were updated: it says what the button did
(reloaded the unpacked extensions) and what it cannot do.

Per language (en, then nl: the browser is started with -AppleLanguages
"(en)" / "(nl)" for that process only, never a `defaults` write) a fresh
profile opens chrome://extensions and the string behind the toast
(toolbarUpdateDone, the text extensions-toolbar shows) is read from the page,
so a wrong message id in the .xtb shows up as English in the Dutch run.

Usage: update_toast_macos.py [<app bundle> [<chromedriver>]]
Defaults: $LT_APP, else build/LT Browser-test.app; $LT_CHROMEDRIVER, else
third_party/ungoogled-chromium-macos/build/src/out/Default/chromedriver.

Exit 0 when every check passed, 1 when one failed, 2 when the test could not
run (the app is already running, the browser or chromedriver did not start, a
page did not answer).
"""

import os
import pathlib
import plistlib
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "sleeping"))
sys.path.insert(0, str(ROOT / "tests" / "spaces"))
sys.path.insert(0, str(ROOT / "tests"))
from settings_labels_macos import Browser  # noqa: E402
from spaces_macos import Checks, Failed, call, free_port  # noqa: E402

PAGE = "chrome://extensions"

WANT = {
    "en": "Unpacked extensions reloaded. LT Browser can't update store extensions.",
    "nl": "Uitgepakte extensies opnieuw geladen. "
          "LT Browser kan extensies uit de store niet bijwerken.",
}

# The text of the toast, from the toolbar element itself (the same
# this.i18n('toolbarUpdateDone') call that shows it).
READ = """
function deep(root, sel) {
  const r = root.querySelector(sel);
  if (r) return r;
  for (const el of root.querySelectorAll('*')) {
    if (el.shadowRoot) { const f = deep(el.shadowRoot, sel); if (f) return f; }
  }
  return null;
}
const toolbar = deep(document, 'extensions-toolbar');
return toolbar ? toolbar.i18n('toolbarUpdateDone') : null;
"""


def run_language(c, b, lang):
    call("POST", f"{b.url}/url", {"url": PAGE})
    seen = None
    for _ in range(120):
        seen = b.js(READ)
        if seen:
            break
        time.sleep(0.25)
    c.need(f"{lang}: chrome://extensions has its toolbar", seen is not None)
    c.check(f"{lang}: the Update toast says {WANT[lang]!r}", seen == WANT[lang], seen)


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
        print(f"update_toast: no app at {app}: {e}", file=sys.stderr)
        return 2
    if not driver.exists():
        print(f"update_toast: no chromedriver at {driver}", file=sys.stderr)
        return 2
    if subprocess.run(["pgrep", "-f", f"{app}/Contents/"], stdout=subprocess.DEVNULL).returncode == 0:
        print(f"update_toast: {app} is already running; quit it first", file=sys.stderr)
        return 2
    sys.stdout.reconfigure(line_buffering=True)
    print(f"app: {app}")

    work = pathlib.Path(tempfile.mkdtemp(prefix="browserlt-update-toast-"))
    profiles = {lang: work / f"profile-{lang}" for lang in WANT}
    driver_proc = None
    c = Checks()
    try:
        dport = free_port()
        driver_proc = subprocess.Popen([str(driver), f"--port={dport}"],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(2)
        base = f"http://127.0.0.1:{dport}"

        for lang in WANT:
            print(f"-- {lang} (fresh profile)")
            b = Browser(base, binary, profiles[lang], lang)
            try:
                run_language(c, b, lang)
            except Failed:
                pass
            finally:
                b.quit()

        print(f"update_toast: {'PASS' if not c.failed else f'FAIL ({c.failed} failed)'}")
        return 0 if not c.failed else 1
    except Exception as e:  # the test itself failed to run
        print(f"update_toast: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    finally:
        if driver_proc is not None:
            driver_proc.terminate()
            try:
                driver_proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                driver_proc.kill()
        # Only this run's browsers: their processes carry this run's profile paths.
        for profile in profiles.values():
            subprocess.run(["pkill", "-9", "-f", f"user-data-dir={profile}"], check=False)
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
