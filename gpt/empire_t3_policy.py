"""GPT Empire-T3 as a playable Empire bot, on `karpathy_numpy`.

`GptEmpireT3Policy.choose(state) -> EmpireTurn` is the same interface every
other bot implements, so it drops into `play_game`/`sim.run` unchanged. Unlike
`empire_policy.py`'s `ClaimingMonoLoc`, nothing here wraps a hand-written bot:
every decision — resolve, and up to three single-troop marches — is the
model's own, building to capacity automatically in between (see
`empire_t3_encoding.py`'s docstring for why that one step is not a token).

Resolution and building are worked out on a cloned board (`state.clone()`),
exactly as the hand-written bots do, so the move decisions that follow see the
board as it will actually stand this turn — a town just won this turn is
buildable and marchable-from in the same breath, matching
`apply_empire_turn`'s own ordering (resolve, then build, then move).
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

import numpy as np

from sim.bots import GlobEmpire
from sim.engine import (EmpireTurn, GameState, Side, ceiling, component_of, production_capacity,
                        production_sites, resolve_town, troops_in)

from . import karpathy_numpy as KN
from .empire_t3_encoding import MOVE_SLOTS, Vocabulary, vocabulary


def new_config(scenario, n_embd: int = 8, n_head: int = 2, n_layer: int = 1,
               seed: int | None = 0, **overrides) -> dict:
    vocab = vocabulary(scenario)
    config = KN.CONFIG_DEFAULTS.copy()
    config.update(
        vocab_size=vocab.size,
        BOS=vocab.bos,
        block_size=vocab.block_size,
        n_embd=n_embd,
        n_head=n_head,
        n_layer=n_layer,
    )
    config.update(overrides)
    KN.init_params(config, seed)
    return config


def fitting_builds(standing: GameState, moves) -> dict[str, int]:
    """Which factories build, once the marches are chosen: MonoForce's judgement.

    A factory builds if the marches need the troop, if the network it would
    join can feed it after the march, or if it is what keeps the factory itself
    from being taken. Building to capacity everywhere, the rule before
    2026-12-26, starved 5-12 troops a game once the model stopped scattering.
    """
    after = standing.clone()
    leaving: dict[str, int] = {}
    for src, dst, n in moves:
        leaving[src] = leaving.get(src, 0) + n
        after.towns[src].troops -= n
        after.towns[dst].troops += n
    sites = production_sites(standing)
    produce: dict[str, int] = {}
    for tid in sites:
        if leaving.get(tid, 0) > standing.towns[tid].troops:      # the new troop marches
            produce[tid] = production_capacity(standing, tid)
            after.towns[tid].troops += produce[tid]

    presence = standing.scenario.unit.presence
    for tid in sites:
        if tid in produce:
            continue
        town = after.towns[tid]
        count, garrison = production_capacity(standing, tid), town.troops
        worst = GlobEmpire.worst_case(after, town)
        if town.resolved and town.winner is Side.EMPIRE:
            worst -= standing.scenario.town_supply[tid]
        if (garrison + count) * presence < worst:
            continue                           # still beaten: a troop for nothing
        town.troops = max(garrison, 1)
        network = component_of(after, tid)
        town.troops = garrison
        if garrison * presence < worst or ceiling(after, network) - troops_in(after, network) >= count:
            produce[tid] = count
            town.troops += count
    return produce


def masked_probs(logits: np.ndarray, legal: list[int]) -> np.ndarray:
    return KN.softmax(logits[legal])


@dataclass
class GptEmpireT3Policy:
    """An Empire bot backed by the GPT, choosing its whole turn."""

    config: dict
    vocab: Vocabulary
    rng: random.Random = field(default_factory=random.Random)
    greedy: bool = False
    record: bool = False
    # How factories build: to capacity everywhere, or `fitting_builds`.
    fit_builds: bool = False
    documents: list = field(default_factory=list)

    @classmethod
    def build(cls, scenario, config=None, rng=None, **kwargs):
        return cls(
            config=config if config is not None else new_config(scenario),
            vocab=vocabulary(scenario),
            rng=rng or random.Random(),
            **kwargs,
        )

    # -- one turn ----------------------------------------------------------

    def choose(self, state: GameState) -> EmpireTurn:
        vocab = self.vocab
        n_layer = self.config['n_layer']
        keys = [[] for _ in range(n_layer)]
        values = [[] for _ in range(n_layer)]

        prompt = vocab.prompt(state)
        logits = None
        for pos, token in enumerate(prompt):
            logits = KN.gpt(self.config, token, pos, keys, values)
        pos = len(prompt)
        steps = []

        def advance(token: int) -> np.ndarray:
            nonlocal pos
            out = KN.gpt(self.config, token, pos, keys, values)
            pos += 1
            return out

        # 1. resolve, or decline to
        legal = vocab.legal_resolutions(state)
        token = self._act(logits, legal)
        steps.append({"legal": legal, "target": token})
        resolve = vocab.town_of_action(token)

        board = state.clone()
        if resolve is not None:
            resolve_town(board, resolve, Side.EMPIRE)

        # 2. build to capacity everywhere legal — not a decision, not a token
        standing = board.clone()
        produce = {tid: production_capacity(board, tid) for tid in production_sites(board)}
        for tid, count in produce.items():
            board.towns[tid].troops += count

        # 3. up to MOVE_SLOTS single-troop marches
        remaining = {tid: board.towns[tid].troops for tid in vocab.town_ids}
        moves: list[tuple[str, str, int]] = []
        for _ in range(MOVE_SLOTS):
            legal = vocab.legal_move_from(remaining)
            logits = advance(token)
            token = self._act(logits, legal)
            steps.append({"legal": legal, "target": token})
            from_town = vocab.town_of_action(token)

            legal = vocab.legal_move_to(board, from_town)
            logits = advance(token)
            token = self._act(logits, legal)
            steps.append({"legal": legal, "target": token})
            to_town = vocab.town_of_action(token)

            if from_town is not None and to_town is not None:
                moves.append((from_town, to_town, 1))
                remaining[from_town] -= 1

        if self.fit_builds:
            produce = fitting_builds(standing, moves)

        if self.record:
            self.documents.append({"prompt": prompt, "steps": steps})
        return EmpireTurn(produce=produce, moves=moves, resolve=resolve)

    def _act(self, logits: np.ndarray, legal: list[int]) -> int:
        probs = masked_probs(logits, legal)
        if self.greedy:
            return legal[int(np.argmax(probs))]
        return legal[self.rng.choices(range(len(legal)), weights=probs.tolist())[0]]

    def reset(self) -> None:
        self.documents = []
