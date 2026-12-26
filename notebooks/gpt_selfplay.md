---
jupytext:
  formats: ipynb,md:myst
  text_representation:
    extension: .md
    format_name: myst
    format_version: 0.13
    jupytext_version: 1.19.5
kernelspec:
  display_name: Python 3
  language: python
  name: python3
---

# Teaching a tiny GPT to play Iron and Whispers

Iron and Whispers is asymmetric. The **Empire** moves troops everyone can see; the **Rebels** place
cards face down, a third of them decoys. A location is *resolved* when one side calls it in: the side
with more presence there takes it, scores what it took off the other, and — with option 103 on, as
everywhere in this notebook — banks a point for the location itself.

This notebook follows how we got from hand-written bots to two small neural networks that now play
both sides on BGA:

1. **The hand-written bots** — what each one does, drawn on the board.
2. **From board to tokens** — how a position becomes a sequence a GPT can read, and how a move comes
   back out.
3. **The model** — Karpathy's tiny GPT, on numpy, about 1,500 weights.
4. **Training** — copy a hand-written bot, then let the two networks play each other. The run here
   is `MINUTES` long; change it below.
5. **Trends** — every run's log, on one time axis.

`gpt_inside.ipynb` is the companion to this one: it opens up a trained pair and draws the weights and attention.

Everything here runs on this machine in about `MINUTES + 3` minutes.

```{code-cell} ipython3
# The two knobs. MINUTES is the length of the training run in section 4;
# WORKERS is how many processes play games for it.
MINUTES = 5
WORKERS = 4
```

```{code-cell} ipython3
import json, os, pathlib, random, statistics as st, subprocess, sys, time, warnings

root = pathlib.Path.cwd()
while not (root / "sim").is_dir():
    if root == root.parent:
        raise RuntimeError("open this notebook from inside the ironandwhisper repository")
    root = root.parent
os.chdir(root)
sys.path.insert(0, str(root))
warnings.filterwarnings("ignore", category=RuntimeWarning)   # Accelerate's spurious matmul warnings

import numpy as np
import matplotlib.pyplot as plt

from sim.config import load_scenario
from sim.engine import (Side, apply_empire_turn, apply_insurgency_turn, new_game, play_game,
                        prepare_turn, winner)
from sim.bots import EMPIRE_BOTS, INSURGENCY_BOTS

from gpt import draw, karpathy_numpy as KN
from gpt.encoding import vocabulary as rebel_vocabulary
from gpt.empire_policy import ClaimingMonoLoc, EmpireChooser
from gpt.empire_policy import new_config as empire_config, vocabulary as empire_vocabulary
from gpt.policy import GptPolicy, new_config as rebel_config

SC = load_scenario("baseline", location_value=True)
print(SC.label, "| hand", SC.hand_size, "| deck", sum(SC.deck.values()), "cards |",
      len(SC.map.towns), "locations")
```

## 0. The board

Twelve locations in a 3×4 block; a location touches the ones beside it. Each supplies troops
(`supply`), and two cities (⚒) build them. The Empire starts with three troops in Everlan and one in
Belmar; the Rebels start with a hand of three cards. A card is worth 0 (a decoy) or 1.

```{code-cell} ipython3
state = new_game(SC, random.Random(0))
draw.board(state, title="The start of a game", size=0.9)
plt.show()
```

## 1. The hand-written bots

Every bot is a function from a position to a whole turn. Here is one position, part-way through a
game, and what each Empire bot would do with it. A red outline is the location being resolved; arrows
are marches; "+1 built" is production.

