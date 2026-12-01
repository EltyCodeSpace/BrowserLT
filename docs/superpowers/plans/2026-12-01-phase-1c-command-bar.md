# Phase 1c: Command bar Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Arc's command bar: Cmd+T and Cmd+L open a floating box that finds open tabs, bookmarks, history, recently closed tabs and actions, and nothing leaves the machine while typing.

**Architecture:** A native Views widget per browser window (`CommandBarView`). It owns a `CommandBarModel`, and the model drives a private `AutocompleteController` that holds only local providers. The model merges the controller's results with our own local sources: open tabs with their Space, recently closed tabs, actions, the empty-bar list and the search row. The merge rules live in a pure library (`command_bar_rows`), so they can be unit-tested in this tree. Two new commands take over Cmd+T and Cmd+L, and a feature switch gives the keys back to Chromium.

**Tech Stack:** Chromium 157 C++ (Views, components/omnibox, history, sessions), GN, gtest (hosted in `reading_mode_metrics_unittests`), Python 3 + chromedriver for end-to-end tests.

**Spec:** `docs/superpowers/specs/2026-12-01-command-bar-design.md`

## Global Constraints

- **Source tree:** all paths below are under `third_party/ungoogled-chromium-macos/build/src/` unless they start with `patches/`, `tests/` or `docs/`.
- **Build:** only `scripts/build-macos.sh`, with `JOBS` ≤ 16. Tell the owner before a build: it replaces both apps in `build/` unless one of them is running.
- **Test runs:** a temporary `--user-data-dir` plus `--use-mock-keychain --no-first-run`. Stop a browser only with `pkill -f "user-data-dir=<temp path>"`. Never use osascript, System Events or screen capture (the owner declined screen access).
- **No network while typing:** these providers must never be created: `kSearch`, `kKeyword`, `kZeroSuggest`, `kZeroSuggestLocalHistory`, `kDocument`, `kClipboard`, `kOnDeviceHead`, `kVoiceSuggest`, `kHistoryEmbeddings`, `kHistoryClusterProvider`, `kHistoryFuzzy`, `kFeaturedSearch`, `kEnterpriseSearchAggregator`, `kContextualSearch`, `kCrossDeviceTab`, `kUnscopedExtension`, `kMostVisitedSites`, `kQueryTile`, `kOpenTab`, `kTabGroup`, `kRecentlyClosedTabs`, `kCalculator`, `kVerbatimMatch`.
- **Allowed provider set**, exactly: `kBookmark | kBuiltin | kHistoryQuick | kHistoryUrl | kShortcuts`.
- **No network favicons.** Icons come from the tab or from the local `favicon::FaviconService` only.
- **Size:** about 600 px wide, at most 8 rows, centred horizontally near the top of the content area.
- **Feature switch:** `kLtCommandBar`, `FEATURE_ENABLED_BY_DEFAULT`, name `"LtCommandBar"`. With it off, Cmd+T does `IDC_NEW_TAB` and Cmd+L does `IDC_FOCUS_LOCATION`.
- **Test switch:** `--lt-test-actions`. Without it, the debug page reports `"test_actions": false` and runs nothing.
- **Strings:** English only. New strings go in a new `.grdp` that is listed in `chrome/app/generated_resources.grd.gritdeps`. Adding strings rebuilds about 3,300 files.
- **Patch rules:** everything goes into the new `patches/browserlt/0015-command-bar.patch`, added last in `patches/series`. The exception is a hunk on or right next to lines another patch added: that hunk goes into that patch (the build checks each patch alone with `patch -p1 -F0 -R --dry-run`).
- **Licence header:** every new file starts with the project's MPL-2.0 header, as in the existing `chrome/browser/browserlt/` files.
- **Git:** commit only when the owner asks. Stage specific files. Use the noreply author address. Add the `Co-Authored-By` trailer.

## Review Focus

