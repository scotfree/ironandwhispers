"""Bot policies for both sides.

A bot is anything with `choose(state) -> InsurgencyTurn | EmpireTurn`.

Important: the Empire bots must only use information the Empire is actually
entitled to. `EmpireBelief` below is the single place that reads hidden state,
and it deliberately reads only what a real Empire player can see — pile
heights, face-up resolved piles, cards it has peeked at, and the publicly
known deck composition.
"""

from __future__ import annotations

import random
from functools import lru_cache
from math import comb

from .engine import (
    EmpireTurn,
    GameState,
    InsurgencyTurn,
    Side,
    ceiling,
    component_of,
    empire_components,
    empire_holds,
    headroom,
    legal_resolutions,
    production_capacity,
    production_sites,
    resolve_town,
    town_is_challenged,
    town_production,
    town_supply,
    troops_in,
    winner,
)


# ---------------------------------------------------------------------------
# What the Empire is allowed to know
# ---------------------------------------------------------------------------

def _hold(moves: list[tuple[str, str, int]],
          resolve: str | None) -> list[tuple[str, str, int]]:
    """Drop any march out of the town being resolved.

    A person resolves in a phase of its own and sees the result before deciding
    anything else, so they may march a garrison out of a town they just won. A
    bot submits its whole turn in one call and cannot know how the fight went —
    and if it loses, those troops are gone before the march, which makes the
    turn illegal. So a bot holds still where it is fighting.
    """
    if resolve is None:
        return moves
    return [move for move in moves if move[0] != resolve]


class EmpireBelief:
    """Estimates hidden presence from Empire-legal information only.

    Every card is either face up beside its town or face down in its pile.
    Total deck composition is public, so the expected presence of any card
    still face down is the ratio across everything unaccounted for.
    """

    def __init__(self, state: GameState):
        self.state = state
        scenario = state.scenario

        known_presence = 0
        known_count = 0
        for town in state.towns.values():
            for card in town.revealed:
                known_presence += card.presence
                known_count += 1

        total_cards = scenario.deck_size
        total_card_presence = scenario.total_card_presence

        unknown_count = total_cards - known_count
        unknown_presence = total_card_presence - known_presence
        self.unknown_rate = (
            unknown_presence / unknown_count if unknown_count > 0 else 0.0
        )

    def estimated_presence(self, town_id: str) -> float:
        """Best guess at the real presence sitting in an unresolved pile."""
        town = self.state.towns[town_id]
        known = sum(c.presence for c in town.revealed)
        return known + len(town.pile) * self.unknown_rate


def _defense_bonus(state: GameState, town) -> int:
    """Counterforce only: how much a resolved town reinforces its holder (see
    `resolve_town`). Always add it to the holder's side of a comparison."""
    if not state.scenario.counterforce or not town.resolved:
        return 0
    return state.scenario.town_supply[town.id]


# ---------------------------------------------------------------------------
# Random play — a baseline, and a check that the rules never deadlock
# ---------------------------------------------------------------------------

class RandomInsurgency:
    def __init__(self, rng: random.Random | None = None, resolve_chance: float = 0.15):
        self.rng = rng or random.Random()
        self.resolve_chance = resolve_chance

    def choose(self, state: GameState) -> InsurgencyTurn:
        # Resolution comes first in the turn, so it is judged on the board as
        # the Empire left it, and a town resolved now cannot then be placed in.
        resolve = None
        options = legal_resolutions(state, Side.INSURGENCY)
        if options and self.rng.random() < self.resolve_chance:
            resolve = self.rng.choice(options)

        open_towns = [t.id for t in state.unresolved if t.id != resolve]
        placements: dict[str, list[int]] = {}
        if open_towns:
            for index in range(len(state.hand)):
                town_id = self.rng.choice(open_towns)
                placements.setdefault(town_id, []).append(index)

        return InsurgencyTurn(placements=placements, resolve=resolve)


class RandomEmpire:
    def __init__(self, rng: random.Random | None = None,
                 move_chance: float = 0.5, resolve_chance: float = 0.15):
        self.rng = rng or random.Random()
        self.move_chance = move_chance
        self.resolve_chance = resolve_chance

    def choose(self, state: GameState) -> EmpireTurn:
        # Building past the ceiling is legal; these bots decline to, because
        # nothing in them plans a march out to the supply that would feed the
        # overshoot. That is a policy, not a rule.
        produce: dict[str, int] = {}
        spare: dict[frozenset[str], int] = {}
        for site in production_sites(state):
            component = component_of(state, site)
            if not component:
                # Nobody is standing here, so there is no network to overload —
                # and building is the only way back onto the board at all. The
                # troop brings the town's own supply with it.
                produce[site] = production_capacity(state, site)
                continue
            network = frozenset(component)
            if network not in spare:
                spare[network] = headroom(state, site)
            want = min(production_capacity(state, site), spare[network])
            if want > 0:
                produce[site] = want
                spare[network] -= want

        moves = []
        for town in state.towns.values():
            # Resolved towns are included: troops raised there after the fact
            # are free to march out, and stranding them is a bot bug, not a rule.
            if town.troops == 0:
                continue
            open_neighbors = list(town.neighbors)
            if open_neighbors and self.rng.random() < self.move_chance:
                quantity = self.rng.randint(1, town.troops)
                moves.append((town.id, self.rng.choice(open_neighbors), quantity))

        # Judged on the board as it stands, not on what this turn is about to
        # do: resolution happens first (Decision 4), so troops built or marched
        # in this turn are not there yet.
        options = legal_resolutions(state, Side.EMPIRE)
        resolve = None
        if options and self.rng.random() < self.resolve_chance:
            resolve = self.rng.choice(options)

        return EmpireTurn(produce=produce, moves=_hold(moves, resolve), resolve=resolve)


# ---------------------------------------------------------------------------
# Heuristic play
# ---------------------------------------------------------------------------

class HeuristicInsurgency:
    """Concentrates presence where the Empire has committed, dumps dummies as noise.

    Parameters exist so the notebook can ask whether concentrating beats
    spreading, rather than assuming an answer.

    min_score   don't bother resolving for fewer points than this
    margin      how much to overshoot the Empire's presence by when committing
    spread      how many towns to divide presence across each turn
    bait        place dummies next to Empire troops to invite over-commitment
    """

    def __init__(self, rng: random.Random | None = None, min_score: int = 3,
                 margin: int = 1, spread: int = 1, bait: bool = True):
        self.rng = rng or random.Random()
        self.min_score = min_score
        self.margin = margin
        self.spread = spread
        self.bait = bait

    def choose(self, state: GameState) -> InsurgencyTurn:
        troop_presence_of = state.troop_presence_in
        # Counterforce: a resolved town is still a legal target, so it is a
        # candidate too, not just the unresolved ones.
        open_towns = (
            list(state.towns.values()) if state.scenario.counterforce
            else list(state.unresolved)
        )

        # Resolution happens first in the turn (Decision 4), so it is decided
        # against the board as it stands, not against what we are about to do.
        resolve = self._resolution(state, open_towns, troop_presence_of)
        if resolve is not None:
            open_towns = [t for t in open_towns if t.id != resolve]
        # Closing the last unresolved town ends the game, even when resolved
        # towns could still be placed in.
        if all(t.id == resolve for t in state.unresolved):
            return InsurgencyTurn(placements={}, resolve=resolve)

        # Cards are graded, so commit by value rather than by count: spending
        # three ones where a three would do wastes two cards. Biggest first
        # reaches a threshold with the fewest cards, leaving more for elsewhere.
        presence_idx = sorted(
            (i for i, c in enumerate(state.hand) if c.presence > 0),
            key=lambda i: state.hand[i].presence,
            reverse=True,
        )
        worthless_idx = [i for i, c in enumerate(state.hand) if c.presence == 0]

        placements: dict[str, list[int]] = {}

        # Targets: garrisoned towns we could plausibly flip, richest first.
        targets = sorted(
            (t for t in open_towns if t.troops > 0),
            key=lambda t: troop_presence_of(t.id),
            reverse=True,
        )[: max(1, self.spread)]

        for town in targets:
            if not presence_idx:
                break
            bonus = _defense_bonus(state, town)
            if town.winner is Side.INSURGENCY:
                bonus = -bonus
            needed = (
                troop_presence_of(town.id) + bonus
                - state.card_presence_in(town.id) + self.margin
            )
            chosen: list[int] = []
            committed = 0
            while presence_idx and committed < needed:
                index = presence_idx.pop(0)
                chosen.append(index)
                committed += state.hand[index].presence
            if chosen:
                placements.setdefault(town.id, []).extend(chosen)

        # Leftover presence goes wherever the Empire is likely to arrive.
        if presence_idx:
            fallback = targets[0] if targets else self.rng.choice(open_towns)
            placements.setdefault(fallback.id, []).extend(presence_idx)

        # Worthless cards: next to Empire troops if baiting, otherwise scattered.
        if self.bait:
            bait_towns = [
                t for t in open_towns
                if t.troops > 0 or any(
                    state.towns[n].troops > 0 for n in t.neighbors
                    if not state.towns[n].resolved
                )
            ] or open_towns
        else:
            bait_towns = open_towns

        for index in worthless_idx:
            town = self.rng.choice(bait_towns)
            placements.setdefault(town.id, []).append(index)

        return InsurgencyTurn(placements=placements, resolve=resolve)

    def _resolution(self, state, open_towns, troop_presence_of) -> str | None:
        """Cash a town we have already beaten, if the garrison is worth taking."""
        resolve = None
        best_value = self.min_score - 1
        for town in open_towns:
            if town.card_count == 0:
                continue
            card_presence = state.card_presence_in(town.id)
            troop_presence = troop_presence_of(town.id)
            if town.winner is Side.INSURGENCY:
                continue  # already ours, and this bot only looks for ground to take
            needed = troop_presence + _defense_bonus(state, town)
            if card_presence > needed and troop_presence > best_value:
                best_value, resolve = troop_presence, town.id
        return resolve


