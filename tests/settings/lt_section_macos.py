# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Checks the "LT Browser" section of Settings in a running browser (plan
2026-12-04-lt-settings-section, Tasks 1 and 2; patch 0021).

Per language (en, then nl: the browser is started with -AppleLanguages "(en)"
/ "(nl)" for that process only, never a `defaults` write; that also opens a
tab for the address "(nl)", which the test closes) a fresh profile is opened
at chrome://settings/ltBrowser and:
  - menu_has_lt_first: the first visible menu item of settings-menu goes to
    /ltBrowser and reads "LT Browser";
  - lt_page_groups: the section titles under settings-lt-page-index read, in
    order, Tabs, Spaces, Privacy, Extensions, Keyboard shortcuts (nl:
    Tabbladen, Spaces, Privacy, Extensies, Sneltoetsen);
  - memory_saver_moved: settings-memory-page (with #toggleButton) is under
    settings-lt-page-index, and chrome://settings/performance has no
    settings-memory-page;
  - keep_awake_switch_writes_pref: #keepPinnedAwake is off in a fresh
    profile; a click sets browserlt.spaces.keep_pinned_tabs_awake (read with
    chrome.settingsPrivate.getPref) to true, a second click to false;
  - keep_awake_switch_changes_marks: two Spaces, a pinned tab in the hidden
    one (the layout of tests/spaces/sleeping_macos.py set_up); the Spaces
    debug page reports auto_discardable true for it; the switch on in
    Settings (same browser, no restart) makes it false, off again true.
    Settings and the debug page are loaded in one tab of the shown Space, so
    no other Space is shown in between;
  - ad_block_line: in the fresh profile (the block list bundled in the app)
    #adBlockLine reads the line of that language ("Ads and trackers are
    blocked on all sites"), and holds no link (no a, no cr-link-row). The
    line is read when Settings loads, so the page is reloaded until the
    browser has indexed the bundled list (at most 60 s);
  - extensions_group: #extensionsUpdateLine reads the line of that language,
    #extensionsSection has no settings-toggle-button, and a click on
    #webstoreLink opens a tab whose address starts with
    https://chromewebstore.google.com/ (the browser runs with
    --host-resolver-rules "MAP * ~NOTFOUND", so nothing reaches Google; only
    the tab's address is read);
  - shortcuts_list: ten .shortcut rows in #shortcuts, each a <kbd> with the
    keys and the label of that language, in the order of the table; the list
    is named by aria-label, the group title of that language;
  - search_finds_memory_saver_in_lt: the Memory Saver label typed into the
    Settings search box ("Memory Saver"; nl: the label as the page shows it)
    is highlighted inside settings-lt-page-index and nowhere inside
    settings-performance-page-index;
  - lookalike_moved: settings-lt-lookalike with #ltLookalikeMode is under
    settings-lt-page-index, and chrome://settings/privacy has no
    #ltLookalike anywhere in the page;
  - lookalike_mode_writes_pref: a click on the "never" radio button (name 0)
    sets browserlt.lookalike_warning.mode (read with
    chrome.settingsPrivate.getPref) to 0, then "lookalike letters" (name 1)
    sets it to 1;
  - search_finds_lookalike_in_lt: the lookalike block's title ("Lookalike
    addresses"; nl: "Nagemaakte adressen") typed into the Settings search
    box is highlighted inside settings-lt-page-index, and every highlight is
    there.
Per language a run with the block list switched off (ad_block_line_no_list): a
fresh profile started with --disable-component-update, which also keeps the
bundled list out, reads the no-list line ("No block list installed: ads and
trackers are not blocked"; nl: "Geen blokkeerlijst geïnstalleerd: ..."), with
no link, still 25 s after the start (the bundled list needs about 12 s).
Per language another run (ad_block_line_with_list): a new profile first gets
a one-rule block list (||example.org^) through scripts/install-blocklist.py
and Chromium's ruleset_converter; once the browser has indexed it, #adBlockLine
reads "Ads and trackers are blocked on all sites" (nl: "Advertenties en
trackers worden op alle sites geblokkeerd"). The line is read when Settings
loads, so the page is reloaded until the browser has recorded the indexed
list (at most 60 s).
One more run, en only, with --disable-features=LtCommandBar
(shortcuts_without_command_bar): eight rows, no #shortcutCommandBarNew or
#shortcutCommandBarCurrent.

Usage: lt_section_macos.py [<app bundle> [<chromedriver>]]
Defaults: $LT_APP, else build/LT Browser-test.app; $LT_CHROMEDRIVER, else
third_party/ungoogled-chromium-macos/build/src/out/Default/chromedriver. The
ruleset_converter: $LT_RULESET_CONVERTER, else the one next to chromedriver.

Exit 0 when every check passed, 1 when one failed, 2 when the test could not
run (the app is already running, the browser or chromedriver did not start, a
page did not answer).
"""

import http.server
import os
import pathlib
import plistlib
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "spaces"))
sys.path.insert(0, str(ROOT / "tests"))
from lt_test_env import (extra_browser_args, headless,  # noqa: E402
                         start_page_args)
from spaces_macos import (Checks, Failed, Session, call, free_port,  # noqa: E402
                          wait_for_exit)
from sleeping_macos import set_up  # noqa: E402

SETTINGS = "chrome://settings/ltBrowser"
PERFORMANCE = "chrome://settings/performance"
PRIVACY = "chrome://settings/privacy"
LOOKALIKE_MODE_PREF = "browserlt.lookalike_warning.mode"
STORE = "https://chromewebstore.google.com/"
AWAKE_PREF = "browserlt.spaces.keep_pinned_tabs_awake"
# Nothing reaches the network; the local test pages stay reachable.
NO_NETWORK = "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"

KEYS = ["⌃1 – ⌃9", "⌘⌥→ / ⌘⌥←", "⌘⌥↓ / ⌘⌥↑", "⌘S", "⌘⇧S", "⌘D", "⌘⇧C", "⌃⇧=", "⌘T", "⌘L"]

COPY = {
    "en": {
        "menu": "LT Browser",
        "titles": ["Tabs", "Spaces", "Privacy", "Extensions", "Keyboard shortcuts"],
        "adblock": "No block list installed: ads and trackers are not blocked",
        "adblock_list": "Ads and trackers are blocked on all sites",
        "update": "Extensions from the Chrome Web Store don't update automatically yet",
        "store": "Open the Chrome Web Store",
        "awake": "Keep pinned tabs in other Spaces awake",
        "awake_sub": "Otherwise they can go to sleep like other tabs",
        "shortcuts": ["Show Space 1 to 9", "Next or previous Space", "Next or previous tab",
                      "Show or hide the sidebar", "Save page as", "Pin or unpin the tab",
                      "Copy the page's address", "Split view",
                      "Command bar, open in a new tab", "Command bar, open in this tab"],
        "search": "Memory Saver",
        "lookalike": "Lookalike addresses",
    },
    "nl": {
        "menu": "LT Browser",
        "titles": ["Tabbladen", "Spaces", "Privacy", "Extensies", "Sneltoetsen"],
        "adblock": "Geen blokkeerlijst geïnstalleerd: advertenties en trackers worden niet geblokkeerd",
        "adblock_list": "Advertenties en trackers worden op alle sites geblokkeerd",
        "update": "Extensies uit de Chrome Web Store worden nog niet automatisch bijgewerkt",
        "store": "Chrome Web Store openen",
        "awake": "Vastgezette tabbladen in andere Spaces wakker houden",
        "awake_sub": "Anders kunnen ze gaan slapen zoals andere tabbladen",
        "shortcuts": ["Space 1 tot 9 tonen", "Volgende of vorige Space", "Volgend of vorig tabblad",
                      "Zijbalk tonen of verbergen", "Pagina opslaan als",
                      "Tabblad vastzetten of losmaken", "Adres van de pagina kopiëren",
                      "Gesplitste weergave", "Opdrachtbalk, openen in nieuw tabblad",
                      "Opdrachtbalk, openen in dit tabblad"],
        "search": None,     # the Memory Saver label as the page shows it
        "lookalike": "Nagemaakte adressen",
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

# The LT page element, once it is rendered.
LT = DEEP + """
function ltPage() {
  const index = deep(document, 'settings-lt-page-index');
  if (!index || !index.shadowRoot) return null;
  const page = index.shadowRoot.querySelector('settings-lt-page');
  return page && page.shadowRoot ? page : null;
}
"""

MENU = DEEP + """
const menu = deep(document, 'settings-menu');
if (!menu || !menu.shadowRoot) return null;
const items = [...menu.shadowRoot.querySelectorAll('a[role=menuitem]')]
    .filter(a => !a.hidden && getComputedStyle(a).display !== 'none');
if (!items.length) return null;
const label = items[0].querySelector('.menu-label');
return {href: items[0].getAttribute('href'), label: label ? label.textContent.trim() : null,
        all: items.map(a => a.getAttribute('href'))};
"""

# What the LT section shows: titles of the visible sections in order, and the
# parts the checks read.
LOOK = LT + """
const index = deep(document, 'settings-lt-page-index');
if (!index || !index.shadowRoot) return {index: false};
const vm = index.shadowRoot.querySelector('cr-view-manager#viewManager');
const out = {index: true, titles: [], views: []};
if (!vm) return out;
for (const view of vm.querySelectorAll(':scope > [slot=view]')) {
  out.views.push(view.id);
  const r = view.getBoundingClientRect();
  if (!view.shadowRoot || r.height === 0) continue;
  for (const s of view.shadowRoot.querySelectorAll('settings-section')) {
    if (s.getBoundingClientRect().height > 0) out.titles.push(s.pageTitle);
  }
}
const memory = vm.querySelector('settings-memory-page');
out.memoryToggle = !!(memory && memory.shadowRoot &&
                      memory.shadowRoot.querySelector('#toggleButton'));
const page = ltPage();
if (!page) return out;
const q = s => page.shadowRoot.querySelector(s);
const text = s => { const e = q(s); return e ? e.textContent.trim() : null; };
out.ids = ['#spacesSection', '#keepPinnedAwake', '#privacySection', '#adBlockLine',
           '#extensionsSection', '#extensionsUpdateLine', '#webstoreLink',
           '#shortcutsSection', '#shortcuts'].filter(s => !q(s));
const ad = q('#adBlockLine');
out.adblock = ad ? {text: text('#adBlockLine'),
                    links: ad.querySelectorAll('a, cr-link-row').length +
                           (ad.closest('a, cr-link-row') ? 1 : 0)} : null;
out.update = text('#extensionsUpdateLine');
const ext = q('#extensionsSection');
out.extToggles = ext ? ext.querySelectorAll('settings-toggle-button').length : null;
const store = q('#webstoreLink');
out.store = store ? (store.label || store.textContent.trim()) : null;
const awake = q('#keepPinnedAwake');
out.awake = awake ? {checked: !!awake.checked, label: awake.label, sub: awake.subLabel,
                     key: awake.getAttribute('pref-key') || (awake.pref && awake.pref.key)} : null;
const list = q('#shortcuts');
out.shortcutsLabel = list ? list.getAttribute('aria-label') : null;
out.rows = list ? [...list.querySelectorAll('.shortcut')].map(row => {
  const kbd = row.querySelector('kbd');
  const label = row.querySelector('.shortcut-label');
  return {id: row.id, kbd: kbd ? kbd.textContent.trim() : null,
          label: label ? label.textContent.trim() : row.textContent.replace(
              kbd ? kbd.textContent : '', '').trim()};
}) : null;
out.commandBarRows = !!(q('#shortcutCommandBarNew') || q('#shortcutCommandBarCurrent'));
return out;
"""

CLICK_AWAKE = LT + """
const page = ltPage();
const toggle = page && page.shadowRoot.querySelector('#keepPinnedAwake');
const sw = toggle && toggle.shadowRoot && toggle.shadowRoot.querySelector('cr-toggle');
if (!sw) return false;
sw.click();
return true;
"""

AWAKE_CHECKED = LT + """
const page = ltPage();
const toggle = page && page.shadowRoot.querySelector('#keepPinnedAwake');
return toggle ? !!toggle.checked : null;
"""

GET_PREF = """
return chrome.settingsPrivate.getPref(arguments[0]).then(
    p => p ? p.value : null, e => 'error: ' + e);
"""

CLICK_STORE = LT + """
const page = ltPage();
const link = page && page.shadowRoot.querySelector('#webstoreLink');
if (!link) return false;
link.click();
return true;
"""

# The lookalike block under settings-lt-page-index.
LOOKALIKE = DEEP + """
function ltLookalike() {
  const index = deep(document, 'settings-lt-page-index');
  if (!index || !index.shadowRoot) return null;
  const el = deep(index.shadowRoot, 'settings-lt-lookalike');
  return el && el.shadowRoot ? el : null;
}
"""

LOOKALIKE_LOOK = LOOKALIKE + """
const el = ltLookalike();
return {element: !!el, mode: !!(el && el.shadowRoot.querySelector('#ltLookalikeMode'))};
"""

CLICK_LOOKALIKE_MODE = LOOKALIKE + """
const el = ltLookalike();
const g = el && el.shadowRoot.querySelector('#ltLookalikeMode');
if (!g) return null;
const r = [...g.querySelectorAll('controlled-radio-button')]
    .find(x => x.name === arguments[0]);
if (!r) return null;
r.click();
return r.label;
"""

PRIVACY_LOOK = DEEP + """
const page = deep(document, 'settings-privacy-page');
return {privacy: !!(page && page.shadowRoot &&
                    page.shadowRoot.querySelector('#siteSettingsLinkRow')),
        lookalike: !!deep(document, '#ltLookalike')};
"""

PERFORMANCE_LOOK = DEEP + """
const perf = deep(document, 'settings-performance-page-index');
return {perf: !!(perf && perf.shadowRoot &&
                 perf.shadowRoot.querySelector('settings-speed-page')),
        memory: !!deep(document, 'settings-memory-page')};
"""

MEMORY_LABEL = DEEP + """
const page = deep(document, 'settings-memory-page');
const t = page && page.shadowRoot && page.shadowRoot.querySelector('#toggleButton');
return t ? t.label : null;
"""

SEARCH = DEEP + """
const field = deep(document, 'cr-toolbar-search-field');
if (!field) return false;
field.setValue(arguments[0]);
return true;
"""

# Every search highlight with the chain of shadow hosts above it.
HITS = """
const out = [];
function walk(root, hosts) {
  for (const el of root.querySelectorAll('*')) {
    if (el.classList.contains('search-highlight-hit')) out.push(hosts.slice());
    if (el.shadowRoot) walk(el.shadowRoot, hosts.concat([el.localName]));
  }
}
walk(document, []);
return out;
"""


class Browser:
    """One browser started from its executable, with chromedriver attached."""

    def __init__(self, base, binary, profile, lang, extra_args=()):
        dport = free_port()
        subprocess.Popen([str(binary), f"--user-data-dir={profile}", "--use-mock-keychain",
                          "--no-first-run", f"--remote-debugging-port={dport}",
                          "--disable-backgrounding-occluded-windows",
                          "--disable-renderer-backgrounding", NO_NETWORK, *extra_args,
                          *extra_browser_args(),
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
        self.handle = blank[0]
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

    def poll(self, source, until, seconds=30, args=()):
        """`source`'s value once `until(value)` holds; the last value when
        that does not happen in time."""
        last = None
        for _ in range(seconds * 4):
            last = self.js(source, *args)
            if until(last):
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


# Set by main(): where browsers come from and where their profiles go.
CONTEXT = {}


def open_settings(lang, extra_args=()):
    """A browser on a fresh profile in `lang`, its tab on the LT section."""
    CONTEXT["n"] = CONTEXT.get("n", 0) + 1
    profile = CONTEXT["work"] / f"profile-{CONTEXT['n']}-{lang}"
    CONTEXT["profiles"].append(profile)
    b = Browser(CONTEXT["base"], CONTEXT["binary"], profile, lang, extra_args)
    b.go(SETTINGS)
    return b


def run_language(c, b, lang, site):
    want = COPY[lang]

    # menu_has_lt_first
    menu = b.poll(MENU, lambda v: v is not None)
    c.check(f"{lang}: menu_has_lt_first: the first menu item goes to /ltBrowser",
            menu is not None and menu["href"] == "/ltBrowser", menu)
    c.check(f"{lang}: menu_has_lt_first: it reads {want['menu']!r}",
            menu is not None and menu["label"] == want["menu"], menu and menu["label"])

    # lt_page_groups
    look = b.poll(LOOK, lambda v: v["index"] and len(v["titles"]) >= 5
                  and "ids" in v and v.get("rows"), seconds=20)
    c.check(f"{lang}: lt_page_groups: settings-lt-page-index is on the page", look["index"], look)
    c.check(f"{lang}: lt_page_groups: section titles are {want['titles']}",
            look.get("titles") == want["titles"], look.get("titles"))
    c.check(f"{lang}: the LT page has every element by id", look.get("ids") == [], look.get("ids"))

    # memory_saver_moved, first half
    c.check(f"{lang}: memory_saver_moved: settings-memory-page #toggleButton is under "
            "settings-lt-page-index", look.get("memoryToggle") is True, look.get("memoryToggle"))

    # ad_block_line: the bundled list is indexed some seconds after the start
    # and the line is read when Settings loads, so reload until it shows.
    ad = look.get("adblock")
    for _ in range(30):
        if ad is not None and ad["text"] == want["adblock_list"]:
            break
        time.sleep(1)
        b.go(SETTINGS)
        look = b.poll(LOOK, lambda v: v["index"] and len(v["titles"]) >= 5
                      and "ids" in v and v.get("rows"), seconds=20)
        ad = look.get("adblock")
    c.check(f"{lang}: ad_block_line: fresh profile (bundled block list), #adBlockLine reads "
            f"{want['adblock_list']!r}",
            ad is not None and ad["text"] == want["adblock_list"], ad)
    c.check(f"{lang}: ad_block_line: #adBlockLine holds no link",
            ad is not None and ad["links"] == 0, ad)

    # extensions_group, the texts
    c.check(f"{lang}: extensions_group: #extensionsUpdateLine reads {want['update']!r}",
            look.get("update") == want["update"], look.get("update"))
    c.check(f"{lang}: extensions_group: no settings-toggle-button in #extensionsSection",
            look.get("extToggles") == 0, look.get("extToggles"))
    c.check(f"{lang}: extensions_group: #webstoreLink reads {want['store']!r}",
            look.get("store") == want["store"], look.get("store"))

    # shortcuts_list
    rows = look.get("rows") or []
    wanted = [{"kbd": k, "label": l} for k, l in zip(KEYS, want["shortcuts"])]
    got = [{"kbd": r["kbd"], "label": r["label"]} for r in rows]
    c.check(f"{lang}: shortcuts_list: ten rows with the keys and labels of the table",
            got == wanted, got)
    c.check(f"{lang}: shortcuts_list: the command bar rows are #shortcutCommandBarNew and "
            "#shortcutCommandBarCurrent",
            [r["id"] for r in rows[-2:]] == ["shortcutCommandBarNew", "shortcutCommandBarCurrent"],
            [r["id"] for r in rows])

    c.check(f"{lang}: shortcuts_list: #shortcuts is named {want['titles'][4]!r} (aria-label)",
            look.get("shortcutsLabel") == want["titles"][4], look.get("shortcutsLabel"))

    # keep_awake_switch_writes_pref
    awake = look.get("awake")
    c.check(f"{lang}: #keepPinnedAwake reads {want['awake']!r} / {want['awake_sub']!r}",
            awake is not None and awake["label"] == want["awake"]
            and awake["sub"] == want["awake_sub"], awake)
    c.check(f"{lang}: keep_awake_switch_writes_pref: #keepPinnedAwake is off in a fresh profile",
            awake is not None and awake["checked"] is False, awake)
    c.check(f"{lang}: keep_awake_switch_writes_pref: the pref is false in a fresh profile",
            b.js(GET_PREF, AWAKE_PREF) is False)
    if awake is not None:
        c.check(f"{lang}: #keepPinnedAwake can be clicked", b.js(CLICK_AWAKE) is True)
        on = b.poll(GET_PREF, lambda v: v is True, seconds=10, args=(AWAKE_PREF,))
        c.check(f"{lang}: keep_awake_switch_writes_pref: on, the pref is true", on is True, on)
        b.js(CLICK_AWAKE)
        off = b.poll(GET_PREF, lambda v: v is False, seconds=10, args=(AWAKE_PREF,))
        c.check(f"{lang}: keep_awake_switch_writes_pref: off again, the pref is false",
                off is False, off)

    # search_finds_memory_saver_in_lt
    query = want["search"] or b.js(MEMORY_LABEL)
    c.check(f"{lang}: the Memory Saver label is known ({query!r})", bool(query), query)
    if query and b.js(SEARCH, query):
        hits = b.poll(HITS, lambda v: any("settings-lt-page-index" in h for h in v), seconds=20)
        c.check(f"{lang}: search_finds_memory_saver_in_lt: {query!r} is highlighted inside "
                "settings-lt-page-index", any("settings-lt-page-index" in h for h in hits), hits)
        c.check(f"{lang}: search_finds_memory_saver_in_lt: nothing is highlighted inside "
                "settings-performance-page-index",
                not any("settings-performance-page-index" in h for h in hits), hits)
        b.js(SEARCH, "")
    else:
        c.check(f"{lang}: search_finds_memory_saver_in_lt: the search box takes the query", False)

    # lookalike_moved, first half
    la = b.poll(LOOKALIKE_LOOK, lambda v: v["mode"], seconds=20)
    c.check(f"{lang}: lookalike_moved: settings-lt-lookalike #ltLookalikeMode is under "
            "settings-lt-page-index", la["element"] and la["mode"], la)

    # lookalike_mode_writes_pref
    for name in ("0", "1"):
        label = b.js(CLICK_LOOKALIKE_MODE, name)
        c.check(f"{lang}: lookalike_mode_writes_pref: radio {name} can be clicked",
                label is not None, label)
        want_mode = int(name)
        mode = b.poll(GET_PREF, lambda v: v == want_mode, seconds=10,
                      args=(LOOKALIKE_MODE_PREF,))
        c.check(f"{lang}: lookalike_mode_writes_pref: radio {name} ({label!r}) sets "
                f"{LOOKALIKE_MODE_PREF} to {want_mode}", mode == want_mode, mode)

    # search_finds_lookalike_in_lt
    query = want["lookalike"]
    if b.js(SEARCH, query):
        hits = b.poll(HITS, lambda v: any("settings-lt-page-index" in h for h in v), seconds=20)
        c.check(f"{lang}: search_finds_lookalike_in_lt: {query!r} is highlighted inside "
                "settings-lt-page-index", any("settings-lt-page-index" in h for h in hits), hits)
        c.check(f"{lang}: search_finds_lookalike_in_lt: every highlight is inside "
                "settings-lt-page-index",
                bool(hits) and all("settings-lt-page-index" in h for h in hits), hits)
        b.js(SEARCH, "")
    else:
        c.check(f"{lang}: search_finds_lookalike_in_lt: the search box takes the query", False)

    # lookalike_moved, second half (a fresh document)
    b.go(PRIVACY)
    priv = b.poll(PRIVACY_LOOK, lambda v: v["privacy"], seconds=20)
    c.check(f"{lang}: chrome://settings/privacy shows the Privacy page", priv["privacy"], priv)
    c.check(f"{lang}: lookalike_moved: chrome://settings/privacy has no #ltLookalike",
            priv["privacy"] and not priv["lookalike"], priv)

    # memory_saver_moved, second half (a fresh document)
    b.go(PERFORMANCE)
    perf = b.poll(PERFORMANCE_LOOK, lambda v: v["perf"], seconds=20)
    c.check(f"{lang}: chrome://settings/performance shows the Performance page", perf["perf"], perf)
    c.check(f"{lang}: memory_saver_moved: chrome://settings/performance has no "
            "settings-memory-page", perf["perf"] and not perf["memory"], perf)

    # extensions_group, the store link
    b.go(SETTINGS)
    b.poll(LOOK, lambda v: v.get("store") is not None, seconds=20)
    before = {t["targetId"] for t in b.targets()}
    c.check(f"{lang}: #webstoreLink can be clicked", b.js(CLICK_STORE) is True)
    opened = []
    for _ in range(40):
        opened = [t for t in b.targets() if t["targetId"] not in before]
        if opened and opened[0]["url"]:
            break
        time.sleep(0.25)
    c.check(f"{lang}: extensions_group: #webstoreLink opens one tab on {STORE}",
            len(opened) == 1 and opened[0]["url"].startswith(STORE), opened)
    for t in opened:
        b.cdp("Target.closeTarget", {"targetId": t["targetId"]})
    b.s.use(b.handle)

    # keep_awake_switch_changes_marks
    run_marks(c, b, lang, site)


AD_BLOCK_TEXT = LT + """
const page = ltPage();
const line = page && page.shadowRoot.querySelector('#adBlockLine');
return line ? line.textContent.trim() : null;
"""


def run_no_list(c, lang):
    """ad_block_line_no_list: a fresh profile with component updates (and with
    them the bundled block list) switched off."""
    want = COPY[lang]
    b = open_settings(lang, ["--disable-component-update"])
    try:
        time.sleep(25)  # well past the 12 s the bundled list needs to be indexed
        b.go(SETTINGS)
        look = b.poll(LOOK, lambda v: v["index"] and v.get("adblock"), seconds=20)
        ad = look.get("adblock")
        c.check(f"{lang}: ad_block_line_no_list: #adBlockLine reads {want['adblock']!r}",
                ad is not None and ad["text"] == want["adblock"], ad)
        c.check(f"{lang}: ad_block_line_no_list: #adBlockLine holds no link",
                ad is not None and ad["links"] == 0, ad)
    finally:
        b.quit()


def install_list(profile):
    """A one-rule block list in `profile`, through scripts/install-blocklist.py.
    Returns the version it was installed as."""
    work = CONTEXT["work"]
    listing = work / "lt-section-list.txt"
    listing.write_text("[Adblock Plus 2.0]\n! lt_section test list\n||example.org^\n")
    out = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "install-blocklist.py"), "--profile", str(profile),
         "--converter", str(CONTEXT["converter"]), str(listing)],
        check=True, capture_output=True, text=True).stdout
    version = [w.split("=", 1)[1] for w in out.split() if w.startswith("rules_version=")]
    if not version:
        raise RuntimeError(f"install-blocklist.py printed no version: {out!r}")
    # The browser names the indexed copy by the version as it reads it.
    return ".".join(str(int(x)) for x in version[0].split("."))


def run_with_list(c, lang):
    """ad_block_line_with_list: a profile with a block list installed."""
    want = COPY[lang]
    CONTEXT["n"] = CONTEXT.get("n", 0) + 1
    profile = CONTEXT["work"] / f"profile-{CONTEXT['n']}-{lang}-list"
    CONTEXT["profiles"].append(profile)
    profile.mkdir(parents=True)
    version = install_list(profile)
    b = Browser(CONTEXT["base"], CONTEXT["binary"], profile, lang)
    try:
        indexed = profile / "Subresource Filter" / "Indexed Rules"
        found = False
        for _ in range(120):
            if any(indexed.glob(f"*/{version}/Ruleset Data")):
                found = True
                break
            time.sleep(0.5)
        c.check(f"{lang}: ad_block_line_with_list: the browser indexed the list ({version})",
                found, version)
        text = None
        for _ in range(30):
            b.go(SETTINGS)
            text = b.poll(AD_BLOCK_TEXT, lambda v: v is not None, seconds=10)
            if text == want["adblock_list"]:
                break
            time.sleep(1)
        c.check(f"{lang}: ad_block_line_with_list: #adBlockLine reads {want['adblock_list']!r}",
                text == want["adblock_list"], text)
    finally:
        b.quit()


def w_pin_mark(b, site):
    """auto_discardable of /w-pin, from the debug page in the settings tab."""
    st = b.s.state(b.handle)
    found = [t for t in st["window"]["tabs"] if t["url"] == site + "/w-pin"]
    return found[0].get("auto_discardable") if len(found) == 1 else ("missing", st["window"])


def run_marks(c, b, lang, site):
    name = f"{lang}: keep_awake_switch_changes_marks"
    set_up(c, b.s, site, keep_awake=False)      # leaves b.handle on /p-active
    c.check(f"{name}: with the switch off /w-pin (pinned in the hidden Work) is "
            "auto_discardable", w_pin_mark(b, site) is True, w_pin_mark(b, site))

    for on in (True, False):
        b.s.go(b.handle, SETTINGS)
        checked = b.poll(AWAKE_CHECKED, lambda v: v is not None, seconds=20)
        c.need(f"{name}: the switch is {'off' if on else 'on'} before the click",
               checked is (not on), checked)
        c.need(f"{name}: the switch can be clicked", b.js(CLICK_AWAKE) is True)
        pref = b.poll(GET_PREF, lambda v: v is on, seconds=10, args=(AWAKE_PREF,))
        c.need(f"{name}: the pref follows the switch ({on})", pref is on, pref)
        mark = None
        for _ in range(20):
            mark = w_pin_mark(b, site)
            if mark is (not on):
                break
            time.sleep(0.5)
        c.check(f"{name}: switch {'on' if on else 'off'}: /w-pin auto_discardable is {not on}",
                mark is (not on), mark)


def run_without_command_bar(c, b):
    look = b.poll(LOOK, lambda v: v["index"] and v.get("rows"), seconds=30)
    rows = look.get("rows") or []
    got = [{"kbd": r["kbd"], "label": r["label"]} for r in rows]
    wanted = [{"kbd": k, "label": l} for k, l in zip(KEYS[:8], COPY["en"]["shortcuts"][:8])]
    c.check("en, LtCommandBar off: shortcuts_without_command_bar: eight rows, without the "
            "command bar", got == wanted, got)
    c.check("en, LtCommandBar off: no #shortcutCommandBarNew or #shortcutCommandBarCurrent",
            look.get("commandBarRows") is False, look.get("commandBarRows"))


def serve():
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            found = self.path != "/favicon.ico"
            body = f"<!doctype html><title>{self.path}</title><p>{self.path}</p>".encode()
            self.send_response(200 if found else 404)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", free_port()), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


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
        print(f"lt_section: no app at {app}: {e}", file=sys.stderr)
        return 2
    if not driver.exists():
        print(f"lt_section: no chromedriver at {driver}", file=sys.stderr)
        return 2
    converter = pathlib.Path(os.environ.get("LT_RULESET_CONVERTER",
                                            driver.parent / "ruleset_converter")).resolve()
    if not converter.exists():
        print(f"lt_section: no ruleset_converter at {converter}", file=sys.stderr)
        return 2
    if subprocess.run(["pgrep", "-f", f"{app}/Contents/"], stdout=subprocess.DEVNULL).returncode == 0:
        print(f"lt_section: {app} is already running; quit it first", file=sys.stderr)
        return 2
    sys.stdout.reconfigure(line_buffering=True)
    print(f"app: {app}")

    work = pathlib.Path(tempfile.mkdtemp(prefix="browserlt-lt-section-"))
    CONTEXT.update(work=work, binary=binary, profiles=[], converter=converter)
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
        server = serve()
        site = f"http://127.0.0.1:{server.server_address[1]}"
        dport = free_port()
        driver_proc = subprocess.Popen([str(driver), f"--port={dport}"],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(2)
        CONTEXT["base"] = f"http://127.0.0.1:{dport}"

        results = {}
        for lang in COPY:
            print(f"-- {lang} (fresh profile)")
            before = c.failed
            b = open_settings(lang)
            try:
                run_language(c, b, lang, site)
            except Failed:
                pass
            finally:
                b.quit()
            results[lang] = c.failed == before
            print(f"-- {lang}: {'PASS' if results[lang] else 'FAIL'}")

        for lang in COPY:
            print(f"-- {lang}, no block list (--disable-component-update, fresh profile)")
            before = c.failed
            try:
                run_no_list(c, lang)
            except Failed:
                pass
            print(f"-- {lang}, no block list: {'PASS' if c.failed == before else 'FAIL'}")

        for lang in COPY:
            print(f"-- {lang}, block list installed (fresh profile)")
            before = c.failed
            try:
                run_with_list(c, lang)
            except Failed:
                pass
            print(f"-- {lang}, block list: {'PASS' if c.failed == before else 'FAIL'}")

        print("-- en, --disable-features=LtCommandBar (fresh profile)")
        b = open_settings("en", ["--disable-features=LtCommandBar"])
        try:
            run_without_command_bar(c, b)
        except Failed:
            pass
        finally:
            b.quit()

        print(f"lt_section: {f'PASS ({total[0]} checks)' if not c.failed else f'FAIL ({c.failed} of {total[0]} checks)'}")
        return 0 if not c.failed else 1
    except Exception as e:  # the test itself failed to run
        print(f"lt_section: could not run: {type(e).__name__}: {e}")
        print(f"lt_section: {type(e).__name__}: {e}", file=sys.stderr)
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
        for profile in CONTEXT.get("profiles", []):
            subprocess.run(["pkill", "-9", "-f", f"user-data-dir={profile}"], check=False)
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
