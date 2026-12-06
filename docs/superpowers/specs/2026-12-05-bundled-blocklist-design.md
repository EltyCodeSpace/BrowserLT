# Ship the block list with the browser

Short design for a small change. Approved by the owner on 2026-12-05.

## Intent

Ad and tracker blocking (patch 0007) only works in a profile where someone
ran `scripts/install-blocklist.py` by hand, so in the owner's everyday LT
nothing is blocked. The owner's priority is a first version they can use
daily (2026-12-05); ads blocked without manual steps is part of that.

## Goals

- Every build carries EasyList and EasyPrivacy, converted, inside the app;
  every profile (new and existing) blocks with them from its next start.
- The list is refreshed at each build (owner, 2026-12-05: "Refresh each
  build"). The browser itself never fetches it.
- Settings › LT Browser reads "Ads and trackers are blocked on all sites"
  in a normal profile.
- `THIRD_PARTY_NOTICES.md` names EasyList and EasyPrivacy, their licences
  and the attribution "The EasyList authors (https://easylist.to/)".

## Non-goals

- The browser downloading or updating lists itself.
- Per-site exceptions or an off switch (issue #17 keeps that).
- Hiding page elements (cosmetic rules); blocking stays request-only, so
  some empty ad boxes and first-party ads remain.
- Settling the licence question for a public release (issue #20).

## Anti-goals

- Any new network request from the browser (the phone-home test must stay
  clean).
- A build that fails because easylist.to is unreachable while a cached list
  exists.
- Lists committed to git.

## Approaches considered

1. Fetch at build time and bundle (chosen by the owner).
2. The browser updates the lists itself: fresher, but the browser would
   contact a third party on its own, against the privacy goal.

## Decisions (Claude's calls, approved with the design)

- Lists: EasyList and EasyPrivacy, the ones the Phase 0 proof used.
- The build downloads them from easylist.to, caches them under `build/`
  (not in git), converts them with Chromium's `ruleset_converter` and puts
  `Filtering Rules`, `LICENSE` and `manifest.json` into the app before
  signing. Version: the build's date and time, so each build's list wins.
- Download fails: use the cached copy and say so; stop only if no list was
  ever downloaded.
- Loading: first Chromium's preinstalled-component path inside the app
  (`docs/phase0/ad-blocking.md`, "Patch (b)"), which may need no C++; if it
  does not load the list, or makes network attempts, a small patch loads it
  from the app at startup instead.

## Verification

Headless tests: a fresh profile blocks a request to a domain on the shipped
list (served locally) and Settings reads "blocked"; the no-list state is
still covered; the phone-home test shows no new requests; a build with the
download failing uses the cached list.
