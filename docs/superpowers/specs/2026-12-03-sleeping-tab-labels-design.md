# Sleeping tabs: say the time in Settings (issue #16)

Short design for a small change.

## Intent

Issue #16 asks for background tabs to sleep after a set idle time
(default 15 minutes, configurable), with pinned tabs and tabs playing audio
exempt, and with title, icon and scroll position kept.

Patch 0003 (phase 1a) already turns Chromium's Memory Saver on by default at
its "Maximum" level and makes that level discard a background tab after
15 minutes. Chromium's own discard rules already exempt pinned, audible,
recently audible, picture-in-picture, capturing and form-edited tabs, and a
discarded tab keeps its title and icon and reloads when the user returns.

What is missing is that a person cannot see the idle time. Settings offers
three levels named by aggressiveness ("Moderate", "Balanced (recommended)",
"Maximum"), the recommended badge sits on a level LT does not use, and
nothing says which tabs never sleep.

## Goals

- Each level shows its time: 6 hours, 4 hours, 15 minutes.
- "(recommended)" moves to the 15-minute level, LT's default.
- One line on the page says which tabs stay awake.
- English and Dutch (informal, Chromium's existing word "inactief").

## Non-goals

- No free choice of time (dropdown, "Never"). The owner chose labels over a
  new control (2026-12-03, option 2).
- No change to the times, the default or the discard rules.
- No Settings switch for `browserlt.spaces.keep_pinned_tabs_awake` (it was
  tied to the dropdown option).

## Anti-goals

- Labels that promise more than the code does, for example "every tab sleeps
  after 15 minutes".

## Approaches considered

1. A list of times replacing the three levels, using Chromium's unused
   minutes preference. Matches the issue text most closely; changes the
   Settings page and the policy. Not chosen.
2. Relabel the three levels with their times. Strings only. **Chosen by the
   owner.**

## Decisions

- **Rules kept (owner, 2026-12-03):** a tab revisited more than 15 times and
  a tab that changes its title or icon in the background do not sleep on the
  timer. The page says so.
- **Copy** (English, Dutch):

  | Where | English | Dutch |
  |---|---|---|
  | Level 1 label | After 6 hours | Na 6 uur |
  | Level 2 label | After 4 hours | Na 4 uur |
  | Level 3 label | After 15 minutes (recommended) | Na 15 minuten (aanbevolen) |
  | Level 1 text | Tabs you haven't used for 6 hours become inactive. | Tabbladen die je 6 uur niet gebruikt, worden inactief. |
  | Level 2 text | Tabs you haven't used for 4 hours become inactive. | Tabbladen die je 4 uur niet gebruikt, worden inactief. |
  | Level 3 text | Tabs you haven't used for 15 minutes become inactive. | Tabbladen die je 15 minuten niet gebruikt, worden inactief. |
  | Exempt line, a new line under the three options | Pinned tabs in the Space you're using, tabs playing sound and tabs that update in the background, such as mail and chat, stay active. So do tabs you go back to often. | Vastgezette tabbladen in de Space die je gebruikt, tabbladen die geluid afspelen en tabbladen die op de achtergrond bijwerken, zoals mail en chat, blijven actief. Net als tabbladen waar je vaak naar teruggaat. |

## Verification

- An automated test reads the Performance page in a temporary profile, in
  English and in Dutch, and checks the six labels and texts and the exempt
  line, and that the 15-minute level is selected by default.
- An automated test checks that a background tab that has been discarded
  comes back with its title and icon while asleep, and with its scroll
  position after it reloads (the issue's last point, not yet tested).

## Decided while planning (my calls)

- The strings and the page line go in a new patch, 0017, at the end of the
  series. The texts live in `settings_strings.grdp` (generated_resources),
  which the rebrand script does not touch, so the Dutch text is added to
  `generated_resources_nl.xtb` under the new message IDs, as 0016 does. The
  exempt line is a new message, not an edit of the Memory Saver description:
  that description sits in `settings_chromium_strings.grdp`, which the
  rebrand script rewrites after the patches apply.
- The test puts a tab to sleep with the Spaces debug page's existing
  `?discard=<index>`, so it does not wait 15 minutes. The debug page gains
  `title` and `favicon_url` per tab so the test can read them while the tab
  sleeps.
