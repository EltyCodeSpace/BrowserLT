# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Checks the three Memory Saver levels in Settings > Performance in a
running browser (plan 2026-12-03-sleeping-tab-labels, Task 1; patch 0017).

The levels are named by their idle time ("After 15 minutes (recommended)"),
each with a one-line text, and one line under the options names the tabs that
never become inactive. Per language (en, then nl: the browser is started with
-AppleLanguages "(en)" / "(nl)" for that process only, never a `defaults`
write; that also opens a tab for the address "(nl)", which the test closes) a
fresh profile is opened at chrome://settings/ltBrowser and:
  - the labels of #conservativeButton, #mediumButton and #aggressiveButton
    are the three labels of that language, and the text under each (its
    .cr-secondary-text) is the text of that language. Dutch is read from the
    page: a wrong message id in the .xtb would show English there;
  - #exemptNote holds the exempt line, is visible while Memory Saver is on, and
    is not inside the radio group (a screen reader reads it as plain text, not
    as part of a radio button);
  - #aggressiveButton is the selected level;
  - after the toggle goes off, the options (and so the line) are collapsed.

Usage: settings_labels_macos.py [<app bundle> [<chromedriver>]]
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
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "spaces"))
sys.path.insert(0, str(ROOT / "tests"))
from lt_test_env import (extra_browser_args, headless,  # noqa: E402
                         start_page_args)
from spaces_macos import (Checks, Failed, Session, call, free_port,  # noqa: E402
                          wait_for_exit)

SETTINGS = "chrome://settings/ltBrowser"

COPY = {
    "en": {
        "labels": {
            "conservativeButton": "After 6 hours",
            "mediumButton": "After 4 hours",
            "aggressiveButton": "After 15 minutes (recommended)",
        },
        "texts": {
            "conservativeButton": "Tabs you haven't used for 6 hours become inactive.",
            "mediumButton": "Tabs you haven't used for 4 hours become inactive.",
            "aggressiveButton": "Tabs you haven't used for 15 minutes become inactive.",
        },
        "exempt": "Pinned tabs in the Space you're using, tabs playing sound and "
                  "tabs that update in the background, such as mail and chat, "
                  "stay active. So do tabs you go back to often.",
    },
    "nl": {
        "labels": {
            "conservativeButton": "Na 6 uur",
            "mediumButton": "Na 4 uur",
            "aggressiveButton": "Na 15 minuten (aanbevolen)",
        },
        "texts": {
            "conservativeButton": "Tabbladen die je 6 uur niet gebruikt, worden inactief.",
            "mediumButton": "Tabbladen die je 4 uur niet gebruikt, worden inactief.",
            "aggressiveButton": "Tabbladen die je 15 minuten niet gebruikt, worden inactief.",
        },
        "exempt": "Vastgezette tabbladen in de Space die je gebruikt, tabbladen die "
                  "geluid afspelen en tabbladen die op de achtergrond bijwerken, "
                  "zoals mail en chat, blijven actief. Net als tabbladen waar "
                  "je vaak naar teruggaat.",
    },
}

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

# What the Memory Saver block shows right now.
LOOK = DEEP + """
const page = deep(document, 'settings-memory-page');
if (!page || !page.shadowRoot) return null;
const q = s => page.shadowRoot.querySelector(s);
const toggle = q('#toggleButton'), collapse = q('#radioGroupCollapse');
if (!toggle || !collapse) return null;
const out = {opened: !!collapse.opened, labels: {}, texts: {}, checked: {}};
for (const id of ['conservativeButton', 'mediumButton', 'aggressiveButton']) {
  const b = q('#' + id);
  if (!b) return null;
  out.labels[id] = b.label;
  const t = b.querySelector('.cr-secondary-text');
  out.texts[id] = t ? t.textContent.trim() : null;
  out.checked[id] = !!b.checked;
}
const note = q('#exemptNote');
out.note = note ? {
  text: note.textContent.trim(),
  visible: note.offsetParent !== null,
  inRadioGroup: note.closest('settings-radio-group') !== null,
  afterGroup: !!(note.previousElementSibling &&
                 note.previousElementSibling.classList.contains('memory-saver-radio-group')),
  parentIsCollapse: note.parentElement === collapse,
} : null;
return out;
"""

SWITCH_OFF = DEEP + """
const page = deep(document, 'settings-memory-page');
const toggle = page.shadowRoot.querySelector('#toggleButton');
const sw = toggle.shadowRoot.querySelector('cr-toggle');
if (!sw) return false;
sw.click();
return true;
"""


