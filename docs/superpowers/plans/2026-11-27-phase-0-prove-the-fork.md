# Phase 0: Prove the Fork — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a renamed Chromium with the ungoogled-chromium patch set on macOS Apple Silicon, then measure and test it well enough to decide go/no-go on the fork.

**Architecture:** The repository holds no Chromium source. `ungoogled-chromium-macos` is pinned as a git submodule and does the fetch, prune, patch and build; BrowserLT adds its own patch series on top and wraps the whole thing in one build script. Two small Python tools (network-log parser, memory summer) turn a built app into the two release-gate numbers.

**Tech Stack:** Chromium (pinned via ungoogled-chromium-macos), GN/Ninja, Xcode, Bash, Python 3 standard library only (`unittest`, no third-party packages).

**Spec:** `docs/superpowers/specs/2026-11-27-browserlt-design.md` (sections 5, 6, 7 and 8).

**Covers GitHub issues:** 1, 3, 4, 5, 6, 7, 8, 9 of `EltyCodeSpace/BrowserLT`. Issue 2 (the other four targets) is **not** in this plan: it depends on the build-machine budget decision and gets its own plan after the go/no-go.

## Global Constraints

- No Chromium source, build output or downloaded archive is ever committed. `/build/`, `/out/`, `/src/`, `/chromium/` are git-ignored.
- Every file we author starts with the MPL-2.0 header: `This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.` (as a comment in that file's syntax).
- Changes to Chromium are C++ and are delivered only as patch files under `patches/`. Build and test tooling is Bash and Python 3 standard library.
- Patches stay shallow: a patch to a Chromium file adds a hook or changes a value; new behaviour goes in new files.
- The browser must never be started against the user's real profile. Every launch in scripts passes a fresh `--user-data-dir` under a temp directory.
- Nothing in this plan sends data anywhere except fetching sources from the hosts ungoogled-chromium already uses and loading the sites in `tests/memory/sites.txt`.
- Phase 0 is throwaway: favour the shortest correct path over reuse.
- Work on branch `phase-0`. Never commit to `main`. Commit only the files a step names.
- Development machine (checked 2026-11-27): Apple Silicon, 48 GB RAM, 18 cores, 233 GB free, macOS 27.2.1, Python 3.14.7, Homebrew present. **Full Xcode is not installed** (only Command Line Tools) and `ninja` is not on PATH.

## Review Focus

1. **Build stopped half-way (disk full, sleep, Ctrl-C):** re-running `scripts/build-macos.sh` must resume, not re-download or re-patch an already patched tree. Pinned by Task 2, Step 5.
2. **Network log cut off because the browser was killed:** Chromium leaves the JSON without its closing `]}`. The parser must still return the requests it can read. Pinned by `test_truncated_log_is_parsed` in Task 4.
3. **Phone-home test passes because nothing was recorded:** a log with zero events, or a missing file, must be an error, not "zero requests". Pinned by `test_empty_log_is_an_error` and the positive-control run in Task 4.
4. **Another Chromium-family browser is running during the memory test:** only processes inside the measured app bundle may be counted. Pinned by `test_only_counts_processes_inside_bundle` in Task 5.
5. **Sites file with blank lines or comments:** must be ignored, and fewer than 20 usable URLs must be an error so a short list never produces a flattering number. Pinned by `test_sites_file_parsing` in Task 5.

## File Structure

| Path | Responsibility |
|---|---|
| `third_party/ungoogled-chromium-macos/` | Git submodule, pinned tag. Fetches, prunes, patches and builds Chromium. Not edited. |
| `scripts/check-prereqs.sh` | Fails with a clear message if Xcode, disk space or tools are missing. |
| `scripts/build-macos.sh` | One entry point: prerequisites, upstream build steps, BrowserLT patches, build. Resumable. |
| `patches/series` | Ordered list of BrowserLT patch files. |
| `patches/browserlt/0001-branding.patch` | Renames the product to BrowserLT. |
| `tests/phone_home/netlog_requests.py` | Parses a Chromium network log into the list of outbound requests. |
| `tests/phone_home/test_netlog_requests.py` | Unit tests for the parser. |
| `tests/phone_home/run-macos.sh` | Launches the app idle for 10 minutes with network logging and prints the verdict. |
| `tests/memory/measure.py` | Launches an app with the site list, waits, sums memory of its processes. |
| `tests/memory/test_measure.py` | Unit tests for the pure functions in `measure.py`. |
| `tests/memory/sites.txt` | The fixed list of 20 sites. |
| `docs/phase0/*.md` | One findings note per task, plus `findings.md` with the go/no-go. |

---

### Task 1: Prerequisites and the unmodified ungoogled build

Proves the upstream patch set builds on this machine before we add anything. Covers the first half of issue 1.

**Files:**
- Create: `scripts/check-prereqs.sh`
- Create: `.gitmodules` (via `git submodule add`)
- Create: `docs/phase0/build-notes.md`

**Interfaces:**
- Produces: `scripts/check-prereqs.sh` exits 0 when ready, non-zero with one line per missing item. Produces the submodule at `third_party/ungoogled-chromium-macos`. Produces `docs/phase0/build-notes.md` containing a line `APP_PATH=<path to the built .app, relative to repo root>` that later tasks read.

- [ ] **Step 1 (project owner, manual): Install full Xcode** from the App Store, open it once to accept the licence, then run `sudo xcode-select -s /Applications/Xcode.app/Contents/Developer`. Verify: `xcodebuild -version` prints a version instead of an error.

- [ ] **Step 2: Create branch** `git switch -c phase-0`.

- [ ] **Step 3: Add the submodule at its latest release tag**

```bash
git submodule add https://github.com/ungoogled-software/ungoogled-chromium-macos third_party/ungoogled-chromium-macos
git -C third_party/ungoogled-chromium-macos fetch --tags
git -C third_party/ungoogled-chromium-macos checkout "$(git -C third_party/ungoogled-chromium-macos describe --tags --abbrev=0 origin/master)"
git -C third_party/ungoogled-chromium-macos submodule update --init --recursive
```

Verify: `cat third_party/ungoogled-chromium-macos/ungoogled-chromium/chromium_version.txt` prints a version number. Record the tag and that version at the top of `docs/phase0/build-notes.md`.

- [ ] **Step 4: Read the submodule's `README.md` and `build.sh` at that tag** and record in `docs/phase0/build-notes.md`: the exact dependency install command it prescribes, the exact build command for Apple Silicon, and where the `.app` ends up. Do not guess these; copy them.

- [ ] **Step 5: Write `scripts/check-prereqs.sh`**. It checks, and prints one line per failure: `xcodebuild -version` succeeds; free space on the repo's volume is at least 100 GB (`df -g .`); every tool named in the dependency command from Step 4 is on PATH; `python3` is 3.9 or newer. Exit code is the number of failures.

- [ ] **Step 6: Run it before installing dependencies**

Run: `scripts/check-prereqs.sh`
Expected: non-zero, listing the missing tools (at least `ninja`).

- [ ] **Step 7: Install the dependencies** with the command recorded in Step 4, then run `scripts/check-prereqs.sh`.
Expected: exit 0, no output.

- [ ] **Step 8: Run the upstream build unmodified**, in the background with output to `build/upstream-build.log`, using the command recorded in Step 4. Record start time, end time and peak disk use (`du -sh third_party/ungoogled-chromium-macos/build`) in `docs/phase0/build-notes.md`. This takes hours.

- [ ] **Step 9: Verify the app runs.** Launch the built app with `--user-data-dir="$(mktemp -d)"`, load `https://example.com`, quit. Add `APP_PATH=...` to `docs/phase0/build-notes.md`.

- [ ] **Step 10: Commit**

```bash
git add .gitmodules third_party/ungoogled-chromium-macos scripts/check-prereqs.sh docs/phase0/build-notes.md
git commit -m "Pin ungoogled-chromium-macos and record the baseline build"
```

---

### Task 2: BrowserLT patch layer and rename

Proves our own patches can sit on top of the upstream set and that a re-run resumes. Completes issue 1.

**Files:**
- Create: `patches/series`
- Create: `patches/browserlt/0001-branding.patch`
- Create: `scripts/build-macos.sh`
- Modify: `docs/phase0/build-notes.md`

**Interfaces:**
- Consumes: submodule and `APP_PATH` from Task 1.
- Produces: `scripts/build-macos.sh` (no arguments) leaves a runnable app and prints its path as the last line of output. `patches/series` lists patch paths relative to `patches/`, one per line, applied in order after the upstream series.

- [ ] **Step 1: Locate the branding file** in the unpacked source (expected `chrome/app/theme/chromium/BRANDING`; confirm with `grep -rl "PRODUCT_FULLNAME" <src>/chrome/app/theme`). Record the path in `docs/phase0/build-notes.md`.

- [ ] **Step 2: Create `patches/browserlt/0001-branding.patch`** as a unified diff against that file, setting: `COMPANY_FULLNAME=The BrowserLT Authors`, `COMPANY_SHORTNAME=The BrowserLT Authors`, `PRODUCT_FULLNAME=BrowserLT`, `PRODUCT_SHORTNAME=BrowserLT`, `PRODUCT_INSTALLER_FULLNAME=BrowserLT Installer`, `PRODUCT_INSTALLER_SHORTNAME=BrowserLT Installer`, `MAC_BUNDLE_ID=io.github.eltycodespace.BrowserLT`. Leave every other key as it is. Generate it with `git diff` inside the source tree; do not hand-write hunks.

- [ ] **Step 3: Create `patches/series`** containing the single line `browserlt/0001-branding.patch`.

- [ ] **Step 4: Write `scripts/build-macos.sh`.** It runs `scripts/check-prereqs.sh`, then the upstream steps from `build-notes.md`, then applies `patches/` with the upstream tool (`third_party/ungoogled-chromium-macos/ungoogled-chromium/utils/patches.py apply <src> patches`), then builds. It writes a marker file `build/.browserlt-patched` after applying our series and skips the apply step when the marker exists. Last line of output is the app path.

- [ ] **Step 5: Verify resume.** Run `scripts/build-macos.sh`, interrupt it with Ctrl-C during compilation, run it again.
Expected: the second run does not re-download sources, does not re-apply patches (no "already applied" or reject errors), and continues compiling.

- [ ] **Step 6: Verify the rename.** Launch the app with a fresh `--user-data-dir`.
Expected: the menu bar and About page say "BrowserLT"; `defaults read "<app>/Contents/Info" CFBundleIdentifier` prints `io.github.eltycodespace.BrowserLT`.

- [ ] **Step 7: Update `APP_PATH`** in `docs/phase0/build-notes.md` if the bundle name changed, and add the incremental build time.

- [ ] **Step 8: Commit**

```bash
git add patches/series patches/browserlt/0001-branding.patch scripts/build-macos.sh docs/phase0/build-notes.md
git commit -m "Add BrowserLT patch layer with branding and a resumable build script"
```

---

### Task 3: Licence check

Independent of the build; can run while Task 1 compiles. Covers issue 7.

**Files:**
- Create: `docs/phase0/licences.md`
- Create: `THIRD_PARTY_NOTICES.md`

- [ ] **Step 1: Record each dependency's licence from its own LICENSE file** (not from memory): Chromium (`<src>/LICENSE`), ungoogled-chromium, ungoogled-chromium-macos, and EasyList/EasyPrivacy (their repository's licence file). In `docs/phase0/licences.md`, one row each: name, licence identifier, file it was read from, whether it may be redistributed in a binary alongside MPL-2.0 code, and any obligation (notice text, source offer).

