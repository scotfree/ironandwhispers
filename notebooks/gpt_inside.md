---
jupytext:
  formats: ipynb,md:myst
  text_representation:
    extension: .md
    format_name: myst
    format_version: 0.13
kernelspec:
  display_name: Python 3
  language: python
  name: python3
---

# Inside the two GPTs

`gpt_selfplay.ipynb` explains the encoding and runs the training. This one opens up what came out:
the weight matrices, the attention, and what each number on the board has come to mean, followed
through nearly seven hours in which the Rebel GPT and the Empire GPT trained against each other under
Counterforce: one hour (`cf5`), then two (`cf6`), then two more twice over (`cf7`, `cf8`) in which each side also met older GPTs.

Everything here reads files saved by those runs, so the notebook takes a few minutes and trains nothing.
Purple is the Empire and green the Rebels throughout.

**What it shows, in short**

* Nearly seven hours of self-play took the Rebel GPT from winning 55% against MonoForce to 97%, and it now wins
  71% of its games against the Empire GPT it trains with.
* The Empire GPT has stopped improving. The best one is still a version saved 20 minutes before the end of the third
  run. The fourth run started from it and ended weaker against most opponents.
* They did it by moving their weights only 4 to 21%.
* The Rebels first learned to attack with more than the neighbours could bring to the rescue. Then they learned to
  take undefended ground and let the Empire's troops starve. In the last run they went back to attacking troops, on ground the
  Empire had already won.
* There is no reliable sign that the Rebel GPT learned any of it from the map. The Empire GPT does know something of
  which locations touch.
* The attention moved only a little. What changed more is what the models do with what they look at.

```{code-cell} ipython3
import os, pathlib, random, sys, warnings

root = pathlib.Path.cwd()
while not (root / "sim").is_dir():
    if root == root.parent:
        raise RuntimeError("open this notebook from inside the ironandwhispers repository")
    root = root.parent
os.chdir(root); sys.path.insert(0, str(root))
warnings.filterwarnings("ignore", category=RuntimeWarning)

import numpy as np
import matplotlib.pyplot as plt

from sim.config import load_scenario
from sim.bots import EMPIRE_BOTS, INSURGENCY_BOTS, GlobEmpire
from sim.engine import Side, new_game
from gpt import draw, inside, karpathy_numpy as KN
from gpt.encoding import vocabulary as rebel_vocabulary
from gpt.policy import new_config as rebel_config, load_checkpoint
from gpt.empire_t3_encoding import vocabulary as empire_vocabulary
from gpt.empire_t3_policy import GptEmpireT3Policy, new_config as empire_config
from gpt.policy import GptPolicy

SC = load_scenario("baseline", location_value=True, counterforce=True, final_settling=False)
SAVED = root / "gpt" / "checkpoints"
# Four runs, end to end on one clock. Each began from the best Rebels of the one before, and from its final
# Empire except the last, which began from the best. What a side did after the moment the next run began from
# is dropped; KEPT is how many saved moments that leaves.
RUNS = ("cf5", "cf6", "cf7", "cf8")
SAVES = [inside.load_history(SAVED / f"{run}-history.npz") for run in RUNS]
KEPT = {"rebel": (11, 22, None, None), "empire": (None, None, 19, None)}
BEGAN = [sum(float(h["minutes"][-1]) for h in SAVES[:k]) for k in range(len(RUNS))]
def end_to_end(key, side, add=(0, 0, 0, 0)):
    return np.concatenate([h[key][(k > 0):KEPT[side][k]] + add[k] for k, h in enumerate(SAVES)])
H = {side: end_to_end(side, side) for side in KEPT}
CLOCK = {side: end_to_end("minutes", side, BEGAN) for side in KEPT}
EVALS = [inside.evaluations(SAVED / f"{run}-log.jsonl")[:-1] for run in RUNS]  # the last repeats the one before

NAMES = [t.label for t in SC.map.towns]
IDS = [t.id for t in SC.map.towns]

class Model:
    """One side: its architecture, its vocabulary, and its weights at each saved moment."""
    def __init__(self, side, colour, config, vocab, prompt_of):
        self.side, self.colour, self.config, self.vocab, self.prompt_of = side, colour, config, vocab, prompt_of
        self.random = inside.weights_of(config, KN.get_weights(config))
        self.copy = inside.weights_of(config, SAVES[0][f"{side}_copy"])
        self.over = [inside.weights_of(config, w) for w in H[side]]
        self.start, self.now = self.over[0], self.over[-1]
        self.minutes = CLOCK[side]
        self.some = list(range(len(self.over) - 1, -1, -4))[::-1]  # every fourth saved moment, for the slow measurements

def model(side):
    m = load_checkpoint(SAVED / f"cf8-{side}.json")["model"]
    if side == "rebel":
        v = rebel_vocabulary(SC, m["encoding"])
        return Model(side, draw.REBELS, rebel_config(SC, **m), v, lambda s: v.prompt(s, SC.hand_size))
    v = empire_vocabulary(SC)
    return Model(side, draw.EMPIRE, empire_config(SC, **m), v, v.prompt)

REBEL, EMPIRE = model("rebel"), model("empire")
def join(ax):
    for x in BEGAN[1:]: ax.axvline(x, color="#999", lw=1, ls="--")
plt.rcParams.update({"axes.spines.top": False, "axes.spines.right": False, "font.size": 9,
                     "axes.titlesize": 10, "figure.dpi": 110})
for m in (REBEL, EMPIRE):
    c = m.config
    print(f"{m.side:7} {c['n_layer']} layer(s), {c['n_head']} heads, width {c['n_embd']}, "
          f"{c['vocab_size']} tokens, {len(H[m.side][0]):,} weights, {len(m.over)} saved moments")
```

