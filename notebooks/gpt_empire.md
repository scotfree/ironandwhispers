---
jupytext:
  formats: ipynb,md:myst
  text_representation:
    extension: .md
    format_name: myst
kernelspec:
  display_name: Python 3
  language: python
  name: python3
---

# A GPT for the Empire's strategic choices

The Empire's best bot, MonoLoc, wins about 39% against Mist2 with location
value on (option 103). This notebook sets up a GPT to make MonoLoc's two
strategic decisions — **which location to resolve** and **where the army
goes** — and trains it, first by copying MonoLoc and then by playing.

The model is Karpathy's dependency-free GPT from `lcgpt`, imported unmodified
through `gpt/shim.py`. Everything else is in `gpt/empire.py`.

Runs top to bottom in about eight minutes, six of them cloning. The training here is short enough to
watch; real runs belong in a script.

```{code-cell} ipython3
import json, os, pathlib, random, sys, time

# Run from the repository root, whatever directory the notebook was opened in.
root = pathlib.Path.cwd()
while not (root / "sim").is_dir():
    root = root.parent
os.chdir(root)
sys.path.insert(0, str(root))

import matplotlib.pyplot as plt

from gpt.shim import K
from gpt import empire as E
from gpt.scalar import params, get_weights, set_weights
from sim.bots import MonoLocEmpire, Mist2Insurgency
from sim.engine import play_game, Side

RUNS = root / "gpt" / "runs" / "empire"
RUNS.mkdir(parents=True, exist_ok=True)
```

## 1. The model

A GPT does one thing: given a sequence of tokens, it returns a score — a
*logit* — for every token in the vocabulary as a candidate for what comes next.
A softmax turns those scores into probabilities. In `lcgpt` the tokens are
letters and the sequence is a name. Here the tokens describe the board and the
Empire's choices, and "what comes next" is the next choice.

The model is tiny on purpose: every number in it is a Python object with its
own gradient (`K.Value`), so each token costs real time.

```{code-cell} ipython3
sc = E.scenario()
vocab = E.vocabulary(sc)
config = E.new_config(sc, n_embd=8, n_head=2, n_layer=1, seed=0)

print(f"vocabulary {vocab.size} tokens, context {vocab.block_size} positions")
print(f"{len(params(config))} parameters")
for name, matrix in config["state_dict"].items():
    print(f"  {name:18} {len(matrix)} x {len(matrix[0])}")
```

## 2. What the GPT decides, and what MonoLoc still does

`SteeredMonoLoc` is MonoLoc with two of its choices handed to a *chooser*:

1. **Resolve**: one of the locations the Empire is *certain* to win, or nothing.
   A gamble is not offered. The bot plans the rest of its turn on a copy of the
   board with the resolution already applied, and on a gamble that copy would
   need to know the hidden cards.
2. **The army**: stay, or step to any neighbouring location.

Everything else — claims, builds, gathering, pickets — is MonoLoc's, by rule.
With no chooser it is MonoLoc exactly, and so is a chooser that always returns
MonoLoc's own pick:

```{code-cell} ipython3
same = 0
for seed in range(20):
    r1 = random.Random(seed)
    a = play_game(sc, MonoLocEmpire(r1), Mist2Insurgency(r1), r1)
    r2 = random.Random(seed)
    b = play_game(sc, E.SteeredMonoLoc(E.Recorder(vocab), r2), Mist2Insurgency(r2), r2)
    same += a.scores == b.scores and a.round_number == b.round_number
print(f"{same} of 20 games identical")
```

## 3. A turn as tokens

The board is one token per location, in map order — so *which* location a
token describes is carried by its position, and the model has to learn the map.
An open location's token packs two binned numbers: the **worst** its pile could
be (`p`, face-down cards counted at the best card in the deck — only what the
Empire may know) and the troops standing there (`t`). Won locations are `won:E`
or `won:R`.

Then come the choices. Each is read off the logits at the previous position,
masked to the legal options, and fed back in so the next choice can see it.

```{code-cell} ipython3
recorder = E.Recorder(vocab)
rng = random.Random(3)
play_game(sc, E.SteeredMonoLoc(recorder, rng), Mist2Insurgency(rng), rng)

turn = next(t for t in recorder.turns[2:] if len(t.decisions) == 2)
print("board:  ", " ".join(vocab.describe(x) for x in turn.prompt))
for kind, (legal, chosen) in zip(["resolve", "army"], turn.decisions):
    print(f"{kind:8} options {[vocab.describe(x) for x in legal]}  MonoLoc chose {vocab.describe(chosen)}")
```

