<?php
/**
 *------
 * BGA framework: Gregory Isabelli & Emmanuel Colin & BoardGameArena
 * IronAndWhispers implementation : © Scot Free Kennedy
 *
 * This code has been produced on the BGA studio platform for use on http://boardgamearena.com.
 * See http://en.boardgamearena.com/#!doc/Studio for more information.
 * -----
 */
/**
 * Iron and Whisper — scenario loading.
 *
 * The PHP reads the same data/, maps/ and scenarios/ JSON as sim/config.py.
 * That sharing is deliberate: it is what makes the simulator's tuning work
 * transfer to the real game. Changing the shape of those files means changing
 * both sides.
 */
declare(strict_types=1);

namespace Bga\Games\IronAndWhispers;

final class Scenario
{
    /**
     * @param array<string, array{id: string, label: string, x: float, y: float, neighbors: string[]}> $towns
     * @param array{id: string, label: string, presence: int, movement: int, peek: int} $unit
     * @param array<string, array{id: string, label: string, presence: int}> $cardTypes
     * @param array<string, int> $deck        card type id => quantity
     * @param array<string, int> $empireStart town id => starting troops
     * @param array<array{0: string, 1: string}> $edges
     */
    private function __construct(
        public readonly string $id,
        public readonly string $label,
        public readonly string $mapId,
        public readonly array $towns,
        public readonly array $edges,
        public readonly array $unit,
        public readonly array $cardTypes,
        public readonly int $handSize,
        public readonly array $deck,
        public readonly int $supplyPerTroop,
        public readonly int $productionCost,
        public readonly array $empireStart,
        public readonly string $firstPlayer,
        public readonly bool $empireWinsTies,
        public readonly bool $locationValue,
        public readonly bool $rebelsHoldCards,
        /** Whether a resolved town can be fought over again (game option 107). */
        public readonly bool $counterforce,
        /** Whether the end of the game resolves whatever nobody declared. */
        public readonly bool $finalSettling,
    ) {
    }

    // Note: there is no `consumeTroops` knob here, unlike the simulator. Troops
    // are always spent at resolution (Decision 3). The simulator can turn that
    // off because measuring the alternative is how we learned it breaks the
    // game — the Empire wins 99.7%. Nothing in the shipped game should be able
    // to reach that configuration.

