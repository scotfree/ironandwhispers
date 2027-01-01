"""Rules tests.

These are the executable half of the design doc: each test names the decision
it pins down. If a test here fails after a rules change, the doc needs updating
too — and vice versa.

Run with:  sim/.venv/bin/python -m pytest sim -q
"""

from __future__ import annotations

import random
from dataclasses import replace

import pytest

from .config import CardType, GameMap, Scenario, TownDef, Unit, load_scenario
from .engine import (
    Card,
    EmpireTurn,
    IllegalMove,
    InsurgencyTurn,
    Side,
    apply_empire_turn,
    attrition_plan,
    apply_insurgency_turn,
    ceiling,
    component_of,
    empire_components,
    empire_holds,
    empire_is_eliminated,
    headroom,
    legal_resolutions,
    production_capacity,
    production_sites,
    troops_in,
    new_game,
    prepare_turn,
    resolve_town,
    town_is_uncontested,
    level_on_points,
    winner,
)

INFANTRY = Unit(id="infantry", label="Imperial Infantry", presence=3, movement=1, peek=1)
CARD_TYPES = {
    "influence0": CardType(id="influence0", label="Agent +0", presence=0),
    "influence1": CardType(id="influence1", label="Agent +1", presence=1),
    "influence2": CardType(id="influence2", label="Agent +2", presence=2),
    "influence3": CardType(id="influence3", label="Agent +3", presence=3),
}


def line_map(n: int = 3, supply: int = 2, producers: tuple[str, ...] = ("a",)) -> GameMap:
    """A path graph: a-b-c-..., the simplest thing with real adjacency."""
    names = [chr(ord("a") + i) for i in range(n)]
    towns = tuple(
        TownDef(id=x, label=x.upper(), x=i, y=0, supply=supply,
                production=1 if x in producers else 0)
        for i, x in enumerate(names)
    )
    edges = tuple((names[i], names[i + 1]) for i in range(n - 1))
    return GameMap(id="line", label="Line", towns=towns, edges=edges)


def scenario(**overrides) -> Scenario:
    fields = dict(
        id="test", label="Test", map=line_map(), unit=INFANTRY,
        card_types=CARD_TYPES, hand_size=2,
        deck={"influence1": 4, "influence0": 4},
        supply_per_troop=1, production_cost=1,
        empire_start={"a": 1}, first_player=Side.INSURGENCY,
        empire_wins_ties=True,
    )
    fields.update(overrides)
    return Scenario(**fields)


def state(**overrides):
    return new_game(scenario(**overrides), random.Random(0))


def seed_pile(st, town_id: str, presence: int = 0, dummies: int = 0) -> None:
    """Put known cards into a pile, newest on top."""
    uid = 1000 + len(st.towns[town_id].pile)
    for _ in range(presence):
        st.towns[town_id].pile.insert(0, Card(uid=uid, type_id="influence1", presence=1))
        uid += 1
    for _ in range(dummies):
        st.towns[town_id].pile.insert(0, Card(uid=uid, type_id="influence0", presence=0))
        uid += 1


# ---------------------------------------------------------------------------
# Resolution and scoring
# ---------------------------------------------------------------------------

def test_empire_wins_and_scores_the_presence_it_captured():
    st = state()
    st.towns["a"].troops = 2          # presence 6
    seed_pile(st, "a", presence=4)   # presence 4
    assert resolve_town(st, "a", Side.EMPIRE) is Side.EMPIRE
    assert st.scores[Side.EMPIRE] == 4
    assert st.scores[Side.INSURGENCY] == 0


def test_insurgency_wins_and_scores_the_presence_it_overcame():
    st = state()
    st.towns["a"].troops = 2          # presence 6
    seed_pile(st, "a", presence=7)
    assert resolve_town(st, "a", Side.INSURGENCY) is Side.INSURGENCY
    assert st.scores[Side.INSURGENCY] == 6
    assert st.scores[Side.EMPIRE] == 0


def test_dummies_are_worth_nothing_so_a_bluff_pays_the_empire_nothing():
    """Decision: capture-only scoring. A phantom pile is worth zero."""
    st = state()
    st.towns["a"].troops = 3
    seed_pile(st, "a", dummies=9)
    assert resolve_town(st, "a", Side.EMPIRE) is Side.EMPIRE
    assert st.scores[Side.EMPIRE] == 0


def test_walkover_scores_nothing():
    st = state()
    st.towns["a"].troops = 5
    assert resolve_town(st, "a", Side.EMPIRE) is Side.EMPIRE
    assert st.scores[Side.EMPIRE] == 0


def test_location_value_is_off_unless_the_scenario_scores_it():
    """Issue #1: capture-only scoring stays the default; 0 reproduces today's game."""
    st = state()
    st.towns["a"].troops = 5
    resolve_town(st, "a", Side.EMPIRE)
    assert st.scores[Side.EMPIRE] == 0


def test_a_walkover_scores_the_location_when_locations_are_scored():
    """Issue #1: a town is worth its value to whoever wins it, even uncontested."""
    st = state(location_value=True)
    st.towns["a"].troops = 5
    resolve_town(st, "a", Side.EMPIRE)
    assert st.scores[Side.EMPIRE] == 1


def test_location_value_is_symmetric_and_adds_to_presence():
    """Issue #1: either side scores the same value, on top of what it captured."""
    st = state(location_value=True)
    st.towns["a"].troops = 2          # presence 6
    seed_pile(st, "a", presence=7)
    resolve_town(st, "a", Side.INSURGENCY)
    assert st.scores[Side.INSURGENCY] == 6 + 1

    st = state(location_value=True)
    st.towns["a"].troops = 2
    seed_pile(st, "a", presence=4)
    resolve_town(st, "a", Side.EMPIRE)
    assert st.scores[Side.EMPIRE] == 4 + 1


def test_location_value_comes_from_the_map_not_from_supply():
    """Issue #1: value and supply are separate fields, so they can differ."""
    rich = tuple(replace(t, value=3) if t.id == "b" else t for t in line_map(supply=2).towns)
    st = state(location_value=True, map=replace(line_map(supply=2), towns=rich))
    seed_pile(st, "b", presence=1)
    resolve_town(st, "b", Side.INSURGENCY)
    assert st.scores[Side.INSURGENCY] == 3


def _finished(**overrides):
    st = state(**overrides)
    st.game_over = True
    return st