```{code-cell} ipython3
def position(empire="monoloc", rebels="mist2", seed=4, round_number=4, side=Side.EMPIRE):
    """Play two bots until `side` is about to move in `round_number`; return that state."""
    rng = random.Random(seed)
    e, r = EMPIRE_BOTS[empire](rng), INSURGENCY_BOTS[rebels](rng)
    s = new_game(SC, rng)
    while True:
        prepare_turn(s)
        if s.game_over:
            raise ValueError("game ended first")
        if s.to_move is side and s.round_number == round_number:
            return s
        if s.to_move is Side.INSURGENCY:
            apply_insurgency_turn(s, r.choose(s))
        else:
            apply_empire_turn(s, e.choose(s))

s = position()
fig, axes = plt.subplots(1, 4, figsize=(20, 5.6))
draw.board(s, axes[0], title="Round 4, the Empire to move", viewer=Side.EMPIRE)
for ax, name in zip(axes[1:], ["glob", "monolith", "monoloc"]):
    turn = EMPIRE_BOTS[name](random.Random(0)).choose(s)
    draw.board(s, ax, title=name, viewer=Side.EMPIRE, resolve=turn.resolve, moves=turn.moves,
               produce=turn.produce)
plt.show()
```

**Glob** resolves only fights it is certain to win (troops ≥ face-up presence + one per face-down
card, since no card is worth more than 1) and spreads outward to widen its supply. **Monolith** keeps
one army, walks it onto piles it is certain to beat, and never leaves a troop where a visible pile
could take it. **MonoLoc** is the Monolith playing for ground: before the army moves it sends single
troops to claim every open location one troop can *certainly* hold — empty, or one card at most —
so there is something to resolve next turn.

