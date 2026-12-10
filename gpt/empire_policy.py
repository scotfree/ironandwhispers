"""The Empire GPT on `karpathy_numpy`: MonoLoc with its two strategic choices steered.

`gpt/empire.py` holds the encoding (`Vocabulary`) and the bot that hands out
the choices (`SteeredMonoLoc`), and still runs on the scalar GPT the notebook
quotes. This is the same chooser on the numpy library, writing each turn down
as a *document* — prompt, then each decision's legal set and the token chosen —
in exactly the shape `GptPolicy` writes for the rebels. That is what lets
`train.document_logp` and `train.reinforce_loss` train either side unchanged:
nothing in them knows which side a document came from.

One document per Empire turn, always, even a turn with no decisions in it, so
document *i* lines up with the turn's reward *i*. A forced decision (one legal
option) is recorded too, as the rebels' are; its log-probability is 0 whatever
the weights, so it carries no gradient.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

import numpy as np

from sim.engine import GameState

from . import karpathy_numpy as KN
from .empire import SteeredMonoLoc, Vocabulary, vocabulary


def new_config(scenario, n_embd: int = 8, n_head: int = 2, n_layer: int = 1,
               seed: int | None = 0) -> dict:
    vocab = vocabulary(scenario)
    config = KN.CONFIG_DEFAULTS.copy()
    config.update(vocab_size=vocab.size, BOS=vocab.bos, block_size=vocab.block_size,
                  n_embd=n_embd, n_head=n_head, n_layer=n_layer)
    KN.init_params(config, seed)
    return config


@dataclass
class EmpireChooser:
    """The GPT's resolve and army choices, for `SteeredMonoLoc`.

    With `teacher` set it plays MonoLoc's own choice instead of the GPT's and
    still writes the turn down: that is the cloning corpus.
    """

    config: dict | None
    vocab: Vocabulary
    rng: random.Random = field(default_factory=random.Random)
    greedy: bool = False
    record: bool = False
    teacher: bool = False
    documents: list = field(default_factory=list)

    def begin(self, state: GameState) -> None:
        self.prompt = self.vocab.prompt(state)
        self.steps: list[dict] = []
        if self.record:
            self.documents.append({"prompt": self.prompt, "steps": self.steps})
        if self.teacher:
            return
        n_layer = self.config['n_layer']
        self.keys = [[] for _ in range(n_layer)]
        self.values = [[] for _ in range(n_layer)]
        for pos, token in enumerate(self.prompt):
            self.logits = KN.gpt(self.config, token, pos, self.keys, self.values)
        self.pos = len(self.prompt)

    def _pick(self, options, default):
        legal = [self.vocab.action(o) for o in options]
        if self.teacher:
            token = self.vocab.action(default)
        else:
            if self.steps:
                # feed the previous choice in, so this decision can see it
                self.logits = KN.gpt(self.config, self.steps[-1]['target'], self.pos,
                                     self.keys, self.values)
                self.pos += 1
            probs = KN.softmax(self.logits[legal])
            if self.greedy:
                token = legal[int(np.argmax(probs))]
            else:
                token = legal[self.rng.choices(range(len(legal)), weights=probs.tolist())[0]]
        self.steps.append({"legal": legal, "target": token})
        return options[legal.index(token)]

    resolve = _pick
    army = _pick


def empire_bot(config, vocab, rng, greedy=False, record=False) -> tuple[SteeredMonoLoc, EmpireChooser]:
    """A playable Empire and the chooser inside it (whose `documents` fill as it plays)."""
    chooser = EmpireChooser(config, vocab, rng=rng, greedy=greedy, record=record)
    return SteeredMonoLoc(chooser, rng), chooser