def test_level_on_points_goes_to_more_locations_won():
    """Tie-breaker, step 1 (2026-10-09)."""
    st = _finished()
    st.towns["a"].resolved, st.towns["a"].winner = True, Side.INSURGENCY
    st.towns["b"].resolved, st.towns["b"].winner = True, Side.INSURGENCY
    st.towns["c"].resolved, st.towns["c"].winner = True, Side.EMPIRE
    st.towns["a"].troops = 0
    assert winner(st) is Side.INSURGENCY


def test_then_to_more_presence_on_the_board():
    """Tie-breaker, step 2: troops standing against agents left on the board."""
    st = _finished()
    st.towns["a"].resolved, st.towns["a"].winner = True, Side.INSURGENCY
    st.towns["b"].resolved, st.towns["b"].winner = True, Side.EMPIRE
    st.towns["a"].troops = 0
    st.towns["b"].troops = 1                      # presence 3
    st.towns["a"].revealed = [Card(uid=900 + i, type_id="influence1", presence=1) for i in range(4)]
    assert winner(st) is Side.INSURGENCY, "4 presence of agents beats 3 of troops"


def test_and_finally_to_the_empire():
    """Tie-breaker, step 3: Decision 7 again. There are no draws."""
    st = _finished()
    st.towns["a"].troops = 0
    assert winner(st) is Side.EMPIRE
    assert level_on_points(st)


def test_empire_wins_ties():
    """Decision 7."""
    st = state()
    st.towns["a"].troops = 2          # presence 6
    seed_pile(st, "a", presence=6)   # presence 6
    assert resolve_town(st, "a", Side.INSURGENCY) is Side.EMPIRE
    assert st.scores[Side.EMPIRE] == 6


def test_tiebreaker_is_configurable():
    st = state(empire_wins_ties=False)
    st.towns["a"].troops = 2
    seed_pile(st, "a", presence=6)
    assert resolve_town(st, "a", Side.EMPIRE) is Side.INSURGENCY


def test_resolved_towns_freeze_and_cannot_be_resolved_twice():
    st = state()
    st.towns["a"].troops = 1
    resolve_town(st, "a", Side.EMPIRE)
    assert st.towns["a"].resolved
    with pytest.raises(IllegalMove):
        resolve_town(st, "a", Side.EMPIRE)


def test_resolution_turns_the_whole_town_face_up():
    """Decision 9: what was in a town is public once it has been fought over."""
    st = state()
    st.towns["a"].troops = 0            # so the Insurgency takes it and the cards stay
    seed_pile(st, "a", presence=2, dummies=2)
    uids = {c.uid for c in st.towns["a"].pile}

    resolve_town(st, "a", Side.INSURGENCY)

    assert not st.towns["a"].pile, "nothing is left face down"
    assert {c.uid for c in st.towns["a"].revealed} == uids
    assert st.towns["a"].resolved_card_presence == 2, "and the total is on the record"


def test_the_empire_takes_the_cards_it_beats_off_the_board():
    st = state()
    st.towns["a"].troops = 2
    seed_pile(st, "a", presence=2, dummies=2)

    resolve_town(st, "a", Side.EMPIRE)

    assert st.towns["a"].card_count == 0, "captured cards leave"
    assert st.towns["a"].resolved_card_presence == 2, "but the record survives them"


# ---------------------------------------------------------------------------
# Presence requirement (Decision 5)
# ---------------------------------------------------------------------------

def test_empire_cannot_resolve_a_town_it_has_no_troops_in():
    st = state()
    st.to_move = Side.EMPIRE
    seed_pile(st, "c", presence=3)
    with pytest.raises(IllegalMove, match="no troops there"):
        apply_empire_turn(st, EmpireTurn(resolve="c"))


def test_insurgency_cannot_resolve_a_town_with_no_cards():
    st = state()
    st.hand = [Card(1, "influence0", 0)]
    st.towns["b"].troops = 2
    with pytest.raises(IllegalMove, match="no card presence there"):
        apply_insurgency_turn(
            st, InsurgencyTurn(placements={"a": [0]}, resolve="b")
        )


def test_insurgency_cannot_resolve_a_pile_of_nothing_but_decoys():
    """2026-12-05: a claim needs presence, not just cards. Against an empty
    garrison a decoy pile ties 0-0, and the Empire would take the town on a
    tie the rebels started."""
    st = state()
    st.hand = [Card(1, "influence0", 0)]
    seed_pile(st, "b", dummies=2)
    with pytest.raises(IllegalMove, match="no card presence there"):
        apply_insurgency_turn(st, InsurgencyTurn(placements={"a": [0]}, resolve="b"))


def test_one_real_card_under_the_decoys_makes_the_claim_legal():
    st = state()
    st.hand = [Card(1, "influence0", 0)]
    seed_pile(st, "b", presence=1, dummies=2)
    apply_insurgency_turn(st, InsurgencyTurn(placements={"a": [0]}, resolve="b"))
    assert st.towns["b"].winner is Side.INSURGENCY


def test_the_old_rule_survives_only_for_replays():
    """sim/replay.py turns the requirement off for games logged before it."""
    st = state(claim_needs_presence=False)
    st.hand = [Card(1, "influence0", 0)]
    seed_pile(st, "b", dummies=2)
    apply_insurgency_turn(st, InsurgencyTurn(placements={"a": [0]}, resolve="b"))
    assert st.towns["b"].winner is Side.EMPIRE


def test_the_end_of_game_sweep_leaves_a_decoy_pile_with_no_garrison_open():
    """Mirror of the declare rule: what could not be claimed is not claimed
    for anybody at the end either."""
    st = state()
    seed_pile(st, "b", dummies=2)
    assert town_is_uncontested(st.towns["b"])
    st.towns["c"].troops = 1
    seed_pile(st, "c", dummies=1)
    assert not town_is_uncontested(st.towns["c"]), "troops are presence"


def test_a_town_cannot_be_resolved_on_the_turn_it_was_seeded():
    """Decision 4: resolution happens first, against the board as it stands.

    Otherwise a turn is "place exactly enough, then cash out", with nothing the
    other side can do about it — the same snipe the Empire could make by
    marching in and resolving on arrival.
    """
    st = state()
    st.hand = [Card(1, "influence1", 1)]

    with pytest.raises(IllegalMove, match="no card presence there"):
        apply_insurgency_turn(st, InsurgencyTurn(placements={"b": [0]}, resolve="b"))


def test_the_empire_cannot_march_in_and_resolve_on_arrival():
    st = state()
    st.towns["a"].troops = 1
    seed_pile(st, "b", presence=1)
    st.to_move = Side.EMPIRE

    with pytest.raises(IllegalMove, match="no troops there"):
        apply_empire_turn(st, EmpireTurn(moves=[("a", "b", 1)], resolve="b"))


