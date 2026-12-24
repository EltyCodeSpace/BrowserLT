# Drag to pin and unpin in the vertical sidebar

## Why

The owner wants pinning to feel like Arc and Dia: drag a tab up into the
tiles to pin it, drag a tile down into the list to unpin it. Today LT can
only pin through the right-click menu, which makes pins feel broken.

## What it does

- In the vertical sidebar, a drag follows the mouse, not the tab's pinned
  state. Over the tile area the dragged tab becomes a pinned tile at once and
  the other tiles move aside to show where it lands. Over the tab list it
  becomes an ordinary tab again, in the current Space, at the drop position.
- Releasing keeps whatever state and position the tab has at that moment.
  Cancelling a drag (Esc) returns it to where it started, pinned state
  included, as Chromium already does for moves.
- Works collapsed (one tile per row) and expanded (three per row).
- Pinning a Space's only tab by drag works the same as through the menu
  (the dialog skip from 0010 applies; the Space gets a new tab page).

## Non-goals

- The horizontal tab strip: unchanged.
- Dragging a whole tab group or a split view into the tiles: those keep
  Chromium's current rule (stay in the list).
- Dragging to another window: unchanged, apart from carrying the tab's
  current pinned state.
- How tiles look (size, fill, hover): separate follow-up.

## Anti-goals

- A crash or a lost tab while dragging. A drag that cannot cross must fall
  back to today's behaviour, never to a broken state.

## Approach (chosen: A)

- **A. Live, like Arc (chosen by the owner).** Pick the drag target by
  pointer position (`BaseTabStripRegionView::GetTabDragTarget`). When a drag
  enters a container whose kind differs from the dragged tabs' pinned state,
  pin or unpin them there, update the drag session's `pinned` flags, and let
  Chromium's existing "drag enters a container" move place them. This reuses
  the path Chromium uses to drag a tab into a tab group mid-drag.
- B. Pin on release only. About a third of the code and less risk, but tiles
  do not make room while dragging. Rejected: not how Arc feels.

## Left to the builder

- Exactly where the pin/unpin call sits (handler vs container) and how the
  drag session's `pinned` flags are updated.
- Hysteresis at the border between the two areas, if flicker shows up.

## Verification

- Automated (headless, debug page): pinning and unpinning through the same
  code path the drag uses, including a Space's only tab, keeps the Space
  intact and lands the tab at the requested index.
- By hand (owner): the drag itself, both directions, collapsed and
  expanded, Esc to cancel, and a restart afterwards. Our test tools cannot
  drive a real drag in the browser's own sidebar.
