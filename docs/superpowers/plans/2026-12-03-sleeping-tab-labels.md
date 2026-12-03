# Sleeping Tab Labels Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Settings › Performance shows Memory Saver's three levels by their idle time (6 hours, 4 hours, 15 minutes, the last recommended), says which tabs stay active, and a test proves a sleeping tab keeps its title, icon and scroll position (issue #16).

**Architecture:** New patch `patches/browserlt/0017-sleeping-tab-labels.patch`, last in `patches/series`. It changes six English messages in `chrome/app/settings_strings.grdp`, adds one message and one line on the Memory page, and adds the Dutch translations to `chrome/app/resources/generated_resources_nl.xtb` under the new message IDs. The Spaces debug page (created by 0010) gains `title` and `favicon_url` per tab, so a test can read a sleeping tab. Two chromedriver tests in `tests/sleeping/`.

**Tech Stack:** Chromium 157 (ungoogled-chromium-macos), grit strings and `.xtb`, Lit settings page, Python 3 + chromedriver tests.

**Spec:** `docs/superpowers/specs/2026-12-03-sleeping-tab-labels-design.md`

## Global Constraints

- Source tree: `third_party/ungoogled-chromium-macos/build/src` (not in git). Every change lands in a patch under `patches/browserlt/`; each patch must pass `patch -p1 -F0 -R --dry-run` against the built tree on its own.
- Build only with `JOBS=12 scripts/build-macos.sh` (JOBS ≤ 16). Never call ninja directly. Do not bypass `check-prereqs.sh`. While the owner's LT Browser runs, the script compiles and signs, then refuses the copy into `build/` (exit 1): test `out/Default/LT Browser.app` then.
- Tests: temporary `--user-data-dir`, `--use-mock-keychain --no-first-run`. Stop a test browser only with `pkill -f "user-data-dir=<temp path>"`. Never touch the owner's profile `~/Library/Application Support/BrowserLT`, never quit or kill the owner's apps, no screenshots or screen capture, no osascript, no `defaults write`. Dutch: per-process `-AppleLanguages "(nl)"` (opens a harmless stray `http://(nl)/` tab).
- Times and rules do not change: 6 h / 4 h / 15 min (memory_saver_mode_policy.cc, 0003), default level Maximum, Chromium's discard rules as they are.
- Copy, exact (English / Dutch):
  - Conservative label: `After 6 hours` / `Na 6 uur`
  - Medium label: `After 4 hours` / `Na 4 uur`
  - Aggressive label: `After 15 minutes (recommended)` / `Na 15 minuten (aanbevolen)`
  - Conservative text: `Tabs you haven't used for 6 hours become inactive.` / `Tabbladen die je 6 uur niet gebruikt, worden inactief.`
  - Medium text: `Tabs you haven't used for 4 hours become inactive.` / `Tabbladen die je 4 uur niet gebruikt, worden inactief.`
  - Aggressive text: `Tabs you haven't used for 15 minutes become inactive.` / `Tabbladen die je 15 minuten niet gebruikt, worden inactief.`
  - Exempt line: `Pinned tabs in the Space you're using, tabs playing sound and tabs that update in the background, such as mail and chat, stay active. So do tabs you go back to often.` / `Vastgezette tabbladen in de Space die je gebruikt, tabbladen die geluid afspelen en tabbladen die op de achtergrond bijwerken, zoals mail en chat, blijven actief. Net als tabbladen waar je vaak naar teruggaat.`
- Code and commits in English. No commits unless the owner asks.

## Review Focus

1. **Dutch falls back to English.** A wrong message ID in the `.xtb` shows English in a Dutch browser. The Dutch run of Task 1's test must read every Dutch string from the page.
2. **The exempt line only shows while Memory Saver is on** (it sits in the collapse with the options). Task 1's test checks it is visible with the default (on) and hidden after the toggle goes off.
3. **Screen readers.** The radio group's labels are the new texts; the exempt line is plain text in the page flow, not inside a radio button (Task 1's test checks it is not a child of `settings-radio-group`).
4. **A sleeping tab loses its place.** Scroll position after the reload on return (Task 2).
5. **The default selection.** A fresh profile has "After 15 minutes (recommended)" selected (Task 1).

---

### Task 1: Labels, exempt line and Dutch (patch 0017)

**Files:**
- Modify (in src, captured into the new patch): `chrome/app/settings_strings.grdp` (the six `IDS_SETTINGS_PERFORMANCE_MEMORY_SAVER_MODE_{CONSERVATIVE,MEDIUM,AGGRESSIVE}_{LABEL,DESCRIPTION}` messages; new `IDS_SETTINGS_PERFORMANCE_MEMORY_SAVER_MODE_LT_EXEMPT_NOTE` right after `..._AGGRESSIVE_DESCRIPTION`), `chrome/browser/ui/webui/settings/settings_localized_strings_provider.cc` (register `memorySaverModeExemptNote` next to `memorySaverModeAggressiveDescription`), `chrome/browser/resources/settings/performance_page/memory_page.html.ts` (one line), `chrome/app/resources/generated_resources_nl.xtb` (seven translations, in ID order like the file).
- Create: `patches/browserlt/0017-sleeping-tab-labels.patch`; modify `patches/series` (append it).
- Test: `tests/sleeping/settings_labels_macos.py`

**Interfaces:**
- Produces: string key `memorySaverModeExemptNote`; element `<div id="exemptNote" class="cr-row continuation cr-secondary-text">$i18n{memorySaverModeExemptNote}</div>` inside `cr-collapse#radioGroupCollapse`, after the `div.memory-saver-radio-group`.

