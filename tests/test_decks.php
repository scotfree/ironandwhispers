<?php
/** The rebel deck, game option 108 (data/decks.json). */
declare(strict_types=1);

use Bga\Games\IronAndWhispers\Game;
use Bga\Games\IronAndWhispers\Gpt;
use Bga\Games\IronAndWhispers\Scenario;
use Bga\Games\IronAndWhispers\States\EndScore;

function test_every_value_of_option_108_is_a_deck_that_loads(): void
{
    $options = json_decode((string) preg_replace('#^\s*//.*$#m', '',
        (string) file_get_contents(dirname(__DIR__) . '/gameoptions.jsonc')), true);
    $values = array_map('intval', array_keys($options[(string) Game::OPT_DECK]['values']));
    assertSame($values, [Game::DECK_STANDARD, ...array_keys(Game::DECK_FOR_OPTION)]);

    $standard = Scenario::load('baseline');
    $mixed = newGame(deck: 1)->scenario();
    assertSame([60, 36, 1, 20], [$standard->deckSize(), $standard->totalCardPresence(), $standard->maxCardPresence(), $standard->turns()]);
    assertSame([60, 36, 3, 20], [$mixed->deckSize(), $mixed->totalCardPresence(), $mixed->maxCardPresence(), $mixed->turns()]);
}

function test_a_table_from_before_option_108_plays_the_standard_deck(): void
{
    assertSame(Scenario::load('baseline')->deck, (new Game())->scenario()->deck);
}

function test_the_gpt_rebels_play_a_two_or_a_three_as_a_one(): void
{
    $scenario = Scenario::load('baseline', ['counterforce' => true, 'final_settling' => false, 'location_value' => true]);
    $towns = cfBoard($scenario, ['fenn' => [null, 2, [1]], 'kirn' => [null, 1, []]]);
    $hand = static fn(int ...$values) => array_map(
        static fn(int $v, int $i) => ['id' => $i, 'type' => "influence{$v}", 'presence' => $v], $values, array_keys($values));
    assertSame(Gpt::rebelTurn($scenario, $towns, $hand(1, 0, 1)), Gpt::rebelTurn($scenario, $towns, $hand(3, 0, 2)));
}

function test_whole_games_with_another_deck_finish(): void
{
    $pairs = [
        [Game::BOT_GPT, Game::REBEL_GPT], [Game::BOT_AGPT, Game::REBEL_AGPT], [Game::BOT_MONOFORCE, Game::REBEL_MISTFORCE],
        [Game::BOT_MONOLOC, Game::REBEL_MIST2], [Game::BOT_GLOB, Game::REBEL_MIST],
        [Game::BOT_HEURISTIC, Game::REBEL_HEURISTIC], [Game::BOT_GLOB2, Game::REBEL_GPT],
    ];
    foreach (array_keys(Game::DECK_FOR_OPTION) as $deck) {
        foreach ([Game::COUNTERFORCE_OFF, Game::COUNTERFORCE_ON] as $counterforce) {
            foreach ($pairs as [$empire, $rebels]) {
                $game = newGame(seed: 3, botOption: $empire, rebelOption: $rebels,
                    locationValue: Game::LOCATION_VALUE_ON, counterforce: $counterforce, deck: $deck);
                $state = null;
                for ($guard = 0; $guard < 100 && $state !== EndScore::class; $guard++) {
                    $state = enterNextTurn($game);
                    if ($state !== EndScore::class) {
                        $game->playBotTurn($game->toMove());
                    }
                }
                assertSame(EndScore::class, $state, "deck {$deck}, bots {$empire} and {$rebels} did not end");
                assertTrue($game->round() <= $game->scenario()->turns() + 1, 'the game outlasted the deck');
            }
        }
    }
}