On a tile, `down ×3 = ?` is a face-down pile of three cards whose value the Empire cannot see (the
Rebels' own view shows the total), `up 1+0` the cards already turned face up, and the purple disc the
troops standing there.

The Rebels' bots, on a position where they are to move. The gold chips are cards being placed, with
their values.

```{code-cell} ipython3
s = position(round_number=3, side=Side.INSURGENCY)
fig, axes = plt.subplots(1, 3, figsize=(15, 5.6))
draw.board(s, axes[0], title=f"Round 3, Rebels to move — hand {[c.presence for c in s.hand]}")
for ax, name in zip(axes[1:], ["mist", "mist2"]):
    turn = INSURGENCY_BOTS[name](random.Random(0)).choose(s)
    placed = {t: [s.hand[i].presence for i in ix] for t, ix in turn.placements.items()}
    draw.board(s, ax, title=name, resolve=turn.resolve, placements=placed)
plt.show()
```

**Mist** cashes anything it has already won (the Rebels placed every card, so they know exactly),
takes a lead only where the Empire has no troops in reach of answering, and spends decoys where a
pile will be believed — next to troops. **Mist2** is Mist leading with the richest garrison in reach
rather than the safest.

How they do against each other, 100 games a pairing. The margin is the Rebels' score minus the
Empire's, so **positive is good for the Rebels**. The last row and column are the two GPTs this
notebook ends with, using the weights that ship to BGA.

```{code-cell} ipython3
def shipped(side):
    """The weights in gpt/weights/<side>.json as a ready config."""
    record = json.loads((root / "gpt" / "weights" / f"{side}.json").read_text())
    m = record["model"]
    make = rebel_config if side == "rebel" else empire_config
    config = make(SC, n_embd=m["n_embd"], n_head=m["n_head"], n_layer=m["n_layer"])
    for name, matrix in record["state_dict"].items():
        config["state_dict"][name].data = np.array(matrix)
    return config

REBEL_GPT, EMPIRE_GPT = shipped("rebel"), shipped("empire")
RV, EV = rebel_vocabulary(SC), empire_vocabulary(SC)

def make_rebel(name, rng):
    if name == "GPT":
        return GptPolicy(config=REBEL_GPT, vocab=RV, hand_size=SC.hand_size, rng=rng, greedy=True)
    return INSURGENCY_BOTS[name](rng)

def make_empire(name, rng):
    if name == "GPT":
        return ClaimingMonoLoc(EmpireChooser(EMPIRE_GPT, EV, rng=rng, greedy=True), rng)
    return EMPIRE_BOTS[name](rng)

def match(empire, rebels, games=100):
    margins = []
    for g in range(games):
        rng = random.Random(1000 + g)
        s = play_game(SC, make_empire(empire, rng), make_rebel(rebels, rng), rng)
        margins.append(s.scores[Side.INSURGENCY] - s.scores[Side.EMPIRE])
    return st.mean(margins)

empires, rebels = ["glob", "monolith", "monoloc", "GPT"], ["mist", "mist2", "GPT"]
table = np.array([[match(e, r) for r in rebels] for e in empires])

fig, ax = plt.subplots(figsize=(5.5, 4))
im = ax.imshow(table, cmap="PiYG", vmin=-10, vmax=10)
ax.set_xticks(range(len(rebels)), [f"Rebels:\n{r}" for r in rebels])
ax.set_yticks(range(len(empires)), [f"Empire: {e}" for e in empires])
for i in range(len(empires)):
    for j in range(len(rebels)):
        ax.text(j, i, f"{table[i, j]:+.1f}", ha="center", va="center", fontsize=10)
ax.set_title("Rebel margin, 100 games each (green: Rebels ahead)")
plt.colorbar(im, fraction=0.04)
plt.show()
```

Mist and Mist2 play different games about one time in five here, and happen to come out level on
average against these Empires. The shape of the table is the story of the project. The hand-written Empire bots fall to Mist by
small margins and to the rebel GPT by large ones: the GPT found a line none of them answers (more on
that in section 4). The Empire GPT is the only Empire that holds the rebel GPT level.

## 2. From board to tokens

A GPT reads a sequence of integers and, at each position, scores every integer that could come next.
To make it play, the board goes in as a short sequence, and a move comes out as the highest-scoring
*legal* token.

```{code-cell} ipython3
draw.pipeline([
    ("Board", "what this side\nmay see"),
    ("Tokens", "one per location,\nplus the hand"),
    ("GPT", "1 layer, 2 heads,\nwidth 8 or 16"),
    ("Scores", "a logit for every\ntoken in the vocabulary"),
    ("Mask", "only the legal\nmoves remain"),
    ("Move", "highest score wins;\nfed back in as a token"),
], title="One decision")
plt.show()
```

The whole design constraint is **sequence length**: each position costs a pass through the network,
so the board has to fit in about a dozen tokens. Hence **one token per location carrying both sides
at once** — a binned (card presence, troops) pair — and nothing else. A location's *identity* is its
*position* in the sequence; that is why the models know only the map they were trained on.

### The Rebels' vocabulary

```{code-cell} ipython3
blocks = [
    ("open location: presence bin × troop bin", 0, RV.n_town_states - 1),
    ("location won by the Empire", RV.resolved_empire, RV.resolved_empire),
    ("location won by the Rebels", RV.resolved_rebels, RV.resolved_rebels),
    ("card in hand, by value", RV.hand_base, RV.pad - 1),
    ("no card (PAD)", RV.pad, RV.pad),
    ("action: this location", RV.action_base, RV.skip - 1),
    ("action: resolve nothing (SKIP)", RV.skip, RV.skip),
    ("start of sequence (BOS)", RV.bos, RV.bos),
]
for label, lo, hi in blocks:
    print(f"  {lo:>2}–{hi:<2}  {label}")
print(f"\n{RV.size} tokens; a turn is at most {RV.block_size} positions long")
```

An open location's token is `presence_bin * 4 + troop_bin`, each bin 0, 1, 2 or 3+. The Rebels see
their own face-down cards, so presence is exact. Here is a real position and its prompt.

```{code-cell} ipython3
def describe_rebel(token):
    if token == RV.bos: return "BOS"
    if token == RV.skip: return "SKIP"
    if token == RV.pad: return "PAD"
    if token == RV.resolved_empire: return "won:E"
    if token == RV.resolved_rebels: return "won:R"
    if RV.hand_base <= token < RV.pad: return f"card {token - RV.hand_base}"
    if token >= RV.action_base: return "→" + RV.town_ids[token - RV.action_base][:5]
    p, t = divmod(token, 4)
    return f"p{p} t{t}"

s = position(empire="monoloc", rebels="mist2", seed=7, round_number=5, side=Side.INSURGENCY)
prompt = RV.prompt(s, SC.hand_size)
draw.board(s, title=f"Rebels to move, hand {[c.presence for c in s.hand]}", size=0.8)
plt.show()

names = ["BOS"] + [t[:5] for t in RV.town_ids] + ["hand"] * SC.hand_size
colours = {0: "#ddd"} | {i: "#eef3ff" for i in range(1, 13)} | {i: "#fff3d6" for i in range(13, 16)}
ax = draw.tokens(prompt, describe_rebel, colours=colours, title="The prompt: BOS, twelve locations in map order, the hand")
for i, n in enumerate(names):
    ax.text(i + 0.47, 1.0, n, ha="center", fontsize=6, color="#444")
plt.show()
```

### The decisions

After the prompt the model makes one decision per position: first **what to resolve** (a location
where the Rebels have card presence, or SKIP), then **where each card goes**, in hand order. Each
choice is fed back in as the next token, so the next decision can see it. Only legal tokens are
scored — the softmax runs over them alone — so the policy cannot make an illegal move at all.

```{code-cell} ipython3
def rebel_decisions(state, config=REBEL_GPT):
    """The GPT's turn, decision by decision, with the probabilities it saw."""
    keys, values = [[]], [[]]
    for pos, token in enumerate(RV.prompt(state, SC.hand_size)):
        logits = KN.gpt(config, token, pos, keys, values)
    pos = SC.hand_size + 13
    out = []
    legal = RV.legal_resolutions(state)
    probs = KN.softmax(logits[legal])
    token = legal[int(np.argmax(probs))]
    out.append(("resolve", legal, probs, token))
    resolve = RV.town_of_action(token)
    for card in state.hand:
        legal = RV.legal_placements(state, resolve)
        if not legal:
            break
        logits = KN.gpt(config, token, pos, keys, values)
        pos += 1
        probs = KN.softmax(logits[legal])
        token = legal[int(np.argmax(probs))]
        out.append((f"card worth {card.presence}", legal, probs, token))
    return out

decisions = rebel_decisions(s)
fig, axes = plt.subplots(1, len(decisions), figsize=(4.2 * len(decisions), 3), sharey=True)
for ax, (label, legal, probs, token) in zip(axes, decisions):
    colours = ["#2e7d4f" if t == token else "#bbb" for t in legal]
    ax.bar([describe_rebel(t) for t in legal], probs, color=colours)
    ax.set_title(label, fontsize=10)
    ax.tick_params(axis="x", rotation=60, labelsize=7)
axes[0].set_ylabel("probability")
plt.suptitle("The rebel GPT's turn: each bar a legal move, green the one played", y=1.04)
plt.show()
```

The trained policy is close to certain about most of its moves — the bars are nearly all-or-nothing.
That is what training on a fixed opponent does to a policy, and part of why the self-play mix keeps
some exploration in (an entropy bonus) early in a run.

### The Empire's encoding

The Empire may not see face-down cards, so its location token carries the **worst** the pile could
be — face-up cards at their value, each face-down card at the best in the deck — with its troops:
`worst_bin * 5 + troop_bin`, bins up to 4+. The Empire GPT does not play the whole turn. It makes
MonoLoc's three big choices and MonoLoc does the rest (withdrawing exposed garrisons, gathering,
building):

