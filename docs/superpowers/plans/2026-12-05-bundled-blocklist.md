# Ship the block list with the browser: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every build of LT Browser carries EasyList and EasyPrivacy, converted, inside the app, so every profile blocks ads and trackers from its next start without manual steps.

**Architecture:** A new build step, `scripts/bundle-blocklist.py`, downloads both lists into a cache under `build/`, converts them with Chromium's `ruleset_converter` (reusing `scripts/install-blocklist.py`'s code) and writes `Filtering Rules`, `LICENSE` and `manifest.json` into the framework's `Libraries/Subresource Filter/Unindexed Rules/`, Chromium's preinstalled-component path. `scripts/build-macos.sh` runs it before signing. The browser's existing subresource-filter component installer picks the bundled copy up at startup, so no C++ patch is needed. A spike on 2026-12-05 proved it: three files from `install-blocklist.py` copied into a scratch copy of `build/LT Browser-test.app` at that path, the app re-signed ad hoc (`codesign --verify --deep --strict` passed), and a fresh headless profile had `subresource_filter.ruleset_version.content` = the bundled version in Local State after 12 s, with the index under `<profile>/Subresource Filter/Indexed Rules/`. The shipped `Libraries/IwaKeyDistribution/` (a `manifest.json` next to its data file) uses the same layout.

**Tech Stack:** Python 3 (stdlib only: `urllib.request`, `unittest`), bash, Chromium 157 `ruleset_converter`, chromedriver + CDP for the browser tests.

**Spec:** `docs/superpowers/specs/2026-12-05-bundled-blocklist-design.md`

## Global Constraints