## 1. How the run went

Every margin is Rebels minus Empire, so up is good for the Rebels and down for the Empire. The left
panel is the two against each other, which cannot say *who* improved. The other two can: there the
opponent never changes.

```{code-cell} ipython3
def series(key, run):
    rows = [r for r in EVALS[run] if key in r]
    return ([r["minutes"] + BEGAN[run] for r in rows], [r[key]["margin"] for r in rows], [r[key]["se"] for r in rows])

panels = [("The two GPTs, as they train", [("R vs E", "", "#444444")]),
          ("The Rebel GPT against fixed Empire bots", [("R vs monoforce", "MonoForce", draw.REBELS), ("R vs monoloc", "MonoLoc", "#8fbfa3")]),
          ("The Empire GPT against fixed Rebels", [("mistforce vs E", "MistForce", draw.EMPIRE), ("R.old vs E", "an old Rebel GPT (cf4)", "#b79ad6")])]
fig, axes = plt.subplots(1, 3, figsize=(14, 3.6), sharey=True)
for ax, (title, lines) in zip(axes, panels):
    for key, label, colour in lines:
        for run in range(len(RUNS)):
            x, y, e = series(key, run)
            ax.fill_between(x, np.array(y) - 2 * np.array(e), np.array(y) + 2 * np.array(e), color=colour, alpha=0.15, lw=0)
            ax.plot(x, y, color=colour, lw=2, label=label if run == len(RUNS) - 1 else None)
    join(ax)
    ax.axhline(0, color="#999", lw=0.8); ax.set_title(title); ax.set_xlabel("minutes of training")
    if len(lines) > 1: ax.legend(fontsize=8, frameon=False)
axes[0].set_ylabel("Rebels ahead by (points)")
plt.tight_layout(); plt.show()
```

The bands are two standard errors, from 200 games a point.

The dashed lines are where the later runs begin, here and below. Each started from the Rebels' best version
of the run before, sometimes saved some minutes before its end, and the fourth from the best Empire too, which is why the
lines can jump there. The old Rebel GPT was only measured from the third run, when it joined the opponents.

The first hour closed a five-point gap between the two, and they stayed about level until the fourth run, when the
Rebels pulled ahead. Against the bots the Rebels have levelled off, because there is hardly anything left to win there. The Empire
is the side that stopped: in the fourth run its line against the old Rebel GPT climbs back to about zero, which is where it
stood at the start of the third.

Played out over 300 games a pairing, how often the **Rebels** win. The Empire GPT is shown as it was after each run, and
at its best:

| Rebels | v MonoForce | v MonoLoc | v Empire, 1 hour | v Empire, 3 hours | v Empire, 5 hours | v Empire, its best | v Empire, 7 hours |
|---|---|---|---|---|---|---|---|
| MistForce, the bot | 73% | | 47% | 32% | **54%** | 39% | 39% |
| the previous Rebel GPT (`cf4`) | 82% | | 30% | **55%** | 25% | 24% | **48%** |
| 1 hour, its best | 65% | 92% | 44% | 30% | 24% | 32% | 38% |
| 3 hours | 87% | 96% | 71% | 53% | 31% | 31% | 45% |
| 5 hours | 98% | 100% | 77% | 65% | 44% | 42% | 53% |
| 7 hours | 97% | 99% | 90% | 71% | 68% | 54% | 71% |

Read down a column and the later Rebels are nearly always the better ones. Read across the last two and the Empire gets worse: the version called "its
best" was saved at step 1,944 of the third run, the fourth run began from it, and two hours later it does worse
against every Rebel GPT here and no better against MistForce. The bold figures are clear steps back. Four versions saved during the
fourth run were played out too, and none was better all round. The old `cf4` Rebels, which cost the Empire most, were
among its opponents throughout, so this is not forgetting for want of practice.

Two things could explain it, and this run cannot tell them apart. The Empire GPT has one layer where the Rebels have two, so
it may be at its limit. And each run turns its random exploring back up at the start, which may knock a good version off
its perch faster than it can climb back.

Neither side ever trained against the GPTs from before `cf4`. Against that older Empire (`cf3`) the Rebels win 54%, the same
as after five hours. So the fourth run's gains are against the opponents they practise on.

## 2. The weights themselves

This is the whole of each model. A row of `wte` is what one token means; a row of `wpe` is what one
place in the sequence means, which is how a location is identified. `attn_w*` decide what looks at
what, `mlp_fc*` work on the result, and each row of `lm_head` is the pattern that votes for one token.
Blue is negative and red positive.

First the Rebel GPT at three moments: random, after copying MistForce, and after the seven hours of self-play.
The last row is the difference between the two before it, on a scale of its own because it is much smaller.