def test_what_was_standing_at_the_start_of_the_turn_may_be_resolved():
    st = state()
    st.towns["b"].troops = 1
    seed_pile(st, "b", presence=1)
    st.to_move = Side.EMPIRE

    apply_empire_turn(st, EmpireTurn(resolve="b"))
    assert st.towns["b"].resolved


def test_with_holding_the_rebels_may_place_part_of_the_hand_or_none():
    """Option 104: Decision 6 relaxed. Unplaced cards stay in hand."""
    st = state(rebels_hold_cards=True)
    prepare_turn(st)
    assert len(st.hand) == 2
    apply_insurgency_turn(st, InsurgencyTurn(placements={"b": [1]}))
    assert len(st.hand) == 1, "one placed, one held"

    st = state(rebels_hold_cards=True)
    prepare_turn(st)
    apply_insurgency_turn(st, InsurgencyTurn(placements={}))
    assert len(st.hand) == 2, "placing nothing is legal"


def test_with_holding_the_draw_is_constant_so_the_deck_stays_a_clock():
    """Option 104: draw hand_size every turn whatever was held."""
    st = state(rebels_hold_cards=True)
    prepare_turn(st)
    apply_insurgency_turn(st, InsurgencyTurn(placements={}))
    st.to_move = Side.INSURGENCY
    prepare_turn(st)
    assert len(st.hand) == 4, "two held, two more drawn"


def test_with_holding_the_game_ends_when_there_is_nothing_to_draw():
    """Option 104: held cards do not extend the game; they are never played."""
    st = state(rebels_hold_cards=True)
    turns = 0
    for _ in range(1000):             # a guard, not a limit the game should reach
        st.to_move = Side.INSURGENCY
        prepare_turn(st)
        if st.game_over:
            break
        apply_insurgency_turn(st, InsurgencyTurn(placements={}))
        turns += 1
    assert turns == st.scenario.turns
    assert st.stats["cards_unplayed"] == st.scenario.deck_size


def test_without_holding_a_partial_placement_is_still_illegal():
    st = state()
    prepare_turn(st)
    with pytest.raises(IllegalMove):
        apply_insurgency_turn(st, InsurgencyTurn(placements={"b": [0]}))


def test_entire_hand_must_be_placed():
    st = state()
    st.hand = [Card(1, "influence1", 1), Card(2, "influence0", 0)]
    with pytest.raises(IllegalMove, match="entire hand"):
        apply_insurgency_turn(st, InsurgencyTurn(placements={"a": [0]}))


def test_cards_cannot_be_placed_in_a_resolved_town():
    st = state()
    st.towns["a"].troops = 1
    resolve_town(st, "a", Side.EMPIRE)
    st.hand = [Card(1, "influence1", 1)]
    with pytest.raises(IllegalMove, match="resolved"):
        apply_insurgency_turn(st, InsurgencyTurn(placements={"a": [0]}))


def test_placed_cards_land_on_top_of_the_pile():
    """Decision 8: new cards go on top, so the Empire reads them first."""
    st = state()
    seed_pile(st, "a", dummies=2)
    st.hand = [Card(99, "influence1", 1)]
    apply_insurgency_turn(st, InsurgencyTurn(placements={"a": [0]}))
    assert st.towns["a"].pile[0].uid == 99


# ---------------------------------------------------------------------------
# Peeking (Decision 8)
# ---------------------------------------------------------------------------

def test_a_stationary_troop_reads_one_card_per_turn():
    st = state()
    st.towns["a"].troops = 1
    seed_pile(st, "a", presence=3)
    uids = [c.uid for c in st.towns["a"].pile]

    for expected_known in (1, 2, 3):
        st.to_move = Side.EMPIRE
        apply_empire_turn(st, EmpireTurn())
        assert len(st.towns["a"].revealed) == expected_known

    # The pile holds only what is still unknown, so it empties as it is read.
    assert [c.uid for c in st.towns["a"].revealed] == uids
    assert st.towns["a"].pile == []


def test_a_look_is_never_spent_on_a_card_already_face_up():
    """The point of setting cards aside: the pile holds only unknowns."""
    st = state()
    st.towns["a"].troops = 1
    seed_pile(st, "a", presence=2)

    for _ in range(4):
        st.to_move = Side.EMPIRE
        apply_empire_turn(st, EmpireTurn())

    # Two cards, read once each. The spare turns had nothing left to find, and
    # crucially did not re-read what was already known.
    assert len(st.towns["a"].revealed) == 2

    # A new card lands on top of an empty face-down pile and is read next turn.
    st.hand = [Card(99, "influence1", 1)]
    st.to_move = Side.INSURGENCY
    apply_insurgency_turn(st, InsurgencyTurn(placements={"a": [0]}))
    apply_empire_turn(st, EmpireTurn())
    assert 99 in {c.uid for c in st.towns["a"].revealed}


def test_revealed_cards_still_count_at_resolution():
    """Face up is not out of play: the town is worth its whole contents."""
    st = state()
    st.towns["a"].troops = 1
    seed_pile(st, "a", presence=4)
    st.to_move = Side.EMPIRE
    apply_empire_turn(st, EmpireTurn())
    assert len(st.towns["a"].revealed) == 1, "one card is face up"
    assert len(st.towns["a"].pile) == 3

    # 4 card presence against 3 troop presence. If the face-up card had stopped counting
    # it would be 3 against 3, and the Empire would take it on the tie.
    winner = resolve_town(st, "a", Side.INSURGENCY)
    assert st.towns["a"].resolved_card_presence == 4
    assert winner is Side.INSURGENCY


def test_peeks_stack_across_stationary_troops():
    st = state()
    st.towns["a"].troops = 3
    seed_pile(st, "a", presence=5)
    st.to_move = Side.EMPIRE
    apply_empire_turn(st, EmpireTurn())
    assert len(st.towns["a"].revealed) == 3
    assert len(st.towns["a"].pile) == 2


def test_a_troop_that_moved_does_not_peek():
    st = state()
    st.towns["a"].troops = 1
    seed_pile(st, "b", presence=3)
    st.to_move = Side.EMPIRE
    apply_empire_turn(st, EmpireTurn(moves=[("a", "b", 1)]))
    assert st.towns["b"].revealed == []

    # ...but it reads the pile from the following turn onward.
    st.to_move = Side.EMPIRE
    apply_empire_turn(st, EmpireTurn())
    assert len(st.towns["b"].revealed) == 1


