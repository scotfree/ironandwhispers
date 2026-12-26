"""The two objectives, computed in one batched pass, and the workers that play games.

Cloning and policy gradient are the same computation with a different
coefficient in front of each log-probability:

    clone:     L = -(1/n) * sum_t      log pi(teacher_t | s_t)
    reinforce: L = -(1/n) * sum_t A_t * log pi(a_t | s_t)   - beta * sum_t H_t

so cross-entropy is policy gradient with the advantage clamped to 1 and the
action fixed to the teacher's. That is why cloned weights can be handed straight
to the policy-gradient run without touching anything else.

**The number these print is not a training curve.** A cross-entropy falls as a
clone improves, but the policy-gradient surrogate's *value* is meaningless: it
is an advantage-weighted log-probability whose gradient happens to be the one
we want. Watch the margin against the Empire bots instead.

**Who does what.** Games are the expensive part now — the engine and the Empire
bots are plain Python — so workers only *play*: each takes the weights, plays its
share of games with no graph, and sends back the documents it wrote and the
rewards. The main process stacks every decision of every game into one padded
batch and takes the gradient in a single `gpt_sequence` pass. Under the scalar
GPT each worker had to keep a whole episode's graph alive until the reward was
known; nothing like that is needed any more.

The scaling is the September runs' on purpose — each document's (or episode's)
terms averaged, then averaged over documents (or episodes) — so the learning
rates found then still mean the same thing.
"""

from __future__ import annotations

import random

import numpy as np

from sim.config import load_scenario
from sim.engine import Side, apply_empire_turn, apply_insurgency_turn, new_game, prepare_turn

from . import karpathy_numpy as KN
from .encoding import vocabulary
from .policy import GptPolicy, new_config

# Per-process state, built once by the pool initializer.
_W: dict = {}


def worker_init(scenario_id: str, overrides: dict, model: dict,
                opponents: list[tuple[str, float]]) -> None:
    from sim.bots import EMPIRE_BOTS

    scenario = load_scenario(scenario_id, **overrides)
    _W['scenario'] = scenario
    _W['vocab'] = vocabulary(scenario, model.get("encoding", "town"))
    _W['config'] = new_config(scenario, **model)
    _W['opponents'] = [(name, EMPIRE_BOTS[name], weight) for name, weight in opponents]


# -- the shared computation ---------------------------------------------------

def document_logp(config, documents: list[dict], with_entropy: bool = False):
    """log pi(target | legal) for every decision of every document, in one pass.

    A document's decision i reads the logits after its prompt and its first i
    targets, so the sequence fed is `prompt + targets[:-1]` and decision i is
    row `len(prompt) - 1 + i`. Returns (logp, entropy or None, owner, correct):
    `owner[j]` is the document decision j belongs to, `correct[j]` whether the
    policy's own favourite was the target.
    """
    sequences, rows, owners, legal_masks, targets = [], [], [], [], []
    vocab_size = config['vocab_size']
    for d, doc in enumerate(documents):
        steps = doc['steps']
        if not steps:
            continue
        seq = list(doc['prompt']) + [s['target'] for s in steps[:-1]]
        base = len(doc['prompt']) - 1
        b = len(sequences)
        sequences.append(seq)
        for i, step in enumerate(steps):
            mask = np.full(vocab_size, KN.NEG)
            mask[step['legal']] = 0.0
            rows.append((b, base + i))
            owners.append(d)
            legal_masks.append(mask)
            targets.append(step['target'])

    T = max(len(s) for s in sequences)
    batch = np.array([s + [0] * (T - len(s)) for s in sequences])   # right-pad; causal, so harmless
    logits = KN.gpt_sequence(config, batch)                         # (B, T, V)
    b_idx = np.array([r[0] for r in rows])
    t_idx = np.array([r[1] for r in rows])
    picked = logits[b_idx, t_idx]                                    # (N, V)
    logp_all = KN.log_softmax(picked + np.stack(legal_masks))
    n = len(targets)
    targets = np.array(targets)
    logp = logp_all[np.arange(n), targets]

    entropy = None
    if with_entropy:
        entropy = -(logp_all.exp() * logp_all).sum(axis=-1)

    correct = logp_all.data.argmax(axis=-1) == targets
    return logp, entropy, np.array(owners), correct


