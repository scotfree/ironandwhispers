"""Tests for the two bots that play their side the way it is played well.

GlobEmpire plays for its supply network; MistBot plays the geography of the
map. Both are pinned case by case below.

Each test names the rule it pins down. The rules themselves are in the class
docstring in `bots.py` and in the project notes; if one of these fails after a
change to the bot, one of those needs updating too.

Run with:  sim/.venv/bin/python -m pytest sim -q
"""

from __future__ import annotations

import random
from dataclasses import replace

from .bots import (
    Glob2Empire,
    GlobEmpire,
    HeuristicInsurgency,
    ImperialMonolithBot,
    Mist2Insurgency,
    MistBot,
    MistForceInsurgency,
    MonoForceEmpire,
    MonoLocEmpire,
    MonoOddsEmpire,
    pile_distribution,
    unseen_pool,
)
from .config import CardType, GameMap, Scenario, TownDef, Unit
from .engine import (
    Card,
    Side,
    apply_empire_turn,
    apply_insurgency_turn,
    ceiling,
    component_of,
    empire_components,
    new_game,
    play_game,
    town_is_uncontested,
    troops_in,
)
from .config import load_scenario

FOOT = Unit(id="foot", label="Foot", presence=1, movement=1, peek=1)
CARD_TYPES = {
    "influence0": CardType(id="influence0", label="Agent +0", presence=0),
    "influence1": CardType(id="influence1", label="Agent +1", presence=1),
}


def fan_map(supply: int = 10, producers: tuple[str, ...] = ("a",)) -> GameMap:
    """A star: `a` in the middle, b, c and d hanging off it.

    Everything the bot decides is about which *neighbour* to prefer, so one
    town with three choices is the smallest board that asks the question.
    """
    names = ("a", "b", "c", "d")
    towns = tuple(
        TownDef(id=n, label=n.upper(), x=i, y=0, supply=supply,
                production=1 if n in producers else 0)
        for i, n in enumerate(names)
    )
    return GameMap(id="fan", label="Fan", towns=towns,
                   edges=(("a", "b"), ("a", "c"), ("a", "d")))


def scenario(**overrides) -> Scenario:
    fields = dict(
        id="test", label="Test", map=fan_map(), unit=FOOT,
        card_types=CARD_TYPES, hand_size=2,
        deck={"influence1": 8, "influence0": 8},
        supply_per_troop=1, production_cost=1,
        empire_start={"a": 1}, first_player=Side.INSURGENCY,
        empire_wins_ties=True,
    )
    fields.update(overrides)
    return Scenario(**fields)


def board(**overrides):
    st = new_game(scenario(**overrides), random.Random(0))
    for town in st.towns.values():
        town.troops = 0
    st.to_move = Side.EMPIRE
    return st


def seed(st, town_id: str, count: int, presence: int = 1) -> None:
    """Put `count` face-down cards into a pile. The bot may not look at them."""
    for i in range(count):
        st.towns[town_id].pile.insert(
            0, Card(uid=1000 + i, type_id=f"presence{presence}", presence=presence)
        )


def turn(st, **kwargs):
    return GlobEmpire(random.Random(0), **kwargs).choose(st)


# ---------------------------------------------------------------------------
# Resolution: certain wins only
# ---------------------------------------------------------------------------

def test_a_pile_it_could_lose_to_is_left_alone():
    """Certainty is measured against the worst the pile could be, not the mean.

    Three face-down cards could be worth three, so two troops are not enough —
    even though the deck is half bluffs and two is the likelier value.
    """
    st = board()
    st.towns["a"].troops = 2
    seed(st, "a", 3)
    assert turn(st).resolve is None


def test_a_pile_it_cannot_lose_to_is_taken():
    st = board()
    st.towns["a"].troops = 3
    seed(st, "a", 3)
    assert turn(st).resolve == "a"


def test_a_tie_counts_as_certain_because_the_empire_wins_ties():
    st = board()
    st.towns["a"].troops = 2
    seed(st, "a", 2)
    assert turn(st).resolve == "a"


def test_a_card_it_has_already_seen_counts_at_its_real_value():
    """A look moves a card face up, so peeked cards sharpen the bound for free.

    Two face-down cards would need two troops. Turn one of them over and find a
    bluff, and one troop is now certain.
    """
    st = board()
    st.towns["a"].troops = 1
    seed(st, "a", 2)
    st.towns["a"].revealed.append(st.towns["a"].pile.pop(0))
    st.towns["a"].revealed[0] = Card(uid=9, type_id="influence0", presence=0)
    assert turn(st).resolve == "a"


def test_the_richest_certain_win_is_the_one_taken():
    st = board()
    for town_id, cards in (("b", 1), ("c", 3), ("d", 2)):
        st.towns[town_id].troops = 3
        seed(st, town_id, cards)
    assert turn(st).resolve == "c"


def test_an_empty_town_is_resolved_when_there_is_nothing_richer():
    """Worth no points, worth taking: it locks the ground and its supply."""
    st = board()
    st.towns["a"].troops = 1
    assert turn(st).resolve == "a"