def test_the_empire_reads_the_newest_card_first():
    st = state()
    st.towns["a"].troops = 1
    seed_pile(st, "a", dummies=3)
    st.hand = [Card(99, "influence1", 1)]
    apply_insurgency_turn(st, InsurgencyTurn(placements={"a": [0]}))
    apply_empire_turn(st, EmpireTurn())
    assert [c.uid for c in st.towns["a"].revealed] == [99]


# ---------------------------------------------------------------------------
# Supply, production and attrition (Decision 2)
# ---------------------------------------------------------------------------

def test_a_network_is_the_towns_the_empire_stands_in():
    st = state()
    st.towns["a"].troops = 1
    st.towns["b"].troops = 1
    assert empire_components(st) == [{"a", "b"}]

    # c is held but not adjacent to anything held, since b is empty.
    st.towns["b"].troops = 0
    st.towns["c"].troops = 1
    assert empire_components(st) == [{"a"}, {"c"}]


def test_a_resolved_town_still_carries_supply():
    """A town the Empire won and still garrisons is part of the network."""
    st = state()
    st.towns["a"].troops = 2
    st.towns["b"].troops = 1
    resolve_town(st, "a", Side.EMPIRE)

    assert st.towns["a"].troops == 2, "the winner keeps its troops"
    assert empire_components(st) == [{"a", "b"}]
    assert ceiling(st, {"a", "b"}) == 4


def test_the_ceiling_is_the_networks_supply():
    st = state()
    st.towns["a"].troops = 1
    st.towns["b"].troops = 1
    assert ceiling(st, component_of(st, "a")) == 4   # two towns at supply 2
    assert troops_in(st, component_of(st, "a")) == 2
    assert headroom(st, "a") == 2


def test_an_empty_town_is_nobodys_to_build_in():
    """Presence or ownership, not merely a factory on the map.

    Without this the Empire draws troops out of a production town it has never
    been near — a free second factory it never had to take.
    """
    st = state()
    st.towns["a"].troops = 0          # a produces, but nobody is standing there
    st.to_move = Side.EMPIRE

    assert production_sites(st) == []
    with pytest.raises(IllegalMove, match="does not hold it"):
        apply_empire_turn(st, EmpireTurn(produce={"a": 1}))


def test_a_town_the_empire_won_keeps_building_after_the_garrison_leaves():
    """Ownership outlasts the garrison.

    Requiring troops *on the spot* was a chicken-and-egg: an Empire that lost
    the last troop in a factory it had already taken could never raise another
    there, and the rest of the game played itself out for nothing.
    """
    st = state()
    st.towns["a"].troops = 2
    resolve_town(st, "a", Side.EMPIRE)     # taken, and the garrison stays
    st.towns["a"].troops = 0               # ...and later starves or marches off
    st.to_move = Side.EMPIRE

    assert production_sites(st) == ["a"], "the ground is still the Empire's"

    apply_empire_turn(st, EmpireTurn(produce={"a": 1}))
    assert st.towns["a"].troops == 1, "the Empire is back on the board"

    # b is held but produces nothing: production is a property of the town.
    st.towns["b"].troops = 1
    assert production_capacity(st, "b") == 0


def test_a_town_the_rebels_won_never_builds_again():
    """Denial is permanent (Decision 2), and is now the only way to stop a
    factory — which is what makes a production town worth taking."""
    st = state()
    st.towns["a"].troops = 0
    seed_pile(st, "a", presence=1)
    resolve_town(st, "a", Side.INSURGENCY)

    assert production_sites(st) == []
    assert production_capacity(st, "a") == 0

    st.towns["a"].troops = 2          # the Empire marches back in
    assert not empire_holds(st, "a"), "which does not undo it"
    assert production_sites(st) == []


def test_an_eliminated_empire_ends_the_game():
    """No troops and nothing that will build any: there is no game left."""
    st = state()
    st.towns["a"].troops = 0
    seed_pile(st, "a", presence=1)
    resolve_town(st, "a", Side.INSURGENCY)   # the only factory, gone for good
    st.to_move = Side.EMPIRE

    assert empire_is_eliminated(st)
    prepare_turn(st)

    assert st.game_over
    assert all(
        t.resolved or town_is_uncontested(t) for t in st.towns.values()
    ), "everything anybody committed to resolves at once"


def test_building_past_the_ceiling_is_allowed_and_warned_about():
    """Supply does not stop you raising troops; it decides how long they last.

    Blocking the build made the ceiling two rules at once — a cap on the army
    and a cap on the factory. It is only the first. With a turn of grace on
    attrition an overshoot is a stated risk: raise them now, and either find
    them supply before the end of your next turn or lose the excess.
    """
    st = state(map=line_map(supply=1))
    st.towns["a"].troops = 1
    st.to_move = Side.EMPIRE

    # One town at supply 1 supports exactly the troop already standing there.
    assert headroom(st, "a") == 0

    apply_empire_turn(st, EmpireTurn(produce={"a": 1}))

    assert st.towns["a"].troops == 2, "built anyway"
    assert st.towns["a"].starving == 1, "and immediately under notice"
    assert st.scores[Side.INSURGENCY] == 0, "nobody has starved yet"


def test_building_and_marching_out_to_supply_in_one_motion():
    """The point of allowing the overshoot: raise, then go and feed them."""
    st = state(map=line_map(supply=1))
    st.towns["a"].troops = 1
    st.to_move = Side.EMPIRE

    apply_empire_turn(st, EmpireTurn(produce={"a": 1}, moves=[("a", "b", 1)]))

    assert (st.towns["a"].troops, st.towns["b"].troops) == (1, 1)
    assert all(t.starving == 0 for t in st.towns.values()), (
        "occupying B brought its supply into the network, so nothing is short"
    )


def test_a_wider_network_supports_more_troops():
    st = state(map=line_map(supply=1))
    st.towns["a"].troops = 1
    st.towns["b"].troops = 1
    st.to_move = Side.EMPIRE

    assert headroom(st, "a") == 0
    st.towns["c"].troops = 1          # a third town, a third point of supply
    assert headroom(st, "a") == 0     # ...already spent on the troop holding it

    st.towns["c"].troops = 0
    st.towns["b"].troops = 2          # two towns, supply 2, three troops standing
    assert troops_in(st, component_of(st, "a")) == 3
    assert ceiling(st, component_of(st, "a")) == 2


