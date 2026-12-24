"""The board and the moves as tokens, for GPT Empire-T3.

A freer Empire than `empire_policy.py`'s MonoLoc-steering: this one chooses its
whole turn — resolve, then up to three single-troop marches — rather than two
abstract choices inside a hand-written bot's skeleton. Mirrors `encoding.py`'s
shape exactly, side-swapped, which is what lets `train.document_logp` and
`train.reinforce_loss` (side-agnostic already) train this policy unchanged.

**Town counts, not presence.** The Empire is never entitled to a rebel pile's
true value — only the public pile height and whatever has been revealed
(`Town.card_count`). Using `card_presence_in` here, the way the rebel's own
encoding does for its own piles, would bake a real information leak into
training. So each town's token packs `(rebel card COUNT, Empire troop COUNT)`,
both plain counts, not presence.

**No build decision.** The Empire always builds to capacity everywhere it
legally can (`sim.engine.production_sites`/`production_capacity`) — a
deterministic step the policy never spends a token on, the same way the rebel
never spends one choosing whether to place a card (Decision 6 makes that
automatic too).

**Each move is one troop, one token-pair.** `(from, to)` are two separate
tokens, not one compound token for the pair: a compound token would need one
id per possible town pair (~130 here) even though the map has ~17 edges, which
would roughly triple the vocabulary for a resource almost none of which is
ever legal. Two tokens reuse the same "name a town" ids the resolve decision
already needs, so there is no second vocabulary block at all. Moving a stack
of three costs all three slots — mirrors how the client now stages a march one
pawn at a time rather than as a stack.

The sequence, at `block_size` 20 (BOS + 12 towns + resolve + 3 slots x 2):

    pos  0       BOS
    pos  1..12   one token per town, in map order
    pos  13      <- the model's resolve choice is read out here
    pos  14,15   <- move slot 0: from, to (NONE/NONE if unused)
    pos  16,17   <- move slot 1
    pos  18,19   <- move slot 2

A slot always emits both tokens, NONE/NONE when it is not used, rather than the
sequence shortening — the same reason a short hand is PAD-filled in the rebel's
encoding: position has to mean the same decision on every turn for the position
embedding to learn anything about it.

**Under Counterforce** the town token packs (holder, what the cards could be
worth at most, troops) for every town, as `encoding.py` does for the rebels. The
middle number is the face-up presence plus the best card for each face-down one,
all of it public, which is what the defence bonus has to be weighed against.
"""

from __future__ import annotations

from sim.engine import GameState, Side, legal_resolutions

COUNT_BINS = 4   # 0, 1, 2, 3+
HOLDERS = (None, Side.EMPIRE, Side.INSURGENCY)
COUNTERFORCE_BINS = 6   # 0..5+, when resolved towns can be retaken
MOVE_SLOTS = 3   # a stack of more than this costs more than one turn to move


def _bin(value: int, bins: int) -> int:
    return min(max(value, 0), bins - 1)


class Vocabulary:
    """Token ids, derived from the scenario. One 'name a town' block, reused
    for the resolve target and for both ends of every move."""

    def __init__(self, town_ids: list[str], counterforce: bool = False):
        self.town_ids = list(town_ids)
        self.counterforce = counterforce
        n = len(self.town_ids)

        self.n_town_states = (len(HOLDERS) * COUNTERFORCE_BINS * COUNT_BINS
                              if counterforce else COUNT_BINS * COUNT_BINS)
        self.resolved_empire = self.n_town_states
        self.resolved_rebels = self.n_town_states + 1
        self.action_base = self.n_town_states + 2     # one id per town
        self.none = self.action_base + n               # decline / unused slot
        self.bos = self.none + 1
        self.size = self.bos + 1

        self.block_size = 1 + n + 1 + MOVE_SLOTS * 2    # BOS + towns + resolve + slots

    # -- board -> tokens ---------------------------------------------------

    def town_token(self, state: GameState, town_id: str) -> int:
        town = state.towns[town_id]
        if self.counterforce:
            most = (sum(c.presence for c in town.revealed)
                    + len(town.pile) * state.scenario.max_card_presence)
            return ((HOLDERS.index(town.winner) * COUNTERFORCE_BINS
                     + _bin(most, COUNTERFORCE_BINS)) * COUNT_BINS
                    + _bin(town.troops, COUNT_BINS))
        if town.resolved:
            return (self.resolved_empire if town.winner is Side.EMPIRE
                    else self.resolved_rebels)
        rebels = _bin(town.card_count, COUNT_BINS)
        empire = _bin(town.troops, COUNT_BINS)
        return rebels * COUNT_BINS + empire

    def prompt(self, state: GameState) -> list[int]:
        return [self.bos] + [self.town_token(state, tid) for tid in self.town_ids]

    # -- actions <-> tokens ------------------------------------------------

    def action_id(self, town_id: str) -> int:
        return self.action_base + self.town_ids.index(town_id)

    def town_of_action(self, token: int) -> str | None:
        """None means 'decline' (resolve) or 'no move here' (a slot)."""
        if token == self.none:
            return None
        return self.town_ids[token - self.action_base]

    # -- what is legal, as token ids ---------------------------------------

    def legal_resolutions(self, state: GameState) -> list[int]:
        """NONE is always legal; the rest is whatever the engine allows
        (Decision 5) — asked of the engine rather than restated, so the two
        cannot drift."""
        legal = [self.none]
        legal += [self.action_id(t) for t in legal_resolutions(state, Side.EMPIRE)]
        return legal

    def legal_move_from(self, remaining: dict[str, int]) -> list[int]:
        """NONE is always legal — a slot may go unused. Otherwise any town
        with a troop still free to march this turn."""
        legal = [self.none]
        legal += [self.action_id(tid) for tid in self.town_ids if remaining.get(tid, 0) > 0]
        return legal

    def legal_move_to(self, state: GameState, from_town: str | None) -> list[int]:
        """NONE's only legal continuation is NONE — a real from-town commits
        to a real destination. Any neighbour is legal: resolved ground is
        ordinary terrain for movement (Decision 4's aftermath)."""
        if from_town is None:
            return [self.none]
        return [self.action_id(n) for n in state.towns[from_town].neighbors]


def vocabulary(scenario) -> Vocabulary:
    return Vocabulary([t.id for t in scenario.map.towns], scenario.counterforce)
