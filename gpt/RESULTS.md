# GPT experiment — results

Newest first. Every run's full log is in `gpt/runs/<name>/log.jsonl` (gitignored, on the machine that
ran it); `notebooks/gpt_selfplay.ipynb` plots them on one axis. Nothing below is ever replaced: the
September results are kept as they were measured, under the rules and opponents of the time.

## December 2026 — location value on, self-play (`gpt-rebels`)

Rules: Twelve Towns, option 103 (location value) on, the decoy rule (a location needs card presence to
be resolved by the rebels). Margin is rebels minus Empire, greedy play, 200 games unless noted.
Reference: MonoLoc vs Mist2 −0.04 (the rebels win 59% of games, about level on points).

### Rebels alone, against MonoLoc and Monolith (`smoke`, `smoke2`)

Started from September's `lowlr/best`, cloned from Mist2 (74% agreement), then policy gradient.

| point | vs MonoLoc | vs Monolith |
|---|---|---|
| Mist2 | −0.09 | +6.34 |
| clone of Mist2 | −0.58 | +5.78 |
| `smoke` final | +4.53 | +6.53 |
| `smoke2` final | +5.02 | +7.06 |

What it learned: the whole hand on one empty location, resolved next turn, repeated. MonoLoc
resolves one location a round for four rounds and then none (issue #1).

### MonoOdds (a negative result)

MonoLoc judging piles by deck odds at risk *r*. Greedy `smoke` final, 500 games:
+4.62 (r = 0, MonoLoc) → +3.53 (r = 0.5). Against Mist2 it costs the Empire badly above r = 0.2
(+8.1 at r = 0.4). Not the fix: the hole is claim tempo, not pile caution.

### Self-play 1: the Empire steers resolution and army (`sp30`, 30 min, 47 wall)

| | start | end |
|---|---|---|
| rebel GPT vs MonoLoc | +5.02 | +8.46 |
| rebel GPT vs Monolith | +6.58 | +6.53 |
| Mist2 vs Empire GPT | +0.54 | +0.02 |
| starting rebels vs Empire GPT | +4.95 | −2.84 |
| current vs current | +4.95 | +3.73 |

### Self-play 2: claims and gambles added (`sp30c`, 30 min)

| | start | 5 min | 10 | 15 | 20 | 25 | end |
|---|---|---|---|---|---|---|---|
| rebel GPT vs MonoLoc | +8.50 | +8.29 | +7.67 | +9.86 | +9.29 | +9.52 | +9.55 |
| rebel GPT vs Monolith | +6.13 | +6.03 | +5.92 | +7.72 | +7.20 | +6.54 | +6.51 |
| Mist2 vs Empire GPT | +1.25 | +1.35 | +0.91 | +0.41 | +0.09 | −0.08 | +0.03 |
| starting rebels vs Empire GPT | +8.46 | −5.87 | −5.92 | −5.76 | −5.46 | −5.63 | −6.22 |
| current vs current | +8.46 | −1.08 | +1.06 | +0.30 | −0.20 | +0.45 | −0.28 |

Empire clone: 96.5% agreement with MonoLoc. Against the rebel GPT the trained Empire claims ~14
locations a game (10 that MonoLoc would not), sends a second troop 3 times, puts a picket on 2+ cards
twice, gambles about once, and resolves ~7 locations (MonoLoc: 4).

**Shipped to BGA** (2026-12-10): `sp30c/rebel_best` (step 10,218) and `sp30c/empire_best` (step
6,988), as `gpt/weights/*.json`. PHP self-play, 300 games: rebel GPT vs MonoLoc +9.65, Empire GPT vs
Mist2 −0.05, GPT vs GPT −0.20.

### Overnight, 2026-12-10 (`nightA`, `nightB`, 8 h each, 5 workers each)

`nightA`: `sp30c` continued at width 8. `nightB`: width 16 (4,576 rebel / 4,672 Empire weights) from
fresh clones — rebels of Mist2, Empire of MonoLoc — to test whether width 8 is the limit. Each then
resumed for 3 more hours as `nightA2` / `nightB2` (weights, Adam state and step counters carried
over; snapshot pool restarted). Final evaluations, 200 greedy games each:

| | A, 8 h | A, +3 h | B, 8 h | B, +3 h | sp30c (shipped before) |
|---|---|---|---|---|---|
| rebel GPT vs MonoLoc | +16.85 | **+17.46** | +13.92 | +16.58 | +9.55 |
| rebel GPT vs Monolith | +1.33 | **+12.28** | +6.88 | +5.75 | +6.51 |
| Mist2 vs Empire GPT | −0.38 | −0.28 | −0.44 | **−0.57** | +0.03 |
| starting rebels vs Empire GPT | −3.92 | −1.02 | −3.86 | +0.90 | −6.22 |
| current vs current | +1.58 | +2.05 | −1.00 | +0.19 | −0.28 |

Standard errors ±0.15–0.47. "Starting rebels" is each run's own starting point, so that row does not
compare across columns.

**Cross-play of the final checkpoints**, 1,000 greedy games per pairing:

| rebels ↓ · Empire → | A | B | sp30c | MonoLoc |
|---|---|---|---|---|
| A | +2.35 | **+0.10** | +4.62 | +17.73 |
| B | +0.50 | +0.09 | +5.15 | +16.80 |
| sp30c | +1.24 | −0.85 | −0.62 | +9.93 |
| Mist2 | −0.76 | −0.77 | −0.19 | |

Standard errors 0.08–0.17.

**What it says.**

- **The rebels kept learning against MonoLoc**, from +9.6 to about +17.
- **Against the Monolith they did not improve, and the score is unstable.** Run A's margin swings
  between about 0 and +13 from one 10-minute evaluation to the next, averaging about +6. The
  +1.33 → +12.28 in the table is where two runs happened to stop, not something learned. The
  Monolith is never in the training mix, so nothing holds that skill in place. The notebook's 5-minute
  run from the shipped weights shows the same thing: +13.1 at the start, +1.5 at the end.
- **The Empire barely moved.** Mist2 against it went from +0.03 to about −0.5 at best, one to two
  standard errors, while MonoLoc itself scores −0.09 against Mist2.
- **Width was not the limit.** At twice the width, run B's rebels were no better than run A's, and
  its Empire only slightly better. The Empire's ceiling looks like the structure MonoLoc gives it: the
  model chooses resolutions, claims and where the army marches, and MonoLoc does everything else.

**Shipped to BGA** (2026-12-10, second time):

- The rebels are `nightA2/rebel_final` (width 8, step 80,322).
- The Empire is `nightB2/empire_final` (width 16, step 55,256), chosen because it gives up the least
  to every rebel in the cross-play.

PHP self-play, 300 games, rebels minus Empire:

| Rebels vs Empire | Margin | Rebels win |
|---|---|---|
| rebel GPT vs MonoLoc | +17.2 | 99% |
| Mist2 vs Empire GPT | −0.76 | |
| GPT vs GPT | −0.14 | |

Each matches the Python cross-play.

## September 2026 — capture-only scoring (`gpt-experiment`)


Margin is rebel score minus Empire score. For reference, the hand-written
bots over 200 games: random −1.85 / heuristic −1.13 / **MistBot +5.57**
against GlobEmpire, and +3.88 / +6.83 / +3.80 against HeuristicEmpire.
`greedy vs GlobEmpire` is the honest single number — HeuristicEmpire is weak
enough that random rebels beat it.

#### Checkpoints, measured per opponent

200 games each. `greedy vs GlobEmpire` is the column that matters.

| checkpoint | greedy vs GlobEmpire | sampled vs GlobEmpire | greedy vs HeuristicEmpire | sampled vs HeuristicEmpire |
|---|---|---|---|---|
| `overnight/clone` | +3.91 (96%) | +2.55 (84%) | +3.73 (98%) | +3.35 (93%) |
| `overnight/best` | +4.24 (98%) | +3.75 (93%) | +14.04 (100%) | +13.73 (100%) |
| `lowlr/best` | +5.33 (98%) | +5.08 (98%) | +10.51 (100%) | +9.10 (96%) |
| `lowlr/final` | +5.33 (98%) | +5.08 (98%) | +10.43 (100%) | +9.05 (96%) |
| `control/best` | -0.12 (20%) | -1.09 (34%) | +10.79 (100%) | +6.54 (94%) |

MistBot for comparison: **+5.57** vs GlobEmpire, +3.80 vs HeuristicEmpire.

#### overnight

1520 parameters · clone 6 epochs over 4000 MistBot games · RL 150.0 min at lr 0.003 · 8 workers

| point | greedy vs GlobEmpire | sampled vs GlobEmpire | greedy vs HeuristicEmpire | sampled vs HeuristicEmpire | overall |
|---|---|---|---|---|---|
| untrained | -3.32 | -2.59 | +0.18 | +2.57 | -0.79 |
| cloned | +3.59 | +2.62 | +3.96 | +3.57 | +3.44 |
| step 50 | +4.04 | +3.71 | +5.07 | +4.79 | +4.40 |
| step 100 | +4.80 | +4.29 | +7.28 | +7.05 | +5.86 |
| step 150 | +5.35 | +4.56 | +9.11 | +7.86 | +6.72 |
| step 200 | +4.58 | +4.62 | +11.32 | +9.44 | +7.49 |
| step 250 | +3.94 | +3.75 | +8.78 | +8.25 | +6.18 |
| step 300 | +4.20 | +3.89 | +14.28 | +13.31 | +8.92 |
| step 350 | +4.78 | +4.10 | +12.94 | +12.86 | +8.67 |

Clone: loss 1.129 → 0.558, teacher agreement 51% → 75% over 2712 steps.
RL: 11200 episodes, batch margin +2.78 → +8.00 (best batch +10.06 at step 320), game length 6.7 → 19.9 rounds.

#### lowlr

1520 parameters · clone 6 epochs over 4000 MistBot games · RL 55.0 min at lr 0.0008 · 6 workers

Ran 57 minutes.

| point | greedy vs GlobEmpire | sampled vs GlobEmpire | greedy vs HeuristicEmpire | sampled vs HeuristicEmpire | overall |
|---|---|---|---|---|---|
| untrained | +3.59 | +2.62 | +3.96 | +3.56 | +3.43 |
| step 50 | +4.00 | +2.89 | +4.28 | +4.00 | +3.79 |
| step 100 | +4.12 | +2.88 | +4.19 | +3.86 | +3.76 |
| step 150 | +3.69 | +3.11 | +7.05 | +5.86 | +4.93 |
| step 200 | +4.26 | +3.63 | +7.91 | +6.84 | +5.66 |
| step 250 | +4.36 | +3.48 | +8.61 | +6.07 | +5.63 |
| step 300 | +4.21 | +3.91 | +9.08 | +6.59 | +5.95 |
| step 350 | +4.51 | +3.85 | +9.22 | +7.87 | +6.36 |
| step 400 | +4.79 | +4.43 | +8.38 | +6.60 | +6.05 |
| step 450 | +4.63 | +4.76 | +9.82 | +8.28 | +6.87 |
| step 500 | +5.29 | +5.04 | +10.57 | +8.71 | +7.40 |
| step 550 | +5.36 | +4.91 | +10.79 | +9.73 | +7.70 |
| final | +5.25 | +5.09 | +10.55 | +9.38 | +7.57 |

RL: 13200 episodes, batch margin +2.25 → +6.67 (best batch +7.79 at step 530), game length 8.5 → 17.2 rounds.

#### control

1520 parameters · clone 6 epochs over 4000 MistBot games · RL 55.0 min at lr 0.003 · 6 workers

Ran 58 minutes.

| point | greedy vs GlobEmpire | sampled vs GlobEmpire | greedy vs HeuristicEmpire | sampled vs HeuristicEmpire | overall |
|---|---|---|---|---|---|
| untrained | -3.32 | -2.59 | +0.18 | +2.53 | -0.80 |
| step 50 | +0.00 | -1.80 | +2.51 | +4.61 | +1.33 |
| step 100 | +1.20 | -0.98 | +2.98 | +5.89 | +2.27 |
| step 150 | -1.56 | -0.82 | +7.10 | +6.48 | +2.80 |
| step 200 | +0.00 | -1.23 | +10.15 | +6.48 | +3.85 |
| step 250 | +2.52 | -0.91 | +4.00 | +8.98 | +3.65 |
| final | -0.29 | -1.34 | +10.64 | +7.14 | +4.04 |

RL: 6960 episodes, batch margin +0.25 → +2.88 (best batch +5.50 at step 220), game length 12.3 → 19.8 rounds.


### What the night says

**A 1,520-parameter GPT can play this game.** Cloned from MistBot for 31
minutes it reaches +3.91 against GlobEmpire and wins 96% — past both
hand-written rebel heuristics (−1.13 and −1.85) though short of its teacher.
Policy gradient on top of that reaches **+5.33 at 98%**, a quarter of a point
under MistBot and clearly not noise in either direction (200 games, sd ≈ 1.2,
so a standard error near 0.09).

**Cloning is the whole game.** The control — identical reinforcement budget
from random init — finished at **−0.12 against GlobEmpire, winning 20%**. It
is worse than a random rebel on the hard opponent. Yet it scores +10.79
against the weak one, which is the same policy the cloned runs found and the
tell for what reward alone actually optimises here.

**Reward alone finds the weakest opponent in the pool.** Every reinforcement
run inflates enormously against HeuristicEmpire (+10 to +14, against MistBot's
+3.80) while barely moving against GlobEmpire. Training sampled the two
opponents evenly and weighted their margins equally, so the cheapest gradient
was always the one that farmed the bot random rebels already beat. The
in-run "overall" average hid this completely: `overnight/best` has the best
overall score of any checkpoint (+8.92) and is a point worse than `lowlr/best`
on the opponent that matters.

**The decay after step 150 was the learning rate.** At 0.003 the hard-opponent
margin peaked at +5.35 on step 150 and slid to +4.20 by step 300 while the
average kept climbing — specialisation, not divergence. At 0.0008 from the
same cloned weights it rose monotonically to +5.36 by step 550 and stayed
there; `best` and `final` are the same policy to two decimals.

**A curiosity worth keeping.** The learned policies beat HeuristicEmpire by far
more than MistBot does, because MistBot ends games around round 5 against it —
its 0-point resolutions shrink the board — while the GPT lets the game run to
11-18 rounds and keeps capturing. Two ways to win a game that look nothing
alike in the score.

### What to change next

1. **Weight the opponents, or train against GlobEmpire alone.** This is the
   one-line change with the largest expected effect, and every number above is
   an argument for it.
2. **Select checkpoints on the hard opponent**, not on the average. `best.json`
   was chosen on a metric that rewards farming.
3. **Put adjacency in the town token.** The encoding has no notion of which
   towns touch which; the position embedding has to learn the whole map.
   Adjacent troop count is what MistBot's rules are actually written in terms
   of, and it is one more binned field.
4. **Then lengthen the run.** `lowlr` was still improving when its budget ran
   out, and nothing here has been trained for more than an hour.

## Teaching the Empire about held ground from a real game (2026-12-30)

Table 1025759: a person beat E-AGPT (`agpt2-empire`) 11-5, partly because it kept attacking locations whose holder's
+2 it could not overcome. In new games it makes about 1.7 attacks a game that cannot win, and MonoForce makes none.
`gpt/lessons.py` tries other whole turns in chosen positions, plays each on with the unseen cards dealt again, and
nudges the policy towards the ones that did better. Averages over six rebels, 150-200 games each, mixed deck:

| Empire | Wins | Hopeless attacks a game |
|---|---|---|
| `agpt2` | 53-54% | 1.7 |
| taught from the one game's ten turns | 49% | 1.71 |
| taught from 300 similar self-play positions as well, gently / strongly | 51% / 48% | 1.54 / 1.82 |
| copied from a throwaway `agpt2` that is not allowed them (a test, not a bot) | 54% | 0.41 |

The one game was memorised, not generalised. The 300 positions said why nothing moves: where the attack was hopeless,
not making it gained nothing on average (-0.09 points), since a beaten-off attack scores nothing and this
Empire does nothing useful with the troops it saves. The last row says the network is big enough to learn the idea.
What is missing is a reason to, not capacity or examples. None of these is on BGA.

### The same lessons once beating off an attack scores

`defence_scores` pays the holder for what a failed attack loses. In the same kind of positions, not making the hopeless
attack now gains +1.73 points on average where it gained -0.09. The nudge alone still moved little (`agpt2` 45% to 48%,
`agpt3` level at 49%). Two hours of self-play from the nudged `agpt3` moved a lot:

| Empire, new scoring | Wins | Hopeless attacks a game |
|---|---|---|
| `agpt2` | 45% | 1.66 |
| `agpt3` | 49% | 1.26 |
| `agpt4` | 67% | 0.15 |

In table 1025759's round 7 it now declines the attack. Nothing here separates the nudge from the scoring or the doubled
entropy: there was no run without the nudge. The whole gain is against GPT rebels. Against MistForce it wins 20% and
against Mist2 33%, no better than `agpt2`, though both are in its training pool.
