<!-- This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/. -->

# Phase 0: Spaces with separate cookies (storage partitions)

Date: 2026-11-28. Source: the patched tree at `third_party/ungoogled-chromium-macos/build/src` (Chromium 157.0.8103.78 plus ungoogled-chromium). All paths below are relative to that `src` directory.

**This is a code-reading result. Nothing was built or run. The experiment in this document has not been done yet.** Line numbers are from this tree and will drift in later versions.

## Short answer

- Chromium already has the mechanism we need. A **StoragePartition** is a separate set of cookies, cache, localStorage, IndexedDB, service workers and network state inside one profile. It can be kept on disk or in memory only.
- Content (the engine layer) already supports a **tab-level fixed partition**: `SiteInstance::CreateForFixedStoragePartition()`. Once a tab starts in it, every later navigation in that tab stays in that partition. Desktop Chrome does not use it for normal tabs. The one non-test caller in the directories searched is Android-only.
- The Chrome layer (tabs, session restore, Memory Saver, new-tab logic, settings, extensions APIs) assumes the default partition in many places. Each of those places must be taught about Spaces.
- Verdict: **feasible with a large patch**. A small patch can prove the engine side works. A full feature that survives restart, tab sleeping and "open in new tab" touches roughly 8 to 12 Chromium files.

## 1. What a StoragePartitionConfig is

`content/public/browser/storage_partition_config.h`

- `StoragePartitionConfig` (line 24) is the key that names a partition. It has three parts: `partition_domain`, `partition_name` and `in_memory` (getters at lines 49 to 51).
- `CreateDefault()` (line 32) gives the profile's normal partition. `is_default()` (line 55) is true when the domain is empty.
- `Create(browser_context, partition_domain, partition_name, in_memory)` (line 44) gives a named partition. The header says the domain is "[a-z]*" and must not be empty (lines 35 to 37). In practice this is not enforced strictly: the Android caller uses a mixed-case domain (see section 3).
- **In memory or on disk:** both are supported. `in_memory = true` means nothing is written to disk. For an incognito profile the partition is always in memory, whatever you pass (lines 39 to 43).

`content/public/browser/storage_partition.h`

- The class comment (lines 87 to 92) says a partition "defines the view each child process has of the persistent state", so that one renderer "cannot see the cookies, localStorage, etc." of another.
- Each partition has its own: network context, so its own cookie jar and HTTP cache (`GetNetworkContext`, line 103); DOM storage, localStorage and IndexedDB (lines 149 to 151); service workers (line 153); shared workers (line 155); Cache Storage (line 156); generated code cache (line 157); plus background sync, file system, notifications and zoom contexts (lines 147 to 164).

On disk (`content/browser/storage_partition_impl_map.cc`):

- Non-default partitions live under `<profile>/Storage/ext/<domain>/<hash of name>` (comment at lines 54 to 67, `GetStoragePartitionPath` at line 294). A partition with an empty name uses `.../<domain>/def` (line 314).
- So a Space partition named `work` with domain `browserltspace` would sit in its own folder inside the same profile.

## 2. What decides a tab's partition, and when

### The embedder hook

`content/public/browser/content_browser_client.h:1191` declares `GetStoragePartitionConfigForSite(BrowserContext*, const GURL& site)`. It receives **only the profile and the site URL**. It has no tab, window or frame. So it cannot, on its own, give two tabs on the same site different partitions.

Chrome's implementation is `chrome/browser/chrome_content_browser_client.cc:1831`. It returns the default partition (line 1872) except for:

- `chrome-extension://` sites (line 1849). These go through `extension_util.cc:240`, which returns the default partition unless the extension has isolated storage (line 253);
- Isolated Web App sites (line 1858), which go to the app's partition.

Its own comment says non-default partitions are for apps, extensions and `<webview>`, and "aren't considered part of the user's normal browsing activity".

### Where the hook is called

- `content/browser/site_info.cc:849` `SiteInfo::GetStoragePartitionConfigForUrl()` calls the hook.
- `SiteInfo::Create()` calls it at line 359, but only when the URL info does not already carry a partition (`if (!storage_partition_config.has_value())`).