def test_troops_a_network_cannot_supply_starve_and_score():
    """Cutting a supply line takes troops off the board, so it pays like a fight."""
    st = state(map=line_map(supply=1))
    st.towns["a"].troops = 3          # one town, supply 1, three troops
    st.to_move = Side.EMPIRE

    apply_empire_turn(st, EmpireTurn())

    assert st.towns["a"].troops == 3, "a turn of grace before anybody starves"
    assert st.towns["a"].starving == 2, "but the board says what is coming"
    assert st.scores[Side.INSURGENCY] == 0

    st.to_move = Side.EMPIRE
    apply_empire_turn(st, EmpireTurn())

    assert st.towns["a"].troops == 1, "starved down to what supply can hold"
    assert st.towns["a"].starving == 0, "and the warning is spent"
    assert st.scores[Side.INSURGENCY] == 2 * INFANTRY.presence, (
        "the Insurgency scores every Empire troop that leaves the board"
    )


def test_repairing_the_line_during_the_grace_turn_cancels_the_starve():
    """The warning is a forecast, not a reservation."""
    st = state(map=line_map(supply=2))
    st.towns["a"].troops = 3          # one town, supply 2, three troops
    st.to_move = Side.EMPIRE

    apply_empire_turn(st, EmpireTurn())
    assert st.towns["a"].starving == 1

    # March one out to occupy B, which brings its supply into the network and
    # lifts the ceiling over everybody's head.
    st.to_move = Side.EMPIRE
    apply_empire_turn(st, EmpireTurn(moves=[("a", "b", 1)]))

    assert sum(t.troops for t in st.towns.values()) == 3, "nobody starved"
    assert st.scores[Side.INSURGENCY] == 0
    assert all(t.starving == 0 for t in st.towns.values()), "and the warning is gone"


def test_troops_under_notice_still_starve_on_the_final_turn():
    """2026-10-06: resolving the last open town does not cut the Empire's turn
    short. The PHP once ended the game mid-turn and skipped this starvation."""
    st = state(map=line_map(supply=2))
    st.towns["a"].troops = 3          # one town, supply 2, three troops
    st.to_move = Side.EMPIRE
    apply_empire_turn(st, EmpireTurn())
    assert st.towns["a"].starving == 1

    resolve_town(st, "b", None)       # close everything but A
    resolve_town(st, "c", None)
    st.to_move = Side.EMPIRE
    apply_empire_turn(st, EmpireTurn(resolve="a"))

    assert not st.unresolved
    assert st.towns["a"].troops == 2, "the warned troop starved anyway"
    assert st.scores[Side.INSURGENCY] == st.scenario.unit.presence


def test_attrition_takes_the_empires_choice_first():
    st = state(map=line_map(supply=1))
    st.towns["a"].troops = 2
    st.towns["b"].troops = 2
    st.to_move = Side.EMPIRE

    # Four troops, two supply: two starve, and the Empire says where from. The
    # first turn is the warning, the second takes them.
    apply_empire_turn(st, EmpireTurn(disband={"b": 2}))
    st.to_move = Side.EMPIRE
    apply_empire_turn(st, EmpireTurn(disband={"b": 2}))

    assert st.towns["a"].troops == 2
    assert st.towns["b"].troops == 0


def test_equal_garrisons_starve_in_town_order_on_every_run():
    """Ties go by town id, as in Rules.php, not by Python's hash order."""
    st = state(map=line_map(supply=1))
    st.towns["a"].troops = 2
    st.towns["b"].troops = 2          # four troops, two supply: two starve

    assert attrition_plan(st, {}) == {"a": 2}


def _warned_line():
    """A line whose A-B army has been under notice for a turn: 4 troops, 2 supply."""
    st = state(map=line_map(supply=1))
    st.towns["a"].troops = 2
    st.towns["b"].troops = 2
    st.to_move = Side.EMPIRE
    apply_empire_turn(st, EmpireTurn())       # marked, not yet starved
    st.to_move = Side.EMPIRE
    return st


def test_a_person_must_choose_every_troop_a_starving_army_loses():
    for disband in ({}, {"a": 1}, {"a": 2, "b": 1}, {"c": 2}, {"a": 3}):
        st = _warned_line()
        with pytest.raises(IllegalMove):
            apply_empire_turn(st, EmpireTurn(disband=disband, choose_losses=True))


def test_a_starving_armys_losses_fall_where_the_person_put_them():
    st = _warned_line()
    apply_empire_turn(st, EmpireTurn(disband={"a": 1, "b": 1}, choose_losses=True))

    assert (st.towns["a"].troops, st.towns["b"].troops) == (1, 1)
    assert st.scores[Side.INSURGENCY] == 2 * INFANTRY.presence


def test_the_next_warning_is_not_capped_by_the_loss_just_chosen():
    """`disband` places this turn's loss and says nothing about next turn's."""
    st = state(map=line_map(supply=2))
    st.towns["b"].resolved = True             # rebel ground: it feeds nobody
    st.towns["b"].winner = Side.INSURGENCY
    st.towns["a"].troops = 3
    st.towns["b"].troops = 3                  # six troops, two supply
    st.to_move = Side.EMPIRE
    apply_empire_turn(st, EmpireTurn())
    assert sum(t.starving for t in st.towns.values()) == 4

    # Emptying A takes its supply with it, so the two left at B are both short.
    st.to_move = Side.EMPIRE
    apply_empire_turn(st, EmpireTurn(disband={"a": 3, "b": 1}, choose_losses=True))

    assert (st.towns["a"].troops, st.towns["b"].troops) == (0, 2)
    assert st.towns["b"].starving == 2, "both, not the one B gave up this turn"


def test_no_choice_is_needed_when_nothing_starves():
    st = state(map=line_map(supply=1))
    st.towns["a"].troops = 1
    st.to_move = Side.EMPIRE
    apply_empire_turn(st, EmpireTurn(choose_losses=True))

    st = state(map=line_map(supply=1))
    st.towns["a"].troops = 1
    st.to_move = Side.EMPIRE
    with pytest.raises(IllegalMove):
        apply_empire_turn(st, EmpireTurn(disband={"a": 1}, choose_losses=True))


def test_severing_a_line_halves_two_ceilings_rather_than_one():
    st = state(map=line_map(5, supply=1))
    for town_id in ("a", "b", "c", "d", "e"):
        st.towns[town_id].troops = 1

    assert ceiling(st, component_of(st, "a")) == 5

    # The Insurgency takes the middle town; the line falls into two.
    st.towns["c"].troops = 0
    assert sorted(empire_components(st), key=len) == [{"a", "b"}, {"d", "e"}]
    assert ceiling(st, component_of(st, "a")) == 2
    assert ceiling(st, component_of(st, "e")) == 2