```{code-cell} ipython3
def weight_pictures(m, stages, names=None):
    names = names or [n for n in m.now if n not in ("wte", "lm_head")]
    fig, axes = plt.subplots(len(stages), len(names), figsize=(1.75 * len(names), 2.1 * len(stages)), squeeze=False)
    for r, (label, weights) in enumerate(stages):
        for c, name in enumerate(names):
            shown = [w for l, w in stages if not l.startswith("change")] if not label.startswith("change") else [weights]
            top = np.abs(np.concatenate([w[name].ravel() for w in shown])).max() * 0.7
            ax = axes[r, c]
            ax.imshow(weights[name], cmap="RdBu_r", vmin=-top, vmax=top, aspect="auto", interpolation="nearest")
            ax.set_xticks([]); ax.set_yticks([])
            for s in ax.spines.values(): s.set_visible(False)
            if r == 0: ax.set_title(name.replace("layer0.", "layer 1\n").replace("layer1.", "layer 2\n"), fontsize=8)
        axes[r, 0].set_ylabel(label)
    plt.tight_layout(); plt.show()

def change(m): return {n: m.now[n] - m.start[n] for n in m.now}

weight_pictures(REBEL, [("random", REBEL.random), ("copied", REBEL.copy), ("trained", REBEL.now), ("change", change(REBEL))])
```

```{code-cell} ipython3
weight_pictures(EMPIRE, [("random", EMPIRE.random), ("copied", EMPIRE.copy), ("start of run", EMPIRE.start), ("trained", EMPIRE.now), ("change", change(EMPIRE))])
```

Copying a bot makes the weights several times larger. Self-play then changes them so little that the
copied and trained rows look the same by eye. Here is that change as a number: how far each matrix has moved
from where the run started, as a share of its own size.

```{code-cell} ipython3
def movement(m):
    return {name: [np.linalg.norm(w[name] - m.start[name]) / np.linalg.norm(m.start[name]) for w in m.over]
            for name in m.now}

fig, axes = plt.subplots(1, 2, figsize=(14, 4.4))
for ax, m in zip(axes, (REBEL, EMPIRE)):
    moved = movement(m); names = sorted(moved, key=lambda n: -moved[n][-1])
    grid = np.array([moved[n] for n in names]) * 100
    im = ax.imshow(grid, aspect="auto", cmap="Greens" if m is REBEL else "Purples", vmin=0)
    ax.set_yticks(range(len(names)), names, fontsize=8); ax.set_xticks(range(0, len(m.over), 8), [f"{x:.0f}" for x in m.minutes[::8]], fontsize=7)
    ax.set_title(f"{m.side.title()} GPT: how far each matrix has moved (%)"); ax.set_xlabel("minutes")
    for i, n in enumerate(names): ax.text(len(m.over) - .3, i, f"{grid[i, -1]:.0f}", ha="left", va="center", fontsize=7)
plt.tight_layout(); plt.show()
```

The most movement is in the matrices that cast the final votes (`lm_head`) and ask the questions
(`attn_wq`), and it was still going on at the end. The meanings of the places (`wpe`) moved least of all: the models
kept their sense of which location is which and changed what they do about it.

## 3. What a token has come to mean

Nothing tells the model that 5 troops is more than 4: `troops 4` and `troops 5` start as two unrelated
rows of random numbers. If it has learned that troops are a quantity, neighbouring counts will have
similar rows. Each square compares two tokens by the angle between their rows: red is alike, blue opposite.

```{code-cell} ipython3
def alike(rows):
    unit = rows / np.linalg.norm(rows, axis=1, keepdims=True)
    return unit @ unit.T

def rebel_groups(w):
    v, b = REBEL.vocab, REBEL.vocab.COUNT_BINS
    seen = w["wte"][v.seen_base:v.seen_base + b * b].reshape(b, b, -1)
    return {"troops standing there": seen[:, :5].mean(1), "how strong the pile looks": seen[:4].mean(0),
            "real presence, unresolved": w["wte"][:b]}

def compare_groups(stages, groups, labels):
    keys = list(groups(stages[0][1]))
    fig, axes = plt.subplots(len(stages), len(keys), figsize=(3.0 * len(keys), 2.7 * len(stages)), squeeze=False)
    for r, (stage, w) in enumerate(stages):
        for c, key in enumerate(keys):
            ax = axes[r, c]; rows = groups(w)[key]
            im = ax.imshow(alike(rows - rows.mean(0)), cmap="RdBu_r", vmin=-1, vmax=1)
            t = labels[:len(rows) - 1] + [labels[len(rows) - 1] + "+"]
            ax.set_xticks(range(len(rows)), t); ax.set_yticks(range(len(rows)), t)
            if r == 0: ax.set_title(key)
        axes[r, 0].set_ylabel(stage)
    fig.colorbar(im, ax=axes, shrink=0.6, label="similarity"); plt.show()

digits = [str(i) for i in range(8)]
compare_groups([("random", REBEL.random), ("trained", REBEL.now)], rebel_groups, digits)
```

A red band along the diagonal that fades with distance is a number line. Troops and real presence have
one: small counts resemble each other, large counts resemble each other, and the two groups are opposites.
How strong a pile *looks* is less clear, and it is the newest input. The counts are averaged over the
other half of their token.

The Empire GPT packs a location into one token, (who holds it, what the cards could be worth, troops).

```{code-cell} ipython3
def empire_groups(w):
    t = w["wte"][:3 * 6 * 4].reshape(3, 6, 4, -1)
    return {"troops standing there": t[0].mean(0), "what the cards could be worth": t[0].mean(1)}

compare_groups([("random", EMPIRE.random), ("trained", EMPIRE.now)], empire_groups, digits)
```