### When it is fixed

- The partition is part of the **SiteInfo**, which is computed **when a SiteInstance gets its site**, which happens per navigation (at request start and again when the response arrives). A SiteInstance cannot change partition after that: `site_instance_impl.cc:609` does `CHECK_EQ(old_partition_config, new_partition_config)`.
- For a normal tab, the partition is **re-evaluated on every navigation**. If the destination needs a different partition, content swaps to a new BrowsingInstance: the helper `DoesNavigationChangeStoragePartition` (`render_frame_host_manager.cc:231`) is called at line 2962, and a true result returns a security swap, with the comment that there can "only have one StoragePartition per BrowsingInstance". So a normal tab can move between partitions as it navigates. The decision is per site, not per tab.
- Subframes always use their parent's partition (`navigation_request.cc`, just after line 4749).
- A renderer process holds exactly one partition. `RenderProcessHostImpl::IsSuitableHost` (`render_process_host_impl.cc:4983`) refuses to reuse a process from another partition (line 5044).

### The fixed-partition exception

A BrowsingInstance has a flag `is_fixed_storage_partition` (`browsing_instance.h:133` and `:338`). The comment at lines 106 to 110 says it means the current partition "will apply to future navigations" and cannot change for the BrowsingInstance's lifetime. When it is set:

- `site_instance_impl.cc:792` keeps the same partition when deriving site info.
- `navigation_request.cc:4749` forces every navigation in that frame to stay in the current partition.
- `render_frame_host_manager.cc:4096` makes sure that even a swap to a new, unrelated BrowsingInstance (for example typing a new URL in the omnibox) keeps the same partition and keeps the flag.

So with a fixed partition, the partition is decided **once, when the tab's first SiteInstance is created** (usually at WebContents creation), and then sticks to the tab.

## 3. Existing in-tree users of non-default partitions

`StoragePartitionConfig::Create(` in `chrome/browser` and `extensions/browser`, (20 hits after the name filter, 11 of them outside test files):

| Caller | What it is | How the partition is chosen | Usable for a normal tab? |
|---|---|---|---|
| `extensions/browser/guest_view/web_view/web_view_guest.cc` (`ParsePartitionParam` line 226, `GetWebViewStoragePartitionConfig` call at 472, `SiteInstance::CreateForGuest` at 502) with `extensions/browser/extensions_browser_client.cc:241` | `<webview partition="persist:name">` | The tag's `partition` attribute. A `persist:` prefix means on disk, no prefix means in memory. Domain = the owner's host. | No. The page is a **guest** inside another page's WebContents. Guests have their own process rules (`IsForGuestsOnly` check in `IsSuitableHost`) and need an owner frame. Not a normal tab. |
| `chrome/browser/web_applications/isolated_web_apps/isolated_web_app_url_info.cc:114` | Isolated Web Apps | Picked by URL scheme (`isolated-app://`) in `GetStoragePartitionConfigForSite`. | No. It works because the scheme identifies the app. Normal `https://` sites carry no Space identity. |
| same file, line 123 `GetStoragePartitionConfigForControlledFrame` | Controlled Frame | A `<webview>`-like guest inside an IWA, named partitions under the app's domain. | No, same reason as `<webview>`. |
| `chrome/browser/android/content/web_contents_factory.cc:48` and `:53` | Android experiment "MayLaunchUrl uses separate storage partition" | Creates an **in-memory** partition and a tab-level `SiteInstance::CreateForFixedStoragePartition`, then `WebContents::Create` with it. | **Yes, this is the pattern.** A real top-level tab WebContents with its own partition. But it is Android-only, in memory, and an experiment, so it proves the API exists, not that desktop Chrome UI copes with it. |
| `chrome/browser/signin/signin_promo.cc:232` | In-memory sign-in partition | Fixed name `chrome-signin`. | Not a tab mechanism. Whether ungoogled builds still use it was not checked. |
| `chrome/browser/glic/host/guest_util.cc:636`, `chrome/browser/contextual_tasks/contextual_tasks_cookie_synchronizer.cc:39` | Google features hosting a `<webview>` in WebUI | Fixed names. The contextual-tasks comment says it must match the WebUI's `partition="persist:contextual-tasks"` attribute. | No. `<webview>` guests. |
| `chrome/browser/glic/experimental_opt_in/glic_experimental_opt_in_page_handler.cc:33`, `chrome/browser/ui/webui/skills/skills_page_handler_v2.cc:86` | Google features | Fixed in-memory names passed to a `GlicCookieSynchronizer`. How the partition is then used was not read. | Not a tab mechanism. |
| `extensions/browser/extension_util.cc:248` | Extensions with isolated storage | Domain = extension ID, only if the extension asks for isolated storage. Otherwise default (line 253). | No. Keyed by scheme. |
| `chrome/browser/ash/login/signin_partition_manager.cc:89` | ChromeOS login | ChromeOS only. | Not relevant to macOS. |