- [ ] **Step 2: Write up the H.264/AAC question** in the same file: which GN arguments enable them (`proprietary_codecs`, `ffmpeg_branding`; confirm names in `<src>/media/media_options.gni` and `<src>/third_party/ffmpeg/ffmpeg_options.gni`), what the upstream ungoogled build sets, and a plain statement that whether BrowserLT may distribute them is a legal decision for the project owner. Do not give a legal conclusion.

- [ ] **Step 3: Draft `THIRD_PARTY_NOTICES.md`** listing each dependency with its licence identifier and a pointer to its licence text.

- [ ] **Step 4: Commit**

```bash
git add docs/phase0/licences.md THIRD_PARTY_NOTICES.md
git commit -m "Record dependency licences and the codec question"
```

---

### Task 4: Phone-home test

Covers issue 3. The browser's own network log lists every request it starts, with URLs, and needs no root. A packet capture is kept as an independent cross-check.

**Files:**
- Create: `tests/phone_home/netlog_requests.py`
- Create: `tests/phone_home/test_netlog_requests.py`
- Create: `tests/phone_home/run-macos.sh`
- Create: `docs/phase0/phone-home.md`

**Interfaces:**
- Consumes: `APP_PATH` from `docs/phase0/build-notes.md`.
- Produces: `outbound_requests(log_text: str) -> list[str]` and `class NetLogError(Exception)` in `netlog_requests.py`; command line `python3 tests/phone_home/netlog_requests.py <file>` prints one URL per line and exits 0 if the list is empty, 1 if not, 2 on `NetLogError`.

