# Command bar design

Date: 2026-12-01
Status: draft, for the owner's approval
Issue: #15. Plan: 1c (named in the phase 1a and 1b plans).

## 1. Intent

Arc shuts down on 22 December 2026, and this browser keeps Arc's way of
working. In Arc, the command bar is how you go anywhere: you open one box
from the keyboard and type an address, a search, the name of an open tab or
an action. The project owner chose to copy Arc's command bar, not to improve
Chromium's address bar (2026-12-01, "A, Arc-stijl").

Two rules from the project design apply in full:

- **No data to third parties.** Suggestions come only from local history,
  bookmarks and open tabs. Nothing leaves the machine while you type. Typed
  text reaches the search engine only when you press Enter on a search.
- **Low RAM.** No extra renderer process for the bar.

## 2. Goals

- Cmd+T opens the bar empty. Choosing an address or a search opens it in a
  **new tab in the active Space**. Esc, or a click outside the bar, closes it
  and **leaves no empty tab**.
- Cmd+L opens the bar with the current tab's address filled in and selected.
  Enter loads the result **in the current tab**.
- An empty bar lists the open tabs of the current Space, then a few recent
  pages.
- While you type, suggestions come from:
  - open tabs, shown as "Switch to tab", so you don't open a second copy;
  - bookmarks;
  - history;
  - recently closed tabs;
  - actions.
- Choosing a tab that is in another Space switches to that Space first, then
  to the tab.
- Actions in the first version:
  - New Space;
  - Switch to Space <name> (one row per Space);
  - Copy URL;
  - Pin or unpin tab;
  - Show or hide sidebar;
  - Clear history (opens the settings page for clearing browsing data; it
    does not clear anything itself).
- Keys: Up and Down (and Tab and Shift+Tab) move the selection, Enter
  chooses, Esc closes.

## 3. Non-goals (for now)

- Removing or hiding the address bar in the toolbar. It stays as it is.
- Actions beyond the list above. More can be added later as rows from the
  same action source.
- Arc's other overlays: Little Arc, Peek and the "Library" (phase 2).
- Translations of the new strings (English only, as for the Space switcher).

## 4. Anti-goals (a failure even if it works)

- Any network request while typing: search suggestions, zero-suggest, a
  document search, on-device model downloads, an answer or entity lookup,
  favicon fetches for rows that are not open tabs.