## 4. Is there a tab-level partition key already?

**Yes.** The exact API is:

```cpp
// content/public/browser/site_instance.h:255
static scoped_refptr<SiteInstance> CreateForFixedStoragePartition(
    BrowserContext* browser_context, const GURL& url,
    const StoragePartitionConfig& partition_config);
```

- The header says it creates a SiteInstance "with a custom StoragePartition that is preserved across navigations", and the config must be non-default (lines 252 to 254, quote at 253).
- The implementation (`site_instance_impl.cc`, `CreateForFixedStoragePartition`) creates a non-guest SiteInstance with `is_fixed_storage_partition=true`.
- It is passed to a tab through `WebContents::CreateParams::site_instance` (`content/public/browser/web_contents.h:227`).
- `SiteInstance::CreateForGuest` (`site_instance.h:248`) is the guest-only variant. It is not suitable for normal tabs.

There is no "partition" field on `WebContents::CreateParams` itself and none on Chrome's `NavigateParams`. The partition rides on the SiteInstance.

## 5. What breaks or needs care with ordinary tabs in non-default partitions

Facts first, then open questions.

**New tabs and windows (the opener question)**

- Chrome creates new tabs in `CreateTargetContents` (`chrome/browser/ui/navigator/browser_navigator.cc:507` to `508`). With an opener it reuses the opener's SiteInstance, so a fixed partition carries over. **Without an opener** (Cmd+click, "Open link in new tab", typed URL in a new tab, noopener links) it calls `tab_util::GetSiteInstanceForNewTab` (`chrome/browser/tab_contents/tab_util.cc:22`), which takes only profile and URL. **The Space is lost.** This must be patched.
- Script `window.open` goes through `WebContentsImpl::CreateNewWindow` (`content/browser/web_contents/web_contents_impl.cc:5740`). With an opener the new window shares the SiteInstance, so the partition carries over. **With `noopener`**, non-guest pages get a plain `SiteInstance::Create(...)` (line 5829), which is the default partition. Only guests keep their partition there (line 5827). **The Space is lost** for `noopener` popups and `target=_blank` links (modern browsers treat `_blank` as noopener by default). This is a content-layer patch.
- **Cmd+T new tabs start on the New Tab Page, which is WebUI.** `tab_util.cc:33` to `34` returns early for WebUI URLs with a normal `CreateForURL`, so the tab starts in a non-fixed, default BrowsingInstance. The fixed flag is const for a BrowsingInstance (`browsing_instance.h:338`) and is only copied from the current instance (`render_frame_host_manager.cc:4120`). In the code read, nothing lets such a tab enter a Space later. So either the NTP itself must open inside the Space's fixed partition (unknown whether WebUI works there), or the first real navigation from the NTP must replace the WebContents. This is a design problem, not a one-line fix.
- `WebContentsImpl::Clone()` (tab duplicate) reuses the current SiteInstance (line 4482), so duplicate should keep the partition. Not tested.

**Tab sleeping (Memory Saver, patch 0003)**

