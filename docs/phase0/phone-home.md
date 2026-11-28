<!-- This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/. -->

# Phase 0: phone-home test

Date: 2026-11-28. Build under test: `build/BrowserLT.app` (Chromium 157.0.8103.78 with the ungoogled-chromium patches and `patches/series`), macOS 27.2.1, Apple Silicon.

## Result

**Idle for 10 minutes with a fresh profile, BrowserLT made no network requests and held no network sockets.** Two runs, same result.

| Run | Method | Requests in the network log | Sockets seen from outside | How it ended |
|---|---|---|---|---|
| 1 | Browser's network log (`--log-net-log`) | 0 | not sampled | killed |
| 2 | Network log, plus `lsof -i` on every browser process every 2 seconds (300 samples) | 0 | 0 | quit cleanly on TERM |

Both logs contain the same 16 events, all internal start-up bookkeeping: cookie store opened, HTTP server properties initialised, certificate verifier created, a network-quality estimate, QUIC session pool marked. The last event is one minute after start (cookie store load). There is no DNS lookup, socket or URL request in either log.

## Positive control

A 25-second run with `https://example.com` on the command line listed `https://example.com/` and `https://example.com/s.js`, and the parser exited 1. So the test does see requests when they happen.

## What this does and does not show

- It covers an idle browser with a fresh profile and the new-tab page open, with no extensions.
- It does **not** cover opening and closing the settings page, which the design's test includes. Driving the UI needs a macOS permission prompt answered by a person.
- It does not cover a browser that is being used: features that only talk to the network when triggered (extension install or update, spell-check download, search suggestions, translate) are not exercised.
- No packet capture was run (it needs `sudo`). The `lsof` sampling is the independent check instead. A connection shorter than about 2 seconds could be missed by the sampling, but it would still be in the network log.
- The project has no update check yet, so "zero other than the update check" is simply zero for now.

## Remaining requests

None found, so there is no list of switches or patches to apply at this stage. The ungoogled-chromium layer alone reaches zero for the idle case.

## Notes on the tooling

- Chromium does not write the closing `]}` of the network log even on a clean quit in this build, so every log goes through the parser's repair path. That is normal, not a sign of lost data.
- `tests/phone_home/run-macos.sh` packages the procedure of run 2. It refuses to run while the app is already running.
