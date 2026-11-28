# Phase 1a: Rebrand, Privacy Defaults and Block Lists Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make BrowserLT say "BrowserLT" everywhere a user reads it, keep extensions from contacting Google in the background, let a user load a full-size block list from a local file, and finish the phone-home gate the design asks for.

**Architecture:** Same patch-set model as phase 0: small patches in `patches/browserlt/`, listed in `patches/series`, applied by `scripts/build-macos.sh`. Interface strings are not patched by hand; a script rewrites the branded string files and their translations in the source tree, keeping the translations' message IDs in step so no language falls back to English. Everything is verified in the running app through chromedriver or the network log, because screenshots of the browser window are not available in this setup.

**Tech Stack:** C++ (Chromium 157.0.8103.78 via ungoogled-chromium-macos 157.0.8103.78-1.1), Python 3.13 (build venv `build/venv`), Chromium's grit, bash.

**Spec:** `docs/superpowers/specs/2026-11-27-browserlt-design.md` (sections 4, 6, 7). Phase 0 results: `docs/phase0/findings.md`.

**Phase 1 is split into four plans.** This is the first. The others are written when this one is done, because each needs the project owner to look at the browser window:

- 1b: sidebar look and Spaces (option 2 from `docs/phase0/spaces-cookies.md`: shared cookies, optional profile-bound Space; reversible if the owner chooses option 1).
- 1c: command bar.
- 1d: updater, signing, release pipeline, first public release.

## Global Constraints