1. **what to resolve** — any location it has troops in, *gambles included*, or nothing;
2. **what to claim** — up to four picks, each sending one troop from the deepest neighbouring
   garrison that can spare it; picking a location twice sends two; STOP ends the claims;
3. **where the army goes** — stay, or step to a neighbour.

```{code-cell} ipython3
def describe_empire(token):
    if token == EV.bos: return "BOS"
    if token == EV.skip: return "SKIP"
    if token == EV.won_empire: return "won:E"
    if token == EV.won_rebels: return "won:R"
    if token >= EV.action_base: return "→" + EV.town_ids[token - EV.action_base][:5]
    w, t = divmod(token, 5)
    return f"w{w} t{t}"

class Recorder(EmpireChooser):
    """The Empire GPT's chooser, remembering the kind of each decision."""
    def begin(self, state):
        self.kinds = []
        super().begin(state)
    def resolve(self, o, d): self.kinds.append("resolve"); return super().resolve(o, d)
    def claim(self, o, d): self.kinds.append("claim"); return super().claim(o, d)
    def army(self, o, d): self.kinds.append("army"); return super().army(o, d)

s = position(empire="monoloc", rebels="mist2", seed=7, round_number=5, side=Side.EMPIRE)
chooser = Recorder(EMPIRE_GPT, EV, greedy=True, record=True)
turn = ClaimingMonoLoc(chooser, random.Random(0)).choose(s)
doc = chooser.documents[-1]

fig, axes = plt.subplots(1, 2, figsize=(10, 5.4))
draw.board(s, axes[0], title="Empire to move (what it may see)", viewer=Side.EMPIRE)
gamble = turn.resolve is not None and not ClaimingMonoLoc._certain(s, s.towns[turn.resolve])
draw.board(s, axes[1], title="The Empire GPT's turn", viewer=Side.EMPIRE, resolve=turn.resolve,
           gamble=gamble, moves=turn.moves, produce=turn.produce)
plt.show()

sequence = doc["prompt"] + [step["target"] for step in doc["steps"]]
colours = {0: "#ddd"} | {i: "#eef3ff" for i in range(1, 13)} | {
    13 + i: "#efe6f7" for i in range(len(doc["steps"]))}
ax = draw.tokens(sequence, describe_empire, colours=colours,
                 title="Prompt, then the decisions: " + ", ".join(chooser.kinds))
plt.show()
```

