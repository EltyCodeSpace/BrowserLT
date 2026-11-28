<!-- This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/. -->

# Phase 0: phone-home test

Date: 2026-11-28. Build under test: `build/BrowserLT.app` (Chromium 157.0.8103.78 with the ungoogled-chromium patches and `patches/series`), macOS 27.2.1, Apple Silicon.

## Result

**Idle for 10 minutes with a fresh profile, BrowserLT made no network requests and held no network sockets.**

The authoritative run is run 3, made with `tests/phone_home/run-macos.sh build/BrowserLT.app 600`:

| Run | Method | Requests in the network log | Sockets seen from outside | Verdict |
|---|---|---|---|---|
| 3 | Network log closed and flushed by the browser itself (`--net-log-duration`), plus `lsof -i` on every browser process every 2 seconds | 0 | 0 | PASS |

Two earlier runs agree but are weaker evidence:

| Run | Method | Result | Weakness |
|---|---|---|---|
| 1 | Network log only, browser killed at the end | 0 requests | The browser writes its log to disk lazily and does not flush it when stopped, so events late in the run could be missing from the file. |
| 2 | Network log plus `lsof` sampling (300 samples), clean quit | 0 requests, 0 sockets | Same log weakness; the `lsof` result is not affected by it. |

The complete log of a short run shows 14 events, all internal start-up bookkeeping (cookie store opened, HTTP server properties initialised, certificate verifier created, a network-quality estimate, QUIC session pool marked). There is no DNS lookup, socket or URL request.

## Positive control

A 25-second run with `https://example.com` on the command line listed `https://example.com/` and `https://example.com/s.js` in the log and an established TCP connection to port 443 in the socket samples, and the script exited 1. So both halves of the test see traffic when it happens.

## Runs on the build with the blocking engine (patch 0007)

Run 3 was on the build before patch 0007. Two more runs on `build/BrowserLT-v1-adblock.app` (patches 0001-0007, the same binary as `build/BrowserLT.app`), 2026-11-28:

| Run | Start page | Length | Result |
|---|---|---|---|
| 4 | new-tab page | 600 s | PASS: 0 requests, 0 sockets |
| 5 | `chrome://settings/` (passed on the command line) | 90 s | PASS: 0 requests, 0 sockets |

| 6 | new-tab page, stricter script (counts DNS lookups and connections, fails on a crash or an incomplete log) | 600 s | PASS: 0 requests, 0 DNS lookups or connections, 0 sockets |

Run 6 was on `build/BrowserLT-test.app`: patches 0001-0007 with the second version of 0007, and the renamed strings.

Run 5 starts on the settings page instead of opening and closing it from the menu. That the page rendered was not seen (no screenshot); the browser opens a URL given on the command line, so this is the expected behaviour, not a checked one.

## What this does and does not show

- It covers an idle browser with a fresh profile and the new-tab page open, with no extensions.
- It does **not** cover opening and closing the settings page from the menu, which the design's test includes. Run 5 covers starting on it. Driving the UI needs a macOS permission prompt answered by a person.
- It does not cover a browser that is being used: features that only talk to the network when triggered (extension install or update, spell-check download, search suggestions, translate) are not exercised.
- No packet capture was run (it needs `sudo`). The `lsof` sampling is the independent check instead. A connection shorter than about 2 seconds could be missed by the sampling. Runs 1 to 5 counted only URL requests in the network log, so a DNS lookup or a preconnect without a request could have been missed by both halves. Since 2026-11-28 the parser also fails on DNS lookups, TCP/UDP/SSL connections and QUIC sessions, and the script fails if the browser exits during the run or the log is incomplete. Runs 1 to 5 need repeating with the stricter script.
- The project has no update check yet, so "zero other than the update check" is simply zero for now.

## Remaining requests

None found, so there is no list of switches or patches to apply at this stage. The ungoogled-chromium layer alone reaches zero for the idle case.

## Notes on the tooling

- **The network log is written lazily.** A run of 130 seconds that was stopped with TERM left a file with only the header and no events. `--net-log-duration=<seconds>` makes the browser close and flush the log itself; the script passes it and waits a few seconds longer than that.
- A log with no events is treated as an error by the parser, not as "zero requests". That is what exposed the problem above.
- `lsof` exits with status 1 for a process that has no sockets. The script tolerates that.
- The script refuses to run while the app is already running, always uses a fresh profile, and passes `--use-mock-keychain` so the first start does not block on a keychain prompt.