# ---------------------------------------------------------------------------
# Resolution takes the loser's commitment (Decision 3)
# ---------------------------------------------------------------------------

def test_the_empire_keeps_its_troops_when_it_wins():
    st = state()
    st.towns["a"].troops = 2
    seed_pile(st, "a", presence=1)

    resolve_town(st, "a", Side.EMPIRE)

    assert st.towns["a"].troops == 2, "the winner's commitment stays on the board"
    assert st.towns["a"].card_count == 0, "the loser's is taken and scored"
    assert st.scores[Side.EMPIRE] == 1


def test_the_empire_loses_its_troops_when_it_loses():
    st = state()
    st.towns["a"].troops = 1
    seed_pile(st, "a", presence=5)

    resolve_town(st, "a", Side.INSURGENCY)

    assert st.towns["a"].troops == 0
    assert st.towns["a"].card_count == 5, "the winner's cards stay"
    assert st.scores[Side.INSURGENCY] == INFANTRY.presence


def test_movement_must_follow_an_edge():
    st = state()
    st.towns["a"].troops = 1
    st.to_move = Side.EMPIRE
    with pytest.raises(IllegalMove, match="not adjacent"):
        apply_empire_turn(st, EmpireTurn(moves=[("a", "c", 1)]))


def test_cannot_move_more_troops_than_are_present():
    st = state()
    st.towns["a"].troops = 1
    st.to_move = Side.EMPIRE
    with pytest.raises(IllegalMove, match="tried to move"):
        apply_empire_turn(st, EmpireTurn(moves=[("a", "b", 2)]))


def test_a_troop_that_arrives_this_turn_cannot_march_on():
    """Movement is simultaneous: everyone leaves, then everyone arrives.

    So a garrison of one reinforced from next door is still a garrison of one
    as far as this turn's departures are concerned. The client got this wrong
    and let a march be staged that the server then refused on commit.
    """
    st = state()
    st.towns["a"].troops = 1
    st.towns["b"].troops = 1
    st.to_move = Side.EMPIRE
    with pytest.raises(IllegalMove, match="tried to move"):
        apply_empire_turn(st, EmpireTurn(moves=[("a", "b", 1), ("b", "c", 2)]))


def test_a_troop_built_this_turn_may_march():
    """The other half of the same rule, and the reason it is not symmetric.

    Production is applied before movement, which is what lets the Empire raise
    troops and walk them out to the supply that will feed them in one motion.
    """
    st = state()
    st.towns["a"].troops = 1
    st.to_move = Side.EMPIRE
    apply_empire_turn(st, EmpireTurn(produce={"a": 1}, moves=[("a", "b", 2)]))
    assert st.towns["a"].troops == 0
    assert st.towns["b"].troops == 2


def test_resolved_towns_are_passable_terrain():
    """Resolved towns are pacified, not walls: troops move in and out freely."""
    st = state()
    resolve_town(st, "b", Side.EMPIRE)
    st.towns["a"].troops = 1
    st.to_move = Side.EMPIRE
    apply_empire_turn(st, EmpireTurn(moves=[("a", "b", 1)]))
    assert st.towns["b"].troops == 1


def test_movement_is_simultaneous():
    """Two garrisons can swap places in one turn."""
    st = state(map=line_map(2))
    st.towns["a"].troops = 1
    st.towns["b"].troops = 1
    st.to_move = Side.EMPIRE
    apply_empire_turn(st, EmpireTurn(moves=[("a", "b", 1), ("b", "a", 1)]))
    assert st.towns["a"].troops == 1 and st.towns["b"].troops == 1


# ---------------------------------------------------------------------------
# The clock (Decision 1)
# ---------------------------------------------------------------------------

def test_deck_exhaustion_ends_the_game_and_resolves_everything_at_once():
    st = state()
    st.deck = []
    st.hand = []
    prepare_turn(st)
    assert st.game_over
    assert all(t.resolved or town_is_uncontested(t) for t in st.towns.values())


def test_unresolved_towns_are_deferred_not_safe():
    """Refusing to resolve does not protect a town; it only cedes the timing."""
    st = state()
    st.towns["b"].troops = 2         # presence 6
    seed_pile(st, "b", presence=9)  # Insurgency would win this
    st.deck, st.hand = [], []
    prepare_turn(st)
    assert st.towns["b"].winner is Side.INSURGENCY
    assert st.scores[Side.INSURGENCY] == 6


def test_game_ends_when_every_town_is_resolved_even_with_deck_left():
    st = state()
    for town_id in st.towns:
        st.towns[town_id].resolved = True
    prepare_turn(st)
    assert st.game_over


def test_a_full_game_terminates_and_resolves_every_town():
    from .bots import HeuristicEmpire, HeuristicInsurgency
    from .engine import play_game

    real = load_scenario("baseline")
    for seed in range(20):
        rng = random.Random(seed)
        st = play_game(real, HeuristicEmpire(rng), HeuristicInsurgency(rng), rng)
        assert st.game_over
        assert all(t.resolved or town_is_uncontested(t) for t in st.towns.values())
        assert winner(st) in (Side.EMPIRE, Side.INSURGENCY)


def test_scoring_conserves_what_was_actually_committed():
    """Total points must equal the sum of losing-side commitments, nothing more."""
    from .bots import RandomEmpire, RandomInsurgency
    from .engine import play_game

    real = load_scenario("baseline")
    rng = random.Random(7)
    st = play_game(real, RandomEmpire(rng), RandomInsurgency(rng), rng)

    # The Empire scores only what it captures at a resolution, so its total is
    # exactly the presence it beat.
    captured = sum(
        town.resolved_card_presence for town in st.towns.values()
        if town.winner is Side.EMPIRE
    )
    assert st.scores[Side.EMPIRE] == captured

    # The Insurgency scores every Empire troop that left the board, which is the
    # troops it beat at resolutions plus any that starved when a line was cut.
    beaten = sum(
        town.resolved_troop_presence for town in st.towns.values()
        if town.winner is Side.INSURGENCY
    )
    assert st.scores[Side.INSURGENCY] >= beaten
    assert (st.scores[Side.INSURGENCY] - beaten) % st.scenario.unit.presence == 0, (
        "the excess is whole troops, starved"
    )


