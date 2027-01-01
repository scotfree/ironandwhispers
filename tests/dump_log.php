<?php
/**
 * Play one bot game and write its notifications as BGA would log them, so the
 * simulator can replay a whole PHP game and check every step:
 *
 *   php tests/dump_log.php monoforce mistforce 7 counterforce > /tmp/log.json
 *   sim/.venv/bin/python -m sim.replay /tmp/log.json
 *
 * Bots as in selfplay.php, then a seed, then `counterforce` or `-`, then a deck of data/decks.json. Locations always score. Parity fixtures
 * compare one decision at a time; this compares what the turns then did.
 */
declare(strict_types=1);
require_once __DIR__ . '/support/bootstrap.php';

use Bga\Games\IronAndWhispers\Game;
use Bga\Games\IronAndWhispers\States\EndScore;

const EMPIRES = ['glob' => Game::BOT_GLOB, 'heuristic' => Game::BOT_HEURISTIC, 'monoloc' => Game::BOT_MONOLOC,
    'gpt' => Game::BOT_GPT, 'agpt' => Game::BOT_AGPT, 'monoforce' => Game::BOT_MONOFORCE];
const REBELS = ['mist' => Game::REBEL_MIST, 'heuristic' => Game::REBEL_HEURISTIC, 'mist2' => Game::REBEL_MIST2,
    'gpt' => Game::REBEL_GPT, 'agpt' => Game::REBEL_AGPT, 'mistforce' => Game::REBEL_MISTFORCE];

$game = newGame(seed: (int) ($argv[3] ?? 1), botOption: EMPIRES[$argv[1] ?? 'glob'],
    rebelOption: REBELS[$argv[2] ?? 'mist'], locationValue: Game::LOCATION_VALUE_ON,
    counterforce: ($argv[4] ?? '') === 'counterforce' ? Game::COUNTERFORCE_ON : Game::COUNTERFORCE_OFF,
    deck: (int) array_search($argv[5] ?? '', Game::DECK_FOR_OPTION, true));
while (enterNextTurn($game) !== EndScore::class) {
    $game->playBotTurn($game->toMove());
}

$packets = [];
foreach ($game->bga->notify->sent as $i => $note) {
    $packets[] = ['packet_id' => $i + 1, 'table_id' => 0,
        'data' => [['type' => $note['name'], 'args' => $note['args']]]];
}
echo json_encode(['data' => ['logs' => $packets]], JSON_THROW_ON_ERROR), "\n";
