"""What GPT Empire-T3 is worth, against named opponents.

Mirrors `evaluate.py`, side-swapped. Margin stays rebels-minus-Empire, the
sign used everywhere else in this project, so "falling" still reads as "good
for the Empire" — only the win-rate column flips to the Empire's own wins.
Opponents are looked up in the same `_W['opponents']` the training workers
already resolved (`empire_t3_train.worker_init`), so "gpt_rebel" — the frozen
loaded rebel GPT — needs no second loading path here.
"""

from __future__ import annotations

import random
import statistics as stats

from sim.engine import Side, play_game, winner

from . import karpathy_numpy as KN
from .empire_t3_policy import GptEmpireT3Policy
from .empire_t3_train import _W


def eval_task(job: tuple) -> list[tuple[int, bool]]:
    """(margin, Empire won) for each game. `empire` is a weight vector or a bot name."""
    empire, seed, games, greedy, opponent = job
    from sim.bots import EMPIRE_BOTS

    config, vocab, scenario = _W['config'], _W['vocab'], _W['scenario']
    opponent_factories = {name: factory for name, factory, _ in _W['opponents']}
    if not isinstance(empire, str):
        KN.set_weights(config, empire)
    out = []
    for index in range(games):
        rng = random.Random(seed * 7919 + index)
        if isinstance(empire, str):
            player = EMPIRE_BOTS[empire](rng)
        else:
            player = GptEmpireT3Policy(config=config, vocab=vocab, rng=rng, greedy=greedy)
        rebels = opponent_factories[opponent](rng)
        state = play_game(scenario, player, rebels, rng)
        margin = state.scores[Side.INSURGENCY] - state.scores[Side.EMPIRE]
        out.append((margin, winner(state) is Side.EMPIRE))
    return out


def summarise(results: list[tuple[int, bool]]) -> dict:
    margins = [m for m, _ in results]
    return {
        "games": len(margins),
        "margin": round(stats.mean(margins), 3),
        "se": round(stats.pstdev(margins) / len(margins) ** 0.5, 3) if len(margins) > 1 else 0.0,
        "wins": round(sum(w for _, w in results) / len(results), 4),
    }


def evaluate(pool, empire, games_per_bot: int, opponents: list[str], seed: int = 0,
             modes: tuple[bool, ...] = (False, True), chunks: int = 8) -> dict:
    jobs = []
    for greedy in modes:
        for o, opponent in enumerate(opponents):
            for c in range(chunks):
                jobs.append((empire, seed * 1009 + c * 131 + o * 17,
                             max(1, games_per_bot // chunks), greedy, opponent))
    results = pool.map(eval_task, jobs)

    out: dict[str, list] = {}
    for job, games in zip(jobs, results):
        label = "bot" if isinstance(empire, str) else ("greedy" if job[3] else "sampled")
        out.setdefault(f"{label}/{job[4]}", []).extend(games)
    return {key: summarise(value) for key, value in sorted(out.items())}