- When a tab is discarded, `TabLifecycleUnit::FinishDiscard` (`chrome/browser/resource_coordinator/tab_lifecycle_unit.cc:270`) builds the replacement WebContents with `CreateParams(profile)` and no SiteInstance (line 274). It then copies the navigation history with `CopyStateFrom` (line 308). Navigation entries hold a SiteInstance (`frame_navigation_entry.h:48`), so the reload *might* stay in the fixed partition. That was not traced. **Risk: a sleeping Space tab may wake up in the default partition.** BrowserLT turns Memory Saver on by default, so this must be tested early.

**Session restore**

- Partitions on disk survive restart. Which tab belongs to which partition does **not**: restored tabs are created with `CreateParams(browser->GetProfile())` and no SiteInstance (`chrome/browser/ui/browser_tabrestore.cc:73`).
- The same function already restores per-tab state from a string map, `extra_data` (Glic uses it at line 85). That is the in-tree way to store a Space id per tab and read it back. Writing the value into the session file needs a matching patch on the save side (not located yet).

**Downloads**

- Downloads store their partition in the download record (`download_manager_impl.cc:602` to `606`, `SerializedEmbedderDownloadDataToStoragePartitionConfig`). Downloads look partition-aware. Not tested.

**Settings, clearing data, cookie UI**

- The "all sites / cookies" data model builds from the default partition only (`components/browsing_data/content/browsing_data_model.cc:665`). A non-default variant exists (`BuildFromNonDefaultStoragePartition`) but the settings page would need to call it per Space.
- `BrowsingDataRemoverImpl::GetStoragePartition` falls back to the default partition when no config is given (`content/browser/browsing_data/browsing_data_remover_impl.cc:826` to `828`). So "Clear browsing data" would likely **not** clear Space cookies unless patched. Whether Chrome's delegate loops over all partitions for cookies was not checked.

**Extensions**

- The `chrome.cookies` API reads the default partition only (`extensions/browser/api/cookies/cookies_api.cc:120` and `:264`). Cookie-manager extensions will not see Space cookies.
- Normal extensions use the default partition (`extension_util.cc:253`). Expectation, not tested: extension pages and extension background requests to a site would use the default cookie jar, not the Space's. An extension that calls a site's API "as the logged-in user" would see the default login.
- Content-script injection into a non-default, non-guest frame: not determined (see the list at the end).

**Password manager and autofill**

- Saved passwords and autofill data are per profile, not per partition. The password manager client uses the default partition for its own network calls (`chrome/browser/password_manager/chrome_password_manager_client.cc:1378` and `:1384`). So all Spaces in one profile will likely see the same saved passwords. That is probably acceptable (cookies are what keep you logged in), but it is an expectation, not tested.

**History**

- History is a per-profile service. Nothing found ties it to a partition, so all Spaces would share history. Not tested.

**Service workers and shared workers**

- Each partition has its own service worker context (`storage_partition.h:153`), so a site's service worker in one Space is not visible in another. That is the wanted isolation. Shared workers already respect fixed partitions (`content/browser/worker_host/shared_worker_service_impl.cc:459`).

**DevTools**

- DevTools works on `<webview>` guests, which are non-default partitions, so basic inspection should work. Some DevTools browser-side services use the default partition (`chrome/browser/devtools/devtools_http_service_handler.cc:244`, `:253`). Not tested.

**Sync**

- Removed by ungoogled-chromium. Nothing to do.

**Process sharing and memory**

- A renderer process can hold only one partition (`render_process_host_impl.cc:5044`). The same site open in two Spaces therefore always needs two renderer processes. Each partition also has its own network context, HTTP cache and in-memory caches.
- On desktop with full site isolation, different sites already get different processes, so the extra cost is mainly "same site in two Spaces" plus one network context per Space. **The memory cost cannot be read from code.** For scale only: the Phase 0 baseline (`docs/phase0/memory-baseline.md`) measured about 5.9 GB summed RSS for 20 active tabs in 33 to 34 processes, roughly 170 MB per process on average. That is a reference figure, not a per-partition cost.

**General breadth**

- 193 non-test files under `chrome/browser` call `GetDefaultStoragePartition`. Many are fine (profile-wide services), but it shows how widely Chrome assumes one partition per profile. It is a measure of review effort, not a count of bugs.