The same tokens as points: the two directions in which the rows differ most.

```{code-cell} ipython3
fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
def plane(rows):
    c = rows - rows.mean(0); _, s, vt = np.linalg.svd(c, full_matrices=False)
    return c @ vt[:2].T, (s[:2] ** 2).sum() / (s ** 2).sum()

for ax, m, groups, key, cmap in ((axes[0], REBEL, rebel_groups, "troops standing there", "Greens"), (axes[1], EMPIRE, empire_groups, "what the cards could be worth", "Purples")):
    rows = groups(m.now)[key]
    xy, share = plane(rows)
    ax.plot(*xy.T, color="#bbbbbb", lw=1, zorder=1)
    ax.scatter(*xy.T, c=np.linspace(0.35, 1, len(xy)), cmap=cmap, vmin=0, vmax=1, s=170, zorder=2, edgecolor="white")
    for i, (x, y) in enumerate(xy): ax.annotate(digits[i] + ("+" if i == len(xy) - 1 else ""), (x, y), xytext=(9, 7), textcoords="offset points")
    ax.set_title(f"{m.side.title()} GPT: {key}\n({share:.0%} of the variation shown)"); ax.set_xticks([]); ax.set_yticks([])
plt.tight_layout(); plt.show()
```

The Rebel GPT's troop counts run more or less in order along a line, with 1 and 2 almost on top of each other and an empty location a long
way off: whether anyone is there matters more to it than how many. The Empire GPT's curve is nearly in order too.

## 4. Has it learned the map?

Neither model is told which locations touch. To find out what it worked out, add one troop at a
location, leave the rest of the board alone, and see how much its choice shifts at every location.
Over many real positions that gives a 12 by 12 table: the row is where the troop was added, the
column the location whose chance of being chosen moved. Squares that are truly next door are outlined,
and the diagonal is the location itself.

For the Rebels the choice is where the first card goes; for the Empire, where the first troop marches from.

```{code-cell} ipython3
def play_pair(rebel_w, empire_w, games=40, seed=0):
    KN.set_weights(REBEL.config, rebel_w); KN.set_weights(EMPIRE.config, empire_w)
    r = GptPolicy(config=REBEL.config, vocab=REBEL.vocab, hand_size=SC.hand_size, greedy=True)
    e = GptEmpireT3Policy(config=EMPIRE.config, vocab=EMPIRE.vocab, greedy=True, fit_builds=True)
    return inside.positions(SC, e, r, games, seed)

BOARDS = play_pair(H["rebel"][-1], H["empire"][-1])
NEAR = inside.adjacency(SC)
START = play_pair(H["rebel"][0], H["empire"][0], 30, 7)
sample = {s: random.Random(1).sample(BOARDS[s] + START[s], 300) for s in BOARDS}
print({k: (len(v), len(START[k])) for k, v in BOARDS.items()}, "positions from games of the final pair, and of the first")

def first_choice(m, w):
    """The chance of each location at the first placement or march, having declined to resolve."""
    v = m.vocab; actions = [v.action_id(t) for t in IDS]
    decline = v.skip if m is REBEL else v.none
    return lambda s: KN.softmax(inside.trace(m.config, w, m.prompt_of(s) + [decline])["logits"][-1, actions])

def moved_choice(m, w, n=300): return inside.influence(first_choice(m, w), IDS, sample[m.side][:n])

def bot_choice(m):
    """The hand-written teachers, measured the same way: the cards or marching troops at each location."""
    bot = INSURGENCY_BOTS["mistforce"](random.Random(0)) if m is REBEL else EMPIRE_BOTS["monoforce"](random.Random(0))
    def choice(s):
        turn = bot.choose(s); out = np.zeros(len(IDS))
        if m is REBEL:
            for t, ix in turn.placements.items(): out[IDS.index(t)] += len(ix)
        else:
            for src, _, n in turn.moves: out[IDS.index(src)] += n
        return out
    return choice

BOT = {m.side: inside.influence(bot_choice(m), IDS, sample[m.side]) for m in (REBEL, EMPIRE)}
fig, axes = plt.subplots(2, 3, figsize=(13, 9))
for row, m, bot in zip(axes, (REBEL, EMPIRE), ("MistForce", "MonoForce")):
    for ax, (label, g) in zip(row, [(f"{bot}, the bot it copied", BOT[m.side]), (f"{m.side.title()} GPT, copied", moved_choice(m, m.copy)),
                                    (f"{m.side.title()} GPT, trained", moved_choice(m, m.now))]):
        ax.imshow(g, cmap="Greens" if m is REBEL else "Purples", vmin=0, vmax=np.percentile(g, 98))
        for i, j in zip(*np.nonzero(NEAR)): ax.add_patch(plt.Rectangle((j - .5, i - .5), 1, 1, fill=False, ec="#333", lw=0.9))
        ax.set_xticks(range(12), NAMES, rotation=90, fontsize=7); ax.set_yticks(range(12), NAMES, fontsize=7)
        ax.set_title(f"{label}\nneighbours shift {inside.near_over_far(g, NEAR):.2f}x as much as others", fontsize=9)
    row[0].set_ylabel("a troop added at")
plt.tight_layout(); plt.show()
```

