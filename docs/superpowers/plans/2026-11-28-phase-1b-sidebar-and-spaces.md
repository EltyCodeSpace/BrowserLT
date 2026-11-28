# Phase 1b: Glass Sidebar and Spaces Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the sidebar look like the approved mockups (glass, favourites, pinned tabs, today's tabs) and add Spaces that can be switched inside one window.

**Architecture:** Build on two things Chromium 157 already contains but ships switched off: the glass window style (`kGlassFrame`, `ui/base/ui_base_features.cc:521`) and tab group focus mode (`kTabGroupsFocusing`, `chrome/browser/ui/ui_features.cc:550`; `TabStripModel::EnterFocusMode`, `ExitFocusMode`, `RotateFocusedGroup`, `tab_strip_model.h:727-744`). A Space is a saved tab group with a name and colour; switching Spaces is entering focus mode for that group. Our own code lives in `chrome/browser/browserlt/`; Chromium files only get hooks. Spaces share cookies (option 2 in `docs/phase0/spaces-cookies.md`); a profile-bound Space is a later task, not in this plan.

**Tech Stack:** C++ (Chromium views), Chromium 157.0.8103.78 via ungoogled-chromium-macos, Python and bash for tests.

**Spec:** `docs/superpowers/specs/2026-11-27-browserlt-design.md` section 4 (Sidebar, Spaces) and the mockups (design artifact, 10 screens). Phase 0 results: `docs/phase0/findings.md`.

## Global Constraints

- "Keep patches shallow: new behaviour goes in our own files and directories; patches to Chromium files only add a hook that calls into them." (spec 5)
- "No extra UI processes" (spec 5, memory work): the sidebar stays native views, no WebUI sidebar.
- "All state is stored locally." (spec 4)
- Sidebar: "Vertical list: favourites, pinned tabs, today's tabs. Collapsible." Spaces: "own pinned tabs, today tabs and colour, switchable inside one window." (spec 4)
- The project owner declined screen access: nobody but the owner can see the window. **Every task that changes what the window looks like ends with an owner check**: the build is put at `build/LT Browser.app`, the owner looks, and the task is not done until they say so. Everything else is verified through prefs, the tab model (chromedriver) and unit tests.
- Compile only through `scripts/build-macos.sh` with `JOBS` 16 or lower. Tests run against `build/LT Browser-test.app`, never the owner's copy.
- Product name "LT" in interface text, "LT Browser" for the app. MPL-2.0 header on every new file.
- Both phone-home runs (`tests/phone_home/run-macos.sh <app> 600` and with `--settings`) pass on the final build.

## Review Focus

1. A Space's tabs are lost on restart or crash (focus mode backed by a group that is not saved) — Task 4 restarts the browser and compares tabs per Space.
2. A link opened from another app, or Cmd+T, lands in the wrong Space or exits the Space — Task 3 tests both.
3. Closing the last tab of a Space deletes the Space (Chromium deletes empty groups) — Task 4 tests it; the Space must stay.
4. Sleeping tabs: tabs of a Space that is not shown must still sleep after 15 minutes and pinned ones must not — Task 3 re-runs the memory check with two Spaces.
5. On macOS before 26 the glass style is unavailable (`IsGlassFrameEnabled`, `ui_base_features.cc:547-550`) — Task 2 defines the fallback (opaque sidebar in the same colours) and unit-tests the switch.

---

### Task 1: Try the two built-in features with the owner (no code)

**Files:**
- Create: `docs/phase1/builtin-features-trial.md`

- [ ] **Step 1: Owner runs LT Browser with both features on** (quit it first):

```bash
open "build/LT Browser.app" --args --enable-features=GlassFrame,TabGroupsFocusing
```

- [ ] **Step 2: Owner reports** (words or their own screenshot): does the sidebar look translucent; create two tab groups, right-click a group: is there a focus entry; does focusing a group hide the other tabs; does a two-finger swipe on the sidebar switch groups (`vertical_tab_strip_focus_swipe_controller.cc`); what looks broken.

- [ ] **Step 3: Record the answers** in `docs/phase1/builtin-features-trial.md` next to what the code says each feature does (read `kGlassFrame` params at `ui_base_features.cc:521-523`, `kTabGroupsFocusing` params at `ui_features.cc:550-566`, and every `IsGlassFrameEnabled()` / `kTabGroupsFocusing` call site; list them with file:line).