## 3. The model

Karpathy's dependency-free GPT, ported to numpy (`gpt/karpathy_numpy.py`, kept free of anything
about this game) — the same function, the same names, the same random initialisation. One layer of
two-head attention and a small MLP. The shipped rebels are width 8; the shipped Empire is
width 16, from the overnight run that tested whether width was the limit (section 5). The rebels:

```{code-cell} ipython3
total = 0
for name, p in REBEL_GPT["state_dict"].items():
    print(f"  {name:<18} {str(p.data.shape):>10}  {p.data.size:>5}")
    total += p.data.size
print(f"  {'total':<18} {'':>10}  {total:>5} weights")
```

`wte` turns a token into 8 numbers and `wpe` adds 8 more for its position (16 each in the Empire); attention lets each
position look back at earlier ones (a placement can look at every location and every earlier
choice); `lm_head` turns the result back into a score per token. On BGA the same arithmetic runs in
PHP (`modules/php/Gpt.php`), checked against this code decision for decision on 700 positions.

## 4. Training

Two objectives, the same computation with a different coefficient in front of each log-probability:

- **Cloning**: make the teacher's move more likely — cross-entropy against a hand-written bot's
  turns. The rebels were cloned from Mist2, the Empire from MonoLoc; a clone agrees with its teacher
  on 75–96% of decisions and plays about as well.
- **Policy gradient (REINFORCE)**: make moves more likely in proportion to how well things went
  afterwards. A turn's reward is the change in margin from that turn to the same side's next one, so
  credit lands on the turn that earned it. The two sides' rewards are equal and opposite.

