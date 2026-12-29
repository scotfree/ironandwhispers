"""The board as a short sequence of tokens, and the actions as more tokens.

The whole design constraint is context length: every position costs a forward
pass through the model, so the board has to say what it needs to say in about a
dozen tokens. Hence **one token per town carrying both sides at once** — a
binned (card presence, troops) pair — rather than one token each. Two tokens
per town would double the prompt and roughly double the cost of everything.

Binning is deliberately coarse (0, 1, 2, 3+). At baseline a card is worth 0 or
1 and a troop 1, so a town rarely holds more than three of either, and the
difference between four and five of something has never decided a game. The
bins can be widened later; the vocabulary is computed, not hard-coded.

The sequence for one Insurgency turn, at `block_size` 20:

    pos  0      BOS
    pos  1..12  one token per town, in map order
    pos 13..15  the hand, one token per card (PAD if short)
    pos 16      <- the model's resolve choice is read out here
    pos 17..19  <- and its placement for card 0, 1, 2

Positions carry town identity, so the map's geography has to be learned through
the position embedding. That is a real cost of the encoding and the first thing
to revisit if the policy plateaus: `adjacent troop sum` is what MistBot found
decisive, and it is not in this representation at all.

The board tokens are *not* re-encoded after the resolve choice, even though
resolving changes the board. The chosen action is fed back in as the next
token, so the model can see what it did; re-encoding would cost another twelve
forward passes per turn for one town's worth of change.

**Under Counterforce a resolved town is still fought over**, so one token for
"the Empire holds it" is not enough. The town token then packs (holder, card
presence, troops) for every town, and presence gets finer bins, because the
defence bonus moves the numbers that matter up to 4 and 5. Without the rule the
vocabulary is unchanged, so earlier checkpoints still load; a checkpoint from
one ruleset does not fit the other.
"""

from __future__ import annotations

from sim.engine import GameState, Side, legal_resolutions

PRESENCE_BINS = 4   # 0, 1, 2, 3+
TROOP_BINS = 4      # 0, 1, 2, 3+
HAND_BINS = 4       # a card worth 0, 1, 2, 3+
HOLDERS = (None, Side.EMPIRE, Side.INSURGENCY)
COUNTERFORCE_BINS = 6   # presence 0..5+, when resolved towns can be retaken


def _bin(value: int, bins: int) -> int:
    return min(max(value, 0), bins - 1)


def looks_like(town) -> int:
    """How strong a pile looks: what is face up, and 1 for each card face down.

    The most it could hold, with the standard deck. Under the mixed one (game
    option 108) that would be 3 a card, and two hidden cards would read the
    same as ten; one card in sixty is a 3, so what a hidden card is likely to
    be is left for the model to learn.
    """
    return sum(c.presence for c in town.revealed) + len(town.pile)