- [ ] **Step 4: Decide per feature: build on it, or not.** If focus mode is unusable, stop and replan Tasks 3-5 (a Space then becomes our own filter over the tab strip, a larger patch). Commit the note.

---

### Task 2: Glass sidebar on by default, in the mockup's look

**Files:**
- Create: `patches/browserlt/0009-glass-sidebar.patch` (new files `chrome/browser/browserlt/sidebar_style.{h,cc}`; hooks in `ui/base/ui_base_features.cc` and the vertical tab strip background code found in Task 1)
- Create: `chrome/browser/browserlt/sidebar_style_unittest.cc` (inside the patch)
- Modify: `patches/series`

**Interfaces:**
- Produces: `namespace browserlt { struct SidebarStyle { bool translucent; SkColor tint; float tint_alpha; int corner_radius; int tab_height; int tab_corner_radius; }; SidebarStyle GetSidebarStyle(bool glass_available, bool dark_mode, SkColor space_color); }`. Values from the mockup: tint is the Space colour at alpha 0.10 (light) / 0.16 (dark) over the blur; opaque fallback is the same tint over the window colour; corner radius 12; tab height 34; tab corner radius 8.
- Task 4 passes the active Space's colour as `space_color`; until then the default accent `#2A6FDB`.

- [ ] **Step 1: Write the failing unit tests**: `GlassAvailableIsTranslucent`, `NoGlassFallsBackToOpaqueSameTint`, `DarkModeUsesStrongerTint` (alpha 0.16), `SpaceColourBecomesTint`.
- [ ] **Step 2: Build the test target and see them fail** (`ninja -j 16 -C out/Default unit_tests` is too large: add the test to the smallest existing test target that can host it and record which one in the patch header).
- [ ] **Step 3: Implement `sidebar_style.{h,cc}`**, switch `kGlassFrame` on by default, and hook the sidebar background and tab shape to `GetSidebarStyle`.
- [ ] **Step 4: Tests pass; rebuild with `scripts/build-macos.sh`.**
- [ ] **Step 5: Owner check**: sidebar is translucent, tinted blue, rounded tabs, text readable in light and dark mode. Adjust the numbers until the owner says it matches the mockup.
- [ ] **Step 6: Phone-home 600 s PASS; commit.**

---

### Task 3: Spaces switch inside one window

**Files:**
- Create: `patches/browserlt/0010-spaces.patch` (new files `chrome/browser/browserlt/spaces/space_service.{h,cc}`, `space_service_factory.{h,cc}`, `space_service_unittest.cc`; hooks where new tabs are created and in `ui_features.cc`)
- Create: `tests/spaces/spaces_macos.py`
- Modify: `patches/series`

**Interfaces:**
- Produces: `class browserlt::SpaceService : public KeyedService` with `std::vector<Space> GetSpaces() const`, `SpaceId CreateSpace(std::u16string name, SkColor colour)`, `void RenameSpace(SpaceId, std::u16string)`, `void DeleteSpace(SpaceId)` (its tabs move to the first Space), `void SwitchTo(BrowserWindowInterface*, SpaceId)`, `SpaceId GetActiveSpace(BrowserWindowInterface*) const`; `struct Space { SpaceId id; std::u16string name; SkColor colour; tab_groups::TabGroupId group; }`. Every profile has at least one Space, named "Personal", created on first use; it cannot be deleted.
- A debug page for tests, `chrome://lt-spaces-internals`, returning the Spaces and each one's tab URLs as JSON; `tests/spaces/spaces_macos.py` reads it through chromedriver. (Task 5 replaces its use by people with real interface; the page stays for tests.)
- Consumes: `TabStripModel::EnterFocusMode`, `ExitFocusMode`, `GetFocusedGroup`.

