# LT Settings Section Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Settings page "LT Browser", first in the Settings menu, with the groups Tabs, Spaces, Privacy, Extensions and Shortcuts, in English and Dutch.

**Architecture:** One new patch, `patches/browserlt/0021-lt-settings-section.patch`, after 0020 in `patches/series`. It adds a Settings section (route `/ltBrowser`, menu item, view in `settings_main`) whose index element `settings-lt-page-index` shows Chromium's existing `settings-memory-page` (moved out of Performance), a new `settings-lt-page` (Spaces, ad blocking line, Extensions, Shortcuts) and a new `settings-lt-lookalike` element (the lookalike block, moved out of `privacy_page`).

**Tech Stack:** Chromium 157 Settings WebUI (Lit, TypeScript), grit strings (`settings_strings.grdp`, `generated_resources_nl.xtb`), C++ for the localized-strings provider, the settings_private allowlist and the Memory Saver bubble; Python chromedriver tests.

**Spec:** `docs/superpowers/specs/2026-12-04-lt-settings-section-design.md` (read its "Changes after approval": no update switch, no Ads link).

## Global Constraints

- Source tree: `third_party/ungoogled-chromium-macos/build/src` (SRC). Not in git; domain substitution is already applied there (google.com reads 9oo91e.qjz9zk). Never hard-code a store address in TS; take it from C++.
- The patch file must match the tree: `scripts/build-macos.sh` accepts a patch only if it reverses cleanly with `patch -p1 -F0 -R` (already applied) or applies cleanly forward. Keep a pristine copy of every file before its first edit (scratchpad `orig/<path>`), build the patch with `diff -u` per file (`a/<path>`, `b/<path>`), and check it with `cd SRC && patch -p1 -F0 -R -f -s --dry-run < patches/browserlt/0021-lt-settings-section.patch`.
- Patch header: MPL line, then what and why, the owner's decisions (2026-12-04 "LT section on top", "Approve design", "Info line, no switch", "Line only, no link"), what was tested and what was not, as in 0016–0020.
- Build only with `JOBS=12 scripts/build-macos.sh` (JOBS ≤ 16), in the background. Never ninja, autoninja or gn directly; don't bypass `check-prereqs.sh`. A build replaces `build/LT Browser.app` and `build/LT Browser-test.app` when the owner's app is not running: tell the owner.
- Tests: temporary `--user-data-dir`, `--use-mock-keychain --no-first-run`; Dutch via per-process `-AppleLanguages "(nl)"`, never `defaults write`; stop only with `pkill -f "user-data-dir=<temp path>"`. No screenshots or screen capture of any kind. Never touch `~/Library/Application Support/BrowserLT` or the owner's running apps.
- No defaults change: `browserlt.spaces.keep_pinned_tabs_awake` stays default off; no ad-block switch; no extension update switch.
- A setting appears in one place only: Memory Saver leaves Performance, the lookalike block leaves Privacy and security.
- Dutch copy is informal (je/jij). English and Dutch strings are exactly as in the tables below.
- Commit only when the owner asks. Patch 0020 and its `patches/series` line are still uncommitted: when asked to commit, ask whether 0020 goes in first.

## Rulings (Claude's calls; the owner can overturn them)

- New patch 0021 instead of editing 0016/0017: the committed patches stay as reviewed. Cost: 0021 removes markup that 0016 added, so a reader needs both.
- `chrome://settings/` keeps opening on "You and LT" (People), as `getTopLevelRoute()` does now. "On top" means first in the menu.
- Hidden in guest windows (`pageVisibility.ltBrowser = false` where `performance` is false), like Performance.
- The Memory Saver bubble's "settings" link (`memory_saver_bubble_delegate.cc`) opens `ltBrowser` instead of `performance`. The other `kPerformanceSubPage` callers (menu command, browser action, user education) keep opening Performance, which still holds Speed and Battery.
- The two Command bar rows of the shortcut list show only when the `LtCommandBar` feature is on (load-time boolean `ltCommandBarEnabled`).
- No menu metric: `settings_menu.ts`'s `pathToActionMap` gets no entry (it records nothing for unknown paths).

## Strings