    /**
     * `$overrides` replaces keys of the scenario file, as `load_scenario`'s
     * keyword arguments do in the simulator. It is how a table's options reach
     * the rules and the bots alike: see Game::scenario().
     *
     * @param array<string, mixed> $overrides
     */
    public static function load(string $scenarioId, array $overrides = []): self
    {
        $scenario = array_merge(self::material("scenarios/{$scenarioId}.json"), $overrides);
        if (is_string($scenario['deck'])) {
            $scenario['deck'] = self::material('data/decks.json')[$scenario['deck']];
        }
        $map = self::material("maps/{$scenario['map']}.json");
        $units = self::material('data/units.json');
        $cards = self::material('data/cards.json');

        [$positions, $keyEdges] = self::gridLayout($map['id'], $map['grid'], array_keys($map['towns']));

        // Towns in reading order of the grid, so the order is a property of
        // the layout rather than of how the file happens to list them.
        uksort($positions, fn($a, $b) => [$positions[$a][1], $positions[$a][0]] <=> [$positions[$b][1], $positions[$b][0]]);

        $towns = [];
        $idOf = [];
        foreach ($positions as $key => [$x, $y]) {
            $town = $map['towns'][$key];
            if (isset($towns[$town['id']])) {
                throw new \RuntimeException("map {$map['id']}: two locations share the id {$town['id']}");
            }
            $idOf[$key] = $town['id'];
            $towns[$town['id']] = [
                'id' => $town['id'],
                'label' => $town['label'],
                'x' => (float) $x,
                'y' => (float) $y,
                // What the town adds to the ceiling of whatever network holds
                // it, and how much it can build each turn. Independent: a poor
                // town can be a depot, a rich one can build nothing.
                'supply' => (int) ($town['supply'] ?? 1),
                'production' => (int) ($town['production'] ?? 0),
                // Points to whoever wins the town, when locations are scored.
                // Separate from supply so the two can differ on a later map.
                'value' => (int) ($town['value'] ?? 1),
                'neighbors' => [],
            ];
        }

        $edges = [];
        foreach ($keyEdges as [$ka, $kb]) {
            $a = $idOf[$ka];
            $b = $idOf[$kb];
            $towns[$a]['neighbors'][] = $b;
            $towns[$b]['neighbors'][] = $a;
            $edges[] = [$a, $b];
        }
        foreach ($towns as $townId => $town) {
            sort($towns[$townId]['neighbors']);
        }

        $unitId = $scenario['unit'];
        if (!isset($units[$unitId])) {
            throw new \RuntimeException("scenario {$scenarioId}: unknown unit {$unitId}");
        }
        $unit = $units[$unitId] + ['id' => $unitId];

        $cardTypes = [];
        foreach ($cards as $typeId => $card) {
            $cardTypes[$typeId] = $card + ['id' => $typeId];
        }
        $unknown = array_diff(array_keys($scenario['deck']), array_keys($cardTypes));
        if ($unknown) {
            throw new \RuntimeException(
                "scenario {$scenarioId}: unknown card types " . implode(', ', $unknown)
            );
        }

        foreach (array_keys($scenario['empire_start']) as $townId) {
            if (!isset($towns[$townId])) {
                throw new \RuntimeException("scenario {$scenarioId}: empire_start names unknown town {$townId}");
            }
        }

        return new self(
            id: $scenario['id'],
            label: $scenario['label'],
            mapId: $map['id'],
            towns: $towns,
            edges: $edges,
            unit: $unit,
            cardTypes: $cardTypes,
            handSize: (int) $scenario['hand_size'],
            deck: array_map('intval', $scenario['deck']),
            supplyPerTroop: (int) ($scenario['supply_per_troop'] ?? 1),
            productionCost: (int) ($scenario['production_cost'] ?? 1),
            empireStart: array_map('intval', $scenario['empire_start']),
            firstPlayer: $scenario['first_player'],
            empireWinsTies: (bool) $scenario['empire_wins_ties'],
            locationValue: (bool) ($scenario['location_value'] ?? false),
            rebelsHoldCards: (bool) ($scenario['rebels_hold_cards'] ?? false),
            counterforce: (bool) ($scenario['counterforce'] ?? false),
            finalSettling: (bool) ($scenario['final_settling'] ?? true),
        );
    }

    public const EMPTY_CELL = '-';

    /**
     * Positions and adjacency from a map's grid of location keys — the PHP
     * twin of `sim/config.py::grid_layout`.
     *
     * A map is a rectangle of cells, each a location key or "-" for empty. Two
     * locations connect when their cells share a side: on the table a map is
     * location cards laid edge to edge, so there are no roads to list. Keys
     * are strings, not characters, so a big map can run past Z.
     *
     * Edges come out horizontal pairs row by row, then vertical pairs column
     * by column, the order grid12's hand-written list used.
     *
     * @param array<array<string>> $grid
     * @param string[] $keys
     * @return array{0: array<string, array{0: int, 1: int}>, 1: array<array{0: string, 1: string}>}
     */
    public static function gridLayout(string $mapId, array $grid, array $keys): array
    {
        if (!$grid) {
            throw new \RuntimeException("map {$mapId}: empty grid");
        }
        $width = count($grid[0]);
        foreach ($grid as $row) {
            if (!is_array($row) || count($row) !== $width) {
                throw new \RuntimeException("map {$mapId}: grid rows differ in length");
            }
        }

        $known = array_flip(array_map('strval', $keys));
        $positions = [];
        foreach ($grid as $y => $row) {
            foreach ($row as $x => $key) {
                $key = (string) $key;
                if ($key === self::EMPTY_CELL) {
                    continue;
                }
                if (!isset($known[$key])) {
                    throw new \RuntimeException("map {$mapId}: grid names undefined location {$key}");
                }
                if (isset($positions[$key])) {
                    throw new \RuntimeException("map {$mapId}: location {$key} appears twice in the grid");
                }
                $positions[$key] = [$x, $y];
            }
        }
        $missing = array_diff(array_keys($known), array_map('strval', array_keys($positions)));
        if ($missing) {
            throw new \RuntimeException("map {$mapId}: locations not on the grid: " . implode(', ', $missing));
        }

        $cell = fn(int $x, int $y): ?string =>
            (string) $grid[$y][$x] === self::EMPTY_CELL ? null : (string) $grid[$y][$x];

        $edges = [];
        $height = count($grid);
        for ($y = 0; $y < $height; $y++) {
            for ($x = 0; $x < $width - 1; $x++) {
                $a = $cell($x, $y);
                $b = $cell($x + 1, $y);
                if ($a !== null && $b !== null) {
                    $edges[] = [$a, $b];
                }
            }
        }
        for ($x = 0; $x < $width; $x++) {
            for ($y = 0; $y < $height - 1; $y++) {
                $a = $cell($x, $y);
                $b = $cell($x, $y + 1);
                if ($a !== null && $b !== null) {
                    $edges[] = [$a, $b];
                }
            }
        }

        // Connected: every location reachable from the first.
        $adjacency = array_fill_keys(array_map('strval', array_keys($positions)), []);
        foreach ($edges as [$a, $b]) {
            $adjacency[$a][] = $b;
            $adjacency[$b][] = $a;
        }
        $start = (string) array_key_first($positions);
        $seen = [$start => true];
        $frontier = [$start];
        while ($frontier) {
            $current = array_pop($frontier);
            foreach ($adjacency[$current] as $neighbor) {
                if (!isset($seen[$neighbor])) {
                    $seen[$neighbor] = true;
                    $frontier[] = $neighbor;
                }
            }
        }
        if (count($seen) !== count($positions)) {
            throw new \RuntimeException("map {$mapId}: not connected");
        }

        return [$positions, $edges];
    }

