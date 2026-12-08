"""What the policy is worth, in the same units as every other bot.

Margin is rebel score minus Empire score, which is the quantity the policy is
trained on. Win rate is reported too but it is the noisier statistic — scores
are small integers and a third of games can be level on points.

Every number is per opponent. The September runs averaged over two Empire bots
and chose checkpoints on that average, which rewarded farming the weak one; an
"overall" figure is deliberately not computed here.

Sampled and greedy are both reported. A policy with high entropy plays better
greedily, and one that has collapsed plays the same either way, so the gap is a
cheap read on whether exploration is dead. Greedy is what would ship.

The same task measures a hand-written rebel bot when given its name instead of
weights, so the reference line comes from exactly the same games.
"""

from __future__ import annotations

import random
import statistics as stats

from sim.engine import Side, play_game, winner

from . import karpathy_numpy as KN
from .policy import GptPolicy
from .train import _W


def eval_task(job: tuple) -> list[tuple[int, bool]]:
    """(margin, rebels won) for each game. `rebel` is a weight vector or a bot name."""
    rebel, seed, games, greedy, opponent = job
    from sim.bots import EMPIRE_BOTS, INSURGENCY_BOTS

    config, vocab, scenario = _W['config'], _W['vocab'], _W['scenario']
    if not isinstance(rebel, str):
        KN.set_weights(config, rebel)
    out = []
    for index in range(games):
        rng = random.Random(seed * 7919 + index)
        if isinstance(rebel, str):
            player = INSURGENCY_BOTS[rebel](rng)
        else:
            player = GptPolicy(config=config, vocab=vocab, hand_size=scenario.hand_size,
                               rng=rng, greedy=greedy)
        state = play_game(scenario, EMPIRE_BOTS[opponent](rng), player, rng)
        margin = state.scores[Side.INSURGENCY] - state.scores[Side.EMPIRE]
        out.append((margin, winner(state) is Side.INSURGENCY))
    return out


def summarise(results: list[tuple[int, bool]]) -> dict:
    margins = [m for m, _ in results]
    return {
        "games": len(margins),
        "margin": round(stats.mean(margins), 3),
        "se": round(stats.pstdev(margins) / len(margins) ** 0.5, 3) if len(margins) > 1 else 0.0,
        "wins": round(sum(w for _, w in results) / len(results), 4),
    }


def evaluate(pool, rebel, games_per_bot: int, opponents: list[str], seed: int = 0,
             modes: tuple[bool, ...] = (False, True), chunks: int = 8) -> dict:
    """Against every opponent, sampled and greedy, spread over the pool.

    Keyed "greedy/monoloc" and so on. A bot name for `rebel` plays it instead
    (its own randomness is the only kind it has, so pass modes=(False,)).
    """
    jobs = []
    for greedy in modes:
        for o, opponent in enumerate(opponents):
            for c in range(chunks):
                jobs.append((rebel, seed * 1009 + c * 131 + o * 17,
                             max(1, games_per_bot // chunks), greedy, opponent))
    results = pool.map(eval_task, jobs)

    out: dict[str, list] = {}
    for job, games in zip(jobs, results):
        label = "bot" if isinstance(rebel, str) else ("greedy" if job[3] else "sampled")
        out.setdefault(f"{label}/{job[4]}", []).extend(games)
    return {key: summarise(value) for key, value in sorted(out.items())}
