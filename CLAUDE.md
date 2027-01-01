# Iron and Whispers — project notes

The game is **displayed** as "Iron and Whispers", and every identifier is `ironandwhispers`
— the repo, the BGA project, the PHP namespace (`IronAndWhispers`), the remote directory.
They were all singular until 2026-11-02, when BGA required the project name to match the
game's before private alpha, after which it cannot change. The local checkout folder and old
notes may still say `ironandwhisper`. `tests/test_bga_checks.php` fails if the names disagree.

Asymmetric two-player board game for Board Game Arena. Empire moves visible troops;
Insurgency seeds hidden cards. **`rules.html` is the player's manual and `design.md` is the
reasoning** — one file used to be both, split 2026-09-20 because the player-facing half
could not carry sentences like "an earlier version measured 99.7% Empire wins".

---

## CRITICAL

**Presence is the one quantity, and the vocabulary is settled** (2026-09-13). Both sides
accumulate **presence** in a town and the higher total wins; say **card presence** and
**troop presence** when the source matters. *Influence* and *strength* are gone — they were
two names for one thing in the exact place a player has to compare them. Cards are
**agents** (`Agent +0` is a decoy). The old boolean sense of "presence" — the Decision 5
gate — is replaced by **occupied** (troops there), **seeded** (cards there) and
**controlled** (resolved and won), because it was never clear which of the three it meant.
Card type ids stay `influence0`…`influence3`: arbitrary, unseen, and not worth churning
every scenario file for. See *Vocabulary* in `design.md`.


**The rules are settled and encoded in `sim/`. Port from the simulator, not from memory.**
`sim/engine.py` is the executable specification and `sim/test_engine.py` has 68 tests, each
named for the design decision it pins down. If the PHP disagrees with the simulator, the
PHP is wrong. `tests/test_rules.php` mirrors those cases in PHP — when you change a rule,
change it in both places, in `rules.html` and in `design.md`.

**The loser's commitment is taken; the winner's stays** (Decision 3). The Empire keeps its
garrison in a town it wins, and that garrison keeps carrying supply. This is *not* the old
"troops always survive" arrangement that measured at 99.7% Empire wins — what reopens the
Insurgency's scoring is that Empire troops are still removed when it *loses*, and that
cutting supply starves them without a fight at all. Do not restore the winner-keeps-all
version, and do not make attrition score nothing.

**Attrition waits a turn, and the wait is the point** (Decision 2). A network that
cannot feed its troops marks them; only if it is *still* short at the end of the Empire's
next turn do they starve. Immediate attrition made massing self-defeating invisibly —
supply comes from towns the Empire occupies, so concentrating an army destroys the supply
that fed it, and the loss landed inside the commit where nobody was looking. The mark is a
**forecast, recomputed when it falls**, so repairing the line clears it; do not turn it
into a reservation of particular troops. There are no troop objects to reserve anyway —
`iaw_town.troops` is an integer. **A person chooses where the loss falls** (2026-09-29): the
client's Empire turn gains a Starve step when a warned army is still short as staged, towns
in that army outlined red, and `Rules::validateDisband` / `engine.validate_disband` refuse a
turn whose `disband` is not exactly each starving army's shortfall. Bots and a zombie player
still use `attritionPlan`'s default order — largest garrison first, ties by town id in both
engines (the simulator used to break them in hash order, which the replay of table 975712
caught). The warning is shown per army, not per town, because the towns it names are no
longer where the loss will fall.

**Supply is a ceiling on what a network can *keep*, not income and not a cap on building**
(Decision 2). Networks of Empire-occupied towns pool their towns' supply; that divided by
`supply_per_troop` is the most troops the network can keep standing, and anything over is
marked and then starves. Building past it is legal — `validateProduction` checks presence
and the town's own rate and nothing else — which is what lets the Empire raise troops and
march them out to the supply that will feed them in one turn. Do not put the ceiling back
into production: it was one word doing two jobs, and it left a network at its ceiling with
an idle factory. Production is a separate per-town
number. The two are independent on purpose — a poor town can be a depot, a rich one can
build nothing. An earlier design had the network contribute *attack presence* instead;
it fails, and `design.md` Decision 2 records why.

**Resolution happens first in a turn, and is judged on the board as your opponent left
it** (Decision 4). It used to be last, which made every resolution risk-free: the Empire
marched a troop in and took the town on arrival, the Insurgency placed exactly enough and
cashed it in the same breath. Do not move it back.

**Resolution is its own phase and its own action, applied immediately** — the `Resolve`
state (12), which both sides pass through before their turn proper whenever they have
anything resolvable. It was once staged with the rest of the turn and sent in the same
action, and the client then had to guess at its own outcome: it forbade placing into the
town being resolved and forbade marching out of it, because it could not know whether the
garrison would survive. Resolving first *and separately* removes both restrictions — a
garrison that wins its town may march straight back out of it. Do not fold it back into
`actCommitTurn`: that would also reopen resolving twice in one turn, which the phase
prevents structurally.

**This BGA skeleton is a framework generation newer than zoomquest's.** See the section
below before assuming anything carries over. zoomquest is a useful reference for *shape*
but its framework idioms are obsolete.

**`data/`, `maps/` and `scenarios/` are shared config, read by both the simulator and the
PHP.** Changing their shape means changing both. That sharing is the whole reason the
tuning work transfers. **The PHP reads them compiled, not as files** (2026-10-22): BGA's
pre-release check forbids `file_get_contents`, so `tools/build-material.mjs` turns the JSON
into `modules/php/Material.php` on every `npm run build`, keyed by path. The JSON stays the
source of truth; edit it, never `Material.php`. `tests/test_material.php` fails if the two
disagree. **`tests/test_bga_checks.php` lints for what the Studio's build checker refuses**
— file-reading functions, `@import` in the CSS or the manual, a font without its licence —
each found by a dry-run build first. The blackletter ships in `fonts/` with its SIL OFL
licence and loads by `@font-face`; it used to come from Google Fonts by `@import`.

**`baseline` is currently set for feel, not for balance.** Cards are 0 or 1, a troop is
presence 1 and costs 1 supply, every town supplies 2 — deliberately minimal, at the
player's request, so the shape of the game can be felt. **Hand size is 3** (was 5, changed
2026-09-11): a five-card hand lets the rebels rush the Empire's starting city before it can
stand anything up, which real play found and the bots do not, and placing five cards a turn
is a chore. It makes the game 20 turns rather than 12 — the deck is the clock, so
`turns = deck_size / hand_size`. A sweep of hand 3-6 found the Empire monotonically better
off with a smaller hand, in two framings (deck held at 60, and deck scaled to hold the game
at 10 turns), so the effect survives controlling for game length. The mechanism is *not* the number of towns the
Empire wins — that is flat at about 4 of 12 whatever the hand size. What changes is what
those towns are worth: at hand 6 the Empire captures 0.1% of the rebels' presence, at hand
3 it captures 4.8%. A big hand buries every town under a pile no garrison can match, so
anything the Empire wins is something the rebels did not bother contesting. At those
numbers the Empire wins **0.6%** against the bots.

**Everlan starts with 3 troops rather than 2** (2026-09-12). Not a balance number but a
threshold one: at presence 1, against a hand of three cards worth at most 1 each, a
garrison of 2 loses Everlan to the opening placement and a garrison of 3 *ties* it — and
the Empire wins ties. The rush now takes the rebels two turns, and the Empire gets one in
between. **This lever is spent at 4 troops in total.** Everlan and Belmar supply 2 each, so
the network ceiling is exactly 4; a fifth starting troop is over supply on turn one,
starves, and scores for the rebels. A sweep has the Insurgency's mean score going
8.7 → 13.2 → 16.1 as the garrison goes 3 → 4 → 6, while the Empire's win rate stays flat
inside noise. More help has to come from troop presence or from supply, not from more
starting troops.

> An earlier reading of this sweep had the Empire taking 10.3 of 12 towns at hand 6 and
> concluded it was board-shrinking into empty towns. That column was an artefact: the
> end-of-game sweep was handing every *uncontested* town to the Empire on the tie-break.
> Once the sweep started leaving those open the figure dropped to ~4 and went flat. The
> direction of the hand-size finding was unaffected, but the story about why was wrong —
> which is the usual lesson about measuring a mechanic inside a broken configuration. Do not read anything into a game played on them, and do not "fix"
them without asking: the simplification is deliberate. The last roughly-even settings —
graded cards, heterogeneous map, presence 3 — are in the git history at `dedba1a`.

**Why 0% is the ordering change working rather than failing.** With cards worth at most 1,
public pile height is an exact upper bound on a town's presence, and ties go to the Empire,
so N troops beat any N-card pile *with certainty*. The Empire's whole game at these
parameters was the guaranteed snipe: march one troop in, resolve on arrival, take the town
and its supply for free. Resolution-first removes it and leaves the Empire nothing. The
two things that give it a game back are parameter edits, not code: **graded cards** (a
lone-troop attack becomes a bet on whether that card is a 3) and **troop presence above 1**.
Graded cards are also what make concealment mean anything at all — with a maximum of 1,
peeking can only tell you a pile is worth less than you already knew it could not exceed.

**Troop presence against card value is the lever, not the Insurgency's economy.** Cutting
presence from 36 to 18 made the Empire *worse* (2% to 0.3%), because the Empire scores by
capturing presence — a poorer Insurgency is a smaller prize. What moves it is how much a
garrison is worth: at presence 1 a lone troop is beaten by two cards, at presence 3 it
takes four. Every parameter sweep so far has found a **cliff** rather than a curve, in the
same place each time — where the bots' strategy flips — so treat single measurements
either side of it with suspicion.

**Balance was, before the simplification, roughly even and entirely untested by humans.** 500 bot games put the Empire
at 49% in Python and 52% in PHP. Getting there needed a *heterogeneous* map: balance sits
on a cliff between 2.5 and 3.0 supply-troops per ordinary town, and a uniform map lands on
one side or the other. Raising the capitals instead moves it the wrong way — concentrated
supply makes the Empire fragile. Assume the cliff is where the bots' strategy flips rather
than a real property of the game, and re-tune after any rules change.

**The control scenarios are stale.** `flat`, `graded36`, `blind` and friends were measured
before supply, production and denial existed. They still load and run; their recorded
numbers in `design.md` belong to the rules of the time.

**There is no "dummy" card any more.** Card type ids are `influence0` through `influence3`
and carry their own value. A bluff is a card worth 0.

---

## Current state

**In private alpha, from the `ironandwhispers` project (reported 2026-11-03).** The first request,
on 2026-10-22, came from the old `ironandwhisper` project. BGA's answer: "The naming must
be fixed before going to private alpha, after that we can't change it. Please migrate to the
correct name and request alpha from there." The project name is now locked. Studio's Game infos
tab shows `display_name` as the raw project name on both projects; the forum says the real name
arrives through translation, showing `<gamename>_displayed` for about a day. Check that it did.
The missing game BGG id warning was deliberately ignored (unpublished). Path to Release in
`design.md` has the detail. The rules have moved a long way since the first port; several sessions
of real play have driven that.

**BGA's alpha review reported a popup going white-on-white in dark mode** (issue #21), and sent UX/UI
guidelines (v1.0.0, 2025-10-10), which are the basis for validating alpha to beta and on to release.
The PDF is kept locally at `misc/bga-ux-guidelines.pdf`, untracked because this repo is public and
it is BGA's document. Issue #22 tracks its ten-point checklist against the client; issue #23 holds
the larger refresh, whose items are proposals, each needing its own yes. Nothing has been changed
for either yet. `tools/pdf-extract.swift` pulls text and page images from a PDF with macOS PDFKit,
since `pdftotext` and `pdftoppm` are not installed.

