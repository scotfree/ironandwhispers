<?php
/**
 * The grid map format (2026-12-05), mirroring sim/test_maps.py.
 *
 * Two locations connect when their cells share a side; there is no edge list,
 * so these pin the derivation and the refusals.
 */
declare(strict_types=1);

use Bga\Games\IronAndWhispers\Scenario;

function test_grid12_derives_exactly_the_roads_it_used_to_list(): void
{
    $expected = [
        ['ashford', 'belmar'], ['belmar', 'coldwater'], ['draymoor', 'everlan'],
        ['everlan', 'fenn'], ['gallow', 'harrow'], ['harrow', 'ilmen'],
        ['joss', 'kirn'], ['kirn', 'larrow'], ['ashford', 'draymoor'],
        ['draymoor', 'gallow'], ['gallow', 'joss'], ['belmar', 'everlan'],
        ['everlan', 'harrow'], ['harrow', 'kirn'], ['coldwater', 'fenn'],
        ['fenn', 'ilmen'], ['ilmen', 'larrow'],
    ];
    $scenario = Scenario::load('baseline');
    assertSame($expected, $scenario->edges);
    assertSame(['ashford', 'belmar', 'coldwater'], array_slice(array_keys($scenario->towns), 0, 3));
    assertSame(1.0, $scenario->towns['everlan']['x']);
    assertSame(1.0, $scenario->towns['everlan']['y']);
}

function test_only_sides_connect_not_corners(): void
{
    [, $edges] = Scenario::gridLayout('t', [['A', 'B'], ['C', 'D']], ['A', 'B', 'C', 'D']);
    assertSame([['A', 'B'], ['C', 'D'], ['A', 'C'], ['B', 'D']], $edges);
}

function test_an_empty_cell_breaks_the_connection_across_it(): void
{
    [, $edges] = Scenario::gridLayout('t', [['A', '-', 'B'], ['C', 'D', 'E']], ['A', 'B', 'C', 'D', 'E']);
    assertFalse(in_array(['A', 'B'], $edges, true));
    assertTrue(in_array(['A', 'C'], $edges, true));
    assertTrue(in_array(['B', 'E'], $edges, true));
}

function test_keys_are_strings_not_characters(): void
{
    [$positions, $edges] = Scenario::gridLayout('t', [['AA', 'AB']], ['AA', 'AB']);
    assertSame(['AA' => [0, 0], 'AB' => [1, 0]], $positions);
    assertSame([['AA', 'AB']], $edges);
}

function test_a_malformed_grid_is_refused(): void
{
    $cases = [
        [[['A', 'B'], ['C']], ['A', 'B', 'C']],
        [[['A', 'A']], ['A']],
        [[['A', 'Z']], ['A']],
        [[['A']], ['A', 'B']],
        [[['A', '-', 'B']], ['A', 'B']],
    ];
    foreach ($cases as [$grid, $keys]) {
        assertThrows(\RuntimeException::class, fn() => Scenario::gridLayout('t', $grid, $keys));
    }
}

// -- Two Valleys ---------------------------------------------------------------

function test_two_valleys_is_two_halves_joined_only_through_ferrygate(): void
{
    $scenario = Scenario::load('twovalleys');
    assertSame(12, count($scenario->towns));
    assertSame(['dunmarrow', 'ironwick'], $scenario->towns['ferrygate']['neighbors']);

    // Take Ferrygate out and nothing in the west reaches the east.
    $seen = ['aldmere' => true];
    $frontier = ['aldmere'];
    while ($frontier) {
        foreach ($scenario->towns[array_pop($frontier)]['neighbors'] as $neighbor) {
            if ($neighbor !== 'ferrygate' && !isset($seen[$neighbor])) {
                $seen[$neighbor] = true;
                $frontier[] = $neighbor;
            }
        }
    }
    $west = array_keys($seen);
    sort($west);
    assertSame(['aldmere', 'brindle', 'cresswold', 'dunmarrow', 'ebbing', 'lowfold'], $west);
}

function test_the_two_valleys_garrison_starts_exactly_at_its_ceiling(): void
{
    $scenario = Scenario::load('twovalleys');
    $supply = 0;
    foreach (array_keys($scenario->empireStart) as $townId) {
        $supply += $scenario->towns[$townId]['supply'];
    }
    assertSame(array_sum($scenario->empireStart), intdiv($supply, $scenario->supplyPerTroop));
}

function test_two_valleys_differs_from_baseline_only_in_its_map_and_garrison(): void
{
    $base = Scenario::load('baseline');
    $valleys = Scenario::load('twovalleys');
    assertSame($base->handSize, $valleys->handSize);
    assertSame($base->deck, $valleys->deck);
    assertSame($base->unit, $valleys->unit);
    assertSame($base->supplyPerTroop, $valleys->supplyPerTroop);
    assertSame($base->productionCost, $valleys->productionCost);
    assertSame($base->firstPlayer, $valleys->firstPlayer);
}
