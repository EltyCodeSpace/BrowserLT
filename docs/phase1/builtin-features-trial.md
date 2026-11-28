<!-- This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/. -->

# Phase 1b: trial of the two built-in features

Date: 2026-11-28. Plan: `docs/superpowers/plans/2026-11-28-phase-1b-sidebar-and-spaces.md`, Task 1.
Source: the patched tree at `third_party/ungoogled-chromium-macos/build/src` (Chromium 157.0.8103.78 plus ungoogled-chromium and `patches/series` up to 0008). All paths below are relative to that `src` directory. Line numbers are from this tree and will drift in later versions.

## 1. What the owner saw

The owner ran `build/LT Browser.app` on macOS 27.2 with

```bash
open "build/LT Browser.app" --args --enable-features=GlassFrame,TabGroupsFocusing
```

and reported: **"Both work."**

| Question (plan, Task 1 Step 2) | Answer |
|---|---|
| Does the sidebar look translucent? | Yes. |
| Does focusing a tab group hide the other tabs? | Yes. |
| What looks broken? | Nothing was reported broken. |
| Is there a focus entry when right-clicking a group? | Not reported separately. The owner did focus a group, so some entry point worked; which one is not known. |
| Does a two-finger swipe on the sidebar switch groups? | Not reported. |

The owner gave no further detail. Everything in section 2 and 3 is from reading the code, not from the trial.

## 2. `kGlassFrame` (glass window style)

Defined in `ui/base/ui_base_features.cc:521-523`, off by default:

- `kGlassFrame`: the feature itself (`FEATURE_DISABLED_BY_DEFAULT`).
- Param `GlassExpandOnHoverEnabled` (bool, default true): the sidebar that slides out on hover is drawn at 95% opacity over a blur backdrop instead of fully opaque.
- Param `GlassFrameEnabledByDefault` (bool, default true): the default of the local-state pref `glass_frame.enabled`.

`features::IsGlassFrameEnabled()` (`ui/base/ui_base_features.cc:547-554`) is true only on macOS 26 or later with the feature on; false on every other platform.

The feature only makes a window *eligible*. Whether a given window is actually drawn in glass is decided by `GlassFrameService` (`chrome/browser/ui/views/frame/glass_frame_service.cc`): glass is allowed at all only while the local-state pref `glass_frame.enabled` is true (registered at `:101-108`, default false on Intel Macs, otherwise the param above, `:119-125`), battery saver is off and no window is being captured (`IsGlassFrameAllowed()`, `:198-201`). A window is then eligible only when it is a tracked normal window, not in fullscreen and its profile has no extension theme (`IsBrowserEligibleForGlass()`, `:271-294`), and **at most one window is in glass at a time** (`kMaxGlassWindows = 1`, `glass_frame_service.h:55`; the code at `:296-316` goes through windows in activation order). The layout code reads the result as `in_glass_mode()` (`chrome/browser/ui/views/frame/layout/browser_view_layout_impl.h:176`).

Call sites of `IsGlassFrameEnabled()` outside tests:

| File:line | What it does |
|---|---|
| `chrome/browser/global_features.cc:290` | Creates the process-wide `GlassFrameService`. |
| `chrome/browser/ui/webui/settings/settings_localized_strings_provider.cc:685` | Sets `showGlassEffectEnabled`, which shows the glass on/off switch in Settings. |
| `chrome/browser/ui/views/frame/browser_native_widget_mac.mm:230` | The native window starts listening for sidebar mode, collapse and resize changes. |
| `chrome/browser/ui/views/frame/browser_view.cc:996` | Adds the blur backdrop view behind the sidebar. |
| `chrome/browser/ui/views/frame/layout/browser_view_tabbed_layout_impl.cc:1741` | Cuts the sidebar and its corners out of the surrounding backgrounds and switches the blur backdrop on or off. |
| `chrome/browser/ui/views/frame/layout/browser_view_tabbed_layout_impl.cc:1775` | Organizer tray: slightly transparent (95%) background when it flies out. |
| `chrome/browser/ui/views/frame/layout/browser_view_tabbed_layout_impl.cc:1874` | Cuts the sidebar and the toolbar corners out of the top container. |
| `chrome/browser/ui/views/frame/layout/browser_view_tabbed_layout_impl.cc:1959` | Cuts the sidebar out of the main background and sets its corner colour. |