def test_a_town_the_rebels_take_never_supplies_the_empire_again():
    """The Insurgency cannot build a network, so its victories destroy one."""
    st = state(map=line_map(supply=2, producers=("a", "b")))
    st.towns["a"].troops = 1
    st.towns["b"].troops = 1
    assert ceiling(st, component_of(st, "a")) == 4

    # The rebels take b. The Empire may march back in — b is resolved, so it can
    # never be contested again — but it will never feed the Empire again either.
    st.towns["b"].troops = 0
    seed_pile(st, "b", presence=1)
    resolve_town(st, "b", Side.INSURGENCY)
    st.towns["b"].troops = 1

    assert component_of(st, "a") == {"a", "b"}, "still a road, still garrisoned"
    assert ceiling(st, component_of(st, "a")) == 2, "but b feeds nothing"


def test_a_town_the_rebels_take_never_builds_for_the_empire_again():
    st = state(map=line_map(supply=2, producers=("a", "b")))
    st.towns["b"].troops = 1
    assert production_capacity(st, "b") == 1

    seed_pile(st, "b", presence=5)
    resolve_town(st, "b", Side.INSURGENCY)
    st.towns["b"].troops = 1

    assert production_capacity(st, "b") == 0
    assert "b" not in production_sites(st)


# ---------------------------------------------------------------------------
# Counterforce (exploratory, 2026-12-13): a resolved town stays in play.
#
# Without it, every rule above holds exactly as written — the flag defaults
# to False and every guard below only relaxes with it on. A town never becomes
# unresolved again, it only switches hands, and only a switch scores. Three
# things change together: a town may be declared again after it has already
# been decided, the Insurgency may place into a town either side has already
# won (the Empire could already march into one), and a town that has changed
# hands once is dug in — its own supply value reinforces whoever currently
# holds it against the next challenge.
# ---------------------------------------------------------------------------

def test_without_counterforce_rebels_cannot_place_into_a_resolved_town():
    st = state()
    st.towns["a"].troops = 1
    resolve_town(st, "a", Side.EMPIRE)
    st.hand = [Card(1, "influence1", 1), Card(2, "influence1", 1)]
    with pytest.raises(IllegalMove, match="is resolved"):
        apply_insurgency_turn(st, InsurgencyTurn(placements={"a": [0], "b": [1]}))


def test_counterforce_lets_rebels_place_into_a_town_the_empire_already_won():
    st = state(counterforce=True)
    st.towns["a"].troops = 1
    resolve_town(st, "a", Side.EMPIRE)
    st.hand = [Card(1, "influence1", 1), Card(2, "influence1", 1)]
    apply_insurgency_turn(st, InsurgencyTurn(placements={"a": [0], "b": [1]}))
    assert st.towns["a"].card_count == 1


def test_counterforce_ends_the_game_when_the_last_open_town_is_resolved():
    """A town only switches hands, it never reopens, so the board still runs
    out. Nothing may be placed once the rebels close the last open town."""
    st = state(counterforce=True)
    for town_id in ("a", "b"):
        st.towns[town_id].troops = 1
        resolve_town(st, town_id, Side.EMPIRE)
    seed_pile(st, "c", presence=1)
    st.hand = [Card(1, "influence1", 1), Card(2, "influence1", 1)]
    with pytest.raises(IllegalMove, match="no unresolved towns"):
        apply_insurgency_turn(
            st.clone(), InsurgencyTurn(placements={"a": [0, 1]}, resolve="c"))
    apply_insurgency_turn(st, InsurgencyTurn(resolve="c"))
    prepare_turn(st)
    assert st.game_over


def test_counterforce_lets_a_resolved_town_be_declared_again():
    st = state(counterforce=True)
    st.towns["a"].troops = 1                      # presence 3, beats an empty pile
    resolve_town(st, "a", Side.EMPIRE)
    assert st.towns["a"].winner is Side.EMPIRE

    seed_pile(st, "a", presence=6)                 # clears 3 + the +2 defense bonus
    winner_now = resolve_town(st, "a", Side.INSURGENCY)
    assert winner_now is Side.INSURGENCY
    assert st.towns["a"].winner is Side.INSURGENCY


def test_counterforce_legal_resolutions_includes_a_resolved_town():
    st = state(counterforce=True)
    st.towns["a"].troops = 1
    resolve_town(st, "a", Side.EMPIRE)
    seed_pile(st, "a", presence=5)
    assert "a" in legal_resolutions(st, Side.INSURGENCY)

    st.towns["a"].troops = 0   # the garrison has since marched away
    assert "a" not in legal_resolutions(st, Side.EMPIRE), "no presence of its own there"


def test_counterforce_settles_a_standing_challenge_when_the_game_ends():
    st = state(counterforce=True)
    st.towns["a"].troops = 1
    resolve_town(st, "a", Side.EMPIRE)
    seed_pile(st, "a", presence=6)
    st.deck, st.hand = [], []
    prepare_turn(st)
    assert st.game_over
    assert st.towns["a"].winner is Side.INSURGENCY
    assert st.scores[Side.INSURGENCY] == 3


def test_counterforce_defense_bonus_makes_dug_in_ground_harder_to_retake():
    """Once a town has changed hands, its own supply value — a location
    property, not the network number that reads 0 once the rebels hold it —
    reinforces whoever currently holds it. Retaking dug-in ground costs more
    than taking the same spot cold."""
    st = state(counterforce=True, map=line_map(supply=2))
    st.towns["a"].troops = 1                       # presence 3
    resolve_town(st, "a", Side.EMPIRE)              # a is now Empire's, and dug in

    # The same 4 presence would beat an undefended garrison of 3 outright...
    fresh = state(counterforce=True, map=line_map(supply=2))
    fresh.towns["b"].troops = 1
    seed_pile(fresh, "b", presence=4)
    assert resolve_town(fresh, "b", Side.INSURGENCY) is Side.INSURGENCY

    # ...but against a's +2 defense bonus (3 + 2 = 5) it falls short.
    seed_pile(st, "a", presence=4)
    assert resolve_town(st, "a", Side.INSURGENCY) is Side.EMPIRE
    assert st.towns["a"].winner is Side.EMPIRE

    # 6 clears 3 + 2 and the town finally flips. The failed attempt's cards
    # were taken off the board, so this is a fresh commitment, not a top-up.
    seed_pile(st, "a", presence=6)
    assert resolve_town(st, "a", Side.INSURGENCY) is Side.INSURGENCY
    assert st.towns["a"].winner is Side.INSURGENCY