**Self-play** trains both networks at once. Each step plays, for each side, half its games against
the other side's current network, a quarter against a frozen snapshot of it, and a quarter against a
fixed bot (MonoLoc for the Rebels, Mist2 for the Empire), so neither can win by chasing a habit the
other has already dropped.

```{code-cell} ipython3
draw.pipeline([
    ("Play", "games across\nWORKERS processes"),
    ("Write down", "each turn: prompt,\nlegal sets, choices"),
    ("Reward", "margin change per\nturn, zero-sum"),
    ("Gradient", "one batched pass\nper side"),
    ("Adam", "update both\nnetworks"),
    ("Yardsticks", "greedy games vs\nfixed opponents"),
], title="One self-play step (repeated for MINUTES)")
plt.show()
```

What the rebel network learned first, against MonoLoc alone, was **one stack a turn**: put the whole
hand on one empty location, resolve it next turn, repeat. MonoLoc only claims what a single troop
can certainly hold, and a three-card pile is never certain, so after round 4 it stops claiming
anything. Self-play found the Empire's answer, which needed the claims and gambles above.

The run below starts both sides from the weights that ship to BGA and trains them against each
other for `MINUTES` minutes. Its yardsticks — greedy games against fixed opponents — are measured
every fifth of the run.

```{code-cell} ipython3
RUN = f"notebook-{time.strftime('%Y%m%d-%H%M')}"
run_dir = root / "gpt" / "runs" / RUN
run_dir.mkdir(parents=True, exist_ok=True)

def checkpoint_from_shipped(side, config):
    record = json.loads((root / "gpt" / "weights" / f"{side}.json").read_text())
    model = {k: record["model"][k] for k in ("n_embd", "n_head", "n_layer")} | {"seed": 0}
    if side == "empire":
        model["claims"] = True
    path = run_dir / f"init_{side}.json"
    path.write_text(json.dumps({"model": model, "scenario": "baseline",
                                "overrides": {"location_value": True},
                                "weights": KN.get_weights(config).tolist()}))
    return path

command = [sys.executable, "-W", "ignore::RuntimeWarning", "-m", "gpt.selfplay", "--name", RUN,
           "--workers", str(WORKERS), "--minutes", str(MINUTES),
           "--rebel", str(checkpoint_from_shipped("rebel", REBEL_GPT)),
           "--empire", str(checkpoint_from_shipped("empire", EMPIRE_GPT)),
           "--eval-minutes", str(MINUTES / 5), "--snapshot-minutes", str(MINUTES / 3),
           "--eval-games", "100"]
print(" ".join(command[2:]), "\n")

with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as proc:
    for line in proc.stdout:
        # every eval and snapshot line; one training line in twenty
        if "step" not in line or line.split("|")[0].strip().endswith("00"):
            print(line.rstrip())
print("exit code", proc.returncode)
```

```{code-cell} ipython3
def evals(run):
    path = root / "gpt" / "runs" / run / "log.jsonl"
    rows = [json.loads(l) for l in path.read_text().splitlines()]
    return [r for r in rows if r["phase"] == "eval"]

YARDSTICKS = {
    "R vs E": ("current Rebels vs current Empire", "black"),
    "R vs monoloc": ("rebel GPT vs MonoLoc", draw.REBELS),
    "mist2 vs E": ("Mist2 vs Empire GPT", draw.EMPIRE),
    "R0 vs E": ("the Rebels it started from vs Empire GPT", "#b08fd0"),
}

rows = evals(RUN)
fig, ax = plt.subplots(figsize=(8, 4))
for key, (label, colour) in YARDSTICKS.items():
    ax.plot([r["minutes"] for r in rows], [r[key]["margin"] for r in rows], "o-", label=label, color=colour)
ax.axhline(0, color="#999", linewidth=0.8)
ax.set_xlabel("minutes"); ax.set_ylabel("rebel margin (greedy, 100 games)")
ax.set_title(f"This run: {RUN}")
ax.legend(fontsize=8)
plt.show()
```