Where the sidebar becomes see-through: `browser_view_tabbed_layout_impl.cc:1626-1642`. In glass mode and outside fullscreen, the sidebar background (frame colour) gets opacity 0, so the system's glass shows through.

Other uses of the feature and its params outside tests:

| File:line | What it does |
|---|---|
| `chrome/browser/about_flags.cc:9924-9926` | `chrome://flags/#glass-frame` (macOS only). |
| `chrome/browser/ui/views/frame/layout/browser_view_tabbed_layout_impl.cc:987` | `GlassExpandOnHoverEnabled`: shows the blur backdrop while the sidebar is expanded on hover. |
| `chrome/browser/ui/views/frame/layout/browser_view_tabbed_layout_impl.cc:1606` | `GlassExpandOnHoverEnabled`: 95% instead of 100% opacity for fly-out panels. |
| `chrome/browser/ui/views/frame/glass_frame_service.cc:123` | `GlassFrameEnabledByDefault`: default of `glass_frame.enabled`. |
| `chrome/browser/extensions/api/settings_private/prefs_util.cc:349` | Lets the Settings page read and write `glass_frame.enabled`. |

In tests (each either enables the feature or skips when `IsGlassFrameEnabled()` is false):
`chrome/browser/ui/views/toolbar/webui_toolbar_interactive_uitest.cc:1240,1244`;
`chrome/browser/ui/views/frame/browser_native_widget_mac_interactive_uitest.mm:203,211,283,370,402,429,460,510,581,598,635,684`;
`chrome/browser/ui/views/frame/glass_frame_service_interactive_uitest.cc:88,91,142,153,196,227,281,345,372,401,441,487,533,559,602,651,729-730,739,765`;
`chrome/browser/ui/views/frame/vertical_tab_strip_region_view_browsertest.cc:183`.

## 3. `kTabGroupsFocusing` (tab group focus mode)

Defined in `chrome/browser/ui/ui_features.cc:550-566`, off by default:

- `kTabGroupsFocusing` (`:550`): the feature itself.
- Param `TabGroupsFocusFreezing` (bool, default true, `:552`), read through `IsTabGroupsFocusFreezingEnabled()` (`:554-557`): tabs outside the focused group get a "may be frozen" vote.
- `kTabGroupRibbon` (`:559`, a separate feature, off by default), read through `IsTabGroupRibbonEnabled()` (`:561-564`), which also needs `kTabGroupsFocusing`. `IsTabGroupRibbonEnabled()` has no caller in `chrome/` in this tree.
- `kNonGroupFocus` (`:566`, a separate feature, off by default): also allows focusing a selection of tabs that are not in a group.

The model API is in `chrome/browser/ui/tabs/tab_strip_model.h:727-744` (`EnterFocusMode`, `ExitFocusMode`, `RotateFocusedGroup`, `GetFocusedGroup`).

Call sites of `kTabGroupsFocusing` outside tests:

| File:line | What it does |
|---|---|
| `chrome/browser/ui/tabs/tab_strip_model.cc:2214` | `GetFocusedGroup()` returns nothing when the feature is off. |
| `chrome/browser/ui/tabs/tab_strip_model.cc:2221` | `EnterFocusMode()` crashes on purpose (CHECK) when the feature is off. |
| `chrome/browser/ui/tabs/tab_strip_model.cc:2313` | `RotateFocusedGroup()` crashes on purpose (CHECK) when the feature is off. |
| `chrome/browser/ui/tabs/tab_strip_model.cc:2746` | The "focus" context-menu command is disabled when the feature is off. |
| `chrome/browser/ui/tabs/tab_menu_model.cc:410` | Adds the focus/unfocus entry to the tab right-click menu (`IDS_TAB_CXMENU_FOCUS_TAB_GROUP` and friends; not for pinned tabs). |
| `chrome/browser/ui/browser_commands.cc:1984` | `chrome::ExitFocusMode()` does nothing when the feature is off. |
| `chrome/browser/ui/browser_actions.cc:2358` | Registers the "unfocus tab group" action (the back button in the tab strip). |
| `chrome/browser/ui/browser_command_controller.cc:2886` | Resets that button to hidden and the collapse button to shown. |
| `chrome/browser/ui/browser.cc:634` | When the focused group changes, stores it in the session data of the window. |
| `chrome/browser/ui/browser_live_tab_context.cc:220` | Saves the focused group with a closed window (for "reopen closed window"). |
| `chrome/browser/ui/browser_live_tab_context.cc:313` | Reads the focused group a restored window should start with. |
| `chrome/browser/ui/browser_live_tab_context.cc:324` | Enters focus mode on a restored window. |
| `chrome/browser/ui/browser_live_tab_context.cc:552` | Reads the focused group back when a closed window is reopened. |
| `chrome/browser/sessions/session_service_base.cc:766` | Writes the focused group when the session file is rebuilt. |
| `chrome/browser/sessions/session_restore.cc:1243` | Session restore: enters focus mode for the saved group. |
| `chrome/browser/sessions/session_restore.cc:1380` | Session restore: reads the saved focused group of a window. |
| `chrome/browser/ui/tabs/saved_tab_groups/tab_group_sync_delegate_desktop.cc:182` | Opening a saved group leaves focus mode first (only one group can be focused). |
| `chrome/browser/ui/views/tabs/browser_tab_strip_controller.cc:197` | Updates the freezing votes of all tabs at start. |
| `chrome/browser/ui/views/tabs/groups/tab_group_editor_bubble_view.cc:652` | Group bubble (the menu on a group header), first of two code paths: focus/unfocus button. |
| `chrome/browser/ui/views/tabs/groups/tab_group_editor_bubble_view.cc:674` | Same, second code path of the bubble. |
| `chrome/browser/ui/views/tabs/vertical/vertical_tab_strip_top_container.cc:59` | Sidebar: adds the (hidden until focused) unfocus button at the top. |
| `chrome/browser/ui/views/tabs/vertical/vertical_tab_strip_focus_swipe_controller.cc:30` | Windows/Linux/ChromeOS: mouse-wheel swipe on the sidebar. Not compiled on macOS. |
| `chrome/browser/ui/views/tabs/vertical/vertical_tab_strip_focus_swipe_controller.cc:43` | macOS: two-finger scroll on the sidebar switches the focused group. |
| `chrome/browser/ui/views/frame/vertical_tab_strip_region_view.cc:227` | Sidebar: creates that swipe controller. |
| `chrome/browser/ui/views/frame/horizontal_tab_strip_region_view.cc:186` | Horizontal tab strip: adds the unfocus (back) button. |
| `chrome/browser/ui/views/app_menu/tab_group_dynamic_menu.cc:217` | App menu, tab groups submenu: focus/unfocus entry. |
| `chrome/browser/ui/views/bookmarks/saved_tab_groups/saved_tab_group_tabs_menu_model.cc:106` | Saved tab group menu: focus/unfocus entry. |
| `chrome/browser/about_flags.cc:7247-7249` | `chrome://flags/#tab-groups-focusing`. |

Through `IsTabGroupsFocusFreezingEnabled()`:

| File:line | What it does |
|---|---|
| `chrome/browser/ui/views/tabs/browser_tab_strip_controller.cc:841` | Sets or releases the freezing vote of one tab (horizontal strip). |
| `chrome/browser/ui/views/tabs/browser_tab_strip_controller.cc:860` | Same for all tabs. |
| `chrome/browser/ui/views/tabs/common/tab_strip_collection_controller.cc:588` | Same for all tabs (sidebar). |
| `chrome/browser/ui/views/tabs/common/tab_view.cc:471` | Same for one tab (sidebar). |

`kNonGroupFocus` outside tests: `chrome/browser/ui/tabs/tab_menu_model.cc:430` (adds "Focus tabs" for ungrouped tabs), `chrome/browser/ui/tabs/tab_strip_model.cc:2765` (enables the command for them), `chrome/browser/about_flags.cc:7257` (its flag).