- Lists: EasyList `https://easylist.to/easylist/easylist.txt` and EasyPrivacy `https://easylist.to/easylist/easyprivacy.txt`. No others.
- Cache: `build/blocklist-cache/easylist.txt` and `build/blocklist-cache/easyprivacy.txt`. `build/` is not in git; lists are never committed.
- Bundled files, exact names: `Filtering Rules`, `LICENSE`, `manifest.json`, directly in `<App>.app/Contents/Frameworks/<Product> Framework.framework/Versions/<version>/Libraries/Subresource Filter/Unindexed Rules/` (no version subfolder).
- `manifest.json`: `{"manifest_version": 2, "name": "Subresource Filter Rules", "version": <v>, "ruleset_format": 1}`.
- Version: `9.<yyyymmdd>.<hhmm>` of the build's local time, the scheme `install-blocklist.py` already uses, so a newer build or a newer manual install wins.
- Download fails for a list: use that list's cached copy and print `warning: <list> download failed (<reason>); using cached copy from <date>`. No cached copy: exit 2 with `error: <list> download failed (<reason>) and no cached copy`; the build stops.
- The browser itself makes no new network request (the phone-home test stays clean). The browser never downloads lists.
- Request-only blocking; no cosmetic rules. No per-site exceptions or switch (issue #17). No change to the licence question (issue #20).
- Settings › LT Browser reads "Ads and trackers are blocked on all sites" in a normal profile.
- `THIRD_PARTY_NOTICES.md` names EasyList and EasyPrivacy, their licence and the attribution "The EasyList authors (https://easylist.to/)".
- Builds: only `JOBS=12 scripts/build-macos.sh`, in the background (about 1 h incremental). Never run ninja, autoninja or gn directly; never bypass `check-prereqs.sh`. A build replaces `build/LT Browser.app` and `build/LT Browser-test.app`; it stops by itself if the owner's app is running. Tell the owner before starting one.
- Tests: headless by default (`tests/lt_test_env.py`); never set `LT_TEST_WINDOW=1`. Temporary `--user-data-dir` with `--use-mock-keychain --no-first-run`. Stop test browsers only with `pkill -f "user-data-dir=<temp path>"`. Run browser tests against `build/LT Browser-test.app`.
- Never touch the owner's apps or `~/Library/Application Support/BrowserLT`. No screenshots or screen capture of any kind.
- Unit tests make no network request: the downloader takes its URLs as parameters and tests pass `file://` or a local `http.server`.
- Commit only when the owner asks; then stage specific files (include this plan and the spec, both untracked now), trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. No push without the owner's OK.

## Review Focus

1. **easylist.to answers with an HTML error page, a near-empty file or a cut-off file (HTTP 200).** Expected: not saved over the cache; treated as a failed download. A cut-off file is caught by size: a download under half the cached copy's size is rejected. Tests: `test_bad_download_keeps_cache`, `test_much_smaller_download_keeps_cache` (Task 1).
2. **The build fails halfway through writing the cache or the bundle.** Expected: the cache file is either the old or the new complete list (write to a temp file, then rename). Test: `test_bad_download_keeps_cache` checks the old bytes are intact.
3. **The bundled files break the app signature.** Expected: `codesign --verify --deep --strict` still passes (the build already checks it; `Libraries/IwaKeyDistribution` is precedent for data files there). Checked in Task 2 Step 2 on the real build.
4. **An existing profile that already indexed an older list (hand-installed with install-blocklist.py).** Expected: at its next start it indexes the newer bundled version. Test: the existing-profile check in `bundled_macos.py` (Task 2).
5. **The bundled list is loaded but the component updater then tries to update it over the network.** Expected: no new request. Test: the phone-home run in Task 2 Step 6.

---

### Task 1: Build step that fetches, caches, converts and bundles the lists

**Files:**
- Modify: `scripts/install-blocklist.py` (factor the conversion out of `install()`)
- Create: `scripts/bundle-blocklist.py`
- Modify: `scripts/build-macos.sh` (the `NINJA_MATCH=` line and the `ninja -j` line; the call goes right before the line `sign_app "$app"` that follows `sign_app() { ... }`)
- Test: `tests/adblock/test_bundle_blocklist.py` (new), `tests/adblock/test_install_blocklist.py` (must still pass unchanged)

**Interfaces:**
- Produces, in `install-blocklist.py`: `write_ruleset(dest: pathlib.Path, converter: pathlib.Path, lists: list[tuple[pathlib.Path, str]], version: str) -> int` writes the three files into the existing directory `dest` and returns the size of `Filtering Rules`; raises `BadInput` as `install()` does today. `install()` calls it; its behaviour and output do not change.
- Produces, in `bundle-blocklist.py` (loaded by tests with `importlib`, like `test_install_blocklist.py` does):
  - `LISTS = [("easylist", "https://easylist.to/easylist/easylist.txt"), ("easyprivacy", "https://easylist.to/easylist/easyprivacy.txt")]`
  - `looks_like_list(text: str) -> bool`: true when the first non-empty line starts with `[Adblock` and there are at least 1000 rule lines (non-empty, not starting with `!` or `[`).
  - `refresh(name: str, url: str, cache: pathlib.Path, timeout: float = 60) -> tuple[pathlib.Path, bool]`: downloads to `cache/<name>.txt` via a temp file + rename when the download succeeds, `looks_like_list`, and is at least half the size of the cached copy (if any); returns `(path, fresh)`. On failure falls back to the cached file (`fresh=False`, warning on stderr); with no cached file raises `BadInput`.
  - `framework_libraries(app: pathlib.Path) -> pathlib.Path`: the one real `Contents/Frameworks/*Framework.framework/Versions/<v>/Libraries` (not via the `Current` symlink); `BadInput` if there is not exactly one.
  - `bundle(app, converter, cache, now=None, lists=LISTS) -> tuple[str, int]`: refreshes each list, clears and recreates `<Libraries>/Subresource Filter/Unindexed Rules/`, calls `write_ruleset`, returns `(version, size)`.
  - CLI: `bundle-blocklist.py --app <App.app> --converter <path> --cache <dir>`; prints `rules_version=<v> bytes=<size>`; exit 0, or 2 with `error: ...` on stderr.
- Consumes: `ruleset_converter` at `$SRC/out/Default/ruleset_converter`.

- [ ] **Step 1: Write the failing tests** in `tests/adblock/test_bundle_blocklist.py` (unittest; converter from `BROWSERLT_RULESET_CONVERTER` or `out/Default/ruleset_converter`, skip if absent, as in `test_install_blocklist.py`). Serve fixture lists from a `tempfile` dir with `http.server` on 127.0.0.1 in a thread; a fixture list is `[Adblock Plus 2.0]`, `! Title: Fixture`, then 1000+ rules like `||ads<n>.example^`.
  - `test_fresh_download_is_cached`: `refresh` against the local URL → `(cache/"easylist.txt", True)`, file bytes equal the served bytes, no other files left in `cache`.
  - `test_failed_download_uses_cache`: cache holds a valid list; URL points at a closed port → `fresh is False`, same path, bytes unchanged, stderr contains `using cached copy`.
  - `test_no_cache_and_no_download_fails`: empty cache, closed port → raises `BadInput` with `no cached copy` in the message.
  - `test_bad_download_keeps_cache`: server returns `<html>error</html>` with 200 → cache bytes unchanged, `fresh is False`; same for a list with only 10 rules.
  - `test_much_smaller_download_keeps_cache`: cache holds a 4000-rule list; server returns a valid 1500-rule list → cache unchanged, `fresh is False`, stderr names the size drop.
  - `test_bundle_writes_three_files`: fake app tree `X.app/Contents/Frameworks/X Framework.framework/Versions/1.2.3/Libraries/` plus a `Current -> 1.2.3` symlink; `bundle(app, converter, cache, now=datetime(2026,12,5,9,7), lists=<local urls>)` → returns `("9.20261205.0907", size>0)`; `Unindexed Rules/` holds exactly `Filtering Rules`, `LICENSE`, `manifest.json`; manifest equals the Global Constraints dict with that version; `LICENSE` contains `! Title: Fixture`.
  - `test_bundle_replaces_old_files`: a stale `Unindexed Rules/old.txt` is gone after `bundle`.
  - `test_cli_exit_codes`: CLI with a missing `--app` path → exit 2, stderr starts with `error:`.

- [ ] **Step 2: Run them to verify they fail**
  Run: `python3 -m unittest tests/adblock/test_bundle_blocklist.py -v`
  Expected: errors, `scripts/bundle-blocklist.py` not found.

- [ ] **Step 3: Factor `write_ruleset` out of `install()`** in `scripts/install-blocklist.py` (signature above). Run `python3 -m unittest tests/adblock/test_install_blocklist.py -v`: all pass, unchanged.

- [ ] **Step 4: Implement `scripts/bundle-blocklist.py`** with the interfaces above. Version: `f"9.{now:%Y%m%d}.{now:%H%M}"` (no profile to compare against, so `next_version` is not used). Docstring in the style of `install-blocklist.py`: what it writes where, the cache, the fallback, usage.

- [ ] **Step 5: Run the tests to verify they pass**
  Run: `python3 -m unittest tests/adblock/test_bundle_blocklist.py tests/adblock/test_install_blocklist.py -v`
  Expected: all pass, no warnings other than the expected `using cached copy` line captured by the test.

- [ ] **Step 6: Wire it into `scripts/build-macos.sh`**
  - Add `ruleset_converter` to both the `NINJA_MATCH` string and the ninja command (`chrome chromedriver` → `chrome chromedriver ruleset_converter` in both).
  - Just before `sign_app "$app"`: `say "bundling the block list"` then `python3 "$ROOT/scripts/bundle-blocklist.py" --app "$app" --converter "$SRC/out/Default/ruleset_converter" --cache "$ROOT/build/blocklist-cache" || die "could not bundle the block list"`.
  - Check: `bash -n scripts/build-macos.sh` exits 0.

- [ ] **Step 7: Dry run on a copy of the current test app (no build, no browser)**
  Copy `build/LT Browser-test.app` to the scratch dir, run the CLI on it with the real converter and `--cache build/blocklist-cache` (this is the one real download from easylist.to the design allows), then `codesign --force --deep --sign - <copy>` and `codesign --verify --deep --strict <copy>`.
  Expected: `rules_version=9.<today>.<hhmm> bytes=<several MB>`; verify exits 0. (The offline fallback is covered by the unit tests.) Delete the copy afterwards.

- [ ] **Step 8: Commit** (only when the owner asks)
  ```bash
  git add scripts/install-blocklist.py scripts/bundle-blocklist.py scripts/build-macos.sh tests/adblock/test_bundle_blocklist.py
  git commit -m "Bundle EasyList and EasyPrivacy into the app at build time"
  ```
  Message body: why (blocking only worked after a manual install), the cache fallback, that the browser itself fetches nothing.

---

### Task 2: The browser blocks with the bundled list

**Files:**
- Create: `tests/adblock/bundled_macos.py`
- Modify: `tests/settings/lt_section_macos.py` (default state is now "blocked"; no-list state via `--disable-component-update`)
- Modify: `THIRD_PARTY_NOTICES.md` (EasyList/EasyPrivacy rows, lines 16–17: say they ship inside the app)
- Modify: `docs/phase0/ad-blocking.md` ("Patch (b)": the preinstalled path is used, with the evidence)

**Interfaces:**
- Consumes: the built app with `Unindexed Rules/` from Task 1; `tests/lt_test_env.py` (`extra_browser_args()`, `start_page_args()`); `ltAdBlockListInstalled` from patch 0021 drives the Settings line.
- Produces: `bundled_macos.py <app> <chromedriver>`; exit 0 and last line `PASS` on success.

- [ ] **Step 1: Write the test `tests/adblock/bundled_macos.py`** following `tests/adblock/proof_macos.py` (chromedriver, temporary profile, headless via `lt_test_env`, CDP). Fresh profile, no install-blocklist. Checks:
  - Within 60 s of start, `Local State` under the profile has `subresource_filter.ruleset_version.content` equal to the bundled `manifest.json` version (read the manifest from the app).
  - A local `http.server` page loads `<img src="http://<host>/pixel.gif">`, where `<host>` is the first plain `||<domain>^` rule (no `$` options) in `build/blocklist-cache/easylist.txt`, mapped with `--host-resolver-rules="MAP <host> 127.0.0.1:<port>"`. Pass: the server log has no request for `/pixel.gif` from that host and the image's `naturalWidth == 0`, while a control image from `127.0.0.1` itself is requested and loads.
  - `chrome://settings/ltBrowser` shows "Ads and trackers are blocked on all sites" (read via the shadow DOM as `lt_section_macos.py` does).
  - Existing profile: a second fresh profile is first given an older list with `install-blocklist.py`'s `install(profile, converter, [fixture], now=datetime(2026,1,1,0,0))` (version `9.20260101.0000`) and started once until Local State shows that version; stopped, started again: Local State now shows the bundled version.

- [ ] **Step 2: Build (owner informed first)**
  Tell the owner: a build is starting and will replace both apps if theirs is not running. Run `JOBS=12 scripts/build-macos.sh` in the background; wait for `done`. Check the log for `bundling the block list` and `rules_version=`, and that the signature step passed.

- [ ] **Step 3: Run the test**
  Run: `python3 -u tests/adblock/bundled_macos.py "build/LT Browser-test.app" third_party/ungoogled-chromium-macos/build/src/out/Default/chromedriver`
  Expected: `PASS`.
  If it fails: superpowers:systematic-debugging. The spike already showed indexing works, so suspect the test (host choice, resolver rules) or the build step before the browser.

- [ ] **Step 4: Update `tests/settings/lt_section_macos.py`**
  The default run now expects "Ads and trackers are blocked on all sites". The no-list run passes `--disable-component-update` with a fresh profile and expects today's no-list text (keep its exact string as it is in the test). The run that installs via `install-blocklist.py` stays.
  Run: `python3 -u tests/settings/lt_section_macos.py` (same arguments as today). Expected: all checks pass, en and nl.

- [ ] **Step 5: Run the existing ad-block proof** `tests/adblock/proof_macos.py` in mode `plain` and `test_install_blocklist.py`; both still pass (a manual install with a later version still wins).

- [ ] **Step 6: Phone-home test**
  Run: `tests/phone_home/run-macos.sh "build/LT Browser-test.app"` (default 600 s, headless, no `--settings`). Expected: `PASS: no requests in the network log and no sockets in 600s`, as in the last run of this mode (`build/phone-home-run6-strict.txt`). Save the output as `build/phone-home-run8-bundled.txt`.

- [ ] **Step 6b: The rest of the headless suite** now runs against an app that blocks by default. Run once each, with their usual arguments: `tests/command_bar/no_network_macos.py`, `tests/lookalike/no_network_macos.py`, `tests/lookalike/lookalike_macos.py`, `tests/sleeping/settings_labels_macos.py`, `tests/spaces/spaces_macos.py`, `tests/spaces/storage_macos.py`, `tests/extensions/update_check_macos.py`. Expected: all pass. Not run: `tests/spaces/sleeping_macos.py` (16 min), `tests/extensions/webstore_install_macos.py` and `tests/import/dia_import_macos.py` unless their offline modes exist; say so in the report.

- [ ] **Step 7: Notices and docs**
  - `THIRD_PARTY_NOTICES.md`: EasyList/EasyPrivacy rows say the lists are converted and shipped inside the app, refreshed at each build; licence and attribution "The EasyList authors (https://easylist.to/)" stay.
  - `docs/phase0/ad-blocking.md` "Patch (b)": the preinstalled-component path is used, no patch; point at `tests/adblock/bundled_macos.py`.

- [ ] **Step 8: Commit** (only when the owner asks)
  ```bash
  git add tests/adblock/bundled_macos.py tests/settings/lt_section_macos.py THIRD_PARTY_NOTICES.md docs/phase0/ad-blocking.md
  git commit -m "Block ads with the bundled list in every profile"
  ```