class HeuristicEmpire:
    """Marches toward tall piles and resolves when it believes it wins.

    min_score      don't resolve for fewer points than this, unless shrinking
    confidence     required ratio of troop presence to estimated card presence
    shrink         resolve any town we can win, even for zero points, to freeze
                   the board and gain a permanent generation anchor
    """

    def __init__(self, rng: random.Random | None = None, min_score: float = 2.0,
                 confidence: float = 1.15, shrink: bool = False):
        self.rng = rng or random.Random()
        self.min_score = min_score
        self.confidence = confidence
        self.shrink = shrink

    def choose(self, state: GameState) -> EmpireTurn:
        belief = EmpireBelief(state)
        # Counterforce: a resolved town is still a legal target, so it is a
        # candidate too, not just the unresolved ones.
        open_towns = (
            list(state.towns.values()) if state.scenario.counterforce
            else list(state.unresolved)
        )

        # Resolution happens first in the turn (Decision 4), so it is judged on
        # the troops standing now — there is no marching in and cashing out.
        resolve = None
        best_value = -1.0
        for town in open_towns:
            if town.troops <= 0:
                continue
            if town.winner is Side.EMPIRE:
                continue  # already ours, and this bot only looks for ground to take
            estimate = belief.estimated_presence(town.id)
            troop_presence = town.troops * state.scenario.unit.presence
            needed = estimate * self.confidence + _defense_bonus(state, town)
            if troop_presence < needed:
                continue
            if not self.shrink and estimate < self.min_score:
                continue
            value = estimate if not self.shrink else estimate + 1.0
            if value > best_value:
                best_value, resolve = value, town.id

        def attractiveness(town) -> float:
            return belief.estimated_presence(town.id)

        # Build wherever we can afford to. Production is per town and the
        # ceiling is per network, so this takes what each site offers until the
        # supply runs out — there is rarely a reason to leave capacity idle.
        produce: dict[str, int] = {}
        spare: dict[frozenset[str], int] = {}
        for site in production_sites(state):
            component = component_of(state, site)
            if not component:
                # Nobody is standing here, so there is no network to overload —
                # and building is the only way back onto the board at all. The
                # troop brings the town's own supply with it.
                produce[site] = production_capacity(state, site)
                continue
            network = frozenset(component)
            if network not in spare:
                spare[network] = headroom(state, site)
            want = min(production_capacity(state, site), spare[network])
            if want > 0:
                produce[site] = want
                spare[network] -= want

        # March toward the most attractive reachable unresolved town, but leave
        # a garrison anywhere we already look like we are winning.
        moves = []
        for town in state.towns.values():
            if town.troops == 0:
                continue
            neighbors = list(town.neighbors)
            if not neighbors:
                continue
            best = max(neighbors, key=lambda n: belief.estimated_presence(n))

            if town.resolved and not state.scenario.counterforce:
                # Nothing left to win here. March toward whatever is still live.
                moves.append((town.id, best, town.troops))
                continue

            estimate = belief.estimated_presence(town.id)
            troop_presence = town.troops * state.scenario.unit.presence
            bonus = _defense_bonus(state, town)
            if town.winner is Side.EMPIRE:
                troop_presence += bonus
            else:
                troop_presence -= bonus
            if estimate > 0 and troop_presence >= estimate * self.confidence:
                continue  # hold: we think we win here already
            if belief.estimated_presence(best) > estimate:
                moves.append((town.id, best, town.troops))

        return EmpireTurn(produce=produce, moves=_hold(moves, resolve), resolve=resolve)