Added to `settings_strings.grdp`, exposed in `settings_localized_strings_provider.cc`, Dutch in `generated_resources_nl.xtb` (message ids from grit's `tclib.GenerateMessageId`, as 0017 did).

| Name | English | Dutch |
|---|---|---|
| ltBrowserPageTitle | LT Browser | LT Browser |
| ltTabsTitle | Tabs | Tabbladen |
| ltSpacesTitle | Spaces | Spaces |
| ltKeepPinnedAwakeLabel | Keep pinned tabs in other Spaces awake | Vastgezette tabbladen in andere Spaces wakker houden |
| ltKeepPinnedAwakeSubLabel | Otherwise they can go to sleep like other tabs | Anders kunnen ze gaan slapen zoals andere tabbladen |
| ltPrivacyTitle | Privacy | Privacy |
| ltAdBlockLine | Ads and trackers are blocked on all sites | Advertenties en trackers worden op alle sites geblokkeerd |
| ltExtensionsTitle | Extensions | Extensies |
| ltExtensionsUpdateLine | Extensions from the Chrome Web Store don't update automatically yet | Extensies uit de Chrome Web Store worden nog niet automatisch bijgewerkt |
| ltWebstoreLink | Open the Chrome Web Store | Chrome Web Store openen |
| ltShortcutsTitle | Keyboard shortcuts | Sneltoetsen |
| ltShortcutShowSpace | Show Space 1 to 9 | Space 1 tot 9 tonen |
| ltShortcutNextPrevSpace | Next or previous Space | Volgende of vorige Space |
| ltShortcutNextPrevTab | Next or previous tab | Volgend of vorig tabblad |
| ltShortcutSidebar | Show or hide the sidebar | Zijbalk tonen of verbergen |
| ltShortcutSavePage | Save page as | Pagina opslaan als |
| ltShortcutPinTab | Pin or unpin the tab | Tabblad vastzetten of losmaken |
| ltShortcutCopyUrl | Copy the page's address | Adres van de pagina kopiëren |
| ltShortcutSplitView | Split view | Gesplitste weergave |
| ltShortcutCommandBarNew | Command bar, open in a new tab | Opdrachtbalk, openen in nieuw tabblad |
| ltShortcutCommandBarCurrent | Command bar, open in this tab | Opdrachtbalk, openen in dit tabblad |

Keys (not translated, shown in a `<kbd>`): `⌃1 – ⌃9`, `⌘⌥→ / ⌘⌥←`, `⌘⌥↓ / ⌘⌥↑`, `⌘S`, `⌘⇧S`, `⌘D`, `⌘⇧C`, `⌃⇧=`, `⌘T`, `⌘L` (from patch 0012's and 0015's headers).

Load-time values (C++): `ltWebstoreUrl` = `extension_urls::GetWebstoreLaunchURL().spec()` (real host since 0018), `ltCommandBarEnabled` = whether `LtCommandBar` is enabled (find the feature in 0015).

## Review Focus

1. **Old deep links and search.** Someone types "memory" or "lookalike" in the Settings search box, or a bookmark opens `chrome://settings/performance` / `/privacy`: the moved items must show under LT Browser (in search results too) and nowhere else. Test: Task 1 Step 1 `search_finds_memory_saver_in_lt`, Task 2 Step 1 `search_finds_lookalike_in_lt`.
2. **Spaces switch while the browser runs.** Never checked before (0010 header says so). Flipping it in Settings must change the marks at once, with no restart. Test: Task 1 `keep_awake_switch_changes_marks`.
3. **Dutch.** Every new string, plus the moved ones, in nl. Test: both tasks run en and nl.
4. **Command bar off.** With `--disable-features=LtCommandBar` the list must not claim ⌘T/⌘L open the command bar. Test: Task 1 `shortcuts_without_command_bar`.
5. **Memory Saver bubble link.** The bubble's settings link must land where Memory Saver now lives. Test: Task 1 checks the patched constant by code-read only (the bubble can't be opened without a screen); say so in the patch header as "not verified by running".

---

### Task 1: The LT Browser page with Tabs, Spaces, Privacy line, Extensions and Shortcuts

**Files:**
- Create: `SRC/chrome/browser/resources/settings/lt_page/lt_page_index.{ts,html.ts,css}`, `lt_page/lt_page.{ts,html.ts,css}`
- Modify: `settings/BUILD.gn` (new ts/html.ts/css files), `route.ts` (+ `router.ts` `SettingsRoutes.LT_BROWSER`), `page_visibility.ts` (+ its type), `settings_menu/settings_menu.html` (first item), `settings_main/settings_main.{html,ts}` (view, first), `performance_page/performance_page_index.{html.ts,ts}` (drop `settings-memory-page`, its import and `'memory'` in `showDefaultViews_`), `performance_page/memory_page.html.ts` (`page-title="$i18n{ltTabsTitle}"`), `icons.html.ts` only if a menu icon is added (reuse an existing icon otherwise)
- Modify: `SRC/chrome/app/settings_strings.grdp`, `SRC/chrome/app/resources/generated_resources_nl.xtb`, `SRC/chrome/browser/ui/webui/settings/settings_localized_strings_provider.cc`, `SRC/chrome/browser/extensions/api/settings_private/prefs_util.cc` (allowlist `kKeepPinnedTabsAwakePref` as `PREF_TYPE_BOOLEAN`, plus the BUILD.gn dep it needs), `SRC/chrome/browser/ui/performance_controls/memory_saver_bubble_delegate.cc`
- Create: `patches/browserlt/0021-lt-settings-section.patch`; Modify: `patches/series`
- Test: create `tests/settings/lt_section_macos.py`; modify `tests/sleeping/settings_labels_macos.py` (`SETTINGS = "chrome://settings/ltBrowser"`, nothing else weakened)