# -- objective 1: clone the teacher -------------------------------------------

def clone_loss(config, documents: list[dict]):
    """Teacher-forced cross-entropy, each document's steps averaged, then over documents."""
    logp, _, owner, correct = document_logp(config, documents)
    counts = np.bincount(owner, minlength=len(documents))
    weight = 1.0 / (counts[owner] * len(documents))
    loss = -(logp * weight).sum()
    return loss, float(correct.mean()), int(len(correct))


# -- objective 2: policy gradient ---------------------------------------------

def play_episode(config, scenario, vocab, empire_bot, rng) -> dict:
    """One game with the policy writing its turns down.

    The reward for an Insurgency turn is the change in margin across the whole
    round — its own resolution plus whatever the Empire's reply cost it — so
    credit lands on the turn that caused it rather than on the end of the game.
    """
    policy = GptPolicy(config=config, vocab=vocab, hand_size=scenario.hand_size,
                       rng=rng, record=True)
    state = new_game(scenario, rng)
    empire = empire_bot(rng)

    rewards: list[float] = []
    margin = 0.0

    for _ in range(2000):
        prepare_turn(state)
        if state.game_over:
            break
        if state.to_move is Side.INSURGENCY:
            rewards.append(0.0)
            apply_insurgency_turn(state, policy.choose(state))
        else:
            apply_empire_turn(state, empire.choose(state))
            now = state.scores[Side.INSURGENCY] - state.scores[Side.EMPIRE]
            if rewards:
                rewards[-1] += now - margin
            margin = now

    final = state.scores[Side.INSURGENCY] - state.scores[Side.EMPIRE]
    if rewards:
        rewards[-1] += final - margin       # the end-of-game sweep lands here
    return {"documents": policy.documents, "rewards": rewards, "final": final,
            "rounds": len(rewards)}


def play_task(job: tuple) -> list[dict]:
    """Play `games` episodes against opponents drawn by weight; no gradients here."""
    weights, seed, games = job
    config, vocab, scenario = _W['config'], _W['vocab'], _W['scenario']
    KN.set_weights(config, weights)
    rng = random.Random(seed)
    names = [o[0] for o in _W['opponents']]
    bots = [o[1] for o in _W['opponents']]
    odds = [o[2] for o in _W['opponents']]

    episodes = []
    for _ in range(games):
        i = rng.choices(range(len(bots)), weights=odds)[0]
        episode = play_episode(config, scenario, vocab, bots[i], rng)
        episode["opponent"] = names[i]
        episodes.append(episode)
    return episodes


def rewards_to_go(rewards: list[float], gamma: float) -> list[float]:
    """So no action is credited with points scored before it."""
    out = [0.0] * len(rewards)
    running = 0.0
    for t in range(len(rewards) - 1, -1, -1):
        running = rewards[t] + gamma * running
        out[t] = running
    return out


def reinforce_loss(config, episodes: list[dict], baseline: float, scale: float,
                   gamma: float, entropy_beta: float):
    """The policy-gradient surrogate over a batch of episodes. Returns (loss, returns)."""
    documents, advantages, episode_of = [], [], []
    returns = []
    for e, episode in enumerate(episodes):
        to_go = rewards_to_go(episode["rewards"], gamma)
        returns.extend(to_go)
        for turn, doc in enumerate(episode["documents"]):
            documents.append(doc)
            advantages.append((to_go[turn] - baseline) / scale)
            episode_of.append(e)

    logp, entropy, owner, _ = document_logp(config, documents, with_entropy=bool(entropy_beta))
    advantage = np.array(advantages)[owner]
    episode = np.array(episode_of)[owner]

    # each episode's terms are averaged, as the scalar version did: one per decision,
    # plus one entropy term per decision that had more than one legal move
    # (decisions come out of document_logp in document order, then step order)
    multi = np.array([len(step['legal']) > 1 for doc in documents for step in doc['steps']])
    terms = np.bincount(episode, minlength=len(episodes)).astype(float)
    if entropy_beta:
        terms += np.bincount(episode, weights=multi.astype(float), minlength=len(episodes))
    weight = 1.0 / (terms[episode] * len(episodes))

    loss = -(logp * (advantage * weight)).sum()
    if entropy_beta:
        loss = loss - (entropy * (entropy_beta * multi * weight)).sum()
    return loss, returns
