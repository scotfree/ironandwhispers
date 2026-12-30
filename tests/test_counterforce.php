<?php
/**
 * Counterforce, game option 107: the rules, whole games, and the bots for it.
 *
 * sim/engine.py and sim/test_engine.py are the specification of the rule; the
 * first half mirrors those cases. The parity half holds MonoForce, MistForce
 * and both Counterforce GPTs to the simulator's exact decisions on boards where
 * resolved towns hold pieces again. Regenerate the fixtures with
 * `sim.parity --bot monoforce|mistforce --count 400` and `gpt.parity`.
 */
declare(strict_types=1);

use Bga\Games\IronAndWhispers\Bots;
use Bga\Games\IronAndWhispers\Game;
use Bga\Games\IronAndWhispers\Gpt;
use Bga\Games\IronAndWhispers\IllegalMove;
use Bga\Games\IronAndWhispers\Rules;
use Bga\Games\IronAndWhispers\Scenario;
use Bga\Games\IronAndWhispers\States\EmpireTurn;
use Bga\Games\IronAndWhispers\States\EndScore;
use Bga\Games\IronAndWhispers\States\InsurgencyTurn;
use Bga\Games\IronAndWhispers\States\Resolve;

const CF_RULES = ['counterforce' => true, 'final_settling' => false, 'location_value' => true];

/** The map with nothing on it but what is named: town => [winner, troops, face-down values]. */
function cfBoard(Scenario $scenario, array $placed): array
{
    $position = [];
    foreach (array_keys($scenario->towns) as $townId) {
        [$winner, $troops, $pile] = $placed[$townId] ?? [null, 0, []];
        $position[$townId] = [
            'troops' => $troops, 'resolved' => $winner !== null, 'winner' => $winner,
            'pile' => $pile, 'revealed' => [],
        ];
    }
    return gptBoard($scenario, $position);
}

function cfOutcome(?string $winner, int $troops, array $pile): array
{
    $scenario = Scenario::load('baseline', CF_RULES);
    return Rules::resolveTown(cfBoard($scenario, ['fenn' => [$winner, $troops, $pile]]), 'fenn', 1, true, 1, true);
}

// -- the rule ---------------------------------------------------------------

function test_counterforce_the_holder_defends_with_the_towns_supply(): void
{
    // Fenn supplies 2. Four agents beat one troop in the open, and one troop dug in.
    $taken = cfOutcome('empire', 1, [1, 1, 1, 1]);
    assertSame(['insurgency', 1, 1, 2], [$taken['winner'], $taken['points'], $taken['locationPoints'], $taken['defence']]);
    // Three only tie it, and the Empire wins ties.
    $held = cfOutcome('empire', 1, [1, 1, 1]);
    // It scores the three agents it beat off, and nothing for ground already its own.
    assertSame(['empire', 3, 0], [$held['winner'], $held['points'], $held['locationPoints']]);
    // The rebels' hold is as strong, though the town feeds the Empire nothing.
    $dugIn = cfOutcome('insurgency', 2, [1]);
    assertSame(['insurgency', 2, 0], [$dugIn['winner'], $dugIn['points'], $dugIn['locationPoints']]);
    $back = cfOutcome('insurgency', 3, [1]);
    assertSame(['empire', 1, 1], [$back['winner'], $back['points'], $back['locationPoints']]);
}

function test_counterforce_an_open_town_has_no_defence_bonus(): void
{
    $outcome = cfOutcome(null, 1, [1, 1]);
    assertSame(['insurgency', 0, null], [$outcome['winner'], $outcome['defence'], $outcome['holder']]);
}

function test_counterforce_who_may_declare_a_resolved_town(): void
{
    $scenario = Scenario::load('baseline', CF_RULES);
    $towns = cfBoard($scenario, [
        'everlan' => ['empire', 2, []],         // quiet
        'fenn' => ['empire', 1, [0]],           // challenged, if only by a decoy
        'kirn' => ['insurgency', 1, [1]],       // challenged
        'larrow' => ['insurgency', 0, [1]],     // quiet
        'ashford' => ['empire', 0, [1]],        // rebels may take it, the Empire has nobody there
    ]);
    assertSame(['fenn', 'kirn'], Rules::legalResolutions($towns, 'empire', true));
    assertSame(['ashford', 'kirn'], Rules::legalResolutions($towns, 'insurgency', true));
    // Publicly the rebels are offered every pile, decoys included.
    assertSame(['ashford', 'fenn', 'kirn'], Rules::offeredResolutions($towns, 'insurgency', true));
    // and with the rule off, none of it
    assertSame([], Rules::legalResolutions($towns, 'empire'));
    assertSame([], Rules::offeredResolutions($towns, 'insurgency'));
}

