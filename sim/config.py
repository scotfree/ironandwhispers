"""Loads the shared JSON config that both this simulator and the PHP read.

Nothing here is simulator-specific. If you change the shape of these files,
the PHP implementation has to change with them.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
MAPS_DIR = PROJECT_ROOT / "maps"
SCENARIOS_DIR = PROJECT_ROOT / "scenarios"


@dataclass(frozen=True)
class Unit:
    id: str
    label: str
    presence: int
    movement: int
    peek: int


@dataclass(frozen=True)
class CardType:
    id: str
    label: str
    presence: int


@dataclass(frozen=True)
class TownDef:
    id: str
    label: str
    x: float
    y: float

    # What this town contributes to the troop ceiling of whatever Empire
    # network it belongs to, and how much it can build there each turn. The two
    # are independent: a poor town can be a garrison depot, a rich one can be
    # unable to build anything.
    supply: int = 1
    production: int = 0

    # Points to whoever wins the town's resolution, when the scenario scores
    # locations at all. Separate from supply in the config so a rich-but-poor
    # town stays possible; the client shows the two as one number while they
    # agree.
    value: int = 1


@dataclass(frozen=True)
class GameMap:
    id: str
    label: str
    towns: tuple[TownDef, ...]
    edges: tuple[tuple[str, str], ...]

    @cached_property
    def neighbors(self) -> dict[str, tuple[str, ...]]:
        adjacency: dict[str, list[str]] = {t.id: [] for t in self.towns}
        for a, b in self.edges:
            adjacency[a].append(b)
            adjacency[b].append(a)
        return {tid: tuple(sorted(ns)) for tid, ns in adjacency.items()}

    @cached_property
    def town_ids(self) -> tuple[str, ...]:
        return tuple(t.id for t in self.towns)

    def distances_from(self, town_id: str) -> dict[str, int]:
        """Breadth-first hop counts, for map inspection and bot heuristics."""
        seen = {town_id: 0}
        frontier = [town_id]
        while frontier:
            nxt = []
            for current in frontier:
                for neighbor in self.neighbors[current]:
                    if neighbor not in seen:
                        seen[neighbor] = seen[current] + 1
                        nxt.append(neighbor)
            frontier = nxt
        return seen

    @cached_property
    def diameter(self) -> int:
        return max(
            max(self.distances_from(t).values()) for t in self.town_ids
        )

    @cached_property
    def average_degree(self) -> float:
        return 2 * len(self.edges) / len(self.towns)


@dataclass(frozen=True)
class Scenario:
    id: str
    label: str
    map: GameMap
    unit: Unit
    card_types: dict[str, CardType]
    hand_size: int
    deck: dict[str, int]

    # Supply pays for troops standing; production pays for raising them.
    supply_per_troop: int
    production_cost: int

    empire_start: dict[str, int]
    first_player: "Side"  # noqa: F821 - avoids a circular import at module load
    empire_wins_ties: bool

    # Whether winning a resolution also scores the town's value, on top of the
    # presence taken off the opponent. False is capture-only scoring, the game
    # as it was before issue #1 was unparked. On BGA, game option 103 overrides
    # it per table.
    location_value: bool = False

    # Whether the rebels may keep cards in hand rather than place them all
    # (Decision 6, relaxed — game option 104 on BGA). When they may, they draw
    # a constant `hand_size` every turn whatever they placed, so the deck stays
    # an exact clock, and the hand grows by whatever they hold. False is the
    # rule as it was: place the whole hand, refill to `hand_size`.
    rebels_hold_cards: bool = False

    # Whether the rebels need card presence above 0 to declare a resolution,
    # rather than merely cards (2026-12-05). Simulator only, like the old
    # consume_troops knob: the shipped game always requires it. False exists so
    # sim/replay.py can replay games logged before the rule, one of which
    # (table 984120) resolves a pile of decoys. The old rule is strictly looser,
    # so a game logged under the new one replays the same either way.
    claim_needs_presence: bool = True
    # Whether a resolved town can be fought over again (Counterforce,
    # exploratory, simulator only, not yet a game option). False: resolution is
    # permanent. True: either side may commit to a resolved town and declare
    # there again, the holder adding the town's supply to its side. The town
    # switches hands but never becomes unresolved, and only a switch scores
    # the town itself.
    counterforce: bool = False
    # Whether a holder who beats off an attack scores the presence it destroys
    # (Counterforce only). True is the rule since 2026-12-30: a piece lost pays
    # the other side however it is lost. False is the rule before, kept so the
    # games played under it still replay.
    defence_scores: bool = True
    # Whether the end of the game resolves what is still standing (Decision 1).
    # True is the real rule. False (exploratory, 2026-12-25, simulator only):
    # open towns stay open and standing challenges lapse, so only a resolution
    # declared during play scores. Decision 1's stalling worry is answered
    # differently: the deck still ends the game, and waiting earns nothing.
    final_settling: bool = True

    # Whether resolution spends the troops committed to it. True is the real
    # rule; False exists so the notebook can reproduce the experiment that
    # established why it has to be True. See Decision 3 in the design doc.

    # -- derived quantities, where the tuning pressure lives ---------------

    @property
    def deck_size(self) -> int:
        return sum(self.deck.values())

    @property
    def total_card_presence(self) -> int:
        return sum(
            quantity * self.card_types[type_id].presence
            for type_id, quantity in self.deck.items()
        )

    @property
    def max_card_presence(self) -> int:
        """The best card the deck can hold.

        An Empire that can see a pile's height but not its faces knows the pile
        is worth at most this much per card. That upper bound is what lets a bot
        tell a certain win from a likely one.
        """
        return max(
            (self.card_types[type_id].presence
             for type_id, quantity in self.deck.items() if quantity > 0),
            default=0,
        )

    @property
    def turns(self) -> int:
        """Insurgency turns before the deck runs dry."""
        return -(-self.deck_size // self.hand_size)     # the last hand may be a short one

    @property
    def starting_troops(self) -> int:
        return sum(self.empire_start.values())

    @cached_property
    def town_supply(self) -> dict[str, int]:
        return {t.id: t.supply for t in self.map.towns}

    @cached_property
    def town_production(self) -> dict[str, int]:
        return {t.id: t.production for t in self.map.towns}

    @cached_property
    def town_value(self) -> dict[str, int]:
        return {t.id: t.value for t in self.map.towns}

    @property
    def map_supply(self) -> int:
        """The whole map's supply, i.e. the largest army the board could hold."""
        return sum(t.supply for t in self.map.towns)

    @property
    def total_troop_presence(self) -> int:
        """The most force the Empire could ever have standing at once.

        Not a budget for the whole game the way it used to be: troops are no
        longer spent at resolution, they are limited by supply.
        """
        return (self.map_supply // self.supply_per_troop) * self.unit.presence

    @property
    def empire_premium(self) -> float:
        """Empire's total force as a multiple of the Insurgency's."""
        return self.total_troop_presence / self.total_card_presence

    def summary(self) -> str:
        return (
            f"{self.label} ({self.id})\n"
            f"  map               {self.map.label} — {len(self.map.towns)} towns, "
            f"avg degree {self.map.average_degree:.2f}, diameter {self.map.diameter}\n"
            f"  game length       {self.turns} Insurgency turns\n"
            f"  rebel presence    {self.total_card_presence}  (the whole deck)\n"
            f"  Empire presence   {self.total_troop_presence}  (the most it could stand at once)\n"
            f"  Empire premium    {self.empire_premium:.2f}x"
        )


def _load_json(path: Path) -> dict:
    with open(path) as f:
        return json.load(f)


def load_units() -> dict[str, Unit]:
    raw = _load_json(DATA_DIR / "units.json")
    return {
        uid: Unit(id=uid, label=u["label"], presence=u["presence"],
                  movement=u["movement"], peek=u["peek"])
        for uid, u in raw.items()
    }


def load_card_types() -> dict[str, CardType]:
    raw = _load_json(DATA_DIR / "cards.json")
    return {
        cid: CardType(id=cid, label=c["label"], presence=c["presence"])
        for cid, c in raw.items()
    }


EMPTY_CELL = "-"


def grid_layout(map_id: str, grid: list[list[str]], keys: set[str]
                ) -> tuple[dict[str, tuple[int, int]], list[tuple[str, str]]]:
    """Positions and adjacency from a map's grid of location keys.

    A map is a rectangle of cells, each a location key or "-" for empty. Two
    locations are connected when their cells share a side; there are no roads
    to list, because on the table a map is location cards laid edge to edge.
    Keys are strings, not characters, so a big map can run past Z.

    Edges come out horizontal pairs row by row, then vertical pairs column by
    column — the order grid12's hand-written edge list used, so nothing that
    happens to depend on edge order moves.

    Refuses ragged rows, a key placed twice or not at all, a key with no
    definition, and a map in more than one piece.
    """
    if not grid or not all(isinstance(row, list) for row in grid):
        raise ValueError(f"map {map_id}: grid must be a list of rows, each a list of keys")
    width = len(grid[0])
    if any(len(row) != width for row in grid):
        raise ValueError(f"map {map_id}: grid rows differ in length")

    positions: dict[str, tuple[int, int]] = {}
    for y, row in enumerate(grid):
        for x, key in enumerate(row):
            if key == EMPTY_CELL:
                continue
            if key not in keys:
                raise ValueError(f"map {map_id}: grid names undefined location {key!r}")
            if key in positions:
                raise ValueError(f"map {map_id}: location {key!r} appears twice in the grid")
            positions[key] = (x, y)
    missing = keys - set(positions)
    if missing:
        raise ValueError(f"map {map_id}: locations not on the grid: {sorted(missing)}")

    def cell(x: int, y: int) -> str | None:
        key = grid[y][x]
        return None if key == EMPTY_CELL else key

    edges: list[tuple[str, str]] = []
    for y in range(len(grid)):
        for x in range(width - 1):
            a, b = cell(x, y), cell(x + 1, y)
            if a and b:
                edges.append((a, b))
    for x in range(width):
        for y in range(len(grid) - 1):
            a, b = cell(x, y), cell(x, y + 1)
            if a and b:
                edges.append((a, b))

    # Connected: every location reachable from the first.
    adjacency: dict[str, set[str]] = {k: set() for k in positions}
    for a, b in edges:
        adjacency[a].add(b)
        adjacency[b].add(a)
    start = next(iter(positions))
    seen = {start}
    frontier = [start]
    while frontier:
        current = frontier.pop()
        for neighbor in adjacency[current]:
            if neighbor not in seen:
                seen.add(neighbor)
                frontier.append(neighbor)
    if len(seen) != len(positions):
        cut_off = sorted(set(positions) - seen)
        raise ValueError(f"map {map_id}: not connected; cut off from {start!r}: {cut_off}")

    return positions, edges


def load_map(map_id: str) -> GameMap:
    raw = _load_json(MAPS_DIR / f"{map_id}.json")
    defs = raw["towns"]
    positions, key_edges = grid_layout(map_id, raw["grid"], set(defs))

    # Towns in reading order of the grid, so the order is a property of the
    # layout rather than of how the file happens to list them.
    ordered = sorted(positions, key=lambda k: (positions[k][1], positions[k][0]))
    ids = {key: defs[key]["id"] for key in defs}
    if len(set(ids.values())) != len(ids):
        raise ValueError(f"map {map_id}: two locations share an id")
    towns = tuple(
        TownDef(id=defs[k]["id"], label=defs[k]["label"],
                x=positions[k][0], y=positions[k][1],
                supply=defs[k].get("supply", 1),
                production=defs[k].get("production", 0),
                value=defs[k].get("value", 1))
        for k in ordered
    )
    edges = tuple((ids[a], ids[b]) for a, b in key_edges)
    return GameMap(id=raw["id"], label=raw["label"], towns=towns, edges=edges)


def load_scenario(scenario_id: str, **overrides) -> Scenario:
    """Load a scenario, optionally overriding fields for a parameter sweep.

    e.g. load_scenario("baseline", generation_rate=2)
    """
    from .engine import Side  # imported here to avoid a circular import

    raw = _load_json(SCENARIOS_DIR / f"{scenario_id}.json")
    units = load_units()
    card_types = load_card_types()
    game_map = load_map(raw["map"])

    fields = dict(
        id=raw["id"],
        label=raw["label"],
        map=game_map,
        unit=units[raw["unit"]],
        card_types=card_types,
        hand_size=raw["hand_size"],
        deck=dict(raw["deck"]),
        supply_per_troop=raw.get("supply_per_troop", 1),
        production_cost=raw.get("production_cost", 1),
        empire_start=dict(raw["empire_start"]),
        first_player=Side(raw["first_player"]),
        empire_wins_ties=raw["empire_wins_ties"],
        location_value=raw.get("location_value", False),
        rebels_hold_cards=raw.get("rebels_hold_cards", False),
        claim_needs_presence=raw.get("claim_needs_presence", True),
        counterforce=raw.get("counterforce", False),
        final_settling=raw.get("final_settling", True),
        defence_scores=raw.get("defence_scores", True),
    )

    for key, value in overrides.items():
        if key not in fields:
            raise ValueError(f"unknown scenario field {key!r}")
        if key == "map" and isinstance(value, str):
            value = load_map(value)
        if key == "unit" and isinstance(value, str):
            value = units[value]
        if key == "deck" and isinstance(value, str):
            value = _load_json(DATA_DIR / "decks.json")[value]     # game option 108
        fields[key] = value

    unknown = set(fields["deck"]) - set(card_types)
    if unknown:
        raise ValueError(f"scenario {scenario_id}: unknown card types {unknown}")

    return Scenario(**fields)


def available_scenarios() -> list[str]:
    return sorted(p.stem for p in SCENARIOS_DIR.glob("*.json"))


def available_maps() -> list[str]:
    return sorted(p.stem for p in MAPS_DIR.glob("*.json"))
