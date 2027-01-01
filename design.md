# Iron and Whispers — Design Notes

**The rules live in [`rules.html`](rules.html), not here.** That is the manual a player
reads: what the pieces are, what the symbols mean, and how a turn goes. This file is the
other half — *why* each rule is what it is, what was tried instead, and what the
measurements said. Split out 2026-09-20, because one file was doing both jobs and the
player-facing half could not carry sentences like "an earlier version measured 99.7%
Empire wins".

Read this before changing a rule. Every decision below was paid for, several of them
twice, and the reasoning is the only thing that stops a fixed problem being reintroduced
as a good idea.

The design goal, for orientation: a *minimal* rule set — a small number of mechanics that
interact to produce tension and bluffing, rather than realism. The Empire acts entirely in
the open, moving troops; the Insurgency acts almost entirely in secret, seeding hidden
cards. Every rule is settled. The numbers in [Parameters](#parameters) are expected to
move; the rules are not.

---

## Vocabulary

Settled 2026-09-13, after a table found the old words confusing.

**Presence** is the one quantity the game compares. Both sides accumulate it in a town,
and at a resolution the higher total wins. It used to be called *influence* on the rebel
side and *strength* on the Empire's, which was two names for one thing in the exact place
where a player has to compare them. Where the source matters, say **card presence** and
**troop presence**; where it does not, it is just presence.

**Agents** are the Insurgency's cards, named to parallel *troops* — a vehicle that carries
presence onto the board. An `Agent +0` is a decoy: still an agent, worth nothing at a
resolution, and indistinguishable from any other face-down card.

The word *presence* previously meant something else — the Decision 5 gate on whether you
may resolve a town at all. That use is gone, because it was ambiguous anyway: it was never
clear whether it meant holding troops, holding cards, or having won the place. The three
now have their own words:

| word | means |
|---|---|
| **occupied** | the Empire has troops standing there |
| **seeded** | the Insurgency has at least one card in the pile |
| **controlled** | resolved, and won by that side |

Decision 5 therefore reads "you may only resolve a town you are in" rather than naming a
requirement after a noun.

Card *type ids* are still `influence0`…`influence3` in `data/cards.json` and the scenario
deck blocks. They are arbitrary identifiers that no player sees, and renaming them would
churn every scenario file for nothing.

### Neither side is the good guys (2026-09-22)

The word for what the Insurgency *does* is **sedition**. Not *resistance*, and not
*rumour*, which is what the manual said first and which says nothing.

The tone this is protecting: **fascists against terrorists.** Neither side is meant to be
sympathetic, and the vocabulary is the main thing that leaks sympathy. *Resistance* is the
word to avoid above all — it is reactive, which is mechanically wrong (the Insurgency moves
first by Decision 10 and acts anywhere on the map with no travel, so the Empire is the side
spending every turn answering), it is the noble reading of the same acts, and it collides
with a well-known hidden-role bluffing game. *Sedition* is a crime of words and organising
rather than of arms, it is what an Empire would call it — and the board is drawn from the
Empire's point of view, being its map, its roads and its supply — and it sits beside the
title.

The manual no longer says the Insurgency is "taking it back", which granted it a rightful
claim it does not need. It is *making the province ungovernable*, which is the accurate
description of Decision 2's denial rule as well: a town the rebels win supplies nothing and
builds nothing, for ever. They do not liberate a town, they make sure nobody can hold one.
The forced whole-hand placement points the same way — most agents are put in towns the
Insurgency will never fight for, so the population is cover.

**This must not become a second name for presence.** Sedition is flavour and nothing else.
*Unrest* is the tempting one and is exactly the trap the rest of this section exists to
close: one quantity, one word, and that word is presence.

Open, if the tone is ever pushed further: **"rebels" is the sympathetic word** and it is
everywhere — six translatable strings in the client, one in `Game.php`, and thirty-odd uses
in `rules.html`. *Insurgency* is the colder term and is already the formal name of the side.
Not changed, because it would be a sweep for a shade of meaning; noted so it is a decision
rather than an oversight.

---

## Parameters

The tunable knobs, and where the tuning pressure lives.

> **This table is the graded configuration the measurements below were taken on, not what
> is currently played.** The live numbers are in `scenarios/baseline.json`, and `rules.html`
> quotes those: cards worth 0 or 1, a troop worth 1 presence, every town supplying 2, hand
> of 3. The simplification was deliberate and is recorded in `CLAUDE.md`. Both are kept
> because a measurement is only meaningful alongside the parameters it was taken on.

| Parameter | Starting value | Notes |
|---|---|---|
| Number of towns | 12 | Average degree ~3, diameter 4–5. |
| Empire starting position | 3 troops across two adjacent towns | Board starts with no cards on it. |
| Town supply | 5 to 7, no two towns alike | What a town adds to its network's troop ceiling. |
| Town production | 1, at Everlan and Kirn only | Troops the town can build per turn. |
| Supply per troop | 2 | Divides network supply into a troop ceiling. |
| Infantry — Presence | 3 | Deliberately higher than one card so troops are "heavy." |
| Infantry — Movement | 1 | Adjacent locations per turn. |
| Infantry — Peek | 1 | Cards a stationary troop turns face up each turn. |
| Rebel hand size | 5 | Drawn and fully placed each Insurgency turn. |
| Rebel deck size | 60 | Finite, no reshuffle. Sets game length. |
| Deck composition | 24×0, 24×1, 9×2, 3×3 | Graded presence. There is no separate "dummy": a bluff is a card worth 0. |
| Town point values | none (MVP) | Capture-only scoring; intrinsic values are deferred. |

**Derived quantities**, which is where the tuning pressure actually lives:

- **Game length** = `deck_size / hand_size` = **12 Insurgency turns**. Deterministic, because the whole hand must be placed every turn.
- **Total Insurgency presence** = the deck's values summed = **51**.
- **Total Empire presence** = the whole map's supply, if the Empire ever held all of it = `(72 ÷ 2) × 3` = **108**. Unlike the Insurgency's presence this is a ceiling, not a budget: troops are no longer spent, they are limited by supply.

The Empire commands about **0.88×** the Insurgency's total force. That is deliberate but temporary: it is headroom for the network-presence change under design, which will raise the Empire's effective presence considerably. As the rules stand today it is badly Insurgency-favoured — see the measurements below.

**Card values decouple the clock from the economy.** Deck size sets game length, because the whole hand is placed every turn: 60 cards ÷ 5 = 12 turns, exactly. Card *values* set the Insurgency's economy. Grading the cards is therefore the only way to change what the Insurgency can buy without changing how long the game lasts.

> **Simulation says this premium is the wrong thing to tune.** See `notebooks/exploration.ipynb`. Bringing the premium to exactly 1.00 by lowering troop presence moves the win rate almost not at all, because capture-only scoring makes troop presence self-cancelling: weaker troops win fewer fights, but each fight the Insurgency wins is also worth fewer points, and the two effects nearly cancel.
>
> The knob that actually moves the game is **presence density** — the share of the deck that is real. At the original 50:50 the Empire won about 73% of games; balance against the current bots lands near **36 presence : 24 dummy**, roughly 60% density, and the table above now carries that.
>
> **Nobody has played any of it.** These are simulator outputs adopted as starting points, measured against bots that are not good players.
>
> **And "not good players" turned out to be load-bearing.** Every Empire figure recorded here was measured against the heuristic Insurgency, which piles presence onto the richest garrison it can see and scatters the rest at random. `MistBot`, a rebel bot that plays the geography instead — cash every town already won, take a lead only where the Empire has no troops in reach of answering it, spend the bluffs on empty ground beside a garrison — beats `GlobEmpire` in **100% of 300 games** at baseline, mean score 5.8 to 0.2, where the heuristic rebels lose 63% of them. The Empire's balance problem is therefore worse than any number above says, and a win rate is only ever a statement about the opponent it was measured against.

> **Graded cards, measured.** 1000 games per configuration, heuristic bots, current rules. `scenarios/` holds each of these so they can be re-run.
>
> | deck | total presence | Empire wins | with no peeking | peeking is worth |
> |---|---|---|---|---|
> | `flat` — 36×1, 24×0 | 36 | 44.4% | 34.4% | **10.0 points** |
> | `graded36` — 15×1, 6×2, 3×3, 36×0 | 36 | 57.0% | 55.2% | **1.8 points** |
> | `baseline` — 24×1, 9×2, 3×3, 24×0 | 51 | 12.2% | 10.9% | 1.3 points |
>
> Two things fall out, and one of them is uncomfortable.
>
> **Grading helps the Empire**, holding the economy fixed: 44.4% → 57.0%. Concentrating the same presence into fewer, bigger cards means more towns hold nothing but noise, and the Insurgency has fewer real cards to spread across twelve towns. So grading is not in itself a way to strengthen the Insurgency — the economy increase to 51 is what does that, and it does it hard.
>
> **Peeking measures as worth much less with graded cards** — 10.0 points down to 1.8 — which is the opposite of the design intent. Do not take that at face value. Each look is genuinely more informative: per-card presence variance triples, from 0.24 to 0.74. What the number really says is that *these bots* cannot cash the extra information, because the Empire bot reduces every pile to one expected-value estimate and marches at the biggest number. "There is a 3 in that town" and "that town estimates at 1.8" are the same thing to it. A human who turns over a 3 knows something categorical. The simulator can measure balance; it is a poor instrument for whether a decision is interesting, and this is exactly where it is weakest.

---

## Decisions & Constraints

Settled rules and the reasoning behind them. Recorded so they aren't silently re-litigated.

### 1. A finite deck is the clock, and exhaustion resolves everything at once

**Why:** resolution is optional and there is no pass rule, so two cautious players could otherwise stall forever. Mass resolution at exhaustion fixes this by making refusal-to-resolve useless — the pot gets cashed regardless, so declining only surrenders the timing. It also reframes resolution from "how I score" into "how I lock in a win before it can be reversed," which is a better decision to put in front of a player.

**The turn that resolves the last open location is played out** (2026-10-06). The game ends after it, not in the middle: an Empire that closes the board still builds, marches and takes attrition, so troops already under notice starve and score for the rebels. The simulator always worked this way, because it applies a turn in one call; the PHP's Resolve phase ended the game on the spot and skipped two such starvations in the first games played with location scoring, where board-shrinking ends games inside the Empire's turn routinely.

### 2. Supply is a ceiling on troops; production builds them

Two numbers per town, independent of each other:

- **Supply** — what the town contributes to a troop ceiling.
- **Production** — how many troops it can build per turn, if the Empire stands there.

A poor town can be a depot; a rich one can be unable to build anything.

**Networks.** A town is in an Empire network if the Empire stands in it, and two occupied towns are linked if the map links them. Each network's supply is summed and divided by `supply_per_troop`: that is the most troops it can keep standing. Networks pool separately, so cutting one in half gives two smaller ceilings.

**Building.** A production town raises troops up to its own production, provided the Empire **holds** it — standing in it counts, and so does having won it. Requiring troops *on the spot* was a chicken-and-egg: an Empire that lost the last troop in a factory it had already taken could never raise another there, and the rest of the game played itself out for nothing. Requiring nothing at all was worse in the other direction: the Empire drew troops out of a production town it had never been near, a free second factory it never had to take. The rebels winning the town stops it for good, which makes a production town the sharpest target on the board for a side whose scoring is otherwise capture-only. Supply is **not** a limit on building: the ceiling caps what a network can *keep*, not what it can raise, and building past it is legal — attrition settles it a turn later, with a mark on the board in between. So you may raise troops and march them out to the supply that will feed them in the same motion, and you may deliberately overshoot in the knowledge that you have a turn to find them ground. Troops appear where they were built and march from there — there is no teleporting to the front, so distance is real.

**Denial.** A town the Insurgency wins supplies nothing and builds nothing, ever again. The Empire may march back into it — the town is resolved, so it can never be contested a second time — and it will hold a line through it, but it will never feed one. This is what makes taking a town worth something lasting to a side that cannot build a network of its own: it does not capture supply, it destroys it.

**Attrition.** A network that cannot supply its troops does not starve them at once. At the end of the Empire's turn every town in a short network is **marked**, showing how many of its troops are forecast to go. If the network is still short at the end of the Empire's *next* turn, those troops starve and score for the Insurgency. Repair the line in between — take ground, or spread back out onto supply you abandoned — and the mark clears with nobody lost.

The mark is a forecast, not a reservation: what actually falls is recomputed when it falls, so moving troops moves how many are lost. **Where** they are lost is the Empire's choice, made as the last step of the turn in which they starve: it names every troop, from any town in the short army, and a turn that does not name exactly the shortfall is refused. The warning is therefore shown per army — every garrison in it pulses, and the army list carries the count — rather than pinned to towns the Empire has not chosen. Within a town there is no choice to make, because a town holds a count of troops rather than troops.

**Why the Empire chooses** (2026-09-29): losses used to come off the largest garrisons unless something named otherwise, and the human client never named anything. Choosing badly can sever a second line, so it was a real decision going unmade; and a loss that happens without a click is a loss nobody notices. It also removed a nondeterminism: the simulator broke ties between equal garrisons in Python's hash order, so the same logged game could starve a different town on a different run. Ties in the default order — which bots and absent players still use — now go by town id in both engines.

**Why:** this is the Empire's whole character in one subsystem. It does not out-fight the Insurgency, it out-organises it — and an organisation can be cut. It also produces the tension the game needs from the Empire's side: **spread for economy, concentrate for battle.** Supply is per town, so thinning out raises your ceiling; attack presence is local, so thin garrisons lose fights and are removed. The two pull against each other every turn.

> **An older version of this rule read "one troop per turn, anywhere the Empire already stands", with a warning that per-town generation was degenerate** — the Empire splits up to occupy more towns, occupies more towns to generate more, and out-produces the Insurgency deck. Per-town production is exactly what that warned against, and it is safe now for a reason that did not hold then: dilution is no longer free. A thin garrison loses its local fight, and the troops in it are removed and scored. Spreading buys economy and sells safety, which is a trade rather than a strictly correct move.

> **Balance is very sensitive to ordinary towns, and not to capitals.** Sweeping the values found a cliff: at 2.5 supply-troops per ordinary town the Empire wins about 38%, at 3.0 about 65%, with nothing in between reachable on a uniform map. Raising the *capitals* instead moved it the wrong way — concentrating supply makes the Empire fragile, because losing one node collapses a ceiling and starves an army into the Insurgency's score. The map is therefore deliberately heterogeneous, which straddles the cliff and lands near even. Treat the cliff as a property of the current bots as much as of the game: it is where their strategy flips, and a human plays the margin differently.

> **A rejected version had the network contribute *attack presence* rather than supply**, so every fight was backed by the whole army. It fails: a troop contributes the same presence wherever it stands, so there is never a reason to expose one. The Empire wins a town, parks its army there permanently out of reach, and pushes forward with a single token troop. That is the failure in Decision 3 wearing a different hat — the Empire never accepts a bad fight, and the Insurgency's only scoring route closes. Network-as-production has no such incentive, because collecting a town's supply costs a garrison that counts against the very ceiling it raises.

### 3. The loser's commitment is taken off the board; the winner's stays

When a town resolves, whoever lost has their commitment removed from the board and scored by the winner. The Empire loses a town: its troops there are taken and the Insurgency scores their presence. The Empire wins: the cards are taken and it scores their presence, and **its garrison stays**, so the town goes on carrying supply and, if it can, building.

**Why:** it reads correctly — you take the enemy's stuff — and it is one rule where there used to be two. It also means winning a town is worth something lasting rather than converting your army into points, which is what makes the Empire's game about holding a map rather than trading pieces for score.

Resolved towns are never contested again, so a town the Empire won and garrisons is permanently safe. That is deliberate: **an Empire that locks down a network of supply lines has won, and that is the Empire's thesis.** The Insurgency is not building a rival network; it is denying that any network can exist. Its counterplay is to take the junctions before they lock.

> **An earlier version spent the winner's troops too**, on the grounds that commitment should cost something. The simulator showed the opposite arrangement — troops always surviving — was catastrophic at **99.7%** Empire wins, because an Empire that keeps its army never has to accept a bad fight and the Insurgency's only scoring route closes. What reopens it here is that the Empire's troops *are* removed when it loses, and that supply gives the Insurgency a second way to take them off the board without winning a fight at all.

> **Simulation result, and a corrected earlier decision.** We first tried the opposite — troops survive resolution — on the grounds that it removes a field from the state. It makes the game degenerate. The Empire wins **99.7%** at the starting parameters, **96.7%** even at 83% presence density, and **90.8%** with a fixed force of only two troops and no generation at all. Across every configuration, under 4% of Empire presence was ever overcome.
>
> The mechanism: consumption is the only thing that makes Empire commitment cost anything. Without it the Empire fights only battles it expects to win, keeps its army afterwards, and marches on. Since the Insurgency can score *only* by beating a committed garrison, an Empire that never has to accept a bad fight closes the Insurgency's only scoring route entirely. No parameter reopens it — which is why a two-troop Empire still wins 91%.
>
> The complexity that motivated the experiment came from an earlier version of this decision in which frozen troops still anchored generation, forcing two categories of troop. Dropping *that* gives the same simplicity — one integer per town, set to zero on resolution — while keeping the budget game.

### 4. Resolution is free, once per turn, and happens *first*

Declare before you do anything else. A resolution is judged on the board as your opponent left it: the Empire cannot march in and cash out on arrival, and the Insurgency cannot place exactly enough and then collect.

**Why free and once per turn:** making it cost a whole turn is too expensive for the Empire, and impossible to price for the Insurgency, which is compelled to place its whole hand every turn (Decision 6) and so has nothing to trade away. One per turn caps the rate at two towns per round, ample for a twelve-town map.

**Why first:** because it was the last thing, and that made every resolution risk-free. Whoever declared did so with complete knowledge and no reply — the Empire marched a single troop into a lightly-held town and took it on arrival; the Insurgency dropped exactly enough presence on a garrison and cashed it in the same breath. Moving resolution to the start of the turn fixes both with an ordering rather than a restriction: what you commit has to survive your opponent's turn before you can collect on it.

The consequence worth knowing is that your opponent gets the first shot at anything you just committed. March into a seeded town and the rebels may resolve it before you can. That is the cost of advancing, and the game had no such cost before.

**Why a phase of its own.** First in the rules is not the same as first on the screen. While the resolution was staged alongside the rest of the turn and sent with it, nobody could know how it would come out while they were planning around it — so the town being resolved had to be closed to placement and closed as a march origin, and neither restriction could be explained. Taking the resolution as a separate action, applied immediately, removes both: the cards turn over, the score moves, and the board everyone then plans against is the real one. It costs the ability to change your mind, which is why it is asked for on its own.

### 5. You may only resolve a town where you have presence

**Why:** without it there is a degenerate line where the Empire resolves empty towns from anywhere, freezing the map for free, shrinking the board and forcing the Insurgency to overstack. The requirement closes it and reads correctly — you cannot force a confrontation somewhere you do not exist.

**For the rebels, presence means presence, not cards** (2026-12-05). A pile of nothing but decoys used to be enough to declare, and against an empty garrison it tied 0-0 and handed the location to the Empire, on a tie the rebels had started. That read as a rules accident rather than a decision. The rebels now need cards worth more than 0 in the pile; the end-of-game sweep leaves a decoy-only location with no troops open for the same reason. The Empire is unaffected, since a troop is always worth something. **Whether a pile is worth anything is hidden from the Empire**, so the Resolve phase is still entered, and its public list of locations still names, every seeded location, and the rebels' own client narrows the list from the faces only it is sent: skipping the phase would announce that every pile on the board is a bluff. One logged game, table 984120, resolves a decoy pile; `sim/replay.py` replays the logs under the older rule, which is strictly looser.

### 6. The Insurgency must place its entire hand every turn

**Why:** forced placement is what makes pile height uninformative. If cards could be held, you would place only when it helped, and pile growth would start to correlate with real presence — the Empire could read the board directly. Being forced to dump an all-dummy hand somewhere generates the noise the entire bluffing layer depends on.

It also makes the deck an exact clock, which is lost if the placement rate can vary.

Under Decision 9, this is less punishing than it sounds: **dummies are free to lose**, so forced placement is the Insurgency's cheap noise generator while it rations real presence.

**Relaxed behind game option 104, "Rebels can hold cards"** (2026-10-06). With it on, the rebels place any part of the hand or none of it, and draw a constant `hand_size` every turn whatever they kept — so the clock objection above is gone: the deck still drains at exactly one hand a turn, and the game ends when there is nothing left to draw, with whatever is still held never played. The noise objection is not gone but changed: a rebel who holds will tend to place decoys and keep real cards, so a pile laid early skews toward decoys and the threat moves into the hand, whose size is public. What it buys is a timing decision the rebels never had — hoard, then strike in one turn — and an answer to the forced donation in option-103 games, where the last open location soaked up every remaining card (6 and 10 points to the Empire in the first two such games). The hand is unbounded for now; a cap is one number if hoarding proves too strong. Measure it against `scenarios/baseline.json` with `rebels_hold_cards: true`; no bot holds yet.

### 6a. The Insurgency scores every Empire troop that leaves the board

**Why:** it is the same rule it always had — score the presence you take off the enemy — but it now covers two ways of taking it. Beat a garrison at a resolution and you score it. Cut the supply line that fed it and it starves, and you score that too.

**Why supply does not cap building.** It caps how many troops a network can *keep*. Making it cap production too was one word doing two jobs, and it cost the Empire a natural move: raise troops and march them out to the ground that will feed them, in one turn. It also meant a network at its ceiling had an idle factory, which reads as a bug at the table rather than as a rule. Building past it is now legal, and the overshoot is charged to attrition — which, with a turn of grace, makes it a stated risk instead of an instant loss.

**Why attrition waits a turn.** Because massing was self-defeating in a way nobody could see coming. Supply comes only from towns the Empire *occupies*, so concentrating an army destroys the supply that would have fed it: march eight troops into one town out of three and the ceiling collapses at the moment they arrive. Under immediate attrition six of them died inside the commit, between the player's turn and the opponent's, at the one point in the game where nobody is looking at the board — and the rebels then resolved the town against the two survivors.

A turn of grace makes the same move a decision instead of an ambush. Mass this turn; resolve at full presence next turn, since resolution comes first (Decision 4); then either spread back out onto the supply or accept the loss and consolidate. It also subsumes the older reason for ending attrition at the end of the turn rather than the start — a line the Insurgency cut can still be answered, with a full turn to do it in rather than the remainder of one.

The mark is public, because the networks are computed from the board and anyone can see them. An overextended Empire is visible, and the Insurgency's counter is to decline the fight and wait: resolving a town whose garrison is about to starve pays for troops that were leaving anyway.

This is what keeps the Insurgency's strategy and its scoring pointed the same way. Severing a line is the most narratively rebel thing in the game, and it would be odd if it paid nothing. It also gives the Empire a real decision with no rule attached: **how close to your ceiling dare you run?** An army at maximum loses troops the moment anything is cut; slack costs tempo and buys resilience.

### 7. The Empire wins ties

**Why:** thematic (the entrenched defender holds), trivial to implement, and easy to reason about at the table — with troops at presence 3, the Insurgency always knows it must *beat* a multiple of 3 rather than match it.

Alternative considered: ties go to whoever did *not* declare, which makes speculative resolution risky. Better in isolation, but one more thing to hold in your head, and the MVP does not need it.

### 8. Looking turns the top card face up, and it stays that way

**Why:** this self-bookkeeps, and it is what you would do with real cards. Each town has a face-down pile and a face-up area beside it. A look takes the top card of the pile and lays it face up in that area, where it stays for the rest of the game. New cards go on top of the face-down pile.

**Face-up cards still count in full at resolution.** Turning a card over tells you what it is; it does not take it out of the fight.

There is therefore no rotation to track, nothing to cap, and no such thing as a wasted look: the face-down pile holds only cards nobody has seen, so a look always buys information, and when the pile is empty the garrison has read the town and waits for the Insurgency to add more.

> **This was originally a rotating pile** — draw from the top, return to the bottom, cycle forever. It behaved almost identically, because a garrison that has cycled a pile already knows everything in it, and the simulator measured the difference at well under a percentage point of win rate. The face-up version was adopted because it is simpler to state, simpler to implement, and matches what the table looks like.

Fine print:
- Several cards placed into the same town on the same turn go on **one at a time, in the order the Insurgency chooses**, so the last one placed is the first one read. This is a real lever, not bookkeeping: it decides which of this turn's cards a garrison sees first, and it is the Insurgency's to set.
- Multiple stationary troops in one town **stack their Peek**.
- A troop must start *and* end the turn in the town without moving. Troops arriving this turn cannot look until next turn.
- A look is **public**. The card is face up on the table, so both players see it. This gives the Insurgency nothing it did not have: it knows every card it placed and troop positions are visible, so it could always compute exactly what the Empire had seen. Putting the cards face up only spares both players the arithmetic.

Two consequences worth knowing:

- **The Empire always sees the newest card first**, since new cards land on top of the face-down pile. A garrison therefore gives excellent *recent* intelligence and poor *historical* coverage. This self-balances on throughput: a stationary troop reads one card per turn, so if the Insurgency dumps three cards a turn into that town the Empire falls behind 3:1 and needs several stationary troops to keep pace — and stationary troops are not advancing anywhere.
- **Both players know exactly what the Empire has seen**, because it is lying face up in front of them. You can therefore build a bluff on a *known* false belief, which is a far better foundation than a random-sample peek that only ever yields a probability distribution over what your opponent thinks.
- **A read town is not a safe town.** Once the Empire has turned a pile face up it knows precisely what that town is worth, but the cards still count, and the Insurgency can keep adding to the face-down pile on top.

### 9. Everything in a resolved town stays, face up, out of play

**Why:** simpler than removing pieces to a discard pile, and the board becomes a record of the game. Resolution turns anything still face down face up, so the whole town is public afterwards, and the cards do nothing further. Troops do **not** stay: they are spent (Decision 3), so a resolved town ends up holding a face-up pile and no garrison, and stops anchoring generation.

The significant side effect: **face-up resolved piles make the finite deck countable.** By mid-game both players can count revealed presence and infer how much real presence remains in the deck and in hand. The fog thins on its own as the game progresses, so early play is pure guessing and the endgame is sharp and calculable — and dummies get weaker precisely when the stakes are highest. Card counting becomes a genuine skill without a single extra rule.

### 10. The Insurgency moves first

**Why:** with an empty board, an Empire first turn is nearly a null turn — nothing to look at, nowhere meaningful to move. Giving the Insurgency the opening seed also matches the theme: the insurgency has the initiative, the empire reacts.

### 11. Location value — an experiment, behind game option 103 (2026-10-03)

When the table scores locations, whoever wins a resolution also banks the location's **value**, on top of the presence it took. Symmetric: either side, the same value. Starvation is not conquest — a location the Empire stops garrisoning because its troops starved changes nobody's score. The end-of-game sweep resolves through the same code, so it pays the value too. Off by default (`location_value: false` in `scenarios/baseline.json`), which is capture-only scoring exactly as before; on BGA, game option 103 chooses per table.

**Value and supply are separate fields in `maps/`**, so a rich-but-poor location stays possible — the same reason supply and production were made independent. In the interface they are meant to read as one number while they agree. They do not agree yet: every location has value 1 and supply 2, so for now the value is stated in the primer and on the resolution card rather than drawn on the board.

**Why:** capture-only scoring made the game hinge on one pivot. A concentrated Empire that declines every contest holds the rebels' score near zero, and their only counterplay is denial (issue #1). Location value makes standing still cost ground. **Why 1 rather than supply (2):** presence scoring is so small in practice that any value dominates it — 12 points on the board at 1 against games that average under one point a side — so 1 is the gentler first step, not a way to keep presence primary.

**Rescoring 500 existing bot games per pairing** with value added after the fact (nobody playing for it): Monolith against Mist goes from 34% / 41% / 25% (Empire / rebels / draw) to 1% / 99% / 0% at value 1, with locations 91% of all points. Mist already plays for ground — it takes 0-point wins for denial — and claims about 9 of 12 locations in 11 rounds, close to the one-resolution-per-turn cap; Monolith claims about 3. So the measurement says no Empire bot plays for territory, not that the Empire loses: a value-aware Empire bot is the next instrument. Draws all but vanish, which takes most of the urgency out of the tie-breaker. Reasoning and plan on issue #1.

### 12. A map is a grid of location tiles; adjacency is touching (2026-12-05)

A map is a rectangle of cells, each a location key or `-` for empty, and two locations connect exactly when their cells share a side — no diagonals, and no list of roads. `maps/*.json` carries `grid` (rows of key strings; keys are strings so a large map can run past Z) and `towns` keyed by grid key; position and adjacency are derived at load, by `sim/config.py::grid_layout` and `Scenario::gridLayout`, which refuse ragged rows, a key placed twice or not at all, and a map in more than one piece.

**Why:** the physical game. On a table a map is location cards laid edge to edge, and a game definition becomes a layout someone can reproduce from a line of letters — a separate road list has no physical form and lets a map say things a table cannot. It also opens the shapes the single 3x4 lattice never explored: choke points, separate regions, gaps. It changed nothing about grid12, whose seventeen roads were already exactly its orthogonal neighbours; the derived edge list equals the hand-written one in order, so every parity fixture held. On BGA the road lines are gone and tiles touch, since touching *is* the connection.

---

## Implementation Notes

Rules content is **data, not code**, so the numbers above can be tuned without touching game logic. The Python simulator and the PHP game both read these same files, which is what makes tuning transfer:

- `data/units.json` — unit types: presence, movement, peek.
- `data/cards.json` — card types: presence value, share of deck.
- `maps/*.json` — pure geography: a grid of location keys and the towns keyed by them; position and adjacency are derived (Decision 12).
- `scenarios/*.json` — references a map and sets the knobs: hand size, deck size and composition, generation rate, starting Empire placement.

Map and scenario are split because every parameter is still a guess. The separation allows the same board to be run at many parameter settings without duplicating the graph, which is exactly the sweep needed to settle the tuning questions.

---

### 13. Counterforce: a won location can be retaken — an experiment, behind game option 107 (2026-12-26)

Decision 3 made a resolution final. Under this option either side may commit to a resolved
location again and resolve it again. Its holder adds the location's **supply** to its presence, so
dug-in ground costs more than open ground; the bonus is fixed, not cumulative. The pieces
destroyed score for whoever destroyed them, **whether the attack wins or is beaten off**; the location's own value,
when locations score, is only for taking it. A holder may declare only while there is an attack to beat off. A location never becomes open again, which is what keeps the
board a clock — the game still ends the turn every location has been resolved.

**Beating off an attack scored nothing until 2026-12-30.** Starved troops scored and troops lost in a failed
attack did not, which was inconsistent: a piece lost should pay the other side however it is lost. It also hid the
cost of a hopeless attack. The trained Empire made about 1.7 a game and could not be taught out of it, because not
attacking gained it nothing (`gpt/RESULTS.md`). Under the old scoring two trained GPTs finished about 9-9; the same
two finish about 16-16 under the new, so each side had been losing 7 to 8 points a game that nobody was paid for. The
balance between them barely moved (Empire 52% to 48% for one pair, 44% to 48% for another). Paying a holder for the
*location* again was left out: that belongs to scoring for holding ground, a much larger change. `defence_scores`
in the simulator is the switch, off only to replay older logs.

**The final settling goes with it.** Normally whatever is still open resolves at once when the game
ends (Decision 1). A trained rebel stopped resolving altogether, ran the deck out, and collected
every location in that settling, where nobody can answer it. With the option on, the end of the
game resolves nothing: open locations and unresolved retakes score nobody.

Measured, with locations scoring: roughly even, once the Empire bot plays properly. The first
figures said the rebels ran away with it (MonoForce took 20% from MistForce and 2% from the trained
rebels), and stronger troops or a larger defence bonus looked necessary. Then a person beat the
trained rebels 17-4 by reinforcing threatened garrisons where the bot always walked out of them.
Taught that one rule, MonoForce takes 58% from MistForce and 94% from the same trained rebels
(2026-12-26). The rebels then had an answer too: a decoy on a garrison the pile already equals makes
it look beaten, and with that MistForce takes about 74% from MonoForce. The lead has changed hands
with every rule one side was taught, so none of these is a balance finding; that is a reason not to
touch the numbers.

### 14. The mixed deck: a few strong agents at the same total — an experiment, behind game option 108 (2026-12-29)

One agent worth 3 and three worth 2, paid for by nine fewer 1s and five more decoys, so the deck keeps its 60
cards and its 36 presence. It is the graded-card lever of issue #2 at its smallest: enough that a
face-down card is a real unknown and a look can matter, without moving the totals.

Measured with bots that never trained on it (400 games of GPT against GPT, Counterforce): the rebels win 58-62%
against 56% with the standard deck, which is within the noise. Adding the same four cards *on top* gave them
74-76%, and adding the same presence as plain 1s gave 69-72%, so most of that was strength rather than
surprise. That version was dropped. A pile is no longer bounded by its height: a bot that
only resolves certain wins now fears a 3 under every card, and MonoForce does badly for it.

## Path to Release

Where the project has to get to, and in what order. One line each. Marked **[verified]** where
it was checked against the code or BGA's own documentation, and **[ask BGA]** where the
authoritative answer belongs to them and this is only the expected shape.

### Alpha — on the live site, playable by invited BGA accounts

- ~~**Fill in `stats.jsonc`.**~~ Done 2026-09-30: 36 table statistics, 17 shown and 19
  developer-only, recorded by `modules/php/Stats.php` and counted identically by the
  simulator (`sim/stats.py`). Table-only because the bot has no player row. They first reached
  the Studio on 2026-10-03 — `Stats.php` had never been deployed until then. **[verified]**
- ~~**Choose and implement a tie-breaker.**~~ Done 2026-10-09: locations won, then presence
  still on the board (troops standing; agents left on the board), then the Empire, so there
  are no draws. `player_score_aux` = locations x 10000 + presence x 100 + 1 for the Empire,
  split for the results screen by `tie_breaker_split`; the same order in `sim/engine.py`'s
  `tiebreak`. A solo game applies it too, through `GameResult::solo`. Monolith against Mist is
  level on points in a quarter of games, and in both engines every one of those goes to the
  rebels on locations. **[verified]**
- ~~**Audit `gameinfos.jsonc`.**~~ Done 2026-10-09 against BGA's page: none of the deprecated
  fields (designer, artist, year, tags, presentation) is in it; publisher and BGG ids stay
  empty until publication; tie-breaker filled in. Whether "Reload game informations" still
  warns about anything is visible only on the Studio. **[verified]**, bar that last check.
- ~~**Move the six unreferenced SVG drafts out of `img/`.**~~ Done before 2026-10-06: they are
  in `misc/img-drafts/`, and a pruning dry run shows nothing stale in the server's `img/`.
  **[verified]**
- ~~**Play a full game with two Studio test accounts in separate browser profiles**~~, which
  is the only way `View::forSide` is exercised by two differently-privileged clients at once.
  Done 2026-10-11: two full games, a spectator open alongside, logs in `logs/984120.json`
  and `logs/985910.json`, and `sim/replay.py` agrees with both at every step. It found that
  nothing on screen said loudly enough which side a window was playing — the Game Status
  frame's title is now a band in the side's colour that says so. The server reported an error once
  around turn 4 or 5 of one game; it left no trace in either log, so it was most likely a
  refused action, and it is worth watching for. **[verified]**
- **From BGA's [pre-release checklist](https://en.doc.boardgamearena.com/Pre-release_checklist)**
  (read 2026-10-09), beyond the items above:
  - ~~Copyright header on every source file~~ — done 2026-10-09, and on the shipped
    `Game.js` and CSS through the build.
  - ~~Game progression that means something~~ — done 2026-10-09: the further along of the
    deck and the board, since games usually end on the board around turn 10 of 20.
  - ~~**Studio control panel:** "Reload game informations" with no warnings, "Dry run build",
    then a real build with a clean log~~ — done 2026-10-22. The dry run found three things,
    all fixed: `file_get_contents` in `Scenario` (the shared JSON is now compiled into
    `modules/php/Material.php`), an `@import` of Google Fonts (the font ships in `fonts/`),
    and a stale `ironandwhisper.original.css` the Studio had kept from minified testing
    (deleted on the server). `tests/test_bga_checks.php` catches the first two locally now.
    There was no "Check project" button to press.
  - **Testing:** ~~a spectator account; replay from a log entry and a full replay~~ (done
    2026-10-11 — the resolution card waited for a click nobody in a replay makes, and is now
    skipped there; "replay from here" showed NaN% in BGA's own progress bar, which nothing
    of ours draws and `getGameProgression` cannot produce, so it is left alone); ~~minified
    JS/CSS; Chrome, Firefox, Safari; real-time mode~~ (done 2026-10-22 — real time now
    gives 90/120/150s per top-up, at each turn and again after resolving). Edge untested:
    it shares Chrome's engine.
  - **Dark mode is not done** (issue #21). Marked done on 2026-10-22 because it "barely changes
    anything, since the board sets its own backgrounds". That holds for the board, not the
    overlays: BGA's alpha review reported a popup going white-on-white.
  - **BGA's UX guidelines** (issues #22 and #23) are the basis for validating alpha to beta and
    beta to release.
  - ~~**3D game box image**~~ — uploaded through the Metadata Manager 2026-10-22, which is
    where BGA keeps it now; nothing goes in the repo. The checklist wants the space around
    the box transparent, not white.
  - **Caveat for the alpha email:** mobile. Since 2026-10-22 a phone shows the map and swipes
    to the side column (issue #17), but the game is built for a desktop.
- ~~**Zombie mode level in the Metadata Manager**~~ — mandatory before the alpha request
  (`zombieModeLevel`). Done 2026-10-22: zombies now play MonoLoc and Mist2, so level 2. They
  used to stand still or dump the hand, which was level 0.
- **The alpha request's own checks** (2026-10-22), found only by pressing the button:
  ~~publisher BGG id~~ — set to 4, BGG's "(Self-Published)", as the warning itself says to;
  **game BGG id** unset — ignored, since there is no BGG entry before publication; **project
  name** — BGA expects `ironandwhispers` from the display name "Iron and Whispers", and the
  project was `ironandwhisper`. Ignored at first, with a note in the request offering to move
  before release. BGA declined: the name must be fixed before private alpha and cannot change
  after it. *Migrated to a new `ironandwhispers` project 2026-11-02.*
- ~~**Request PRIVATE alpha again, from `ironandwhispers`**~~ — through to private alpha, reported
  2026-11-03. The 2026-10-22 request came from the old project, and BGA asked for a new one from
  the correctly named project.
  Originally: **Request PRIVATE alpha once** from the game management page after a successful build — the
  "Request PRIVATE ALPHA status" button the
  [walkthrough](https://en.doc.boardgamearena.com/Create_a_game_in_BGA_Studio:_Complete_Walkthrough)
  describes, after which "admins will check your game starts, has something to show, and push
  it to private alpha". It costs BGA staff time, so it is not a request to make twice. Private
  alpha is the route for an unpublished game: the
  [licenses page](https://en.doc.boardgamearena.com/BGA_Game_licenses) lets "prototypes,
  self-published, print-n-play" reach it and no further, playable by invited friends. The
  checklist's "license … even to alpha" reads as the *public* alpha. Keep ready anyway: the
  production BGA username, any other admins, and a line authorising BGA as designer and sole
  rights holder. *Corrected 2026-10-22: this said a license gated alpha.* **[ask BGA]** for
  the form that authorisation takes; studio@boardgamearena.com is the address BGA gives for
  license questions.

**Not needed for alpha:** the box, banner and title images. BGA's art documentation says those
are "no longer stored in project directory" — they live in the Metadata Manager, and it says
they can be done later. The in-game art needs nothing: SVG is one of the four formats the same
page endorses, "really efficient for icons or abstract images". **[verified]**

### Beta — visible to every BGA member

**Publication does not gate private alpha, but a license does.** BGA's
[license page](https://en.doc.boardgamearena.com/BGA_Game_licenses) lets "prototypes,
self-published, print-n-play" games into private alpha — playable by invited friends — and no
further. But the [pre-release checklist](https://en.doc.boardgamearena.com/Pre-release_checklist)
says "BGA must have a license for the game for a project to be moved to production", and the
alpha confirmation email asks for "license/approval emails from publisher". For an own design
that is presumably the designer's own written approval; what form it takes is the forum
question's second item. *Corrected 2026-10-09: this paragraph said nothing external gated
private alpha.* Everything below is what it takes to go *public*. **[verified]**, bar the form
of the license **[ask BGA]**.

- **The game has to be published, in BGA's words "can be bought somewhere, or will be in a
  near future."** *Corrected 2026-10-06:* this used to say print-and-play was the lightest
  form of publication. The same license page names print-n-play alongside prototypes as games
  that stop at private alpha, so it is probably not enough. A **print-on-demand storefront**
  (The Game Crafter, MakePlayingCards and the like), where anyone can order a copy, fits the
  wording far better — and it needs the same files a print-and-play would: the board, three
  card images, tokens, `rules.html` printed. *Generated 2026-11-05*, redrawn as touching tiles
  2027-01-01, for The Game Crafter by `misc/print/build.py`;
  not yet uploaded (issue #24). An older
  [forum thread](https://forum.boardgamearena.com/viewtopic.php?t=12409) says self-published
  and crowdfunded games can qualify if the design is final, so the two sources disagree.
  **[ask BGA]**
- **The publisher approves the implementation during alpha**, and BGA must hold a license for
  the game. For an own design the publisher is the designer; what that licence looks like and
  when it is signed is not documented. **[ask BGA]**
- **The design has to be finished.** The forum's condition is "100% done". Options 103 and 104
  are live experiments, which is what private alpha is for — but the rules have to settle on
  one configuration before asking to go public.
- **A BGG entry.** Not a BGA requirement in its own docs; supporting evidence of publication,
  and BGG lists self-published games.
- **One message to the developer forum** settles the three **[ask BGA]** items above — the same
  place that settled the display-name question.
- **Balance that survives strangers.** Every figure in this document was measured against a
  bot, and four of five logged human games ended with the rebels scoring at or near zero.
- **The game-page presentation** in the Metadata Manager, plus whatever the pre-release
  checklist asks for by then.

### Full release

- **BGA's beta exit criteria**, which are a volume of clean games plus staff sign-off. **[ask BGA]**
- **Translation.** The display name arrives through the translation system at alpha and the
  rest of the strings follow, which is why the client's prose is compiled into `_()` literals
  rather than imported as data.
- **The deferred UI work**: animations (#4), the narrow-screen layout (#17), and letting the
  player choose where attrition falls (#11).
- **Stats worth looking at, a tie-breaker that has actually been played with, and art that is
  not placeholder.**

---

## Next Steps — Deferred Richness

Explicitly **out of the MVP**, and as of 2026-09-23 explicitly *not now*: the game reads as
close to playable, so nothing here goes in before it has been played more. The list is split
by how much it costs to try, because that turned out to be the useful axis — some of these are
a line in `scenarios/`, and some of them are a different game.

### Tier one — complexity without a new mechanic

Same pieces, same rules, a different number or a relaxed limit. Each of these changes how the
game *plays* without adding machinery to learn, which makes them the cheap experiments and the
ones to try first.

**Presence above 1, for cards and for troops.** Purely a parameter edit in `data/` and
`scenarios/` — no code moves. It is the lever that changes what a garrison is *worth*: at
presence 1 a lone troop is beaten by two cards, at presence 3 it takes four. Graded cards are
also what make concealment mean anything, since with a maximum of 1 the public pile height is
an exact upper bound on what a location can hold. The work is not the rules, it is the tuning
and the bots — every sweep so far has found a cliff where the bots' strategy flips, and
`GlobEmpire`'s certainty test does not survive graded cards at all (#13, #2).

**More than one resolution per turn.** Decision 4's stated reason for the cap is
rate-limiting — "ample for a twelve-town map" — not a mechanism it protects, so lifting it is
a genuine relaxation rather than a rewrite. The decision it creates is real: three lone rebel
cards sitting on empty locations, the Empire knowing some of them must be zeros and not which,
and now able to call more than one of them in a turn. **Caution**: it would accelerate
board-shrinking, which already ends games around turn 8 of 20 (#10), so it wants measuring
against game length rather than win rate alone.

### Tier two — changes that move a mechanic

The machinery itself changes. Each of these is interesting and each needs its own conversation,
because something currently load-bearing comes out.

**Not having to place the whole hand, and carrying cards over.** This looks like a relaxation
and is not: Decision 6 exists precisely to prevent it. Forced placement is the noise generator
that makes pile height uninformative — if cards could be held you would place only when it
helped, pile growth would start to correlate with real presence, and the Empire could read the
board directly — and it is what makes the deck an exact clock, which is lost the moment the
placement rate can vary. What the proposal adds that Decision 6 never weighed is the *upside*:
banking your real cards behind a screen of decoys and committing them in a burst is a genuinely
attractive decision, and nothing in the game currently lets you save anything. So the trade is
stated, not dismissed — a banking decision, paid for with an unreadable board and a
deterministic game length.

**A hand size that changes** over the course of the game, or in response to what either side
does. Hand size was tuned early and has barely been revisited since; making it dynamic is a new
rule rather than a new number, and it interacts directly with the clock (`turns = deck_size /
hand_size`).

**Rebels placing into resolved locations** (#8) — the change that opens the most and costs the
most, since "resolved is finished" is currently what makes a resolution worth calling at all.

**Earned capitals:** make generation per-anchor rather than per-town, so the Empire's
recruitment network grows out of where it actually fought. Requires revisiting Decision 3 at
the same time — see the coupling warning there.

**Richer cards** (revealed at resolution alongside plain presence):
- A card that, when revealed at a resolution, **triggers resolutions in the neighbouring
  locations** — one call cascading into the places around it.
- A card that, when played, **lets you place further cards face down in neighbouring
  locations**, spreading the rebels outward from a commitment rather than from the hand.
- A card worth *extra* presence.
- A card that *doubles* the location's stakes — a way to gamble on a contested place.
- A card that *resets* a location (clears the pile) without resolving it.
- A card that *delays* resolution — the location does not lock even though someone called it.

**Richer Empire units** (the Empire trades card-play flexibility for unit variety):
- **Scouts** — fast movement, low presence.
- **Political agents** — troops that grant extra looks per action.
- Generally, new units defined by trading among Presence / Movement / Peek.

**Information mechanics** (letting the Empire partially pierce the fog):
- The Empire occasionally gets to see the rebels' hand before placement, or learn *how many*
  real cards are in it, or the current real/decoy ratio.

**Scoring and map variants:**
- Intrinsic location values, so *where* you fight matters and not only how hard — the
  long-deferred answer to the rebels only being able to score where the Empire chooses to
  stand (#1).

**Flow variants:**
- ~~A Go-style **mutual pass**~~ — built, 2026-09-11. See Decision 1.