The first army option is always staying where it is.

## 4. A corpus from the teacher

Cloning needs examples: MonoLoc's turns against Mist2, written down. A choice
with only one legal option is *forced* — its probability is 1 whatever the
weights — so it teaches nothing and carries no loss, though it stays in the
sequence.

```{code-cell} ipython3
t0 = time.time()
corpus = E.teacher_corpus(1000, seed=0)
real = [(legal, chosen) for t in corpus for legal, chosen in t.decisions if len(legal) > 1]
print(f"{len(corpus)} turns from 1000 games in {time.time() - t0:.0f}s")
print(f"{len(real)} real choices, {sum(len(l) for l, _ in real) / len(real):.1f} options each on average")

resolve_real = [d for t in corpus for d in t.decisions[:1] if len(d[0]) > 1]
skips = sum(chosen == vocab.skip for _, chosen in resolve_real)
print(f"when it has a certain win available, MonoLoc declines it {skips / len(resolve_real):.0%} of the time")
```

## 5. The loss, by hand

### Cloning: cross-entropy

For one choice, the model's logits over the *legal* options go through a
softmax, and the loss is minus the log of the probability it gave the
teacher's choice:

$$L_\text{clone} = -\log p(\text{teacher's choice} \mid \text{board, earlier choices})$$

Perfect agreement makes it 0; spreading probability evenly over $n$ options
makes it $\log n$. Here is one choice worked through:

```{code-cell} ipython3
import math

legal, chosen = turn.decisions[1]          # the army choice from the turn above

def army_choice_graph():
    """A fresh forward pass up to the army choice: its legal logits and probabilities."""
    keys, values = [[]], [[]]
    for pos, token in enumerate(turn.prompt):
        K.gpt(config, token, pos, keys, values)
    logits = K.gpt(config, turn.decisions[0][1], len(turn.prompt), keys, values)  # feed the resolve choice
    legal_logits = [logits[t] for t in legal]
    return legal_logits, K.softmax(legal_logits)

legal_logits, probs = army_choice_graph()
loss = -probs[legal.index(chosen)].log()

for t, z, p in zip(legal, legal_logits, probs):
    mark = "  <- teacher" if t == chosen else ""
    print(f"{vocab.describe(t):12} logit {z.data:+.3f}   p {p.data:.3f}{mark}")
print(f"\nloss = -log {probs[legal.index(chosen)].data:.3f} = {loss.data:.3f}   (uniform would be log {len(legal)} = {math.log(len(legal)):.3f})")
```

What the gradient does is the useful part. For a softmax followed by
$-\log p_a$, the gradient with respect to each logit is $p_j - [j = a]$: the
teacher's logit is pushed **up** by $1 - p_a$, every other logit **down** by
its own probability. Checking that against autograd:

```{code-cell} ipython3
loss.backward()
for t, z, p in zip(legal, legal_logits, probs):
    expected = p.data - (1.0 if t == chosen else 0.0)
    print(f"{vocab.describe(t):12} dL/dlogit {z.grad:+.4f}   p_j - [j=a] {expected:+.4f}")
```

### Policy gradient: the same expression, weighted

With no teacher, the model plays: it **samples** each choice from its own
probabilities, the game ends, and every choice it made is scored by how the
game went compared with usual — the **advantage** $A$:

$$L_\text{RL} = -A \cdot \log p(\text{the choice it made} \mid \text{board, earlier choices})$$

That is the cloning loss with two substitutions: the action is the model's
own sample rather than the teacher's, and there is a coefficient $A$ in front.
Positive $A$ (a better game than average) pushes the choice up exactly as
cloning would; negative $A$ pushes it down. Cloning *is* policy gradient with
$A = 1$ and the teacher's action, which is why cloned weights can go straight
into a policy-gradient run.

```{code-cell} ipython3
for advantage in (+1.0, -0.5):
    for p in params(config):
        p.grad = 0
    legal_logits, probs = army_choice_graph()   # a fresh graph: backward() accumulates
    (-advantage * probs[legal.index(chosen)].log()).backward()
    grads = ", ".join(f"{vocab.describe(t)} {z.grad:+.3f}" for t, z in zip(legal, legal_logits))
    print(f"A = {advantage:+.1f}:  {grads}")
for p in params(config):
    p.grad = 0
```

Two things follow, and both matter when reading training output:

- **The cloning loss is a real curve.** It falls as the model learns, and
  *agreement* — how often the model's top choice is the teacher's — is the
  readable version of the same thing.
- **The policy-gradient loss is not.** Its value depends on the batch's
  advantages and means nothing; only its gradient does. Judge a policy-gradient
  run by the margin it plays for, never by its loss.

In `E.reinforce` the advantage for a whole game is its final margin (Empire
minus rebels) less the batch mean, over the batch's standard deviation, and
every choice in that game shares it. A game produces one number, so credit
cannot be split more finely without a model of which turn mattered — that is
why policy gradient needs so many games.

## 6. Cloning

Batches of 32 turns, Adam with a decaying learning rate. A trial at 300 steps
reached about 80% agreement; this runs 150 (about six minutes). The curves
are jumpy because each step sees only 32 turns.

```{code-cell} ipython3
config = E.new_config(sc, seed=0)
untrained = get_weights(config)

t0 = time.time()
history = E.clone(config, corpus, steps=150, batch=32, lr=0.01, log_every=25)
print(f"{time.time() - t0:.0f}s")
cloned = get_weights(config)
json.dump(cloned, open(RUNS / "clone.json", "w"))

fig, ax = plt.subplots(1, 2, figsize=(10, 3))
ax[0].plot([h["loss"] for h in history]); ax[0].set_title("cross-entropy per choice"); ax[0].set_xlabel("step")
ax[1].plot([h["agree"] for h in history]); ax[1].set_title("agreement with MonoLoc"); ax[1].set_xlabel("step")
plt.show()
```

## 7. How it plays

Against Mist2 with location value on, 100 games each on the same seeds.
*Greedy* takes the model's most probable choice; *sampled* draws from its
probabilities, which is how it plays while being trained.

```{code-cell} ipython3
def gpt_empire(weights, greedy):
    cfg = E.new_config(sc)
    set_weights(cfg, weights)
    return lambda rng: E.SteeredMonoLoc(E.GptChooser(cfg, vocab, rng, greedy=greedy), rng)

contenders = {
    "MonoLoc (the teacher)": lambda rng: MonoLocEmpire(rng),
    "untrained GPT, sampled": gpt_empire(untrained, greedy=False),
    "cloned GPT, greedy": gpt_empire(cloned, greedy=True),
    "cloned GPT, sampled": gpt_empire(cloned, greedy=False),
}
for name, make in contenders.items():
    r = E.evaluate(make, games=100)
    print(f"{name:24} wins {r['win']:.0%}   margin {r['margin']:+.2f}")
```

Untrained, it wins almost nothing, even though the claims, builds and pickets
are still MonoLoc's. So these two choices are where most of MonoLoc's strength
comes from, and they are worth learning.

The clone falls well short of its teacher despite agreeing on about 80% of
choices. A game is about twenty real choices, and a disagreement early — the
army stepping the wrong way — changes every board after it, so per-choice
agreement compounds. Longer cloning and a wider model are the cheap things to
try before policy gradient.

## 8. Policy gradient, briefly

From the cloned weights: each step plays 8 games against Mist2, sampling every
choice, then nudges the weights toward the choices in games that beat the
batch's average margin. Ten steps — enough to see the machinery turn over, not
enough to change the result. A trial of 40 steps (16 games each, eight minutes)
did not move the win rate outside noise; the rebel experiment needed about an
hour of this to improve on its clone.

```{code-cell} ipython3
set_weights(config, cloned)
t0 = time.time()
rl = E.reinforce(config, steps=10, batch=8, lr=0.002, log_every=1)
print(f"{time.time() - t0:.0f}s")
json.dump(get_weights(config), open(RUNS / "reinforce.json", "w"))
```

The batch margin above jumps around: eight games of a noisy game. That noise is
the signal policy gradient has to average away, and it is why the printed loss
would tell you nothing.

## What a real run needs

- **More games per step and more steps.** Batches of 16-32 games and a few
  hundred steps — an hour or more of single-process time, so a script with
  worker processes, as `gpt/train.py` did for the rebels.
- **Select checkpoints on games played, not on loss.** Evaluate on fixed seeds
  every so often and keep the best.
- **One opponent.** Mist2 only. The rebel experiment's main failure was farming
  a weak opponent mixed into training.
- **If it plateaus at MonoLoc's ceiling**, the next step is a bigger action
  space: let the GPT choose claims as well, or write the whole turn as orders.
