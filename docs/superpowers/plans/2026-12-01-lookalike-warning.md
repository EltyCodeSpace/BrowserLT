# Cyrillic Lookalike Warning Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Before any request reaches a site whose domain name uses Latin-looking Cyrillic letters, LT shows a full-page warning ("Bedoelde je apple.com?") with "go back" and "continue anyway". Settings has a strictness choice and the list of allowed sites.

**Architecture:** A pure rule function (`lookalike_rule`) decides per host and mode, using Chromium's IDN spoof checker and top-domain match. Small pref helpers keep the mode and the allowed hosts. `LookalikeUrlNavigationThrottle` gets an LT check in `WillStartRequest` and `WillRedirectRequest`. That check runs before upstream's own checks, which are dead in LT because they need the Safety Tips config. It shows the existing `LookalikeUrlBlockingPage` with an LT controller client that remembers "continue". Settings → Privacy and security gets one block bound directly to the two prefs.

**Tech Stack:** Chromium 157 C++ (content navigation throttles, security interstitials, components/url_formatter, prefs), Lit settings WebUI, GN, gtest (hosted in `reading_mode_metrics_unittests`), Python 3 + chromedriver for end-to-end tests.

**Spec:** `docs/superpowers/specs/2026-12-01-cyrillic-lookalike-warning-design.md`

## Global Constraints