class Vocabulary:
    """Token ids, derived from the scenario rather than hard-coded.

    Ids are laid out in blocks so that `action_id` and `town_of_action` are
    arithmetic rather than lookups.
    """

    # The strongest card in the hand it has a meaning for: a model playing a deck with
    # stronger cards than it trained on reads them as this (`gpt.parity.shipped_vocabulary`).
    max_card = HAND_BINS - 1

    def __init__(self, town_ids: list[str], counterforce: bool = False):
        self.town_ids = list(town_ids)
        self.counterforce = counterforce
        n = len(self.town_ids)

        self.n_town_states = (len(HOLDERS) * COUNTERFORCE_BINS * TROOP_BINS
                              if counterforce else PRESENCE_BINS * TROOP_BINS)
        self.resolved_empire = self.n_town_states
        self.resolved_rebels = self.n_town_states + 1
        self.hand_base = self.n_town_states + 2
        self.pad = self.hand_base + HAND_BINS
        self.action_base = self.pad + 1          # one action token per town
        self.skip = self.action_base + n
        self.bos = self.skip + 1
        self.size = self.bos + 1

        self.block_size = 1 + n + 3 + 4          # BOS + towns + hand + actions

    # -- board -> tokens ---------------------------------------------------

    def town_token(self, state: GameState, town_id: str) -> int:
        town = state.towns[town_id]
        if self.counterforce:
            presence = _bin(state.card_presence_in(town_id), COUNTERFORCE_BINS)
            troops = _bin(state.troop_presence_in(town_id), TROOP_BINS)
            return ((HOLDERS.index(town.winner) * COUNTERFORCE_BINS + presence)
                    * TROOP_BINS + troops)
        if town.resolved:
            return (self.resolved_empire if town.winner is Side.EMPIRE
                    else self.resolved_rebels)
        presence = _bin(state.card_presence_in(town_id), PRESENCE_BINS)
        troops = _bin(state.troop_presence_in(town_id), TROOP_BINS)
        return presence * TROOP_BINS + troops

    def town_tokens(self, state: GameState, town_id: str) -> list[int]:
        return [self.town_token(state, town_id)]

    def prompt(self, state: GameState, hand_size: int) -> list[int]:
        tokens = [self.bos]
        for town_id in self.town_ids:
            tokens += self.town_tokens(state, town_id)
        for i in range(hand_size):
            card = state.hand[i] if i < len(state.hand) else None
            tokens.append(self.pad if card is None
                          else self.hand_base + min(card.presence, self.max_card))
        return tokens

    # -- actions <-> tokens ------------------------------------------------

    def action_id(self, town_id: str) -> int:
        return self.action_base + self.town_ids.index(town_id)

    def town_of_action(self, token: int) -> str | None:
        """None means 'skip the resolution'."""
        if token == self.skip:
            return None
        return self.town_ids[token - self.action_base]

    # -- what is legal, as token ids ---------------------------------------

    def legal_resolutions(self, state: GameState) -> list[int]:
        """Skip is always legal; the rest is whatever the engine allows (Decision 5,
        and since 2026-12-05 card presence above 0, not just cards). Asking the
        engine rather than restating the rule is what keeps the two from drifting."""
        legal = [self.skip]
        legal += [self.action_id(t) for t in legal_resolutions(state, Side.INSURGENCY)]
        return legal

    def legal_placements(self, state: GameState, resolved_now: str | None) -> list[int]:
        still_open = [t for t in state.unresolved if t.id != resolved_now]
        if still_open and self.counterforce:
            return [self.action_id(tid) for tid in self.town_ids]
        return [self.action_id(t.id) for t in still_open]


class PairVocabulary(Vocabulary):
    """Two tokens per town, for Counterforce: what the rebels know, then what the Empire sees.

    The first is (holder, card presence), the second (troops, how strong the
    pile looks, `looks_like`). Counts are exact to 6, with one bin for 7 and up.
    The packed token stopped at "3 or more" troops, and said nothing of the
    pile's height, so the policy could not know that one more decoy would make
    a garrison look beaten — worth 29 points of win rate to MistForce
    (2026-12-26). Two small tokens rather than one packed one: every
    combination in one token would be 1,536 of them, most never seen.

        pos  0      BOS
        pos  1..24  two tokens per town, in map order
        pos 25..27  the hand
        pos 28..30  the resolution, then the placements of cards 0 and 1, fed back in
    """

    COUNT_BINS = 8      # 0..6, 7+

    def __init__(self, town_ids: list[str]):
        self.town_ids = list(town_ids)
        self.counterforce = True
        n = len(self.town_ids)
        self.seen_base = len(HOLDERS) * self.COUNT_BINS
        self.hand_base = self.seen_base + self.COUNT_BINS ** 2
        self.pad = self.hand_base + HAND_BINS
        self.action_base = self.pad + 1
        self.skip = self.action_base + n
        self.bos = self.skip + 1
        self.size = self.bos + 1
        self.block_size = 1 + 2 * n + 3 + 4

    def town_tokens(self, state: GameState, town_id: str) -> list[int]:
        town, bins = state.towns[town_id], self.COUNT_BINS
        return [
            HOLDERS.index(town.winner) * bins + _bin(state.card_presence_in(town_id), bins),
            self.seen_base + _bin(state.troop_presence_in(town_id), bins) * bins + _bin(looks_like(town), bins),
        ]


def vocabulary(scenario, encoding: str = "town") -> Vocabulary:
    """`encoding` is part of a model's architecture, saved with it: "town" or "pair"."""
    towns = [t.id for t in scenario.map.towns]
    if encoding == "pair":
        if not scenario.counterforce:
            raise ValueError("the pair encoding is for Counterforce")
        return PairVocabulary(towns)
    return Vocabulary(towns, scenario.counterforce)