def test_it_marches_out_of_the_town_it_just_resolved():
    """A certain win keeps its garrison (Decision 3), so the troops still exist.

    The other bots hold still where they are fighting because they cannot know
    how the fight went. This one has already checked, so the whole point of
    resolution-first — win the town, then keep moving — is available to it.
    """
    st = board()
    st.towns["a"].troops = 3
    seed(st, "a", 1)
    plan = turn(st)
    assert plan.resolve == "a"
    assert any(src == "a" for src, _, _ in plan.moves)
    apply_empire_turn(st, plan)  # and it is a legal turn


# ---------------------------------------------------------------------------
# Expansion: the wave
# ---------------------------------------------------------------------------

def test_it_expands_into_several_towns_at_once():
    """A three-card hand cannot contest three new towns in one reply."""
    st = board()
    st.towns["a"].troops = 4
    plan = turn(st)
    assert {dst for _, dst, _ in plan.moves} == {"b", "c", "d"}


def test_a_seeded_town_it_can_beat_is_preferred_to_an_empty_one():
    """The supply is identical and the presence is points it will collect."""
    st = board()
    st.towns["a"].troops = 3
    seed(st, "c", 2)
    plan = turn(st)
    sent = {dst: qty for _, dst, qty in plan.moves}
    assert sent["c"] == 2  # exactly enough to be certain of it, and no more
    assert sum(sent.values()) == 3  # the spare troop still expands somewhere


def test_a_town_it_cannot_be_certain_of_is_not_walked_into():
    st = board()
    st.towns["a"].troops = 2
    seed(st, "b", 5)
    assert all(dst != "b" for _, dst, _ in turn(st).moves)


def test_expansion_stops_at_the_ceiling():
    """Spreading out is only worth it while the network can still eat."""
    st = board(map=fan_map(supply=1))
    st.towns["a"].troops = 2
    plan = turn(st)
    apply_empire_turn(st, plan)
    for component in empire_components(st):
        assert troops_in(st, component) <= ceiling(st, component)


# ---------------------------------------------------------------------------
# Retreat and relief
# ---------------------------------------------------------------------------

def test_a_garrison_that_can_be_saved_is_reinforced():
    st = board()
    st.towns["b"].troops = 1
    st.towns["a"].troops = 8
    seed(st, "b", 6)
    plan = turn(st)
    assert ("a", "b", 5) in plan.moves


def test_a_garrison_that_cannot_be_saved_withdraws_entirely():
    """Half a relief column loses the whole column as well as the town."""
    st = board()
    st.towns["b"].troops = 1
    seed(st, "b", 6)
    plan = turn(st)
    assert ("b", "a", 1) in plan.moves


def test_being_behind_by_less_than_the_margin_is_not_a_retreat():
    """`worst_case` assumes every hidden card is the best in the deck, and most
    are not. Withdrawing from every pile that could beat you hands towns to
    bluffs."""
    st = board()
    st.towns["b"].troops = 3
    seed(st, "b", 5)
    assert all(src != "b" for src, _, _ in turn(st).moves)


# ---------------------------------------------------------------------------
# Production
# ---------------------------------------------------------------------------

def test_it_builds_past_the_ceiling_the_march_is_about_to_raise():
    """The network has no headroom until the troops move, and the troops move."""
    st = board(map=fan_map(supply=2))
    st.towns["a"].troops = 2
    plan = turn(st)
    assert plan.produce.get("a", 0) >= 1
    apply_empire_turn(st, plan)
    for component in empire_components(st):
        assert troops_in(st, component) <= ceiling(st, component)


# ---------------------------------------------------------------------------
# Whole games
# ---------------------------------------------------------------------------

def test_it_plays_legal_games_on_the_real_scenario():
    real = load_scenario("baseline")
    for s in range(20):
        rng = random.Random(s)
        st = play_game(real, GlobEmpire(rng), HeuristicInsurgency(rng), rng)
        assert st.game_over
        for town in st.towns.values():
            assert town.resolved or town_is_uncontested(town)


def test_it_beats_the_heuristic_insurgency_more_often_than_not():
    """The reason the bot exists. The old heuristic Empire wins about 0.5%."""
    real = load_scenario("baseline")
    wins = 0
    for s in range(100):
        rng = random.Random(s)
        st = play_game(real, GlobEmpire(rng), HeuristicInsurgency(rng), rng)
        wins += st.scores[Side.EMPIRE] > st.scores[Side.INSURGENCY]
    assert wins > 50


# ---------------------------------------------------------------------------
# Glob2Empire: isolated garrisons get a much tighter leash (issue #18)
#
# These use a line (a-b-c-d) rather than the fan: the fan's hub touches every
# leaf, so an occupied leaf is never disconnected from an occupied hub. A
# line lets a garrison at "d" be a genuinely separate component from one at
# "a" whenever "b" and "c" stand empty between them.
# ---------------------------------------------------------------------------

def glob2_turn(st, **kwargs):
    return Glob2Empire(random.Random(0), **kwargs).choose(st)