function test_counterforce_cards_may_go_into_a_resolved_town(): void
{
    $scenario = Scenario::load('baseline', CF_RULES);
    $towns = cfBoard($scenario, ['fenn' => ['empire', 1, []]]);
    Rules::validatePlacements($towns, [7], ['fenn' => [7]], false, true);
    assertThrows(IllegalMove::class, fn() => Rules::validatePlacements($towns, [7], ['fenn' => [7]]));
    assertSame(count($towns), count(Rules::placeableTownIds($towns, true)));
}

function test_counterforce_a_look_reads_a_pile_in_a_resolved_town(): void
{
    $scenario = Scenario::load('baseline', CF_RULES);
    $towns = cfBoard($scenario, ['fenn' => ['empire', 2, [1, 0, 1]]]);
    assertSame(['fenn' => 2], Rules::peekPlan($towns, [], 1));
}

// -- whole games --------------------------------------------------------------

function cfGame(int $seed, int $empire, int $rebels, int $locations = Game::LOCATION_VALUE_ON): Game
{
    return newGame(seed: $seed, botOption: $empire, rebelOption: $rebels,
        locationValue: $locations, counterforce: Game::COUNTERFORCE_ON);
}

function test_counterforce_whole_games_finish_and_the_books_balance(): void
{
    $retaken = 0;
    $open = 0;
    $pairs = [
        [Game::BOT_MONOFORCE, Game::REBEL_MISTFORCE], [Game::BOT_GPT, Game::REBEL_GPT],
        [Game::BOT_MONOFORCE, Game::REBEL_GPT], [Game::BOT_GPT, Game::REBEL_MISTFORCE],
        [Game::BOT_MONOLOC, Game::REBEL_MIST2], [Game::BOT_GLOB, Game::REBEL_MIST],
        [Game::BOT_GLOB2, Game::REBEL_HEURISTIC], [Game::BOT_HEURISTIC, Game::REBEL_MISTFORCE],
        [Game::BOT_MONOLITH, Game::REBEL_MISTFORCE],
    ];
    foreach ($pairs as [$empire, $rebels]) {
        for ($seed = 1; $seed <= 4; $seed++) {
            $label = "Empire bot {$empire}, rebel bot {$rebels}, seed {$seed}";
            $game = cfGame($seed, $empire, $rebels);
            $state = null;
            for ($guard = 0; $guard < 200 && $state !== EndScore::class; $guard++) {
                $state = enterNextTurn($game);
                if ($state !== EndScore::class) {
                    $game->playBotTurn($game->toMove());
                }
            }
            assertSame(EndScore::class, $state, "{$label} did not end");

            $s = $game->bga->tableStats->values;
            $towns = $game->board->towns();
            $won = static fn(string $side) => count(array_filter(
                $towns, static fn(array $t) => $t['resolved'] && $t['winner'] === $side));
            assertSame($won('empire'), $s['empire_locations'], $label);
            assertSame($won('insurgency'), $s['rebels_locations'], $label);
            assertSame(count(Rules::unresolvedTownIds($towns)), $s['open_locations'], $label);
            assertSame($s['rebels_score'], $s['rebels_points_battle'] + $s['rebels_points_starvation']
                + $s['rebels_points_locations'], $label);
            assertSame(true, $s['counterforce'], $label);
            // a location pays each time it changes hands, and only then
            assertSame($won('empire') + $won('insurgency') + $s['locations_retaken'],
                $s['empire_points_locations'] + $s['rebels_points_locations'], $label);
            foreach ($towns as $town) {
                assertSame([], $town['pile'], "{$label}: a pile is still face down at the end");
            }
            $retaken += $s['locations_retaken'];
            $open += $s['open_locations'];
        }
    }
    assertTrue($retaken > 5, 'no town ever changed hands twice');
    assertTrue($open > 0, 'no game ended with a town open: is the final settling still on?');
}

function test_counterforce_off_is_the_game_as_it_was(): void
{
    $run = static function (int $empire, int $rebels): array {
        $game = newGame(seed: 5, botOption: $empire, rebelOption: $rebels, locationValue: Game::LOCATION_VALUE_ON);
        while (enterNextTurn($game) !== EndScore::class) {
            $game->playBotTurn($game->toMove());
        }
        return [$game->scoreForSide('empire'), $game->scoreForSide('insurgency'), $game->round()];
    };
    // the Counterforce bots are MonoLoc and Mist2 without the rule
    assertSame($run(Game::BOT_MONOLOC, Game::REBEL_MIST2), $run(Game::BOT_MONOFORCE, Game::REBEL_MISTFORCE));
}