**Interfaces:**
- Produces: route `routes.LT_BROWSER` (path `/ltBrowser`, section `ltBrowser`); `pageVisibility.ltBrowser`; element `settings-lt-page-index` whose `cr-view-manager#viewManager` holds views `memory` (`settings-memory-page`) and `ltPage` (`settings-lt-page`), switched together in `showDefaultViews_`; Task 2 adds a third view `lookalike`.
- `settings-lt-page` element ids: `#spacesSection`, `#keepPinnedAwake` (`settings-toggle-button`, pref-key `browserlt.spaces.keep_pinned_tabs_awake`), `#privacySection`, `#adBlockLine`, `#extensionsSection`, `#extensionsUpdateLine`, `#webstoreLink` (opens `ltWebstoreUrl` with `OpenWindowProxyImpl`), `#shortcutsSection`, `#shortcuts` (one `.shortcut` row per entry, `<kbd>` + label; rows `#shortcutCommandBarNew`, `#shortcutCommandBarCurrent` only when `ltCommandBarEnabled`).
- Test helpers: `tests/settings/lt_section_macos.py` exposes `deep(root, sel)` (same JS as `tests/sleeping/settings_labels_macos.py`) and `open_settings(lang, extra_args)`; Task 2 extends this file.

- [ ] **Step 1: Write the failing test** `tests/settings/lt_section_macos.py` (pattern: `tests/sleeping/settings_labels_macos.py`; build app `build/LT Browser-test.app`; chromedriver `SRC/out/Default/chromedriver`). For en and nl:
  - `menu_has_lt_first`: the first visible `a[role=menuitem]` in `settings-menu` has `href="/ltBrowser"` and label `ltBrowserPageTitle`.
  - `lt_page_groups`: at `chrome://settings/ltBrowser`, the section titles read, in order, Tabs, Spaces, Privacy, Extensions, Keyboard shortcuts (nl: Tabbladen, Spaces, Privacy, Extensies, Sneltoetsen).
  - `memory_saver_moved`: `settings-memory-page #toggleButton` exists under `settings-lt-page-index`; at `chrome://settings/performance` no `settings-memory-page` exists.
  - `keep_awake_switch_writes_pref`: `#keepPinnedAwake` is off; click it; `chrome.settingsPrivate.getPref('browserlt.spaces.keep_pinned_tabs_awake')` is `true`; click again, `false`.
  - `keep_awake_switch_changes_marks`: set up two Spaces with a pinned tab in the hidden one, as `tests/spaces/sleeping_macos.py` `set_up` does; on the Spaces debug page that tab's `auto_discardable` is `true`; turn the switch on in Settings (same run, no restart); it becomes `false`; off again, `true`.
  - `ad_block_line`: `#adBlockLine` text equals the table, and it contains no `a`/`cr-link-row`.
  - `extensions_group`: `#extensionsUpdateLine` text equals the table; no `settings-toggle-button` in `#extensionsSection`; `#webstoreLink` click opens a tab whose URL starts with `https://chromewebstore.google.com/` (use `--host-resolver-rules="MAP * ~NOTFOUND"` so nothing reaches Google; read the tab's URL only).
  - `shortcuts_list`: 10 rows with the keys and labels of the tables; `shortcuts_without_command_bar` (extra run with `--disable-features=LtCommandBar`, en only): 8 rows, no `#shortcutCommandBarNew`.
  - `search_finds_memory_saver_in_lt`: type "Memory Saver" (nl: the Dutch label of `memorySaverModeLabel`) in the settings search; the highlighted match is inside `settings-lt-page-index`, none inside `settings-performance-page-index`.
  - Exit code 0 only when every check passes; print `ok`/`FAIL` lines as the other tests do.

- [ ] **Step 2: Run it against the current build to see it fail**
  Run: `python3 tests/settings/lt_section_macos.py`
  Expected: FAIL at `menu_has_lt_first` (no `/ltBrowser`).

- [ ] **Step 3: Implement** the files above. `settings-lt-page-index` follows `performance_page_index.ts` (SearchableViewContainerMixinLit, RouteObserverMixinLit, switch views on `routes.LT_BROWSER` and `routes.BASIC`). `settings-lt-page` uses `settings-section` per group and `PrefServiceObserverMixinLit` like `memory_page.ts`. Strings and keys exactly as in the tables. Write the patch file and its `patches/series` line; check it with the reverse dry run from Global Constraints.

- [ ] **Step 4: Build** `JOBS=12 scripts/build-macos.sh` (background). Expected: the series step reports 0021 as already applied, build ends with exit 0.

- [ ] **Step 5: Run the tests**
  Run: `python3 tests/settings/lt_section_macos.py`, `python3 tests/sleeping/settings_labels_macos.py`, `python3 tests/spaces/sleeping_macos.py`, `python3 tests/rebrand/test_rebrand_strings.py`
  Expected: each exits 0; the new test prints PASS for en and nl.

- [ ] **Step 6: Commit** (only when the owner asks; see Global Constraints about 0020).

### Task 2: Move the lookalike warning options into the LT page

**Files:**
- Create: `SRC/chrome/browser/resources/settings/lt_page/lt_lookalike.{ts,html.ts,css}`
- Modify: `privacy_page/privacy_page.{html,ts}` (remove the `#ltLookalike` block, its styles, `LT_LOOKALIKE_*` constants, `ltLookalike*` properties, `mirrorPref` calls and methods: everything 0016 added there), `lt_page/lt_page_index.{ts,html.ts}` (view `lookalike` inside the Privacy group, after `#adBlockLine`), `settings/BUILD.gn`
- Modify: `patches/browserlt/0021-lt-settings-section.patch` (regenerate)
- Test: extend `tests/settings/lt_section_macos.py`; modify `tests/lookalike/lookalike_macos.py` (`SETTINGS = "chrome://settings/ltBrowser"` and the element path it walks; checks unchanged)

**Interfaces:**
- Consumes: `settings-lt-page-index` and its `showDefaultViews_` from Task 1.
- Produces: element `settings-lt-lookalike` with the ids 0016 used (`#ltLookalike`, `#ltLookalikeMode`, `#ltLookalikeSites`, `#ltLookalikeNoSites`, remove buttons) and the same strings, so `tests/lookalike/lookalike_macos.py` only changes the page it opens and the host element it searches under.

- [ ] **Step 1: Write the failing checks** in `tests/settings/lt_section_macos.py` (en and nl):
  - `lookalike_moved`: `settings-lt-lookalike #ltLookalikeMode` exists under `settings-lt-page-index`; at `chrome://settings/privacy` no `#ltLookalike` exists anywhere in the page.
  - `lookalike_mode_writes_pref`: choosing the "never" radio sets `browserlt.lookalike_warning.mode` to `0` (read with `chrome.settingsPrivate.getPref`); choosing "lookalike letters" sets `1`.
  - `search_finds_lookalike_in_lt`: searching the `ltLookalikeTitle` text highlights a match inside `settings-lt-page-index` only.
  Change `tests/lookalike/lookalike_macos.py` to open `chrome://settings/ltBrowser`.

- [ ] **Step 2: Run them against Task 1's build**
  Run: `python3 tests/settings/lt_section_macos.py`
  Expected: FAIL at `lookalike_moved`.

- [ ] **Step 3: Implement** `settings-lt-lookalike` by moving 0016's markup, inline CSS and logic out of `privacy_page.{html,ts}` unchanged in behaviour (`I18nMixinLit(PrefServiceObserverMixinLit(CrLitElement))`). Regenerate the patch from the pristine copies and re-check it with the reverse dry run.

- [ ] **Step 4: Build** `JOBS=12 scripts/build-macos.sh` (background). Expected: exit 0.

- [ ] **Step 5: Run the tests**
  Run: `python3 tests/settings/lt_section_macos.py`, `python3 tests/lookalike/lookalike_macos.py`, `python3 tests/lookalike/no_network_macos.py`, `python3 tests/sleeping/settings_labels_macos.py`
  Expected: each exits 0.

- [ ] **Step 6: Finish the patch header** (tested / not tested, including the bubble link read but not run) and re-read the whole patch: only the files listed in both tasks, no debug code.

- [ ] **Step 7: Commit** (only when the owner asks; see Global Constraints about 0020).
