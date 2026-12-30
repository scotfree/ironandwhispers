<?php
/**
 * Bot self-play, for checking the PHP against the simulator statistically.
 *
 *   php tests/selfplay.php 200
 *   php tests/selfplay.php 200 heuristic          # the old Empire bot
 *   php tests/selfplay.php 200 glob heuristic     # the old rebel bot
 *   php tests/selfplay.php 200 monoloc mist2 locations   # with location value (option 103)
 *   php tests/selfplay.php 200 monoloc mist2 locations twovalleys   # on Two Valleys (option 106)
 *   php tests/selfplay.php 200 gpt gpt locations  # the GPT bots (Twelve Towns, locations only)
 *   php tests/selfplay.php 200 monoforce mistforce locations counterforce   # option 107
 *
 * After the two bots, the words may come in any order: `locations` turns on
 * option 103, `counterforce` option 107, `mixed` option 108, and a scenario id from Game::SCENARIO_FOR_MAP picks the map.
 *
 * The unit tests prove the PHP does what it was written to do. This asks a
 * different question: does it do what the *specification* does? Run the same
 * heuristics over the same scenario in both, and the win rates should land in
 * the same place. If the PHP drifts away from sim/engine.py in some way no unit
 * test happens to cover, this is what notices.
 *
 * Compare against:  sim/.venv/bin/python -m sim.run --games 500 --bots glob
 *                   sim/.venv/bin/python -m sim.run --games 500 --bots glob --insurgency mist
 *
 * Different random number generators mean comparing distributions rather than
 * games, and a few hundred games only pins a rate to a couple of points — so
 * this catches real drift, not subtle drift.
 */
declare(strict_types=1);

require_once __DIR__ . '/support/bootstrap.php';

use Bga\Games\IronAndWhispers\Game;
use Bga\Games\IronAndWhispers\Rules;
use Bga\Games\IronAndWhispers\States\EndScore;

$games = (int) ($argv[1] ?? 100);
$botName = (string) ($argv[2] ?? 'glob');
$bot = match ($botName) {
    'heuristic' => Game::BOT_HEURISTIC,
    'glob2' => Game::BOT_GLOB2,
    'monolith' => Game::BOT_MONOLITH,
    'monoloc' => Game::BOT_MONOLOC,
    'gpt' => Game::BOT_GPT, 'agpt' => Game::BOT_AGPT,
    'monoforce' => Game::BOT_MONOFORCE,
    default => Game::BOT_GLOB,
};
$rebelName = (string) ($argv[3] ?? 'mist');
$rebel = match ($rebelName) {
    'heuristic' => Game::REBEL_HEURISTIC,
    'mist2' => Game::REBEL_MIST2,
    'gpt' => Game::REBEL_GPT, 'agpt' => Game::REBEL_AGPT,
    'mistforce' => Game::REBEL_MISTFORCE,
    default => Game::REBEL_MIST,
};
$words = array_slice($argv, 4);
$locationValue = in_array('locations', $words, true) ? Game::LOCATION_VALUE_ON : Game::LOCATION_VALUE_OFF;
$counterforce = in_array('counterforce', $words, true) ? Game::COUNTERFORCE_ON : Game::COUNTERFORCE_OFF;
$map = Game::MAP_TWELVE_TOWNS;
foreach ($words as $word) {
    $found = array_search($word, Game::SCENARIO_FOR_MAP, true);
    if ($found !== false) {
        $map = $found;
    } elseif (!in_array($word, ['locations', 'counterforce', ...Game::DECK_FOR_OPTION], true)) {
        fwrite(STDERR, "unknown argument {$word}\n");
        exit(1);
    }
}

$wins = [Rules::EMPIRE => 0, Rules::INSURGENCY => 0, 'level' => 0];
$statTotals = [];
$towns = [Rules::EMPIRE => 0, Rules::INSURGENCY => 0];
$rounds = 0;
$scores = [Rules::EMPIRE => 0, Rules::INSURGENCY => 0];
$started = microtime(true);

for ($seed = 1; $seed <= $games; $seed++) {
    $game = newGame(Game::SIDES_FIRST_IS_EMPIRE, seed: $seed, botOption: $bot, rebelOption: $rebel,
        locationValue: $locationValue, map: $map, counterforce: $counterforce,
        deck: (int) key(array_intersect(Game::DECK_FOR_OPTION, $words)));

    for ($guard = 0; $guard < 200; $guard++) {
        if (enterNextTurn($game) === EndScore::class) {
            break;
        }
        $game->playBotTurn($game->toMove());
    }

    $rounds += $game->round();
    foreach ($game->board->towns() as $town) {
        if ($town['winner'] !== null) {
            $towns[$town['winner']]++;
        }
    }

    $empire = $game->bga->playerScore->get($game->playerIdForSide(Rules::EMPIRE));
    $insurgency = $game->bga->playerScore->get($game->playerIdForSide(Rules::INSURGENCY));

    $scores[Rules::EMPIRE] += $empire;
    $scores[Rules::INSURGENCY] += $insurgency;

    // The tie-breaker decides a level score, so there are no draws; count
    // how often it had to, to read beside sim.run's "on tie-breaker".
    $wins[$game->winningSide()]++;
    if ($game->levelOnPoints()) {
        $wins['level']++;
    }

    foreach ($game->bga->tableStats->values as $name => $value) {
        $statTotals[$name] = ($statTotals[$name] ?? 0) + (float) $value;
    }

    if ($seed % 25 === 0) {
        fwrite(STDERR, ".");
    }
}

fwrite(STDERR, "\n");

printf("bots: Empire %s vs Insurgency %s on %s (PHP)\n", $botName, $rebelName, Game::SCENARIO_FOR_MAP[$map]);
printf("  games             %d\n", $games);
printf("  Empire wins       %4d  (%.1f%%)\n", $wins[Rules::EMPIRE], 100 * $wins[Rules::EMPIRE] / $games);
printf("  Insurgency wins   %4d  (%.1f%%)\n", $wins[Rules::INSURGENCY], 100 * $wins[Rules::INSURGENCY] / $games);
printf("  on tie-breaker    %4d  (%.1f%%)  level on points\n", $wins['level'], 100 * $wins['level'] / $games);
printf("\n");
printf("  Empire score      mean %.3f\n", $scores[Rules::EMPIRE] / $games);
printf("  Insurgency score  mean %.3f\n", $scores[Rules::INSURGENCY] / $games);
printf("\n");
printf("  rounds            mean %.2f\n", $rounds / $games);
printf("  towns to Empire   mean %.2f\n", $towns[Rules::EMPIRE] / $games);
printf("  towns to rebels   mean %.2f\n", $towns[Rules::INSURGENCY] / $games);
printf("\n  %.1fs\n", microtime(true) - $started);

// The mean of every table statistic, in stats.jsonc's order — the same table
// `python -m sim.run` prints, so the two engines can be read side by side.
$statsJson = preg_replace('#^\s*//.*$#m', '', (string) file_get_contents(__DIR__ . '/../stats.jsonc'));
printf("\n  table statistics, mean per game\n");
foreach (array_keys(json_decode((string) $statsJson, true)['table']) as $name) {
    printf("    %-32s %8.3f\n", $name, ($statTotals[$name] ?? 0) / $games);
}