def test_glob2_withdraws_an_isolated_garrison_the_base_bot_leaves_standing():
    """A deficit of 1 is well inside GlobEmpire's margin of 5, but there is
    nobody next to an outpost to send it help — so Glob2 reacts at once."""
    st = board(map=line_map())
    st.towns["a"].troops = 6  # the main army: the home component
    st.towns["d"].troops = 1  # a lone outpost, unreachable from "a" in one hop
    seed(st, "d", 2)  # worst_case 2, deficit 1

    base_plan = turn(st, retreat_margin=5)
    assert all(src != "d" for src, _, _ in base_plan.moves)

    plan = glob2_turn(st, retreat_margin=5)
    assert ("d", "c", 1) in plan.moves


def test_glob2_reinforces_an_isolated_garrison_the_base_bot_ignores():
    """The outpost has a small ally next door that can save it — Glob2 sends
    the help; GlobEmpire never notices the trouble at deficit 1."""
    st = board(map=line_map())
    st.towns["a"].troops = 6  # home
    st.towns["c"].troops = 3  # a small, separate garrison next to "d"
    st.towns["d"].troops = 1
    seed(st, "d", 2)  # worst_case 2, deficit 1

    base_plan = turn(st, retreat_margin=5)
    assert all(dst != "d" or src != "c" for src, dst, _ in base_plan.moves)

    plan = glob2_turn(st, retreat_margin=5)
    assert ("c", "d", 1) in plan.moves


def test_glob2_still_tolerates_a_bluff_sized_threat_inside_the_main_army():
    """One component, one army: the isolated margin never applies, and Glob2
    matches the base bot exactly."""
    st = board()
    st.towns["b"].troops = 3
    seed(st, "b", 5)  # deficit 2, well under either margin
    assert all(src != "b" for src, _, _ in glob2_turn(st).moves)


# ---------------------------------------------------------------------------
# MistBot: the Insurgency that plays the map
#
# Each test names one rule from the class docstring in bots.py. The bot takes
# an rng and never uses it, so every case below is exact rather than
# statistical — a different answer here is a different bot, not a seed.
# ---------------------------------------------------------------------------

def line_map(supply: int = 10, producers: tuple[str, ...] = ()) -> GameMap:
    """Four towns in a row: a—b—c—d.

    The fan asks which neighbour; a line asks how far, which is the question
    the rebel bot is built around — how much of the Empire can reach a town in
    one move, and how much of it can reach the town next door.
    """
    names = ("a", "b", "c", "d")
    towns = tuple(
        TownDef(id=n, label=n.upper(), x=i, y=0, supply=supply,
                production=1 if n in producers else 0)
        for i, n in enumerate(names)
    )
    return GameMap(id="line", label="Line", towns=towns,
                   edges=(("a", "b"), ("b", "c"), ("c", "d")))


def rebel_board(hand: tuple[int, ...] = (1, 1, 1), **overrides):
    """An empty board with the Insurgency to move and a hand of given values."""
    st = new_game(scenario(**overrides), random.Random(0))
    for town in st.towns.values():
        town.troops = 0
    st.to_move = Side.INSURGENCY
    st.hand = [
        Card(uid=500 + i, type_id=f"presence{v}", presence=v)
        for i, v in enumerate(hand)
    ]
    return st


def mist(st):
    return MistBot(random.Random(0)).choose(st)


def placed_in(plan, town_id: str) -> list[int]:
    return plan.placements.get(town_id, [])


# -- resolution: everything already won -------------------------------------

def test_mist_cashes_a_town_it_has_already_beaten():
    st = rebel_board()
    st.towns["a"].troops = 1
    seed(st, "a", 2)
    assert mist(st).resolve == "a"


def test_mist_leaves_a_tie_alone_because_the_empire_wins_ties():
    """Two cards against two troops is a loss, not a win, so it is not cashed."""
    st = rebel_board()
    st.towns["a"].troops = 2
    seed(st, "a", 2)
    assert mist(st).resolve is None


def test_mist_takes_the_richest_win_first():
    """Only one resolution a turn, and the score is the garrison overcome."""
    st = rebel_board()
    for town_id, troops in (("b", 1), ("c", 3), ("d", 2)):
        st.towns[town_id].troops = troops
        seed(st, town_id, troops + 1)
    assert mist(st).resolve == "c"


def test_mist_breaks_a_score_tie_toward_the_busiest_neighbourhood():
    """Equal prizes, so take the one the Empire is likeliest to reinforce.

    B touches two occupied towns and C touches one, so B is the one that will
    not still be winnable next turn.
    """
    st = rebel_board(map=line_map())
    st.towns["a"].troops = 1
    for town_id in ("b", "c"):
        st.towns[town_id].troops = 1
        seed(st, town_id, 2)
    assert mist(st).resolve == "b"


def test_mist_cashes_an_empty_town_for_nothing():
    """Worth no points and worth taking: the Empire can never supply it again."""
    st = rebel_board()
    seed(st, "b", 1)
    assert mist(st).resolve == "b"


