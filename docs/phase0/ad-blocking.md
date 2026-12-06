<!-- This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/. -->

# Built-in ad and tracker blocking: which Chromium component

**Status: code-reading result only.** Nothing was built, run or launched. The proof experiment at the end has not been run. Every claim below comes from reading the tree at `third_party/ungoogled-chromium-macos/build/src` (called `SRC`). Paths are relative to `SRC` unless they start with `ungoogled-chromium/` (relative to `third_party/ungoogled-chromium-macos/`).

Goal: blocking that works with no extension installed, uses filter lists stored locally, sends nothing to third parties and keeps memory low.

Candidates:

- **A.** `components/subresource_filter/` (Chrome's own "ad filter").
- **B.** `extensions/browser/api/declarative_net_request/` (the engine behind MV3 blocking extensions).

## What ungoogled-chromium already ships

Nothing that blocks ads. A grep for `subresource`, `adblock` and `filter` in `ungoogled-chromium/patches/` and its docs finds only two patches, and both remove things:

- `ungoogled-chromium/flags.gn:14` sets `safe_browsing_mode=0`. That makes `SAFE_BROWSING_AVAILABLE=false` (`components/safe_browsing/BUILD.gn:27-29`).
- `ungoogled-chromium/patches/core/ungoogled-chromium/fix-building-without-safebrowsing.patch` removes Safe Browsing code. Around its line 3202 it touches the Safe Browsing list ID for the subresource filter. Around line 1441 it hard-codes `enableSafeBrowsingSubresourceFilter_` to `false` in the privacy page.
- `ungoogled-chromium/patches/core/ungoogled-chromium/remove-unused-preferences-fields.patch` (around lines 1535-1541 and 4041-4048) removes the `enableSafeBrowsingSubresourceFilter` load-time flag. It changes the "Ads" category in site settings to `shouldShow: () => false`. So the settings page no longer shows the per-site Ads setting.
- Component updates are not removed, but they cannot reach Google. The update URL is domain-substituted to `https://update.9oo91eapis.qjz9zk/service/update2/json` (`components/component_updater/component_updater_url_constants.cc:17-21`). The subresource filter component is still registered (`chrome/browser/component_updater/registration.cc:153`). So it can never download Google's list.

## Comparison

| Question | A. subresource_filter | B. declarativeNetRequest (DNR) |
|---|---|---|
| 1. Input format | EasyList-style text, converted offline to an "unindexed ruleset" (protobuf). The browser indexes it into a flatbuffer itself (`content/browser/ruleset_service.cc:251`, `:388-398`). | JSON rules in the DNR schema, packed in an extension. |
| 1. Converter tool | `ruleset_converter` (`components/subresource_filter/tools/BUILD.gn:67`, inside `if (use_blink)` at `:45`). Flags: `--input_format=filter-list --output_format=unindexed-ruleset` (`tools/ruleset_converter/main.cc:25-55`). | `filter_list_converter` (`declarative_net_request/filter_list_converter/main.cc:19-23`). Its README says it is "based on the ruleset converter module in the subresource_filter component". It outputs DNR JSON or a whole extension. |
| 2. Runs with no extension? | Yes. It is a browser component, not an extension. | No (from the code read). Rulesets are keyed by extension ID (`ruleset_manager.h:72`). They are added only by `RulesMonitorService::AddCompositeMatcher` for a loaded `Extension` (`rules_monitor_service.cc:1270-1282`). Evaluation loops over those per-extension rulesets (`ruleset_manager.cc:500-507`). |
| 2. What turns it on | Feature `SubresourceFilter` is on by default (`core/browser/subresource_filter_features.cc:243-245`). It creates the ruleset service (`chrome/browser/browser_process_impl.cc:1842-1855`). **But page activation is missing in this build.** See "Activation in this build" below. | An installed extension with the DNR permission and rulesets. |
| 3. Rule limits | No rule-count or size limit constant found in the files searched (`core/common/*`, `content/browser/ruleset_service.cc`, `components/url_pattern_index/*`). Indexed format version is 38 (`core/common/indexed_ruleset.cc:85`). | `GUARANTEED_MINIMUM_STATIC_RULES = 30000` (`extensions/common/api/declarative_net_request.webidl:884`). Global pool `kMaxStaticRulesPerProfile = 300000` (`extensions/browser/api/declarative_net_request/constants.h:297`). `MAX_NUMBER_OF_REGEX_RULES = 1000` (webidl `:918`). `MAX_NUMBER_OF_DYNAMIC_RULES = 30000` (`:892`). `MAX_NUMBER_OF_STATIC_RULESETS = 100` (`:922`). `MAX_NUMBER_OF_ENABLED_STATIC_RULESETS = 50` (`:926`). Ruleset file cap `kMaxRulesetJsonBytes = std::numeric_limits<int>::max() - 1` (`utils.cc:64`). These are not in `extensions/common/api/declarative_net_request/constants.*` in this version. |
| 4. Exception rules (`@@`) | Yes. Allowlist URL rules and `$document`, `$elemhide`, `$generichide`, `$genericblock` activation types (`components/url_pattern_index/proto/rules.proto:82-91`). | Yes, as `allow` / `allowAllRequests` rules. |
| 4. Cosmetic (`##`) | Parsed (`tools/rule_parser/rule_parser.cc:241-257`), written to the unindexed ruleset and indexed (`ruleset_service.cc:394-397`). Exposed to the renderer through `WebDocumentSubresourceFilter::GetSelectorsByClass` and similar (`third_party/blink/public/platform/web_document_subresource_filter.h:52-60`). **No non-test caller found in `third_party/blink/renderer`.** So nothing applies them today. Domain exclusions (`~`) in style rules are rejected (`rule_parser.cc:438-441`). | No cosmetic filtering in DNR. |
| 4. `$redirect`, scriptlets | Not supported. Options not in the keyword table are rejected (`rule_parser.cc:143-150`, `:339-340`); rejected lines are logged and skipped (`tools/ruleset_converter/rule_stream.cc:87-93`). `$collapse`, `$donottrack`, `$sitekey` are flagged unsupported (`rule_parser.cc:144-149`, `:370-376`). Regex rules are never matched (`components/url_pattern_index/url_pattern_index.cc:386-389`). | `redirect` (to extension resource or URL), `upgradeScheme`, `modifyHeaders` and regex rules exist (for example `extensions/common/api/declarative_net_request/constants.cc:18`, `:61-62`). No scriptlets. |
| 4. Per-site off switch | The `ADS` content setting. `CONTENT_SETTING_ALLOW` on a site disables filtering (`content/browser/profile_interaction_manager.cc:120-126`). Page info shows an Ads row once the filter has activated on that origin (`components/page_info/page_info.cc:1449-1457`). The settings-page category is hidden by ungoogled (see above). | None built in. The extension must provide it. |
| 5. Where rules load from | Unindexed: `<components dir>/Subresource Filter/Unindexed Rules/` via the component installer (`chrome/browser/component_updater/subresource_filter_component_installer.cc:109-114`). Indexed: `<user-data-dir>/Subresource Filter/Indexed Rules/<format>/<version>/Ruleset Data` (`ruleset_service.cc:206-208`, `:109-120`). One ruleset per browser process, shared by all profiles (it lives in `BrowserProcessImpl`, versions kept in local state). | The extension's directory, indexed per extension into the profile. |
| 5. Update path | Component updater only. That cannot reach Google in this build. New rules mean a new `version` in `manifest.json`; the same version is ignored (`ruleset_service.cc:261-267`). | Extension update (Web Store is not available in ungoogled by default; not checked further). |
| 6. Memory | Indexed file is memory-mapped (`base::MemoryMappedFile`, `core/common/memory_mapped_ruleset.h:47`; `memory_mapped_ruleset.cc:17-29`). The browser sends each renderer a duplicated file handle (`content/browser/safe_browsing_ruleset_publisher.cc:42`). Each process maps the same file. That this shares physical pages through the OS page cache is an inference, not stated in the code. | Indexed ruleset is read fully into a `std::string` in the browser process (`file_backed_ruleset_source.cc:66-70`, `:433`; `ruleset_matcher.h:107`). Not memory-mapped. Matching happens only in the browser process. |
| 7a. Patch: on for all sites | Small to medium. See below. Estimate: one new throttle of roughly 80-120 lines plus about 10 lines in two existing files. | Large. Either ship a component extension (new extension plus loader changes), or decouple `RulesetManager` from `ExtensionId`, `ExtensionPrefs` and permissions. Not estimated in lines. |
| 7b. Patch: bundled ruleset | Possibly zero C++ (preinstalled component, see below). Fallback: about 10-15 lines in `chrome/browser/browser_process_impl.cc`. | Part of the component-extension work above. |

## Activation in this build (the key finding for A)

The filter has two parts: a loaded ruleset, and a per-page "activation" decision. In this build the ruleset part works but nothing activates pages.

- The page activation throttle is only added when a Safe Browsing database manager exists: `if (IsInSubresourceFilterRoot(&navigation_handle) && database_manager_)` (`content/browser/content_subresource_filter_throttle_manager.cc:585`).
- The factory passes `nullptr` when Safe Browsing is compiled out (`chrome/browser/subresource_filter/chrome_content_subresource_filter_web_contents_helper_factory.cc:24-31`). Ungoogled compiles it out (`flags.gn:14`).
- Everything that could switch filtering on lives inside that throttle or its delegate:
  - the `all_sites` scope check (`content/browser/safe_browsing_page_activation_throttle.cc:352-354`);
  - DevTools "force ad blocking" (`:212-219`);
  - the per-site allowlist and the page-info metadata (`profile_interaction_manager.cc:113-126`, called from the throttle at `:223-226`).
- The only other callers found are in `devtools_interaction_tracker.cc` and `subresource_filter_observer_manager.cc` (no `HasSwitch` in non-test files of `content/browser`, `core/browser`, `core/common`).
- So flags such as `--enable-features=SubresourceFilter:activation_scope/all_sites/activation_level/enabled` (parameter names at `subresource_filter_features.cc:255-262`) are read, but nothing in this build acts on them.
- What does still run: ad tagging. `kAdTagging` is on by default (`core/common/common_features.cc:9`). For every root frame it notifies a **dry-run** activation (`content_subresource_filter_throttle_manager.cc:676-682`). Dry run tags ads but blocks nothing. It does mean the ruleset is already consulted on every page once one is loaded.

### Patch (a): switch it on for all sites

Smallest correct shape (estimate, not written):

1. A new navigation throttle, for example `content/browser/browserlt_page_activation_throttle.{h,cc}`, about 80-120 lines. At `WillProcessResponse` it sets level `kEnabled`. It calls `ProfileInteractionManager::OnPageActivationComputed` so the per-site allowlist and page-info row keep working. Then it calls `SubresourceFilterObserverManager::NotifyPageActivationComputed`, as the Safe Browsing throttle does at `safe_browsing_page_activation_throttle.cc:243-247`. Running at response time uses the final URL after redirects.
2. `content_subresource_filter_throttle_manager.cc:585-588`: add an `else` branch that adds the new throttle when `database_manager_` is null. About 5 lines.
3. `content/browser/BUILD.gn`: add the two files. 2 lines.

A shorter hack (about 10 lines) would notify `kEnabled` instead of `kDryRun` at `:676-682`. It skips the allowlist check or runs it on the start URL only. Not recommended.

Optional: re-show the "Ads" site-settings category. That is TypeScript in ungoogled's patch, not C++.

### Patch (b): load a ruleset shipped inside the app

**Result: the preinstalled path is used and no patch is needed.** The build (`scripts/bundle-blocklist.py`) puts the converted EasyList and EasyPrivacy in `Unindexed Rules/` inside the framework's `Libraries` folder, and a fresh profile indexes that version within about 13 s and blocks with it. Proof: `tests/adblock/bundled_macos.py` (Local State version, a blocked and a control image, the Settings line, and an existing profile that moves from an older list to the bundled one). Two things the test showed: with `--disable-component-update` the browser loads no list at all (neither the bundled nor a profile one), and a bundled list newer than a profile's installed list wins at the next start. The reasoning that led there:

The existing component installer does this with no code change:

- At startup it looks for a preinstalled copy first: `PathService::Get(DIR_COMPONENT_PREINSTALLED, ...)` then `FindPreinstallation` (`components/component_updater/component_installer.cc:518-520`).
- `FindPreinstallation` reads `manifest.json` directly in `<root>/Subresource Filter/Unindexed Rules/` with no version subfolder (`component_installer.cc:300-340`).
- On macOS the preinstalled root is the framework's `Libraries` folder (`chrome/common/chrome_paths.cc:106-114`, registered at `chrome/app/chrome_main_delegate.cc:1589`).
- `manifest.json` needs a valid `version` and `"ruleset_format": 1` (`subresource_filter_component_installer.cc:43-47`, `:81-88`). The data file must be named `Filtering Rules` and the licence `LICENSE` (`core/browser/subresource_filter_constants.cc:28-32`).
- `ComponentReady` then hands the file to `RulesetService::IndexAndStoreAndPublishRulesetIfNeeded` (`subresource_filter_component_installer.cc:89-99`), which indexes it into the user data dir.
- Registration only happens without `--disable-component-update` (`chrome/browser/chrome_browser_main.cc:1958-1961`), and only while the `SubresourceFilter` feature is on (`subresource_filter_component_installer.cc:157-161`).
- Adding files inside the app bundle breaks its signature. The build already re-signs ad hoc (`docs/phase0/build-notes.md:219`).

Fallback if that path is unsuitable: in `BrowserProcessImpl::CreateSubresourceFilterRulesetService` (`chrome/browser/browser_process_impl.cc:1838-1855`), after creating the service, build an `UnindexedRulesetInfo` pointing at a bundled or profile file and call `IndexAndStoreAndPublishRulesetIfNeeded`. About 10-15 lines. `UnindexedRulesetInfo` can also take a resource ID from the resource bundle (`content/browser/unindexed_ruleset_stream_generator.cc:20-28`, `:57-59`), so a list could be compiled into `resources.pak` instead.

Updating: ship a new list with each app update and bump `version`. Loading user-chosen lists from the profile would need the fallback patch.

## Recommendation

**Use A, `components/subresource_filter`.**

Why:

- It is a browser component, so it needs no extension.
- It reads EasyList syntax through an in-tree converter.
- No rule-count limit was found.
- The ruleset is memory-mapped and handed to renderers as a file handle, so it fits the low-memory rule better than DNR's in-memory string copy.
- It already has a per-site off switch (the `ADS` content setting and its page-info row).
- The ruleset can likely be shipped inside the bundle without C++.
- Ad tagging already runs it in dry-run mode on every page.

The patch work is one new throttle (patch a) and possibly nothing for loading (patch b).

B would need either a component extension or a rewrite of the extension coupling. It also keeps the whole ruleset in browser memory and caps the global static pool at 300,000 rules.

Main risk: A is network-request blocking only. In this tree it applies no cosmetic rules, no `$redirect` and no regex rules. EasyList and EasyPrivacy rely heavily on cosmetic rules, so pages will show empty ad slots and some ads that are inline or first-party will remain. A second risk: on every page where something is blocked, `DidDisallowFirstSubresource` calls `MaybeShowNotification` (`content_subresource_filter_throttle_manager.cc:834-835`). That would show Chrome's "intrusive ads blocked" UI far more often than upstream intends. The `ShouldShowUIForSite` throttling (`subresource_filter_content_settings_manager.cc:88-102`) may limit it; its effect was not checked. The wording in console messages also blames the site ("this site tends to show ads that interrupt...", `core/browser/subresource_filter_constants.h:52-54`, `:67-69`).

### Proof experiment (for a later build; not run)

Stage 1 needs no patch. It only proves that a local list loads and gets indexed. Stage 2 needs patch (a) and proves blocking.

1. Build the tool (later, in `SRC`, with the memory guard from the build notes): `ninja -j 12 -C out/Default ruleset_converter`.
2. Write `test.txt` with three lines:

   ```
   [Adblock Plus 2.0]
   ! BrowserLT proof list
   ||example.org^
   ```

3. Convert:

   ```
   out/Default/ruleset_converter --input_format=filter-list --output_format=unindexed-ruleset --input_files=test.txt --output_file="Filtering Rules"
   ```

4. Use a throwaway user data dir. Create `<udd>/Subresource Filter/Unindexed Rules/9.99.0/`. Put in it `Filtering Rules`, an empty `LICENSE`, and `manifest.json`:

   ```
   {"manifest_version": 2, "name": "Subresource Filter Rules", "version": "9.99.0", "ruleset_format": 1}
   ```

   (Alternative for testing the bundle path: put the same three files, without the `9.99.0` folder, in `<framework>/Libraries/Subresource Filter/Unindexed Rules/`, then re-sign.)
5. Launch `build/BrowserLT.app` with `--user-data-dir=<udd>` and the project's usual measurement flags. Do **not** pass `--disable-component-update`.
6. Stage 1 check: `<udd>/Subresource Filter/Indexed Rules/38/9.99.0/Ruleset Data` exists. `chrome://subresource-filter-internals` (its host is still in `chrome/common/webui_url_constants.cc`, see the patch hunk near line 2710) may also show state; not checked.
7. Stage 2 (build with patch a): serve a local test page from another origin, for example `http://localhost:8000/`. It should contain `<img src="https://example.org/x.png">` and `<iframe src="https://example.org/">`. The filter does not block top-level navigation, only subresources and child frames (`components/subresource_filter/README.md:16-18`). Expected result: both requests fail in DevTools Network. Expected error is `net::ERR_BLOCKED_BY_CLIENT`; this code was not confirmed in the source. The console should show the "blocked resource" message for the iframe (`subresource_filter_constants.h:67`). Then set Ads to "Allow" for `localhost` in page info and reload: both should load.
8. Network check: confirm in the phone-home harness that no new hosts appear.

## Not determined

- Whether staying registered with the component updater makes network attempts to the substituted update URL, and whether `docs/phase0/phone-home.md` already covers that.
- Whether `FindPreinstallation` really works for this component on a branded, re-signed macOS build. The exact `Libraries` path inside `BrowserLT Framework.framework` was not checked (`chrome::GetFrameworkBundlePath()` was not read).
- How `ShouldShowUIForSite` limits the "ads blocked" UI when the filter is on everywhere.
- The exact error code a blocked request shows in DevTools.
- How `##+js(...)` scriptlet lines are handled by the parser. They are never run as script, but they may be stored as junk CSS selectors.
- Whether upstream Blink plans to consume the cosmetic-rule API. No non-test caller exists in this tree.
- Memory cost in practice. The mmap design is clear, but resident size with a full EasyList was not measured. Whether pages are shared across processes is an inference.
- Whether `ruleset_converter` builds cleanly in this ungoogled tree (it is a standalone target, not part of `chrome`).
- For B: whether a component extension with DNR is allowed and loaded in ungoogled, and how Web Store updates behave. Not investigated.
- Line counts for both patches are estimates. No patch was written.

## Activation patch (experimental)

**NOT yet built or tested.** Written by reading code only. File: `patches/browserlt/experimental/0007-subresource-filter-always-on.patch` (not in `patches/series`). The edited file is left in place in `SRC`.

### Mechanism

The patch changes one existing file: `components/subresource_filter/content/browser/content_subresource_filter_throttle_manager.cc`. It adds no new files, prefs or UI.

1. In `MaybeCreateActivationStateComputingThrottle`, root-frame branch, when `database_manager_` is null (always true in this build):
   - It asks the existing delegate `ProfileInteractionManager::OnPageActivationComputed(handle, kEnabled, &decision)` (`profile_interaction_manager.h:68-71`, `.cc:96-129`). That call returns `kDisabled` when the site's Ads content setting is "Allow".
   - If the result is `kEnabled`, it passes that state to the root throttle with `NotifyPageActivationWithRuleset(EnsureRulesetHandle(), state)` (`activation_state_computing_navigation_throttle.cc:63-73`) and returns.
   - Otherwise it falls through to the existing ad-tagging dry run, which blocks nothing.
   - This is the same call the ad-tagging code already makes at this point with `kDryRun` (`content_subresource_filter_throttle_manager.cc:676-682` before the patch). So no new class is needed.
2. In `MaybeShowNotification(RenderFrameHost*)`, return early when `database_manager_` is null. That suppresses the desktop "ads blocked" omnibox icon (`profile_interaction_manager.cc:131-170`). It also stops the per-site "UI shown" metadata write (`OnDidShowUI`).

Why this and not a new throttle: it reuses the existing hook, the existing allowlist logic and the existing ruleset plumbing, in about 20 lines.

Known limits:

- The allowlist check uses the URL at navigation start, not the URL after redirects. A cross-site redirect is checked against the first site.
- Activation is not limited to http/https. Like the upstream `all_sites` preset, it applies to every root-frame navigation (file:// included). `OnPageActivationComputed` writes site metadata only for http/https (`profile_interaction_manager.cc:112-118`).
- Side effect: `OnPageActivationComputed` stores `ADS_DATA` metadata ("activated") for every http/https site visited. That entry expires after 7 days (`subresource_filter_content_settings_manager.h:125`, `.cc:176-207`). It is what makes the page-info Ads row appear (`page_info.cc:1449-1457`), which is the user's per-site off switch. It is also a 7-day per-site record in the profile.
- Ads interventions (`AdsInterventionManager::ShouldActivate`) are still consulted. They only matter if an intervention was recorded.
- Pages whose Ads setting is "Allow" fall back to the ad-tagging dry run, not to "fully off" as upstream does.

### Proof recipe (not run)

1. Build the tool and browser (in `SRC`, with the usual `PATH`/`SDKROOT`): `ninja -j 12 -C out/Default chrome chromedriver ruleset_converter`. The `ruleset_converter` target is `components/subresource_filter/tools/BUILD.gn:67`. It is not `testonly`, but it only exists when `use_blink` is true (`:45`). The group `subresource_filter_tools` is `testonly` (`:76-78`). Output: `out/Default/ruleset_converter`.
2. Make the list and convert it:

   ```
   printf '[Adblock Plus 2.0]\n! BrowserLT proof list\n||example.org^\n' > /tmp/blt-test.txt
   out/Default/ruleset_converter --input_format=filter-list --output_format=unindexed-ruleset --input_files=/tmp/blt-test.txt --output_file="/tmp/Filtering Rules"
   ```

3. Install it. Option (b) is preferred because the bundle stays untouched. There is no command-line switch for a ruleset path (no `HasSwitch` in the component). The component user dir is the user data dir (`chrome/app/chrome_main_delegate.cc:1589-1590`).

   ```
   UDD=/tmp/blt-udd
   D="$UDD/Subresource Filter/Unindexed Rules/9.99.0"
   mkdir -p "$D" && cp "/tmp/Filtering Rules" "$D/" && : > "$D/LICENSE"
   printf '{"manifest_version": 2, "name": "Subresource Filter Rules", "version": "9.99.0", "ruleset_format": 1}\n' > "$D/manifest.json"
   ```

   Option (a), the bundle: put the same three files, with no version folder, in `build/BrowserLT.app/Contents/Frameworks/BrowserLT Framework.framework/Versions/157.0.8103.78/Libraries/Subresource Filter/Unindexed Rules/`. That path comes from `chrome_paths.cc:106-114` and `chrome_paths_mac.mm:157-163`. Then re-sign: `codesign --force --deep --sign - build/BrowserLT.app`.
4. Serve a test page locally with no outbound traffic:

   ```
   mkdir -p /tmp/blt-www && cd /tmp/blt-www && printf 'GIF89a\x01\x00\x01\x00\x00\x00\x00;' > x.gif
   printf '<img id=a src="http://example.org:8000/x.gif" onload="window.a=1" onerror="window.a=0"><img id=b src="http://example.com:8000/x.gif" onload="window.b=1" onerror="window.b=0">' > t.html
   python3 -m http.server 8000
   ```

   Start chromedriver with `out/Default/chromedriver --port=9515`. Create a session whose `goog:chromeOptions` has `binary` = `build/BrowserLT.app/Contents/MacOS/BrowserLT`, and `args` = `--user-data-dir=/tmp/blt-udd`, `--host-resolver-rules=MAP example.org 127.0.0.1, MAP example.com 127.0.0.1`, `--use-mock-keychain`. Do not pass `--disable-component-update`: it skips component registration (`chrome_browser_main.cc:1958-1961`). Wait about 10 s on the first run for indexing. Then navigate to `http://localhost:8000/t.html` and run `return [window.a, window.b]`.
   - Expected with the patch: `[0, 1]` (example.org blocked, example.com loaded).
   - The python log should show no request for the example.org image.
   - Without the patch, or with Ads set to Allow for `localhost`: `[1, 1]`.
5. Ruleset loaded check:
   - `/tmp/blt-udd/Subresource Filter/Indexed Rules/38/9.99.0/Ruleset Data` exists (`ruleset_service.cc:109-120`, `indexed_ruleset.cc:85`).
   - `/tmp/blt-udd/Local State` contains `subresource_filter.ruleset_version.content` = `9.99.0` (`ruleset_version.cc:24`).
   - `chrome://subresource-filter-internals` only shows page settings, not the version.
6. Missing ruleset: pages should load normally with nothing blocked. The stock build already runs the same root-throttle path in dry-run mode on every page with no ruleset (ad tagging). With no ruleset file, the activation check does not block. The root throttle explicitly proceeds instead of deferring when the ruleset handle is gone (`activation_state_computing_navigation_throttle.cc:113-120`). That this yields "no filtering" rather than an error is expected, not verified.

## Proof run (2026-11-28)

The activation patch was built and tested the same night. It is now `patches/browserlt/0007-subresource-filter-always-on.patch` and is listed in `patches/series`.

`tests/adblock/proof_macos.py` converts a three-line list that blocks `||example.org^` with the in-tree `ruleset_converter`, places it in a fresh profile under `Subresource Filter/Unindexed Rules/9.99.0/`, and loads a local page with one image from `example.org` and one from `example.com` (both mapped to this machine).

| Build | example.org image | example.com image | Result |
|---|---|---|---|
| With patch 0007 | not loaded | loaded | blocked as intended |
| Without it (control) | loaded | loaded | nothing blocked |

In both builds the browser indexed the ruleset (`Indexed Rules/38/9.99.0/Ruleset Data`), so the difference is the activation patch alone.

A 150-second idle phone-home run on the patched build still passes: no requests, no sockets.

Still open:

- Block list: shipped in the app since 2026-12-05 (EasyList + EasyPrivacy, refreshed at each build when the download succeeds, otherwise the cached copy is used; see Patch (b)). Without a ruleset the patch still blocks nothing. EasyList's licence terms are only partly verified (see `licences.md`), so whether the app may ship them is still open (issue #20).
- Full-size list: done 2026-12-05, see Patch (b) (the bundled list is the real EasyList + EasyPrivacy; its indexing took about 13 s in a fresh profile). The unindexed ruleset is 5,512,745 bytes (build of 2026-12-05); memory use was not measured.
- Bundled-ruleset location inside the app: done 2026-12-05, see Patch (b) (it works, no patch needed).
- Blocking is network-only. Page elements are not hidden.
- Private-window behaviour was not checked.

## Patch 0007, second version (2026-11-28)

A review of the first version found that it decided at the start of a navigation, on the start URL, so the per-site Ads setting was checked before redirects; that it also filtered chrome://, file:// and extension pages; that its logic sat inside a Chromium file; and that it wrote an "activated" Ads record (ADS_DATA) into Preferences for every site visited, which also made Site Settings list every site as having intrusive ads.

The second version replaces the "Patch (a)" shape above in one respect: it does not call `ProfileInteractionManager::OnPageActivationComputed`, because that call is what writes ADS_DATA.

- New throttle in our own files: `components/subresource_filter/content/browser/browserlt_page_activation_throttle.{h,cc}`. It decides at `WillProcessResponse`, on the final URL after redirects, and only for http and https.
- Ads setting "allow" for the final site: not filtered. Default or "block": filtered.
- Hooks in Chromium files: one `else` branch in `content_subresource_filter_throttle_manager.cc` that adds the throttle when there is no Safe Browsing database, the existing early return that keeps the "ads blocked" UI off (showing it would also write ADS_DATA), and a read-only `GetAdsContentSetting()` on `ProfileInteractionManager`.
- There is no screen to set "allow" yet: ungoogled-chromium hides the Ads category in Site Settings. Today it can only come from Preferences or policy.

`tests/adblock/proof_macos.py` now takes a mode. Results on `build/BrowserLT-v2-adblock.app`:

| Mode | What it does | Result |
|---|---|---|
| plain | page with both images | example.org blocked, example.com loaded; server never saw example.org |
| allow-final | "allow" on the final site, reached through a redirect | both loaded |
| allow-start | "allow" only on the redirecting start site | direct load on the start site: both loaded; through the redirect: example.org blocked |
| file:// | same page from a file | both loaded (not filtered) |

After each run Preferences held no ADS_DATA entry. The same check on the first version (`build/BrowserLT-v1-adblock.app`) shows an `{"Activated": true}` entry for the test site, so the check does catch it. A 120-second phone-home run on the second version passed.

Not tested: chrome://, data: and extension pages (covered by the scheme check only), prerender, private windows.
