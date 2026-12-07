# Pinned tabs as tiles, with the Space's name above them

Short design for a small change. Approved by the owner on 2026-12-07.

## Intent

The owner pins tabs and sees nothing change: LT draws a pinned tab as an
ordinary 32-pixel row in the sidebar list. Dia (and Arc) show a Space's pinned
tabs as a grid of icon tiles under the Space's name, and the owner expects
that (screenshot, 2026-12-07: Space "Acom", tiles three per row, "New Tab"
below). Part of issue #13; it moves up because the owner's priority is a first
version they can use daily (2026-12-05).

## Goals

- The Space's name at the top of the sidebar, above the tiles.
- The shown Space's pinned tabs as square icon tiles, three per row, filling
  the sidebar's width; more pinned tabs make more rows.
- The open tile is highlighted; hovering shows the page title.
- A pinned tab keeps the last page it was on (owner, 2026-12-07: "Keep last
  page"), as pinned tabs do today.
- Pin and unpin as today: the tab context menu, and dragging a tab into or out
  of the pinned area.
- Collapsed sidebar: the tiles stack in one column of icons.
- Screen readers: tiles keep the tab's accessible name.

## Non-goals

- Favourites shared by all Spaces (Arc's top row).
- Any action on a click on the Space's name.
- Going back to a pinned tab's original address.
- Importing Dia's pinned tabs (Dia keeps them encrypted).

## Anti-goals

- Any change to how pinned tabs behave per Space (order, storage, sleeping,
  restart): only how they are drawn.
- Losing pinning by drag or the context menu.

## Approaches considered

1. Change the layout of Chromium's own pinned area
   (`PinnedTabContainerView`, vertical layout) from a list to a grid and draw
   pinned tabs as tiles (chosen): drag, drop, highlight and accessibility
   already work there.
2. A separate LT view on top of the sidebar drawing the pinned tabs: all of
   that would have to be rebuilt.

## Verification

A headless test pins tabs in two Spaces and checks, through the debug page:
three tiles per row, square tiles, the open tile highlighted, the title as
tooltip; unpinning; the grid after a Space switch and after a restart; the
Space's name above the tiles; English and Dutch. The existing Spaces tests
still pass. The owner checks the look on the real app (Claude cannot see the
screen).