- "No telemetry, crash upload, account or analytics code." (spec 6)
- "Automatic extension update checks contact Google in the background; they are off by default, with a manual "check for updates" button and an opt-in setting." (spec 6)
- Phone-home gate: "fresh install, no extensions, start, wait 10 minutes with no page open, open and close settings ... zero outbound requests other than the update check." (spec 7)
- "Keep patches shallow: new behaviour goes in our own files and directories; patches to Chromium files only add a hook that calls into them." (spec 5)
- C++ only for browser code; Python and bash for tooling. MPL-2.0 header on every new file.
- Product name exactly `BrowserLT`. Credit lines stay: "The Chromium Authors" and "the Chromium open source project" are not renamed.
- Never compile at default parallelism: `JOBS` 16 or lower, through `scripts/build-macos.sh` only (it carries the memory guard).
- Tests never run against `build/BrowserLT.app` (the owner's copy). Use `build/BrowserLT-test.app`, which `build-macos.sh` will produce alongside it (Task 1 Step 1).
- No list is bundled or downloaded without the project owner's OK (EasyList licence only partly verified).

## Review Focus

1. A language other than English shows English after the rename (message IDs out of step) — Task 1 checks Dutch and German at runtime.
2. A credit or legal line gets renamed ("The Chromium Authors", "made possible by the Chromium open source project") — Task 1 unit tests pin both.
3. Running the build twice changes the tree a second time or dies on the patch check — Task 1 Step 7 runs it twice.
4. An installed extension still triggers a background update request — Task 2 tests with a local extension whose update URL points at a local server.
5. A malformed or huge list file crashes the browser or silently blocks nothing — Task 3 tests an empty file, a non-list file and a full-size list.

---

### Task 1: Interface strings say BrowserLT

**Files:**
- Create: `scripts/rebrand_strings.py`
- Create: `tests/rebrand/test_rebrand_strings.py`
- Modify: `patches/browserlt/0001-branding.patch` (keep only the `BRANDING` hunk; the string hunks move to the script)
- Modify: `scripts/build-macos.sh` (run the script after the patch loop; also copy the app to `build/BrowserLT-test.app`)
- Modify: `docs/phase0/build-notes.md` (one section: how strings are rebranded)

**Interfaces:**
- Produces: `rebrand_text(text: str) -> str`; `message_ids(grd: pathlib.Path, grit_dir: pathlib.Path) -> list[tuple[str, str]]` (message name, grit message ID, in document order, including messages from `<part>` files and all `<if>` branches); `rewrite_xtb(xtb_text: str, id_map: dict[str, str]) -> str`; CLI `rebrand_strings.py <chromium src dir>` exits 0 and prints `changed=<n messages>` (0 on a second run).
- Files it rewrites: `chrome/app/chromium_strings.grd`, every `.grdp` it includes, `components/components_chromium_strings.grd`, and the `.xtb` translation files these list.

- [ ] **Step 1: Make `build-macos.sh` also copy the app to `build/BrowserLT-test.app`**, refusing (like the existing copy) if that path is running. All tests in this plan use it.

- [ ] **Step 2: Write the failing unit tests**

```python
def test_product_name_replaced():
    assert rebrand_text("Set Chromium as your default browser") == "Set BrowserLT as your default browser"

def test_credit_lines_kept():
    assert rebrand_text("Copyright 2026 The Chromium Authors") == "Copyright 2026 The Chromium Authors"
    s = 'made possible by the <ph name="BEGIN_LINK_CHROMIUM">&lt;a&gt;</ph>Chromium<ph name="END_LINK_CHROMIUM">&lt;/a&gt;</ph> open source project'
    assert rebrand_text(s) == s

def test_other_products_kept():
    assert rebrand_text("Chromium OS") == "Chromium OS"
    assert rebrand_text("ChromiumOS") == "ChromiumOS"

def test_inflected_forms_replaced():  # translations attach suffixes
    assert rebrand_text("Chromiumu") == "BrowserLTu"

def test_rewrite_xtb_moves_ids_and_text():
    xtb = '<translation id="111">Over Chromium</translation>\n<translation id="222">Ander</translation>'
    out = rewrite_xtb(xtb, {"111": "999"})
    assert '<translation id="999">Over BrowserLT</translation>' in out
    assert '<translation id="222">Ander</translation>' in out   # unmapped: untouched

def test_rewrite_xtb_leaves_unmapped_chromium_alone():
    xtb = '<translation id="333">Chromium</translation>'
    assert rewrite_xtb(xtb, {}) == xtb
```

- [ ] **Step 3: Run them to see them fail**

Run: `build/venv/bin/python -m pytest tests/rebrand -q`
Expected: FAIL (module not found).

- [ ] **Step 4: Implement `scripts/rebrand_strings.py`**

`rebrand_text`: one regex, `Chromium` not followed by ` Authors`, ` OS`, `OS`, ` open source`, ` Flex`, or `<ph name="END_LINK_CHROMIUM`. `message_ids`: import grit from `<src>/tools/grit` (`grit.grd_reader.Parse`), walk `root.Preorder()`, and for each `MessageNode` take `GetCliques()[0].GetMessage().GetId()`. `main`: compute IDs, rewrite the grd/grdp files with `rebrand_text`, compute IDs again, zip the two lists by position into `{old: new}` for the entries that changed (names must match pairwise, otherwise exit 2), then rewrite each `.xtb` listed in the grd's `<translations>`. Translated text for a mapped ID goes through `rebrand_text` too.

- [ ] **Step 5: Run the unit tests**

Run: `build/venv/bin/python -m pytest tests/rebrand -q`
Expected: 6 passed.

- [ ] **Step 6: Move 0001's string hunks out of the patch.** In the source tree, reverse the `chromium_strings.grd` and `settings_chromium_strings.grdp` hunks of 0001 (`patch -p1 -R` with a copy of the patch cut to those hunks), regenerate 0001 with only the `BRANDING` hunk, and confirm `patch -p1 -R -f -s --dry-run < patches/browserlt/0001-branding.patch` succeeds.

- [ ] **Step 7: Run the build twice**

Run: `JOBS=16 scripts/build-macos.sh` then run it again.
Expected: first run prints `changed=<n>` with n > 600 and ends with the app path; second run prints every patch as `already in tree`, `changed=0`, and ninja has nothing (or almost nothing) to do.

- [ ] **Step 8: Verify at runtime in three languages**

With chromedriver against `build/BrowserLT-test.app` and a fresh profile, start with `--lang=en-US`, `--lang=nl`, `--lang=de` in turn, open `chrome://settings/help` and read `document.title`.
Expected: contains `BrowserLT` in all three and is not the English text in `nl` and `de` (for `nl`, `Over BrowserLT`). Then list every `Chromium` left in the message text of the rewritten files in build-notes; each must be a credit line or another product.

- [ ] **Step 9: Commit**

```bash
git add scripts/rebrand_strings.py tests/rebrand patches/browserlt/0001-branding.patch scripts/build-macos.sh docs/phase0/build-notes.md
git commit -m "Rename Chromium to BrowserLT in every interface string and translation"
```

---

### Task 2: Extension update checks off by default

**Files:**
- Create: `patches/browserlt/0008-extension-updates-opt-in.patch` (a pref `browserlt.extensions.auto_update`, default false, registered in a new file `chrome/browser/browserlt/browserlt_prefs.{h,cc}`; the hook in the extension updater's scheduling code returns early when it is false; a manual update from `chrome://extensions` still works)
- Modify: `patches/series`
- Create: `tests/extensions/update_check_macos.py`

**Interfaces:**
- Produces: pref name `browserlt.extensions.auto_update` (bool, default false); `browserlt::RegisterProfilePrefs(user_prefs::PrefRegistrySyncable*)` in `chrome/browser/browserlt/browserlt_prefs.h`, called from `chrome/browser/prefs/browser_prefs.cc`. Later plans add more BrowserLT prefs to this file.
- Test CLI: `update_check_macos.py <app> <chromedriver>` prints `update_requests=<n>`; exit 0 when 0.

- [ ] **Step 1: Hook the automatic checks only.** `ExtensionUpdater::Start()` (`chrome/browser/extensions/updater/extension_updater.cc:222-238`) calls `CheckSoon()` at startup and `ScheduleNextCheck()` (every `kDefaultUpdateFrequency` = 5 hours, `extensions/common/constants.h:115`, set at `extension_service.cc:268`). The hook goes in `Start()`: when the pref is false, skip both. Do not switch off `autoupdate_enabled` in `chrome_extension_system.cc:231`: then the updater is never initialised and the manual "Update" button in `chrome://extensions` (which calls `CheckNow`) stops working. Check whether anything else calls `CheckSoon()` on its own (installs, the corrupted-extension reinstaller) and record what you find in the patch header. A change of the pref takes effect at the next start; say so in the header.

- [ ] **Step 2: Write the failing test.** The script packs a minimal unpacked extension whose `manifest.json` has `"update_url": "http://127.0.0.1:<port>/update.xml"`, serves that port locally and counts requests to it, installs it, waits 60 s. No switch is needed: the unpatched updater checks at startup (`CheckSoon()` in `Start()`). Unpacked extensions (`--load-extension`) are never auto-updated, so the extension must be a packed `.crx` installed into the test profile; find a way that needs no store and no admin rights (for example an `External Extensions` JSON file in the user data directory, or a first run that installs it and a second run that measures), and make the first run's install request not count. The test must show at least one update request on the unpatched build, or it proves nothing.

Run: `build/venv/bin/python tests/extensions/update_check_macos.py build/BrowserLT-test.app <chromedriver>`
Expected before the patch: `update_requests=` 1 or more, exit 1.

- [ ] **Step 3: Implement the pref and the hook** (0008), rebuild with `scripts/build-macos.sh`.

- [ ] **Step 4: Run the test**

Expected: `update_requests=0`, exit 0. Then set the pref to true in the profile's `Preferences` before launch and run again: expected 1 or more (the opt-in works).

- [ ] **Step 5: Commit**

```bash
git add patches/browserlt/0008-extension-updates-opt-in.patch patches/series tests/extensions
git commit -m "Stop background extension update checks unless the user opts in"
```

---

### Task 3: Load a block list from a local file

**Files:**
- Create: `scripts/install-blocklist.py`
- Create: `tests/adblock/test_install_blocklist.py`
- Modify: `docs/phase0/ad-blocking.md` (full-size measurement)

**Interfaces:**
- Consumes: the ruleset layout proven in `tests/adblock/proof_macos.py` (`<profile>/Subresource Filter/Unindexed Rules/<version>/` with `Filtering Rules`, `LICENSE`, `manifest.json` `{"manifest_version": 2, "name": "Subresource Filter Rules", "version": <version>, "ruleset_format": 1}`) and the built `ruleset_converter`.
- Produces: CLI `install-blocklist.py --profile <dir> --converter <path> <list.txt>...`; prints `rules_version=<v> bytes=<size>`; exit 0 on success, 2 on bad input with a one-line reason. Version is `9.<yyyymmdd>.<hhmm>` so a newer install always wins.

- [ ] **Step 1: Write the failing tests**: `test_empty_list_rejected` (exit 2, "no rules"), `test_not_a_list_rejected` (a PNG file, exit 2), `test_installs_layout` (three-line list → the four files exist, manifest version matches the printed one), `test_newer_version_wins` (two installs, second version sorts higher).

- [ ] **Step 2: Run them to see them fail**, then implement, then run them to pass.

- [ ] **Step 3: Full-size measurement — needs the project owner's OK to download EasyList and EasyPrivacy for a local test (not bundled).** With the OK: install both into a fresh test profile, start `build/BrowserLT-test.app`, record time until `Ruleset Data` appears, its size, and `tests/memory/measure.py` total against a run without a list. Then run `tests/adblock/proof_macos.py` style check on one real ad host from the list. Without the OK: skip and leave the item open.

- [ ] **Step 4: Commit**

```bash
git add scripts/install-blocklist.py tests/adblock/test_install_blocklist.py docs/phase0/ad-blocking.md
git commit -m "Add a tool to install a local block list and record full-size list costs"
```

---

### Task 4: Complete the phone-home gate

**Files:**
- Modify: `tests/phone_home/run-macos.sh`
- Modify: `docs/phase0/phone-home.md`

**Interfaces:**
- Produces: `run-macos.sh <app> [seconds] [--settings] [extra args]`. `--settings` opens `chrome://settings/` at the start and `chrome://settings/privacy` halfway, through the browser's own command line (`open -a` is not used: it would reuse a running copy). Optional `CAPTURE=1` (run by the owner with sudo) adds a `tcpdump` capture of the whole test and fails on any packet to a non-loopback address.

- [ ] **Step 1: Add `--settings`** and run it on `build/BrowserLT-test.app` for 600 s.
Expected: PASS, or a list of requests to turn into patches (each its own `patches/browserlt/00NN-*.patch` and a re-run).

- [ ] **Step 2: Add `CAPTURE=1`**; check it fails on the positive control (`https://example.com` start page) by asking the owner to run it once with sudo. The owner runs the 600 s capture run.

- [ ] **Step 3: Commit**

```bash
git add tests/phone_home/run-macos.sh docs/phase0/phone-home.md
git commit -m "Cover the settings step and an optional packet capture in the phone-home gate"
```

---

### Task 5 (project owner): Chrome memory comparison

Close Google Chrome for 25 minutes, then run `build/venv/bin/python tests/memory/measure.py "/Applications/Google Chrome.app" --idle 1200` and the same for `build/BrowserLT-test.app`. Record both in `docs/phase0/memory-baseline.md` and fix the memory target.

## Out of scope for this plan

Sidebar look, Spaces, command bar (plans 1b, 1c: need the owner to look at the window), updater and release (1d), other platforms (issue 2).
