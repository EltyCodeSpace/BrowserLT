# Chrome Web Store Installs and Import from Dia Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** "Add to Chrome" on the Chrome Web Store installs extensions, and Settings › Import bookmarks and settings imports history, bookmarks and an extension list from each Dia profile.

**Architecture:** Two patches at the end of `patches/series`. `0018-webstore-install.patch` puts the real store addresses back where the install needs them (ungoogled's domain substitution rewrote them). `0019-import-from-dia.patch` adds a Dia importer to Chromium's import framework next to Safari and Firefox, running in the utility process.

**Tech Stack:** Chromium 157 (ungoogled-chromium-macos), C++, extension API feature JSON, Chromium importer framework, Python 3 + chromedriver tests.

**Spec:** `docs/superpowers/specs/2026-12-03-webstore-and-dia-import-design.md`

## Global Constraints

- Source tree: `third_party/ungoogled-chromium-macos/build/src` (not in git, already domain-substituted when LT patches apply). Every change lands in a patch under `patches/browserlt/`; each patch must pass `patch -p1 -F0 -R --dry-run` against the built tree on its own. Each patch starts with the MPL header and a comment block in the style of 0008/0016 (what changes, why, what was tested).
- Build only with `JOBS=12 scripts/build-macos.sh` (JOBS ≤ 16). Never call ninja, autoninja or gn directly. Do not bypass `check-prereqs.sh`. If the owner's LT Browser runs, the script compiles and signs, then refuses the copy into `build/` (exit 1): test `out/Default/LT Browser.app` then.
- Tests: temporary `--user-data-dir`, `--use-mock-keychain --no-first-run`. Stop a test browser only with `pkill -f "user-data-dir=<temp path>"`. Never touch the owner's LT profile `~/Library/Application Support/BrowserLT`. **Never read the owner's Dia data** (`~/Library/Application Support/Dia`): tests use a made-up Dia profile in a temp folder. Never quit or kill the owner's apps (Dia, Chrome, LT). No screenshots or screen capture, no osascript, no `defaults write`.
- No request to Google that the user did not cause. Leave substituted: the store API URL (`kChromeWebstoreApiURL`, used by `cws_info_service`) and every Google address not named in Task 1. Do not touch ungoogled's update cuts or patch 0008.
- Tests that reach Google (a live store install) are opt-in behind a `--live` flag and are not run without the owner's OK. Default runs make no Google request.
- Code and commits in English. No commits unless the owner asks.

## Review Focus

1. **Background requests.** Restoring the update URL could make content verification or update code reach `clients2.google.com` for an installed store extension. A fresh profile, and a profile with an installed extension left idle, must send no Google request (Task 1 test).
2. **Extensions on the store page.** With the store origin real again, Chromium's restriction (`PermissionsData::IsRestrictedUrl` / `IsWebstoreOrigin`) must stop content scripts there (Task 1 test).
3. **Dia running.** Dia holds `History` open while it runs. The importer copies the file first, so the import works and Dia's file is untouched (Task 2 test checks the source file's bytes and mtime are unchanged).
4. **Strange Dia data.** A profile with no `History`, no `Bookmarks`, an extension with a `__MSG_…__` name, or a Local State without names must import what exists and not crash (Task 2 test).
5. **Profile names.** Each Dia profile shows as "Dia — <name from Local State>", in the order Local State lists them; a profile without a name falls back to its folder name (Task 2 test).

---

### Task 1: Chrome Web Store installs (patch 0018)

**Files (in src, captured into the new patch):**
- `extensions/common/extension_urls.cc`: `kChromeWebstoreBaseURL` → `https://chrome.google.com/webstore`, `kNewChromeWebstoreBaseURL` → `https://chromewebstore.google.com/`, the CRX update URL → `https://clients2.google.com/service/update2/crx`. `kChromeWebstoreApiURL` stays substituted.
- `extensions/common/api/_api_features.json`: the two `"matches": ["https://chromewebstore.9oo91e.qjz9zk/*"]` (the `management` web_page entry and `webstorePrivate`) → `https://chromewebstore.google.com/*`. Check `chrome/common/extensions/api/_api_features.json` and other feature files for further store matches the install needs, and list in the patch header what was changed and what was left.
- `chrome/browser/extensions/chrome_content_browser_client_extensions_part.cc`: restore the dedicated process for the store origins that `disable-webstore-urls.patch` removed.
- Create: `patches/browserlt/0018-webstore-install.patch`; append to `patches/series`.
- Test: `tests/extensions/webstore_install_macos.py`