class Browser:
    """One browser started from its executable, with chromedriver attached."""

    def __init__(self, base, binary, profile, lang):
        dport = free_port()
        subprocess.Popen([str(binary), f"--user-data-dir={profile}", "--use-mock-keychain",
                          "--no-first-run", f"--remote-debugging-port={dport}",
                          "--disable-backgrounding-occluded-windows",
                          "--disable-renderer-backgrounding", *extra_browser_args(),
                          *start_page_args(), "-AppleLanguages", f"({lang})"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.profile = profile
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
        # The about:blank tab is where pages load. The tab for "(lang)" goes.
        for _ in range(40):
            tabs = self.targets()
            blank = [t["targetId"] for t in tabs if t["url"] == "about:blank"]
            stray = [t["targetId"] for t in tabs if f"({lang})" in t["url"]]
            if stray and not blank and headless():
                self.cdp("Target.createTarget", {"url": "about:blank"})
                continue
            if blank and stray:
                break
            time.sleep(0.25)
        if not blank:
            raise RuntimeError(f"no about:blank tab: {tabs}")
        self.s.use(blank[0])
        for tid in stray:
            self.cdp("Target.closeTarget", {"targetId": tid})

    def cdp(self, command, params=None):
        return call("POST", f"{self.url}/goog/cdp/execute",
                    {"cmd": command, "params": params or {}})

    def targets(self):
        return [t for t in self.cdp("Target.getTargets")["targetInfos"] if t["type"] == "page"]

    def js(self, source, *args):
        return call("POST", f"{self.url}/execute/sync", {"script": source, "args": list(args)})

    def look(self, seconds=30, until=None):
        """What the Memory Saver block shows (see LOOK), once it is there
        and `until(look)` holds. The last look when that does not happen."""
        last = None
        for _ in range(seconds * 4):
            last = self.js(LOOK)
            if last is not None and (until is None or until(last)):
                return last
            time.sleep(0.25)
        return last

    def quit(self):
        try:
            call("DELETE", self.url, timeout=10)
        except (RuntimeError, OSError):
            pass
        subprocess.run(["pkill", "-TERM", "-f", f"user-data-dir={self.profile}"], check=False)
        if not wait_for_exit(self.profile):
            raise RuntimeError("the browser did not quit")


def run_language(c, b, lang):
    want = COPY[lang]
    call("POST", f"{b.url}/url", {"url": SETTINGS})
    seen = b.look(until=lambda v: v["note"] is not None or v["labels"]["aggressiveButton"] != "")
    c.need(f"{lang}: the Memory Saver block is on the page", seen is not None)

    for id, label in want["labels"].items():
        c.check(f"{lang}: #{id} label is {label!r}", seen["labels"][id] == label, seen["labels"][id])
    for id, text in want["texts"].items():
        c.check(f"{lang}: #{id} text is {text!r}", seen["texts"][id] == text, seen["texts"][id])

    note = seen["note"]
    c.check(f"{lang}: #exemptNote exists", note is not None)
    if note is not None:
        c.check(f"{lang}: #exemptNote text is the exempt line", note["text"] == want["exempt"], note["text"])
        c.check(f"{lang}: #exemptNote is inside the collapse, right after the radio group",
                note["parentIsCollapse"] and note["afterGroup"], note)
        c.check(f"{lang}: #exemptNote is not inside the radio group", not note["inRadioGroup"], note)
        c.check(f"{lang}: #exemptNote is visible while Memory Saver is on", note["visible"] and seen["opened"], note)

    c.check(f"{lang}: fresh profile has Memory Saver on (options opened)", seen["opened"])
    c.check(f"{lang}: fresh profile has #aggressiveButton selected",
            seen["checked"] == {"conservativeButton": False, "mediumButton": False,
                                "aggressiveButton": True}, seen["checked"])

    c.need(f"{lang}: the toggle can be clicked", b.js(SWITCH_OFF) is True)
    off = b.look(seconds=10, until=lambda v: not v["opened"])
    c.check(f"{lang}: after the toggle goes off, #radioGroupCollapse is not opened",
            off is not None and not off["opened"], off and off["opened"])
    if note is not None:
        off = b.look(seconds=10, until=lambda v: v["note"] is not None and not v["note"]["visible"])
        c.check(f"{lang}: after the toggle goes off, #exemptNote is hidden",
                off is not None and off["note"] is not None and not off["note"]["visible"],
                off and off["note"])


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
        print(f"settings_labels: no app at {app}: {e}", file=sys.stderr)
        return 2
    if not driver.exists():
        print(f"settings_labels: no chromedriver at {driver}", file=sys.stderr)
        return 2
    if subprocess.run(["pgrep", "-f", f"{app}/Contents/"], stdout=subprocess.DEVNULL).returncode == 0:
        print(f"settings_labels: {app} is already running; quit it first", file=sys.stderr)
        return 2
    sys.stdout.reconfigure(line_buffering=True)
    print(f"app: {app}")

    work = pathlib.Path(tempfile.mkdtemp(prefix="browserlt-sleeping-labels-"))
    profiles = {lang: work / f"profile-{lang}" for lang in COPY}
    driver_proc = None
    c = Checks()
    total = [0]
    check = c.check

    def counted(*args, **kwargs):
        total[0] += 1
        return check(*args, **kwargs)

    c.check = counted
    try:
        dport = free_port()
        driver_proc = subprocess.Popen([str(driver), f"--port={dport}"],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(2)
        base = f"http://127.0.0.1:{dport}"

        for lang in COPY:
            print(f"-- {lang} (fresh profile)")
            b = Browser(base, binary, profiles[lang], lang)
            try:
                run_language(c, b, lang)
            except Failed:
                pass
            finally:
                b.quit()

        print(f"settings_labels: {f'PASS ({total[0]} checks)' if not c.failed else f'FAIL ({c.failed} of {total[0]} checks)'}")
        return 0 if not c.failed else 1
    except Exception as e:  # the test itself failed to run
        print(f"settings_labels: could not run: {type(e).__name__}: {e}")
        print(f"settings_labels: {type(e).__name__}: {e}", file=sys.stderr)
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