Network log shape (confirm against a real log in Step 5 and correct the fixtures if it differs): a JSON object with `"constants": {"logEventTypes": {"URL_REQUEST_START_JOB": <int>, ...}}` and `"events": [{"type": <int>, "params": {"url": "..."}}, ...]`.

- [ ] **Step 1: Write the failing tests** in `tests/phone_home/test_netlog_requests.py` (build fixture strings inline with `json.dumps`):

```python
import json, unittest
from netlog_requests import outbound_requests, NetLogError

def log(events, types=None):
    types = types or {"URL_REQUEST_START_JOB": 2, "SOCKET_ALIVE": 7}
    return json.dumps({"constants": {"logEventTypes": types}, "events": events})

class NetlogTests(unittest.TestCase):
    def test_lists_urls_of_started_requests(self):
        text = log([{"type": 2, "params": {"url": "https://a.example/x"}},
                    {"type": 7, "params": {}}])
        self.assertEqual(outbound_requests(text), ["https://a.example/x"])

    def test_ignores_internal_schemes(self):
        text = log([{"type": 2, "params": {"url": u}} for u in
                    ["chrome://settings/", "chrome-extension://abc/x.js",
                     "data:text/plain,hi", "blob:https://a.example/1",
                     "devtools://devtools/x", "about:blank"]]
                   + [{"type": 7, "params": {}}])
        self.assertEqual(outbound_requests(text), [])

    def test_deduplicates_keeping_first_seen_order(self):
        text = log([{"type": 2, "params": {"url": "https://b.example/"}},
                    {"type": 2, "params": {"url": "https://a.example/"}},
                    {"type": 2, "params": {"url": "https://b.example/"}}])
        self.assertEqual(outbound_requests(text),
                         ["https://b.example/", "https://a.example/"])

    def test_truncated_log_is_parsed(self):
        text = log([{"type": 2, "params": {"url": "https://a.example/"}},
                    {"type": 7, "params": {}}])
        cut = text[: text.rindex("{")]          # drop the last event and the closing ]}
        self.assertEqual(outbound_requests(cut), ["https://a.example/"])

    def test_empty_log_is_an_error(self):
        with self.assertRaises(NetLogError):
            outbound_requests(log([]))

    def test_missing_event_type_is_an_error(self):
        with self.assertRaises(NetLogError):
            outbound_requests(log([{"type": 7, "params": {}}], types={"SOCKET_ALIVE": 7}))

if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run to verify they fail**

Run: `cd tests/phone_home && python3 -m unittest -v`
Expected: import error, `netlog_requests` not found.

- [ ] **Step 3: Implement `outbound_requests(log_text: str) -> list[str]`** in `tests/phone_home/netlog_requests.py`. For a log that fails `json.loads`, repair it by cutting back to the last complete event (last `},` or `}` inside the events array) and appending `]}`; raise `NetLogError` if it still does not parse. Add the `__main__` command line described under Interfaces.

- [ ] **Step 4: Run to verify they pass**

Run: `cd tests/phone_home && python3 -m unittest -v`
Expected: 6 tests, OK.

- [ ] **Step 5: Write `tests/phone_home/run-macos.sh <app_path> [seconds]`** (default 600 seconds). It creates a temp profile, launches the app binary with `--user-data-dir=<temp>`, `--no-first-run` and `--log-net-log=<temp>/netlog.json`, waits the given time, opens and closes the settings page (`osascript` to open `chrome://settings` then close the tab), quits the app with `osascript -e 'tell application id "io.github.eltycodespace.BrowserLT" to quit'`, then runs the parser on the log and exits with its code. Confirm the log's real shape matches the fixtures; fix fixtures and parser together if not.