- [ ] **Step 1: Write the failing test** `tests/sleeping/settings_labels_macos.py`, modelled on `tests/lookalike/lookalike_macos.py` (same `Checks`, temp profile, chromedriver start/stop, exit 0 pass / 1 fail / 2 could not run, app and chromedriver from `LT_APP` / `LT_CHROMEDRIVER`). It opens `chrome://settings/performance`, finds `settings-memory-page` through the shadow roots, and per language (`en`, then `nl` with `-AppleLanguages "(nl)"`) checks:
  - the `label` of `#conservativeButton`, `#mediumButton`, `#aggressiveButton` equal the three labels of that language, and each button's `.cr-secondary-text` text (trimmed) equals its text;
  - `#exemptNote` text equals the exempt line, it is visible (`offsetParent !== null` after `#radioGroupCollapse` is opened), and `#exemptNote.closest('settings-radio-group') === null`;
  - `#aggressiveButton` is checked in the fresh profile;
  - after clicking `#toggleButton` off, `#radioGroupCollapse` is not `opened`.
- [ ] **Step 2: Run it against the current build to see it fail**
  Run: `LT_APP="<src>/out/Default/LT Browser.app" LT_CHROMEDRIVER="<src>/out/Default/chromedriver" python3 tests/sleeping/settings_labels_macos.py`
  Expected: exit 1, label checks fail (`Moderate` ≠ `After 6 hours`), `#exemptNote` not found.
- [ ] **Step 3: Save pristine copies, then edit src.** Copy the four src files to the plan's workspace before editing. Change the six messages to the English copy; add the new message with `desc="BrowserLT: line under the memory saver options naming the tabs that never become inactive"`; register the key; add the `#exemptNote` line.
- [ ] **Step 4: Add the Dutch translations.** Compute each new message ID with grit (`sys.path.insert(0, 'tools/grit'); from grit.extern import tclib; tclib.GenerateMessageId(text)`) from the exact English text in the `.grdp` (expected, recheck: 8389302770746446664, 8112108754129876179, 3787950283150916122, 8053179163026710923, 5982257225359163215, 4800476133833649371, 3431148195472388218). Insert `<translation id="…">…</translation>` lines at their sorted place in `generated_resources_nl.xtb`. If an ID already exists there, stop and report it.
- [ ] **Step 5: Generate the patch.** `diff -u` each pristine copy against the edited file with `a/` and `b/` paths relative to src, concatenated into `0017-sleeping-tab-labels.patch` with the MPL header and a comment block in the style of 0003/0016 (what changes and why, what was tested). Append it to `patches/series`. Check: `cd <src> && patch -p1 -F0 -R --dry-run < <repo>/patches/browserlt/0017-sleeping-tab-labels.patch` exits 0.
- [ ] **Step 6: Build.** `JOBS=12 scripts/build-macos.sh`. Expected: the build reaches signing; exit 0, or exit 1 only at the copy into `build/` because the owner's app runs.
- [ ] **Step 7: Run the test.** Same command as Step 2. Expected: exit 0, all checks pass in `en` and `nl`.
- [ ] **Step 8: Run the existing suites that read the settings page or strings:** `tests/lookalike/lookalike_macos.py` and `tests/rebrand/test_rebrand_strings.py`. Expected: pass.

### Task 2: A sleeping tab keeps title, icon and scroll position

**Files:**
- Modify: `patches/browserlt/0010-spaces.patch` (its debug page `DescribeTab`: add `title` and `favicon_url`), regenerated from pristine as before.
- Test: `tests/sleeping/sleep_restore_macos.py`

**Interfaces:**
- Consumes: `chrome://lt-spaces-internals/?discard=<tab index>` (0010, returns `"discarded": true` when the tab was put to sleep) and the per-tab `discarded` field.
- Produces: per tab in the debug page JSON, `"title"` (`tab->GetContents()->GetTitle()`, UTF-8) and `"favicon_url"` (the last committed navigation entry's favicon URL spec, `""` when none).

- [ ] **Step 1: Write the failing test** `tests/sleeping/sleep_restore_macos.py`, same harness as Task 1 and the debug-page reading of `tests/spaces/sleeping_macos.py`. A local `http.server` serves a page with title `Sleep test`, a `<link rel="icon" href="/icon.png">` (served, a valid PNG) and 5000 px of content; on load it sets `window.loadedAt = performance.timeOrigin`. The test opens it in tab A, scrolls to `y=3000`, records `loadedAt`, opens tab B and makes it active, calls `?discard=<index of A>` and checks:
  - the action reports `discarded: true` and tab A's `discarded` is true;
  - while asleep, tab A's `title` is `Sleep test` and its `favicon_url` ends with `/icon.png`;
  - after switching back to A: `discarded` is false, `loadedAt` differs from the recorded one (it reloaded), and `window.scrollY` is within 50 px of 3000.
- [ ] **Step 2: Run it to see it fail.** Expected: exit 1 on the `title` check (the field does not exist yet).
- [ ] **Step 3: Add the two fields** in `DescribeTab` in src, and the `#include`s it needs. Regenerate 0010 from its pristine copies and add one line to its header comment saying the debug page reports `title` and `favicon_url` for `tests/sleeping/sleep_restore_macos.py`. Check 0010 and every later patch still pass `patch -p1 -F0 -R --dry-run`.
- [ ] **Step 4: Build** as in Task 1 Step 6.
- [ ] **Step 5: Run the test.** Expected: exit 0. If the scroll check fails, report it with the measured `scrollY`; do not loosen the 50 px margin.
- [ ] **Step 6: Run `tests/spaces/spaces_macos.py`** (it reads the debug page). Expected: PASS.