1. **The window or tab goes away while the bar is open.** Closing the window must close the bar without a crash. Closing the tab that Cmd+L was opened on, then pressing Enter, opens the address in a new tab instead. Tests are in Task 4 (unit-level fallback) and Task 7 (end to end).
2. **A tab chosen from the list closed after the list was built.** Choosing it opens its address in a new tab and does not crash. Test in Task 4.
3. **Window without Spaces** (incognito, or `--disable-features=LtSpaces`). The bar works, shows no Space rows or Space actions, and new tabs open normally. In incognito the empty bar shows only the window's open tabs: no history and no recently closed tabs. Test in Task 7.
4. **No default search engine, or plain text that is also a `javascript:` URL.** With no default engine there is no search row. A `javascript:` input is never loaded from the bar. Tests in Task 1 (rows) and Task 4.
5. **Whitespace-only input.** It counts as empty and shows the empty-bar list. Test in Task 1.

---

## File Structure

New, all in `chrome/browser/browserlt/command_bar/`:

| File | Responsibility |
|---|---|
| `BUILD.gn` | targets `:rows` (pure), `:rows_unittests`, `:command_bar` |
| `command_bar_rows.{h,cc}` | `Row` type and pure merge, match and dedupe rules |
| `command_bar_rows_unittest.cc` | gtest for the above |
| `command_bar_features.{h,cc}` | `kLtCommandBar`, `kLtTestActionsSwitch` |
| `command_bar_sources.{h,cc}` | reads open tabs (with Space), recently closed, recent history, search URL, actions; turns them into `Row`s |
| `command_bar_model.{h,cc}` | owns the `AutocompleteController`, merges, holds the selection |
| `command_bar_view.{h,cc}` | the widget, text field, row list, keys, choosing |
| `command_bar_internals_source.{h,cc}` | `chrome://lt-command-bar-internals/`, test actions behind the switch |
| `command_bar_strings.grdp` | English strings |

Upstream files with small hooks:

- `chrome/app/chrome_command_ids.h`
- `chrome/browser/ui/actions/chrome_action_id.h`
- `chrome/browser/ui/browser_actions.cc`
- `chrome/browser/ui/browser_command_controller.cc`
- `chrome/browser/ui/cocoa/accelerators_cocoa.mm`
- `chrome/browser/global_keyboard_shortcuts_mac.mm` (only if Task 5 shows it is needed)
- `chrome/browser/browserlt/BUILD.gn` (test host dep)
- `chrome/services/reading_mode_metrics/BUILD.gn` (test host dep, see patch 0009)
- `chrome/app/generated_resources.grd` and `.gritdeps`
- `chrome/browser/ui/BUILD.gn`

**Making the patch.** Before the first edit of an upstream file, copy it to `<scratchpad>/pristine15/<same path>`. Generate 0015 with `diff -uN` per file (`a/`, `b/` prefixes, paths relative to `src/`), new files against `/dev/null`, with a `#` header on top as the other patches have. Check it with `patch -p1 -F0 -R --dry-run` from `src/`.

---

### Task 1: Pure row rules (`command_bar_rows`)

**Files:**
- Create: `chrome/browser/browserlt/command_bar/{BUILD.gn,command_bar_rows.h,command_bar_rows.cc,command_bar_rows_unittest.cc}`
- Modify: the test host. Add `//chrome/browser/browserlt/command_bar:rows_unittests` to the deps of `reading_mode_metrics_unittests`, next to `sidebar_style_unittests`. That hunk belongs to patch 0009 if it touches 0009's lines.

