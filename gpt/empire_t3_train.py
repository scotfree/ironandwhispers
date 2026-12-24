"""Workers for GPT Empire-T3: play games, write documents, no gradients here.

`train.document_logp`/`train.reinforce_loss`/`train.rewards_to_go` are reused
unchanged — they are side-agnostic already (nothing in them knows which side a
document came from), which is exactly what lets this module supply only the
Empire-specific half: who the opponents are and how a round's reward is
credited, mirrored from `train.py`'s rebel-side version with the sign and the
side of the turn swapped.

**Opponents** are named either by their key in `sim.bots.INSURGENCY_BOTS`, or
the one special name `"gpt_rebel"` — a frozen, greedy rebel GPT loaded from a
checkpoint path, standing in for "the best GPT rebel" as a fixed sparring
partner. It never trains here; only the Empire-T3 weights move.
"""

from __future__ import annotations

import random

from sim.config import load_scenario
from sim.engine import Side, apply_empire_turn, apply_insurgency_turn, new_game, prepare_turn

from . import karpathy_numpy as KN
from .empire_t3_encoding import vocabulary
from .empire_t3_policy import GptEmpireT3Policy, new_config
from .policy import GptPolicy, load_checkpoint
from .policy import new_config as rebel_new_config
from .encoding import vocabulary as rebel_vocabulary

# Per-process state, built once by the pool initializer.
_W: dict = {}


def _make_gpt_rebel_factory(scenario, checkpoint_path: str):
    checkpoint = load_checkpoint(checkpoint_path)
    config = rebel_new_config(scenario, **checkpoint["model"])
    KN.set_weights(config, checkpoint["weights"])
    vocab = rebel_vocabulary(scenario)

    def factory(rng):
        return GptPolicy(config=config, vocab=vocab, hand_size=scenario.hand_size,
                         rng=rng, greedy=True)
    return factory


def worker_init(scenario_id: str, overrides: dict, model: dict,
                opponents: list[tuple[str, float]], gpt_rebel_checkpoint: str | None) -> None:
    from sim.bots import INSURGENCY_BOTS

    scenario = load_scenario(scenario_id, **overrides)
    _W['scenario'] = scenario
    _W['vocab'] = vocabulary(scenario)
    _W['config'] = new_config(scenario, **model)

    resolved = []
    for name, weight in opponents:
        if name == "gpt_rebel":
            factory = _make_gpt_rebel_factory(scenario, gpt_rebel_checkpoint)
        else:
            factory = INSURGENCY_BOTS[name]
        resolved.append((name, factory, weight))
    _W['opponents'] = resolved


# -- objective 2: policy gradient, Empire side --------------------------------

def play_episode(config, scenario, vocab, insurgency_bot, rng) -> dict:
    """One game with the Empire-T3 policy writing its turns down.

    The reward for an Empire turn is the change in (rebels minus Empire)
    margin across the whole round, negated — the mirror of `train.py`'s
    rebel-side version: a falling margin is good for the Empire, so its
    reward is `margin_before - margin_after`, credited to its own last turn.
    """
    policy = GptEmpireT3Policy(config=config, vocab=vocab, rng=rng, record=True)
    state = new_game(scenario, rng)
    rebels = insurgency_bot(rng)

    rewards: list[float] = []
    margin = 0.0

    for _ in range(2000):
        prepare_turn(state)
        if state.game_over:
            break
        if state.to_move is Side.EMPIRE:
            rewards.append(0.0)
            apply_empire_turn(state, policy.choose(state))
        else:
            apply_insurgency_turn(state, rebels.choose(state))
            now = state.scores[Side.INSURGENCY] - state.scores[Side.EMPIRE]
            if rewards:
                rewards[-1] += margin - now
            margin = now

    final = state.scores[Side.INSURGENCY] - state.scores[Side.EMPIRE]
    if rewards:
        rewards[-1] += margin - final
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