def test_counterforce_defense_bonus_is_fixed_not_cumulative():
    """Flipping a town more than once does not keep growing the bonus; it
    depends only on whether the town has ever been resolved before, not on
    how many times."""
    st = state(counterforce=True, map=line_map(supply=2))
    st.towns["a"].troops = 1
    resolve_town(st, "a", Side.EMPIRE)              # 1st: no bonus yet
    seed_pile(st, "a", presence=6)
    resolve_town(st, "a", Side.INSURGENCY)          # 2nd: +2 bonus, 6 clears 3+2
    assert st.towns["a"].winner is Side.INSURGENCY
    # The rebels' winning 6 presence stays on the board (Decision 3) as
    # their own stake defending the town now.

    # 9 clears 6 + the fixed +2 = 8. If the bonus had grown to +4 on this
    # second flip (cumulative with the first), 9 would fall short of 10.
    st.towns["a"].troops = 3                        # presence 9
    resolve_town(st, "a", Side.EMPIRE)              # 3rd: still +2, not +4
    assert st.towns["a"].winner is Side.EMPIRE


def test_counterforce_pays_in_full_every_time_a_town_switches():
    st = state(counterforce=True, location_value=True)
    value = st.scenario.town_value["a"]
    st.towns["a"].troops = 1
    resolve_town(st, "a", Side.EMPIRE)              # nothing captured
    assert st.scores[Side.EMPIRE] == value

    seed_pile(st, "a", presence=6)
    resolve_town(st, "a", Side.INSURGENCY)          # one troop, presence 3
    assert st.scores[Side.INSURGENCY] == 3 + value

    st.towns["a"].troops = 3
    resolve_town(st, "a", Side.EMPIRE)              # the rebels' 6
    assert st.scores[Side.EMPIRE] == value + 6 + value
    assert st.stats["empire_locations"] == 1 and st.stats["rebels_locations"] == 0


def test_counterforce_beating_off_a_challenge_scores_the_pieces_not_the_town():
    """A piece lost pays the other side however it is lost (2026-12-30), for either holder."""
    st = state(counterforce=True, location_value=True)
    st.towns["a"].troops = 1
    resolve_town(st, "a", Side.EMPIRE)
    before = dict(st.scores)
    seed_pile(st, "a", presence=2)
    resolve_town(st, "a", Side.INSURGENCY)          # whoever declares it
    assert st.scores[Side.EMPIRE] == before[Side.EMPIRE] + 2
    assert st.scores[Side.INSURGENCY] == before[Side.INSURGENCY]

    st = state(counterforce=True, location_value=True)
    seed_pile(st, "b", presence=2)
    resolve_town(st, "b", Side.INSURGENCY)
    before = dict(st.scores)
    st.towns["b"].troops = 1
    resolve_town(st, "b", Side.EMPIRE)              # 3 against 2 and the supply
    assert st.scores[Side.INSURGENCY] == before[Side.INSURGENCY] + st.scenario.unit.presence
    assert st.scores[Side.EMPIRE] == before[Side.EMPIRE]
    assert st.towns["b"].troops == 0


def test_counterforce_before_defence_scored_only_a_switch_paid():
    """The rule logs from before 2026-12-30 were played under."""
    st = state(counterforce=True, location_value=True, defence_scores=False)
    st.towns["a"].troops = 1
    resolve_town(st, "a", Side.EMPIRE)
    before = dict(st.scores)
    seed_pile(st, "a", presence=2)
    resolve_town(st, "a", Side.EMPIRE)
    assert st.scores == before
    assert st.towns["a"].card_count == 0 and st.towns["a"].troops == 1


def test_counterforce_a_holder_may_declare_only_against_a_challenge():
    st = state(counterforce=True)
    st.towns["a"].troops = 1
    resolve_town(st, "a", Side.EMPIRE)
    assert "a" not in legal_resolutions(st, Side.EMPIRE)
    seed_pile(st, "a", dummies=1)
    assert "a" in legal_resolutions(st, Side.EMPIRE)


def test_counterforce_games_terminate_and_keep_their_books():
    from .bots import (HeuristicEmpire, HeuristicInsurgency, Mist2Insurgency,
                       MonoLocEmpire)
    from .engine import play_game

    real = load_scenario("baseline", counterforce=True, location_value=True)
    for empire, rebels in ((HeuristicEmpire, HeuristicInsurgency),
                           (MonoLocEmpire, Mist2Insurgency)):
        for seed in range(20):
            rng = random.Random(seed)
            st = play_game(real, empire(rng), rebels(rng), rng)
            s = st.stats
            assert (s["empire_locations"] + s["rebels_locations"]
                    + s["open_locations"] == len(st.towns))
            assert s["rebels_score"] == (s["rebels_points_battle"]
                + s["rebels_points_starvation"] + s["rebels_points_locations"])


# ---------------------------------------------------------------------------
# final_settling off (exploratory, 2026-12-25): the end of the game pays nobody.
# ---------------------------------------------------------------------------

def _an_open_pile_and_a_challenge(**overrides):
    st = state(counterforce=True, location_value=True, **overrides)
    st.towns["a"].troops = 1
    resolve_town(st, "a", Side.EMPIRE)
    st.towns["a"].troops = 0
    seed_pile(st, "a", presence=5)
    seed_pile(st, "b", presence=1)
    st.deck.clear()
    st.hand.clear()
    st.to_move = Side.INSURGENCY
    before = dict(st.scores)
    prepare_turn(st)
    assert st.game_over
    return st, before


def test_final_settling_is_on_by_default():
    st, before = _an_open_pile_and_a_challenge()
    assert st.towns["a"].winner is Side.INSURGENCY
    assert st.towns["b"].winner is Side.INSURGENCY
    assert st.scores[Side.INSURGENCY] > before[Side.INSURGENCY]


def test_without_final_settling_the_end_scores_nothing_and_moves_nothing():
    st, before = _an_open_pile_and_a_challenge(final_settling=False)
    assert st.scores == before
    assert st.towns["a"].winner is Side.EMPIRE
    assert not st.towns["b"].resolved


def test_without_final_settling_strong_bots_play_legal_whole_games():
    from .bots import (MistForceInsurgency, Mist2Insurgency, MonoForceEmpire,
                       MonoLocEmpire)
    from .engine import play_game

    for cf in (False, True):
        real = load_scenario("baseline", counterforce=cf, location_value=True,
                             final_settling=False)
        for empire, rebels in ((MonoForceEmpire, MistForceInsurgency),
                               (MonoLocEmpire, Mist2Insurgency)):
            for seed in range(10):
                rng = random.Random(seed)
                st = play_game(real, empire(rng), rebels(rng), rng)
                assert st.game_over
                assert not any("(auto)" in line for line in st.log)