**Interfaces:**
- Produces (namespace `browserlt::command_bar`), depending only on `//base` and `//url`:
  ```cpp
  enum class RowKind { kOpenTab, kBookmark, kHistory, kRecentlyClosed, kAction, kSearch, kUrl };
  struct Row {
    RowKind kind;
    std::u16string title;     // shown text
    std::u16string detail;    // shown on the right ("Switch to tab", "Bookmark", ...)
    GURL url;                 // empty for actions
    int space_id = 0;         // kOpenTab: Space of the tab, 0 = none
    int tab_handle = 0;       // kOpenTab: tabs::TabHandle raw value, 0 = none
    int restore_id = 0;       // kRecentlyClosed: SessionID raw value
    std::string action_id;    // kAction: see Task 3
    int relevance = 0;        // kHistory/kBookmark/kUrl: from the controller
  };
  inline constexpr size_t kMaxRows = 8;
  std::u16string Normalize(std::u16string_view text);  // trim + lower case
  bool Matches(std::u16string_view normalized_query, const Row& row);  // every query word is a prefix of a word in title or url spec
  std::vector<Row> EmptyBarRows(std::vector<Row> open_tabs, std::vector<Row> recent);
  std::vector<Row> TypedRows(std::vector<Row> open_tabs, std::vector<Row> controller,
                             std::vector<Row> actions, std::vector<Row> closed,
                             std::optional<Row> search, bool input_is_url);
  ```

- [ ] **Step 1: Write the failing tests** in `command_bar_rows_unittest.cc`, suite `CommandBarRowsTest`:
  - `NormalizeTrimsAndLowers`: `Normalize(u"  GitHub ") == u"github"`; `Normalize(u" \t ")` is empty.
  - `MatchesWordPrefixes`: a row titled `u"GitHub – BrowserLT"` matches `u"git"`, `u"brow git"` and `u"browserlt"`. It does not match `u"hub"` or `u"gitx"`.
  - `EmptyBarTabsThenRecentNoDuplicates`: 3 tabs and 7 recent rows, 2 of which have a tab's URL. The result is the 3 tabs in order, then the 5 other recent rows in order (8 rows).
  - `EmptyBarCapsAtEight`: 10 tabs give 8 rows.
  - `TypedOrder`: the order is open tabs, then controller rows, then actions, then recently closed. The search row is last when `input_is_url == false`.
  - `TypedUrlFirst`: with `input_is_url == true`, the controller row of kind `kUrl` comes first, before open tabs. There is no search row even if one is passed.
  - `TypedDropsDuplicatesOfOpenTabs`: a controller row and a closed row with the same URL as an open tab are dropped.
  - `TypedKeepsSearchRowWhenFull`: 12 candidate rows plus a search row give 8 rows, and the last one is the search row.
  - `TypedNoSearchRowWhenNone`: `search == std::nullopt` gives no `kSearch` row.

- [ ] **Step 2: Build and see the tests fail.** Run from `src/`:
  `ninja -C out/Default reading_mode_metrics_unittests`
  Expected: a compile failure (`command_bar_rows.h` not found or symbols missing).

- [ ] **Step 3: Implement** `command_bar_rows.{h,cc}` with the signatures above. Duplicates are compared with `GURL::spec()` after `GURL::GetWithoutRef()`.

- [ ] **Step 4: Run the tests.**
  `out/Default/reading_mode_metrics_unittests --gtest_filter='CommandBarRowsTest.*'`
  Expected: every test passes. Also run `--gtest_filter='SidebarStyleTest.*'` and expect it to still pass.

---

### Task 2: Feature, switch and strings

**Files:**
- Create: `command_bar_features.{h,cc}`, `command_bar_strings.grdp`
- Modify: `chrome/app/generated_resources.grd` (`<part file="...command_bar_strings.grdp" />`) and its `.gritdeps`