class GlobEmpire:
    """Plays for the supply network, and only fights battles it has already won.

    The heuristic Empire above marches at the tallest pile it can find and
    resolves on a ratio it believes in. This one does neither. It plays the way
    the game has actually been played well at a table:

    * resolve only a *certain* win, judged against the worst the face-down
      cards could possibly be;
    * then spread outward in a wave, because the ceiling is what keeps an army
      alive and a three-card hand cannot contest three new towns at once;
    * and withdraw a garrison that has fallen behind rather than feed it in.

    The objective is *ceiling*, not points. Points arrive as a by-product of
    resolving towns it was already safe in — which is why an expansion prefers
    a seeded town it can beat over an empty one: the supply is the same and the
    presence is free.

    retreat_margin  how far behind a garrison may fall before it withdraws

    The margin is large on purpose. `worst_case` assumes every face-down card
    is the best in the deck, and at baseline the deck is 40% bluffs, so a pile
    that *could* beat a garrison by two usually does not. A sweep over 500 games
    per setting puts the Empire at 44% at a margin of 3, 64% at 5, 66% at 6 and
    back to 46% at 14 — a broad plateau rather than the cliffs the parameter
    sweeps usually find. Retreating too eagerly hands towns to bluffs; never
    retreating feeds garrisons into piles that really were tall.
    """

    def __init__(self, rng: random.Random | None = None, retreat_margin: int = 5):
        self.rng = rng or random.Random()
        self.retreat_margin = retreat_margin

    # -- what the Empire is entitled to know --------------------------------

    @staticmethod
    def worst_case(state: GameState, town) -> int:
        """The most presence this pile could possibly be hiding.

        Face-up cards count exactly. A look moves a card out of the pile and on
        to the table, so everything this bot has peeked at is already in
        `revealed` and is used here without any extra bookkeeping. Whatever is
        still face down is assumed to be the best card in the deck.

        This is an upper bound on real presence, which is what makes a
        resolution against it *certain* rather than merely likely.
        """
        cap = state.scenario.max_card_presence
        return sum(c.presence for c in town.revealed) + len(town.pile) * cap

    def _garrison_needed(self, state: GameState, town) -> int:
        """Troops required to hold this town against anything it could hide."""
        if town.resolved:
            return 0
        troop_presence = state.scenario.unit.presence
        return -(-self.worst_case(state, town) // troop_presence)  # ceiling division

    # -- the turn ------------------------------------------------------------

    def choose(self, state: GameState) -> EmpireTurn:
        # Everything is planned against a copy of the board with the resolution
        # already applied, in the engine's own order: resolve, build, march.
        # Planning the march *before* the build is what implements "overbuild is
        # fine if this turn's moves cover it" — by the time production is chosen
        # the new ceiling is a fact rather than a promise.
        board = state.clone()

        resolve = self._resolution(board)
        if resolve is not None:
            resolve_town(board, resolve, Side.EMPIRE)

        # Production is legal against the board as it stands when the troops are
        # built — before the march — but it is *paid for* by the network the
        # march leaves behind. So the sites come from `standing` and the ceiling
        # from `board`, which is the same clone once the moves are applied.
        standing = board.clone()
        moves = self._moves(board)
        produce = self._production(standing, board)
        for town_id, count in produce.items():
            board.towns[town_id].troops += count

        return EmpireTurn(
            produce=produce,
            moves=moves,
            resolve=resolve,
            disband=self._disband(board),
        )

    # -- phase 1: resolve ----------------------------------------------------

    def _resolution(self, board: GameState) -> str | None:
        """Take a certain win, richest first; never a gamble.

        An empty town is a certain win worth nothing, and worth taking anyway
        when there is nothing better: it locks the town's supply and production
        to the Empire for the rest of the game.

        A win here is certain, so the garrison is *not* spent (Decision 3) and
        may march out in the same turn. That is why this bot does not use the
        `_hold` guard the others do — the guard exists for a bot that cannot
        know how its fight went, and this one has already checked.
        """
        best, best_key = None, None
        for town in board.unresolved:
            if town.troops <= 0:
                continue
            if town.troops * board.scenario.unit.presence < self.worst_case(board, town):
                continue
            # Richest first for the points; then a production town, whose
            # ownership survives the garrison marching away; then stable.
            key = (self.worst_case(board, town), town_production(board, town.id), town.id)
            if best_key is None or key > best_key:
                best, best_key = town.id, key
        return best

    # -- phase 2: march ------------------------------------------------------

    def _moves(self, board: GameState) -> list[tuple[str, str, int]]:
        """Reinforce or withdraw what is losing, then spread into what is free.

        The board is mutated as moves are committed, so each decision sees the
        consequences of the last one. `origin` and `departed` track what may
        still legally leave a town: the engine checks departures against the
        garrison as it stood at the start of the turn, before any arrivals.
        """
        origin = {tid: t.troops for tid, t in board.towns.items()}
        departed: dict[str, int] = {}
        moves: list[tuple[str, str, int]] = []
        tolerated = _overage(board)

        def available(town_id: str) -> int:
            """Troops in this town that have not already been ordered out."""
            return origin[town_id] - departed.get(town_id, 0)

        def spare(town_id: str) -> int:
            """What can leave without abandoning a town we are winning."""
            town = board.towns[town_id]
            keep = self._garrison_needed(board, town)
            return max(0, min(available(town_id), town.troops - keep))

        def commit(src: str, dst: str, quantity: int) -> bool:
            """Apply a move if the networks it leaves behind can still eat."""
            board.towns[src].troops -= quantity
            board.towns[dst].troops += quantity
            if _overage(board) > tolerated:
                board.towns[src].troops += quantity
                board.towns[dst].troops -= quantity
                return False
            departed[src] = departed.get(src, 0) + quantity
            moves.append((src, dst, quantity))
            return True

        self._rescue(board, available, spare, commit)
        self._expand(board, commit, spare)
        return moves

    def _rescue(self, board, available, spare, commit) -> None:
        """Reinforce a garrison that can be saved; withdraw one that cannot.

        A town is in trouble when the worst its pile could be beats the troops
        standing in it by `retreat_margin` or more. Being behind by one is left
        alone: the pile is an upper bound, not a reading, and a single card is
        as likely to be a bluff as a threat.

        Reinforcement is all-or-nothing. Sending two troops into a town that
        needs three loses three troops instead of one, which is the mistake the
        margin exists to stop.
        """
        troop_presence = board.scenario.unit.presence

        def deficit(town) -> int:
            return self.worst_case(board, town) - town.troops * troop_presence

        troubled = sorted(
            (t for t in board.unresolved if t.troops > 0 and deficit(t) >= self.retreat_margin),
            key=deficit,
            reverse=True,
        )

        for town in troubled:
            wanted = self._garrison_needed(board, town) - town.troops
            helpers = sorted(
                (n for n in town.neighbors if spare(n) > 0),
                key=spare,
                reverse=True,
            )
            if sum(spare(n) for n in helpers) >= wanted:
                for helper in helpers:
                    if wanted <= 0:
                        break
                    sending = min(spare(helper), wanted)
                    if commit(helper, town.id, sending):
                        wanted -= sending
                if wanted <= 0:
                    continue
                # The supply check refused part of the relief; fall through and
                # treat the town as unsavable rather than leave it half-fed.

            retreat = self._retreat_to(board, town)
            if retreat is not None:
                commit(town.id, retreat, available(town.id))
            else:
                # Nowhere safe to go: mass here instead and come back at it
                # later as one stack rather than a trickle.
                for helper in helpers:
                    commit(helper, town.id, spare(helper))

    def _retreat_to(self, board: GameState, town) -> str | None:
        """The best neighbouring town to fall back into, or None to stand fast.

        Falling back is only worth it if the destination is somewhere the
        garrison is safe and still fed: a town the rebels have already won
        supplies nothing, and a town with a taller pile than this one is the
        same mistake one step sideways.
        """
        troop_presence = board.scenario.unit.presence
        arriving = town.troops
        best, best_key = None, None
        for neighbor_id in town.neighbors:
            neighbor = board.towns[neighbor_id]
            if neighbor.resolved and neighbor.winner is Side.INSURGENCY:
                continue  # permanently barren ground
            garrison = (neighbor.troops + arriving) * troop_presence
            if garrison < self.worst_case(board, neighbor):
                continue  # losing there too
            key = (
                neighbor.resolved,                      # settled ground first
                neighbor.troops > 0,                    # then somewhere we stand
                town_supply(board, neighbor_id),
                neighbor_id,
            )
            if best_key is None or key > best_key:
                best, best_key = neighbor_id, key
        return best

    def _expand(self, board: GameState, commit, spare) -> None:
        """Spread into every free town this turn's troops can certainly hold.

        Taken one at a time, re-deriving the options after each, because every
        move changes the network and therefore what the next one can afford.
        The preference is for a *seeded* town over an empty one: the supply is
        identical and the presence is points the Empire will collect when it
        resolves the town next turn.
        """
        toward = _production_distance(board)
        troop_presence = board.scenario.unit.presence

        while True:
            candidates = []
            for source in board.towns.values():
                if spare(source.id) <= 0:
                    continue
                for target_id in source.neighbors:
                    target = board.towns[target_id]
                    if target.resolved or target.troops > 0:
                        continue
                    needed = max(1, -(-self.worst_case(board, target) // troop_presence))
                    if needed > spare(source.id):
                        continue  # cannot be sure of it, so not worth the troops
                    key = (
                        self.worst_case(board, target),      # points, if any
                        town_supply(board, target_id),       # ceiling
                        town_production(board, target_id),
                        -toward.get(target_id, 99),          # toward a factory
                        target_id,
                    )
                    candidates.append((key, (source.id, target_id, needed)))

            candidates.sort(key=lambda pair: pair[0], reverse=True)
            # The first move the supply check will accept. A refusal is not the
            # end of expansion: a cheaper town somewhere else may still fit.
            if not any(commit(*move) for _, move in candidates):
                return

    # -- phase 3: build ------------------------------------------------------

    def _production(self, standing: GameState, board: GameState) -> dict[str, int]:
        """Build up to the ceiling the board will have once the marching is done.

        `standing` is the board at the moment the troops are raised, which is
        what decides where building is legal at all; `board` is the board the
        march leaves behind, which is what has to feed them. Because the march
        is already planned, an overbuild the network is about to grow into is
        simply a build that fits — which is the whole of "you may build past the
        ceiling if you are sure you will reach the supply this turn".
        """
        produce: dict[str, int] = {}
        after = board.clone()
        for site in production_sites(standing):
            # Where the garrison has marched out, the new troop joins whatever
            # network stands next door, so it is that network's room that
            # counts. Taking the site as a network of its own had the bots
            # raise a troop a turn beside a starving army (2026-12-25).
            town = after.towns[site]
            garrison = town.troops
            town.troops = max(garrison, 1)
            component = component_of(after, site)
            town.troops = garrison
            room = max(0, ceiling(after, component) - troops_in(after, component))
            want = min(production_capacity(standing, site), room)
            if want > 0:
                produce[site] = want
                town.troops += want
        return produce

    # -- phase 4: attrition --------------------------------------------------

    def _disband(self, board: GameState) -> dict[str, int]:
        """Name where losses should fall so they do not cut the line.

        Left alone, attrition takes from the largest garrison, which is often a
        junction. A town with more troops than the network is over can give some
        up without emptying, and an emptied town that nothing else routes
        through costs only its own supply. Anything not named here is still
        available to the engine, so this is a preference, not a constraint.
        """
        disband: dict[str, int] = {}
        for component in empire_components(board):
            over = troops_in(board, component) - ceiling(board, component)
            if over <= 0:
                continue
            for town_id in sorted(component, key=lambda t: -board.towns[t].troops):
                troops = board.towns[town_id].troops
                if troops > over or not _is_junction(board, component, town_id):
                    disband[town_id] = troops
        return disband


class Glob2Empire(GlobEmpire):
    """GlobEmpire, tightened by three games of real play against MistBot.

    GlobEmpire's retreat margin is tuned not to flinch at a bluff — right for
    a garrison the main army can reach and reinforce in one motion, wrong for
    a garrison standing alone with nobody next door to send. MistBot's
    cheapest attack is "clear the garrison by exactly one", and a margin of 5
    will not react to that until the town is already lost — worse, a lone
    garrison usually *cannot* be rescued at all, since rescue needs a
    neighbour with spare troops and an outpost by definition has none. Two
    human games where the Empire held everything in one blob scored 5-0 and
    6-0 against MistBot; the one where it scattered into five separate
    garrisons lost 7-2, one captured garrison at a time (issue #18).

    The fix is not a lower margin everywhere — GlobEmpire's own sweep found a
    broad plateau there, and reacting to every bluff against the main army
    would hand it towns for nothing. It is a *second*, much tighter margin
    for troops that are not part of the main army, on the same logic as the
    human game's "march everyone out of Belmar while it was still just
    accumulating": leaving an exposed outpost early is cheap, and one left
    standing is an offer MistBot's own re-bidding will eventually take.

    isolated_margin  deficit that triggers rescue-or-withdraw for a garrison
                      outside the main component. Default 1: react to any
                      real threat at all, since there is no safety in numbers
                      to wait for out there.
    """

    def __init__(self, rng: random.Random | None = None, retreat_margin: int = 5,
                 isolated_margin: int = 1):
        super().__init__(rng, retreat_margin=retreat_margin)
        self.isolated_margin = isolated_margin

    @staticmethod
    def _home_component(board: GameState) -> frozenset[str]:
        """The Empire's main body: the network holding the most troops.

        Ties broken by town count and then by which set of ids sorts lowest,
        purely so the choice is deterministic — neither tie-break means
        anything on its own, and real ties are rare enough not to matter.
        """
        components = empire_components(board)
        if not components:
            return frozenset()
        best = max(
            components,
            key=lambda c: (troops_in(board, c), len(c), tuple(sorted(c, reverse=True))),
        )
        return frozenset(best)

    def _moves(self, board: GameState) -> list[tuple[str, str, int]]:
        # Identical to GlobEmpire._moves except it derives `home` once, up
        # front, and hands it to `_rescue` so trouble can be judged by a
        # different standard depending on whether help is reachable.
        origin = {tid: t.troops for tid, t in board.towns.items()}
        departed: dict[str, int] = {}
        moves: list[tuple[str, str, int]] = []
        tolerated = _overage(board)
        home = self._home_component(board)

        def available(town_id: str) -> int:
            return origin[town_id] - departed.get(town_id, 0)

        def spare(town_id: str) -> int:
            town = board.towns[town_id]
            keep = self._garrison_needed(board, town)
            return max(0, min(available(town_id), town.troops - keep))

        def commit(src: str, dst: str, quantity: int) -> bool:
            board.towns[src].troops -= quantity
            board.towns[dst].troops += quantity
            if _overage(board) > tolerated:
                board.towns[src].troops += quantity
                board.towns[dst].troops -= quantity
                return False
            departed[src] = departed.get(src, 0) + quantity
            moves.append((src, dst, quantity))
            return True

        self._rescue(board, available, spare, commit, home)
        self._expand(board, commit, spare)
        return moves

    def _rescue(self, board, available, spare, commit, home=frozenset()) -> None:
        """As GlobEmpire, but a garrison outside `home` uses `isolated_margin`.

        Everything past the threshold — all-or-nothing reinforcement,
        withdrawing rather than standing half-fed — is unchanged; only the
        deficit that counts as "trouble" differs by whether the rest of the
        army is in reach.
        """
        troop_presence = board.scenario.unit.presence

        def deficit(town) -> int:
            return self.worst_case(board, town) - town.troops * troop_presence

        def margin_for(town_id: str) -> int:
            return (self.retreat_margin if component_of(board, town_id) == home
                    else self.isolated_margin)

        troubled = sorted(
            (t for t in board.unresolved
             if t.troops > 0 and deficit(t) >= margin_for(t.id)),
            key=deficit,
            reverse=True,
        )

        for town in troubled:
            wanted = self._garrison_needed(board, town) - town.troops
            helpers = sorted(
                (n for n in town.neighbors if spare(n) > 0),
                key=spare,
                reverse=True,
            )
            if sum(spare(n) for n in helpers) >= wanted:
                for helper in helpers:
                    if wanted <= 0:
                        break
                    sending = min(spare(helper), wanted)
                    if commit(helper, town.id, sending):
                        wanted -= sending
                if wanted <= 0:
                    continue
                # The supply check refused part of the relief; fall through and
                # treat the town as unsavable rather than leave it half-fed.

            retreat = self._retreat_to(board, town)
            if retreat is not None:
                commit(town.id, retreat, available(town.id))
            else:
                # Nowhere safe to go: mass here instead and come back at it
                # later as one stack rather than a trickle.
                for helper in helpers:
                    commit(helper, town.id, spare(helper))


class ImperialMonolithBot(GlobEmpire):
    """One army, never beaten where it stands: the Empire as humans win with it.

    Written from the logged human games in issue #18. The three human wins as
    Empire (5-0, 6-0, 6-0) were all the same game: every troop in one body,
    every factory building every turn, the army walking onto a pile it could
    certainly beat and resolving it the turn after, and nothing ever left
    standing where a visible pile could take it. The loss (2-7) and the draw
    (2-2) were the same Empire scattered into single troops. So were both of
    Glob2's logged losses: its main-army retreat margin of 5 let single troops
    beside Everlan sit in front of piles two and three ahead, and a person
    stacking real cards took each one for a point (table 975612).

    The rules, in the order the turn applies them:

    1. **Resolve a certain win**, richest first — GlobEmpire's rule unchanged,
       ties and empty towns included. An empty town taken this way is ground
       the rebels can never contest again, which is what makes it a safe
       place to leave a picket.
    2. **Nothing stands where it could lose.** Any garrison the worst case of
       its pile could beat by more than `retreat_margin` (default 0) is pulled
       back to safe ground. The army included: it would rather walk away from
       a pile than stake itself on the pile being a bluff.
    3. **The army walks onto the richest pile it is certain to beat** —
       richest by expected presence, from the cards it has seen and the deck's
       make-up — to resolve it next turn. It leaves one troop behind on ground
       it has won, as a picket that keeps the old town in the supply line and
       can never be attacked. With nothing worth taking in reach it heads for
       the nearest seeded town.
    4. **Everyone else walks toward the army**, one road a turn, keeping a
       single picket on safe ground.
    5. **Pickets for supply, on quiet ground only.** While the army's network
       cannot feed what the factories could build next turn, spare troops step
       out into neighbouring towns nobody has put a card in.
    6. **Build to the ceiling the march leaves behind**, then name losses that
       do not cut the line — both GlobEmpire's.

    retreat_margin  how far behind a garrison may fall before it withdraws.
                    0 is "never stand where you could be beaten". GlobEmpire's
                    5 assumed MistBot's bluff rate; people stack real cards.
    """

    def __init__(self, rng: random.Random | None = None, retreat_margin: int = 0):
        super().__init__(rng, retreat_margin=retreat_margin)

    # -- the army ------------------------------------------------------------

    @staticmethod
    def _army_town(board: GameState) -> str | None:
        """Where the army stands: the largest garrison, ties by town id."""
        held = [t for t in board.towns.values() if t.troops > 0]
        if not held:
            return None
        return min(held, key=lambda t: (-t.troops, t.id)).id

    def _safe_with(self, board: GameState, town_id: str, troops: int) -> bool:
        """Whether this many troops standing here could not lose it."""
        town = board.towns[town_id]
        if town.resolved:
            return True
        return troops * board.scenario.unit.presence >= self.worst_case(board, town) - self.retreat_margin

    @staticmethod
    def _passable(board: GameState, town_id: str) -> bool:
        """Ground worth walking over: anything the rebels have not taken."""
        town = board.towns[town_id]
        return not (town.resolved and town.winner is Side.INSURGENCY)

    def _step_toward(self, board: GameState, start: str, goals: set[str]) -> str | None:
        """The first road on a shortest walk from `start` to any of `goals`."""
        if not goals or start in goals:
            return None
        first: dict[str, str] = {}
        frontier = [start]
        seen = {start}
        while frontier:
            current = frontier.pop(0)
            # Sorted, so the road taken between two equally short walks does
            # not depend on the order a map file happens to list edges in.
            for neighbor in sorted(board.towns[current].neighbors):
                if neighbor in seen or not self._passable(board, neighbor):
                    continue
                seen.add(neighbor)
                first[neighbor] = first.get(current, neighbor)
                if neighbor in goals:
                    return first[neighbor]
                frontier.append(neighbor)
        return None

    def _retreat_to(self, board: GameState, town) -> str | None:
        """GlobEmpire's retreat, with ground the rebels have won as a last resort.

        A town the rebels won feeds nothing, which is why GlobEmpire never
        falls back into one. But it can never be contested again either, so a
        troop standing in it cannot be beaten — and a troop that starves there
        a turn later scores the rebels exactly what a lost fight would have,
        while one that walks on first scores them nothing.
        """
        retreat = super()._retreat_to(board, town)
        if retreat is not None:
            return retreat
        refuges = sorted(n for n in town.neighbors
                         if board.towns[n].resolved and board.towns[n].winner is Side.INSURGENCY)
        return refuges[0] if refuges else None

    # -- phase 3: build ------------------------------------------------------

    def _production(self, standing: GameState, board: GameState) -> dict[str, int]:
        """GlobEmpire's build, never onto a pile the new troops could lose to.

        A factory is a garrison like any other. Raising one troop onto a pile
        of two hands the rebels a point on their next turn, which is the
        offer this bot exists not to make.
        """
        produce = super()._production(standing, board)
        for site in list(produce):
            if not self._safe_with(board, site, board.towns[site].troops + produce[site]):
                del produce[site]
        return produce

    # -- phase 2: march ------------------------------------------------------

    def _moves(self, board: GameState) -> list[tuple[str, str, int]]:
        origin = {tid: t.troops for tid, t in board.towns.items()}
        departed: dict[str, int] = {}
        moves: list[tuple[str, str, int]] = []

        def available(town_id: str) -> int:
            return origin[town_id] - departed.get(town_id, 0)

        def commit(src: str, dst: str, quantity: int) -> bool:
            # No supply check, unlike GlobEmpire's: an army that concentrates
            # goes over its ceiling on purpose, and the turn of grace plus the
            # pickets below are what pay for it.
            if quantity <= 0 or quantity > available(src):
                return False
            board.towns[src].troops -= quantity
            board.towns[dst].troops += quantity
            departed[src] = departed.get(src, 0) + quantity
            moves.append((src, dst, quantity))
            return True

        army = self._army_town(board)
        if army is None:
            return moves

        self._withdraw_the_exposed(board, army, available, commit)
        army = self._march_the_army(board, army, available, commit)
        self._gather(board, army, available, commit)
        self._picket(board, army, available, commit)
        return moves

    def _withdraw_the_exposed(self, board, army, available, commit) -> None:
        """Pull back every garrison but the army that could lose where it is."""
        for town in sorted(board.unresolved, key=lambda t: t.id):
            if town.id == army or town.troops <= 0:
                continue
            if self._safe_with(board, town.id, town.troops):
                continue
            retreat = self._retreat_to(board, town)
            if retreat is not None:
                commit(town.id, retreat, available(town.id))

    def _march_the_army(self, board, army, available, commit) -> str:
        """Move the army onto the best pile it is certain to beat; return where it is."""
        belief = EmpireBelief(board)
        here = board.towns[army]

        # One troop stays behind on ground the Empire has won: it keeps that
        # town in the supply line and nothing can ever attack it.
        keep = 1 if (here.resolved and here.winner is Side.EMPIRE) else 0
        moving = available(army) - keep

        def arriving_safe(target_id: str) -> bool:
            return self._safe_with(board, target_id, board.towns[target_id].troops + moving)

        best, best_key = None, None
        for target_id in here.neighbors:
            target = board.towns[target_id]
            if target.resolved or not arriving_safe(target_id):
                continue
            value = belief.estimated_presence(target_id)
            if value <= 0:
                continue
            key = (value, town_production(board, target_id), town_supply(board, target_id), target_id)
            if best_key is None or key > best_key:
                best, best_key = target_id, key

        staying_safe = self._safe_with(board, army, here.troops)
        if best is None:
            # Nothing worth taking next door. Head for the nearest seeded town
            # if the step is safe; otherwise stay, unless staying is what is
            # unsafe, in which case fall back like any other garrison.
            seeded = {t.id for t in board.unresolved if t.card_count > 0 and t.id != army}
            step = self._step_toward(board, army, seeded or self._open_ground(board, army))
            if step is not None and arriving_safe(step) and moving > 0:
                best = step
            elif not staying_safe:
                retreat = self._retreat_to(board, here)
                if retreat is not None and commit(army, retreat, available(army)):
                    return retreat
                return army
            else:
                return army

        if moving > 0 and commit(army, best, moving):
            return best
        return army

    def _open_ground(self, board: GameState, army: str) -> set[str]:
        """Where the army heads when no open town has a card in it. The
        Monolith has no use for empty ground."""
        return set()

    def _gather(self, board, army, available, commit) -> None:
        """Walk everything that is not a picket toward the army, a road a turn."""
        for town in sorted(board.towns.values(), key=lambda t: t.id):
            if town.id == army or available(town.id) <= 0:
                continue
            # A picket stays on safe ground; everything above it marches.
            keep = 1 if self._safe_with(board, town.id, 1) else 0
            surplus = available(town.id) - keep
            if surplus <= 0:
                continue
            step = self._step_toward(board, town.id, {army})
            if step is None:
                continue
            if self._safe_with(board, step, board.towns[step].troops + surplus):
                commit(town.id, step, surplus)

    def _picket(self, board, army, available, commit) -> None:
        """Step pickets onto quiet ground while the army's network is short.

        "Short" means it could not feed what the factories will raise next
        turn. Only a town with no cards in it and not won by the rebels is
        quiet: a single troop anywhere else is exactly the offer this bot
        exists not to make.
        """
        capacity = sum(production_capacity(board, site) for site in production_sites(board))
        while True:
            component = component_of(board, army)
            if not component:
                return
            room = ceiling(board, component) - troops_in(board, component)
            if room >= capacity:
                return
            quiet = sorted(
                {n for tid in component for n in board.towns[tid].neighbors
                 if n not in component and board.towns[n].troops == 0
                 and board.towns[n].card_count == 0 and self._passable(board, n)},
                key=lambda n: (-town_supply(board, n), n),
            )
            placed = False
            for target in quiet:
                sources = sorted(
                    (tid for tid in component if target in board.towns[tid].neighbors
                     and available(tid) > 1),
                    key=lambda tid: (-available(tid), tid),
                )
                for source in sources:
                    # The army keeps enough to stay certain where it stands.
                    town = board.towns[source]
                    if not self._safe_with(board, source, town.troops - 1):
                        continue
                    if commit(source, target, 1):
                        placed = True
                        break
                if placed:
                    break
            if not placed:
                return


class MonoLocEmpire(ImperialMonolithBot):
    """The Monolith, playing for ground: built for location scoring (option 103).

    Under location value the Monolith wins 0.6% against Mist2, where under
    capture-only scoring it takes a third of its games. It was written to win
    by not losing, and with every location worth a point not losing is not
    enough: it resolves about three times a game while Mist2 claims nine. The
    four human Empire games played with location value claimed seven to ten
    locations each, and the way they did it is this bot (issue #18, tables
    974986, 976296, 984830 and 986540):

    1. **Claim before the army moves.** Every open location a single troop can
       certainly hold — nothing in it, or a pile no bigger than one troop could
       tie — gets one, richest first, so there is something to resolve next
       turn. A picket may leave won ground to do it as long as no network is
       left shorter of supply than it already was: stepping from a won town to
       an open one gives up that town's supply and gains the new one's.
    2. **Rebel-won ground can be walked through.** It feeds nothing, which is
       why the Monolith would not cross it — but standing in it is legal and it
       can never be contested, and once the rebels hold a ring of locations an
       army that will not cross them is shut out of the rest of the board.

    Everything else is the Monolith's, including the retreat margin of 0: a
    claim the rebels answer with a taller pile is withdrawn, not defended.
    The cards they spent on it stay where they are.

    Measured with location value on, 500 games: **39% against Mist2 and 38%
    against Mist**, where the Monolith takes 0.6%, with about six locations a
    game to each side and a third of games level on points. PHP self-play
    agrees (41%). How it got there, 300 games each against Mist2: the claims
    alone, with every picket held where it stood, 4%; pickets free to claim,
    18%; rebel ground passable as well, 35%. Tried and dropped: a retreat
    margin of 1 (28%), building past the ceiling (19%), heading for an unheld
    factory (no change), and a cap on how many claims to stage (no change from
    four up — the limit is troops in reach, not the count). Under capture-only
    scoring it plays level with the Monolith, 40% against 39%.

    Against the four human Empire games with location value it marches into
    38% of the locations the person marched into, where the Monolith manages
    27%; nothing matches a whole human turn more than one time in thirty.
    """

    @staticmethod
    def _passable(board: GameState, town_id: str) -> bool:
        """Anywhere: rebel-won ground is barren, not blocked."""
        return True

    def _moves(self, board: GameState) -> list[tuple[str, str, int]]:
        origin = {tid: t.troops for tid, t in board.towns.items()}
        departed: dict[str, int] = {}
        moves: list[tuple[str, str, int]] = []

        def available(town_id: str) -> int:
            return origin[town_id] - departed.get(town_id, 0)

        def commit(src: str, dst: str, quantity: int) -> bool:
            # The Monolith's commit: no supply check of its own. The claims
            # make theirs before calling it.
            if quantity <= 0 or quantity > available(src):
                return False
            board.towns[src].troops -= quantity
            board.towns[dst].troops += quantity
            departed[src] = departed.get(src, 0) + quantity
            moves.append((src, dst, quantity))
            return True

        army = self._army_town(board)
        if army is None:
            return moves

        self._withdraw_the_exposed(board, army, available, commit)
        self._claim(board, available, commit)
        army = self._army_town(board) or army
        army = self._march_the_army(board, army, available, commit)
        self._gather(board, army, available, commit)
        self._picket(board, army, available, commit)
        return moves

    def _open_ground(self, board: GameState, army: str) -> set[str]:
        """Empty open towns out of a claim's reach still have to be walked to.

        Without this the army stood still for the rest of the game whenever
        the last open town was two roads away, and the rebels, who had only to
        leave it alone, kept the game running as long as that suited them.
        """
        return {t.id for t in board.unresolved if t.troops == 0 and t.id != army}

    def _claim(self, board, available, commit) -> None:
        """One troop onto every open location it can certainly hold.

        A source keeps one troop if it is itself an open location — it is a
        claim too — and gives up its last otherwise. Taken one at a time,
        re-deriving the options after each, because every move changes which
        sources have troops to spare and what the network can feed.
        """
        while True:
            best = self._next_claim(board, available)
            if best is None or not commit(best[0], best[1], 1):
                return

    def _next_claim(self, board, available) -> tuple[str, str] | None:
        """The (source, target) `_claim` would take next, or None."""
        best, best_key = None, None
        for target in board.unresolved:
            if target.troops > 0 or not self._safe_with(board, target.id, 1):
                continue
            for src in target.neighbors:
                source = board.towns[src]
                keep = 0 if source.resolved else 1
                if available(src) - keep < 1:
                    continue
                if not self._safe_with(board, src, source.troops - 1):
                    continue
                if self._starves(board, src, target.id):
                    continue
                key = (
                    self.worst_case(board, target),     # points, if any
                    town_supply(board, target.id),
                    town_production(board, target.id),
                    available(src),                     # the deepest source
                    target.id,
                    src,
                )
                if best_key is None or key > best_key:
                    best, best_key = (src, target.id), key
        return best

    @staticmethod
    def _starves(board: GameState, src: str, dst: str) -> bool:
        """Whether moving one troop leaves the networks shorter than they are."""
        before = _overage(board)
        board.towns[src].troops -= 1
        board.towns[dst].troops += 1
        after = _overage(board)
        board.towns[src].troops += 1
        board.towns[dst].troops -= 1
        return after > before


def unseen_pool(state: GameState) -> dict[int, int]:
    """Cards the Empire has not seen, counted by presence value.

    The deck's make-up is public, and every card is face up somewhere or not;
    so what is unaccounted for is the deck less everything face up on the board.
    That pool holds the face-down piles, the rebels' hand and the deck itself,
    and the Empire cannot tell those apart.
    """
    pool: dict[int, int] = {}
    for type_id, quantity in state.scenario.deck.items():
        value = state.scenario.card_types[type_id].presence
        pool[value] = pool.get(value, 0) + quantity
    for town in state.towns.values():
        for card in town.revealed:
            pool[card.presence] = pool.get(card.presence, 0) - 1
    return {v: c for v, c in pool.items() if c > 0}


@lru_cache(maxsize=4096)
def pile_distribution(pool: tuple[tuple[int, int], ...], n: int) -> tuple[float, ...]:
    """P(n cards drawn without replacement from `pool` total s), indexed by s.

    `pool` is ((presence value, count), ...). Multivariate hypergeometric: count
    the ways to pick k_v cards of each value with sum k_v = n, weighted by the
    product of C(count_v, k_v), over C(N, n). Built one value at a time as a
    table ways[k][s] — k cards chosen so far, summing to s.
    """
    total = sum(c for _, c in pool)
    n = min(n, total)
    ways = [[0] * (max(v for v, _ in pool) * n + 1 if pool else 1) for _ in range(n + 1)]
    ways[0][0] = 1
    for value, count in pool:
        nxt = [[0] * len(ways[0]) for _ in range(n + 1)]
        for k in range(n + 1):
            for s, w in enumerate(ways[k]):
                if not w:
                    continue
                for j in range(0, min(count, n - k) + 1):
                    nxt[k + j][s + j * value] += w * comb(count, j)
        ways = nxt
    denominator = comb(total, n)
    return tuple(w / denominator for w in ways[n])


class MonoOddsEmpire(MonoLocEmpire):
    """MonoLoc, judging a pile by the odds rather than by its worst case.

    Every cautious thing the Monolith family does — retreat, refuse a march,
    refuse a claim, refuse to resolve — compares troops against `worst_case`:
    every face-down card assumed to be the best in the deck. In the baseline
    deck 40% of the cards are decoys, so that bound is rarely close. A pile of
    three is worth 3 about a fifth of the time; a person standing two troops on
    it is usually right, and MonoLoc never will.

    It was written because of what a trained rebel policy found (issue #1,
    2026-12-08): put the whole hand on one empty location, resolve it next
    turn, repeat. MonoLoc will not stand next to a 3-card pile, so the rebels
    take a location every turn unopposed — +4.5 a game against MonoLoc, where
    Mist2 manages about 0.

    **The one change** is `worst_case`, which becomes a *plausible* worst case:
    the revealed presence plus the smallest total the face-down cards stay at
    or under with probability at least 1 - `risk`, treating them as drawn
    without replacement from everything the Empire has not seen
    (`unseen_pool`). Since the Empire wins ties, a garrison that meets it loses
    with probability at most `risk`. Every comparison inherited from GlobEmpire,
    the Monolith and MonoLoc reads it, so they all become odds tests at once.

    The model is naive on purpose: the rebels do not draw their piles at random,
    they choose them, and a pile someone has built is likelier to be real than a
    random one. `risk` is where that is tuned rather than modelled.

    **A resolution that is not certain is a gamble**, and is planned as one.
    GlobEmpire plans its turn on a copy of the board with its resolution already
    applied — harmless when the win is certain, cheating when it is not, since
    the copy holds the real cards. So a gamble is not applied to the copy; its
    garrison holds still (`_hold`) and nothing is built there, because if the
    fight is lost the troops are gone and the town is the rebels'.

    risk  the most chance of losing this bot will accept, anywhere. 0 is
          MonoLoc, except that a pile's bound is also capped by what cards are
          left to be in it.
    """

    def __init__(self, rng: random.Random | None = None, risk: float = 0.25):
        super().__init__(rng)
        self.risk = risk

    def worst_case(self, state: GameState, town) -> int:
        revealed = sum(c.presence for c in town.revealed)
        n = len(town.pile)
        if n == 0:
            return revealed
        pool = tuple(sorted(unseen_pool(state).items()))
        cumulative = 0.0
        for total, p in enumerate(pile_distribution(pool, n)):
            cumulative += p
            if cumulative >= 1 - self.risk - 1e-12:
                return revealed + total
        return revealed + n * state.scenario.max_card_presence

    @staticmethod
    def _certain(state: GameState, town) -> bool:
        return town.troops * state.scenario.unit.presence >= GlobEmpire.worst_case(state, town)

    def choose(self, state: GameState) -> EmpireTurn:
        """GlobEmpire's turn, except that a gamble is not applied to the plan."""
        board = state.clone()

        resolve = self._resolution(board)
        gamble = resolve is not None and not self._certain(board, board.towns[resolve])
        if resolve is not None and not gamble:
            resolve_town(board, resolve, Side.EMPIRE)

        standing = board.clone()
        moves = self._moves(board)
        produce = self._production(standing, board)
        if gamble:
            moves = _hold(moves, resolve)
            produce.pop(resolve, None)
        for town_id, count in produce.items():
            board.towns[town_id].troops += count

        return EmpireTurn(
            produce=produce,
            moves=moves,
            resolve=resolve,
            disband=self._disband(board),
        )


class MonoForceEmpire(MonoLocEmpire):
    """MonoLoc, playing Counterforce: takes towns back and defends its own.

    MonoLoc treats a resolved town as settled, which Counterforce makes false.
    With the rule off this bot is MonoLoc, turn for turn. With it on:

    1. **The defence bonus is in the arithmetic.** What a pile threatens is
       worked out against the holder, so one troop in a won town is safe from
       a pile one troop in an open town would leave.
    2. **Rebel-won ground is a target.** The army marches on it when it is
       certain to beat the cards and the bonus together. It is no longer a
       refuge: a troop standing there can be beaten.
    3. **Beating off a challenge** pays the presence it destroys, so it is
       weighed against taking a town, by the points expected from each. One
       that could not fall next turn can wait.

    4. **Reinforce before retreating** (2026-12-26, from table 1026027, where a
       person beat the rebel GPT 17-4). A garrison its pile could beat is made
       certain instead, whenever building and marching can do it this turn: its
       own factory's build, then troops next door that can leave safely, then
       troops raised next door and sent straight in. Only when none of that is
       enough does it withdraw. It may leave the networks at most one troop
       shorter of supply than they were (`OVERSUPPLY`), which the turn of grace
       pays for. Before this the bot walked out of any town the rebels put
       two cards in, factories included, and the GPT had learned exactly that.

    Rule 4 is most of this bot. With location value and no final settling it
    takes 56% from MistForce and 93% from the `cf3` rebel GPT, where without it
    it took 19% and 2%. How far over supply it may go matters: with no limit it
    starves 4-5 troops a game and falls to 29% against MistForce, with none
    allowed it takes 60% there but only 20% from the GPT.

    A retreat margin of 1 or 2 was much worse before rule 4, as for MonoLoc, and
    closing the last open town only when ahead changed nothing.
    """

    OVERSUPPLY = 1

    def choose(self, state: GameState) -> EmpireTurn:
        """GlobEmpire's turn, with builds the reinforcement already spent."""
        if not state.scenario.counterforce:
            return super().choose(state)
        board = state.clone()
        resolve = self._resolution(board)
        if resolve is not None:
            resolve_town(board, resolve, Side.EMPIRE)

        standing = board.clone()
        self._raised: dict[str, int] = {}     # already on `board`, unlike the rest
        moves = self._moves(board)
        produce = self._production(standing, board)
        for town_id in self._raised:
            produce.pop(town_id, None)
        for town_id, count in produce.items():
            board.towns[town_id].troops += count
        produce.update(self._raised)
        return EmpireTurn(produce=produce, moves=moves, resolve=resolve,
                          disband=self._disband(board))

    def _moves(self, board: GameState) -> list[tuple[str, str, int]]:
        if not board.scenario.counterforce:
            return super()._moves(board)
        origin = {tid: t.troops for tid, t in board.towns.items()}
        departed: dict[str, int] = {}
        moves: list[tuple[str, str, int]] = []
        held: set[str] = set()                # reinforced: nobody leaves it this turn

        def available(town_id: str) -> int:
            return 0 if town_id in held else origin[town_id] - departed.get(town_id, 0)

        def commit(src: str, dst: str, quantity: int) -> bool:
            if quantity <= 0 or quantity > available(src):
                return False
            board.towns[src].troops -= quantity
            board.towns[dst].troops += quantity
            departed[src] = departed.get(src, 0) + quantity
            moves.append((src, dst, quantity))
            return True

        army = self._army_town(board)
        if army is None:
            return moves

        self._reinforce(board, origin, held, available, commit)
        army = self._army_town(board) or army
        self._withdraw_the_exposed(board, army, available, commit)
        self._claim(board, available, commit)
        army = self._army_town(board) or army
        army = self._march_the_army(board, army, available, commit)
        self._gather(board, army, available, commit)
        self._picket(board, army, available, commit)
        return moves

    def _reinforce(self, board, origin, held, available, commit) -> None:
        """Make certain every threatened garrison that can be, cheapest first.

        One at a time, re-deriving the options after each, since a troop sent to
        one town is not there for the next.
        """
        while True:
            best, best_key = None, None
            for town in board.towns.values():
                if town.troops <= 0 or town.id in held or self._safe_with(board, town.id, town.troops):
                    continue
                plan = self._relief(board, town, held, available)
                if plan is None:
                    continue
                key = (sum(sent for _, sent, _ in plan), -town_production(board, town.id),
                       -self.worst_case(board, town), town.id)
                if best_key is None or key < best_key:
                    best, best_key = (town.id, plan), key
            if best is None:
                return
            target, plan = best
            for source, sent, build in plan:
                if build:
                    self._raised[source] = build
                    board.towns[source].troops += build
                    origin[source] += build
                if source != target:
                    commit(source, target, sent)
            held.add(target)

    def _relief(self, board, town, held, available) -> list[tuple[str, int, int]] | None:
        """How to make this town certain: (source, troops sent, built there), or None.

        Standing troops first; raising them next door to send in only if those
        are not enough or would leave the networks too short.
        """
        for raising in (False, True):
            plan = self._gather_relief(board, town, held, available, raising)
            if plan is None:
                continue
            after = board.clone()
            for source, sent, build in plan:
                after.towns[source].troops += build - sent
                after.towns[town.id].troops += sent
            if _overage(after) <= _overage(board) + self.OVERSUPPLY:
                return plan
        return None

    def _gather_relief(self, board, town, held, available, raising: bool):
        presence = board.scenario.unit.presence
        need = -(-self.worst_case(board, town) // presence) - town.troops
        plan = []

        def capacity(town_id: str) -> int:
            return 0 if town_id in self._raised else production_capacity(board, town_id)

        built = capacity(town.id)
        if built:
            plan.append((town.id, 0, built))
            need -= built

        # What each neighbour could send without becoming unsafe itself, as it
        # stands and, when allowed, with this turn's build added.
        sources = []
        for source_id in town.neighbors:
            if source_id in held:
                continue
            source = board.towns[source_id]
            keep = 0 if source.resolved else 1
            options = []
            for build in {0, capacity(source_id) if raising else 0}:
                spare = 0
                while (spare < available(source_id) + build - keep
                       and self._safe_with(board, source_id, source.troops + build - spare - 1)):
                    spare += 1
                if spare:
                    options.append((spare, build))
            if options:
                options.sort(key=lambda option: option[1])
                sources.append((-max(options)[0], source_id, options))

        for _, source_id, options in sorted(sources):
            if need <= 0:
                break
            spare, build = next((o for o in options if o[0] >= need), max(options))
            sent = min(spare, need)
            plan.append((source_id, sent, build))
            need -= sent
        return plan if need <= 0 else None

    @staticmethod
    def worst_case(state: GameState, town) -> int:
        """What Empire troops here must match to be certain of the town."""
        cards = GlobEmpire.worst_case(state, town)
        bonus = _defense_bonus(state, town)
        return max(0, cards - bonus) if town.winner is Side.EMPIRE else cards + bonus

    def _safe_with(self, board: GameState, town_id: str, troops: int) -> bool:
        if not board.scenario.counterforce:
            return super()._safe_with(board, town_id, troops)
        town = board.towns[town_id]
        return troops * board.scenario.unit.presence >= self.worst_case(board, town) - self.retreat_margin

    @staticmethod
    def _prize(board: GameState, belief: EmpireBelief, town) -> float:
        """Expected points for winning here: the cards, and the town if it is being taken."""
        value = (board.scenario.town_value[town.id]
                 if board.scenario.location_value and town.winner is not Side.EMPIRE else 0)
        return belief.estimated_presence(town.id) + value

    def _resolution(self, board: GameState) -> str | None:
        if not board.scenario.counterforce:
            return super()._resolution(board)
        belief = EmpireBelief(board)
        presence = board.scenario.unit.presence
        reach = board.scenario.hand_size * board.scenario.max_card_presence
        best, best_key = None, None
        for town_id in legal_resolutions(board, Side.EMPIRE):
            town = board.towns[town_id]
            strength = town.troops * presence
            if strength < self.worst_case(board, town):
                continue
            if town.winner is Side.EMPIRE:
                if strength >= self.worst_case(board, town) + reach:
                    continue  # still safe after another whole hand
                taking = False
            else:
                taking = True
            if taking or board.scenario.defence_scores:
                key = (1, self._prize(board, belief, town), taking, town_production(board, town_id), town_id)
            else:
                key = (0, 0.0, taking, town.troops, town_id)
            if best_key is None or key > best_key:
                best, best_key = town_id, key
        return best

    def _withdraw_the_exposed(self, board, army, available, commit) -> None:
        super()._withdraw_the_exposed(board, army, available, commit)
        if not board.scenario.counterforce:
            return
        for town in sorted(board.resolved, key=lambda t: t.id):
            if town.id == army or available(town.id) <= 0:
                continue
            if self._safe_with(board, town.id, town.troops):
                continue
            retreat = self._retreat_to(board, town)
            if retreat is not None and retreat != town.id:
                commit(town.id, retreat, available(town.id))

    def _march_the_army(self, board, army, available, commit) -> str:
        if not board.scenario.counterforce:
            return super()._march_the_army(board, army, available, commit)
        belief = EmpireBelief(board)
        here = board.towns[army]
        keep = 1 if here.winner is Side.EMPIRE and self._safe_with(board, army, 1) else 0
        moving = available(army) - keep
        if moving <= 0:
            return army

        def arriving_safe(target_id: str) -> bool:
            return self._safe_with(board, target_id, board.towns[target_id].troops + moving)

        # Mid-siege: stay to collect on ground taken by this same rule.
        if (here.winner is not Side.EMPIRE and here.card_count > 0
                and self._safe_with(board, army, here.troops)):
            return army

        targets = {t.id: self._prize(board, belief, t) for t in board.towns.values()
                   if t.winner is not Side.EMPIRE and t.card_count > 0}
        near = [n for n in here.neighbors if targets.get(n, 0) > 0 and arriving_safe(n)]
        if near:
            best = max(near, key=lambda n: (targets[n], board.scenario.town_production[n],
                                            board.scenario.town_supply[n], n))
        else:
            best = self._step_toward(board, army, set(targets) - {army})
            if best is None or not arriving_safe(best):
                best = self._step_toward(board, army, self._open_ground(board, army))
            if best is None or not arriving_safe(best):
                best = None
                if not self._safe_with(board, army, here.troops):
                    best, moving = self._retreat_to(board, here), available(army)
        if best is not None and commit(army, best, moving):
            return best
        return army


# ---------------------------------------------------------------------------
# The Insurgency that plays the map
# ---------------------------------------------------------------------------

class MistBot:
    """The Insurgency bot that reads the board rather than the arithmetic.

    `HeuristicInsurgency` picks the richest garrison it can see and piles
    presence onto it. This one asks three questions in order, and every answer
    is a question about *geography* — where the troops are, not how many points
    are on the table:

    * **Resolve anything already won**, richest first. The rebels placed every
      card and troops are public, so a win is certain by inspection — there is
      no `worst_case` here and nothing to gamble on. Ties inside a score go to
      the town touching the most occupied towns, because that is the one the
      Empire is likeliest to reinforce before it can be cashed again.
    * **Get ahead where the Empire is thin on support.** Spend the fewest cards
      that clear the garrison by one, and prefer the town with the fewest
      troops *around* it: a lead only survives if the Empire cannot walk a
      relief column into it before the next turn.
    * **Spend the bluffs where a pile will be believed**, one at a time,
      re-reading the board between each. An empty town beside a lot of troops
      first — that is where the Empire is about to arrive and where a pile
      costs it a look or a detour — and never an empty town with no troops near
      it, which nobody will ever walk into and which therefore says nothing.

    The whole hand goes out every turn (Decision 6), so the last rule is a
    fallback chain rather than a preference: something has to take the card.

    `rng` is accepted for interface compatibility and deliberately unused.
    Every tie here breaks on the board — adjacency, then town id — so the bot
    is a pure function of the position and a disagreement with the PHP port is
    a real disagreement rather than a different random seed.
    """

    def __init__(self, rng: random.Random | None = None):
        self.rng = rng or random.Random()

    def choose(self, state: GameState) -> InsurgencyTurn:
        # Planned against a copy with the resolution already applied, in the
        # engine's own order (Decision 4): a town resolved now is closed to
        # placement, and a garrison the rebels just took is off the board and
        # out of every adjacency count below.
        board = state.clone()

        resolve = self._resolution(board)
        if resolve is not None:
            resolve_town(board, resolve, Side.INSURGENCY)

        return InsurgencyTurn(placements=self._placements(board), resolve=resolve)

    # -- phase 1: resolve ----------------------------------------------------

    def _resolution(self, board: GameState) -> str | None:
        """Cash every town already won, richest first; a 0-point win counts.

        Beating an empty garrison scores nothing, but it still takes the town
        out of the game, and a town the Empire can never stand in is a town it
        can never draw supply from. The mirror of GlobEmpire taking an empty
        town for the same reason.
        """
        best, best_key = None, None
        for town in board.unresolved:
            if town.card_count == 0:
                continue
            troop_presence = board.troop_presence_in(town.id)
            if board.card_presence_in(town.id) <= troop_presence:
                continue  # the Empire wins ties, so a draw is not a win
            key = (troop_presence, _adjacent_occupied(board, town), town.id)
            if best_key is None or key > best_key:
                best, best_key = town.id, key
        return best

    # -- phase 2: placement --------------------------------------------------

    @staticmethod
    def _lead_cost(board: GameState, town) -> int:
        """Presence still needed here to be ahead by one."""
        return board.troop_presence_in(town.id) - board.card_presence_in(town.id) + 1

    def _placements(self, board: GameState) -> dict[str, list[int]]:
        """Where the whole hand goes, deciding one commitment at a time.

        `board` is mutated as cards are committed, so every choice after the
        first sees the pile the last one built. That is what makes the bluff
        rule spread: a town stops being empty the moment it is seeded.
        """
        if not board.unresolved:
            return {}  # the resolution closed the last town; nothing may be placed

        placements: dict[str, list[int]] = {}

        def place(town_id: str, index: int) -> None:
            placements.setdefault(town_id, []).append(index)
            board.towns[town_id].pile.insert(0, board.hand[index])

        # Biggest first: it reaches a threshold with the fewest cards, which
        # leaves the rest of the hand free to threaten somewhere else.
        real = sorted(
            (i for i, c in enumerate(board.hand) if c.presence > 0),
            key=lambda i: (-board.hand[i].presence, i),
        )
        bluffs = [i for i, c in enumerate(board.hand) if c.presence == 0]

        # 2a. Take the lead in every town the hand can still afford to lead in.
        best_target = None
        while real:
            target = self._lead_target(board, real)
            if target is None:
                break
            if best_target is None:
                best_target = target
            needed = self._lead_cost(board, board.towns[target])
            while real and needed > 0:
                index = real.pop(0)
                needed -= board.hand[index].presence
                place(target, index)

        # 2b. Nothing left to flip: seed where the Empire has enough troops
        #     next door to come and make a fight of it. One card each — a
        #     second card on the same town says nothing new.
        while real:
            target = self._arrival_target(board)
            if target is None:
                break
            place(target, real.pop(0))

        # 2c. Anything still in hand deepens the town we led in first.
        if best_target is not None:
            while real:
                place(best_target, real.pop(0))

        # 3. Bluffs, and any real card with nowhere better, one at a time.
        for index in real + bluffs:
            place(self._bluff_target(board), index)

        return placements

    def _lead_target(self, board: GameState, real: list[int]) -> str | None:
        """The garrisoned town to take the lead in next, or None.

        Affordable means the presence still in hand covers the whole deficit:
        half a lead is a donation, since the Empire scores every card in a town
        it wins.
        """
        budget = sum(board.hand[i].presence for i in real)
        best, best_key = None, None
        for town in board.unresolved:
            if town.troops <= 0:
                continue
            deficit = (board.troop_presence_in(town.id)
                       - board.card_presence_in(town.id) + 1)
            if deficit <= 0 or deficit > budget:
                continue
            # Fewest troops in reach first — a lead the Empire cannot answer
            # next turn. Then the richest garrison, since that is the score.
            key = (_adjacent_troops(board, town),
                   -board.troop_presence_in(town.id),
                   town.id)
            if best_key is None or key < best_key:
                best, best_key = town.id, key
        return best

    def _arrival_target(self, board: GameState) -> str | None:
        """An empty town next to a garrison big enough to spare a troop.

        One troop marching out of a town of one abandons it, so a lone troop
        is not really a neighbour. Two is the smallest garrison that can visit.
        """
        best, best_key = None, None
        for town in board.unresolved:
            if town.troops > 0 or town.card_count > 0:
                continue
            if not any(board.towns[n].troops > 1 for n in town.neighbors):
                continue
            key = (-_adjacent_troops(board, town), town.id)
            if best_key is None or key < best_key:
                best, best_key = town.id, key
        return best

    def _bluff_target(self, board: GameState) -> str:
        """Where the next single card goes, re-read from the board each time.

        Empty towns beside troops first, tallest concentration first; then the
        closest thing to a tied town, where one more card in the pile changes
        what the Empire believes it is looking at. An empty town with no troops
        anywhere near it is never chosen — nobody will walk into it, so the
        bluff is spent on an audience of nobody — unless it is all that is
        left, in which case the nearest one to a troop takes it.
        """
        empty_beside_troops = [
            t for t in board.unresolved
            if t.troops == 0 and t.card_count == 0 and _adjacent_troops(board, t) > 0
        ]
        if empty_beside_troops:
            return min(empty_beside_troops,
                       key=lambda t: (-_adjacent_troops(board, t), t.id)).id

        # Towns where the two sides are closest: a pile that already looks like
        # a fight is the one an extra card can tip in the Empire's reading.
        speaks = [
            t for t in board.unresolved
            if t.troops > 0 or t.card_count > 0 or _adjacent_troops(board, t) > 0
        ]
        if speaks:
            return min(speaks, key=lambda t: (
                abs(board.card_presence_in(t.id) - board.troop_presence_in(t.id)),
                -_adjacent_troops(board, t),
                t.id,
            )).id

        # Every open town is empty and out of reach of any troop. Forced, so
        # take the one the Empire would reach first.
        hops = _hops_to_troops(board)
        return min(board.unresolved,
                   key=lambda t: (hops.get(t.id, len(board.towns)), t.id)).id


class Mist2Insurgency(MistBot):
    """MistBot, aimed at the garrison rather than away from it (issue #18).

    MistBot's lead target picks the town with the *fewest* troops nearby
    first, on the theory that a lead only survives if the Empire cannot walk
    a relief column into it. Against a human Empire that never breaks up its
    army, that rule always points at the far edge of the map — the only
    place with few adjacent troops is wherever the Empire is not — so the
    "wins" it found there were all against towns worth nothing: three human
    games saw six, four and one uncontested empty towns resolve for zero
    while the Empire's actual garrison went untouched (issue #18, games 1
    and 2).

    The third game showed the alternative works. The Empire reinforced Kirn
    from one troop to three, and MistBot's own rule cleared it a second time
    anyway, for a bigger prize at no extra cost: "a bigger garrison is a
    bigger prize, and clearing it by one costs the rebels no more than
    clearing a small one by one." So this bot leads with the richest
    garrison it can afford and uses fewest-troops-in-reach only to break a
    tie between equally rich targets, rather than as the deciding question.
    It does not stop attacking defended ground; it stops avoiding it.
    """

    def _lead_target(self, board: GameState, real: list[int]) -> str | None:
        budget = sum(board.hand[i].presence for i in real)
        best, best_key = None, None
        for town in board.unresolved:
            if town.troops <= 0:
                continue
            deficit = (board.troop_presence_in(town.id)
                       - board.card_presence_in(town.id) + 1)
            if deficit <= 0 or deficit > budget:
                continue
            # Richest garrison first — that is the score. Fewest troops in
            # reach only breaks a tie between two equally valuable targets.
            key = (-board.troop_presence_in(town.id),
                   _adjacent_troops(board, town),
                   town.id)
            if best_key is None or key < best_key:
                best, best_key = town.id, key
        return best


class MistForceInsurgency(Mist2Insurgency):
    """Mist2, playing Counterforce: attacks won towns and defends its own.

    With the rule off this bot is Mist2, card for card. With it on, every town
    the rebels do not hold is a target, at the cost the defence bonus sets;
    a town they do hold is worth cards only while Empire troops stand in it;
    and because the rebels can see every card, they close the last open town
    only when the final count is a win — which is worth 15 to 20 points of win
    rate against MonoForce on its own.
    """

    @staticmethod
    def _lead_cost(board: GameState, town) -> int:
        """Presence still needed here to win this town, or keep it."""
        bonus = _defense_bonus(board, town)
        if town.winner is Side.INSURGENCY:
            bonus = -bonus
        return board.troop_presence_in(town.id) + bonus - board.card_presence_in(town.id) + 1

    @staticmethod
    def _prize(board: GameState, town) -> int:
        """Points for winning here: the garrison, and the town if it is being taken."""
        value = (board.scenario.town_value[town.id]
                 if board.scenario.location_value and town.winner is not Side.INSURGENCY else 0)
        return board.troop_presence_in(town.id) + value

    def _resolution(self, board: GameState) -> str | None:
        if not board.scenario.counterforce:
            return super()._resolution(board)
        closing = len(board.unresolved) == 1
        best, best_key = None, None
        for town_id in legal_resolutions(board, Side.INSURGENCY):
            town = board.towns[town_id]
            if self._lead_cost(board, town) > 0:
                continue
            if closing and not town.resolved and not self._wins_by_closing(board, town_id):
                continue
            taking = town.winner is not Side.INSURGENCY
            key = (taking or board.scenario.defence_scores, self._prize(board, town), taking,
                   _adjacent_occupied(board, town), town_id)
            if best_key is None or key > best_key:
                best, best_key = town_id, key
        return best

    @staticmethod
    def _wins_by_closing(board: GameState, town_id: str) -> bool:
        """Settle the board exactly as the engine would and read the winner."""
        end = board.clone()
        resolve_town(end, town_id, Side.INSURGENCY)
        if board.scenario.final_settling:
            for town in [t for t in end.resolved if town_is_challenged(t)]:
                resolve_town(end, town.id, None)
        return winner(end) is Side.INSURGENCY

    def _lead_target(self, board: GameState, real: list[int]) -> str | None:
        if not board.scenario.counterforce:
            return super()._lead_target(board, real)
        budget = sum(board.hand[i].presence for i in real)
        best, best_key = None, None
        for town in board.towns.values():
            if town.winner is Side.INSURGENCY and town.troops == 0:
                continue
            if town.winner is None and town.troops == 0:
                continue  # open ground: _arrival_target's question
            cost = self._lead_cost(board, town)
            if cost <= 0 or cost > budget:
                continue
            key = (-self._prize(board, town), cost, _adjacent_troops(board, town), town.id)
            if best_key is None or key < best_key:
                best, best_key = town.id, key
        return best

    def _bluff_target(self, board: GameState) -> str:
        """The biggest garrison one more card makes look beaten, if there is one.

        The Empire counts cards, not presence, so a decoy on a pile level with
        its garrison costs the Empire a rescue or the town. Added 2026-12-26,
        found while testing whether to threaten two garrisons at once: that
        was worth nothing, and this took the bot from 46% to 75% against
        MonoForce and from 32% to 45% against the `cf4` Empire GPT.
        """
        if board.scenario.counterforce:
            level = [t for t in board.unresolved
                     if t.troops > 0 and GlobEmpire.worst_case(board, t) == board.troop_presence_in(t.id)]
            if level:
                return max(level, key=lambda t: (t.troops, t.id)).id
        return super()._bluff_target(board)


def _overage(state: GameState) -> int:
    """Troops across the whole board that their networks cannot feed."""
    return sum(
        max(0, troops_in(state, component) - ceiling(state, component))
        for component in empire_components(state)
    )


def _is_junction(state: GameState, component: set[str], town_id: str) -> bool:
    """Whether emptying this town would break its network in two."""
    rest = component - {town_id}
    if len(rest) <= 1:
        return False
    start = next(iter(rest))
    seen = {start}
    frontier = [start]
    while frontier:
        current = frontier.pop()
        for neighbor in state.towns[current].neighbors:
            if neighbor in rest and neighbor not in seen:
                seen.add(neighbor)
                frontier.append(neighbor)
    return seen != rest


def _production_distance(state: GameState) -> dict[str, int]:
    """Hops from each town to the nearest factory the Empire does not hold.

    Used only as a tie-break: when two expansions look equally good, take the
    one that walks toward a second production town.
    """
    targets = [
        t.id for t in state.towns.values()
        if town_production(state, t.id) > 0 and not empire_holds(state, t.id)
    ]
    distance = {tid: 0 for tid in targets}
    frontier = list(targets)
    while frontier:
        current = frontier.pop(0)
        for neighbor in state.towns[current].neighbors:
            if neighbor not in distance:
                distance[neighbor] = distance[current] + 1
                frontier.append(neighbor)
    return distance


def _adjacent_troops(state: GameState, town) -> int:
    """Troops standing in the towns next door, added up.

    Resolved towns count: an Empire garrison survives a town it won
    (Decision 3) and can march out of it like any other.
    """
    return sum(state.towns[n].troops for n in town.neighbors)


def _adjacent_occupied(state: GameState, town) -> int:
    """How many towns next door hold any troops at all.

    Deliberately a count of towns where `_adjacent_troops` is a sum of troops:
    one asks how many directions a threat can come from, the other how heavy
    it would be.
    """
    return sum(1 for n in town.neighbors if state.towns[n].troops > 0)


def _hops_to_troops(state: GameState) -> dict[str, int]:
    """Distance from every town to the nearest troops, by road."""
    distance = {tid: 0 for tid, t in state.towns.items() if t.troops > 0}
    frontier = list(distance)
    while frontier:
        current = frontier.pop(0)
        for neighbor in state.towns[current].neighbors:
            if neighbor not in distance:
                distance[neighbor] = distance[current] + 1
                frontier.append(neighbor)
    return distance


BOTS = {
    "random": (RandomEmpire, RandomInsurgency),
    "heuristic": (HeuristicEmpire, HeuristicInsurgency),
    "glob": (GlobEmpire, HeuristicInsurgency),
    "mist": (GlobEmpire, MistBot),
    "glob2": (Glob2Empire, HeuristicInsurgency),
    "mist2": (GlobEmpire, Mist2Insurgency),
}

EMPIRE_BOTS = {
    "random": RandomEmpire,
    "heuristic": HeuristicEmpire,
    "glob": GlobEmpire,
    "glob2": Glob2Empire,
    "monolith": ImperialMonolithBot,
    "monoloc": MonoLocEmpire,
    "monoodds": MonoOddsEmpire,
    "monoforce": MonoForceEmpire,
}

INSURGENCY_BOTS = {
    "random": RandomInsurgency,
    "heuristic": HeuristicInsurgency,
    "mist": MistBot,
    "mist2": Mist2Insurgency,
    "mistforce": MistForceInsurgency,
}
