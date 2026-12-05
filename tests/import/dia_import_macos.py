# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Checks Settings > Import bookmarks and settings with a made-up Dia profile
(plan 2026-12-03-webstore-and-dia-import, Task 2; patch 0019).

Never reads the user's Dia data: each run builds a Dia user data folder in a
temporary folder (tests/import/dia_fixture.py) and starts LT with
--browserlt-dia-user-data-dir=<that folder>, a fresh --user-data-dir,
--use-mock-keychain and --no-first-run.

Per language (en, then nl: -AppleLanguages "(en)" / "(nl)" for that process
only, never a `defaults` write; that also opens a tab for "(nl)", which the
test closes), with a fresh fixture and a fresh profile:
  - chrome://settings/importData lists "Dia — Work", "Dia — Personal",
    "Dia — Profile 3" (no name in Local State: the folder name) and
    "Dia — Travel", in Local State's `profiles_order` (folder-name order would
    put Travel second); not "Dia — Gone" (its folder does not exist), "Dia —
    Temp" (ephemeral) or "Dia — Hidden" (omitted from the profile list); all
    before the last entry (the bookmarks file);
  - a Dia entry offers history and bookmarks, nothing else;
  - importing "Dia — Work" with history and bookmarks succeeds, while the test
    holds the fixture's History open with a shared read lock (a running Dia
    holds an exclusive one; the copy ignores SQLite's advisory locks anyway);
  - chrome://history then shows the two visible rows with their titles and
    not the hidden one;
  - the profile's bookmarks (its Bookmarks file, polled until written) hold
    the bar link, the nested folders with the deep link, the other link, and
    a folder "Extensions from Dia" ("Extensies uit Dia" in Dutch) with exactly
    two Chrome Web Store links (https://chromewebstore.google.com/detail/<id>):
    the extension named by its newest version's manifest, and the __MSG_ one
    named by its ID; no link for the Chromium component extension;
  - the fixture's History file has the same bytes and mtime as before;
  - importing "Dia — Personal", whose History was caught in the middle of a
    commit (uncommitted pages in the file, the originals in a hot
    History-journal beside it), succeeds and brings only the committed rows
    with their committed titles, and leaves both files unchanged;
  - importing "Dia — Profile 3" (no History, no Bookmarks) ends in the
    dialog's success state, the browser still answers, and the bookmarks and
    history are unchanged.

Usage: dia_import_macos.py [<app bundle> [<chromedriver>]]
Defaults: $LT_APP, else build/LT Browser-test.app; $LT_CHROMEDRIVER, else
third_party/ungoogled-chromium-macos/build/src/out/Default/chromedriver.

Exit 0 when every check passed, 1 when one failed, 2 when the test could not
run (the app is already running, the browser or chromedriver did not start, a
page did not answer).
"""

import hashlib
import json
import os
import pathlib
import plistlib
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "spaces"))
sys.path.insert(0, str(ROOT / "tests" / "import"))
sys.path.insert(0, str(ROOT / "tests"))
from lt_test_env import (extra_browser_args, headless,  # noqa: E402
                         start_page_args)
import dia_fixture as fx  # noqa: E402
from spaces_macos import (Checks, Failed, Session, call, free_port,  # noqa: E402
                          wait_for_exit)

IMPORT_PAGE = "chrome://settings/importData"
HISTORY_PAGE = "chrome://history"

EXTENSIONS_FOLDER = {"en": "Extensions from Dia", "nl": "Extensies uit Dia"}

DEEP = """
function deep(root, sel) {
  const r = root.querySelector(sel);
  if (r) return r;
  for (const el of root.querySelectorAll('*')) {
    if (el.shadowRoot) { const f = deep(el.shadowRoot, sel); if (f) return f; }
  }
  return null;
}
function deepAll(root, sel, out) {
  out = out || [];
  for (const el of root.querySelectorAll(sel)) out.push(el);
  for (const el of root.querySelectorAll('*')) {
    if (el.shadowRoot) deepAll(el.shadowRoot, sel, out);
  }
  return out;
}
"""

# The import dialog: its entries, which checkboxes show, and its status.
DIALOG = DEEP + """
const d = deep(document, 'settings-import-data-dialog');
if (!d || !d.shadowRoot) return null;
const sel = d.shadowRoot.querySelector('#browserSelect');
if (!sel || sel.options.length === 0) return null;
const boxes = {};
for (const b of d.shadowRoot.querySelectorAll('settings-checkbox')) {
  boxes[b.id] = {hidden: b.hidden, checked: !!b.checked};
}
return {
  entries: Array.from(sel.options).map(o => o.textContent.trim()),
  selected: sel.selectedIndex,
  boxes: boxes,
  status: d.importStatus_,
  importDisabled: !!(d.shadowRoot.querySelector('#import') || {}).disabled,
};
"""

SELECT = DEEP + """
const d = deep(document, 'settings-import-data-dialog');
const sel = d.shadowRoot.querySelector('#browserSelect');
const i = Array.from(sel.options).findIndex(o => o.textContent.trim() === arguments[0]);
if (i < 0) return false;
sel.selectedIndex = i;
sel.dispatchEvent(new Event('change'));
return true;
"""

# Ticks the shown checkboxes (history, bookmarks) and presses Import.
IMPORT = DEEP + """
const d = deep(document, 'settings-import-data-dialog');
for (const b of d.shadowRoot.querySelectorAll('settings-checkbox')) {
  if (!b.hidden && !b.checked) b.checked = true;
}
d.updateImportDataTypesSelected_();
const button = d.shadowRoot.querySelector('#import');
if (!button || button.disabled) return false;
button.click();
return true;
"""

HISTORY = DEEP + """
const items = deepAll(document, 'history-item');
return items.filter(i => i.item).map(i => ({url: i.item.url, title: i.item.title}));
"""


class Browser:
    """One browser started from its executable, with chromedriver attached."""

    def __init__(self, base, binary, profile, lang, dia_dir):
        dport = free_port()
        subprocess.Popen([str(binary), f"--user-data-dir={profile}", "--use-mock-keychain",
                          "--no-first-run", f"--remote-debugging-port={dport}",
                          f"--browserlt-dia-user-data-dir={dia_dir}",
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

    def go(self, url):
        call("POST", f"{self.url}/url", {"url": url})

    def js(self, source, *args):
        return call("POST", f"{self.url}/execute/sync", {"script": source, "args": list(args)})

    def poll(self, source, until, seconds=30, *args):
        last = None
        for _ in range(seconds * 4):
            last = self.js(source, *args)
            if last is not None and until(last):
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


def file_state(path):
    st = path.stat()
    return hashlib.sha256(path.read_bytes()).hexdigest(), st.st_mtime_ns, st.st_size


def read_bookmarks(profile):
    try:
        return json.loads((profile / "Default" / "Bookmarks").read_text())
    except (OSError, ValueError):
        return None


def walk(node, path=()):
    """Yields (path of folder titles, node) for every node under `node`."""
    for child in node.get("children", []):
        yield path, child
        if child.get("type") == "folder":
            yield from walk(child, path + (child.get("name"),))


def all_nodes(bookmarks):
    out = []
    for root in (bookmarks or {}).get("roots", {}).values():
        if isinstance(root, dict):
            out.extend(walk(root, (root.get("name"),)))
    return out


def find_folder(nodes, name):
    return [n for _p, n in nodes if n.get("type") == "folder" and n.get("name") == name]


def summary(bookmarks):
    """What the test compares before and after the second import."""
    return sorted((tuple(p), n.get("type"), n.get("name"), n.get("url"))
                  for p, n in all_nodes(bookmarks))


def import_entry(c, b, lang, entry):
    """Opens the import dialog, imports `entry` with what it offers, and
    returns the dialog state after the import ended."""
    b.go(IMPORT_PAGE)
    seen = b.poll(DIALOG, lambda v: v["entries"])
    c.need(f"{lang}: the import dialog lists sources", seen is not None, seen)
    c.need(f"{lang}: {entry!r} can be selected", b.js(SELECT, entry) is True, seen["entries"])
    chosen = b.poll(DIALOG, lambda v: v["entries"][v["selected"]] == entry
                    and not v["boxes"]["importDialogHistory"]["hidden"], 10)
    c.check(f"{lang}: {entry!r} offers history and bookmarks only",
            chosen is not None
            and {k for k, v in chosen["boxes"].items() if not v["hidden"]}
            == {"importDialogHistory", "importDialogBookmarks"},
            chosen and chosen["boxes"])
    c.need(f"{lang}: Import can be pressed for {entry!r}", b.js(IMPORT) is True, chosen)
    done = b.poll(DIALOG, lambda v: v["status"] in ("succeeded", "failed"), 60)
    return done


def run_language(c, b, lang, dia_dir, profile):
    history_file = dia_dir / "Default" / "History"
    before = file_state(history_file)

    # The dialog's list.
    b.go(IMPORT_PAGE)
    seen = b.poll(DIALOG, lambda v: any(e.startswith("Dia") for e in v["entries"]), 30)
    entries = seen["entries"] if seen else []
    dia = [e for e in entries if e.startswith("Dia")]
    c.need(f"{lang}: the import dialog lists the Dia profiles {fx.EXPECTED_ENTRIES}",
           dia == fx.EXPECTED_ENTRIES, entries)
    for absent, why in fx.ABSENT_ENTRIES.items():
        c.check(f"{lang}: {absent!r} ({why}) is not listed", absent not in entries, entries)
    c.check(f"{lang}: the Dia entries come before the last entry (the bookmarks file)",
            entries and entries[-1] not in dia, entries)

    # Import Work while History is held open with a shared read lock.
    holder = sqlite3.connect(history_file)
    try:
        holder.execute("PRAGMA locking_mode=EXCLUSIVE")
        holder.execute("SELECT count(*) FROM urls").fetchall()
        done = import_entry(c, b, lang, "Dia — Work")
    finally:
        holder.close()
    c.need(f"{lang}: importing 'Dia — Work' succeeds", done is not None and done["status"] == "succeeded",
           done)
    c.check(f"{lang}: the fixture's History has the same bytes and mtime as before",
            file_state(history_file) == before, (before, file_state(history_file)))
    c.check(f"{lang}: no copy or journal of History was left in the Dia profile",
            sorted(p.name for p in (dia_dir / "Default").iterdir())
            == ["Bookmarks", "Extensions", "History", "Preferences"],
            sorted(p.name for p in (dia_dir / "Default").iterdir()))

    # History, as chrome://history shows it.
    b.go(HISTORY_PAGE)
    rows = b.poll(HISTORY, lambda v: set(fx.VISIBLE_HISTORY) <= {r["url"] for r in v}, 30)
    rows = rows or []
    shown = {r["url"]: r["title"] for r in rows}
    for url, title in fx.VISIBLE_HISTORY.items():
        c.check(f"{lang}: history shows {url} titled {title!r}", shown.get(url) == title, shown.get(url))
    for url in fx.HIDDEN_HISTORY:
        c.check(f"{lang}: history does not show the hidden row {url}", url not in shown, shown)

    # Bookmarks, from the profile's Bookmarks file (written a few seconds
    # after the change).
    folder_name = EXTENSIONS_FOLDER[lang]
    bookmarks = None
    for _ in range(120):
        bookmarks = read_bookmarks(profile)
        if find_folder(all_nodes(bookmarks), folder_name):
            break
        time.sleep(0.25)
    nodes = all_nodes(bookmarks)
    urls = {n.get("url"): (p, n.get("name")) for p, n in nodes if n.get("type") == "url"}
    for title, url in (fx.BAR_LINK, fx.OTHER_LINK, fx.DEEP_LINK):
        c.check(f"{lang}: bookmark {title!r} ({url}) was imported",
                url in urls and urls[url][1] == title, urls.get(url))
    deep_path = urls.get(fx.DEEP_LINK[1], ((), None))[0]
    c.check(f"{lang}: the deep link sits in {' > '.join(fx.NESTED_FOLDERS)}",
            tuple(deep_path[-2:]) == tuple(fx.NESTED_FOLDERS), deep_path)
    # Entries not on the bar go into a folder named like the source.
    other_path = urls.get(fx.OTHER_LINK[1], ((), None))[0]
    c.check(f"{lang}: the other link sits in the import folder 'Dia — Work'",
            "Dia — Work" in other_path, other_path)
    bar = [n for n in (bookmarks or {}).get("roots", {}).get("bookmark_bar", {}).get("children", [])]
    c.check(f"{lang}: the Dia bar link is on LT's (empty before) bookmarks bar",
            any(n.get("url") == fx.BAR_LINK[1] for n in bar), [n.get("name") for n in bar])

    folders = find_folder(nodes, folder_name)
    c.check(f"{lang}: one bookmarks folder {folder_name!r}", len(folders) == 1, len(folders))
    other_lang = [n for lg, n in EXTENSIONS_FOLDER.items() if lg != lang]
    c.check(f"{lang}: no folder named {other_lang}",
            not any(find_folder(nodes, n) for n in other_lang))
    links = {}
    if folders:
        links = {n.get("name"): n.get("url") for n in folders[0].get("children", [])}
    c.check(f"{lang}: {folder_name!r} holds exactly the two store links {fx.EXPECTED_EXTENSION_LINKS}",
            links == fx.EXPECTED_EXTENSION_LINKS, links)
    c.check(f"{lang}: no link for the component extension {fx.EXT_COMPONENT}",
            not any(fx.EXT_COMPONENT in (u or "") for u in urls), [u for u in urls if fx.EXT_COMPONENT in u])
    c.check(f"{lang}: every store link uses the host chromewebstore.google.com",
            all(u.startswith("https://chromewebstore.google.com/detail/") for u in links.values()) and links,
            links)

    # Personal: its History was caught mid-commit (hot journal beside it).
    torn = dia_dir / "Profile 2"
    torn_before = {n: file_state(torn / n) for n in ("History", "History-journal")}
    done = import_entry(c, b, lang, "Dia — Personal")
    c.check(f"{lang}: importing 'Dia — Personal' (History mid-commit, hot journal) succeeds",
            done is not None and done["status"] == "succeeded", done)
    c.check(f"{lang}: Personal's History and History-journal have the same bytes and mtime as before",
            {n: file_state(torn / n) for n in torn_before} == torn_before)
    c.check(f"{lang}: nothing was added to or left in Personal's folder",
            sorted(p.name for p in torn.iterdir()) == ["History", "History-journal", "Preferences"],
            sorted(p.name for p in torn.iterdir()))
    b.go(HISTORY_PAGE)
    rows = b.poll(HISTORY, lambda v: set(fx.TORN_COMMITTED) <= {r["url"] for r in v}, 30) or []
    shown = {r["url"]: r["title"] for r in rows}
    for url, title in fx.TORN_COMMITTED.items():
        c.check(f"{lang}: history shows Personal's committed row {url} titled {title!r}",
                shown.get(url) == title, shown.get(url))
    c.check(f"{lang}: history shows none of the uncommitted rows or titles",
            not any(u.startswith(fx.TORN_UNCOMMITTED_URL_PREFIX) for u in shown)
            and fx.TORN_UNCOMMITTED_TITLE not in shown.values(),
            [u for u in shown if u.startswith(fx.TORN_UNCOMMITTED_URL_PREFIX)][:3])

    # Profile 3: nothing to import, no crash.
    marks_before = summary(read_bookmarks(profile))
    history_before = sorted((r["url"], r["title"]) for r in rows)
    done = import_entry(c, b, lang, "Dia — Profile 3")
    c.check(f"{lang}: importing 'Dia — Profile 3' (no History, no Bookmarks) ends in success",
            done is not None and done["status"] == "succeeded", done)
    c.check(f"{lang}: the browser still answers after importing 'Dia — Profile 3'",
            b.js("return 1 + 1;") == 2)
    time.sleep(4)   # past the Bookmarks file's write delay
    c.check(f"{lang}: importing 'Dia — Profile 3' added no bookmarks",
            summary(read_bookmarks(profile)) == marks_before)
    b.go(HISTORY_PAGE)
    after = b.poll(HISTORY, lambda v: len(v) >= len(history_before), 15) or []
    c.check(f"{lang}: importing 'Dia — Profile 3' added no history",
            sorted((r["url"], r["title"]) for r in after) == history_before, after)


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
        print(f"dia_import: no app at {app}: {e}", file=sys.stderr)
        return 2
    if not driver.exists():
        print(f"dia_import: no chromedriver at {driver}", file=sys.stderr)
        return 2
    if subprocess.run(["pgrep", "-f", f"{app}/Contents/"], stdout=subprocess.DEVNULL).returncode == 0:
        print(f"dia_import: {app} is already running; quit it first", file=sys.stderr)
        return 2
    sys.stdout.reconfigure(line_buffering=True)
    print(f"app: {app}")

    work = pathlib.Path(tempfile.mkdtemp(prefix="browserlt-dia-import-"))
    langs = list(EXTENSIONS_FOLDER)
    profiles = {lang: work / f"profile-{lang}" for lang in langs}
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

        for lang in langs:
            print(f"-- {lang} (fresh profile, fresh Dia fixture)")
            dia_dir = fx.build(work / f"dia-{lang}" / "User Data")
            b = Browser(base, binary, profiles[lang], lang, dia_dir)
            try:
                run_language(c, b, lang, dia_dir, profiles[lang])
            except Failed:
                pass
            finally:
                b.quit()

        print(f"dia_import: {f'PASS ({total[0]} checks)' if not c.failed else f'FAIL ({c.failed} of {total[0]} checks)'}")
        return 0 if not c.failed else 1
    except Exception as e:  # the test itself failed to run
        print(f"dia_import: could not run: {type(e).__name__}: {e}")
        print(f"dia_import: {type(e).__name__}: {e}", file=sys.stderr)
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