- **Source tree:** all paths are under `third_party/ungoogled-chromium-macos/build/src/` unless they start with `patches/`, `tests/`, `scripts/` or `docs/`.
- **Build:** only `scripts/build-macos.sh`, with `JOBS` ≤ 16. Tell the owner before a build: it replaces both apps in `build/` unless one of them is running.
- **Test runs:** use a temporary `--user-data-dir` plus `--use-mock-keychain --no-first-run`. Stop a browser only with `pkill -f "user-data-dir=<temp path>"`. Never use osascript, System Events or screen capture (the owner declined screen access). Never read or touch the owner's profile `~/Library/Application Support/BrowserLT`.
- **No request before the choice:** a warned host gets no DNS lookup and no connection until the user picks "continue".
- **Only the host is checked**, for `http`/`https`, not localhost and not non-unique (intranet) names. Paths and queries are never checked.
- **Modes (pref `browserlt.lookalike_warning.mode`, integer):** `0` = never, `1` = lookalike letters (default), `2` = every Cyrillic letter.
- **Lookalike letter set**, exactly as in `idn_spoof_checker.cc`: `[аысԁеԍһіюкјӏморԗԛѕтԝхуъьҽпгѵѡ]`.
- **Default-mode rule:** warn when the host has at least one letter from the set **and** (the spoof check result is neither `kNone` nor `kSafe`, **or** `matching_top_domain` is non-empty).
- **Allowed sites (pref `browserlt.lookalike_warning.allowed_sites`):** a dictionary from the full ASCII host (punycode, lowercase, no trailing dot) to its Unicode form for display. The key is the full host, never the eTLD+1. (This refines the spec's "list of strings": Settings must show the Unicode form and cannot convert punycode in JavaScript.)
- **"Continue anyway"** adds the warned host and restarts the original navigation from the first URL of its redirect chain.
- **Incognito:** the warning works. "Continue" writes only to the incognito pref overlay, never to disk.
- **Interface text is Dutch and informal (je/jij).** English strings go in the `.grd`/`.grdp`, Dutch in the matching `_nl.xtb`, with IDs computed by grit (see `scripts/rebrand_strings.py`, `message_ids`). A new `.grdp` must be listed in its `.grd.gritdeps`. Adding strings rebuilds about 3,300 files (~10 min at JOBS=16).
- **Out of scope:** Greek and other scripts, subframes, bundling or downloading any domain list, reviving upstream's Safety Tips checks.
- **Patch rules:** new work goes into `patches/browserlt/0016-lookalike-warning.patch`, added last in `patches/series`. A hunk on or right next to lines another patch added goes into that patch (`chrome/browser/browserlt/browserlt_prefs.*` belong to 0008). Each patch must pass `patch -p1 -F0 -R --dry-run` on its own. Before the first edit of an upstream file, copy it to `<workspace>/pristine16/<same path>`.
- **Licence header:** every new file starts with the MPL-2.0 header used in `chrome/browser/browserlt/`.
- **Git:** commit only when the owner asks. Stage specific files. Use the noreply author address. Add the `Co-Authored-By` trailer.

## Review Focus

1. **Redirects:** a normal site that redirects to a lookalike must warn before the lookalike hop is requested. "Continue" must then replay the chain from the first URL and land on the page. A lookalike that redirects to its suggested real site still warns, because the first hop is already a request to the lookalike. Test in Task 6.
2. **Reload and history:** reloading the warning page, or going back or forward to a lookalike entry, warns again for a host that is not allowed. It must never load the site silently. Test in Task 6.
3. **Changes take effect at once:** removing a host in Settings, or switching the mode, applies to the next navigation without a restart. Test in Task 6.
4. **Incognito:** "continue" in incognito does not appear in the normal profile's allowed list and is gone after the incognito window closes. Test in Task 6.
5. **Odd host forms:** uppercase (`АPPLE.com`), a trailing dot (`аpple.com.`), `www.аpple.com`, and a host given in punycode in the URL all give the same verdict as `аpple.com`. Allowing one of them allows the same canonical host. Test in Task 1.

---

## File Structure

New, in `chrome/browser/browserlt/lookalike/`:

| File | Responsibility |
|---|---|
| `BUILD.gn` | targets `:lookalike` (rule + prefs), `:lookalike_unittests` |
| `lookalike_rule.{h,cc}` | pure verdict per host and mode |
| `lookalike_prefs.{h,cc}` | pref names, registration, mode and allowed-host helpers |
| `lookalike_unittest.cc` | gtest for both |

New, in `chrome/browser/lookalikes/`:

| File | Responsibility |
|---|---|
| `lt_lookalike_controller_client.{h,cc}` | subclass of `LookalikeUrlControllerClient`: "continue" allows the host and restarts the first URL |

Upstream files with hooks:

- `chrome/browser/lookalikes/lookalike_url_navigation_throttle.{h,cc}`, `chrome/browser/lookalikes/BUILD.gn`
- `chrome/browser/browserlt/browserlt_prefs.cc` (patch 0008), `chrome/browser/browserlt/BUILD.gn`
- `chrome/services/reading_mode_metrics/BUILD.gn` (test host dep; patch 0009)
- `chrome/browser/extensions/api/settings_private/prefs_util.cc`
- `chrome/browser/resources/settings/privacy_page/privacy_page.{html,ts}`
- `chrome/browser/ui/webui/settings/settings_localized_strings_provider.cc`
- new `chrome/app/lookalike_warning_strings.grdp`, `chrome/app/generated_resources.grd` and `.gritdeps`, `chrome/app/resources/generated_resources_nl.xtb`
- only if Task 5 finds formal Dutch: `components/strings/components_strings_nl.xtb`

---

### Task 1: Pure rule (`lookalike_rule`)

**Files:**
- Create: `chrome/browser/browserlt/lookalike/{BUILD.gn,lookalike_rule.h,lookalike_rule.cc,lookalike_unittest.cc}`
- Modify: `chrome/services/reading_mode_metrics/BUILD.gn` (add `//chrome/browser/browserlt/lookalike:lookalike_unittests` next to `sidebar_style_unittests`; the hunk belongs to 0009 if it touches 0009's lines)

**Interfaces:**
- Produces (namespace `browserlt::lookalike`), depending on `//base`, `//url`, `//components/url_formatter`:
  ```cpp
  enum class Mode { kNever = 0, kLookalikeLetters = 1, kAllCyrillic = 2 };
  struct Verdict {
    bool warn = false;
    GURL suggested_url;      // https://<top domain>/ or empty
    std::string host;        // canonical ASCII host that was judged
    std::u16string display;  // Unicode form of `host`
  };
  std::string CanonicalHost(const GURL& url);  // lowercase ASCII, no trailing dot, "" if not judged
  Verdict Judge(const GURL& url, Mode mode);
  ```

- [ ] **Step 1: Write the failing tests** in `lookalike_unittest.cc`, `TEST(LtLookalikeRule, …)`, one row per case, `Mode::kLookalikeLetters` unless stated:
  - `http://аpple.com/` → warn, suggested `https://apple.com/`
  - `http://аррӏе.com/` → warn, suggested `https://apple.com/`
  - `https://gооgle.com/` → warn, `suggested_url.host()` is `"google.com"` (catches ungoogled's domain substitution)
  - `http://ѕсоре.com/` → warn
  - `http://яндекс-mail.com/` → warn; `http://яжл-mail.com/` → no warn
  - `http://курс.com/`, `http://пример.рф/`, `http://яндекс.рф/`, `http://мехс.рф/`, `http://мехс.ru/`, `http://apple.com/` → no warn
  - `http://пример.рф/` with `Mode::kAllCyrillic` → warn; `http://аpple.com/` with `Mode::kNever` → no warn
  - `http://аpple.com/путь?q=я` and `http://example.com/путь` → same verdict as without the path
  - Review Focus 5: `http://АPPLE.com/`, `http://аpple.com./`, `http://www.аpple.com/` and `http://xn--pple-43d.com/` → warn. `CanonicalHost` of the first three equals `CanonicalHost(GURL("http://аpple.com/"))` with the `www.` and the trailing dot handled consistently; write down in the test which form is canonical.
  - `ftp://аpple.com/`, `http://localhost/`, `http://аpple/` (non-unique) → no warn, `host` empty
- [ ] **Step 2: Run the tests and see them fail.** Build `reading_mode_metrics_unittests` only (`ninja -j 12 -C out/Default reading_mode_metrics_unittests` from `src`, under the same memory caution as the build script), then run it with `--gtest_filter='LtLookalike*'`. Expected: link or assertion failures.
- [ ] **Step 3: Implement `Judge` and `CanonicalHost`.** Use `url_formatter::UnsafeIDNToUnicodeWithDetails` for the spoof result, `matching_top_domain` and the Unicode form. Detect "has Cyrillic" and "has a lookalike letter" with ICU `UnicodeSet`s on the Unicode form (`[[:Cyrl:]]` and the set above). Use `net::IsHostnameNonUnique` and `net::HostStringIsLocalhost` for the exclusions.
- [ ] **Step 4: Run the tests and see them pass.** Same command. Expected: all `LtLookalikeRule.*` pass.

### Task 2: Prefs (`lookalike_prefs`)

**Files:**
- Create: `chrome/browser/browserlt/lookalike/lookalike_prefs.{h,cc}`; extend `lookalike_unittest.cc`
- Modify: `chrome/browser/browserlt/browserlt_prefs.cc` (call `RegisterProfilePrefs` of this file; patch 0008), `chrome/browser/browserlt/BUILD.gn` if the registration needs the dep

**Interfaces:**
- Consumes: `Mode`, `CanonicalHost` (Task 1).
- Produces (namespace `browserlt::lookalike`):
  ```cpp
  inline constexpr char kModePref[] = "browserlt.lookalike_warning.mode";
  inline constexpr char kAllowedSitesPref[] = "browserlt.lookalike_warning.allowed_sites";
  void RegisterProfilePrefs(user_prefs::PrefRegistrySyncable* registry);  // mode default 1, sites {}
  Mode GetMode(const PrefService& prefs);       // out-of-range values read as kLookalikeLetters
  bool IsAllowed(const PrefService& prefs, std::string_view canonical_host);
  void Allow(PrefService& prefs, std::string_view canonical_host, std::u16string_view display);
  ```

- [ ] **Step 1: Write the failing tests** `TEST(LtLookalikePrefs, …)` with `TestingPrefServiceSimple` (register through `RegisterProfilePrefs` on a `PrefRegistrySyncable`, or register the two prefs directly if that is simpler; say which):
  - default `GetMode` is `kLookalikeLetters`; stored `7` reads as `kLookalikeLetters`; stored `0` and `2` read back
  - `Allow(prefs, "xn--pple-43d.com", u"аpple.com")` → `IsAllowed(…, "xn--pple-43d.com")` true, `IsAllowed(…, "www.xn--pple-43d.com")` false, and the dictionary holds `{"xn--pple-43d.com": "аpple.com"}`
  - allowing twice keeps one entry
- [ ] **Step 2: Run and see them fail** (same command as Task 1).
- [ ] **Step 3: Implement**, then register in `browserlt_prefs.cc`.
- [ ] **Step 4: Run and see them pass.**

### Task 3: Throttle hook and controller client

**Files:**
- Create: `chrome/browser/lookalikes/lt_lookalike_controller_client.{h,cc}`
- Modify: `chrome/browser/lookalikes/lookalike_url_navigation_throttle.{h,cc}`, `chrome/browser/lookalikes/BUILD.gn`

**Interfaces:**
- Consumes: `Judge`, `CanonicalHost`, `GetMode`, `IsAllowed`, `Allow`.
- Produces:
  ```cpp
  class LtLookalikeControllerClient : public LookalikeUrlControllerClient {
   public:
    LtLookalikeControllerClient(content::WebContents* web_contents,
                                const GURL& request_url,     // the warned hop
                                const GURL& safe_url,        // suggestion or empty
                                const GURL& restart_url,     // first URL of the chain
                                content::Referrer referrer);
    void Proceed() override;  // Allow(host), then open restart_url in the current tab
  };
  ```
  In the throttle, a private `content::NavigationThrottle::ThrottleCheckResult MaybeWarnLt(const GURL& url)`. It is called first in `WillStartRequest` (with the URL) and first in `WillRedirectRequest` (with the new URL), and returns `PROCEED` or the cancel-with-page result.

- [ ] **Step 1: Check the content API.** In `content/public/browser/navigation_throttle.h`, confirm that `CANCEL` with error page HTML is allowed from `WillStartRequest` and `WillRedirectRequest`. Also confirm that `SecurityInterstitialTabHelper::AssociateBlockingPage` works at that stage. If not, use `BLOCK_REQUEST` with the page HTML. Write the finding in the task report.
- [ ] **Step 2: Implement `MaybeWarnLt`.**
  - Skip on a testing profile, as the throttle does today.
  - Cancel a prerendered main frame (`CANCEL`), as `CheckAndMaybeShowInterstitial` does.
  - Otherwise judge the URL with the profile's mode. If it warns and the host is not allowed, build the blocking page the way `ShowInterstitial` does, with the LT client:
    - `match_type`: `kSkeletonMatchTop5k` when there is a suggestion, else `kFailedSpoofChecks`;
    - `source_id`: `navigation_handle()->GetNextPageUkmSourceId()`;
    - `is_signed_exchange`: `false`;
    - `triggered_by_initial_url`: whether `url` is the first URL of the chain.
  - Store tab state exactly as `ShowInterstitial` does, so a reload of the page warns again.
- [ ] **Step 3: `Proceed()`.**
  - Call `Allow` with the warned host and its display form, on the WebContents' profile prefs (incognito writes into its overlay).
  - Then open `restart_url` with `CURRENT_TAB`, `should_replace_current_entry = true` and the original referrer. Leave `GoBack()` as upstream: it opens the suggestion, or the new tab page when there is none.
- [ ] **Step 4: Make the patch buildable.**
  - Create `patches/browserlt/0016-lookalike-warning.patch` (all new files plus the upstream hunks from pristine16, with a `#` header like the other patches) and add it last in `patches/series`.
  - Fold hunks that belong to 0008 or 0009 into those patches.
  - Check every patch with `patch -p1 -F0 -R --dry-run`.
- [ ] **Step 5: Build.** Tell the owner first, then run `JOBS=12 scripts/build-macos.sh`. Expected: `==> done`.
- [ ] **Step 6: Smoke check.**
  - Start the test app with a temp profile, `--remote-debugging-port`, and `--host-resolver-rules="MAP * 127.0.0.1:<port>"` pointing at a local `python3 -m http.server`.
  - Navigate to `http://xn--pple-43d.com:<port>/` through DevTools. The page title is the lookalike page's title, and the server log shows no request.
  - Navigate to `http://example.com:<port>/`. It loads.

### Task 4: Settings block

**Files:**
- Create: `chrome/app/lookalike_warning_strings.grdp`
- Modify: `chrome/app/generated_resources.grd`, `chrome/app/generated_resources.grd.gritdeps`, `chrome/app/resources/generated_resources_nl.xtb`, `chrome/browser/ui/webui/settings/settings_localized_strings_provider.cc`, `chrome/browser/extensions/api/settings_private/prefs_util.cc`, `chrome/browser/resources/settings/privacy_page/privacy_page.{html,ts}`

**Interfaces:**
- Consumes: `kModePref`, `kAllowedSitesPref`.
- Produces: the allowlisted prefs `browserlt.lookalike_warning.mode` (`kNumber`) and `browserlt.lookalike_warning.allowed_sites` (`kDictionary`). The settings block has the element ids `ltLookalikeMode` and `ltLookalikeSites`, and each list row has a remove button with the class `lt-lookalike-remove` and `data-host="<ascii host>"`. Task 6 relies on these ids.

- [ ] **Step 1: Strings.**
  - English in the grdp. Dutch in `generated_resources_nl.xtb`, with IDs from grit. Use this exact Dutch copy:
    - heading "Nagemaakte adressen"
    - sub-label "Waarschuwt voordat je een site opent waarvan het adres Cyrillische letters gebruikt die op Latijnse lijken."
    - label "Waarschuwen bij"
    - options "Letters die op Latijnse lijken", "Elke Cyrillische letter", "Nooit"
    - list heading "Toegestane sites"
    - empty state "Nog geen sites."
    - button "Verwijderen"
  - Register the strings in `AddPrivacyStrings` (or the nearest privacy strings function).
- [ ] **Step 2: Allowlist the two prefs** in `prefs_util.cc`, next to the other privacy prefs.
- [ ] **Step 3: The block** in `privacy_page.html`, after `securityLinkRow`:
  - a radio group bound to the mode pref (values `1`, `2`, `0` in that order);
  - a list of the dictionary's entries, each showing `display`, then the ASCII host in a secondary style, then the remove button;
  - when the dictionary is empty, the empty-state text.
  - Removing sets the dictionary pref without that key, through the settings pref API that the page already uses.
- [ ] **Step 4: Build** (tell the owner; ~10 min because of the strings), then open `chrome://settings/privacy` with a temp profile and the Dutch language (`defaults` for the test bundle id, see the test recipe). Through DevTools, read that the block, its three options and the empty state are present with the Dutch text.

### Task 5: Dutch wording of the warning page

**Files:**
- Modify (only if needed): `components/strings/components_strings_nl.xtb`

- [ ] **Step 1: Read the Dutch translations** of `IDS_LOOKALIKE_URL_TITLE`, `_HEADING`, `_HEADING_NO_SUGGESTED_URL`, `_PRIMARY_PARAGRAPH`, `_PRIMARY_PARAGRAPH_NO_SUGGESTED_URL`, `_IGNORE`, `_CONTINUE` and `_BACK_TO_SAFETY` from `components_strings_nl.xtb`, using grit IDs as in `scripts/rebrand_strings.py`. Put them in the task report.
- [ ] **Step 2: Fix the tone if needed.** If any of them uses "u"/"uw", or `_IGNORE` is not "Toch doorgaan", replace only those translations with informal Dutch. `_IGNORE` must be "Toch doorgaan". Put each before → after pair in the report. Otherwise change nothing.
- [ ] **Step 3: Check the result.** If you changed anything, rebuild (tell the owner), load the warning page in Dutch, and read the button text via DevTools.

### Task 6: End-to-end test (`tests/lookalike/lookalike_macos.py`)

**Files:**
- Create: `tests/lookalike/lookalike_macos.py` (same structure, exit codes and `PASS (n)` output as `tests/command_bar/command_bar_macos.py`)

- [ ] **Step 1: Write the test.** Use the test app, a temp profile, a local HTTP server, and `--host-resolver-rules="MAP * 127.0.0.1:<port>"`. The server logs every request host. Read prefs from `chrome://prefs-internals`. The checks, each one named:
  - `аpple.com` (`xn--pple-43d.com`) and `аррӏе.com` (`xn--80ak6aa92e.com`) show the warning with the suggestion `apple.com`; a host that Task 1 showed warns without a top-domain match shows the variant without a suggestion; `пример.рф` (`xn--e1afmkfd.xn--p1ai`) and `example.com` load.
  - While a warning is shown, the server has seen no request for that host.
  - "Toch doorgaan" loads the page and puts the host in the pref with its Unicode form. The next visit loads with no warning.
  - Removing the host in Settings (click its `lt-lookalike-remove`) makes the next visit warn again, with no restart (Review Focus 3).
  - Mode "Nooit" means no warnings; mode "Elke Cyrillische letter" means `пример.рф` warns. Set the mode through the Settings radio group, not the pref file.
  - Redirects (the server answers 302): `example.com/r` → `аpple.com/` warns before the lookalike is requested; "continue" lands on the page and the server sees `example.com/r` again (Review Focus 1).
  - Reloading the warning page warns again; going back to a lookalike entry that is no longer allowed warns again (Review Focus 2).
  - In incognito, "continue" allows the host for the incognito window only. The normal profile's pref does not contain it, and a new incognito window after the old one closed warns again (Review Focus 4).
- [ ] **Step 2: Run it.** `python3 tests/lookalike/lookalike_macos.py`. Expected: `PASS (n)` with every check listed. Exit 2 means the test could not run; it is not a pass.
- [ ] **Step 3: Run the other suites** to catch regressions: `tests/command_bar/command_bar_macos.py`, `tests/spaces/spaces_macos.py`, `tests/spaces/storage_macos.py`. Expected: all PASS.

### Task 7: No request before the choice (`tests/lookalike/no_network_macos.py`)

**Files:**
- Create: `tests/lookalike/no_network_macos.py` (modelled on `tests/command_bar/no_network_macos.py`: netlog, a main run and a control run that must fail)

- [ ] **Step 1: Write the test.**
  - Main run: open `http://xn--pple-43d.com/` from the command bar (type it, press Enter), wait 5 s, end the browser, and read the netlog. Expected: no `HOST_RESOLVER` job and no socket for `xn--pple-43d.com`. This also covers preconnect from the bar.
  - Control run: the same, but with mode `0` ("Nooit") set through the `prefs` capability. Expected: a DNS job for the host, so the main run's check is not vacuous.
- [ ] **Step 2: Run it.** Expected: main PASS, control FAIL as intended.

### Task 8: Patch, docs and hand-over

**Files:**
- Modify: `patches/browserlt/0016-lookalike-warning.patch` (final regeneration and header), `patches/series`, `docs/superpowers/specs/2026-12-01-cyrillic-lookalike-warning-design.md` (only to record deviations, such as the dictionary pref)
- Create: `<workspace>/owner-check.md` (Dutch, informal)

- [ ] **Step 1: Regenerate the patches.** Regenerate 0016 and any patch you touched from the tree. The header lists what the patch does and which upstream files it hooks. Every patch in `series` passes `patch -p1 -F0 -R --dry-run`.
- [ ] **Step 2: Final build and runs.**
  - `scripts/build-macos.sh`: expected "already in tree" for all patches, then `==> done`.
  - Run the unit tests and Tasks 6 and 7 again on this build.
- [ ] **Step 3: Owner checklist.** Write `owner-check.md` with what only the owner can judge:
  - how the warning page and the Settings block look;
  - VoiceOver on both;
  - a real link from Mail or Messages to a lookalike address (the owner sends it to themselves; the warning shows before anything loads, so no real site is contacted).
- [ ] **Step 4: Report.** Give the test totals, the build time, and what was not verified. Do not commit.