**Interfaces:**
- Produces:
  - `BASE_DECLARE_FEATURE(kLtCommandBar);`
  - `inline constexpr char kLtTestActionsSwitch[] = "lt-test-actions";`
  - `bool TestActionsAllowed();` returns whether the switch is on the current process command line.
  - String ids:
    - `IDS_LT_COMMAND_BAR_PLACEHOLDER` "Search or enter address"
    - `IDS_LT_COMMAND_BAR_SWITCH_TO_TAB` "Switch to tab"
    - `IDS_LT_COMMAND_BAR_BOOKMARK` "Bookmark"
    - `IDS_LT_COMMAND_BAR_HISTORY` "History"
    - `IDS_LT_COMMAND_BAR_RECENTLY_CLOSED` "Recently closed"
    - `IDS_LT_COMMAND_BAR_ACTION` "Action"
    - `IDS_LT_COMMAND_BAR_SEARCH` "Search \"$1\""
    - `IDS_LT_COMMAND_BAR_NEW_SPACE` "New Space"
    - `IDS_LT_COMMAND_BAR_SWITCH_SPACE` "Switch to Space $1"
    - `IDS_LT_COMMAND_BAR_COPY_URL` "Copy URL"
    - `IDS_LT_COMMAND_BAR_PIN_TAB` "Pin tab"
    - `IDS_LT_COMMAND_BAR_UNPIN_TAB` "Unpin tab"
    - `IDS_LT_COMMAND_BAR_TOGGLE_SIDEBAR` "Show or hide sidebar"
    - `IDS_LT_COMMAND_BAR_CLEAR_HISTORY` "Clear history"
    - `IDS_LT_COMMAND_BAR_ACCESSIBLE_NAME` "Command bar"

- [ ] **Step 1:** Add the files and the `:command_bar` GN target. It contains everything except `:rows` and the tests.
- [ ] **Step 2: Build check.** `ninja -C out/Default chrome/browser/browserlt/command_bar:command_bar` compiles. The strings rebuild (~3,300 files) happens here once.

---

### Task 3: Local sources (`command_bar_sources`)

**Files:**
- Create: `command_bar_sources.{h,cc}`

**Interfaces:**
- Consumes: `Row` and `Matches` (Task 1), the string ids (Task 2), `SpaceService` (`GetSpaces`, `GetActiveSpace`, `GetTabs`, `ShowsSpaces`).
- Produces (namespace `browserlt::command_bar`):
  ```cpp
  // Open tabs of this profile in every normal window. With `query` empty: only the
  // tabs of `window`'s active Space (all of the window's tabs without Spaces),
  // most recently active first. Otherwise: every tab that Matches().
  std::vector<Row> OpenTabRows(BrowserWindowInterface* window, std::u16string_view query);
  // Up to 3 TabRestoreService tab entries that Matches(). Empty for an off-the-record profile.
  std::vector<Row> RecentlyClosedRows(Profile* profile, std::u16string_view query);
  // Last-visited pages, newest first, at most 8, local history DB only.
  // Empty for an off-the-record profile.
  void RecentHistoryRows(Profile* profile, base::OnceCallback<void(std::vector<Row>)> done,
                         base::CancelableTaskTracker* tracker);
  // Default search engine's URL for `text`, or nullopt when none is set.
  std::optional<Row> SearchRow(Profile* profile, const std::u16string& text);
  // Action rows that Matches(): "new-space", "space:<id>" (one per Space other
  // than the shown one), "copy-url", "pin-tab" or "unpin-tab", "toggle-sidebar",
  // "clear-history". No Space rows when the window shows no Spaces.
  std::vector<Row> ActionRows(BrowserWindowInterface* window, std::u16string_view query);
  ```
  - Recent history comes from `history::HistoryService::QueryHistory` with `QueryOptions{max_count = 16, duplicate_policy = REMOVE_ALL_DUPLICATES}` and `HistoryService::ServiceAccessType::EXPLICIT_ACCESS`. Trim to 8 after `EmptyBarRows` dedupes.
  - Recently closed comes from `TabRestoreServiceFactory::GetForProfile`, entries of type `TAB`.
  - The search URL comes from `TemplateURLServiceFactory` → `GetDefaultSearchProvider()->url_ref().ReplaceSearchTerms(...)`, with no suggest URL used.