- [ ] **Step 1: Write the test** (harness like `tests/lookalike/lookalike_macos.py`: `Checks`, temp profile, exit 0 pass / 1 fail / 2 could not run, `LT_APP` / `LT_CHROMEDRIVER`).
  - Default mode, no Google request: start a fresh profile with a net log (reuse `tests/phone_home/netlog_requests.py`), wait 60 s, then install an unpacked test extension (made by the test, content script on `<all_urls>` that sets `document.documentElement.dataset.ltProbe`) via `--load-extension`, wait 60 s more; check the net log has no request to any Google host.
  - Default mode, store protections without network: check that the browser treats `https://chromewebstore.google.com/` as the store, using something observable offline. The implementer picks the check and says why it is sound; for example an interception page served for that URL through `--host-resolver-rules` to a local server, where the probe extension's content script must not run and `chrome.webstorePrivate` must be defined, while on another local host the content script runs and `chrome.webstorePrivate` is undefined.
  - `--live` mode (not run without the owner's OK): open the store detail page of uBlock Origin Lite (`https://chromewebstore.google.com/detail/ddkjiahejlhfcafbddmgiahcphecmpfh`), check `chrome.webstorePrivate` exists, start the install the way the page does, confirm the dialog if the build offers a test-only auto-confirm path (if none, report that the owner clicks "Add extension" once), then check `chrome://extensions` lists the extension.
- [ ] **Step 2: Run it against the current build.** Expected: exit 1 on the store checks (`chrome.webstorePrivate` undefined on the store origin).
- [ ] **Step 3: Save pristine copies in the workspace, then edit src** as listed under Files.
- [ ] **Step 4: Generate the patch** from the pristine copies (`diff -u`, `a/` `b/` paths), header in the style of 0008, append to `patches/series`, check `patch -p1 -F0 -R --dry-run` exits 0.
- [ ] **Step 5: Build.** Expected: exit 0, or exit 1 only at the copy into `build/`.
- [ ] **Step 6: Run the test (default mode).** Expected: exit 0.
- [ ] **Step 7: Run `tests/extensions/update_check_macos.py`, `tests/phone_home/run-macos.sh` (or the parts of it that run without screen access) and `tests/lookalike/no_network_macos.py`.** Expected: unchanged results (no Google request).

### Task 2: Import from Dia (patch 0019)

**Files (in src, captured into the new patch):**
- `components/user_data_importer/common/importer_type.h`: add `TYPE_DIA = 7`.
- `chrome/browser/importer/importer_list.cc`: `DetectDiaProfiles` on macOS, called after Safari and Firefox. Reads `<Dia user data>/Local State` (`profile.info_cache`, in the order of `profile.profiles_order` when present) and adds one `SourceProfile` per profile folder that exists: `importer_name` "Dia — <name>" (folder name when there is no name), `importer_type` `TYPE_DIA`, `source_path` the profile folder, `services_supported` `HISTORY | FAVORITES`. The Dia user data folder is `~/Library/Application Support/Dia/User Data`, or the path given by the switch `--browserlt-dia-user-data-dir` (tests only; document it in the header).
- New `chrome/utility/importer/dia_importer.{h,cc}` and wiring where Safari/Firefox are created (`importer_creator` or its equivalent in this tree):
  - History: copy `History` to a temp file, open it read-only with `sql::Database`, read `urls` rows with `hidden = 0` (url, title, visit_count, typed_count, last_visit_time), hand them to the bridge as `ImporterURLRow`s with source `VISIT_SOURCE_DIA_IMPORTED` if the enum needs a value (or the closest existing import source; say which), delete the temp copy.
  - Bookmarks: parse `Bookmarks` JSON (`roots.bookmark_bar`, `roots.other`, `roots.synced`), keep folder paths, hand to the bridge like the Firefox importer does.
  - Extensions: for each folder in `Extensions/` (32 a–p characters), take the highest version subfolder's `manifest.json` `name` (fall back to the ID for `__MSG_…__` or missing names) and add a bookmark in a folder "Extensions from Dia" pointing to `https://chromewebstore.google.com/detail/<id>`. Skip IDs of Chromium component extensions if any are present.
  - Missing files are skipped, not errors.
- Strings: `IDS_IMPORT_FROM_DIA` ("Dia — $1", translateable="false" if the name format allows, else English + Dutch `.xtb` as in 0017) and the folder name "Extensions from Dia" / Dutch "Extensies uit Dia" (computed message IDs with grit, as in 0017).
- Create: `patches/browserlt/0019-import-from-dia.patch`; append to `patches/series`.
- Test: `tests/import/dia_import_macos.py`, fixture builder in the same folder.

- [ ] **Step 1: Write the fixture builder and test.** The fixture (built fresh in a temp folder each run) has a `Local State` with three profiles in a given order (`Default` "Work", `Profile 2` "Personal", `Profile 3` without a name), a `History` built with Python's `sqlite3` using Chromium's `urls` columns (include one `hidden = 1` row), a `Bookmarks` JSON with a nested folder, and `Extensions/` with two extensions (one plain name, one `__MSG_appName__`). `Profile 3` has no `History` and no `Bookmarks`. The test starts LT with `--browserlt-dia-user-data-dir=<fixture>`, opens `chrome://settings/importData`, and through the page checks the list order and names ("Dia — Work", "Dia — Personal", "Dia — Profile 3"), imports "Dia — Work" with history and bookmarks, then checks:
  - history (read through `chrome://history` or the history API from a page that has it) holds the visible rows with their titles and not the hidden one;
  - bookmarks hold the nested folder and "Extensions from Dia" with two store links, the `__MSG_` one named by its ID;
  - the fixture's `History` file has the same bytes and mtime as before;
  - importing "Dia — Profile 3" finishes without a crash and adds nothing.
  Dutch run (`-AppleLanguages "(nl)"`): the folder is named "Extensies uit Dia".
- [ ] **Step 2: Run it against the current build.** Expected: exit 1 (no Dia entry).
- [ ] **Step 3: Save pristine copies, then write the importer and wiring in src.**
- [ ] **Step 4: Generate the patch**, header, series, `-R --dry-run` check (0019 and every earlier patch).
- [ ] **Step 5: Build.** Expected as in Task 1.
- [ ] **Step 6: Run the test, English and Dutch.** Expected: exit 0.
- [ ] **Step 7: Run `tests/rebrand/test_rebrand_strings.py` and `tests/extensions/webstore_install_macos.py` (default mode).** Expected: pass.
