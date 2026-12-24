# Drag to Pin Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** In the vertical sidebar, dragging a tab over the tiles pins it live, and dragging a tile over the tab list unpins it live, like Arc.

**Architecture:** One LT helper pins or unpins the selected tabs. Chromium's drag handler calls it when a drag enters a container of the other kind. The vertical region view picks the drag target by pointer position instead of by pinned state. The drag controller keeps each tab's pinned state at drag start so Esc can restore it.

**Tech Stack:** Chromium 157 C++ (views, TabStripModel) as patches; Python + chromedriver tests against `build/LT Browser-test.app`.

**Spec:** `docs/superpowers/specs/2026-12-07-drag-to-pin-design.md`

## Global Constraints

- Source tree: `third_party/ungoogled-chromium-macos/build/src` (patches already applied). Every change ends up as a `diff -u` patch under `patches/browserlt/`. New patch: `0023-drag-to-pin.patch`, appended to `patches/series`.
- `build-macos.sh` reverse-checks each patch alone (`patch -p1 -F0 -R`). A hunk whose context lines an earlier patch added belongs in that earlier patch (the debug page `spaces_internals_source.cc` lives in 0010; the vertical region view is touched by 0009/0013/0022 — check context lines).
- Builds: only the controller runs `JOBS=12 scripts/build-macos.sh`. Implementers never run ninja, autoninja, gn or the build script, and never commit.
- Tests: temp `--user-data-dir`, `--use-mock-keychain --no-first-run`, headless by default (`tests/lt_test_env.py`), `python3 -u`, stop browsers only with `pkill -f "user-data-dir=<temp>"`. No screenshots, no osascript, no `defaults write`. Run in English and Dutch (`-AppleLanguages "(nl)"`).
- Never touch `~/Library/Application Support/BrowserLT` or Dia's data; never close the owner's apps.
- Horizontal tab strip behaviour must not change. Group-header and split drags keep Chromium's current rule.

## Review Focus

1. Pinning a Space's only tab mid-drag: LT's Space service inserts a new tab page while the drag is live (`KeepFocusFromPinnedTab`). The drag must survive a tab being added.
2. Esc after crossing: the tab must return to its start position *and* pinned state, and back into its Space group.
3. Pointer hovering on the border between tiles and list: no crash; flicker acceptable, ping-pong pin/unpin each frame is a defect to note.
4. Multi-selection drags (several tabs): all cross together or none do.
5. Dragging to another window after crossing: the new window gets the tab's current pinned state.

---

### Task 1: Pin/unpin helper, debug action, test

**Files:**
- Create: `chrome/browser/browserlt/sidebar/drag_pin.{h,cc}` (in `0023-drag-to-pin.patch`; BUILD.gn entry next to `space_title_view` — follow where 0022 put it)
- Modify: `chrome/browser/browserlt/spaces/spaces_internals_source.cc` (in 0010, next to `?tabmenu`; document in 0010 header)
- Test: `tests/spaces/drag_pin_macos.py`

**Interfaces:**
- Produces: `namespace browserlt { bool SetSelectedTabsPinned(TabStripModel& model, bool pinned); }` — pins or unpins every selected tab whose state differs, keeps the same tabs selected and the source tab active, returns true if any tab changed. Unpinned tabs are not added to a group here (the drag's container move does that).
- Produces debug action `?droppin=<n>:<0|1>:<target>`: select only tab `n`, call `SetSelectedTabsPinned(model, flag)`, then `MoveSelectedTabsTo(target, group)` where `group` is the active Space's group when unpinning in a Spaces window, else none — the same two steps the drag performs. Report JSON `{changed, pinned_after, index_after, group_after_is_space}`.

- [ ] **Step 1: Write the failing test** `tests/spaces/drag_pin_macos.py`, same harness and helpers style as `tests/spaces/pinned_tiles_macos.py` (exit 0 PASS, 1 FAIL, 2 build too old). Checks:
  - Space "Work" with 3 tabs and 2 pins: `?droppin=<third list tab>:1:0` → that tab is pinned, at index 0, tiles = 3, Work still has 2 list tabs.
  - Pin Work's only list tab via `?droppin` → pinned, Work keeps a new tab page, no dialog (`groups_destroyed` path like run 4 of pinned_tiles).
  - `?droppin=<tile>:0:<index of Work's 2nd tab>` → unpinned, in Work's group, at that index; tiles shrink by one.
  - `changed` is false when the state already matches.
  - Restart: pins and positions survive.
- [ ] **Step 2: Run it; expect exit 2 (unknown `droppin`) on the current build.**
- [ ] **Step 3: Implement `SetSelectedTabsPinned`** and the debug action. Iterate selected tabs in an order that survives index shifts from `SetTabPinned` (pinning moves a tab to the end of the pinned range); restore the selection by WebContents afterwards.
- [ ] **Step 4: Regenerate patches** (0010 hunk, new 0023 with the new files and BUILD.gn) with `diff -u` from pristine copies; add `0023-drag-to-pin.patch` to `patches/series`.
- [ ] **Step 5: Report** — controller builds, then runs the test (expect PASS en+nl) plus `pinned_tiles_macos.py` and `spaces_macos.py`.

### Task 2: Live cross-container drag

**Files (all in `0023-drag-to-pin.patch` unless their context lines belong to an earlier patch):**
- Modify: `chrome/browser/ui/views/tabs/common/tab_drag_handler.cc` — `HandleDraggedTabsIntoNode`
- Modify: `chrome/browser/ui/views/frame/base_tab_strip_region_view.cc` — `GetTabDragTarget` (or a vertical-only override in `vertical_tab_strip_region_view.cc`)
- Modify: `chrome/browser/ui/views/tabs/dragging/drag_session_data.{h,cc}`, `tab_drag_controller.{h,cc}` — pinned-at-start + revert

**Interfaces:**
- Consumes: `browserlt::SetSelectedTabsPinned` (Task 1).
- Produces: `TabDragController::SetDraggedTabsPinned(bool pinned)` updating `TabDragData::pinned` for every dragged tab; new `TabDragData::pinned_at_start` set where `pinned` is set today (`drag_session_data.cc:35`).

- [ ] **Step 1: Routing.** For the vertical strip only, when the drag is not a group-header or split drag: return the pinned container's target if the pointer is inside the pinned tabs scroll view's screen bounds, else the unpinned container's target (which already routes to the focused Space group view). Otherwise keep `IsDraggingPinnedTabs()` routing.
- [ ] **Step 2: Cross on enter.** At the top of `TabDragHandlerImpl::HandleDraggedTabsIntoNode`: wanted = (`node.type() == PINNED`). If any dragged tab's pinned state differs, call `browserlt::SetSelectedTabsPinned(*tab_strip_model_, wanted)` then `drag_controller_->SetDraggedTabsPinned(wanted)`, then let the existing move code run. Skip for group-header and split drags.
- [ ] **Step 3: Revert.** In `RevertTabAt`, same-context branch: if the tab's current pinned state differs from `pinned_at_start`, `SetTabPinned(from_index, pinned_at_start)` first and recompute `from_index`; the existing move + group restore then runs. Cross-context branch: use `pinned_at_start` for `ADD_PINNED`.
- [ ] **Step 4: Regenerate 0023** (and earlier patches only where context requires).
- [ ] **Step 5: Report** — controller builds; regression run of `drag_pin_macos.py`, `pinned_tiles_macos.py`, `spaces_macos.py`. The drag itself is checked by the owner by hand (both directions, collapsed and expanded, Esc, multi-select, another window, restart).