Read the black line with the others: a flat black line could mean nobody learned anything, or both
sides learned at the same rate. The coloured lines are against opponents that do not move, so they
can tell the two apart. A falling purple line is the Empire improving; a rising green one, the
Rebels.

## 5. Trends across runs

Every run writes `gpt/runs/<name>/log.jsonl` and nothing is ever overwritten, so all of them can be
put on one axis. `sp30` was the first self-play run (the Empire steering only resolution and army),
`sp30c` the second (claims and gambles added), and `nightA` / `nightB` the overnight runs: `sp30c`
continued at width 8, and a network twice as wide trained from fresh clones. Each ran 8 hours and was
then resumed for 3 more as `nightA2` / `nightB2`, drawn here as one line. What ships is the rebels
from A and the Empire from B, chosen by playing every final checkpoint against every other.

```{code-cell} ipython3
# a resumed run continues its predecessor's line, offset by the minutes it had already run
CONTINUES = {"nightA2": "nightA", "nightB2": "nightB"}
runs = [r for r in ["sp30", "sp30c", "nightA", "nightB"] if (root / "gpt" / "runs" / r / "log.jsonl").exists()]
runs.append(RUN)

def joined(run):
    rows = [dict(r) for r in evals(run)]
    for later, earlier in CONTINUES.items():
        if earlier == run and (root / "gpt" / "runs" / later / "log.jsonl").exists():
            offset = rows[-1]["minutes"]
            rows += [dict(r, minutes=r["minutes"] + offset) for r in evals(later) if r.get("tag") != "initial"]
    return rows

fig, axes = plt.subplots(1, 3, figsize=(17, 4.2), sharey=True)
for ax, key in zip(axes, ["R vs E", "R vs monoloc", "mist2 vs E"]):
    for run in runs:
        rows = joined(run)
        ax.plot([r["minutes"] for r in rows], [r[key]["margin"] for r in rows], ".-",
                label=run + ("+2" if run in CONTINUES.values() else ""))
    ax.axhline(0, color="#999", linewidth=0.8)
    ax.set_title(YARDSTICKS[key][0])
    ax.set_xlabel("minutes into the run")
axes[0].set_ylabel("rebel margin")
axes[0].legend(fontsize=8)
plt.show()
```

`R vs E` compares each run with itself; the other two compare runs with one another, since MonoLoc
and Mist2 never change. The `R vs E` jumps at 480 minutes are the resumed runs starting again from
fresh snapshots of their own opponent, not a change in play.

**What the 11 hours said.** The rebels went from +9.6 against MonoLoc to about +17, winning 98% of
games. Against the Monolith, which is never in the training mix, they did not improve: the margin
swings between about 0 and +13 from one evaluation to the next, as the run above shows. The Empire moved
far less: Mist2 went from +0.03 against the shipped Empire to about −0.5, one or two standard errors.
Width did not decide it: the wide rebels were no better than the narrow ones, and the wide Empire
only slightly better — enough to ship it, not enough to call width the limit. The Empire's limit
looks like the few choices MonoLoc leaves the model to make.

The cross-play that chose the shipped pair, 1,000 greedy games each, rebels minus Empire:

| rebels ↓ · Empire → | A | B | previous | MonoLoc |
|---|---|---|---|---|
| A | +2.35 | **+0.10** | +4.62 | +17.73 |
| B | +0.50 | +0.09 | +5.15 | +16.80 |
| previous | +1.24 | −0.85 | −0.62 | +9.93 |
| Mist2 | −0.76 | −0.77 | −0.19 | (−0.09) |

Standard errors are 0.08–0.17; Mist2 against MonoLoc is the 200-game reference. A's rebels score more than B's against A's Empire and MonoLoc, level against
B's, and only a little less against the previous one, so the rebels ship from A. B's Empire gives up less than A's to every rebel, so the Empire ships from B.