def test_mist_does_not_place_into_the_town_it_just_resolved():
    st = rebel_board()
    st.towns["a"].troops = 1
    seed(st, "a", 2)
    plan = mist(st)
    assert plan.resolve == "a"
    assert placed_in(plan, "a") == []


# -- taking the lead --------------------------------------------------------

def test_mist_clears_the_garrison_by_exactly_one_with_the_fewest_cards():
    """Two troops need three presence; a single 3 does it and two 1s are saved."""
    st = rebel_board(hand=(3, 1, 1))
    st.towns["a"].troops = 2
    plan = mist(st)
    assert placed_in(plan, "a") == [0]


def test_mist_prefers_the_garrison_with_the_fewest_troops_in_reach():
    """Equal garrisons; C has one troop next door and B has four."""
    st = rebel_board(hand=(1, 1), map=line_map())
    st.towns["a"].troops = 3
    st.towns["b"].troops = 1
    st.towns["c"].troops = 1
    plan = mist(st)
    assert placed_in(plan, "c") == [0, 1]
    assert placed_in(plan, "b") == []


def test_mist_leads_in_a_second_town_when_the_hand_stretches():
    st = rebel_board(hand=(1, 1, 1, 1), map=line_map())
    st.towns["b"].troops = 1
    st.towns["c"].troops = 1
    plan = mist(st)
    assert len(placed_in(plan, "b")) == 2
    assert len(placed_in(plan, "c")) == 2


def test_mist_does_not_half_commit_to_a_lead_it_cannot_afford():
    """Half a lead is a donation: the Empire scores every card in a town it wins."""
    st = rebel_board(hand=(1, 1))
    st.towns["a"].troops = 5
    plan = mist(st)
    assert placed_in(plan, "a") == []
    assert sum(len(ix) for ix in plan.placements.values()) == 2


# -- real cards with nothing to flip ----------------------------------------

def test_mist_seeds_an_empty_town_beside_a_garrison_that_can_spare_a_troop():
    """A lone troop marching out abandons its town, so it is not really a
    neighbour; two is the smallest garrison that can come and make a fight."""
    st = rebel_board(hand=(1,), map=line_map())
    st.towns["a"].troops = 3
    st.towns["c"].troops = 1
    plan = mist(st)
    assert placed_in(plan, "b") == [0]
    assert placed_in(plan, "d") == []


# -- bluffs -----------------------------------------------------------------

def test_mist_spreads_bluffs_one_empty_town_at_a_time():
    """A second bluff on the same town says nothing the first did not."""
    st = rebel_board(hand=(0, 0, 0))
    st.towns["a"].troops = 2
    plan = mist(st)
    assert placed_in(plan, "b") == [0]
    assert placed_in(plan, "c") == [1]
    assert placed_in(plan, "d") == [2]


def test_mist_never_bluffs_an_empty_town_no_troops_can_reach():
    """Nobody will ever walk into it, so the bluff has no audience."""
    st = rebel_board(hand=(0, 0), map=line_map())
    st.towns["a"].troops = 2
    plan = mist(st)
    assert placed_in(plan, "c") == []
    assert placed_in(plan, "d") == []


def test_mist_bluffs_the_closest_thing_to_a_tie_once_the_empty_towns_are_gone():
    """Every town is garrisoned, so there is no empty ground to seed.

    B is level with its garrison and the others are one or two clear, so B is
    the only pile a card can change the Empire's reading of.
    """
    st = rebel_board(hand=(0,), map=line_map())
    for town_id, troops in (("a", 2), ("b", 1), ("c", 2), ("d", 1)):
        st.towns[town_id].troops = troops
    seed(st, "b", 1)
    plan = mist(st)
    assert placed_in(plan, "b") == [0]


def test_mist_falls_back_to_the_nearest_town_when_nothing_is_in_reach():
    """Forced: the whole hand must go out (Decision 6) even with no audience."""
    st = rebel_board(hand=(0,), map=line_map())
    st.towns["a"].troops = 2
    st.towns["a"].resolved = True
    st.towns["b"].resolved = True
    plan = mist(st)
    assert placed_in(plan, "c") == [0]


# -- whole games ------------------------------------------------------------

def test_mist_places_its_entire_hand_every_turn():
    real = load_scenario("baseline")
    rng = random.Random(3)
    st = new_game(real, rng)
    bot = MistBot(rng)
    for _ in range(6):
        st.to_move = Side.INSURGENCY
        plan = bot.choose(st)
        placed = sorted(i for ix in plan.placements.values() for i in ix)
        assert placed == list(range(len(st.hand)))
        apply_insurgency_turn(st, plan)
        st.hand = [Card(uid=900, type_id="influence1", presence=1)
                   for _ in range(real.hand_size)]


def test_mist_plays_legal_games_on_the_real_scenario():
    real = load_scenario("baseline")
    for s in range(20):
        rng = random.Random(s)
        st = play_game(real, GlobEmpire(rng), MistBot(rng), rng)
        assert st.game_over
        for town in st.towns.values():
            assert town.resolved or town_is_uncontested(town)