- Reading the clipboard (Chromium's clipboard suggestion source stays off).
- AI mode, or any Google feature.
- An empty new tab left behind when the bar is cancelled.
- A tab opened from the bar landing outside the active Space or in the wrong
  Space's site data (section 6).
- Larger changes to upstream Chromium files than the hooks need. Every
  upstream file touched makes each Chromium update harder.

## 5. Approaches considered

| # | Approach | Trade-off |
|---|---|---|
| 1 | **Own native (Views) window** with a text field and a result list, driving Chromium's `AutocompleteController` directly. It runs only the local providers, plus our own action provider. | The most UI work of the three (list, keys, icons). In exchange, we choose exactly which providers run, so "nothing fetched while typing" is guaranteed and testable. No renderer process. Almost all code is in our own files. |
| 2 | Reuse Chromium's experimental "full WebUI omnibox" (`chrome/browser/ui/webui/omnibox_popup/`, `omnibox_popup_full_presenter`) and place it in the middle of the window. | Little UI to build. But it is experimental code tied to the location bar, with Google AI-mode parts. It adds a renderer (RAM), and it changes with nearly every Chromium version. |
| 3 | Put the real location bar classes (`OmniboxViewViews` and the popup view) into our own window. | Looks exactly like Chromium's address bar. But those classes are tied to the toolbar's `LocationBarView`, so it would mean many patched upstream files and hard updates. |

**Chosen: 1** (the owner, 2026-12-01: "Ja, optie 1"). It fits all three
project goals: no data out, low RAM, and staying maintainable next to
Chromium.

## 6. What exists today that this builds on

- **Suggestions.** `components/omnibox/browser/` has an
  `AutocompleteController` that takes an `AutocompleteControllerConfig`. The
  config has a `provider_types` bitmap, so a caller chooses which providers
  exist at all. The local ones we use are history quick, history URL,
  bookmark, shortcuts, open tab and builtin. The ones that must never be
  created are search, keyword, zero suggest, document, clipboard, on-device
  head, voice, history embeddings and cluster, featured search, enterprise
  search, contextual search, cross-device tabs and unscoped extension. A
  provider that is never created cannot fetch.
- **Gaps in those providers on macOS** (checked in this tree):
  - `OpenTabProvider` gives nothing for empty input outside Android, and it
    knows nothing about Spaces.
  - History and bookmark providers do not run on empty input.
  - `RecentlyClosedTabsProvider::Start` is a stub that returns one
    placeholder URL.
  - `TabGroupProvider` only runs on Android Hub and Tab Search pages.

  So the empty list, recently closed rows and the plain search row are our
  own code (section 7.3).
- **Commands.** Cmd+T is `IDC_NEW_TAB` and Cmd+L is `IDC_FOCUS_LOCATION`,
  both in `chrome/browser/ui/browser_command_controller.cc`. Commands run
  through Chromium's actions (`kUseActionsForBrowserCommands` is on), so a
  new command needs an id, an action id and an action item (see patch 0012).
- **Spaces.** `chrome/browser/browserlt/spaces/space_service.h` provides:
  - `GetSpaces()`, `CreateSpace()`, `SwitchTo()`, `GetActiveSpace()` and
    `GetTabs(space)`;
  - a callback for changes;
  - a hook that already puts every new tab into the active Space's group.
- **Space storage.** `browser_navigator.cc` asks
  `browserlt::SiteInstanceForNewTab()` for the site data of a new tab, so a
  tab opened through `Navigate()` lands in the active Space's storage. A page
  can never move between storages. Loading in the current tab (Cmd+L) keeps
  that tab's storage, which is correct.
- **Look.** The glass sidebar (patch 0009) and the Space switcher (patch
  0013) are Views code with an existing style (`sidebar_style.*`).
- **Shortcuts.** Patch 0012 lists "command bar" under "not added, because
  the feature does not exist here".

## 7. Design

### 7.1 Window

- A borderless, floating `views::Widget`, a child of the browser window. It
  is centred horizontally near the top of the browser's content area.
- About 600 px wide, at most 8 result rows. It shrinks to fit when the
  window is narrower (the 16 px side margin is the builder's call).
- One per browser window. Opening it again while it is open moves focus back
  into it.
- It closes on Esc, on a click outside, when the window loses focus, and
  after a choice is made.

```
┌──────────────────────────────────────────────┐
│ 🔍  git|                                     │
├──────────────────────────────────────────────┤
│ ▸ ⇥  GitHub – BrowserLT        Switch to tab │
│   ★  github.com/EltyCodeSpace  Bookmark      │
│   ⏱  gitlab.com/…              History       │
│   🔍  Search "git"                            │
│   ⚡  New Space…                 Action       │
└──────────────────────────────────────────────┘
```

### 7.2 Behaviour

| Opened with | Prefill | Enter on an address or search | Esc |
|---|---|---|---|
| Cmd+T (`IDC_NEW_TAB` from the keyboard) | empty | new foreground tab in the active Space | close, no tab |
| Cmd+L (`IDC_FOCUS_LOCATION`) | current address, selected | load in the current tab | close, current tab unchanged |

- Only the **keyboard** commands open the bar. The new-tab button, the menu
  entry "New Tab", links from other apps and `window.open` keep creating
  tabs as now.
- "Switch to tab" activates the existing tab. If the tab is in another
  Space, the bar calls `SpaceService::SwitchTo()` first.
- A plain search goes to the default search engine only on Enter.
- Actions run the matching existing command where one exists, for example
  pin, sidebar, copy URL and the clear-browsing-data page. "New Space" and
  "Switch to Space" use `SpaceService`.
- With Spaces off (`--disable-features=LtSpaces`, or a window that shows no
  Spaces), the bar still works, without the Space rows and Space switching.

### 7.3 Suggestions

- Each bar owns its own `AutocompleteController`. Its `provider_types`
  contains only the local providers in section 6. It also holds our own
  providers, all local and synchronous or reading local databases only:
  - `LtActionProvider` matches the typed text against action names and
    Space names.
  - `LtRecentlyClosedProvider` reads `TabRestoreService` and matches typed
    text against the titles and addresses of recently closed tabs.
  - `LtSearchRow` adds one row, "Search '<text>'", for any non-empty text
    that is not an address. It builds the default search engine's URL with
    the text, and the URL is only loaded on Enter. There are no keywords and
    no site search ("yt foo") in this version (design call, not the owner's, 2026-12-01;
    it can come back later without network suggestions).
- Empty input does not go through the controller. The bar fills it itself:
  - the open tabs of the current Space, most recently active first, from
    `SpaceService::GetTabs()` (or the window's tab strip without Spaces);
  - then the most recently visited pages from the history service, leaving
    out pages already open as a tab;
  - up to 8 rows in total.
- Tab and Shift+Tab move the selection. There is no tab-to-search.
- Row icons come from the local favicon database or the tab itself. There
  are no network favicon fetches.

### 7.4 Switch

- A `base::Feature`, `kLtCommandBar`, enabled by default, in the style of
  `kLtSpaceStorage`.
- With it off, Cmd+T and Cmd+L do what they do in Chromium.

### 7.5 Where the code goes

- New files in `chrome/browser/browserlt/command_bar/`: the view, the
  controller glue, the action provider and unit tests.
- New patch: `patches/browserlt/0015-command-bar.patch`.
- Upstream files get only small hooks: the two commands, the
  provider-client type for the action provider, and BUILD deps. A hook on
  lines another patch already changed goes into that patch (the build checks
  each patch separately with `-F0`).

## 8. Testing

Unattended, with the recipe in the project's test notes:

- Unit tests for `LtActionProvider` matching and for the provider set (the
  bitmap contains no network provider).
- An automated test (chromedriver plus the debug page, like
  `tests/spaces/`). It opens the bar, types, chooses, and checks:
  - the new tab's Space and storage;
  - that Esc leaves no tab;
  - that Cmd+L loads in the same tab;
  - that "Switch to tab" across Spaces works.
- The phone-home test with typing: open the bar and type a set of words
  without pressing Enter. Then check the network log, DNS lookups and
  sockets, using `tests/phone_home/run-macos.sh`. It must find 0 requests.
- A memory check. Open and close the bar once, then measure the browser
  process. Open and close it 20 more times, typing each time, and measure
  again. It passes when the second value is at most 5 MB above the first
  (no lasting growth).

Seen by the owner (no screen access for us): the look of the bar, real key
presses and clicks, and focus behaviour.

## 9. Left to the builder

- Exact sizes, colours and spacing, within the sidebar's style.
- How the test drives the bar. Whatever test hook is added (for example a
  debug-page action that types into the bar) works only when the browser
  was started with a new switch, `--lt-test-actions`. Without it the hook
  does nothing. Gating the existing `chrome://lt-spaces-internals` actions
  the same way is a separate follow-up, not part of this work.
- Ordering and scores of the rows within Chromium's normal relevance rules.
- Whether "recently closed" rows and the history rows share a section
  header.