function test_counterforce_a_zombie_can_take_over_at_any_point(): void
{
    for ($seed = 1; $seed <= 12; $seed++) {
        $game = cfGame($seed, Game::BOT_GLOB, Game::REBEL_MIST, $seed % 2);
        for ($guard = 0; $guard < 300; $guard++) {
            $state = enterNextTurn($game);
            if ($state === EndScore::class) {
                break;
            }
            $player = $game->playerIdForSide($game->toMove());
            if ($state === Resolve::class) {
                // a person resolves, or not, and then leaves
                $legal = Rules::legalResolutions($game->board->towns(), $game->toMove(), true);
                $state = $legal && $guard % 3 === 0
                    ? resolvePhase($game)->actResolve($legal[count($legal) - 1])
                    : resolvePhase($game)->actSkipResolve();
            }
            match ($state) {
                InsurgencyTurn::class => insurgencyTurn($game)->zombie($player),
                EmpireTurn::class => empireTurn($game)->zombie($player),
                default => null,
            };
        }
        assertSame(EndScore::class, $state, "seed {$seed} did not end");
    }
}

function test_counterforce_the_client_is_told_which_rules_it_plays(): void
{
    $on = datasFor(cfGame(1, Game::BOT_GLOB, Game::REBEL_MIST), P_ONE);
    assertSame([true, false], [$on['counterforce'], $on['finalSettling']]);
    $off = datasFor(newGame(), P_ONE);
    assertSame([false, true], [$off['counterforce'], $off['finalSettling']]);
}

// -- parity with the simulator ------------------------------------------------

/** @return string[] what the PHP and the fixture disagree on */
function cfDisagreements(string $name, callable $decide): array
{
    $mismatches = [];
    $scenarios = [];
    foreach (gptFixture($name) as $index => $fixture) {
        $rules = $fixture['rules'] ?? CF_RULES;
        $scenario = $scenarios[json_encode($rules)] ??= Scenario::load('baseline', $rules);
        $hand = [];
        foreach ($fixture['hand'] ?? [] as $i => $presence) {
            $hand[] = ['id' => 500 + $i, 'type' => "presence{$presence}", 'presence' => (int) $presence];
        }
        $turn = $decide($scenario, gptBoard($scenario, $fixture['position']), $hand, $fixture['scores'] ?? []);
        $want = $fixture['decision'] ?? $fixture;
        if (isset($turn['placements'])) {
            $turn['placements'] = array_map(
                static fn(array $ids) => array_map(static fn(int $id) => $id - 500, $ids), $turn['placements']);
        } else {
            $turn['moves'] = array_map(static fn(array $m) => [$m['from'], $m['to'], $m['count']], $turn['moves']);
        }
        foreach ($turn as $field => $mine) {
            if (is_array($mine) && $field !== 'moves') {
                ksort($mine);
            }
            if ($mine !== $want[$field]) {
                $mismatches[] = "#{$index} {$field}: php " . json_encode($mine) . ' vs sim ' . json_encode($want[$field]);
                break;
            }
        }
    }
    return $mismatches;
}

function test_monoforce_decides_exactly_what_the_simulator_decides(): void
{
    $wrong = cfDisagreements('monoforce_parity.jsonl', static fn($s, $towns) => Bots::monoForceEmpireTurn($s, $towns));
    assertSame([], array_slice($wrong, 0, 5), count($wrong) . ' positions disagree');
}

function test_mistforce_decides_exactly_what_the_simulator_decides(): void
{
    $wrong = cfDisagreements('mistforce_parity.jsonl',
        static fn($s, $towns, $hand, $scores) => Bots::mistForceInsurgencyTurn($s, $towns, $hand, $scores));
    assertSame([], array_slice($wrong, 0, 5), count($wrong) . ' positions disagree');
}

function test_the_advanced_gpts_decide_exactly_what_the_python_decides(): void
{
    $mixed = Scenario::load('baseline', CF_RULES + ['deck' => 'mixed']);
    $wrong = array_merge(
        cfDisagreements('gpt_rebel_advanced_parity.jsonl', static fn($s, $towns, $hand) => Gpt::rebelTurn($mixed, $towns, $hand, true)),
        cfDisagreements('gpt_empire_advanced_parity.jsonl', static fn($s, $towns) => Gpt::empireTurn($mixed, $towns, true)),
    );
    assertSame([], array_slice($wrong, 0, 5), count($wrong) . ' positions disagree');
}

function test_the_counterforce_gpts_decide_exactly_what_the_python_decides(): void
{
    $wrong = array_merge(
        cfDisagreements('gpt_rebel_counterforce_parity.jsonl', static fn($s, $towns, $hand) => Gpt::rebelTurn($s, $towns, $hand)),
        cfDisagreements('gpt_empire_counterforce_parity.jsonl', static fn($s, $towns) => Gpt::empireTurn($s, $towns)),
    );
    assertSame([], array_slice($wrong, 0, 5), count($wrong) . ' positions disagree');
}
