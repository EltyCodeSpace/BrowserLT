<!-- This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/. -->

# Phase 0: memory baseline

Date: 2026-11-28. Machine: Apple Silicon, 48 GB RAM, macOS 27.2.1. Tool: `tests/memory/measure.py` with the 20 sites in `tests/memory/sites.txt`, a fresh profile per run.

The figure is the summed resident memory (RSS) of every process inside the app bundle. Summed RSS counts shared memory more than once, so it overstates real use. It is only meaningful for comparing two browsers measured the same way.

## Results

| Browser | Idle time | Runs | Result |
|---|---|---|---|
| BrowserLT (`build/BrowserLT.app`) | 5 minutes | 3 | 5,773 / 5,881 / 5,895 MB, 33 to 34 processes. Median **5,881 MB** |
| BrowserLT | 20 minutes | 1 | **1,070 MB**, 9 processes |
| Unmodified upstream build (`build/Chromium-upstream.app`) | 20 minutes | 1 | **5,881 MB**, 34 processes |

The two 20-minute runs ran side by side, at the same time, on the same machine.

## What it shows

- **Sleeping tabs work.** After 20 idle minutes BrowserLT used 1,070 MB against 5,881 MB for the same engine with default settings: about 82% less, with 9 processes instead of 34. This is the first runtime confirmation that patch 0003 (Memory Saver on, 15-minute timer) discards background tabs. In this run the background tabs were asleep by the 20-minute mark.
- **Before tabs sleep there is no difference.** At 5 minutes BrowserLT's median (5,881 MB) equals the upstream build's 20-minute figure. The saving comes entirely from discarding tabs, not from a lighter browser.

## Not measured

- **Google Chrome.** The design's release gate compares against Chrome on the same machine. Chrome was in use by the project owner during these runs and was not touched. This comparison is still open.
- Repeat runs of the 20-minute case (one run each so far).
- Memory with tabs in use. Tabs that are active, pinned, playing audio, holding form input or updating their title in the background are never discarded, so real-world savings will be smaller than this idle test.
- Whether all 20 sites loaded fully. Sites with consent walls or bot checks may have shown less than a real visit.

## Proposed Phase 1 target

Not set yet. A target "relative to Chrome" needs the Chrome measurement first. On the evidence so far a reasonable shape is: **with 20 tabs open and idle for 20 minutes, BrowserLT uses at most 30% of Chrome's summed RSS**, and no more than Chrome at 5 minutes. The first number comes from the 82% reduction against the same engine with default settings; it should be confirmed against Chrome before it is adopted.