- [ ] **Step 6: Positive control.** Run `tests/phone_home/run-macos.sh "$APP_PATH" 20` after temporarily adding `https://example.com` as a launch argument.
Expected: exit 1 and `https://example.com/` in the output. This proves the test can see a request. Remove the temporary argument.

- [ ] **Step 7: Real run.** `tests/phone_home/run-macos.sh "$APP_PATH"` (10 minutes).
Record in `docs/phase0/phone-home.md`: exit code, and every URL listed with the Chromium feature that causes it (search the source for the host) and the switch, preference or patch that would remove it.

- [ ] **Step 8 (project owner, manual, needs sudo): Independent cross-check.** In a second terminal run `sudo tcpdump -i any -n port 53 -w /tmp/browserlt-dns.pcap` during a repeat of Step 7 with all other apps closed, then `tcpdump -n -r /tmp/browserlt-dns.pcap`. Add to `docs/phase0/phone-home.md` any looked-up name that the network log did not show. Names caused by macOS itself are listed separately and labelled as such.

- [ ] **Step 9: Commit**

```bash
git add tests/phone_home docs/phase0/phone-home.md
git commit -m "Add the phone-home test and record remaining background requests"
```

---

### Task 5: Memory baseline

Covers issue 4.

**Files:**
- Create: `tests/memory/sites.txt`
- Create: `tests/memory/measure.py`
- Create: `tests/memory/test_measure.py`
- Create: `docs/phase0/memory-baseline.md`