- [ ] **Step 1: Unit tests first**: `FirstUseCreatesPersonal`, `CreateAndSwitchFocusesGroup`, `NewTabJoinsActiveSpace`, `DeleteMovesTabsToFirstSpace`, `PersonalCannotBeDeleted`, `LastTabClosedKeepsSpace`.
- [ ] **Step 2: Implement `SpaceService`**; switch `kTabGroupsFocusing` on by default; hook tab creation so every new tab (Cmd+T, link from another app, `window.open`) joins the active Space's group.
- [ ] **Step 3: `tests/spaces/spaces_macos.py`**: create Space "Work", open two URLs in it, switch back to "Personal", open one URL; assert each Space lists only its own tabs; start the executable again with a URL (as another app would) and assert it lands in the active Space. Exit 0/1/2 like the other tests.
- [ ] **Step 4: Sleeping tabs**: with tabs in a Space that is not shown, wait 16 minutes, assert through `chrome://discards` data that they were discarded and a pinned one was not.
- [ ] **Step 5: Owner check**: switching Spaces with the keyboard (Ctrl+1..9, from Arc; record the shortcut ids used) hides the other Space's tabs and feels instant.
- [ ] **Step 6: Commit.**

---

### Task 4: Spaces survive restart and carry their colour

**Files:**
- Modify: `patches/browserlt/0010-spaces.patch` (persistence in `space_service.cc`; prefs in `chrome/browser/browserlt/browserlt_prefs.{h,cc}` from patch 0008)
- Modify: `tests/spaces/spaces_macos.py`

**Interfaces:**
- Produces: profile pref `browserlt.spaces` (list of `{id, name, colour, saved_group_guid}`), `browserlt.spaces.active` (per window, restored with the session). Space tabs are stored through Chromium's saved tab groups service (local only; sync is off in this build), so session restore and crash recovery keep them.
- Consumes: `browserlt::GetSidebarStyle(..., space_color)` from Task 2: the sidebar tint follows the active Space.

- [ ] **Step 1: Test first** (in `spaces_macos.py`): two Spaces with tabs, quit, start again with the same profile: same Spaces, same tabs per Space, same active Space. Then kill the browser with SIGKILL and repeat the check.
- [ ] **Step 2: Test**: close the last tab of "Work": the Space still exists and shows an empty state; a new tab opens in it.
- [ ] **Step 3: Implement**, rebuild, tests pass.
- [ ] **Step 4: Owner check**: sidebar tint changes with the Space colour.
- [ ] **Step 5: Commit.**

---

### Task 5: Sidebar sections and the Space switcher

**Files:**
- Create: `patches/browserlt/0011-sidebar-sections.patch` (new files `chrome/browser/browserlt/sidebar/space_switcher_view.{h,cc}`, `sidebar_section_header.{h,cc}`; hooks in `vertical_tab_strip_bottom_container.cc` and the vertical tab list)
- Modify: `scripts/rebrand_strings.py` is not touched; new strings go in a new `chrome/app/lt_strings.grdp` included from `generated_resources.grd` (English only for now; record the untranslated strings in the patch header)

**Interfaces:**
- Consumes: `SpaceService` (Task 3), `SidebarStyle` (Task 2).
- Produces: bottom-of-sidebar Space switcher (one dot per Space in its colour, the active one larger, "+" to create); section headers "Favourites" (a row of icon-only tiles, shared by all Spaces, stored in pref `browserlt.favourites`, max 12), "Pinned" (the Space's pinned tabs) and "Today" (the Space's other tabs) with a "Clear" button on "Today" that closes its unpinned tabs.

- [ ] **Step 1: Unit tests**: `FavouritesSharedAcrossSpaces`, `FavouritesCappedAtTwelve`, `ClearClosesOnlyUnpinnedTabsOfActiveSpace`.
- [ ] **Step 2: Implement the switcher**; owner check (dots, colours, "+", click switches).
- [ ] **Step 3: Implement the sections**; owner check against the mockup's main window screen.
- [ ] **Step 4: Collapsed sidebar** shows favourites and pinned tabs as icons only; owner check.
- [ ] **Step 5: Accessibility**: every new control has a name and is reachable with the keyboard; assert the names through chromedriver's accessibility tree.
- [ ] **Step 6: Both phone-home runs and the memory run; commit.**

## Out of scope for this plan

Command bar (plan 1c). Profile-bound Spaces with their own cookies, folders, link routing, auto-archive (phase 2). Translations of the new strings. Updater and release (plan 1d).
