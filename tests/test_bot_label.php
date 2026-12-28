<?php
/**
 * The bot's name and version in the game log (Game::botLabel).
 *
 * A log does not hold the table's options, so this is the only record of what
 * was played against.
 */
declare(strict_types=1);

use Bga\Games\IronAndWhispers\BotCode;
use Bga\Games\IronAndWhispers\Game;
use Bga\Games\IronAndWhispers\GptWeights;
use Bga\Games\IronAndWhispers\Rules;

/** The labels on one kind of notification, without repeats. */
function botLabels(Game $game, string $name): array
{
    return array_values(array_unique(array_map(
        static fn(array $note) => $note['args']['bot'], $game->bga->notify->of($name),
    ), SORT_REGULAR));
}

function test_bot_code_stamp_is_built_from_the_bots_as_they_stand(): void
{
    $source = '';
    foreach (['Bots.php', 'Gpt.php', 'GptChooser.php', 'Rules.php'] as $file) {
        $source .= (string) file_get_contents(dirname(__DIR__) . "/modules/php/{$file}");
    }
    assertSame(substr(sha1($source), 0, 8), BotCode::STAMP, 'the bots have changed: run npm run build');
}

function test_every_bot_turn_says_which_bot_and_which_weights(): void
{
    $game = newGame(botOption: Game::BOT_MONOFORCE, rebelOption: Game::REBEL_GPT,
        locationValue: Game::LOCATION_VALUE_ON, counterforce: Game::COUNTERFORCE_ON);
    $game->playBotTurn(Rules::INSURGENCY);
    $game->playBotTurn(Rules::EMPIRE);

    $weights = GptWeights::REBEL_COUNTERFORCE;
    assertSame([['name' => 'gpt', 'code' => BotCode::STAMP, 'weights' => "{$weights['source']} {$weights['exported']}"]],
        botLabels($game, 'cardsPlaced'));
    assertSame([['name' => 'monoforce', 'code' => BotCode::STAMP, 'weights' => null]], botLabels($game, 'empireMoved'));
}

function test_a_zombie_is_named_for_the_bot_it_plays_and_a_person_for_none(): void
{
    $game = newGame(botOption: Game::BOT_HEURISTIC, rebelOption: Game::REBEL_HEURISTIC);
    $game->playZombieTurn(Rules::INSURGENCY, playerFor($game, Rules::INSURGENCY), true);
    assertSame(['mist2'], array_column(botLabels($game, 'cardsPlaced'), 'name'));

    $game->applyEmpireTurn([], [], null, [], playerFor($game, Rules::EMPIRE));
    assertSame([null], botLabels($game, 'empireMoved'));
}