In tests (each enables the feature for the test, or reads it):
`chrome/browser/metrics/tab_stats/tab_stats_tracker_unittest.cc:1052`;
`chrome/browser/ui/browser_commands_browsertest.cc:953`;
`chrome/browser/ui/tabs/tab_strip_model_context_menu_unittest.cc:213,234,311,358,410,453`;
`chrome/browser/ui/tabs/tab_strip_model_unittest.cc:525,2759,2777,2795,3129,3149,3177,3197,3219,3249,3315,3340`;
`chrome/browser/ui/tabs/tab_menu_model_unittest.cc:300`;
`chrome/browser/ui/tabs/saved_tab_groups/tab_group_sync_delegate_browsertest.cc:1168`;
`chrome/browser/ui/views/tabs/tab_container_unittest.cc:604,652,681`;
`chrome/browser/ui/views/tabs/browser_tab_strip_controller_browsertest.cc:271,408`;
`chrome/browser/ui/views/tabs/tab_strip_layout_unittest.cc:401,420,439,457`;
`chrome/browser/ui/views/tabs/dragging/tab_drag_controller_interactive_uitest.cc:5694`;
`chrome/browser/ui/views/tabs/groups/tab_group_editor_bubble_view_browsertest.cc:542`;
`chrome/browser/ui/views/tabs/common/tab_group_view_browsertest.cc:55`;
`chrome/browser/ui/views/tabs/common/tab_strip_collection_controller_interactive_uitest.cc:506`;
`chrome/browser/ui/views/tabs/common/tab_strip_collection_controller_browsertest.cc:579,699`;
`chrome/browser/ui/views/tabs/common/tab_drag_interactive_uitest.cc:975`;
`chrome/browser/ui/views/frame/vertical_tab_strip_region_view_browsertest.cc:1618,1672,1862`;
`chrome/browser/ui/views/bookmarks/saved_tab_groups/saved_tab_group_bar_browsertest.cc:57,61`;
`chrome/browser/ui/views/bookmarks/saved_tab_groups/saved_tab_group_tabs_menu_model_browsertest.cc:146`;
`chrome/browser/ui/views/bookmarks/saved_tab_groups/saved_tab_group_interactive_uitest.cc:439`;
`chrome/browser/sessions/tab_restore_browsertest.cc:3981`;
`chrome/browser/sessions/session_restore_browsertest.cc:5688`;
`chrome/browser/themes/theme_service_browsertest.cc:244`.

## 4. Decision

| Feature | Decision | Why |
|---|---|---|
| `kGlassFrame` | **Build on it.** Task 2 switches it on by default and tints the sidebar. | The owner saw a translucent sidebar and nothing broken. |
| `kTabGroupsFocusing` | **Build on it.** Tasks 3 to 5 stay as planned: a Space is a saved tab group, switching Spaces is entering focus mode. | The owner saw the other tabs hidden when a group is focused and nothing broken. The focused group is already written to the session (`browser.cc:634`, `session_restore.cc:1243`). |

Things the code shows that the later tasks must deal with:

- `EnterFocusMode()` and `RotateFocusedGroup()` crash when the feature is off (`tab_strip_model.cc:2221,2313`). Our code must never call them with the feature switched off (for example by a command-line flag).
- Opening a saved tab group leaves focus mode (`tab_group_sync_delegate_desktop.cc:182`). Task 3 must check that switching Spaces does not go through that path, or handles it.
- Glass needs macOS 26 or later, is off by default on Intel Macs, is switched off by battery saver, window capture, fullscreen, an extension theme and the user's own setting, and only one window has it at a time. The sidebar needs an opaque look for all of those (Task 2). The trial did not show which of two open windows is in glass.
- The trial did not cover the two-finger swipe, the right-click entry, restart, or dark mode.

## Owner check of the glass sidebar (patch 0009), 2026-11-28

The owner opened the build with patch 0009, opened Settings, and reported
"looks ok". They did not say separately whether they tried dark mode or the
glass switch in Settings, so those two are recorded as not confirmed.
