<!-- This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/. -->

# Phase 0 findings

One section per phase 0 task, each linking to its note. All results are from
one machine: Apple Silicon, 18 cores, 48 GB RAM, macOS 27.2.1, Xcode 27.2,
building ungoogled-chromium-macos `157.0.8103.78-1.1` (Chromium
157.0.8103.78, submodule commit `84768e7`).

Builds referred to below:

| Name | What it contains |
|---|---|
| upstream | The unmodified ungoogled-chromium-macos build (`build/Chromium-upstream.app`) |
| v0 | BrowserLT patches 0001-0006: name, sidebar, sleeping tabs, accent colour, own profile folder (`build/BrowserLT-v0-good.app`) |
| v1 | v0 plus the first version of 0007, the request-blocking engine (`build/BrowserLT-v1-adblock.app`) |
| v2 | v0 plus the second version of 0007, after review (`build/BrowserLT-v2-adblock.app`, also `build/BrowserLT.app`) |

## 1. Build cost (Task 1, Task 2)

[build-notes.md](build-notes.md)

- First build from nothing: about 10 minutes of preparation and 2 h 35 min of
  compiling at 16 jobs. 39 GB of disk for the build tree.
- Rebuild after changing BrowserLT patches: 1,445 steps, 5 min 19 s.
- Three things the upstream instructions do not cover and that stopped the
  build: the Xcode 27.2 SDK cannot be linked by Chromium 157's linker (build
  against the 26.5 SDK); the default job count exhausted 48 GB and crashed the
  Mac (builds now run with a fixed job count and a memory guard); the upstream
  ad-hoc signature produces an app that will not start (plain ad-hoc signing
  instead).
- `scripts/build-macos.sh` applies the patch series and rebuilds. It does not
  yet prepare a source tree from nothing, and its interrupt/resume behaviour
  was not tested on purpose (plan Task 2 Step 5 is open).
- Other targets (issue 2) and runner choice: not started. The 48 GB crash
  suggests the 32 GB in the design is a floor, not a comfortable size.

## 2. Licences and codecs (Task 3)

[licences.md](licences.md)

- Chromium, ungoogled-chromium and ungoogled-chromium-macos are BSD-3-Clause.
  The binary must carry their notices. Whether that sits fine next to MPL-2.0
  is recorded as the project owner's question, not answered.