A model that has learned the roads has darker outlined squares than plain ones, and a number well above 1.
Dark *columns* mean something else: a location whose score is sensitive to troops anywhere at all. Those
can push the number above 1 by luck, so each is compared below with the same table scored on maps whose names have
been shuffled.

```{code-cell} ipython3
def shuffled_maps(g, n=2000):
    """The same table scored against maps with the location names shuffled: what no knowledge would give."""
    rng = np.random.default_rng(0); order = [rng.permutation(12) for _ in range(n)]
    return np.percentile([inside.near_over_far(g, NEAR[np.ix_(o, o)]) for o in order], [2.5, 97.5])

for m in (REBEL, EMPIRE):
    for label, w in (("copied", m.copy), ("start", m.start), ("trained", m.now)):
        g = moved_choice(m, w); lo, hi = shuffled_maps(g)
        print(f"{m.side:7} {label:8} {inside.near_over_far(g, NEAR):.2f}   shuffled maps give {lo:.2f} to {hi:.2f}")
    lo, hi = shuffled_maps(BOT[m.side]); print(f"{m.side:7} {'its bot':8} {inside.near_over_far(BOT[m.side], NEAR):.2f}   shuffled maps give {lo:.2f} to {hi:.2f}")

fig, ax = plt.subplots(figsize=(7.5, 3.6))
for m, bot in ((REBEL, "MistForce"), (EMPIRE, "MonoForce")):
    ax.plot(m.minutes[m.some], [inside.near_over_far(moved_choice(m, m.over[i], 80), NEAR) for i in m.some], color=m.colour, lw=2, marker="o", ms=5, label=f"{m.side.title()} GPT")
    y = inside.near_over_far(BOT[m.side], NEAR)
    ax.axhline(y, color=m.colour, lw=1, ls=":"); ax.text(m.minutes[-1] + 18, y, bot, ha="left", va="center", fontsize=8, color="#444")
join(ax); ax.axhline(1, color="#999", lw=0.8); ax.text(m.minutes[-1] + 18, 1, "no map", ha="left", va="center", fontsize=8, color="#666")
ax.set_xlabel("minutes of training"); ax.set_ylabel("shift at neighbours /\nshift elsewhere")
ax.set_title("How much each model knows of the map"); ax.legend(frameon=False); plt.show()
```

The first line for each side to read is its bot's, because it shows whether the test can see a map when there is one. For the
Empire it can, easily. For the Rebels it is a weak test: MistForce does use the map, and here it scores 1.35, just
inside what shuffled maps give. (The line chart uses fewer positions, so it is rougher than the table.)

The Empire GPT is above its shuffled maps, before and after, though it is still well short of MonoForce. The Rebel GPT is
not. On four fresh samples of 400 positions it scored 1.03, 1.06, 1.41 and 1.41, none of them outside chance, where
MistForce scored 1.34, 1.40, 1.51 and 1.63, the last two outside. So there is no evidence that it learned which troops can come
to the rescue, though with a test this weak a little knowledge could go unseen. Section 7 shows what it did instead.

## 5. Attention: what it looks at when it chooses

Each head hands out a fixed amount of attention, adding to 1, over everything earlier in the sequence.
Below is one position from the middle of a game, and where each head looks at the moment of each choice.

```{code-cell} ipython3
def pick(side, want=lambda s: True):
    pool = [s for s in BOARDS[side] if 4 <= s.round_number <= 7 and want(s) and sum(t.troops > 0 for t in s.towns.values()) >= 4]
    return random.Random(5).choice(pool)

def choose(m, w, state):
    """The model's whole greedy turn at one position: tokens fed, and each choice with its probabilities."""
    KN.set_weights(m.config, np.concatenate([w[n].ravel() for n in m.now]))
    policy = (GptPolicy(config=m.config, vocab=m.vocab, hand_size=SC.hand_size, greedy=True, record=True) if m is REBEL
              else GptEmpireT3Policy(config=m.config, vocab=m.vocab, greedy=True, record=True, fit_builds=True))
    turn = policy.choose(state); doc = policy.documents[-1]
    return turn, doc["prompt"] + [s["target"] for s in doc["steps"]], doc["steps"], len(doc["prompt"]) - 1

def attention_maps(m, w, state, wanted):
    turn, tokens, steps, first = choose(m, w, state)
    att = inside.trace(m.config, w, tokens)["attention"]
    spots = inside.town_positions(m.vocab); pos = draw._layout(state)
    L, HD = att.shape[:2]
    fig, axes = plt.subplots(len(wanted), L * HD, figsize=(1.75 * L * HD, 2.6 * len(wanted)), squeeze=False)
    for r, (name, step) in enumerate(wanted):
        target = m.vocab.town_of_action(steps[step]["target"])
        for c in range(L * HD):
            ax, a = axes[r, c], att[c // HD, c % HD, first + step]
            town = np.array([a[p].sum() for p in spots])
            for i, tid in enumerate(IDS):
                x, y = pos[tid]
                ax.add_patch(plt.Rectangle((x, y), .94, .94, fc=plt.get_cmap("Greens" if m is REBEL else "Purples")(min(1.0, float(town[i]) * 1.6)), ec="#c9c9c9", lw=.6))
                ax.text(x + .47, y + .5, f"{town[i]:.0%}" if town[i] >= .05 else "", ha="center", va="center", fontsize=6.5, color="white" if town[i] > .38 else "#222")
                if tid == target: ax.add_patch(plt.Rectangle((x, y), .94, .94, fill=False, ec="#111", lw=2))
            ax.set_xlim(-.1, 3.1); ax.set_ylim(4.1, -.1); ax.set_aspect("equal"); ax.axis("off")
            ax.set_title((f"layer {c // HD + 1}, head {c % HD + 1}\n" if r == 0 else "") + f"elsewhere {1 - town.sum():.0%}", fontsize=7.5)
        axes[r, 0].text(-.35, 2, name + "\n→ " + (dict(zip(IDS, NAMES)).get(target, "none")), rotation=90, ha="center", va="center", fontsize=8)
    plt.tight_layout(); plt.show()
    return turn

rs = pick("rebel", lambda s: len(s.hand) == 3)
turn, *_ = choose(REBEL, REBEL.now, rs)
draw.board(rs, title=f"The Rebels to move, hand {[c.presence for c in rs.hand]}: the trained choice", resolve=turn.resolve, size=.75,
           placements={k: [rs.hand[i].presence for i in v] for k, v in turn.placements.items()}); plt.show()
_ = attention_maps(REBEL, REBEL.now, rs, [("resolve", 0), ("card 1", 1), ("card 2", 2), ("card 3", 3)])
```

