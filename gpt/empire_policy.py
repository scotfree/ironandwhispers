"""The Empire GPT on `karpathy_numpy`: MonoLoc with its two strategic choices steered.

`gpt/empire.py` holds the encoding (`Vocabulary`) and the bot that hands out
the choices (`SteeredMonoLoc`), and still runs on the scalar GPT the notebook
quotes. This is the same chooser on the numpy library, writing each turn down
as a *document* — prompt, then each decision's legal set and the token chosen —
in exactly the shape `GptPolicy` writes for the rebels. That is what lets
`train.document_logp` and `train.reinforce_loss` train either side unchanged:
nothing in them knows which side a document came from.

Two Empires live here. `SteeredMonoLoc` (from `empire.py`) is the first: the
GPT picks the resolution — certain wins only — and where the army goes.
`ClaimingMonoLoc` is the second, and adds two things, because self-play showed
the rebels beating the first by pre-empting MonoLoc's claims (two cards on an
empty location and a one-troop picket can never be sure of it):

1. **The GPT chooses the claims.** MonoLoc's claim step becomes a sequence of
   picks — a location, another, ... STOP, at most `MAX_CLAIMS` — each sending
   one troop from the deepest neighbouring garrison that can spare it without
   shortening supply. Picking a location twice sends two, and two troops
   certainly hold a two-card pile, which MonoLoc never tries. Unlike MonoLoc's
   claims, a location need not be certain: one troop on two cards holds if
   either is a decoy.
2. **Gambles are resolutions too**, or an uncertain claim could never be
   cashed. A gamble is not applied to the planning copy of the board, since
   the bot cannot know how the hidden cards fall: the garrison holds still
   (`_hold`) and nothing is built there — MonoOdds' handling.

MonoLoc's withdrawal stays: it runs after the resolution, so an uncertain
picket is gambled on its next turn or pulled back, never left standing. The
claim choice reuses the resolve's SKIP token as STOP — position tells them
apart — so the vocabulary is unchanged and only the block grows.

One document per Empire turn, always, even a turn with no decisions in it, so
document *i* lines up with the turn's reward *i*. A forced decision (one legal
option) is recorded too, as the rebels' are; its log-probability is 0 whatever
the weights, so it carries no gradient.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

import numpy as np

from sim.bots import MonoLocEmpire, _hold
from sim.engine import EmpireTurn, GameState, Side, resolve_town

from . import karpathy_numpy as KN
from .empire import SteeredMonoLoc, Vocabulary
from .empire import vocabulary as steer_vocabulary

MAX_CLAIMS = 4


class ClaimVocabulary(Vocabulary):
    """The same tokens; a block long enough for the resolve, the claims and the army."""

    def __init__(self, town_ids):
        super().__init__(town_ids)
        # prompt (1 + n) then every decision but the last fed back:
        # resolve, up to MAX_CLAIMS claim decisions, army
        self.block_size = 1 + len(self.town_ids) + 1 + MAX_CLAIMS


def vocabulary(scenario, claims: bool = True) -> Vocabulary:
    if not claims:
        return steer_vocabulary(scenario)
    return ClaimVocabulary([t.id for t in scenario.map.towns])


def new_config(scenario, n_embd: int = 8, n_head: int = 2, n_layer: int = 1,
               seed: int | None = 0, claims: bool = True) -> dict:
    vocab = vocabulary(scenario, claims)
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
    claim = _pick
    army = _pick


class ClaimingMonoLoc(SteeredMonoLoc):
    """MonoLoc with the resolution (gambles included), the claims and the army chosen.

    With a teacher chooser it plays MonoLoc's own choices, capped at
    `MAX_CLAIMS` claims a turn.
    """

    def choose(self, state: GameState) -> EmpireTurn:
        self.chooser.begin(state)
        board = state.clone()

        resolve = self._resolution(board)
        self.gamble = resolve if (resolve is not None
                                  and not self._certain(board, board.towns[resolve])) else None
        if resolve is not None and self.gamble is None:
            resolve_town(board, resolve, Side.EMPIRE)

        standing = board.clone()
        moves = self._moves(board)
        produce = self._production(standing, board)
        if self.gamble is not None:
            moves = _hold(moves, self.gamble)
            produce.pop(self.gamble, None)
        for town_id, count in produce.items():
            board.towns[town_id].troops += count
        return EmpireTurn(produce=produce, moves=moves, resolve=resolve,
                          disband=self._disband(board))

    @staticmethod
    def _certain(board: GameState, town) -> bool:
        return town.troops * board.scenario.unit.presence >= MonoLocEmpire.worst_case(board, town)

    def _resolution(self, board: GameState) -> str | None:
        default = MonoLocEmpire._resolution(self, board)       # certain wins only
        options = [None] + sorted(t.id for t in board.unresolved if t.troops > 0)
        return self.chooser.resolve(options, default)

    def legal_claims(self, board: GameState, available) -> dict[str, str]:
        """target -> the source its troop would come from.

        MonoLoc's conditions on the source — a troop to spare, not exposed by
        sending it, no network left shorter of supply — and none on the target
        beyond being open and not the army's own town.
        """
        army = self._army_town(board)
        out: dict[str, str] = {}
        for target in board.unresolved:
            if target.id == army:
                continue
            best, best_key = None, None
            for src in target.neighbors:
                if src == self.gamble:
                    continue                      # holds still; see `_hold`
                source = board.towns[src]
                keep = 0 if source.resolved else 1
                if available(src) - keep < 1:
                    continue
                if not self._safe_with(board, src, source.troops - 1):
                    continue
                if self._starves(board, src, target.id):
                    continue
                key = (available(src), src)       # the deepest source, as MonoLoc
                if best_key is None or key > best_key:
                    best, best_key = src, key
            if best is not None:
                out[target.id] = best
        return out

    def _claim(self, board, available, commit) -> None:
        for _ in range(MAX_CLAIMS):
            legal = self.legal_claims(board, available)
            if not legal:
                return
            teacher = self._next_claim(board, available)
            default = teacher[1] if teacher is not None and teacher[1] in legal else None
            target = self.chooser.claim([None] + sorted(legal), default)
            if target is None or not commit(legal[target], target, 1):
                return


def empire_bot(config, vocab, rng, greedy=False, record=False):
    """A playable Empire and the chooser inside it (whose `documents` fill as it plays)."""
    chooser = EmpireChooser(config, vocab, rng=rng, greedy=greedy, record=record)
    if isinstance(vocab, ClaimVocabulary):
        return ClaimingMonoLoc(chooser, rng), chooser
    return SteeredMonoLoc(chooser, rng), chooser