def test_mist_beats_the_empire_bot_that_beats_the_heuristic_rebels():
    """The reason it exists. GlobEmpire takes about 64% against the heuristic
    Insurgency and should not manage that here."""
    real = load_scenario("baseline")
    wins = 0
    for s in range(50):
        rng = random.Random(s)
        st = play_game(real, GlobEmpire(rng), MistBot(rng), rng)
        wins += st.scores[Side.INSURGENCY] > st.scores[Side.EMPIRE]
    assert wins > 25


# ---------------------------------------------------------------------------
# Mist2Insurgency: lead with the richest garrison, not the safest one
# (issue #18)
# ---------------------------------------------------------------------------

def mist2(st):
    return Mist2Insurgency(random.Random(0)).choose(st)


def test_mist2_leads_the_richer_garrison_even_though_it_is_better_defended():
    """B is the bigger prize but sits next to a 5-troop garrison at A; D is
    poorer but has nothing next door. Neither hand affords A at all.

    MistBot picks D — fewer troops in reach. Mist2 picks B — the richer
    target — because clearing it by one costs the rebels no more than
    clearing D by one."""
    st = rebel_board(hand=(2, 2), map=line_map())
    st.towns["a"].troops = 5   # too expensive for either bot to consider
    st.towns["b"].troops = 3   # richer, and defended by A next door
    st.towns["d"].troops = 1   # poorer, and undefended

    base_plan = mist(st)
    assert placed_in(base_plan, "d") == [0]
    assert placed_in(base_plan, "b") == []

    plan = mist2(st)
    assert placed_in(plan, "b") == [0, 1]
    assert placed_in(plan, "d") == []


def test_mist2_still_breaks_a_tie_between_equally_rich_targets_by_safety():
    """Equal garrisons: the fewest-troops-in-reach tie-break survives,
    unchanged from MistBot, when richness alone cannot decide."""
    st = rebel_board(hand=(1, 1), map=line_map())
    st.towns["a"].troops = 3
    st.towns["b"].troops = 1
    st.towns["c"].troops = 1
    plan = mist2(st)
    assert placed_in(plan, "c") == [0, 1]
    assert placed_in(plan, "b") == []


def test_mist2_plays_legal_games_on_the_real_scenario():
    real = load_scenario("baseline")
    for s in range(20):
        rng = random.Random(s)
        st = play_game(real, GlobEmpire(rng), Mist2Insurgency(rng), rng)
        assert st.game_over
        for town in st.towns.values():
            assert town.resolved or town_is_uncontested(town)


def test_glob2_and_mist2_play_legal_games_together():
    real = load_scenario("baseline")
    for s in range(20):
        rng = random.Random(s)
        st = play_game(real, Glob2Empire(rng), Mist2Insurgency(rng), rng)
        assert st.game_over
        for town in st.towns.values():
            assert town.resolved or town_is_uncontested(town)


# ---------------------------------------------------------------------------
# ImperialMonolithBot: one army, never beaten where it stands
# ---------------------------------------------------------------------------

def monolith_turn(st, **kwargs):
    return ImperialMonolithBot(random.Random(0), **kwargs).choose(st)


def won_by(st, town_id: str, side: Side) -> None:
    st.towns[town_id].resolved = True
    st.towns[town_id].winner = side


def test_monolith_pulls_back_a_single_troop_glob2_leaves_in_front_of_a_pile():
    """Table 975612 in miniature: one troop beside the army, a pile that could
    beat it by two. Inside Glob2's main-army margin, so Glob2 holds and pays."""
    st = board()
    st.towns["a"].troops = 4
    st.towns["b"].troops = 1
    seed(st, "b", 3)

    assert all(src != "b" for src, _, _ in glob2_turn(st).moves)
    assert ("b", "a", 1) in monolith_turn(st).moves


def test_the_army_walks_onto_the_richest_pile_it_is_certain_to_beat():
    """And leaves one troop behind on the ground it has already won."""
    st = board()
    st.towns["a"].troops = 5
    won_by(st, "a", Side.EMPIRE)
    seed(st, "b", 2)
    seed(st, "c", 4)      # the richest the four marching troops can be sure of
    seed(st, "d", 6)      # richer, but it could beat them

    assert ("a", "c", 4) in monolith_turn(st).moves


def test_a_factory_does_not_build_onto_a_pile_it_could_lose_to():
    st = board(map=fan_map(producers=("b",)))
    st.towns["a"].troops = 3
    st.towns["b"].troops = 1
    seed(st, "b", 3)

    plan = monolith_turn(st)
    assert "b" not in plan.produce
    assert ("b", "a", 1) in plan.moves


def test_with_nowhere_safe_a_troop_falls_back_onto_ground_the_rebels_won():
    """Rebel-won ground feeds nothing, but nothing can beat a troop standing on it."""
    st = board()
    st.towns["c"].troops = 2      # the army, elsewhere
    st.towns["b"].troops = 1
    seed(st, "b", 3)
    won_by(st, "a", Side.INSURGENCY)   # b's only neighbour

    assert ("b", "a", 1) in monolith_turn(st).moves


