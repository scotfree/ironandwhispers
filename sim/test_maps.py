"""The grid map format (2026-12-05).

A map is a rectangle of location keys, and two locations connect when their
cells share a side. There is no edge list to get wrong — which is the point,
since on the table a map is cards laid edge to edge — so these tests pin the
derivation and the refusals instead. tests/test_maps.php mirrors them.
"""

from __future__ import annotations

import json
import random

import pytest

from .bots import EMPIRE_BOTS, INSURGENCY_BOTS
from .config import MAPS_DIR, grid_layout, load_map, load_scenario
from .engine import play_game, town_is_uncontested

# grid12's hand-written edge list, as it stood before the grid format. The
# derived list must equal it exactly, order included.
GRID12_EDGES = [
    ("ashford", "belmar"), ("belmar", "coldwater"), ("draymoor", "everlan"),
    ("everlan", "fenn"), ("gallow", "harrow"), ("harrow", "ilmen"),
    ("joss", "kirn"), ("kirn", "larrow"), ("ashford", "draymoor"),
    ("draymoor", "gallow"), ("gallow", "joss"), ("belmar", "everlan"),
    ("everlan", "harrow"), ("harrow", "kirn"), ("coldwater", "fenn"),
    ("fenn", "ilmen"), ("ilmen", "larrow"),
]


def test_grid12_derives_exactly_the_roads_it_used_to_list():
    assert list(load_map("grid12").edges) == GRID12_EDGES


def test_towns_come_out_in_reading_order_with_their_cell_as_position():
    towns = load_map("grid12").towns
    assert [t.id for t in towns][:3] == ["ashford", "belmar", "coldwater"]
    assert (towns[4].id, towns[4].x, towns[4].y) == ("everlan", 1, 1)


def test_only_sides_connect_not_corners():
    _, edges = grid_layout("t", [["A", "B"], ["C", "D"]], {"A", "B", "C", "D"})
    assert ("A", "D") not in edges and ("B", "C") not in edges
    assert len(edges) == 4


def test_an_empty_cell_breaks_the_connection_across_it():
    _, edges = grid_layout("t", [["A", "-", "B"], ["C", "D", "E"]], set("ABCDE"))
    assert ("A", "B") not in edges
    assert ("A", "C") in edges and ("B", "E") in edges


def test_keys_are_strings_not_characters():
    keys = {"AA", "AB"}
    positions, edges = grid_layout("t", [["AA", "AB"]], keys)
    assert positions == {"AA": (0, 0), "AB": (1, 0)}
    assert edges == [("AA", "AB")]


@pytest.mark.parametrize("grid, keys, message", [
    ([["A", "B"], ["C"]], {"A", "B", "C"}, "differ in length"),
    ([["A", "A"]], {"A"}, "appears twice"),
    ([["A", "Z"]], {"A"}, "undefined location"),
    ([["A"]], {"A", "B"}, "not on the grid"),
    ([["A", "-", "B"]], {"A", "B"}, "not connected"),
])
def test_a_malformed_grid_is_refused(grid, keys, message):
    with pytest.raises(ValueError, match=message):
        grid_layout("t", grid, keys)


@pytest.mark.parametrize("path", sorted(MAPS_DIR.glob("*.json")))
def test_every_shipped_map_loads(path):
    game_map = load_map(path.stem)
    assert len(game_map.towns) == len(json.loads(path.read_text())["towns"])


# -- Two Valleys ---------------------------------------------------------------

def test_two_valleys_is_two_halves_joined_only_through_ferrygate():
    game_map = load_map("twovalleys")
    assert len(game_map.towns) == 12
    neighbors = {t.id: set() for t in game_map.towns}
    for a, b in game_map.edges:
        neighbors[a].add(b)
        neighbors[b].add(a)
    assert neighbors["ferrygate"] == {"dunmarrow", "ironwick"}

    # Take Ferrygate out and nothing in the west reaches the east.
    seen, frontier = {"aldmere"}, ["aldmere"]
    while frontier:
        for n in neighbors[frontier.pop()] - {"ferrygate"}:
            if n not in seen:
                seen.add(n)
                frontier.append(n)
    assert seen == {"aldmere", "brindle", "cresswold", "dunmarrow", "ebbing", "lowfold"}


def test_two_valleys_has_one_producer_in_each_valley():
    producers = {t.id for t in load_map("twovalleys").towns if t.production > 0}
    assert producers == {"dunmarrow", "ironwick"}


def test_the_two_valleys_garrison_starts_exactly_at_its_ceiling():
    # As baseline's Everlan and Belmar do: one more starting troop would starve.
    scenario = load_scenario("twovalleys")
    supply = {t.id: t.supply for t in scenario.map.towns}
    troops = sum(scenario.empire_start.values())
    assert sum(supply[t] for t in scenario.empire_start) // scenario.supply_per_troop == troops


def test_two_valleys_differs_from_baseline_only_in_its_map_and_garrison():
    base, valleys = load_scenario("baseline"), load_scenario("twovalleys")
    for field in ("unit", "hand_size", "deck", "supply_per_troop", "production_cost",
                  "first_player", "empire_wins_ties", "location_value", "rebels_hold_cards"):
        assert getattr(base, field) == getattr(valleys, field), field


@pytest.mark.parametrize("empire, rebels", [("monoloc", "mist2"), ("monolith", "mist"), ("random", "random")])
def test_a_whole_game_plays_out_on_two_valleys(empire, rebels):
    rng = random.Random(3)
    state = play_game(load_scenario("twovalleys"), EMPIRE_BOTS[empire](rng),
                      INSURGENCY_BOTS[rebels](rng), rng)
    assert state.game_over
    for town in state.towns.values():
        assert town.resolved or town_is_uncontested(town)
