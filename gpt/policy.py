"""The GPT as an Insurgency bot, on `karpathy_numpy`.

`GptPolicy.choose(state) -> InsurgencyTurn` is the same interface the hand-
written bots implement, so the policy can be dropped into `play_game` or
`sim.run` and measured against exactly the same opponents by exactly the same
code. Nothing here knows about training.

**Illegal actions are not sampled and not penalised — they are absent.** The
softmax runs over the legal subset only, so the policy is a distribution over
legal moves by construction. The whole hand must be placed every turn
(Decision 6), so a policy that could emit an illegal placement could not produce
a legal turn at all.

**Play builds no graph.** With `record` on, each turn is written down as a
*document* — the prompt, then each decision's legal set and the token chosen —
which is exactly the shape the cloning corpus has. Training recomputes the
log-probabilities from those documents in one batched pass
(`train.document_logp`). The weights do not change during a game, so that is the
same number the policy sampled from; `test_policy.py` checks it.
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from sim.engine import GameState, InsurgencyTurn

from . import karpathy_numpy as KN
from .encoding import Vocabulary, vocabulary

# The architecture the September runs used, so their checkpoints still load.
DEFAULT_MODEL = dict(n_embd=8, n_head=2, n_layer=1, seed=0)


def new_config(scenario, n_embd: int = 8, n_head: int = 2, n_layer: int = 1,
               seed: int | None = 0, encoding: str = "town", **overrides) -> dict:
    """A model sized for the game, with the vocabulary the encoding needs."""
    vocab = vocabulary(scenario, encoding)
    config = KN.CONFIG_DEFAULTS.copy()
    config.update(
        vocab_size=vocab.size,
        BOS=vocab.bos,
        block_size=vocab.block_size,
        n_embd=n_embd,
        n_head=n_head,
        n_layer=n_layer,
        encoding=encoding,
    )
    config.update(overrides)
    KN.init_params(config, seed)
    return config


def load_checkpoint(path) -> dict:
    """A saved run: `model` (the architecture), `weights`, and whatever else was saved."""
    return json.loads(Path(path).read_text())


def masked_probs(logits: np.ndarray, legal: list[int]) -> np.ndarray:
    """Probabilities over the legal tokens only, in `legal`'s order."""
    return KN.softmax(logits[legal])


@dataclass
class GptPolicy:
    """An Insurgency bot backed by the GPT."""

    config: dict
    vocab: Vocabulary
    hand_size: int
    rng: random.Random = field(default_factory=random.Random)
    greedy: bool = False
    record: bool = False
    documents: list = field(default_factory=list)

    @classmethod
    def build(cls, scenario, config=None, rng=None, **kwargs):
        config = config if config is not None else new_config(scenario)
        return cls(
            config=config,
            vocab=vocabulary(scenario, config["encoding"]),
            hand_size=scenario.hand_size,
            rng=rng or random.Random(),
            **kwargs,
        )

    # -- one turn ----------------------------------------------------------

    def choose(self, state: GameState) -> InsurgencyTurn:
        vocab = self.vocab
        n_layer = self.config['n_layer']
        keys = [[] for _ in range(n_layer)]
        values = [[] for _ in range(n_layer)]

        prompt = vocab.prompt(state, self.hand_size)
        logits = None
        for pos, token in enumerate(prompt):
            logits = KN.gpt(self.config, token, pos, keys, values)
        pos = len(prompt)
        steps = []

        # 1. resolve, or decline to
        legal = vocab.legal_resolutions(state)
        token = self._act(logits, legal)
        steps.append({"legal": legal, "target": token})
        resolve = vocab.town_of_action(token)

        # 2. one placement per card in hand, in hand order
        placements: dict[str, list[int]] = {}
        for index in range(len(state.hand)):
            legal = vocab.legal_placements(state, resolve)
            if not legal:
                break  # the resolution closed the last town; nothing may be placed
            logits = KN.gpt(self.config, token, pos, keys, values)
            pos += 1
            token = self._act(logits, legal)
            steps.append({"legal": legal, "target": token})
            placements.setdefault(vocab.town_of_action(token), []).append(index)

        if self.record:
            self.documents.append({"prompt": prompt, "steps": steps})
        return InsurgencyTurn(placements=placements, resolve=resolve)

    def _act(self, logits: np.ndarray, legal: list[int]) -> int:
        probs = masked_probs(logits, legal)
        if self.greedy:
            return legal[int(np.argmax(probs))]
        return legal[self.rng.choices(range(len(legal)), weights=probs.tolist())[0]]

    def reset(self) -> None:
        self.documents = []