The outlined location is the one it chose. "Elsewhere" is attention on the start token, the hand and
its own earlier choices. A head that looks elsewhere nearly all the time has little to say about the locations for that choice.
Different heads have settled on different places, and some never look at the location that is chosen.

```{code-cell} ipython3
es = pick("empire")
turn, *_ = choose(EMPIRE, EMPIRE.now, es)
draw.board(es, title="The Empire to move: the trained choice", viewer=Side.EMPIRE, resolve=turn.resolve, size=.75,
           moves=turn.moves, produce=turn.produce); plt.show()
_ = attention_maps(EMPIRE, EMPIRE.now, es, [("resolve", 0), ("march 1 from", 1), ("march 1 to", 2), ("march 2 from", 3)])
```

One position can mislead, so here is each head's average over 150 positions: how its attention is
split at each choice, before and after the run.

```{code-cell} ipython3
def budget(m, w, names, parts):
    out = []
    for s in random.Random(2).sample(BOARDS[m.side], min(150, len(BOARDS[m.side]))):
        _, tokens, steps, first = choose(m, w, s)
        if len(steps) < len(names): continue
        att = inside.trace(m.config, w, tokens)["attention"].reshape(-1, len(tokens), len(tokens))
        out.append([[[a[first + k, p].sum() for p in parts(first)] for k in range(len(names))] for a in att])
    return np.mean(out, axis=0)

def show_budget(m, names, parts, labels):
    fig, axes = plt.subplots(2, 1, figsize=(12, 4.6), sharex=True)
    shades = [m.colour, "#c9a227", "#9a9a9a", "#e2e2e2"]
    for ax, (label, w) in zip(axes, (("start of run", m.start), ("trained", m.now))):
        b = budget(m, w, names, parts); heads, k, _ = b.shape
        for h in range(heads):
            x = h * (k + 1) + np.arange(k); base = np.zeros(k)
            for p, lab in enumerate(labels):
                ax.bar(x, b[h, :, p], bottom=base, color=shades[p], width=.86, ec="white", lw=1.2, label=lab if h == 0 else None); base += b[h, :, p]
            ax.text(x.mean(), 1.04, f"layer {h // m.config['n_head'] + 1}, head {h % m.config['n_head'] + 1}", ha="center", fontsize=8)
        ax.set_ylabel(label); ax.set_ylim(0, 1.12); ax.set_yticks([0, .5, 1], ["0", "50%", "100%"])
    axes[1].set_xticks([h * (k + 1) + i for h in range(heads) for i in range(k)], list(names) * heads, rotation=90, fontsize=7)
    axes[0].legend(ncol=4, frameon=False, fontsize=8, loc="lower left", bbox_to_anchor=(0, 1.12)); plt.tight_layout(); plt.show()

T = np.array(inside.town_positions(REBEL.vocab))
show_budget(REBEL, ["resolve", "card 1", "card 2", "card 3"],
            lambda f: [T[:, 0], T[:, 1], np.arange(25, 28), np.r_[0, np.arange(28, f + 4)]],
            ["who holds it, real presence", "troops, how it looks", "the hand", "start token and its own choices"])
```

```{code-cell} ipython3
TE = np.array(inside.town_positions(EMPIRE.vocab))[:, 0]
show_budget(EMPIRE, ["resolve", "1 from", "1 to", "2 from", "2 to"],
            lambda f: [TE, np.arange(13, f + 5), np.array([0])], ["the locations", "its own choices so far", "start token"])
```

Each head mostly keeps the job it had after the copying: the Rebels' first head reads the hand when placing the first card,
for instance, and the fourth checks who holds what before it. The changes are in degree. In the second layer the first two
heads now look less at who holds a location and more at the troops there, and by the third card the first head reads
the hand less than it did. In the Empire GPT, one head reads back its own earlier marches when choosing a second.

## 6. How a choice forms, layer by layer

The scores can be read off after any layer by applying the final step early, as if the network
stopped there. This follows the Rebels' first card in the position above; the Empire GPT has a single layer.