def test_monolith_plays_whole_games_legally():
    scenario_ = load_scenario("baseline")
    for seed_ in range(10):
        for rebels in (Mist2Insurgency, HeuristicInsurgency):
            state = play_game(scenario_, ImperialMonolithBot(),
                              rebels(random.Random(seed_)), random.Random(seed_))
            assert state.game_over


# ---------------------------------------------------------------------------
# MonoLocEmpire: the Monolith, playing for ground
# ---------------------------------------------------------------------------

def monoloc_turn(st, **kwargs):
    return MonoLocEmpire(random.Random(0), **kwargs).choose(st)


def line_map(supply: dict[str, int] | None = None) -> GameMap:
    """a - b - c - d in a row: the smallest board where a walk has a middle."""
    names = ("a", "b", "c", "d")
    supply = supply or {}
    towns = tuple(
        TownDef(id=n, label=n.upper(), x=i, y=0, supply=supply.get(n, 10), production=0)
        for i, n in enumerate(names)
    )
    return GameMap(id="line", label="Line", towns=towns,
                   edges=(("a", "b"), ("b", "c"), ("c", "d")))


def test_monoloc_sends_a_picket_from_won_ground_to_claim_a_location():
    """Table 984830's trail: the last troop on a won town steps on to open
    ground, so there is something to resolve next turn. The Monolith keeps
    its picket where it is."""
    st = board()
    st.towns["a"].troops = 1
    won_by(st, "a", Side.EMPIRE)
    seed(st, "b", 1)      # one face-down card: a single troop at least ties it

    assert monolith_turn(st).moves == []
    assert ("a", "b", 1) in monoloc_turn(st).moves


def test_monoloc_claims_only_what_one_troop_can_certainly_hold():
    st = board()
    st.towns["a"].troops = 1
    won_by(st, "a", Side.EMPIRE)
    seed(st, "b", 2)      # could be two: one troop might lose it
    seed(st, "c", 1)

    moves = monoloc_turn(st).moves
    assert ("a", "c", 1) in moves
    assert all(dst != "b" for _, dst, _ in moves)


def test_monoloc_does_not_claim_by_starving_the_troops_it_leaves_behind():
    """Emptying a won town gives up its supply. Here that is most of what feeds
    the garrison next door, so the claim would put it over its ceiling."""
    st = board(map=line_map(supply={"a": 1, "b": 4, "c": 1, "d": 1}))
    st.towns["b"].troops = 1
    won_by(st, "b", Side.EMPIRE)
    st.towns["c"].troops = 2
    won_by(st, "c", Side.EMPIRE)
    won_by(st, "d", Side.INSURGENCY)   # so c has no claim of its own to make

    assert all(src != "b" for src, _, _ in monoloc_turn(st).moves)


def test_monoloc_walks_across_ground_the_rebels_won():
    """The Monolith will not cross a rebel-won town, so a ring of them shuts its
    army out of the board. They feed nothing, but they can be walked through."""
    st = board(map=line_map())
    st.towns["a"].troops = 3
    won_by(st, "a", Side.EMPIRE)
    won_by(st, "b", Side.INSURGENCY)
    seed(st, "d", 1)      # the only place left with anything in it

    assert monolith_turn(st).moves == []
    assert ("a", "b", 2) in monoloc_turn(st).moves


def test_monoloc_plays_whole_games_legally():
    for location_value in (True, False):
        scenario_ = load_scenario("baseline", location_value=location_value)
        for seed_ in range(10):
            for rebels in (Mist2Insurgency, MistBot, HeuristicInsurgency):
                state = play_game(scenario_, MonoLocEmpire(),
                                  rebels(random.Random(seed_)), random.Random(seed_))
                assert state.game_over


# ---------------------------------------------------------------------------
# MonoOdds: MonoLoc, judging a pile by the odds
# ---------------------------------------------------------------------------

def monoodds_turn(st, risk=0.25):
    return MonoOddsEmpire(random.Random(0), risk=risk).choose(st)


def test_pile_distribution_is_the_hypergeometric():
    """Brute force over every way to draw 3 cards from 4 ones and 3 zeros."""
    from itertools import combinations
    cards = [1] * 4 + [0] * 3
    counts = [0] * 4
    for hand in combinations(range(len(cards)), 3):
        counts[sum(cards[i] for i in hand)] += 1
    expected = [c / sum(counts) for c in counts]
    got = pile_distribution(((0, 3), (1, 4)), 3)
    assert len(got) == 4
    assert all(abs(a - b) < 1e-12 for a, b in zip(got, expected))


def test_the_unseen_pool_is_the_deck_less_what_is_face_up():
    st = board()
    st.towns["b"].revealed = [Card(uid=1, type_id="influence1", presence=1),
                              Card(uid=2, type_id="influence0", presence=0)]
    assert unseen_pool(st) == {1: 7, 0: 7}


