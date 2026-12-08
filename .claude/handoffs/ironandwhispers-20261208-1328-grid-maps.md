# Handoff: ironandwhispers-20261208-1328-grid-maps

- Repo / branch / HEAD: ironandwhispers / `grid-maps` / 93a98c2 (+ this wrapup commit), pushed to origin. Clean apart from untracked `misc/bga-ux-guidelines.pdf` (deliberately local).
- Session: 2026-12-05 to 12-08. Grid maps with tiles that touch, Two Valleys map, decoy-claim rule, single-troop marching, live supply forecast, pulsing last turn.

## Where things stand
- `grid-maps` is **deployed to Studio, not merged to main**. All tests pass: sim 209 (4 skip), PHP 190.
- Maps are `grid` rows of location keys (keys are strings, `-` for an empty cell). Adjacency is derived in `sim/config.py::grid_layout` and `Scenario::gridLayout`. grid12's derived edges equal the old list exactly. Decision 12 in design.md.
- The Rebels need card presence > 0 to resolve. A decoy-only location with no troops stays open at the end. The Resolve phase is still offered on every seeded location so nothing leaks. Decision 5 in design.md.
- Two Valleys is **game option 106** (Map), plus a `map` table statistic. The scenario loads lazily via `Game::scenario()`. MonoLoc v Mist2 wins 5% there (39% on grid12); kept as a design case.
- Client:
  - square 120px tiles, no roads; networks shown by tint plus outline (red when over the ceiling)
  - side column stacks under wide boards
  - deck makeup and face-up counts in the state box
  - each tile's supply top left
  - marches are one troop per click pair or drag; sending a troop back cancels its march
  - supply, armies and starvation follow the staged turn (`BoardView.setProjection`)
  - the opponent's last turn pulses until the first click or key, with a pawn per troop built
- **None of the client work has been seen in real BGA yet.** It was checked only in a headless-Chrome harness.

## Next step
1. Scot reloads the **game options configuration** and the **statistics configuration** in the Studio control panel, then plays a table on Twelve Towns and one on Two Valleys.
2. Test first: dragging a pawn, two drags in a row, the Rebels' Resolve phase with only decoy piles, the stacked layout on a laptop, and the pulsing.
3. Then merge `grid-maps` → `main` (clean). After that, rebase `origin/advanced-rules-deck-arrangement` onto main. It predates the rename (writes `ironandwhisper.css`), uses option 105, and touches Game.php, Rules.php, Scenario.php, engine.py, BoardView.ts and EmpireTurn.

## Open questions for Scot
1. **Board harness**: keep the scratchpad harness in the repo (proposed `tools/board-harness/` + build.sh), or let it go? It was unanswered at wrapup. It lives at `/private/tmp/claude-501/-Users-scotfree-projects-games-ironandwhisper/21aaf1d8-0b1b-4e56-85ba-a589a2ee400d/scratchpad/harness` and may vanish. Recreating it: compile BoardView.ts and presence.ts with `npx tsc --ignoreConfig ... --module es2022`, fix the `./presence` import to `./presence.js`, then serve the page and screenshot it with headless Chrome.
2. **Hover**: should army hover still recolour the silhouettes, now that the tiles are tinted? Left as is for now.

## Decisions this session
- Grid format: ids stay names (they're in the DB and logs); orthogonal adjacency; connected maps only.
- Decoy piles can't be claimed, and replays use the old rule (`claim_needs_presence`, sim only); table 984120 resolves one.
- Deck counts show only what is visible, to both sides (Scot: notes would give the same information).
- Tiles are square and touching (Scot chose this over keeping gaps).
- Two Valleys stays unbalanced as a design case (Scot).
- Wide maps stack the column under the board (Scot).
- Marching: one troop per gesture; sending back cancels; no drag in build (Scot: drag means nothing there).
- Ghost arrows are pale purple and centred mid-tile. They overlap the source garrison while pulsing; accepted (Scot, option a).

## Issues filed / relevant
#27 rules.html still draws roads · #28 Two Valleys wider than phone panel · #29 print square location tiles · #30 last turn lost on reload · related #17, #19, #24.

## Gotchas
- `.iaw-town > *:not(.iaw-town-frame)` makes tile children `position: relative`, so absolute children need `.iaw-town > .x`.
- A troop drag start must not redraw the board: that replaces the dragged element. `dragend` is also lost after a drop redraw, so drag state is cleared in the drop handler.
- `deploy.sh` re-uploads Material.php and some untouched files every time. Harmless.
- Option and stat ids are global across branches; check remote branches first.

## Verify state on pickup
```
git fetch && git log --oneline -3 origin/grid-maps
git log --oneline -2 origin/advanced-rules-deck-arrangement
sim/.venv/bin/python -m pytest sim -q | tail -1      # 209 passed, 4 skipped
~/.local/bin/php tests/run.php | tail -1             # 190 passed
```