- [ ] **Step 1:** Implement the functions. They have no unit tests in this tree: their deps need `//chrome/test:test_support`, which does not build here (see patch 0010's header). Task 7 tests them end to end.
- [ ] **Step 2: Build check.** The `:command_bar` target compiles.

---

### Task 4: Model and choosing (`command_bar_model`)

**Files:**
- Create: `command_bar_model.{h,cc}`

**Interfaces:**
- Consumes: Tasks 1–3, `ChromeAutocompleteProviderClient(Profile*)`, `AutocompleteController`, `AutocompleteInput` (page classification `metrics::OmniboxEventProto::OTHER`, `ChromeAutocompleteSchemeClassifier`).
- Produces:
  ```cpp
  enum class Mode { kNewTab, kEditCurrent };
  inline constexpr int kProviderTypes = /* the allowed set, Global Constraints */;
  class CommandBarModel : public AutocompleteController::Observer {
   public:
    CommandBarModel(BrowserWindowInterface* window, Mode mode,
                    base::RepeatingClosure on_rows_changed);
    void SetText(const std::u16string& text);   // starts a query; empty after Normalize() -> empty-bar list
    const std::vector<Row>& rows() const;
    size_t selected() const;
    void Move(int delta);                        // wraps around
    // Runs the selected row. Returns false when nothing was done (no rows).
    bool Choose();
    Mode mode() const;
  };
  ```
  - `kProviderTypes` gets a `static_assert` that it has no bit from the forbidden list in the Global Constraints.
  - `Choose()` per kind:
    - `kOpenTab`: if the handle still resolves, call `SpaceService::SwitchTo` when the tab's Space differs, then activate the tab. If it no longer resolves, fall back to opening the URL as below.
    - `kUrl`, `kBookmark`, `kHistory`, `kSearch`: in `kNewTab` mode, `Navigate()` with `NEW_FOREGROUND_TAB`. In `kEditCurrent` mode, `CURRENT_TAB`; if the tab Cmd+L was opened on is gone, use `NEW_FOREGROUND_TAB`. A URL with the `javascript` scheme is never loaded: `Choose()` returns false.
    - `kRecentlyClosed`: `TabRestoreService::RestoreEntryById`.
    - `kAction`:
      - "new-space": `SpaceService::CreateSpace` with the next default name, then `SwitchTo`.
      - "space:<id>": `SwitchTo`.
      - The others run `IDC_COPY_URL`, `IDC_WINDOW_PIN_TAB` (or what patch 0012 uses for Cmd+D), `IDC_TOGGLE_VERTICAL_TABS_COLLAPSE`, `IDC_CLEAR_BROWSING_DATA` through `chrome::ExecuteCommand`.

- [ ] **Step 1:** Implement. The tab Cmd+L was opened on is held as a `tabs::TabHandle` taken at construction.
- [ ] **Step 2: Build check.** The `:command_bar` target compiles, and the `static_assert` holds.

---

### Task 5: The view, commands and keys

**Files:**
- Create: `command_bar_view.{h,cc}`
- Modify: `chrome_command_ids.h` (`IDC_LT_COMMAND_BAR`, `IDC_LT_COMMAND_BAR_EDIT`, next to patch 0012's `IDC_LT_SWITCH_SPACE_*`; that hunk then goes into 0012), `chrome_action_id.h` and `browser_actions.cc` (patch 0012's pattern), `browser_command_controller.cc` (enable both and execute them), `accelerators_cocoa.mm` (`{IDC_LT_COMMAND_BAR, EF_COMMAND_DOWN, VKEY_T}` and `{IDC_LT_COMMAND_BAR_EDIT, EF_COMMAND_DOWN, VKEY_L}`, with the `IDC_NEW_TAB` and `IDC_FOCUS_LOCATION` keys removed). The File menu entries "New Tab" and "Open Location…" keep their commands and lose their keys.

**Interfaces:**
- Consumes: `CommandBarModel` (Task 4), strings (Task 2), `sidebar_style` for colours.
- Produces:
  ```cpp
  // Opens the bar in `window`, or focuses it when it is already open (switching its mode).
  void ShowCommandBar(BrowserWindowInterface* window, Mode mode);
  // The open bar of `window`, or nullptr. Used by the debug page (Task 6).
  CommandBarView* GetCommandBar(BrowserWindowInterface* window);
  class CommandBarView : public views::WidgetDelegateView, public views::TextfieldController {
   public:
    void SetTextForTesting(const std::u16string& text);
    bool PressForTesting(ui::KeyboardCode key);   // VKEY_DOWN/UP/TAB/RETURN/ESCAPE
    const CommandBarModel& model() const;
  };
  ```
  - A borderless child widget of the browser's widget. It is registered on the window with `ui::ScopedUnownedUserData<CommandBarView>`, so there is one per window.
  - It closes on Esc, on deactivation of the browser widget, on a click outside and after `Choose()` returns true.
  - The command handlers check `kLtCommandBar`. When it is off, they run `IDC_NEW_TAB` or `IDC_FOCUS_LOCATION` instead. In `kEditCurrent` mode the text field starts with the current tab's URL, all selected.

- [ ] **Step 1:** Implement the view and hooks.
- [ ] **Step 2: Build** with `JOBS=16 scripts/build-macos.sh` (tell the owner first), after generating patch 0015 and checking every patch with the dry run.
- [ ] **Step 3: Key check without screen.** Start the test copy with chromedriver and `--lt-test-actions`, and run Task 6's `?command=` equivalents. If Cmd+T still reaches `IDC_NEW_TAB` through the main menu, also bind the keys in `global_keyboard_shortcuts_mac.mm`, as patch 0012 did for Cmd+D. Record which one was needed in the patch header.

---

### Task 6: Debug page behind `--lt-test-actions`

**Files:**
- Create: `command_bar_internals_source.{h,cc}`. Register it with `content::URLDataSource::Add` from the `BrowserCommandController` constructor hook (idempotent per profile).

**Interfaces:**
- Consumes: `GetCommandBar`, `ShowCommandBar`, `CommandBarView` testing methods.
- Produces `chrome://lt-command-bar-internals/`, which returns JSON:
  ```json
  {"enabled": true, "test_actions": true, "open": true, "mode": "new|edit",
   "text": "...", "selected": 0,
   "rows": [{"kind": "open_tab|bookmark|history|recently_closed|action|search|url",
             "title": "...", "url": "...", "space": 0, "action": "..."}],
   "action": {...}}
  ```
  - Actions (one per request, in the window of the requesting tab): `?open=new|edit`, `?type=<text>`, `?key=down|up|tab|enter|esc`.
  - Without the switch, the response is only `{"enabled": …, "test_actions": false}` and no action runs.

- [ ] **Step 1: Write the failing check** in `tests/command_bar/command_bar_macos.py` (Task 7 file). Without the switch, the page answers `test_actions: false`, and `?open=new` leaves `"open"` false.
- [ ] **Step 2:** Implement, build, and run the check: PASS.

---

### Task 7: End-to-end test (`tests/command_bar/command_bar_macos.py`)

**Files:**
- Create: `tests/command_bar/command_bar_macos.py`. Reuse `Session`, `Checks`, `call` and `free_port` by importing them from `tests/spaces/spaces_macos.py` (add `tests/spaces` to `sys.path`). Do not copy them.

Usage: `python3 tests/command_bar/command_bar_macos.py <app> <chromedriver>`. It prints `PASS (<n> checks)` or the failures and exits with 1.

Read the bar's state with `Session.peek()` (no `use()`: activating the window closes the bar). Serve pages from a local `http.server` on 127.0.0.1, as the Spaces test does.

- [ ] **Step 1: Write the checks** (each its own `c.check`):
  - `cmd_t_empty_lists_space_tabs`: with 3 tabs in Space A and 2 in Space B, `?open=new` gives `text == ""` and rows that start with A's 3 tabs.
  - `esc_leaves_no_tab`: the tab count is the same before `?open=new` and after `?key=esc`.
  - `type_finds_tab_in_other_space`: typing B's tab title gives a first row of kind `open_tab` with `space == B`. After `?key=enter`, the active Space is B and no tab was added.
  - `new_tab_lands_in_active_space`: typing a local URL that is not open, then Enter, gives one more tab, in the active Space and in its storage (`space_storage` from the Spaces debug page).
  - `cmd_l_loads_in_same_tab`: `?open=edit` gives `text` equal to the current URL. After typing another local URL and Enter, the tab count is the same and the current tab's URL changed.
  - `search_row_last_and_only_on_enter`: typing `lt command bar test` gives a last row of kind `search`.
  - `recently_closed_found`: close a tab with a unique title, type it, and expect a `recently_closed` row. Enter brings the tab back.
  - `actions`: `new` gives the action "new-space". Enter creates a Space and shows it.
  - `no_spaces_window` (Review Focus 3): in incognito, `?open=new` works, no row is of kind `action` with a `space:` id, and the empty list holds only that window's tabs.
  - `whitespace_is_empty` (Review Focus 5): typing `"   "` gives the same rows as the empty bar.
  - `window_closed_while_open` (Review Focus 1): `?open=new` in window 2, close window 2, and the browser is still running (`/status`, and the window-1 debug page answers).
  - `feature_off`: with `--disable-features=LtCommandBar`, the `IDC_LT_COMMAND_BAR` command (via the Spaces page `?command=`) adds a tab, as Cmd+T did before.
- [ ] **Step 2: Run** against the built test copy. Expected: `PASS`. Fix and rebuild until it passes. Each failure gets its root cause found first.
- [ ] **Step 3: Rerun** `tests/spaces/spaces_macos.py` and `tests/spaces/storage_macos.py`. Expected: both still PASS.

---

### Task 8: No network while typing, and memory

**Files:**
- Create: `tests/command_bar/no_network_macos.py`.
  - It starts the browser with `--log-net-log=<tmp>` and `--lt-test-actions`, with chromedriver's `excludeSwitches: ["disable-background-networking"]`. It also samples `lsof -i` for the profile's processes every 2 s, as `tests/phone_home/run-macos.sh` does.
  - It parses the net log with `tests/phone_home/netlog_requests.py`.

- [ ] **Step 1: Write the test.**
  - It opens the bar and types each of `g`, `gi`, `git`, `github`, `example.com`, `https://example.org/x`, `lt command bar privacy`, and `weather tomorrow`, waiting 2 s after each, without Enter. Then it presses Esc.
  - Expected: 0 requests, 0 DNS lookups, 0 connections, 0 sockets.
  - Positive control: the same run with Enter on `example.com` must FAIL. That shows the test can see traffic.
- [ ] **Step 2: Run** both. Expected: the main run PASS and the control FAIL.
- [ ] **Step 3: Memory check**, in the same file as `--memory`.
  - Open and close the bar once, then read the browser process RSS (`ps -o rss`).
  - Then open, type `git`, and close 20 times, and read it again.
  - Expected: the second value is at most 5,120 KB above the first.

---

### Task 9: Patch, docs and hand-over

**Files:**
- Create: `patches/browserlt/0015-command-bar.patch`. Its header follows the style of patch 0014:
  - what it does;
  - the owner's decisions with dates (2026-12-01 "A, Arc-stijl", "Ja, optie 1");
  - the providers used and banned;
  - the new commands and keys;
  - the switches;
  - what was verified, with the test names and results;
  - what was not verified (look, real key presses).
- Modify: `patches/series` (append `browserlt/0015-command-bar.patch`), and patch 0012's header ("Not added … command bar" no longer holds; it now says Cmd+T and Cmd+L open the command bar).

- [ ] **Step 1: Dry-run every patch** in `patches/series` against the tree, as `scripts/build-macos.sh` does. Expected: all OK.
- [ ] **Step 2: Rerun Tasks 1, 7 and 8** on the final build. Expected: all PASS (Task 8's control FAILs).
- [ ] **Step 3:** Tell the owner what to look at in their own copy:
  - Cmd+T and Cmd+L;
  - typing;
  - arrow keys;
  - Esc;
  - clicking a row;
  - clicking outside;
  - the look in light and dark, with and without glass.
- [ ] **Step 4:** Commit only after the owner says so: the patch files, `patches/series`, the tests and this plan.
