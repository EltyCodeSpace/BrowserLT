# An "LT Browser" section at the top of Settings

Short design for a small change. Approved by the owner on 2026-12-04.

## Intent

LT's own features are hard to find in Settings. Sleeping tabs sit in
Chromium's Performance page as "Memory Saver", the lookalike warning sits
inside Privacy and security, ad blocking has no setting of its own, two LT
prefs have no switch at all, and Spaces, the command bar and the shortcuts are
not mentioned. The owner wants one place for them (2026-12-04, "LT features
hidden").

## Goals

- A section "LT Browser" at the top of the Settings menu, above Chromium's
  sections, with five groups: Tabs, Spaces, Privacy, Extensions, Shortcuts.
- **Tabs:** the Memory Saver switch, its three levels and the exempt line
  (moved from Performance).
- **Spaces:** a switch for `browserlt.spaces.keep_pinned_tabs_awake`
  ("Keep pinned tabs in other Spaces awake", default off).
- **Privacy:** a line saying ads and trackers are blocked on all sites (no
  link: this build hides Site settings › Ads, so there is no place for
  exceptions); the lookalike warning options (moved from Privacy and
  security).
- **Extensions:** a line saying extensions from the Chrome Web Store do not
  update automatically yet; a link to the Chrome Web Store. No switch (see
  Changes after approval).
- **Shortcuts:** a read-only list of LT's shortcuts (patch 0012, 0015).
- English and Dutch.

## Non-goals

- No reorganisation of Chromium's own sections.
- No on/off switch for ad blocking (always on by design, patch 0007).
- No change to any default or behaviour.
- No editing of shortcuts.

## Anti-goals

- A setting shown in two places.
- A switch whose state does not change the browser.

## Approaches considered

1. One LT section at the top (chosen by the owner).
2. A full regroup of Settings into a short Mac-style list (General, Tabs,
   Privacy, ..., Advanced): touches all of Chromium's settings.
3. Only add the two missing switches where similar settings live: features
   stay scattered.

## Decisions (Claude's calls, approved with the design)

- Moved settings leave their old place, so nothing appears twice.
- The two new switches keep today's defaults (off).

## Changes after approval (owner, 2026-12-04)

While planning, two goals turned out not to work in this build, and the owner
chose:

- No switch for `browserlt.extensions.auto_update`. Update checks never reach
  the network (ungoogled's cuts, patch 0008's header, issue #18), so the
  switch would change nothing: an anti-goal. An information line instead;
  the switch comes with #18.
- No link to Site settings › Ads. ungoogled hides that category (patch
  0007's header), and showing it would bring a default switch that turns
  blocking off everywhere. The line stays, without a link.

## Verification

A chromedriver test in a temporary profile, in English and Dutch, reads the
section and its five groups, checks that Memory Saver and the lookalike
options are no longer on their old pages, and checks that the Spaces switch writes its pref and changes which pinned
tabs the Spaces debug page marks as not auto-discardable.
