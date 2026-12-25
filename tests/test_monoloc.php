<?php
/**
 * MonoLocEmpire, ported: Bots::monolocEmpireTurn against sim/bots.py.
 *
 * The simulator is the specification, and its own tests (sim/test_bots.py,
 * sim/test_replay.py) pin each rule. This file pins the port: 300 random
 * boards from `sim.parity --bot monoloc`, on which both engines must produce
 * the same resolve, produce, moves and disband exactly — moves in order.
 * Regenerate the fixture after any deliberate change to the Python bot; it is
 * the PHP that moves.
 */
declare(strict_types=1);

use Bga\Games\IronAndWhispers\Bots;
use Bga\Games\IronAndWhispers\Scenario;

/** An empty board from the scenario's map, as the bots see one. */
function monolocBoard(Scenario $scenario): array
{
    $towns = [];
    foreach ($scenario->towns as $townId => $definition) {
        $towns[$townId] = [
            'id' => $townId,
            'neighbors' => $definition['neighbors'],
            'supply' => $definition['supply'],
            'production' => $definition['production'],
            'troops' => 0,
            'resolved' => false,
            'winner' => null,
            'pile' => [],
            'revealed' => [],
        ];
    }
    return $towns;
}

function test_monoloc_decides_exactly_what_the_simulator_decides(): void
{
    $path = __DIR__ . '/fixtures/monoloc_parity.jsonl';
    $lines = array_filter(explode("\n", (string) file_get_contents($path)));
    assertTrue(count($lines) > 100, 'fixture looks truncated');

    $scenarios = [];
    $mismatches = [];

    foreach ($lines as $index => $line) {
        $fixture = json_decode($line, true, flags: JSON_THROW_ON_ERROR);
        $scenarioId = $fixture['scenario'];
        $scenario = $scenarios[$scenarioId] ??= Scenario::load($scenarioId);

        $towns = monolocBoard($scenario);
        foreach ($fixture['position'] as $townId => $recorded) {
            $towns[$townId]['troops'] = (int) $recorded['troops'];
            $towns[$townId]['resolved'] = (bool) $recorded['resolved'];
            $towns[$townId]['winner'] = $recorded['winner'];
            foreach (['pile', 'revealed'] as $where) {
                foreach ($recorded[$where] as $i => $value) {
                    $towns[$townId][$where][] = [
                        'id' => ($where === 'pile' ? 1000 : 2000) + $i,
                        'type' => "presence{$value}",
                        'presence' => (int) $value,
                        'seen' => $where === 'revealed',
                    ];
                }
            }
        }

        $turn = Bots::monolocEmpireTurn($scenario, $towns);
        ksort($turn['produce']);
        ksort($turn['disband']);
        $got = [
            'resolve' => $turn['resolve'],
            'produce' => $turn['produce'],
            'moves' => array_map(
                static fn(array $m) => [$m['from'], $m['to'], $m['count']],
                $turn['moves'],
            ),
            'disband' => $turn['disband'],
        ];

        foreach (['resolve', 'produce', 'moves', 'disband'] as $field) {
            $want = json_encode($fixture['decision'][$field]);
            $mine = json_encode($got[$field]);
            if ($mine !== $want) {
                $mismatches[] = "#{$index} {$field}: php {$mine} vs sim {$want}";
                break;
            }
        }
    }

    assertSame(
        [],
        array_slice($mismatches, 0, 5),
        count($mismatches) . ' of ' . count($lines) . ' positions disagree with sim/bots.py',
    );
}

/** Every location settled for one side, except those named. */
function monolocSettled(Scenario $scenario, string $winner, array $but = []): array
{
    $towns = monolocBoard($scenario);
    foreach ($towns as $townId => $town) {
        if (!in_array($townId, $but, true)) {
            $towns[$townId]['resolved'] = true;
            $towns[$townId]['winner'] = $winner;
        }
    }
    return $towns;
}

/** A private step of the bot, called on its own. */
function monolocCall(string $method, mixed ...$arguments): mixed
{
    return (new ReflectionMethod(Bots::class, $method))->invoke(null, ...$arguments);
}

function test_nothing_is_raised_in_an_empty_factory_beside_an_army_that_is_starving(): void
{
    $scenario = Scenario::load('baseline');
    $towns = monolocSettled($scenario, 'empire');
    $towns['harrow']['troops'] = 1;
    $towns['kirn']['troops'] = 5;
    assertSame([], monolocCall('globProduction', $scenario, $towns, $towns));

    // standing alone, the same factory still builds
    $alone = monolocSettled($scenario, 'empire');
    $alone['larrow']['troops'] = 1;
    assertSame(['everlan' => 1, 'kirn' => 1], monolocCall('globProduction', $scenario, $alone, $alone));
}

function test_monoloc_walks_to_the_last_open_location_even_when_it_is_empty(): void
{
    $scenario = Scenario::load('baseline');
    $towns = monolocSettled($scenario, 'empire', ['ashford']);
    $towns['harrow']['troops'] = 6;
    foreach ([[true, 1], [false, 6]] as [$claims, $left]) {
        $board = $towns;
        $commit = function (string $from, string $to, int $count) use (&$board): bool {
            $board[$from]['troops'] -= $count;
            $board[$to]['troops'] += $count;
            return true;
        };
        $available = function (string $town) use (&$board): int {
            return (int) $board[$town]['troops'];
        };
        (new ReflectionMethod(Bots::class, 'monolithMarchTheArmy'))
            ->invokeArgs(null, [$scenario, &$board, 'harrow', $available, $commit, $claims]);
        assertSame($left, $board['harrow']['troops']);
    }
}