```{code-cell} ipython3
_, tokens, steps, first = choose(REBEL, REBEL.now, rs)
t = inside.trace(REBEL.config, REBEL.now, tokens)
legal = steps[1]["legal"]; z = inside.lens(REBEL.now, t["stream"])[:, first + 1][:, legal]
p = KN.softmax(z)
fig, axes = plt.subplots(1, len(p), figsize=(4 * len(p), 3.2), sharey=True, sharex=True)
for ax, row, title in zip(axes, p, ["before any layer"] + [f"after layer {i + 1}" for i in range(len(p) - 1)]):
    ax.barh(range(len(legal)), row, color=draw.REBELS, height=.7); ax.set_title(title); ax.set_xlim(0, 1)
    for i, v in enumerate(row):
        if v >= .05: ax.text(v + .02, i, f"{v:.0%}", va="center", fontsize=7.5)
axes[0].set_yticks(range(len(legal)), [NAMES[IDS.index(REBEL.vocab.town_of_action(x))] for x in legal]); axes[0].invert_yaxis()
fig.supxlabel("chance of placing the first card there", fontsize=9); plt.tight_layout(); plt.show()
```

Here the second layer changes the decision completely: after one layer the favourite is Belmar, where the Empire has one
troop on ground it has won, and the second moves to Joss, which nobody has touched and three cards will claim. That is one position,
but it is what a second layer is for.

## 7. The same positions, all through the run

What do the changed weights do? Each saved model is given the same positions, and asked only for its turn.

* **Rebels:** the share of cards placed on ground the Empire has already won, to retake it; and of the garrisons
  they leave looking beaten, how many are beaten by more than every neighbour together could bring.
* **Empire:** when a garrison could be beaten and there are troops close enough to make it certain, how
  often it does so.

```{code-cell} ipython3
def looks(s, t): return GlobEmpire.worst_case(s, t) + (0 if t.winner is None else SC.town_supply[t.id] * (1 if t.winner is Side.INSURGENCY else -1))

def rebel_habits(w):
    """Cards on Empire-won ground; and of the garrisons left looking beaten, those beyond any rescue."""
    from sim.engine import production_capacity
    cards = held = beaten = safe = 0
    for s in REBEL_SET:
        turn = choose(REBEL, w, s)[0]
        for tid, ix in turn.placements.items():
            t = s.towns[tid]; cards += len(ix); held += len(ix) * (t.winner is Side.EMPIRE)
            need = looks(s, t) + len(ix)
            if t.winner is not None or not t.troops or need <= t.troops: continue
            help_near = production_capacity(s, tid) + sum(s.towns[n].troops + production_capacity(s, n) for n in t.neighbors)
            beaten += 1; safe += t.troops + help_near < need
    return held / cards, safe / max(1, beaten), beaten

def empire_habits(w):
    from sim.engine import production_capacity, resolve_town
    chances = saved = left = 0
    for s in EMPIRE_SET:
        turn = choose(EMPIRE, w, s)[0]; b = s.clone()
        if turn.resolve: resolve_town(b, turn.resolve, Side.EMPIRE)
        cap = {t: production_capacity(b, t) for t in b.towns}
        after = {t: b.towns[t].troops + turn.produce.get(t, 0) for t in b.towns}
        for a, c, n in turn.moves: after[a] -= n; after[c] += n
        for t in b.towns.values():
            need = looks(b, t)
            if t.winner is Side.EMPIRE or not t.troops or t.troops >= need: continue
            if t.troops + cap[t.id] + sum(b.towns[n].troops + cap[n] for n in t.neighbors) < need or need - t.troops - cap[t.id] > 3: continue
            chances += 1; saved += after[t.id] >= need; left += after[t.id] == 0
    return saved / max(1, chances), left / max(1, chances), chances

take = lambda side: random.Random(4).sample(BOARDS[side] + START[side], 250)
REBEL_SET, EMPIRE_SET = take("rebel"), take("empire")
R, E = (np.array([habits(m.over[i]) for i in m.some]) for habits, m in ((rebel_habits, REBEL), (empire_habits, EMPIRE)))
def played(m, w, boards): 
    turns = [choose(m, w, s)[0] for s in boards]
    return [(t.resolve, str(sorted(t.placements.items()) if m is REBEL else (sorted(t.moves), sorted(t.produce.items())))) for t in turns]

fig, axes = plt.subplots(1, 3, figsize=(16, 3.6), sharey=True)
for m, boards in ((REBEL, REBEL_SET), (EMPIRE, EMPIRE_SET)):
    first_turns = played(m, m.start, boards)
    differs = [np.mean([a != b for a, b in zip(first_turns, played(m, m.over[i], boards))]) for i in m.some]
    axes[2].plot(m.minutes[m.some], differs, color=m.colour, lw=2, label=f"{m.side.title()} GPT"); print(m.side, "turns changed", np.round(differs, 2))
join(axes[2]); axes[2].set_title("Turns played differently from the start of the run"); axes[2].set_xlabel("minutes of training"); axes[2].legend(frameon=False, fontsize=8)
print("rebel habits", np.round(R[:, :2], 2).tolist()); print("empire habits", np.round(E[:, :2], 2).tolist())
for ax, data, m, labels in ((axes[0], R, REBEL, ("cards placed on ground the Empire has won", "garrisons it beats that no neighbour could save")),
                            (axes[1], E, EMPIRE, ("threatened garrisons made certain", "threatened garrisons withdrawn"))):
    join(ax); ax.plot(m.minutes[m.some], data[:, 0], color=m.colour, lw=2, label=labels[0]); ax.plot(m.minutes[m.some], data[:, 1], color=m.colour, lw=2, ls="--", label=labels[1])
    ax.set_title(f"{m.side.title()} GPT ({data[:, 2].min():.0f} or more chances a point)"); ax.set_xlabel("minutes of training"); ax.set_ylim(0, 1); ax.set_yticks([0, .5, 1], ["0", "50%", "100%"]); ax.legend(frameon=False, fontsize=8)
plt.tight_layout(); plt.show()
```