def test_monoodds_stands_two_troops_on_a_three_card_pile():
    """The rebel GPT's stack: three face-down cards from a half-decoy deck are
    worth 3 about one time in nine. MonoLoc reads it as 3 and keeps away; at
    a 25% risk two troops are enough to stand there."""
    st = board()
    seed(st, "b", 3)
    assert MonoLocEmpire(random.Random(0)).worst_case(st, st.towns["b"]) == 3
    assert MonoOddsEmpire(random.Random(0), risk=0.25).worst_case(st, st.towns["b"]) == 2


def test_monoodds_at_no_risk_is_monolocs_bound():
    st = board()
    seed(st, "b", 3)
    assert MonoOddsEmpire(random.Random(0), risk=0.0).worst_case(st, st.towns["b"]) == 3


def test_monoodds_bound_cannot_exceed_the_cards_left_to_be_in_the_pile():
    """Only two +1 cards are unaccounted for, so three face-down cards are worth
    at most 2 even at no risk; the plain worst case still says 3."""
    st = board(deck={"influence1": 2, "influence0": 8})
    seed(st, "b", 3)
    assert MonoOddsEmpire(random.Random(0), risk=0.0).worst_case(st, st.towns["b"]) == 2


def test_monoodds_holds_still_where_it_gambles():
    """A resolution that is not certain is not applied to the plan, because the
    plan's copy of the board holds the real cards. Its garrison stays and
    nothing is built there."""
    st = board()
    st.towns["a"].troops = 2
    seed(st, "a", 3)            # likely a win at two troops, not a certain one
    seed(st, "b", 1)            # something to march at, to tempt it out
    t = monoodds_turn(st)
    assert t.resolve == "a"
    assert all(src != "a" for src, _, _ in t.moves)
    assert "a" not in t.produce


def test_monoodds_plays_whole_games_legally():
    for location_value in (True, False):
        scenario_ = load_scenario("baseline", location_value=location_value)
        for seed_ in range(10):
            for rebels in (Mist2Insurgency, MistBot, HeuristicInsurgency):
                for risk in (0.1, 0.4):
                    state = play_game(scenario_, MonoOddsEmpire(risk=risk),
                                      rebels(random.Random(seed_)), random.Random(seed_))
                    assert state.game_over


# Counterforce: MonoForce and MistForce
# ---------------------------------------------------------------------------

def test_the_counterforce_bots_play_exactly_as_before_without_the_rule():
    for location_value in (True, False):
        real = load_scenario("baseline", location_value=location_value)
        for seed_ in range(10):
            old = play_game(real, MonoLocEmpire(), Mist2Insurgency(), random.Random(seed_))
            new = play_game(real, MonoForceEmpire(), MistForceInsurgency(), random.Random(seed_))
            assert new.log == old.log


def test_the_counterforce_bots_play_whole_games_legally():
    for location_value in (True, False):
        real = load_scenario("baseline", location_value=location_value, counterforce=True)
        for seed_ in range(10):
            for empire in (MonoLocEmpire, MonoForceEmpire):
                for rebels in (Mist2Insurgency, MistForceInsurgency):
                    assert play_game(real, empire(), rebels(), random.Random(seed_)).game_over


def test_monoforce_marches_on_rebel_ground_it_can_certainly_retake():
    st = board(map=fan_map(supply=2), counterforce=True)
    won_by(st, "b", Side.INSURGENCY)
    st.towns["b"].revealed = [Card(uid=900, type_id="influence1", presence=1)]
    for town_id in "acd":      # nothing open to claim instead
        won_by(st, town_id, Side.EMPIRE)

    # One card and a bonus of 2: three troops tie it, and ties are the Empire's.
    # One stays behind to hold a, so it takes four to send three.
    st.towns["a"].troops = 4
    assert ("a", "b", 3) in MonoForceEmpire().choose(st).moves
    st.towns["a"].troops = 3
    assert all(dst != "b" for _, dst, _ in MonoForceEmpire().choose(st).moves)


def test_monoforce_holds_won_ground_the_bonus_still_covers():
    st = board(map=fan_map(supply=2), counterforce=True)
    for town_id in "acd":
        won_by(st, town_id, Side.EMPIRE)
    st.towns["a"].troops = 2
    st.towns["b"].troops = 1
    won_by(st, "b", Side.EMPIRE)
    seed(st, "b", 3)     # three at worst, against one troop and a bonus of 2
    assert all(src != "b" for src, _, _ in MonoForceEmpire().choose(st).moves)
    seed(st, "b", 6)     # nine at worst: more than building and marching can match
    plan = MonoForceEmpire().choose(st)
    assert any(src == "b" for src, _, _ in plan.moves)


def test_mistforce_pays_the_defence_bonus_to_take_a_town_back():
    st = rebel_board(hand=(1, 1, 1), counterforce=True, map=fan_map(supply=1))
    won_by(st, "b", Side.EMPIRE)
    st.towns["b"].troops = 1
    plan = MistForceInsurgency().choose(st)
    assert len(placed_in(plan, "b")) == 3, "one troop, a bonus of 1, and one to be ahead"
    assert not placed_in(Mist2Insurgency().choose(st), "b")