**The physical game is generated for The Game Crafter** (2026-11-05, issue #24), by
`misc/print/build.py` into the gitignored `misc/print/out/`: a poker deck, a **20 x 20" Large
Quad-Fold** board, a Large Stout box, the rules as Letter pages, and the shop images. Each piece
is HTML/SVG filled from `maps/`, `scenarios/` and `data/cards.json`, rendered at the template's
exact pixel size by headless Chrome, so a parameter change reaches the print files on the next
run. The rules are `rules.html` itself through its own print stylesheet, with only the paper
size overridden. **The 18" quad-fold was tried and dropped**: two poker-card piles per location
leave 0.48" for a name. The board folds on both centre lines; the horizontal fold falls between
rows two and three, the vertical one in the gap between the middle column's two card spaces.
**Brought up to date with the grid maps 2027-01-01**: until then it still drew spaced boxes joined by
roads. The board is now touching tiles, the card back is the Rebels' logo, and the deck is 69 cards, enough
to build the standard deck or the mixed one. **`tiles` is an alternative to the board, not yet chosen**: twelve
loose 5" tiles (`QuarterBoard`), Twelve Towns on the front and Two Valleys on the back, each with its grid
letter, and the agents as a 1.75 x 2.5" `MiniDeck`, because two poker cards side by side are exactly 5" wide.
The box and the manual still describe the folding board and one map. The script also runs on Linux now.
`misc/print/check.py` lays a file over The Game Crafter's template. Nothing has been uploaded.
The manual is written to work on paper as well as on screen: no "click this" and spelled-out
addresses.

**The rebel side is called "Rebels" to the player** (2026-09-23), in every display string in
the client and the PHP, and in `rules.html`. The manual's rules section still says
"Insurgency" in 14 places (issue #26). `Insurgency` survives as the *identifier*
everywhere — `Side = 'insurgency'`, the database, `first_player`, the state class — on the
same precedent as the cards still being
`influence0`. The manual calls the side the **Rebel Conspiracy**; **sedition** is the word
for what it does, and *resistance* is the word to avoid. See *Vocabulary* in `design.md`,
which records why: neither side is meant to be sympathetic.

**Branch state (2026-12-25): `grid-maps`, `gpt-rebels` and Counterforce are all merged to
`main`.** `origin/advanced-rules-deck-arrangement` (deck arrangement and two Empire unit types,
done from another surface) is the one branch left out. It predates the rename — it still writes
`ironandwhisper.css` — and claims **game option 105 ("Full rules")**, which is why Map is 106. It
touches the same files (`Game.php`, `Rules.php`, `Scenario.php`, `engine.py`, `BoardView.ts`,
`EmpireTurn`), so rebase it onto `main`. Studio holds one branch at a time: deploying either
overwrites the other.

**Counterforce is game option 107** (2026-12-26; simulator only until then), off by default.
One option sets two switches, `counterforce` and `final_settling: false`, because that is the pair
the bots were trained and measured under. `Game::scenario()` lays options 103, 104 and 107 over the
scenario (`Scenario::load($id, $overrides)`, the simulator's `load_scenario(**overrides)`), so
rules, bots and statistics read one answer. The bots for it are MonoForce (101 value 6), MistForce
(102 value 4) and the GPT entries, which switch to other weights under the option (`cf3` until 2026-12-28, now the
`cf8` rebel and `cf7-empire-best`):
`gpt/weights/*_counterforce.json`, where the Empire is GPT Empire-T3 (`Gpt::empireTurn`), a whole
turn of its own rather than MonoLoc steered. Zombies play MonoForce and MistForce there. The older
bots play legally but treat a won town as settled; the PHP Heuristic pair does too, where the
simulator's fights for won towns. Checked three ways: `tests/test_counterforce.php` holds all four
bots to the simulator's exact decisions, 150 whole PHP games (`tests/dump_log.php`) replayed step
for step in `sim.replay`, and MonoForce v MistForce agrees between engines (59.7% PHP, 57.7%
simulator). After a deploy that adds options or statistics, reload both from the Studio's
Manage Game page. The rule itself: With `counterforce` on, a resolved town can be fought over
again: either side may commit to it, the holder adds the town's supply to its presence, only a
switch of hands scores, and a town never becomes unresolved again. With `final_settling` off, the
end of the game resolves nothing, so only a claim made in play scores. The second came out of the
first: a rebel GPT learned to stop claiming, run the deck out and collect every town in the
end-of-game sweep, where nobody can answer. `MonoForceEmpire` and `MistForceInsurgency` are
MonoLoc and Mist2 for these rules, and play as them with the rule off. 

**MonoForce reinforces before it retreats** (2026-12-26). Table 1026027 is a person beating the
rebel GPT 17-4 under Counterforce, where MonoForce took 2% of games. Rollouts from each of their
positions put the win in two turns: a garrison facing more cards than troops was made certain by
building and marching in, where every Empire bot withdrew. `MonoForceEmpire._reinforce` does that
now: 58% against MistForce (was 20%), 94% against the `cf3` rebel GPT, 71% against Mist2. **Read
every earlier "the rebels win" figure with this in mind**: MonoLoc and the rest still withdraw, so
those were partly measurements of an Empire that gave up any town two cards were put in. It is not a balance finding
yet: after 73 steps of self-play the rebel GPT had gone from 6 points behind this MonoForce to 2.6
ahead, so the old one's 94% was the GPT never having met the rule.

**MistForce bluffs a level garrison** (2026-12-26). Under Counterforce its decoy goes on the biggest
unresolved garrison whose worst case equals its troops, so the garrison looks beaten: 46% to about 74%
against the reinforcing MonoForce (so its 58% above is history) and 32% to 45% against the `cf4`
Empire. It works because every Empire bot counts a face-down card as real; a person may not. Threatening two
garrisons at once, the split, was measured first and is worth nothing. Both engines, in the parity fixture.

**`cf5` to `cf8` are the two-layer rebel GPT, and it does not know the map** (2026-12-27). Width 16,
10,080 weights, and the `pair` encoding (`PairVocabulary` in `gpt/encoding.py`): two tokens a location, with exact counts
to 6 then 7+, and how strong the pile *looks* to the Empire. One hour from a copy of MistForce (`cf5`), then two
more from its best snapshot (`cf6`). The `cf6` rebel beats MonoForce 87%, MonoLoc 96%, the `cf5` Empire 71% and the
`cf6` Empire 53%. The `cf6` Empire beats MistForce 68% where `cf4` and `cf5` managed 54% and 53%, but it **loses 55% to
the old `cf4` rebel**, which `cf5` beat 70%: neither run trained against it.
**`cf7` put older GPTs in the opponent pool** (`--old-rebels`, `--old-empires`, 110 minutes) and that fixed it: the Empire
beats `cf4` 75%. But its last 200 steps threw away its gain against MistForce (46%), which it *was* still meeting, so
the one to use is **`cf7-empire-best`**, step 1,944: 76% and 61%. `empire_best.json` was picked on MistForce alone and
missed it; `standing` in `gpt/selfplay.py` now judges each side on its worse result. The `cf7` rebel beats MonoForce 98%, the `cf6` Empire 65%, and the `cf3` Empire it never met 55%
(`cf6`: 47%), so most of the gain is against opponents it practises on.
**`cf8` improved the rebel and not the Empire** (110 minutes, from the `cf7` rebel and `cf7-empire-best`). The rebel beats the
`cf6` Empire 71%, the `cf7` Empire 68%, `cf7-empire-best` 54% and its own partner 71%, but the unseen `cf3` Empire 54%, as before.
The final `cf8` Empire is worse than the one it started from against every GPT rebel from `cf4` on (`cf4` 52% from 76%, the `cf8` rebel 29% from
46%) and level against MistForce, with `cf4` in its pool throughout; four snapshots tried were no better overall. **So `cf7-empire-best` is still
the Empire to use, and to start from.** Untested suspects: it has one layer to the rebel's two, and the exploration bonus restarts
with each run. Change one of those before spending another two hours on it.
**How the `cf6` rebel answers reinforcement is by overkill, not geography.** It beats a garrison by 3.4 on average where
`cf5` managed 1.9, so the Empire saves 22% of them and not 41%, and it retakes Empire-won ground (23% of its cards, from 3%).
**The `cf7` rebel wins ground rather than battles.** Against the same `cf6` Empire it takes a third as many open garrisons
(0.3 a game from 0.9), more empty locations, and starves 2.2 troops a game where `cf6` starved 0.9; against MonoForce it
scores nothing from battles and 4.9 from starvation. The `cf8` rebel adds
retaking garrisoned Empire ground (1.5 a game from 0.8), which costs the Empire 1.3 points a game rather than scoring more itself.
Nothing tells it which locations touch, and after seven hours its choices still respond to a troop next door no more
than shuffled maps would give (1.14 against a band of 0.74-1.33, and 1.03-1.41 on fresh positions). The test is weak for the
rebels: MistForce, which does use the map, scores 1.34-1.63 and is outside its band only half the time. The
Empire GPT's do (1.52). So there is no sign yet of "it
will work out nearby troops for itself".
**The pair on BGA since 2026-12-28 is `cf8-rebel` and `cf7-empire-best`**, a few milliseconds a turn in PHP. They are close to level: the
rebels win 55% of 300 PHP games (54% in the simulator), the Empire beats MistForce 60%, the rebels beat MonoForce 99%.
**A person beat that rebel 21-10 the same day** (table 1025648), marching more than three troops in 9 of 12 turns, up to ten.
The Empire GPT cannot: `MOVE_SLOTS` is three single-troop marches, a possible reason `cf8`'s Empire did not improve. Untested.
`Gpt::rebelTurn` plays only the `pair` encoding under Counterforce and `Gpt::empireTurn` only `t3fit`; `gpt.export_weights` refuses others. **`notebooks/gpt_inside.ipynb`** draws the weights, token
meanings, map test, attention and habits through all four runs; edit the `.md` and re-execute.

**Self-play's exploration bonus counts from the start of each run** (2026-12-26). It used to fade
over a model's first 400 steps ever, so a resumed Empire trained both Counterforce runs with none.
`t3fit` is the Empire GPT with `fitting_builds`, `Gpt::fittingBuilds` in PHP.

**`cf4` is the first Empire GPT to beat the best bots at Counterforce** (2026-12-26): 71% against
MistForce and 72% against its own training partner, from a clone of the reinforcing MonoForce that
managed 15% and 1%. It makes a threatened garrison certain in 40-57% of its chances where `cf3` did
in 2-6%. The rebel GPT adapted as well, 82% against that MonoForce (a quarter of games level on points), by holding ground and
starvation rather than battle. So with both sides trained the Empire is ahead by about 1.5 points,
the reverse of `cf3`. The models are in `gpt/checkpoints/`.

**Two faults in the Empire bots, found because that GPT farmed them** (2026-12-25), fixed in both
engines. GlobEmpire's build, which every later Empire bot inherits, treated a factory whose
garrison had left as a network of its own, when the new troop joins whatever army stands next
door: it raised a troop a turn beside a starving army. And MonoLoc's army marched only toward
towns with cards in them, so an empty last open town two roads away was never claimed and the
game ran to the end of the deck. Neither moves the win rates against the bots, which do not
exploit them.

**Maps are grids of location tiles, and adjacency is touching** (2026-12-05, branch
`grid-maps`, Decision 12 in `design.md`). `maps/*.json` is `grid` — rows of location keys,
`"-"` for an empty cell — and `towns` keyed by grid key. Keys are **strings, not
characters**: a big map may need more than 26. Two locations connect when their cells share
a side, no diagonals; there is no edge list. `sim/config.py::grid_layout` and
`Scenario::gridLayout` derive x/y and edges and refuse ragged rows, a key placed twice or not
at all, and a disconnected map. The client payload is unchanged — x, y and `edges` are still
sent — so only the JSON's shape moved. The reason is the physical game: a map is location
cards laid edge to edge, a game definition becomes a layout you can reproduce from letters,
and a road list has no physical form. grid12's derived edges equal its old hand-written list
in order, which is why no parity fixture moved. **Ids stay names** (`ashford`), not keys:
they are in the database, `empire_start` and the logs.

**Two Valleys is game option 106** ("Map": 0 Twelve Towns, 1 Two Valleys). 5x3 with empty
cells; Ferrygate is the only link between the valleys; Dunmarrow and Ironwick produce; the
Empire starts Dunmarrow 3, Brindle 1. Every other parameter is baseline's. **It is kept as a
design case, not to be rebalanced** (the user's call, 2026-12-05): MonoLoc wins 5% against
Mist2 with locations scored (39% on grid12), Monolith 24% against Mist (34%). The Empire is
shut in the west valley — it averages 0.8 of the six locations from Ferrygate east, and the
rebels take Ferrygate in 40% of games. **`Game::scenario()` loads lazily**, because table
options live in the database and BGA's docs do not promise them in the constructor; every
call site is `->scenario()`, not `->scenario`. `Stats::MAP_NUMBERS` / `sim/stats.py`
record the map as a `limited` table statistic, so BGA's numbers can be split by map.
`selfplay.php` and `zombie_sweep.php` take `twovalleys` as an extra word; the simulator
takes `--scenario twovalleys`.

**A pile of decoys is not a claim** (2026-12-05, Decision 5 in `design.md`). The rebels
need card *presence* above 0 to resolve, not just cards: a decoy pile tied an empty
garrison 0-0 and handed the Empire the location. The sweep leaves a decoy-only location
with no troops open likewise. **The phase must not leak it**: `Rules::offeredResolutions`
enters Resolve, and fills its public `resolvable`, from every *seeded* location; the rebels'
client narrows the list from the faces only it has (`Resolve.claimable`) and `canDeclare`
enforces it. Skipping the phase on presence would tell the Empire every pile is a bluff.
`claim_needs_presence` is a simulator-only scenario field so `sim/replay.py` can replay
logs from before the rule — table 984120 resolves a decoy pile — and the old rule is a
strict superset, so newer logs replay identically under it.

**The state box shows the deck's composition and what is face up** (2026-12-05): from
`scenario.deck`, and counted from face-up cards on the board. Never the face-down cards or
the hand, for either side — both see identical numbers. The user's framing: only what is
visible, which a player taking notes would know anyway.

**The manual says "location" for a place on the map**, and reserves *town* and *city* for the
two legend entries about what those are and what they do. Three words for one thing is the
failure the Vocabulary decision exists to prevent.

Done:
- BGA Studio project `ironandwhispers`, deploying cleanly over SFTP with a client build.
- Full rules simulator, bots, 209 tests, an exploration notebook, and a batch runner.
- **The PHP port**: `dbmodel.sql`, `Scenario`, `Rules`, `Bots`, `Board`, `View`, `Game`,
  and the game states. See *How the port is put together* below.
- **TypeScript client**: board from the map JSON, drag-and-drop placement, staged turns,
  supply and network drawn on the board, a log with a line per action. A town draws its
  cards as **two stacks** — face down with a height, face up with a height and the presence
  they total, individual values on the tooltip. Laying every card out made a well-seeded
  town enormous, and the row's only readable property was its length. The Insurgency is
  still *sent* its own face-down cards and is simply not shown them: once a card is down it
  is down, and remembering the board is part of the game. Town boxes are a **fixed
  120x104** whatever they hold, framed by an SVG silhouette — `img/town.svg` for an
  ordinary town, `img/city.svg` for a producer — fetched at setup and inlined. The files
  are editable in a drawing app; both put the *shoulder*, where the roof meets the walls,
  at y = 26 of 104, and `.iaw-town`'s top padding depends on that. **The frames are
  recoloured by rewriting the markup, not by CSS** (`BoardView.frameMarkup`): a drawing app
  writes colour as an inline `style`, which beats any stylesheet rule, so the CSS approach
  worked only for the hand-written first drafts that used presentation attributes. The
  convention is that **white and black are the game's colours** — they become the fill and
  stroke of whoever holds the town — and any other colour is left alone, so detail lines
  and gradients survive. `img/README` says this to whoever opens the files, and the same
  convention drives `img/pawn.svg`, the Empire troop marker, which resolves white and black
  to the Empire's purple instead. Every log line is prefixed `T${turn}:` from inside its
  `clienttranslate` literal.
- **The town box reads spatially**: rebels down the left (face-down stack above face-up),
  Empire down the right (pawn and count, then supply over the town's own contribution),
  production mark beside the name. Which side a number belongs to is legible from where it
  sits before the number is read. **A staged change reads the same on both sides** —
  `.iaw-troop-delta` and `.iaw-card-delta` share one rule and differ only in colour, each
  sitting beside the number it changes. **With one deliberate exception**
  (2026-09-14): `.iaw-build-delta`, the troops about to be raised, is pulsing Empire
  purple at 14px. A build is the only change the Empire *creates* rather than moves, and
  it is the step being decided while it is on screen. It is also tracked apart from
  `troopDelta` because the two used to be summed — a town raising one troop while three
  marched out read "-2", and the choice just made vanished into the arithmetic. The rebel marker used to be `.iaw-town-pending`, a
  grey strip across the bottom of the box with no styling attached to its `pending` class;
  a real game found that nobody could see where their cards were going. The Insurgency's
  turn box now also lists one line per staged card, in placement order — "+2" says how many
  and not which, and which is the whole decision; the order matters too, since the last card
  onto a town is the top of its pile and the first thing a look reads.
- **Presence is drawn as a gold disc wherever it is read** (2026-09-14), by
  `presenceHtml` in `src/ts/presence.ts` — the rebels' pile and revealed totals, the
  chips arriving above a town, the hand, the zoomed card, the placement list, the help
  legend. It was a green box on a card stack and nothing at all on the Empire side, which
  said presence was a rebel quantity; it is the quantity the two sides are *compared* in,
  so it now looks the same in both hands and belongs to neither colour. The disc's other
  job is to separate presence from a **count**: a stack shows how many cards and what they
  are worth, and before this the two numbers looked alike. A count of pieces — pile height,
  garrison size — stays plain. The Empire's unknown pile total is a `?` in the same disc,
  not a greyed one: the shape promises a number belongs there, and what the Empire is
  missing is the number rather than the presence. **The garrison is a disc too**: while a
  troop is worth 1 presence the count *is* the presence, so there is one number and the
  pawn beside it says they are troops. `BoardView.garrisonHtml` puts the plain count back
  alongside the disc the moment `unit.presence` is more than 1, when the two part company
  and both are wanted — how many pieces are standing, and what they are worth. That is open
  question 2's lever, and the display is already waiting for it.
- **`MINIMAL_TOWNS` in `BoardView.ts` hides the Empire's supply arithmetic in the town
  boxes** (2026-09-14, currently on): the network badge and the town's own contribution,
  the two lines a real game found nobody was reading. A build-time constant rather than a
  game preference — it exists so the fuller version comes back in one line, not because it
  is a choice to make often. Nothing it hides is unavailable: the army list carries each
  network's numbers and still turns red over the ceiling, and troops under notice still
  pulse with what they are about to lose. Revisit if a second display option ever makes
  simple-versus-full a real choice for players.
- **An army list beside the board**, one entry per Empire supply network: a large pawn, the
  network named for the town holding most of it with its load in the title line —
  "Gallow Army (4/6)" — and under it "4 troops using 4 supply of 6 available from 3 towns."
  It turns red when the army is over its ceiling, title line included, so the list answers
  "is anybody over their ceiling" without reading a sentence per army. **The town count is
  of towns that actually contribute**, not of the network: a town the rebels have won stays
  in the network and feeds nothing, for ever, so counting it would make the sentence lie.
  Where the supply comes from is the other half of a cut line — an army of four drawing on
  three towns loses a third of its ceiling with the first town it gives up. The point is the *split* — a
  cut line is the most consequential thing that happens to the Empire and was otherwise
  legible only by comparing twelve supply badges. The name breaks ties by hashing the
  network's membership, so it is arbitrary rather than alphabetical, stable while the army
  is, and reshuffles when the army changes; randomising per render would make it unreadable.
  **Hovering an entry lights that network on the map** — its towns in Empire purple with the
  glow the blue selectable states use, and the roads between them brightened. It brightens
  rather than recolours because a supplied road is already purple and already *is* the
  network; the question a hover answers is only which of the two. The listeners are
  delegated from `#iaw-armies` and the highlight is re-applied by name inside
  `renderArmies`, because the list is rebuilt on every board change — a dozen times on a
  full refresh — and anything bound to an entry would not survive one notification.
- **Every frame in the side column opens with its name in blackletter**
  (`.iaw-frame-title`): Playing Rebels/Empire, Turn Status, Armies, Last Turn, How to Play. Five
  boxes of small type ran together, and the titles are what make the column a list of
  things rather than a wall. Blackletter is not a reading face, which is the point — a
  title in it is scanned for *which box this is* and never mistaken for the contents, and
  it is why `.iaw-army-load` breaks back out to a sans face for its digits. The titles
  replaced the small uppercase headings on Last Turn ("The Empire's last turn") and Rules
  Summary: whose turn it was is legible from the lines under it. **The first frame is
  titled for your side** — "Playing Empire", on a band in the side's colour, see below —
  because the asymmetry is the thing worth never losing track of. The rules summary at the
  foot is "How to Play Empire" in the column and "You Are Playing the Empire" on the
  full-screen start card, the other place `primerHtml` is drawn. A banner in BGA's title bar
  saying the same thing was tried and taken out: it was a third place to say one sentence.
  Naming the side only in the rules summary, at the foot of the column, then turned out too
  quiet for anyone returning to a window (2026-10-12). `Armies` is a
  transparent grouping frame around the existing panels rather than a box of its own, and
  it is hidden outright when the Empire has no troops left standing — a heading over an
  empty box says less than nothing.
- **The side column reads top to bottom in the order you need it**: the game state, the
  zoomed card, the turn summary with the Insurgency's hand inside it, the armies, what the
  opponent did last turn, and "How to Play Rebels/Empire" at the foot. **The game state's
  title is a solid band in your side's colour** (2026-10-12) — "Playing Rebels" in
  blackletter, then turns, deck and the rebels' hand in small sans — with the numbered
  turn order under it. A two-account playtest with two windows side by side could not
  tell which was which. Moving the whole side frame to the top was tried first and
  rejected: that space is too valuable for a rules summary. The cards and
  the list of where they are going are one decision, so they share a frame; the Empire has
  no hand frame at all and reads the rebels' card count off the state box.
- **The phase list is numbered explicitly** (`list-style: decimal`). It was already an
  `<ol>` and rendered without numbers, because BGA's reset strips list markers. It is
  separate from the prose primer so the two can be hidden independently — the phase list
  changes constantly and belongs with the counters, the primer never changes.
- **A card you pick up says so.** Clicking a hand card sets `selectedCard`, which was never
  passed to `renderHand`, so selection changed nothing on screen and players reported that
  click-then-click "did not work". It always worked; it just said nothing. Selection now
  outlines the card and draws it large in `#iaw-zoom`, with Escape to drop it.
- **Both stacks on a town are clickable** and open the pile in order, top first. The rebels
  see the total of their own face-down pile and the Empire sees `?` — saying what is unknown
  beats leaving a gap. This reversed a decision: memory was judged clerical rather than
  strategic, since the player who keeps notes should not beat the player who does not. The
  server always sent the Insurgency its own faces (`View::pileView`); only the client
  declined to draw them, so nothing about hidden information changed.
- **What the opponent just did persists rather than animating.** Ghost arrows on the roads
  they marched, their agents greyed above the towns they landed in, and the same lines
  their own staging panel showed them, in `#iaw-last-turn`. An animation plays once and is
  gone, and in a turn-based game you often arrive after it played — the instinct to add a
  "show again" button is the tell that the information should not have been ephemeral.
  Animation is deferred to issue #4 as polish, not as a carrier of information.
- **Staged agents are drawn face up straddling the bottom edge of their target town**, on
  `#iaw-overlays` rather than inside the town box: `.iaw-town` is a fixed 120x104 with
  `overflow: hidden`, so anything drawn in the box is clipped. Half in and half out reads as
  *arriving* rather than as part of the town, and clears the bottom row, which carries the
  face-up stack and the supply contribution. Live staging pulses gently. **The opponent's last turn pulses
  hard — to twice its size and back — until the player clicks or presses a key anywhere**
  (2026-12-08, `Game.callAttention`): its cards, its arrows (pale Empire purple again, grey
  since the tile redesign) and a small faded pawn per troop it built, in the cards' place.
  It used to sit still on the principle that history should, and was missed; the marks
  stay once the pulsing stops. Each chip carries a tooltip saying which
  of the two it is, which needed `pointer-events: auto` on the chips — the layer itself
  ignores the mouse. That costs a small dead spot on the town's bottom edge.
- **The zoomed card floats over the side column rather than sitting in it.** As a frame it
  shoved the turn summary and the armies down the page every time a card was clicked. It is
  deliberately *not* a BGA popin: a popin dims and blocks the board, and selecting a card
  then clicking a town is the whole interaction — the popin would block the second half of
  it. Closing runs an `onDismiss` callback, so a card opened by selecting it is also put
  down, while a card opened to be looked at has nothing to undo. On a narrow screen it has
  nowhere sensible to go; that is deferred with the rest of the mobile question (issue #17).
  It is vertically centred on the column, bordered in heavy black with rounded corners so it
  reads as a *card* rather than another frame, and **only the side column dims behind it** —
  the board stays bright and clickable, because select-a-card-then-click-a-town is the whole
  interaction.
- **Most specific target wins inside a town box**: stack, then garrison, then the town. The
  cost is that the garrison's pixels stop being a build or march target, and that is the
  right trade — opening a card you did not want costs a dismissal, taking an action you did
  not want can cost the whole turn.
- **A BGA popin's close button destroys its DOM**, which is what `replaceCloseCallback`
  exists for. Both dialogs kept one instance and so opened exactly once, then silently did
  nothing. They are rebuilt on every open instead. Anything using `ebg.popindialog` needs
  this.
- **Prose draws the pieces it names** (2026-09-28). Every mention of a troop, agent, location,
  city or presence in the primers, the cheat sheet, the turn order, the card and troop details,
  the resolution card and `rules.html` carries the mark beside the word — at every mention, by
  choice, not just the first. In the client the text says `${troop} troops` and
  `Help.withIcons` swaps the placeholder for the real pawn/silhouette markup or the board's own
  CSS made small; placeholders rather than markup so translators see `${troop}` and the `_()`
  literal survives extraction. The SVGs arrive after first paint, so `Game.setup` redraws the
  primer, phase list and start card when `loadFrames` resolves. In the manual an icon is
  `<svg class="ic ic-troop"><use href="#art-pawn"/></svg>` (or `<i class="ic ic-agent">`,
  `ic-presence`), always followed by a word joiner; the `ic-` prefix is because `.town` was
  already the board picture's class and swallowed the first attempt.
  **`tools/sync-rules-art.mjs` regenerates the manual's `<symbol>`s from `img/*.svg` on every
  build**, between `art:begin`/`art:end` markers — the hand-copied city had already drifted
  from the file. `tests/test_icons.php` lints both halves. The town and city icons are hard to
  tell apart at letter size; that is the real art, not a bug.
- **The Rebels have a logo, `img/rebels.svg`, and it is their card back** (2027-01-01): a monk's hood
  with a wavy dagger and a quill crossed over it, in a ring. It is on every face-down stack, chip and
  card, and to the right of "Rebels" in titles (`sideMark.ts`), where "Empire" gets the pawn, white on
  its own purple band. It is a CSS background and is not recoloured. A stack drops the logo while cards
  are being staged onto it: with a garrison there too, the tile has no room for both. The letter-sized
  agent icon in prose keeps its stripes, since the logo is unreadable at 10px.
- **`rules.html` is the player's manual** (2026-09-20, issue #6), published at
  https://scotfree.github.io/ironandwhispers/rules.html by GitHub Pages from `main`'s root
  (2026-10-22) — every push to `main` updates it. `misc/gamehelp.wiki` is the condensed
  version for BGA's `Gamehelpironandwhispers` wiki page, and links there, split out of the old
  `ironandwhisper.md` along with `design.md`. One file was the rules *and* the design
  rationale, and the player-facing half could not carry sentences like "an earlier version
  measured 99.7% Empire wins". Four sections: the idea, a board part-way through a game,
  the pieces, the rules. **HTML rather than Markdown, deliberately and with permission** —
  the board picture is a live render whose every mark is a link into the explanation of it,
  which GitHub's Markdown sanitizer would strip (no `<script>`, no `<svg>`, no image maps).
  It is **written for a physical game** — a printed board, a deck you shuffle, tokens you
  move — with a components list and a print stylesheet: A4, `break-inside: avoid` on the
  picture and on every legend entry, a page break before the pieces and before the rules.
  The picture inlines the real `img/*.svg` silhouettes as `<symbol>` definitions with no
  fill or stroke of their own, so one drawing serves an ordinary town, an Empire-held one
  and a rebel-held one by inheritance — `<use>` shadow content cannot be reached by a CSS
  selector, but inherited properties do reach it. The state it shows is chosen to put every
  mark on screen at once *and* be legal: one army of four towns feeding exactly eight
  troops, and a detachment of three in Larrow cut off and starving. Its numbers come from
  `scenarios/baseline.json` and `maps/grid12.json`; nothing reads them automatically, so
  they are the one thing in it that can drift.
- **"How to play" links to the manual; the `?` opens the cheat sheet.** They used to be the
  same dialog — two differently-named controls doing one thing, with `rules.html` reachable
  only as a text link at the bottom of it. The button on the side reminder is now an
  ordinary `<a>` to `rules.html`, which is also what fixes the full-screen start card:
  that renders the same `primerHtml` markup, and its copy of the button never had a
  handler, so a click on it only closed the card. An anchor needs no wiring anywhere. The
  start overlay's click-to-dismiss skips clicks on that link, because removing the card
  mid-click can cancel the navigation it was asking for.
- **The turn order shows the whole round, both sides** (2026-09-23), eight steps from the
  rebels' resolve to the Empire's starvation, the other side's half greyed but present.
  It used to list only your own three or five, which answered "what do I do now" and never
  "what happens after I do it" — and the thing it now puts permanently on screen is that
  **resolution comes first on both sides**, which two logged games were lost to not seeing.
  `setPhase` takes an absolute index into that list, so a step belonging to the side that
  is not you can be lit: `Resolve` sets 0 or 3 from `args.side` whether you are active or
  not, `InsurgencyTurn` sets 1 for watcher and player alike, and `EmpireTurn` sets 4 for a
  watcher because which of its steps the Empire is on is never notified.
- **A resolution is announced full-screen, and then kept on the board.** `Help.showResolution`
  is the same shape as the start card — a plain fixed backdrop, not a popin, dismissed by
  any click or key — showing both presences as pips, who won and what they scored, tinted
  with the winner's colour, while `BoardView.setResolving` marks the town itself in red.
  The board then keeps the two numbers under the town's name (`BoardView.resultHtml`)
  **on the most recently resolved town only** (2026-09-24), because an announcement plays
  once and in a turn-based game you often arrive after it played: the same argument that made
  the opponent's last turn persistent rather than animated. Kept on every resolved town for
  the whole game they were clutter, and forced every garrison small. Which town was last is
  the `last_resolved` global, sent as `lastResolved` in `getAllDatas`, since arriving late
  usually means a page load. The card is tinted with the winner's colour at 32%, the same
  mix a held town's frame takes. `resolvedCardPresence` and `resolvedTroopPresence` were
  already stored, sent and kept on `TownView` — nothing had ever drawn them.
- **The garrison is a stacked token**: the pawn at 28x37 rather than 16x21, with its
  presence pip underneath instead of beside it, and this turn's marks — the build `+1`, the
  march delta, the starving `−N` — beside the pip. They were a third row once, and the fixed
  box clipped them out of sight without anybody noticing for a release. The Empire's column is a narrow strip down
  the right of a fixed 120x104 box, so stacking buys the piece real size out of height that
  went unused once `MINIMAL_TOWNS` removed the supply arithmetic. The town carrying the
  **result line** draws it small and inline instead: the result is the thing to read there,
  and the two together do not fit. Every other resolved town keeps the large token.
- **The board is square tiles that touch, with no roads** (2026-12-05). 120x120 tiles, no
  gap, 14px of table round the edge; the silhouette keeps its 120x104 proportions at the
  top of the tile, so the shoulder at y = 26 still holds, and the 16px strip under it is
  where staged and ghost agent chips sit — across the bottom edge would be on top of the
  tile below. An Empire network is a light purple ground on its tiles and *one* outline
  round the whole network, never across the joins inside it, so a cut line shows as the
  outline closing across the gap. Highlights are inset rings rather than glows, because a
  glow spills onto the touching neighbour. Empty cells draw nothing: bare table. **Arrows
  are short (44px) and centred on the shared edge**, sideways ones low in the strips under
  the silhouettes, vertical ones right of centre at 78% of the tile, the count on a token at
  the tail. The item below describes the gap-and-road board and is history.
- **March arrows point at the town they arrive in.** The head was `markerWidth="4"` against
  `stroke-width: 8` — the default `markerUnits` being multiples of stroke width — so it drew
  **32px** wide in a gap between two horizontally adjacent boxes that is only
  `150 - 120 - 12 = 18px`. The head was nearly twice the length of its line and spilled back
  over the source, which reads as an arrowhead at the base. It is now sized in
  `userSpaceOnUse` (so the ghost arrows at stroke 6 stop getting a different head for no
  reason) and the line runs `ARROW_OVERLAP` px *inside* the target's box. The head
  was then doubled to 30px (2026-09-28) because 15 read too small, accepting that it can
  cover the count label in a tight gap. That needed the
  arrows moved out of `#iaw-roads` — the first child of the board, painted under every town,
  whose frames are opaque — into `#iaw-arrows` above them. The count label stays in the gap
  rather than at the line's midpoint, which is now inside a town.
- **Prose lives in `src/text/*.md`**, compiled to `src/ts/primers.generated.ts` by
  `tools/build-text.mjs` as part of `npm run build`. `*.md` is excluded from the deploy, so
  it is compiled in rather than fetched; the generated file is committed and emits
  `_('…')` **literals**, because BGA finds translatable text by scanning the deployed
  `modules/js/Game.js` and `_(someVariable)` extracts nothing. The Markdown subset is
  paragraphs, `**bold**` and `*italic*` — a dependency for that would be more code than the
  converter. Edit the `.md`, never the generated `.ts`.
- **The `?` cheat sheet is the legend and nothing else** (2026-09-23). It opened with four
  paragraphs of rules that said what `rules.html` says at more length, so two places had to
  be kept current and one of them would always lose. What is left is the thing it does
  *better* than the manual: the legend draws the **real** components, so it cannot drift
  from the board, where the manual's picture is hand-built and can.
- **A `?` at the right-hand end of the title bar opens the cheat sheet** (`src/ts/Help.ts`),
  four paragraphs and a legend of every icon. It is **not** a status bar action button:
  `removeActionButtons()` runs on every state change and would take it with it, so it lives
  in `#iaw-help-corner`, added once to `#page-title`. The legend draws the *real* components
  — the silhouettes fetched from `img/`, the pawn, the same stack and badge markup the board
  uses — so it cannot drift from what is on screen, and every number in the text comes from
  the scenario. It links to **`rules.html`, which ships with the game** —
  `${g_gamethemeurl}rules.html`, beside `img/`. It used to link out to GitHub because `*.md`
  is excluded from the deploy and the rules were not on the BGA server; an HTML manual is
  not excluded, so there is no external site and nothing to configure.
- **Troops march one at a time, like pawns** (2026-12-08). Click a town, click a neighbour:
  one troop goes and the hand is empty again; or drag the pawn across, which is the same
  gesture. It replaced a mode in which each click on a neighbour sent another troop and you
  clicked the source again to leave it. **Sending a troop back the way it came takes that
  march back** rather than staging a second — the only thing it could mean, since an
  arriving troop may not march on (`EmpireTurn.moveOne`). While marching, a click on the
  pawn is a click on its town, not the troop details. A drag start only marks targets and
  must not redraw the board, which would replace the element being dragged.
- **Supply follows the staging** (2026-12-08). `BoardView.setProjection` takes the troops
  as the staged turn will leave them, and while it is set the network tint and outline, the
  army list and the starving pulse are all drawn from that board — a march that repairs a
  line clears the warning at once, one that cuts it shows two armies at once.
  `BoardView.supplyState` mirrors the engine's `required_losses` / `_attrition`: a network
  carrying a mark that is still over its ceiling starves this turn, one over without a mark
  is going short, one under is clear. A network over its ceiling is outlined **red**. Without
  a projection (the Rebels watching) it is the server's marks, as before.
- **Each tile shows its own supply as a small number top left** (2026-12-08), as a printed
  tile would: on every location whoever holds it, struck through at 0 once the Rebels win
  it. The network total stays in the army list. `MINIMAL_TOWNS` still hides the rest.
- **The client caps a march at the troops that may actually leave.** `EmpireTurn.projected`
  counts arrivals, and marching was staged against it, so the client offered marches the
  server refused on commit — a real game lost a turn to "fenn has 3 troops, tried to move 4"
  after a troop had been walked into Fenn on the same turn. `EmpireTurn.marchable` is the
  right question: the garrison as the turn began, plus anything *built* there, less what is
  already staged out. The asymmetry is the rule itself — movement is simultaneous, so an
  arriving troop cannot march on, while production is applied before movement, so a new one
  can. `willLook` uses the same function, because a troop that may still march is exactly
  one that held still. Pinned by `test_a_troop_that_arrives_this_turn_cannot_march_on` in
  both engines.
- `#iaw-table` is `flex-wrap: nowrap`. It wrapped, which silently dropped the whole side
  column — turn state, armies, hand — below the board whenever the play area was narrow.
- **On a narrow screen the map and the side column are two panels you swipe between**
  (2026-10-22, issue #17). A container query on `#iaw-shell` — the game area's width, not the
  window's — turns `#iaw-table` into a snapping horizontal scroller below 700px: the map panel
  exactly the board's 440px, the column 30px short of full width, so whichever is out of view
  peeks in from the edge. `gameinfos.jsonc`'s `game_interface_width.min` dropped from 740 to
  520 to match, so BGA scales a phone to about three quarters rather than half. Squeezing
  both side by side was rejected: everything shrinks past use. Selecting a card and then a
  location now spans the two panels on a phone; that is the accepted cost.
  **Three layouts since 2026-12-05**, chosen by `Game.watchWidth` measuring the board,
  because its width now depends on the map: side by side when the board and the column's
  220px minimum fit; **stacked**, the column under the board at the board's width, when they
  do not but the area is 700px or more — Two Valleys (628px) on an ordinary laptop, the
  user's choice over swiping on a desktop; and the swipe panels below 700px. Two Valleys on
  a phone is still wider than the panel and scrolls inside it — `game_interface_width.min`
  is 520 and raising it shrinks every map on phones, so it was left.
- **190 PHP tests** against SQLite, plus `tests/selfplay.php` for cross-engine comparison.
- **Heuristic bots** on both sides, and a solo game against one.
- **`GlobEmpire`, the bot that plays the way the game is played well** (`sim/bots.py`,
  `Bots::globEmpireTurn`), and game option 101 to choose between it and the heuristic bot
  in a solo game. It beats the heuristic Insurgency **64%** of the time where the old
  Empire bot managed 0.5%. See *The Empire bot that works* below.
- **`MistBot`, the same treatment for the rebels** (`sim/bots.py`, `Bots::mistInsurgencyTurn`),
  and game option 102 to choose between it and the heuristic rebels in a solo game. It
  takes **100% of 300 games** off `GlobEmpire` at baseline, mean score 5.8 to 0.2. See
  *The rebel bot that works* below — and read every Empire number above it as a statement
  about the opponent it was measured against.

Not done, in rough order of how much it hurts:

- **The *heuristic* Empire bot does not understand supply when marching.** `empireMoves`
  marches toward attractive piles without checking what abandoning a town does to the
  ceiling, so it routinely walks itself into starvation and donates the points. `GlobEmpire`
  was written because of this and does not share the fault; the heuristic bot is kept as the
  port's reference implementation and as the weaker opponent.
- **The Insurgency bot has now had the same treatment, and it reversed the scoreboard.**
  `GlobEmpire`'s 64% was against the heuristic rebels; against `MistBot` it wins nothing.
  The old bot is kept as the weaker opponent and as the port's reference implementation,
  but every figure in this file measured against it is "how well does the Empire do
  against a mediocre rebel", not balance.
- **The Empire is still the weaker side, though less than it was.** Under capture-only
  scoring `GlobEmpire` takes 0% against `MistBot`, and real play agreed. With location value
  on (option 103) MonoLoc takes 39% against Mist2. Of four human-against-human option-103
  games (October 2026) the Empire won one. Hand size and the starting garrison are both
  spent as levers (see the notes above each); the next are still **graded cards** and
  **troop presence above 1** — open question 2.
- **`GlobEmpire`'s certainty test does not survive graded cards.** It resolves when troops
  beat `revealed + pile height x the best card in the deck`, which is exact at baseline
  where cards are 0 or 1 and useless at `graded36`, where every face-down card is assumed to
  be a 3 and almost nothing is ever certain. It plays legally there and wins 0%. Putting
  graded cards back means giving it a quantile or expected-value test instead.
- No animations. The box art is in the Metadata Manager (2026-10-22); the in-game art is
  the SVG silhouettes in `img/`.

**The tie-breaker** (2026-10-09): locations won, then presence still on the board, then the
Empire — so no game is a draw. `Rules::tiebreak` / `engine.tiebreak`, written to
`player_score_aux` as locations x 10000 + presence x 100 + 1 for the Empire and split back by
`tie_breaker_split` in `gameinfos.jsonc`. `sim.run` and `selfplay.php` report "on tie-breaker"
where they used to report draws. Monolith against Mist goes to it a quarter of the time, and the
rebels win nearly all of those on locations.

**The turn counter was frozen at page load** until 2026-09-12. The round advances at the
end of the Empire's turn (`Game::incRound`) and nothing told the client; `notif_deckCount`
re-rendered the clock with `gamedatas.round` from setup. The round now rides along with the
deck count. Worth remembering as a shape: anything the client caches from `getAllDatas` and
never hears about again will be wrong for the rest of the game.

**A GPT that plays the Insurgency lives on the `gpt-experiment` branch**, in `gpt/`, parked
2026-09-14. Not part of the game — nothing in `sim/` or `modules/` imports it and
`tools/deploy.json` excludes it on both branches. Karpathy's ~1,500-parameter
dependency-free GPT, cloned from MistBot and then improved with policy gradient, reaches
+5.33 margin against `GlobEmpire` where MistBot gets +5.57; the same reinforcement budget
from random init reaches −0.12, worse than a random rebel. The finding worth carrying
back to any future bot work is that reward alone farmed the *weakest* opponent in the
pool. `gpt/RESULTS.md` has the tables. The trained weights are gitignored and exist only
on the machine that made them.

**An Empire GPT lives on the `gpt-empire` branch** (2026-10-12), branched from `main` with
`gpt/` brought over. It makes MonoLoc's two strategic choices — which certain win to resolve
and where the army goes — with MonoLoc doing the rest. `notebooks/gpt_empire.ipynb` walks
through the encoding and both losses and trains it: a clone agrees with MonoLoc on about 80%
of choices and wins 30% against Mist2 where MonoLoc wins 41%; short policy-gradient runs have
not moved it. `main`'s `.gitignore` hides `gpt/`; that branch lifts the rule.

**Both GPT bots are game options** (2026-12-10, branch `gpt-rebels`, deployed to Studio from
`gpt-bga` = `gpt-rebels` + `grid-maps`): option 101 value 5 is the Empire GPT (MonoLoc with what to
resolve, gambles included, what to claim and where the army goes chosen by the model —
`Bots::gptEmpireTurn`), option 102 value 3 the rebel GPT (`Gpt::rebelTurn`, the whole turn). Each is
trained by self-play in `gpt/selfplay.py` — the rebels ~1,500 weights (width 8), the Empire ~4,700
(width 16, from the overnight width test); `gpt/weights/*.json` are the shipped
weights, compiled into `modules/php/GptWeights.php` by `tools/build-gpt-weights.mjs`, and
`tests/test_gpt.php` pins the PHP to the Python decision for decision on 350 positions a side (`python
-m gpt.parity` regenerates the fixtures after new weights). **Twelve Towns with locations scoring
only**, enforced by `startcondition`: a town's identity is its token's position, so the models know
one map, and they were trained with option 103 on. Shipped weights (second set, 2026-12-10) came from 11 hours of self-play and a cross-play of
the final checkpoints; `gpt/RESULTS.md` has the tables. Measured in PHP self-play, 300 games: the rebel
GPT beats MonoLoc 21.5 to 4.3 (99%), the Empire GPT edges Mist2 by 0.8 a game, and GPT against GPT is
level. The Empire barely improves with more training or width; its limit looks like how few of the
choices MonoLoc leaves to the model. **Logs are saved with the bookmark in `tools/save-log.html`** (2026-12-28), clicked on the table's Studio page; the file goes in `logs/`.
**Beating off an attack scores since 2026-12-30** (Decision 13): under Counterforce the pieces destroyed pay whoever
destroyed them, attacker or holder; the location's own value is still only for taking it. `defence_scores` in the
simulator, on by default and off only to replay logs whose `gameEnding` lacks `defenceScores`. Every Counterforce
win rate and GPT recorded before that date belongs to the old scoring. `gpt/lessons.py` tries other moves in a logged
game's positions and nudges the Empire GPT to the better ones; why that failed under the old scoring is in `gpt/RESULTS.md`.
**The mixed rebel deck is game option 108** (2026-12-29, Decision 14 in `design.md`): one 3, three 2s, 27 ones, 29 decoys, the
same 60 cards and 36 presence. Decks other than the scenario's own live in `data/decks.json`; simulate with `--set deck=mixed`,
and `gameEnding` carries the deck so a log can be replayed. The shipped GPT rebels read a 2 or 3 in hand as a 1 (`max_card`).
Both GPTs see a pile as what is face up plus 1 a hidden card (`encoding.looks_like`), not the most it could hold, which a 3 in the
deck would triple. **`agpt1` is a separate "Advanced GPT" pair training on this deck** (started 2026-12-29 from `cf8-rebel` and
`cf7-empire-best`), and separate bots on BGA: **E-AGPT** (101 value 7) and **R-AGPT** (102 value 5), `agpt` in the simulator and
logs, weights `gpt/weights/*_advanced.json`, exported as `rebel-advanced` and `empire-advanced`. The GPT entries are unchanged.
They play `agpt4`'s weights (2026-12-30), the first pair trained since beating off an attack scores: the Empire's hopeless
attacks fell from 1.7 a game to 0.15. MistForce still beats it, and it is no better than `agpt2` against either Mist bot (`gpt/checkpoints/README.md`).
Both need Counterforce, locations scoring and Twelve Towns; the mixed deck is advised, not enforced.
**Every bot turn names its bot in the log** (`Game::botLabel`, on `cardsPlaced` and `empireMoved`): its name, a stamp of the bots'
code and a GPT's weights. `sim.replay` prints it and compares against it; `node tools/bot-code.mjs --find <stamp>` gives the commit.
It can be read in a log by anyone at the table, so nothing about a hand may go in it.
A real game against either is checked with `sim.replay logs/<table>.json --compare
--insurgency-bot gpt` (or `--empire-bot gpt`): the GPT's turns must match exactly, which is parity on
a real game, and a person's turns show beside what the bot would have done. `sim/` imports `gpt/` only
there, lazily, so the simulator still runs without it.
The rebel GPT plays against MonoLoc to the end of the deck, about 20 rounds, piling the last cards on
one location it never resolves; a person facing it gets a long game.

**Not new mechanics, for now** (2026-09-23). The game reads as close to playable, and the
balance hole five logged games keep showing — a human Empire that concentrates and declines
every contested location holds the rebels' *scored* total near zero — is parked rather than
patched. Issue #1 records why: a location the rebels win denies its supply for ever, and the
cards spent on it were unrecallable anyway, so the exchange is a trade rather than a dead
end. Whether it is a trade worth playing is a table question. **Graded cards and troop
presence above 1 (issue #2) stay the sanctioned levers**, because they are parameter edits.

**Location value is an experiment behind game option 103** (2026-10-03, Decision 11 in
`design.md`, plan on issue #1). With it on, the winner of a resolution also banks the
location's `value` from `maps/` — 1 everywhere for now, deliberately separate from supply —
symmetric, and the end-of-game sweep pays it too. Off is capture-only scoring exactly as
before, and `scenarios/baseline.json` keeps `location_value: false`; simulate it with
`--set location_value=true`. Rescoring old bot games says no Empire bot plays for ground,
so a value-aware Monolith is the next instrument — as a *new* bot, keeping Monolith as is.

**`design.md` carries the release plan and the deferred-ideas list.** *Path to Release* has
one line per thing needed for alpha, beta and full release, each marked whether it was verified
against the code and BGA's own docs or whether the authoritative answer is BGA's. *Next Steps*
is split into **tier one — complexity without a new mechanic** (presence above 1, more than one
resolution per turn: a parameter edit or a relaxed limit, so the cheap experiments) and **tier
two — changes that move a mechanic**. The split is the useful axis because some of these are a
line in `scenarios/` and some are a different game.

**Letting the rebels hold cards is now game option 104** (2026-10-06, Decision 6 in `design.md`).
It was listed here as a relaxation that is not one, because Decision 6 makes the deck a clock and
pile height noise. A **constant draw** (`hand_size` every turn, whatever was held) keeps the clock
exact — the game ends when there is nothing to draw — so only the noise argument stands, and it
is a measurement now rather than a veto. Hand unbounded; placing nothing is legal; no bot holds
yet. Simulate with `--set rebels_hold_cards=true`.

**One thing that looks like tier one and is not quite.** Lifting the one-resolution-per-turn cap *is* a fair relaxation — Decision 4's reason for it
is rate-limiting, not a mechanism — but it would accelerate board-shrinking, which already ends
games around turn 8 of 20, so measure game length and not just win rate.

**Deferred work lives in GitHub Issues**, not in this file:
https://github.com/scotfree/ironandwhispers/issues, labelled `design`, `balance`, `ui`,
`bots`, `playtest`, `deferred`. This document and `design.md` record decisions and
the reasoning behind them; the tracker holds what has not been done. An issue here carries
the *why* — why it is parked, what it would cost, what it interacts with — in the same
voice as the design doc, because that is what makes it worth reading a month later.

**The Studio lobby shows the project name, and that is correct** (issue #16, closed
2026-09-13). Studio lists games by folder name — `ironandwhispers` — and `game_name` does not
drive that list. BGA staff on the question: *"When a game is first released to Alpha, the
name will appear as `<gamename>_displayed` for the first 24 hours or so, but after that
point it will be updated by the translation system"*
([forum 21424](https://forum.boardgamearena.com/viewtopic.php?t=21424)); the same thread
says not to worry about the Studio name, which is not public-facing. **The real name arrives
via the translation system at alpha.** Do not ask support to rename anything. The `name`
field in the metadata manager's Game infos tab is the internal identifier, not a display
field.

**Text metadata has moved out of `gameinfos.jsonc` and some fields there are now ignored.**
The metadata manager owns it, and "Reload game informations" warns about deprecated fields.
Ours has never been audited against that warning — see issue #15.

## Deploying

```bash
./tools/deploy.sh              # build the client, then sync changed files
./tools/deploy.sh --dry-run    # show what would transfer (skips the build)
./tools/deploy.sh --watch      # re-sync on save; run `npm run watch` alongside
./tools/deploy.sh --delete     # prune server files that no longer exist locally
./tools/deploy.sh --no-build   # skip the client build, for PHP-only changes
```

**The first deploy of the port must use `--delete`.** The skeleton's `PlayerTurn.php` and
`NextPlayer.php` are still on the server, and BGA discovers state classes by scanning
`modules/php/States/`. They declare state ids 10 and 90, which are now `InsurgencyTurn`
and `NextTurn` — leaving them there means duplicate state ids.

`./tools/deploy.sh` runs `npm run build` first, because `src/` is excluded from the upload
and what actually ships is the compiled `modules/js/Game.js` and `ironandwhispers.css`.

**The deploy syncs the working tree, not git** — an untracked file in the root or `img/` goes
to BGA. Box art, a `.xcf` and the title image went up that way on 2026-10-22 and had to be
deleted over SFTP. Art and anything else that is not part of the running game lives in
`misc/` (`misc/art/` has the box and title art and the scripts that render them). Run
`git status` before a deploy. Never `--delete` blindly either: the server also holds BGA's
own `_ide_helper.php` and `bga-framework.d.ts`, and `.original` copies the Studio makes when
testing minified files, which a pruning deploy would remove.

- Host `1.studio.boardgamearena.com`, port **2022**, user `scotfree`, remote dir
  `/ironandwhispers`.
- **Login is by SSH key**, `~/.ssh/bga_studio_ed25519`, named by `ssh_key` in
  `tools/deploy.json`. The public half is uploaded in the
  [Studio control panel](https://studio.boardgamearena.com/controlpanel).
- Config and exclude list: `tools/deploy.json`. Only the game files and the shared JSON
  reach BGA — `sim/`, `tests/`, `notebooks/`, `tools/`, `misc/`, `src/` and `*.md` are excluded.
- First run creates `tools/.venv` (paramiko) automatically.

**The key replaced password login on 2026-11-02**, because the password stopped working some
time after 2026-10-22. A BGA email mentions passwords deactivated after a security breach;
that is the suspected cause, unconfirmed, and the email did not appear to include this account.
Uploading a key permanently disables password auth on the account, so there is no going back.
The key has no passphrase, because it is used only for this account and the deploy runs
unattended. A key would also let the deploy script drop Python and
paramiko for about fifteen lines of shell around `sftp -b`; that has not been done.

---

## The framework generation gotcha

This skeleton differs from zoomquest in ways that will bite:

| zoomquest | this project |
|---|---|
| `gameinfos.inc.php` | `gameinfos.jsonc` (also gameoptions, gamepreferences, stats) |
| `zoomquest.game.php` | **gone** |
| `zoomquest.view.php` | **gone** |
| `zoomquest_zoomquest.tpl` | **gone** — DOM is built client-side |
| loosely typed PHP | namespaced PHP 8, `declare(strict_types=1)` |
| transition strings | state classes returned by class name |

Specifics:
- Namespace is `Bga\Games\IronAndWhispers`; `Game extends \Bga\GameFramework\Table`.
- State classes live in `modules/php/States/`, extend `GameState`, declare `id:` and
  `type:` via constructor named arguments, mark handlers `#[PossibleAction]`, and
  **return the next state's class** (`return NextTurn::class;`).
- `setupNewGame()` returns the starting state class.
- Services are injected: `$this->bga->notify`, `->playerScore`, `->counterFactory`,
  `->debug`.
- `bga-framework.d.ts` (58KB) ships in the repo — real type definitions for the client
  API, which is otherwise thinly documented. The main practical argument for TypeScript.
- `src/` holds the client source; `npm run build` compiles TS → `modules/js/Game.js` and
  SCSS → `ironandwhispers.css`. **Never edit those two by hand** — `tools/deploy.sh` rebuilds
  them before every sync, so edits there are silently overwritten.
- `misc/` is BGA's designated non-deployed directory.

---

## Repo layout

```
rules.html             the player's manual: printable, a live board with every symbol
                       linked to its explanation. Ships to BGA with the game
design.md              Decisions & Constraints, measurements, rejected alternatives
                       (the source of truth for design)
data/units.json        presence / movement / peek per unit type
data/cards.json        presence value per card type
maps/*.json            geography: a grid of location keys, towns keyed by them
scenarios/*.json       references a map, sets the knobs. `baseline` is the game;
                       `flat`, `graded36`, `blind`, `flat_blind`, `graded36_blind`
                       are controls, kept so the measurements can be re-run
sim/                   Python rules engine, bots, tests, human play interface
tests/                 PHP tests, and a stub of the BGA framework to run them against
notebooks/             exploration.ipynb + build_notebook.py that generates it
tools/                 deploy script and config
misc/print/            The Game Crafter print files: build.py renders them, check.py
                       checks them against the template; output in misc/print/out/
modules/php/           BGA game logic
modules/js/Game.js     compiled client — build output, do not edit
src/ts, src/scss       client source
```

Map and scenario are split so the same board can run at many parameter settings without
duplicating the graph.

## The simulator

```bash
sim/.venv/bin/python -m pytest sim -q            # 209 tests (4 skip: two-person logs)
sim/.venv/bin/python -m sim.run --games 500      # batch runner
sim/.venv/bin/python -m sim.run --games 500 --bots glob   # the good Empire bot
sim/.venv/bin/python -m sim.run --games 500 --bots glob --insurgency mist   # both good bots
sim/.venv/bin/python -m sim.run --games 500 --bots monoloc --insurgency mist2 --set location_value=true
sim/.venv/bin/jupyter notebook notebooks/exploration.ipynb
```

`sim/play.py` gives a `Table` you can drive by hand from a notebook or REPL, playing either
side or both, with the board rendered per-player so hidden information stays hidden. Useful
for checking the PHP against a known-good position.

Two venvs on purpose: `tools/.venv` is paramiko only and stays light because deploy runs
constantly; `sim/.venv` carries the scientific stack.

---

## How the port is put together

The layering exists so the rules can be tested without a database and the hidden
information has exactly one gate.

| file | job | knows about |
|---|---|---|
| `modules/php/Rules.php` | the rules, as pure functions over plain arrays | nothing |
| `modules/php/Bots.php` | the heuristics, also pure | Rules and Scenario |
| `modules/php/BoardView.ts` | drawing only; computes networks from the board itself | nothing server-side |
| `modules/php/Scenario.php` | loads `data/`, `maps/`, `scenarios/` via the generated `Material.php` | the JSON, compiled |
| `modules/php/Board.php` | every read and write of `iaw_town` and `iaw_card` | the database |
| `modules/php/View.php` | what each side may see | Rules' shape |
| `modules/php/Game.php` | setup, sides, scoring, `getAllDatas` | all of the above |
| `modules/php/States/` | turn structure and notifications | all of the above |

`Rules.php` is a direct port of the pure logic in `sim/engine.py`. It returns *plans* —
`planMoves` gives departures and arrivals, `peekPlan` gives look counts, `revealFromPile`
names the cards to turn over — and the state classes persist them. If the two disagree, the PHP is
wrong.

**Turn application lives in `Game`, not in the state classes.** `applyInsurgencyTurn` and
`applyEmpireTurn` do the work; the state classes are thin adapters that call them and
return `NextTurn::class`. That is deliberate: a bot takes its turn by calling the same
methods, so it is held to the same validation and emits the same notifications as a person.
It also sidesteps the question of whether a hand-constructed state object gets the
framework's services injected — it does not have to, because nothing hand-constructs one.

**The state machine** is four states plus the framework's own:

- `Resolve` (12) — `actResolve(town)` or `actSkipResolve()`. Entered from `NextTurn` before
  either turn state, and only when `Rules::legalResolutions` finds something: a state whose
  only legal answer is "no" is a click for nothing. It applies the resolution at once and
  returns the mover's turn state — **even when that was the last open town**: the final turn
  plays out (2026-10-06), so warned troops still starve. Only the rebels go straight to
  `NextTurn`, since they have nothing left to place. It used to end the game mid-turn, which
  skipped a starvation the simulator applies in tables 974986 and 976296; `sim/replay.py`
  replays those two as they happened.
  The Empire is offered this phase nearly every turn, because a garrison can always close
  the town it stands in, empty or not; that is board-shrinking, and it is a real move.
- `InsurgencyTurn` (10) — `actCommitTurn(placements)`. The whole hand in one action,
  because placement is one simultaneous decision.
- `EmpireTurn` (11) — `actCommitTurn(produce, moves, disband)`. Building, marching,
  automatic looking, and attrition last.
- `NextTurn` (90) — upkeep: refill the hand, detect the end, hand over to the other side.
  This is `prepare_turn()`; it runs *before* a player is asked for anything, which is why
  the hand refill and the end of the game both live here. **A bot's turn happens inside
  this state**, in a loop: only a human needs a state of their own, because only a human
  has to be asked.

`Game::toMove()` is a global mirroring `GameState.to_move`, set by each turn state before
it returns to `NextTurn`. Seat order does not decide who starts; the scenario does.

**Data model.** Town geography is never stored — ids, labels, coordinates and adjacency
come from the map JSON. `iaw_card` carries `card_location` (`deck`, `hand`, or
`town:<id>`), `location_order` (**0 is the top of a pile**), and `empire_seen`.

`empire_seen` is the whole face-down/face-up distinction: a town's *pile* is its cards with
`empire_seen = 0` in `location_order`, and its *revealed* area is the rest. Looking sets the
flag; resolution sets it for everything in the town at once. BGA's `Deck` component is not
used — it models a deck plus hands, and this needs a dozen ordered piles with stable card
identity.

**Hidden information** goes through `View::forSide` and nowhere else. Only the face-down
pile is secret:

- The **Insurgency** placed every card, so it sees everything, face down or not.
- **Everyone** sees the face-up cards beside a town and the *height* of the face-down pile.
  That is why `cardsRevealed` is a `notify->all` carrying real faces, and why it is correct.
- A **spectator** is simply somebody with no hand and no face-down vision.

Card **ids** are public: they reveal nothing about type, the Empire already gets them from
`getAllDatas`, and the client needs them to match a card turned over to one on screen. The
public placement notification therefore carries ids and no types; the Insurgency's client
fills the faces in from the hand it already holds.

## The Empire bot that works

`GlobEmpire` in `sim/bots.py`, ported to `Bots::globEmpireTurn`. It is not a cleverer
search than the heuristic bot — it is a *different objective*. The heuristic bot plays for
points and marches at the tallest pile it can see; this one plays for **ceiling**, and
collects points as a by-product of resolving towns it was already safe in. It is a
transcription of how the game is actually played well at a table, and it takes the Empire
from 0.5% against the Insurgency bot to **64%**.

The rules, in the order the turn applies them:

1. **Resolve only a certain win.** `worstCase = revealed presence + pile height x the best
   card in the deck`. Resolve if `troop presence >= worstCase`, ties included, and never
   otherwise. Peeked cards need no special handling — a look moves a card face up, so it is
   already in `revealed` and already counted exactly.
2. **Richest certain win first**, tie-broken toward a production town, whose ownership
   survives the garrison marching away.
3. **An empty town is a certain win worth nothing, and worth taking anyway**: it locks the
   ground, its supply and its production for the rest of the game.
4. **Expand in a wave** into every free adjacent town the spare troops can certainly hold,
   preferring a *seeded* town to an empty one — same supply, and the presence is free. One
   move at a time, re-deriving the options after each, since every move changes the network.
5. **Rescue or withdraw, never dribble.** A garrison behind by `GLOB_RETREAT_MARGIN` or more
   is either reinforced to a certain win in one motion or pulled out entirely. Half a relief
   column loses the column as well as the town.
6. **Build to the ceiling the march is about to create.** The march is planned *before*
   production is chosen, so "you may build past the ceiling if you will reach the supply
   this turn" needs no special case — by then the new ceiling is a fact.
7. **Name attrition losses that do not cut the line** in `disband`. It is the first code
   anywhere to use that argument.

Two things about it worth keeping:

**The retreat margin is large, and that is not a fudge.** `worstCase` assumes every
face-down card is the best in the deck, and the baseline deck is 40% bluffs, so a pile that
*could* beat a garrison by two usually does not. A sweep over 500 games per setting puts the
Empire at 44% at a margin of 3, 60% at 4, 64% at 5, 66% at 6, 59% at 8 and 46% at 14 — a
broad plateau, not the cliffs these sweeps usually find. The default is 5. Note the
tradeoff: a *small* margin makes for a livelier game — at 3 it is 44%/44% with both sides
scoring around 3.1, where at 5 the Empire wins more but both scores fall and one game in
five is a draw. The bot wins partly by shrinking the board.

**The port is checked position by position, not just statistically.** 300 random boards run
through both engines produce byte-identical resolve, produce, moves and disband. That is a
stronger check than `selfplay.php` can give and it is how the two were reconciled: at 1000
games the win rates looked 4 points apart, and at 3000 they agree (PHP 63.1% / 19.6% / 17.2%
against the simulator's 64.1% / 18.5% / 17.4%, mean scores 2.79/1.92 against 2.84/1.89),
with rounds and towns-per-side matching to two decimals throughout. The lesson is the usual
one: when scores are small integers and a fifth of games are draws, win rate is a noisy
statistic and the score means settle an argument faster.

`tests/test_glob.php` and `sim/test_bots.py` pin each rule above to a named test, and
`sim/parity.py` regenerates `tests/fixtures/glob_parity.jsonl` when the bot changes
deliberately — the simulator is the specification, so it is the PHP that moves.

### Glob2: a tighter leash on isolated garrisons (2026-09-15)

`Glob2Empire` in `sim/bots.py`, ported to `Bots::glob2EmpireTurn`, game option 101 value 2.
GlobEmpire's own numbers say it loses to Mist — 0% (issue #18) — and three logged human
games against Mist said why: a garrison the main army can reach tolerates a deficit up to
`GLOB_RETREAT_MARGIN` (5) before reacting, which is right for a bluff but leaves a garrison
with nobody next door to send it help standing there long after Mist's cheapest attack
(clear it by exactly one) has already landed. Two games where the Empire held one blob
scored 5-0 and 6-0; the one where it scattered into five lone garrisons lost 7-2, one
garrison at a time.

Glob2 is GlobEmpire with a second, much tighter margin — `GLOB2_ISOLATED_MARGIN` (1) — for
any garrison outside the Empire's main component (the network holding the most troops).
Inside the main army nothing changes; a lone outpost reacts to the first real threat instead
of waiting to be sure, since there is no safety in numbers out there to wait for. It does
not fix the loss — 300 PHP games are still 0%/100% against Mist and Mist2 alike — but it
does suppress how much the Insurgency collects doing it: mean Insurgency score drops from
5.8 to about 4.4 in both the simulator and the PHP port. **Issue #18 is not closed by this**;
the underlying problem — the Empire's worst-case test cannot tell a precise "clear by one"
attack from noise, because both look identical from information the Empire is entitled to —
needs a probabilistic certainty test (issue #13) to actually close, not a margin.

`tests/test_glob2.php` and the `test_glob2_*` cases in `sim/test_bots.py` pin the isolated-
margin behaviour against the same board with and without the tighter leash. No parity
fixture yet — regenerate one with `sim/parity.py` if this bot is tuned further.

### ImperialMonolithBot: one army, never beaten where it stands (2026-09-29)

`ImperialMonolithBot` in `sim/bots.py`, ported to `Bots::monolithEmpireTurn`, game option 101
value 3. Written from the logged human games in issue #18 rather than from a sweep: the three
human Empire wins were one body of troops walking onto piles it could certainly beat, every
factory building every turn, nothing ever left where a visible pile could take it; the loss and
the draw, and both of Glob2's logged losses, were single troops held in front of real piles.
Glob2's main-army retreat margin of 5 assumes MistBot's bluff rate, and a person stacking real
cards takes each such troop for a point (table 975612, where four of Glob2's seven exposed
positions are the four garrisons it lost).

Rules, in order: resolve a certain win (Glob's rule); pull back anything a visible pile could
beat, **retreat margin 0**, falling back onto rebel-won ground if nothing else is safe; march
the army — the largest garrison — onto the richest pile it is certain to beat, leaving one
troop on ground already won; walk everything else toward the army; put single-troop pickets
only on towns with no cards, while the army's network could not feed the factories' output;
build to the ceiling (Glob's), but never onto a pile the new troops could lose to.

**Against Mist it takes 37%, loses 37%, draws 26% (3000 games, both engines agree to a
point), where Glob2 takes 0%. Against the heuristic rebels, 90%.** Read the scores as well:
both sides average under one point a game. It wins by not losing — Mist denies the ground
and never feeds the army a pile, and the board shrinks to a standoff around round 11. That is
issue #1's parked concern showing up in the bots rather than a bot defect.

Checked three ways, which is the template for the next bot: win rate in the simulator; the
exposure test in `sim/test_replay.py`, run on every Empire position in `logs/` (zero exposed,
Glob2 seven of seventeen); and parity — `tests/test_monolith.php` against 300 random boards
from `sim.parity --bot monolith`, plus a one-off check on 609 positions from simulated games,
all identical. Agreement with human Empire turns in the logs is not yet a useful measure: the
only human Empire log is the dispersed 2-2 game, and the three wins it was written from were
never kept raw.

### MonoLoc: the Monolith, playing for ground (2026-10-12)

`MonoLocEmpire` in `sim/bots.py`, ported to `Bots::monolocEmpireTurn`, game option 101 value
4. **With location value on (option 103) the Monolith wins 0.6% against Mist2.** It was built
to win by not losing, which capture-only scoring rewards. It resolves about three times a game
while Mist2 claims nine. The four human Empire games played with location value claimed seven
to ten locations each, and MonoLoc is what they did:

1. **Claim before the army moves.** Every open location a single troop can certainly hold gets
   one, richest first, so there is something to resolve next turn. A picket may leave won
   ground to do it, provided no network ends up shorter of supply than it already was.
2. **Rebel-won ground can be walked through.** The Monolith would not cross it, so once the
   rebels held a ring of locations its army was shut out of the rest of the board.

Everything else is the Monolith's, retreat margin 0 included: a claim the rebels answer with a
taller pile is withdrawn, and the cards they spent on it stay put. **39% against Mist2 and 38%
against Mist over 500 games, PHP self-play 41%**, about six locations a side, a third of games
level on points. Letting pickets claim is what moves it (4% → 18%); the passable rebel ground
takes it the rest of the way. A retreat margin of 1, building past the ceiling, heading for an
unheld factory and capping the number of claims were all tried and dropped; the numbers are in
the class docstring. Under capture-only scoring it plays level with the Monolith.

Checked the Monolith's three ways: parity on 300 random boards (`tests/test_monoloc.php`, fixture
from `sim.parity --bot monoloc`; it decides differently from the Monolith on 210 of them, so the
fixture exercises the new code); `sim/test_bots.py` pins each rule; and agreement with the human
Empire turns in `logs/`, now that there are enough of them to mean something. It marches into
38% of the locations a person marched into, against the Monolith's 27%. No bot matches a whole
human turn more than one time in thirty, which says more about people than about bots.
`php tests/selfplay.php 500 monoloc mist2 locations` runs it with option 103 on.

## The rebel bot that works

`MistBot` in `sim/bots.py`, ported to `Bots::mistInsurgencyTurn`, chosen in a solo game by
game option 102. Where `GlobEmpire` plays for **ceiling**, this one plays for
**geography**: every rule in it is a question about where the troops are rather than how
many points are on the table. It takes **every game** off `GlobEmpire` at baseline, where
the heuristic rebels lose 63% of them.

The rules, in the order the turn applies them:

1. **Cash everything already won, richest first.** The rebels placed every card and troops
   are public, so a win is certain *by inspection* — there is no `worst_case` here and
   nothing to gamble on, which is the one real asymmetry between the two bots. Score is
   the garrison overcome. Ties inside a score go to the town touching the most occupied
   towns, because that is the one that will not still be winnable next turn.
2. **A 0-point win counts.** Beating an empty garrison scores nothing and still takes the
   town out of the game, and a town the Empire can never stand in is a town it can never
   draw supply from. The mirror of `GlobEmpire` taking an empty town for the same reason —
   and the reason games against Mist end around round 9 rather than 21.
3. **Take the lead where the Empire cannot answer it.** Spend the fewest cards that clear
   the garrison by exactly one, biggest card first, and prefer the town with the fewest
   troops *adjacent* — a lead only survives if no relief column can walk into it before
   the next resolution. Then repeat, re-deriving the board, while the hand can still
   afford another whole lead.
4. **Never half-commit.** A lead the remaining hand cannot complete is not attempted at
   all: the Empire scores every card in a town it wins, so half a lead is a donation.
5. **Seed empty ground beside a garrison that can spare a troop** (two or more — one troop
   marching out abandons its own town), one card each, biggest adjacent force first.
6. **Spend the bluffs where a pile will be believed**, one at a time, re-reading the board
   between each: empty towns beside troops first, then the town closest to level, where
   one more card changes what the Empire thinks it is looking at. **Never** an empty town
   no troops can reach — the bluff is spent on an audience of nobody — unless the hand has
   nowhere else legal, since the whole hand must go out (Decision 6), in which case the
   nearest town to any troops takes it.

Two things about it worth keeping:

**It uses no randomness at all.** Every tie breaks on the board — adjacency, then town id —
so the bot is a pure function of the position. That is what makes the parity fixture sharp:
a disagreement with the PHP is a real disagreement rather than a different seed, and both
engines can be compared on placements card for card and in order, not just on a win rate.

**Beware what it says about the Empire.** `GlobEmpire` at 64% and at 0% is the same bot;
only the opponent changed. Anything measured against the heuristic rebels — the hand-size
sweep, the starting-garrison sweep, the retreat-margin plateau — is a statement about that
opponent, and worth re-running against Mist before it is trusted. PHP self-play agrees with
the simulator: 300 games at 0.3%/99.0%/0.7% and mean scores 0.26/5.66, against the
simulator's 0%/100% and 0.2/5.8.

`tests/test_mist.php` and `sim/test_bots.py` pin each rule above to a named test, and
`sim/parity.py --bot mist` regenerates `tests/fixtures/mist_parity.jsonl` — 200 random
boards, each with a hand, on which both engines must produce the same resolution and the
same placements exactly.

### Mist2: lead with the richest garrison, not the safest one (2026-09-15)

`Mist2Insurgency` in `sim/bots.py`, ported to `Bots::mist2LeadTarget`, game option 102 value
2. `mistLeadTarget` sorts by fewest troops in reach first, on the theory that a lead only
survives an Empire that cannot answer it. Against a human Empire that never breaks its army
up, that rule always points at the far edge of the map — the only place with few adjacent
troops is wherever the Empire is not — so three logged human games saw the rebels "win" six,
four and one *uncontested empty* towns for zero while the Empire's actual garrison went
untouched (issue #18, games 1 and 2). The third game showed richness works instead: the
Empire reinforced Kirn from one troop to three, and the rebels' own clear-by-one rule took it
a second time anyway, for a bigger prize at no extra cost.

Mist2 swaps the two keys: richest garrison decides first, and `mistAdjacentTroops` only
breaks a tie between two equally rich targets. It does not stop attacking defended ground; it
stops avoiding it. This does not change the win rate against Glob (still 100%) or against
Glob2, since neither bot yet leaves anything genuinely undefended to find — see Glob2 above
— but it is the correct half of the same fix, and the one to keep once a future Empire bot
gives it something real to aim at.

`tests/test_mist2.php` and the `test_mist2_*` cases in `sim/test_bots.py` pin the richness-
first ordering against boards where the two rules disagree. No parity fixture yet.

## Statistics (2026-09-30)

`stats.jsonc` defines 36 **table** statistics — none per player, because the bot has no player
row and a player statistic could not record its side of a solo game. 17 are shown to players
(length, how it ended, scores, territory, where points came from, the Empire's economy, agents
and decoys placed); 19 are `"display": "limited"`, for developers, and answer the balance and
bot questions in issue #18 (ties, 0-point wins, dispersal, the largest garrison, single troops
lost, first battle round, looks, decoys captured, warnings and losses, which bot played).

**One list, two recorders, held together by tests.** `modules/php/Stats.php` is the only place
the game writes a statistic, at five moments — setup, a resolution, a placement, the end of an
Empire turn, the end of the game. `sim/stats.py` counts the same names at the same moments into
`GameState.stats` (empty on a `clone()`, so bot planning never counts). `python -m sim.run` and
`php tests/selfplay.php` both end with the same table of per-game means, so the two engines can
be read side by side — they agree within noise at 1000 games — and either can be read beside
what BGA reports from real games. The test stub's `TableStats` loads `stats.jsonc` and throws on
an undefined or uninitialised name, so every PHP test also checks nothing is misspelt.
`tests/test_stats.php` and `sim/test_stats.py` pin the identities (scores, territory adding to
12, rebel points = battle + starvation, exactly one ending).

## Testing the PHP

```bash
php tests/run.php              # all of it
php tests/run.php rules        # only files matching "rules"
php tests/selfplay.php 1000                   # bots against each other, for the win rate
php tests/selfplay.php 1000 heuristic         # the old Empire bot, for comparison
php tests/selfplay.php 1000 glob heuristic    # the old rebel bot, for comparison
php tests/selfplay.php 500 monoloc mist2 locations   # with option 103 on
php tests/zombie_sweep.php                    # zombie vs zombie, seeds x options 103/104
```

`tests/selfplay.php` is the check the unit tests cannot give. They prove the PHP does what
it was written to do; self-play asks whether it does what the *specification* does. Run the
same heuristics over the same scenario in both and the distributions should agree:

Different RNGs mean comparing distributions, not games, and 1000 games pins a rate to
roughly ±1.6 points — so agreement at that level is consistent with a faithful port rather
than proof of one. It catches drift, not subtlety. Re-run it after any rules change; it
has agreed to within a couple of points after every one so far, which is the main evidence
that `Rules.php` still matches `engine.py`.

**Three classes of Studio-only bug are now caught locally, all by making the harness
stricter rather than by testing more.** `tests/support/framework.php` pre-creates a decoy
`card` table, because BGA's database already has one and `CREATE TABLE IF NOT EXISTS`
against it is a silent no-op; and its `Globals::inc` throws on a global that was never set,
exactly as BGA does. Each was found by a deploy, and each now fails a test instead. When
the Studio surfaces something the tests missed, tightening the stub is usually the fix.

The third is **`tests/test_notifications.php`, which lints the seam between the two
languages**: every name the PHP sends through `notify->all`/`notify->player` must have a
`notif_` handler in `src/ts`, and every handler must have something that sends it. It is a
source lint rather than a behavioural test, because the client is TypeScript and cannot be
exercised from here — and it is the only place the two halves are compared at all.
`troopsStarved` had no handler for as long as attrition has existed, so after any
starvation the board showed troops that were gone for a whole opposing turn; nothing
catches that at runtime, because BGA logs an unregistered notification to the console and
the notification's *message* still appears in the game log, so the game looks fine. Its
second check — handlers nobody feeds — caught a blind spot in the lint's own file glob the
first time it ran, which is the argument for writing both directions.

**`tests/test_game.php` also pins that the client is told troops as they stand**, town by
town, for both notifications that move them. The rebels choose what to resolve against the
board the Empire left them, so an evacuated location has to read as evacuated: winning an
empty place for nothing is a legitimate outcome, but only if they could see it coming.
`empireMoved` was already correct, since its payload is built from the array the departures
and arrivals were applied to.

`tests/support/framework.php` is a small stand-in for the parts of the BGA framework this
game touches, backed by in-memory SQLite. It is not an attempt to reimplement BGA — it
exists so the real `Game`, `Board` and state classes can be run without deploying. It
loads the actual `dbmodel.sql`, rewriting the MySQL-isms, so a schema change that breaks a
query breaks a test rather than a table on the Studio.

`tests/test_rules.php` mirrors `sim/test_engine.py` case for case. `tests/test_game.php`
drives whole games and checks the invariants that matter: every town resolves, the deck is
an exact twelve-turn clock, all 36 presence is accounted for, scoring conserves what was
committed, and no public notification ever carries a hidden card.

**PHP is not installed system-wide.** `~/.local/bin/php` is a standalone static build
(static-php-cli, PHP 8.4.23, single file, no Homebrew). If it goes missing, fetch another
from `https://dl.static-php.dev/static-php-cli/common/`.

## Open questions for a human

1. **The Insurgency can only score where the Empire chooses to stand.** Capture-only
   scoring means its presence is worth nothing in a town the Empire never garrisons — a
   real game ended with 28 presence across four towns scoring zero. The Empire's answer is
   to take empty towns and never contest a stacked one, which is board-shrinking with
   teeth now that resolution also locks supply permanently. **Intrinsic town values** are
   the long-deferred counter and the thing most likely to fix it: if a town is worth points
   to whoever holds it, the Empire cannot ignore a seeded town and the rebels' 28 presence
   buys something. Town supply is a natural place to hang it.
2. **Put the graded cards and troop presence back.** This is now the top of the list
   rather than a someday item. Several sessions of real play have the Empire losing badly,
   and the two subtler levers tried instead — hand size and the starting garrison — are
   both measured and both spent. Troop presence is the one that moves what a garrison is
   *worth*: at presence 1 a lone troop is beaten by two cards, at presence 3 it takes four.
   Graded cards are what make peeking mean anything and what turn a lone-troop attack into
   a bet. See the CRITICAL note on why 0% is expected without them. The last
   roughly-even settings are in the git history at `dedba1a`; expect to re-tune rather than
   restore, since the rules have moved a long way since.
3. **Bots on BGA.** Solo works locally and the framework supports automata
   (`addAutomataPlayerPanel`, `solo_mode_ranked`). Whether BGA permits a bot opponent for a
   game with no published solo variant is unknown and unresearched. Nothing stops it in
   Studio.
4. **Dropping troop movement**, considered and parked 2026-09-03. Kept because the analysis
   was expensive: it is a *swap*, not a deletion — production requires presence and presence
   comes from marching, so the Empire would be welded to its start; production would have to
   become "any town you hold or are adjacent to". The cost is the move-or-look tradeoff.
   The risk is that board-shrinking becomes the Empire's only line. Test in `sim/` first.
5. **Pending resolutions and retreat.** Resolution-first stops you cashing out on arrival,
   but not your opponent punishing an arrival. A declared-but-not-yet-resolved marker would
   also let the Empire *withdraw* a garrison rather than lose it — ceding the town and its
   supply but saving the troops. More state on the board; a genuinely good decision if the
   state is worth it.
6. **Deck order as a mechanic.** Piles are physical — a face-down stack and a face-up area —
   which leaves room for shuffling a town, burying a card, or turning a revealed card back
   down. Nothing designed; the structure is there for it.
7. **Engineers and rebel sabotage.** Production being a town property leaves room for Empire
   units that convert a town into a producer, and Insurgency cards that attack supply or
   production. Noted, not designed.
8. **Side-swap matches.** A full match is arguably two games with the sides traded. Sides
   live in `player.player_side` from game option 100; nothing implements the swap.
9. **The simulator cannot tell you whether a decision is interesting.** Graded cards were
   added on the theory that they make peeking richer, and the measured value of peeking
   *fell* — because the Empire bot collapses every pile into one expected-value number and
   marches at the biggest. Per-card variance actually tripled, so each look genuinely
   carries more. When a change is about decision texture rather than balance, the bots are
   the wrong instrument and the answer has to come from a table.

## Decisions & Constraints

The full set with reasoning is in `design.md` under *Decisions & Constraints*. The
ones a PHP port is most likely to break:

- **Troops are spent at resolution** (Decision 3). See CRITICAL above.
- **Production is a per-town property, and needs the Empire to *hold* the town.**
  `Rules::empireHolds` / `empire_holds` is the test: troops there, or having won it at a
  resolution. A garrison on the spot is not required, so a factory the Empire has taken
  keeps building once the garrison leaves — but an empty town nobody has taken builds for
  nobody. Dropping the check entirely handed the Empire a free second factory it had never
  been near, which is what a real game caught. Supply does not cap production either.
  The rebels *winning* a town stops it for good — which is what makes a production town
  worth taking. The old rule was "one troop
  per turn in total, anywhere the Empire already stands", with a warning that per-town
  generation was degenerate (dilution becomes strictly correct and out-produces the deck).
  That warning lapsed when Decision 3 made dilution costly — a thin garrison loses its
  local fight and is scored — and `design.md` records why. Do not reinstate the
  garrison requirement: it was a chicken-and-egg that left an eliminated Empire playing out
  the clock for nothing. There is no longer a "no troops anywhere" fallback clause; it was
  written in the docs and never existed in either engine.
- **The Insurgency must place its entire hand every turn** (Decision 6). This is what makes
  pile height uninformative and what makes the deck an exact clock. It also makes the game
  length deterministic at `deck_size / hand_size` turns.
- **You may only resolve a town where you have presence** (Decision 5) — Empire needs a
  troop there, Insurgency needs cards worth more than 0 in the pile (2026-12-05; see
  *A pile of decoys is not a claim* above). Without this the Empire freezes empty
  towns from anywhere for free. **The end-of-game sweep obeys the same rule**: a town with
  no troops and no card presence is left open rather than handed to whoever wins ties, which
  otherwise filled the log with "the Empire takes it for 0" about towns nobody was ever in.
  `Rules::townIsUncontested` / `town_is_uncontested` is the test, and the end-of-game
  invariant in the tests is now "resolved *or* uncontested", not "resolved".
- **Empire wins ties** (Decision 7).
- **Resolution is a free action, once per turn** (Decision 4), taken *before* generation
  and movement, and judged on the board as the opponent left it.
- **Four ways the game ends, all of which resolve every remaining town at once**
  (Decision 1): the deck runs out, every town is resolved, the Empire is eliminated (no
  troops and no town that will build any), or both sides have a standing **offer to end**
  up. Unresolved towns are deferred, never safe.
- **The offer to end is not a pass.** A pass that skipped a turn would stop the deck
  draining, and the deck is the clock — two cautious players could stall forever, which is
  the exact failure Decision 1 was designed around. It is a standing offer, carried as a
  parameter on the turn action so it cannot be made or withdrawn out of turn, and it lives
  in two globals. Solo needs one offer, not two: the bot has no opinion, so requiring its
  agreement would mean a person could never end a game they had lost interest in.

Constraints the port itself introduced:

- **`Rules.php` stays free of the framework.** No `$this->bga`, no database, no
  notifications. That is what lets `tests/` run at all, and it is the only reason a rules
  bug can be reproduced in a second rather than a deploy cycle.
- **All player-visible filtering goes through `View::forSide`.** One function to get right
  and one function to test. Nothing else may assemble a payload for a client.
- **A zombie plays the strongest bots: MonoLoc for the Empire, Mist2 for the Rebels**
  (2026-10-22), whatever options 101/102 say, through `Game::playZombieTurn` — BGA's zombie
  level 2, declared in the Metadata Manager (`zombieModeLevel`, mandatory for alpha). It
  used to stand still as the Empire and dump the hand in one place as the Rebels. From the
  Resolve phase the bot plays the whole turn; from a turn state its resolution is dropped,
  since the person may already have resolved, and a Rebel bot's cards held back for a
  resolution that would have closed the last open location go onto that location instead.
  `tests/test_game.php` plays two-zombie games and resolve-then-leave games to the end.
- **The bot is not a player row.** `Game::BOT_PLAYER_ID` (0) exists so everything keyed by
  player id keeps working, but the framework creates `player` rows only for real people, so
  the bot's score lives in a global and its name comes from its side. `getAllDatas` puts it
  in a separate `bot` key rather than in `players`: that array is the framework's, and a
  row in it for somebody with no player record invites trouble. The client draws it with
  `playerPanels.addAutomataPlayerPanel` — note BGA's own `.d.ts` deprecation comment points
  at `players.addAutomataPlayerPanel`, which does not exist.
- **The face-down pile is the only secret.** `View::pileView` sends its contents to the
  Insurgency alone; everyone else gets ids with null types. Face-up cards are public by
  definition and go out to all.
- **`applyInsurgencyTurn` and `applyEmpireTurn` still take a `$resolve`, and a person never
  fills it in.** It is the bot's and the simulator's shape — `engine.py` applies a whole
  turn in one call — and it routes through `Game::declareResolution` exactly as the
  `Resolve` state does, so both are held to the same presence check. A human's resolution
  has already happened by the time either is reached. ("Resolve nothing" used to be an
  empty string on the wire, since BGA action parameters have no null; `actSkipResolve` is
  an action of its own and there is no string left to get wrong.)
- **Tests must derive from the scenario, not hard-code its numbers.** Changing `hand_size`
  from 5 to 3 broke seven tests that had 5, 55, 3 and 13 written into them. They now read
  `$game->scenario->handSize` and `->turns()`. A parameter change should cost one line in
  `scenarios/`, not an afternoon.
- **A bot never marches out of the town it resolves.** A person resolves in a phase of
  its own and sees the outcome first, so they may march a garrison out of a town they just
  won. A bot commits its whole turn in one call and cannot know whether those troops still
  exist — if the resolution is lost they are gone before the march and the turn is
  illegal. `sim/bots.py::_hold` and the filter in `Bots::empireTurn` are the same fix; it
  was a live bug from the day resolution moved to the front of the turn, and only surfaced
  when a random-bot game happened to walk into it.
- **Don't change state ids casually.** BGA discovers state classes by scanning
  `modules/php/States/`, so a stale file on the server is a live state class.

Two methodological notes worth keeping:

- **The "Empire premium" heuristic in the design doc does not predict balance.** Equalising
  total force does almost nothing, because capture-only scoring makes troop presence
  self-cancelling. Presence density is the knob that moves the game.
- **Measuring a mechanic inside a broken configuration tells you nothing.** Two findings
  reversed when the rules were fixed — peeking looked inert and board-shrinking looked like
  a trap; both were measured while the Empire won regardless. Re-measure after any rules
  change rather than carrying findings forward.