- EasyList and EasyPrivacy are dual GPL-3.0-or-later / CC-BY-SA-3.0. The
  licence files the page mentions were not found; the terms are only partly
  verified. The list has been shipped since 2026-12-05 (EasyList + EasyPrivacy,
  refreshed each build); the licence question is still open (#20).
- H.264/AAC are switched on in the upstream macOS build we use
  (`proprietary_codecs` / `ffmpeg_branding="Chrome"`). Distributing them is
  the owner's decision.

## 3. Phone-home test (Task 4)

[phone-home.md](phone-home.md), script `tests/phone_home/run-macos.sh`

- v0, 10 minutes idle, fresh profile: 0 requests in the browser's own network
  log and 0 network sockets seen from outside (lsof every 2 s). PASS.
- v1, 10 minutes idle: PASS, 0 requests and 0 sockets (run 4). v2: 120 s
  PASS. (Run 5 was recorded as starting on the settings page; it did not:
  the browser ignores `chrome://settings/` on the command line.)
- A review found that these runs counted URL requests only, not DNS lookups
  or bare connections, and that a browser crashing mid-run could still pass.
  With the fixed script, 10 minutes idle on v2 with renamed strings: PASS,
  no requests, DNS lookups, connections or sockets (run 6).
- The positive control (start page https://example.com) fails as it should.
- With a settings page (`chrome://settings/resetProfileSettings`, the only
  settings address the browser accepts from outside) opened halfway, 10
  minutes: PASS, and the session file shows the page opened (run 7).
- Not covered yet: opening other settings pages and closing settings, and a
  packet capture (needs sudo). The design's gate asks for both.

## 4. Memory (Task 5)

[memory-baseline.md](memory-baseline.md), tool `tests/memory/measure.py`

- v0, 20 sites, 5 min idle: median 5,881 MB over three runs.
- 20 min idle, side by side: v0 1,070 MB / 9 processes, upstream with default
  settings 5,881 MB / 34 processes (82% less). Tabs going to sleep after
  15 minutes is what makes the difference.
- Not measured: Chrome itself (needs the owner's Chrome closed), and v1.
- Proposed target (to confirm against Chrome): after 20 idle minutes with
  20 tabs, at most 30% of Chrome's memory; at 5 minutes, no more than Chrome.

## 5. Spaces and separate logins (Task 6)

[spaces-cookies.md](spaces-cookies.md)

- Separate cookies per Space inside one window is possible in principle
  (Chromium has fixed storage partitions per site instance) but every path that
  opens a tab (new tab, pop-ups, session restore) drops it. Estimated 8 to 12
  files and 400 to 900 changed lines, a lasting merge cost every update.
- Recommendation: Spaces share cookies; a Space can optionally be tied to its
  own profile, which opens in its own window. This is also the design's
  fallback. The small experiment (Step 2) was not run.

## 6. Ad blocking (Task 7)

[ad-blocking.md](ad-blocking.md), proof `tests/adblock/proof_macos.py`

- Chosen: Chromium's subresource filter. It reads EasyList syntax through an
  in-tree converter and is memory-mapped.
- ungoogled-chromium removes the only thing that switches it on (Safe
  Browsing), so patch 0007 adds a small throttle in its own files that
  switches it on for http(s) pages, decided on the final URL after
  redirects, unless the site's Ads setting allows ads. It writes nothing
  per site. Proven with a three-line list: the listed host was blocked, the
  other loaded, "allow" works through a redirect, file:// pages are left
  alone; v0 blocked nothing.
- Limits: network requests only. No cosmetic (element hiding) rules, no regex,
  no `$redirect`. Pages will show empty ad slots.
- Not checked: a full-size list (load time, size, memory).

## 7. Upstream update (Task 8)

Not done. No newer ungoogled-chromium-macos release than the pinned one
exists yet (checked 2026-11-28); the plan says to wait rather than simulate.

## 8. Assumptions from the design (section 11)

| Assumption | Status |
|---|---|
| Standard GitHub-hosted runners cannot build Chromium | Still open (runner specs not checked). One local build needed more than 32 GB at default parallelism. |
| ungoogled-chromium's licence and how complete its patch set is | Licence confirmed BSD-3-Clause. Patch set: the idle phone-home test found no requests, so it is complete for an idle browser; browsing with settings open is not yet tested. |
| Per-Space storage partitions are feasible | Partly refuted: feasible only with a large, update-costly patch. |
| Chrome's native vertical tabs and split view can be built on | Confirmed for the switch: both exist in Chromium 157 and vertical tabs turn on by default with one line. What they look like was not checked (no screenshot). |
| The format of Arc's local sidebar data | Still open (phase 2). |
| The built-in filtering components can hold full-size lists | Still open. The engine works; a full list was not loaded. |

## 9. Recommendation

**Go**, with these changes to the plan:

1. Spaces share cookies (option 2), with an optional profile-bound Space.
2. Ad blocking blocks network requests only in phase 1; cosmetic rules become
   a later item.
3. Builds need at least 48 GB of RAM or fewer parallel jobs; plan runners
   around that.

What decides it:

- The fork builds, and a BrowserLT rebuild takes five minutes. The patches
  are small: six so far; the largest, request blocking, adds 162 lines,
  most of them in its own new files.
- An idle BrowserLT made no network requests, DNS lookups or connections
  in 10 minutes.
- Sleeping tabs alone cut idle memory by 82% against the same engine with
  default settings.

The decision is the project owner's.

## Open items carried into phase 1

- Chrome memory comparison; settings step and packet capture in the
  phone-home gate; full-size block list (done 2026-12-05); update rehearsal on the next upstream
  release; preparing the source tree from nothing; the other four targets.
- About 700 interface strings still say "Chromium".