def test_mistforce_spends_a_decoy_where_it_makes_a_garrison_look_beaten():
    """The Empire counts cards: a pile level with its garrison plus one decoy is a threat."""
    st = rebel_board(hand=(0,), counterforce=True)
    st.towns["c"].troops = 2
    seed(st, "c", 2, presence=0)
    st.towns["a"].troops = 1
    seed(st, "a", 1, presence=0)
    assert placed_in(MistForceInsurgency().choose(st), "c"), "both are level; c is the bigger garrison"
    st.scenario = replace(st.scenario, counterforce=False)
    assert MistForceInsurgency().choose(st).placements == Mist2Insurgency().choose(st).placements


def test_mistforce_does_not_close_the_last_open_town_when_that_loses():
    st = rebel_board(hand=(1, 1, 1), counterforce=True)
    for town_id in "acd":
        won_by(st, town_id, Side.EMPIRE)
    seed(st, "b", 2)
    st.scores[Side.EMPIRE] = 5
    assert MistForceInsurgency().choose(st).resolve is None
    st.scores[Side.INSURGENCY] = 6
    assert MistForceInsurgency().choose(st).resolve == "b"


# ---------------------------------------------------------------------------
# Two faults the rebel GPT farmed under Counterforce (2026-12-25). Both are
# older than Counterforce and are tested with it off.
# ---------------------------------------------------------------------------

def _grid_board(**overrides):
    st = new_game(load_scenario("baseline", **overrides), random.Random(0))
    for town in st.towns.values():
        town.troops = 0
    st.to_move = Side.EMPIRE
    return st


def _settled(st, winner=Side.INSURGENCY, but=()):
    for town in st.towns.values():
        if town.id not in but:
            town.resolved, town.winner = True, winner


def test_no_troop_is_raised_in_an_empty_factory_beside_an_army_that_is_starving():
    st = _grid_board()
    _settled(st, Side.EMPIRE)
    st.towns["harrow"].troops = 1
    st.towns["kirn"].troops = 5
    # Everlan is empty and would feed two on its own, but it joins Harrow
    after = st.clone()
    assert "everlan" not in GlobEmpire(random.Random(0))._production(st, after)
    assert after.towns["everlan"].troops == 0


def test_an_empty_factory_standing_alone_still_builds():
    st = _grid_board()
    _settled(st, Side.EMPIRE)
    st.towns["larrow"].troops = 1
    assert GlobEmpire(random.Random(0))._production(st, st.clone()) == {"everlan": 1, "kirn": 1}


def test_monoloc_walks_to_the_last_open_town_even_when_it_is_empty():
    st = _grid_board(location_value=True)
    _settled(st, Side.EMPIRE, but=("ashford",))
    st.towns["harrow"].troops = 6
    bots = {bot: bot(random.Random(0)) for bot in (MonoLocEmpire, ImperialMonolithBot)}
    kept = {}
    for bot, player in bots.items():
        at = st.clone()
        player._march_the_army(at, "harrow", lambda t: at.towns[t].troops, _mover(at))
        kept[bot] = at.towns["harrow"].troops
    # MonoLoc sets off, leaving its picket; the Monolith plays for captures
    assert kept == {MonoLocEmpire: 1, ImperialMonolithBot: 6}


def test_monoloc_closes_a_board_with_one_empty_town_left():
    st = _grid_board(location_value=True)
    _settled(st, Side.EMPIRE, but=("ashford",))
    st.towns["harrow"].troops = 3
    bot = MonoLocEmpire(random.Random(0))
    for _ in range(5):
        st.to_move = Side.EMPIRE
        apply_empire_turn(st, bot.choose(st))
    assert st.towns["ashford"].winner is Side.EMPIRE


def _mover(board):
    def commit(src, dst, quantity):
        board.towns[src].troops -= quantity
        board.towns[dst].troops += quantity
        return True
    return commit


def test_monoforce_makes_a_threatened_garrison_certain_rather_than_leave_it():
    """2026-12-26, table 1026027: a person reinforced Draymoor and Kirn where this
    bot walked out of both, and won 17-4."""
    from pathlib import Path
    from .replay import load
    log = Path(__file__).resolve().parent.parent / "logs" / "1026027.json"
    before = {d.round: d.before for d in load(log).decisions if d.side is Side.EMPIRE}
    for round_number, town_id in ((2, "draymoor"), (3, "kirn")):
        st = before[round_number]
        bot = MonoForceEmpire()
        assert st.towns[town_id].troops < bot.worst_case(st, st.towns[town_id])
        plan = bot.choose(st)
        apply_empire_turn(st, plan)
        town = st.towns[town_id]
        assert town.troops >= bot.worst_case(st, town)


def test_monoforce_still_leaves_what_it_cannot_make_certain():
    st = board(map=fan_map(supply=2, producers=()), counterforce=True)
    st.towns["a"].troops = 2
    st.towns["b"].troops = 1
    seed(st, "b", 5)
    plan = MonoForceEmpire(random.Random(0)).choose(st)
    assert ("b", "a", 1) in plan.moves