The left panel is the Rebels' first discovery, in the second run. They began to retake ground the Empire had won, and their attacks
more often went beyond any rescue. That is an answer to an Empire that reinforces, and it needs no map: pile on enough
and it no longer matters who is next door.

The later runs found something else, which shows up in whole games better than in single turns. Here are three ages of the
Rebels against the same opponent, the three-hour Empire, averaged over 300 games:

| Each game, the Rebels | after 3 hours | after 5 hours | after 7 hours |
|---|---|---|---|
| take open locations with troops in them | 0.9 | 0.3 | 0.2 |
| take empty open locations | 3.5 | 4.2 | 4.1 |
| retake empty locations from the Empire | 0.7 | 1.3 | 1.1 |
| retake locations with troops in them | 0.8 | 0.8 | 1.5 |
| score from battles | 1.9 | 1.8 | 2.0 |
| score from starved troops | 0.9 | 2.2 | 2.0 |
| score in all | 8.3 | 10.2 | 10.1 |
| the Empire's score | 8.5 | 8.9 | 7.6 |

In the third run the Rebels stopped attacking troops on open ground. They took the ground nobody was standing on, and with it
the supply, and the Empire's troops starved. The fourth run added a second half: they now go twice as often for garrisons
on ground the Empire has *won*. That hardly changes their own score. It takes more than a point a game off the Empire's.

The Empire's own habits hardly move. It makes a threatened garrison safe about half the time throughout, a little less at the
end than at the start, and withdraws a few more, though it plays more than half of these turns differently: it changed *which*
locations it chooses more than what kind of move it makes.

And one decision through the seven hours. This position was chosen *because* the Rebels' first card moved, so it
shows how a mind changes and not how often.

```{code-cell} ipython3
actions = [REBEL.vocab.action_id(t) for t in IDS]
def first_card(w, s):
    return KN.softmax(inside.trace(REBEL.config, w, REBEL.prompt_of(s) + [REBEL.vocab.skip])["logits"][-1, actions])

full = [s for s in REBEL_SET if len(s.hand) == 3 and 3 <= s.round_number <= 8]
shift = [np.abs(first_card(REBEL.now, s) - first_card(REBEL.start, s)).sum() for s in full]
cs = full[int(np.argmax(shift))]
grid = np.array([first_card(w, cs) for w in REBEL.over]).T
draw.board(cs, title=f"The Rebels to move, hand {[c.presence for c in cs.hand]}", size=.75); plt.show()
fig, ax = plt.subplots(figsize=(9, 3.6))
im = ax.imshow(grid, aspect="auto", cmap="Greens", vmin=0, vmax=1)
ax.set_yticks(range(12), NAMES); ax.set_xticks(range(0, len(REBEL.over), 7), [f"{x:.0f}" for x in REBEL.minutes[::7]]); ax.set_xlabel("minutes of training")
fig.colorbar(im, label="chance of placing there"); ax.set_title("One decision, as the Rebel GPT changed its mind"); plt.show()
```

For two hours it adds to Draymoor, against the Empire's biggest garrison. Then it wavers, and settles on the single troop at
Ilmen, apart from a short spell in the fourth run when it preferred empty Coldwater. Some moves come all at once, between two saved
moments: a small, steady change in the weights becomes a sudden change in play when two choices are close.

## 8. Is it using its whole width?

If a matrix is really doing only a few things, a few directions carry nearly all of it. This counts
the directions needed for 90% of each one. Close to the full width means the model is short of room;
well below means it could be smaller.

```{code-cell} ipython3
def directions(a, share=.9):
    s = np.linalg.svd(a, compute_uv=False) ** 2
    return int(np.searchsorted(np.cumsum(s) / s.sum(), share) + 1)

fig, axes = plt.subplots(1, 2, figsize=(13, 4), gridspec_kw={"width_ratios": [1.5, 1]})
for ax, m in zip(axes, (REBEL, EMPIRE)):
    names = list(m.now); y = np.arange(len(names)); width = m.config["n_embd"]
    before, now = [directions(m.random[n]) for n in names], [directions(m.now[n]) for n in names]
    ax.hlines(y, now, before, color="#cccccc", lw=2)
    ax.scatter(before, y, color="#aaaaaa", s=45, label="random", zorder=2); ax.scatter(now, y, color=m.colour, s=60, label="trained", zorder=3)
    ax.axvline(width, color="#999", lw=.8); ax.set_yticks(y, names, fontsize=8); ax.invert_yaxis(); ax.set_xlim(0, width + 1)
    ax.set_title(f"{m.side.title()} GPT: directions carrying 90% (width {width})"); ax.legend(frameon=False, fontsize=8, loc="lower left")
plt.tight_layout(); plt.show()
```

Trained matrices need nearly as many directions as random ones, so there is no obvious spare width in either
model. The drop is largest in the second layer's `mlp_fc2`.