## 6. Profiles as the fallback

- **One window, one profile.** `Browser` holds a single `const raw_ptr<Profile> profile_` set at construction (`chrome/browser/ui/browser.h:259`; set in `browser.cc:268`). The tab strip model has its own profile pointer (`chrome/browser/ui/tabs/tab_strip_model.h:1496`, getter at 243).
- New tabs are created with the window's profile (`browser_navigator.cc:509` and `:512` use `params.browser->GetProfile()`). When the target profile has no window, Chrome finds or makes a tabbed window for **that** profile (`GetOrCreateBrowser`, `browser_navigator.cc:144`, via `ProfileBrowserCollection::GetForProfile(profile)->FindTabbedBrowser()`).
- Dragging a tab into another window is refused when profiles differ (`chrome/browser/ui/views/tabs/dragging/tab_drag_controller.cc:3104`).
- No single central `CHECK` that "every tab's profile equals the window's profile" was found in `tab_strip_model.cc`. The tie is structural: the window, its toolbar, bookmarks, extensions and tab code all hang off one profile. **Showing tabs from two profiles in one window is not realistic.**

A "Space bound to a separate profile opens its own window" fallback would rely on existing code:

- `profiles::SwitchToProfile(path, always_create, callback)` (`chrome/browser/profiles/profile_window.h:71`) and `FindOrCreateNewWindowForProfile` (line 41) open or focus a window for another profile.
- Each profile already has fully separate cookies, history, passwords, extensions and settings, and its own session restore. Nothing new is needed in the engine.
- What BrowserLT would add: a Space-to-profile mapping, and UI that switches windows instead of switching tab sets when such a Space is picked.

## Feasibility verdict

**Per-Space partitions on ordinary tabs: feasible with a large patch.**

Reasons:

- The engine part exists and is designed for this: `CreateForFixedStoragePartition` plus the fixed-partition rules in navigation (section 2). No new engine mechanism is needed.
- But places in Chrome that create a tab's WebContents without a SiteInstance drop the Space: noopener new tabs (`tab_util.cc`), noopener popups (`web_contents_impl.cc:5829`) and session restore (`browser_tabrestore.cc:73`). Memory Saver wake-up (`tab_lifecycle_unit.cc:274`) is a likely fourth. Each one needs a patch.
- Cmd+T tabs start on the WebUI New Tab Page in a non-fixed BrowsingInstance, and a fixed flag cannot be added later (section 5). This needs a design decision, not just a patch.
- Settings, clearing data and `chrome.cookies` only look at the default partition. Without patches, users cannot see or clear Space cookies.
- The only non-test user of a fixed partition on a normal tab is an Android experiment. Desktop Chrome UI has never been exercised this way, so there will be surprises (for example the New Tab Page, which is a WebUI page, inside a fixed partition).

## Smallest experiment

Two steps. Step A is tiny and proves that normal browsing works in a named, on-disk partition inside one profile. **Step A does not prove that two Spaces can coexist in one window.** Step B proves that.

### Step A: global switch in the site hook (1 file, about 15 lines)