**Interfaces:**
- Consumes: `APP_PATH`.
- Produces in `measure.py`: `read_sites(text: str) -> list[str]` (raises `ValueError` unless exactly 20 URLs remain), `sum_rss_kb(ps_output: str, bundle_path: str) -> tuple[int, int]` returning `(total_kb, process_count)`. Command line: `python3 tests/memory/measure.py <app_bundle> [--idle 300]` prints `total_mb=<n> processes=<n>`.

- [ ] **Step 1: Create `tests/memory/sites.txt`** with exactly these 20 lines:

```text
https://en.wikipedia.org/wiki/Web_browser
https://github.com/chromium/chromium
https://www.youtube.com/
https://www.reddit.com/
https://www.bbc.com/news
https://www.theguardian.com/international
https://www.nytimes.com/
https://www.amazon.com/
https://www.ebay.com/
https://stackoverflow.com/questions
https://developer.mozilla.org/en-US/docs/Web/HTML
https://www.openstreetmap.org/
https://www.imdb.com/
https://www.booking.com/
https://www.linkedin.com/
https://www.twitch.tv/
https://www.microsoft.com/
https://www.apple.com/
https://news.ycombinator.com/
https://www.vrt.be/vrtnws/nl/
```

- [ ] **Step 2: Write the failing tests** in `tests/memory/test_measure.py`:

