# Pinned tabs as tiles: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Space's pinned tabs show as icon tiles, three per row, under the Space's name at the top of the sidebar.

**Architecture:** Chromium already lays pinned tabs out in `PinnedTabContainerView::CalculateVerticalLayout` (`chrome/browser/ui/views/tabs/common/pinned_tab_container_view.cc`): as many 32×32 icon squares per row as fit (`kVerticalTabMinWidth` 32, `kVerticalTabPinnedHeight` 32, 4 px gaps), one per row when collapsed. So pinned tabs should already look like small squares, and the owner sees no change when pinning: Task 1 first finds out why (a bug, or squares too small to notice). Task 2 changes that layout to exactly three columns of taller tiles with a background, Task 3 adds the Space's name above them. Everything is in one new patch, `patches/browserlt/0022-pinned-tiles.patch`, except hooks on lines earlier patches added, which go into those patches (the build checks every patch on its own against the tree).

**Tech Stack:** Chromium 157 views (C++), GRIT strings (`lt_strings.grdp`, Dutch in `generated_resources_nl.xtb`), Python + chromedriver headless tests using LT's debug page (patch 0010).

**Spec:** `docs/superpowers/specs/2026-12-07-pinned-tiles-design.md`

## Global Constraints

- Expanded sidebar: exactly 3 tiles per row, tile width = (available width − 2 gaps) / 3, gap 4 px (`kTabPadding`); fewer than 3 pinned tabs still use one-third width each. Collapsed sidebar: 1 per row (as now).
- Tile height 40 px (`kVerticalTabPinnedHeight` 32 → 40). Icon centred, no title in the tile; the title is the tooltip (Chromium's tab tooltip, unchanged).
- Inactive tiles get a background so the grid is visible: the sidebar's hover fill (the colour Chromium uses for a hovered inactive vertical tab), same corner radius as tabs. The active tile keeps Chromium's active-tab background (highlight).
- A pinned tab keeps its last page; no change to pin/unpin behaviour, per-Space ownership, storage, sleeping or session restore.
- Space name: above the pinned tiles, below the top separator, left-aligned with the tiles, the sidebar's title text style, one line, elided at the end. Hidden when the sidebar is collapsed and in windows that show no Spaces (same rule as the Space switcher, patch 0013). Accessible as a heading with the Space's name.
- No new strings needed for the name itself; any new string goes in `chrome/app/lt_strings.grdp` with a Dutch translation in `generated_resources_nl.xtb` (ids via grit `tclib.GenerateMessageId`).
- Builds: only `JOBS=12 scripts/build-macos.sh` in the background, run by the controller between tasks; never ninja, autoninja or gn directly; tell the owner before a build (it replaces `build/LT Browser.app` and `-test.app` when the owner's app is not running).
- Tests headless (`tests/lt_test_env.py`), temporary `--user-data-dir` with `--use-mock-keychain --no-first-run`, stop only with `pkill -f "user-data-dir=<temp>"`, against `build/LT Browser-test.app`. No screenshots or screen capture of any kind, no osascript. Never touch the owner's apps or `~/Library/Application Support/BrowserLT`.
- Commit only when the owner asks.

## Review Focus

1. **Pinning through the tab's right-click menu** (the owner's path; tests so far pinned through the debug page). Expected: the tab becomes a tile. Test: Task 1 pins through Chromium's context-menu command.
2. **Many pinned tabs (10+).** Expected: more rows, the list below moves down, nothing overlaps. Test: Task 2 pins 10 and checks rows and the first normal tab's top.
3. **Dragging a tile** to reorder or out of the grid to unpin. Expected: still works with the new layout. A real mouse drag cannot be run headless: Task 2 adjusts the vertical drop-index code if it assumes the old column count, and the owner checks dragging by hand on the built app.
4. **Collapsed and hover-expanded sidebar.** Expected: one column when collapsed; three when expanded on hover. Test: Task 2 collapses via the debug page's collapse command.
5. **Switching Space and restarting.** Expected: each Space shows its own tiles and name. Test: Task 3.

---

### Task 1: Find out why pinning shows no change

**Files:**
- Create: `tests/spaces/pinned_tiles_macos.py`
- Modify (only if needed for the test): the debug page in `patches/browserlt/0010-spaces.patch` (its `window.ui` output) to report each pinned tab's bounds in the sidebar and whether it is pinned.

**Interfaces:**
- Produces: `pinned_tiles_macos.py <app> <chromedriver>`, last line `PASS`; a helper `pinned_tiles(state) -> list[dict(x, y, w, h, active, title)]` read from the debug page, used by Tasks 2 and 3.

- [ ] **Step 1:** Write the test's first check: fresh profile, open three pages (local `http.server`), pin the second through Chromium's tab context-menu command (`TabStripModel::CommandTogglePinned` via whatever the debug page or a `chrome.tabs`-free route offers; if neither offers it, add `?tabmenu=<index>:<command>` to the debug page running `TabStripModel::ExecuteContextMenuCommand`). Assert: the tab model says pinned; the sidebar's pinned area contains it with nonzero bounds above the first normal tab.
- [ ] **Step 2:** Run it on the current `build/LT Browser-test.app`. Record what happens. If pinning fails or the tile is not drawn: root cause with superpowers:systematic-debugging, fix it in the patch that owns the code, and stop the plan there with a report (the controller asks the owner whether Tasks 2-3 still apply). If it works: the cause is that 32 px squares are not noticed as "pinned"; continue.
- [ ] **Step 3:** Report: what the owner's "pins don't work" most likely was, with the evidence.

### Task 2: Three columns of 40 px tiles with a background

**Files:**
- Modify: `chrome/browser/ui/views/tabs/common/pinned_tab_container_view.cc` (`CalculateVerticalLayout`; `GetLinkDropIndex` vertical part if it assumes the old column count)
- Modify: `chrome/browser/ui/layout_constants.cc` (`kVerticalTabPinnedHeight` 32 → 40)
- Modify: the vertical tab background paint for pinned inactive tabs (find where Chromium paints a vertical tab's hover/active fill; add the inactive-pinned fill there)
- Create: `patches/browserlt/0022-pinned-tiles.patch` (built as `diff -u` from pristine copies, header in the style of 0013), line in `patches/series`
- Test: `tests/spaces/pinned_tiles_macos.py`

- [ ] **Step 1:** Add checks to the test: with 1, 3, 4 and 10 pinned tabs in the expanded sidebar, every tile is 40 px high, tiles per row = 3 (last row may hold fewer), all tiles in a row have equal width = (pinned area width − 8) / 3 ± 1, rows 4 px apart, the first normal tab starts below the last row; the active tile is reported active. Collapsed (debug page collapse command): one per row. Run: FAIL on the current app (32 px, more than 3 per row).
- [ ] **Step 2:** Implement in the source tree, make the patch, hand back to the controller for a build.
- [ ] **Step 3:** After the build, run the test: PASS. Run `tests/spaces/spaces_macos.py`: PASS.

### Task 3: The Space's name above the tiles

**Files:**
- Create: `chrome/browser/browserlt/sidebar/space_title_view.{h,cc}` (`browserlt::SpaceTitleView`, in the same target as `SpaceSwitcherView`; listens to the Spaces service as the switcher does, updates a turn of the message loop later)
- Modify: `vertical_tab_strip_region_view.cc` hook adding it to the content area right after `top_button_separator_` (into patch 0009 if it touches lines 0009 added, else 0022); hide it when collapsed
- Modify: the debug page (patch 0010) to report the title's text, bounds and visibility under `window.ui`
- Test: `tests/spaces/pinned_tiles_macos.py`

- [ ] **Step 1:** Add checks: the title shows the shown Space's name, sits above the first tile and below the separator, is left-aligned with the tiles; renaming the Space updates it; switching to a second Space with its own pinned tabs shows that name and only that Space's tiles; after a restart both Spaces keep their tiles and the title follows the shown Space; collapsed: hidden; accessible role heading with the name. Run English and Dutch (`-AppleLanguages "(nl)"` per process). Run: FAIL.
- [ ] **Step 2:** Implement, extend patch 0022 (and 0009 only for hooks on its lines), hand back for a build.
- [ ] **Step 3:** After the build: the test PASS; `tests/spaces/spaces_macos.py`, `tests/spaces/storage_macos.py`, `tests/settings/lt_section_macos.py` PASS.
- [ ] **Step 4:** Tell the controller what the owner should look at on the real app (tile look, drag to reorder and to unpin), since nothing here can see the screen.