    public function unitPresence(): int
    {
        return (int) $this->unit['presence'];
    }

    public function unitPeek(): int
    {
        return (int) $this->unit['peek'];
    }

    public function presenceOf(string $cardType): int
    {
        if (!isset($this->cardTypes[$cardType])) {
            throw new \RuntimeException("unknown card type {$cardType}");
        }
        return (int) $this->cardTypes[$cardType]['presence'];
    }

    /**
     * Breadth-first hop counts from one town, for the bots' sense of "toward".
     *
     * @return array<string, int> town id => hops, omitting anything unreachable
     */
    public function distancesFrom(string $townId): array
    {
        $seen = [$townId => 0];
        $frontier = [$townId];

        while ($frontier) {
            $next = [];
            foreach ($frontier as $current) {
                foreach ($this->towns[$current]['neighbors'] as $neighbor) {
                    if (!isset($seen[$neighbor])) {
                        $seen[$neighbor] = $seen[$current] + 1;
                        $next[] = $neighbor;
                    }
                }
            }
            $frontier = $next;
        }

        return $seen;
    }

    public function totalCardPresence(): int
    {
        $total = 0;
        foreach ($this->deck as $typeId => $quantity) {
            $total += $this->presenceOf($typeId) * $quantity;
        }
        return $total;
    }

    /** The whole map's supply: the largest army the board could ever hold. */
    public function mapSupply(): int
    {
        $total = 0;
        foreach ($this->towns as $town) {
            $total += $town['supply'];
        }
        return $total;
    }

    public function deckSize(): int
    {
        return array_sum($this->deck);
    }

    /**
     * The best card the deck can hold.
     *
     * An Empire that can see a pile's height but not its faces knows the pile
     * is worth at most this much per card. That upper bound is what lets a bot
     * tell a certain win from a likely one.
     */
    public function maxCardPresence(): int
    {
        $best = 0;
        foreach ($this->deck as $typeId => $quantity) {
            if ($quantity > 0) {
                $best = max($best, $this->presenceOf($typeId));
            }
        }
        return $best;
    }

    /**
     * Insurgency turns before the deck runs out. The whole hand must be placed
     * every turn (Decision 6), so this is exact, not an estimate. The last hand
     * may be a short one.
     */
    public function turns(): int
    {
        return intdiv($this->deckSize() + $this->handSize - 1, $this->handSize);
    }

    /**
     * One of the shared JSON files, as `json_decode` would return it.
     *
     * BGA forbids reading files at runtime, so the JSON is compiled into
     * Material by tools/build-material.mjs, keyed by its path from the root.
     *
     * @return array<string, mixed>
     */
    private static function material(string $path): array
    {
        if (!isset(Material::FILES[$path])) {
            throw new \RuntimeException("no {$path} in Material; is it a new file? run npm run build");
        }
        return Material::FILES[$path];
    }
}