```python
import unittest
from measure import read_sites, sum_rss_kb

PS = """  PID    RSS COMM
  101 204800 /Apps/BrowserLT.app/Contents/MacOS/BrowserLT
  102 102400 /Apps/BrowserLT.app/Contents/Frameworks/BrowserLT Framework.framework/Helpers/BrowserLT Helper (Renderer).app/Contents/MacOS/BrowserLT Helper (Renderer)
  201 512000 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome
  301   1024 /usr/sbin/cfprefsd
"""

class MeasureTests(unittest.TestCase):
    def test_only_counts_processes_inside_bundle(self):
        self.assertEqual(sum_rss_kb(PS, "/Apps/BrowserLT.app"), (307200, 2))

    def test_bundle_path_must_match_whole_component(self):
        self.assertEqual(sum_rss_kb(PS, "/Apps/Browser"), (0, 0))

    def test_sites_file_parsing(self):
        urls = [f"https://s{i}.example/" for i in range(20)]
        text = "# comment\n\n" + "\n".join(urls) + "\n   \n"
        self.assertEqual(read_sites(text), urls)

    def test_wrong_number_of_sites_is_an_error(self):
        with self.assertRaises(ValueError):
            read_sites("https://only.example/\n")

if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 3: Run to verify they fail**

Run: `cd tests/memory && python3 -m unittest -v`
Expected: import error, `measure` not found.

- [ ] **Step 4: Implement `read_sites` and `sum_rss_kb`** in `tests/memory/measure.py`. A process counts when its command path equals the bundle path or starts with the bundle path followed by `/`.

- [ ] **Step 5: Run to verify they pass**

Run: `cd tests/memory && python3 -m unittest -v`
Expected: 4 tests, OK.

- [ ] **Step 6: Implement the command line** in `measure.py`: refuse to start (exit 2, message) if any process inside the bundle is already running; launch the bundle's main binary with a fresh `--user-data-dir`, `--no-first-run` and the 20 URLs as arguments; sleep `--idle` seconds (default 300); run `ps -axo pid=,rss=,comm=`; print the result; quit the app and delete the temp profile.

- [ ] **Step 7: Measure three times each** for the BrowserLT build and for Google Chrome stable on the same machine (`/Applications/Google Chrome.app`; if it is not installed, ask the project owner to install it rather than substituting another browser). Close all other browsers first. Record all six results, the median of each, both browsers' version numbers and the date in `docs/phase0/memory-baseline.md`.

- [ ] **Step 8: Propose the Phase 1 memory target** in the same file as a percentage below Chrome's median, with one sentence of reasoning from the numbers. State that summed RSS counts shared memory more than once and is used only because the same method is applied to both browsers.

- [ ] **Step 9: Commit**

```bash
git add tests/memory docs/phase0/memory-baseline.md
git commit -m "Add the memory measurement and record the baseline against Chrome"
```

---

### Task 6: Spaces and separate cookies

Covers issue 5. Research with a hard time limit of two working days; the deliverable is a recommendation, not a feature.

**Files:**
- Create: `docs/phase0/spaces-cookies.md`
- Create (only if the experiment succeeds): `patches/browserlt/experimental/space-partition.patch` (not added to `patches/series`)

- [ ] **Step 1: Read how Chromium already puts different cookie jars in one window.** In the source tree, read `content/public/browser/storage_partition_config.h`, `content/public/browser/content_browser_client.h` (`GetStoragePartitionConfigForSite`), and how `<webview partition="...">` and Isolated Web Apps choose a partition (`grep -rn "StoragePartitionConfig::Create" chrome/ extensions/ | head -50`). Write half a page in `docs/phase0/spaces-cookies.md` on what decides a tab's partition and when it is fixed.

- [ ] **Step 2: Experiment.** Add a command-line switch `--browserlt-space=<name>` and make new tabs in that browser instance use a non-default partition named after it. Smallest possible change; hard-coding is fine. Success test: start once without the switch, log in to any site that sets a session cookie; start again with `--browserlt-space=work` on the same profile directory and load the same site.
Expected for success: the site shows the logged-out state with the switch, logged-in without it.

- [ ] **Step 3: Write the recommendation** in `docs/phase0/spaces-cookies.md`: which of the two options from spec section 5 to build (per-Space partitions, or shared cookies with optional separate-profile window), what broke in the experiment (extensions, service workers, downloads, history), an estimate of patch size and how many Chromium files it touches. If the time limit ran out without a working experiment, say so and recommend the fallback.

- [ ] **Step 4: Commit**

```bash
git add docs/phase0/spaces-cookies.md patches/browserlt/experimental
git commit -m "Record the Spaces cookie-separation experiment and recommendation"
```

---

### Task 7: Choose the ad-blocking component

Covers issue 8. Time limit: one working day.

**Files:**
- Create: `docs/phase0/ad-blocking.md`

- [ ] **Step 1: Compare the two built-in candidates** by reading their code and docs in the tree: `components/subresource_filter/` (including `components/subresource_filter/FILTER_LIST_GENERATION.md` and the `ruleset_converter` tool under `components/subresource_filter/tools/`) and `extensions/browser/api/declarative_net_request/`. For each record: input format, whether it runs without an extension installed, any rule-count limit found in the code (quote the constant and file), what it cannot do (cosmetic filtering, script injection), and which Chromium files a patch would touch to switch it on by default.

- [ ] **Step 2: Proof.** With the more promising candidate, build a ruleset from a three-line test list that blocks `||example.org^`, load it in the BrowserLT build, and load a local HTML page containing `<img src="https://example.org/x.png">`.
Expected: the request is blocked (visible in DevTools Network as blocked). Then convert the current EasyList and record whether it loads, the ruleset file size, and the browser-process memory before and after.

- [ ] **Step 3: Write the choice** and its reasons in `docs/phase0/ad-blocking.md`.

- [ ] **Step 4: Commit**

```bash
git add docs/phase0/ad-blocking.md
git commit -m "Choose the ad-blocking component and record the proof"
```

---

### Task 8: Rehearse one upstream update

Covers issue 6. Needs a newer `ungoogled-chromium-macos` tag than the one pinned in Task 1; if none exists yet, wait for one rather than simulating.

**Files:**
- Modify: `third_party/ungoogled-chromium-macos` (submodule pointer)
- Modify: any `patches/browserlt/*.patch` that no longer applies
- Create: `docs/phase0/update-rehearsal.md`

- [ ] **Step 1: Move the submodule to the next tag** and update its nested submodule. Record old and new Chromium versions.

- [ ] **Step 2: Rebuild from clean** (`rm -rf build/.browserlt-patched` and the upstream build directory, then `scripts/build-macos.sh`). Record wall-clock time.

- [ ] **Step 3: Fix any BrowserLT patch that fails to apply**, regenerating it with `git diff` in the source tree. Record which patches failed and minutes spent on each.

- [ ] **Step 4: Re-run both gates**: `tests/phone_home/run-macos.sh "$APP_PATH"` and one `tests/memory/measure.py "$APP_PATH"` run. Record results next to the previous version's.

- [ ] **Step 5: Write `docs/phase0/update-rehearsal.md`**: total hands-on time, total machine time, what would make the next update cheaper.

- [ ] **Step 6: Commit**

```bash
git add third_party/ungoogled-chromium-macos patches docs/phase0/update-rehearsal.md
git commit -m "Rehearse an upstream Chromium update and record the cost"
```

---

### Task 9: Findings and go/no-go

Covers issue 9.

**Files:**
- Create: `docs/phase0/findings.md`

- [ ] **Step 1: Write `docs/phase0/findings.md`** with one short section per earlier task (build cost, licences and codecs, phone-home result, memory baseline and proposed target, Spaces recommendation, ad-blocking choice, update cost), each linking to its note, followed by a list of every assumption in spec section 11 marked confirmed, refuted or still open.

- [ ] **Step 2: State a recommendation**: go, go with changes (list them), or no-go, with the two or three facts that decide it. The decision itself is the project owner's.

- [ ] **Step 3: Commit and open a pull request** from `phase-0` to `main` titled "Phase 0 findings". Do not merge it.

- [ ] **Step 4 (after the project owner's OK, since it posts publicly): comment on issues 1, 3, 4, 5, 6, 7, 8 and 9** with a link to the matching note. Close an issue only when its "Done when" list is fully met.

---

## Out of scope for this plan

- Building for macOS Intel, Windows x64, Windows ARM64 and Linux (issue 2).
- Any interface work, sleeping tabs, updater or release pipeline (Phase 1).
- Code signing and notarisation.