- Patch `ChromeContentBrowserClient::GetStoragePartitionConfigForSite` in `chrome/browser/chrome_content_browser_client.cc` (line 1831).
- Logic: read a command-line switch `--browserlt-space=<name>`. If it is set **and** the site is `http` or `https`, return `StoragePartitionConfig::Create(browser_context, "browserltspace", <name>, /*in_memory=*/false)`. Use a fixed lowercase domain and put the Space name in `partition_name`. Leave every other scheme (chrome://, devtools://, extensions, isolated apps) on the existing code path.
- Because the hook has no tab identity, the switch applies to the whole browser process. That is fine for a first test.

Success test (same profile each time):

1. Start without the switch. Log in to a site (for example a test account on a forum). Quit.
2. Start with `--browserlt-space=test`. Open the same site. **Expect: logged out.**
3. Log in again in this run. Check that `<profile>/Storage/ext/browserltspace/<hash>` now exists. Quit.
4. Start without the switch. **Expect: still logged in** with the first login (default partition untouched).
5. Start with `--browserlt-space=test` again. **Expect: logged in** with the second login (Space partition persisted on disk).

### Step B: per-tab fixed partition (follow-up, 2 to 4 files)

- In `CreateTargetContents` (`browser_navigator.cc:507`) or in `tab_util::GetSiteInstanceForNewTab` (`tab_util.cc:22`): when a Space is active, return `SiteInstance::CreateForFixedStoragePartition(profile, url, config)` instead of the normal SiteInstance. For noopener new tabs, take the Space from the source tab's partition.
- In `browser_tabrestore.cc:73`: read a Space id from `extra_data` and build the same SiteInstance.
- In `tab_lifecycle_unit.cc:274`, if testing shows it is needed: give the new WebContents a fixed SiteInstance with the old tab's partition.
- Without any Space UI, choose the Space by URL for the test. For example: a new tab opened from the command line or a bookmark whose URL has a marker fragment (`#space=a` or `#space=b`) gets that Space's fixed partition. Skip WebUI URLs in this test, because the NTP problem in section 5 is still open.
- Test: two tabs on the same site in one window, one in Space A and one in Space B, logged in as two different users at the same time. Open a link from each with Cmd+click and check the new tab keeps its Space. Then let both sleep (Memory Saver) and restart. Expect both logins to stay separate and correct.

## Recommendation

**Option 2 first: Spaces share cookies, and a Space may optionally be bound to a separate profile that opens its own window.** Run experiment Step A in parallel to keep option 1 open for later.

Reasons: option 2 uses only existing, well-tested Chromium behaviour for isolation (profiles). The Space UI is BrowserLT's own code. Option 1 is possible but needs patches spread across content and chrome, in areas Chrome has never tested this way. Each Chromium update would have to rebase them.

Estimates (code-reading guesses, not measured):

| Option | Chromium files touched | Patch size | Files behind the count |
|---|---|---|---|
| 1. Per-Space partitions in one profile | about 8 to 12 | about 400 to 900 lines | `chrome_content_browser_client.cc` (or not, if only fixed partitions are used), `browser_navigator.cc`, `tab_util.cc`, `web_contents_impl.cc` (noopener popups), `tab_lifecycle_unit.cc`, `browser_tabrestore.cc`, the session-save side (not located), the browsing-data settings model, `browsing_data_remover` / its Chrome delegate, `extensions/browser/api/cookies/cookies_api.cc`, plus Space UI files |
| 2. Shared cookies, optional profile-bound Space in its own window | about 0 to 2 Chromium files beyond the Space UI itself | about 50 to 150 lines of glue | Calls into `profiles::SwitchToProfile` (`profile_window.h:71`) from Space UI; maybe one hook to remember Space-to-profile mapping. No engine changes |

The Space UI itself (sidebar, switching tab sets) is needed for both options and is not counted above.

## Not determined

- Whether a discarded (sleeping) tab reloads in its fixed partition after `CopyStateFrom`, or falls back to the default partition.
- Whether the New Tab Page and other `chrome://` WebUI pages work inside a fixed non-default partition. This decides how Cmd+T tabs can join a Space. A fixed partition forces every URL in the tab into it (`render_frame_host_manager.cc:4096`, `navigation_request.cc:4749`), including WebUI and extension pages.
- Whether extension content scripts inject into frames in a non-default, non-guest partition.
- Whether "Clear browsing data" in Chrome's delegate loops over all partitions for cookies, or only the default one.
- Where the session-save side writes per-tab `extra_data`, and how big that patch is.
- Whether prerender, back/forward cache and tab duplicate behave correctly with fixed partitions on desktop.
- Whether DevTools, the password manager and autofill have hidden default-partition assumptions that break login flows.
- The real memory cost per Space partition (needs a measurement run).
- Whether ungoogled-chromium patches change any of the files above in ways that matter (only the patched tree was read, not the patch list).
- Whether any `CHECK` fires when a non-guest, non-default partition is used with session storage on `noopener` popups (`web_contents_impl.cc:5783` checks that the session storage namespace comes from the opener's partition).
