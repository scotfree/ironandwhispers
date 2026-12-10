<?php
/**
 * The bots, and the solo game they make possible.
 *
 * These also serve as a check on the port that unit tests cannot give: two bots
 * playing each other exercise every rule in combination, hundreds of times, and
 * the invariants at the end are the same ones sim/test_engine.py asserts.
 * tests/selfplay.php runs the same thing at volume and reports the win rate,
 * which should sit near the simulator's.
 */
declare(strict_types=1);

use Bga\Games\IronAndWhispers\Bots;
use Bga\Games\IronAndWhispers\Game;
use Bga\Games\IronAndWhispers\Rules;
use Bga\Games\IronAndWhispers\Scenario;
use Bga\Games\IronAndWhispers\States\EndScore;

// -- what the Empire bot is allowed to think --------------------------------

function test_the_empire_bot_reads_only_what_is_face_up(): void
{
    $scenario = Scenario::load('baseline');
    $card = fn(int $id, string $type) => [
        'id' => $id,
        'type' => $type,
        'presence' => $scenario->presenceOf($type),
        'seen' => false,
    ];

    // A town holding four presence cards, none of them turned over. The bot
    // must not be able to tell it apart from four dummies.
    $hidden = [
        'a' => ['neighbors' => [], 'troops' => 0, 'resolved' => false,
                'pile' => [$card(1, 'influence1'), $card(2, 'influence1'),
                           $card(3, 'influence1'), $card(4, 'influence1')],
                'revealed' => []],
    ];
    $bluff = $hidden;
    $bluff['a']['pile'] = [$card(1, 'influence0'), $card(2, 'influence0'),
                           $card(3, 'influence0'), $card(4, 'influence0')];

    $realEstimate = Bots::estimate(Bots::belief($scenario, $hidden), $hidden['a']);
    $bluffEstimate = Bots::estimate(Bots::belief($scenario, $bluff), $bluff['a']);

    assertSame(
        $realEstimate,
        $bluffEstimate,
        'a face-down pile of gold and a face-down pile of nothing must look identical',
    );
}

function test_turning_cards_over_moves_the_estimate(): void
{
    $scenario = Scenario::load('baseline');
    $card = fn(int $id, string $type) => [
        'id' => $id, 'type' => $type, 'presence' => $scenario->presenceOf($type), 'seen' => true,
    ];

    $town = ['neighbors' => [], 'troops' => 0, 'resolved' => false, 'pile' => [], 'revealed' => []];

    $unknown = $town;
    $unknown['pile'] = [$card(1, 'influence1'), $card(2, 'influence1')];

    $read = $town;
    $read['revealed'] = [$card(1, 'influence1'), $card(2, 'influence1')];

    $scenarioTowns = ['a' => $read];
    assertSame(
        2.0,
        Bots::estimate(Bots::belief($scenario, $scenarioTowns), $read),
        'two presence cards face up are worth exactly two',
    );
    assertTrue(
        Bots::estimate(Bots::belief($scenario, ['a' => $unknown]), $unknown) < 2.0,
        'the same two face down are only worth the deck average',
    );
}

// -- solo -------------------------------------------------------------------

function test_a_solo_game_gives_the_bot_the_other_side(): void
{
    $game = newSoloGame(Game::SIDES_FIRST_IS_EMPIRE);

    assertTrue($game->isSolo());
    assertSame(Rules::EMPIRE, $game->sideForPlayer(P_ONE));
    assertSame(Rules::INSURGENCY, $game->sideForPlayer(Game::BOT_PLAYER_ID));
    assertSame(Game::BOT_PLAYER_ID, $game->playerIdForSide(Rules::INSURGENCY));

    $insurgencySolo = newSoloGame(Game::SIDES_FIRST_IS_INSURGENCY);
    assertSame(Rules::INSURGENCY, $insurgencySolo->sideForPlayer(P_ONE));
    assertSame(Rules::EMPIRE, $insurgencySolo->sideForPlayer(Game::BOT_PLAYER_ID));
}

function test_the_bot_takes_its_turn_before_the_human_is_asked(): void
{
    // The human is the Empire, so the Insurgency bot opens. By the time the
    // human is activated the cards are already down.
    $game = newSoloGame(Game::SIDES_FIRST_IS_EMPIRE);
    $next = enterNextTurn($game);

    assertSame(
        \Bga\Games\IronAndWhispers\States\Resolve::class,
        $next,
        'the human is asked to resolve first — it garrisons towns it could close',
    );
    assertSame(P_ONE, $game->gamestate->activePlayerId, 'and it is the human who is active');

    $placed = 0;
    foreach ($game->board->towns() as $town) {
        $placed += Rules::townCardCount($town);
    }
    assertSame($game->scenario()->handSize, $placed, 'the bot placed its whole hand first');
}

function test_game_option_102_chooses_which_rebel_bot_plays(): void
{
    // A routing test, not a behaviour one: the two bots play the same opening
    // board differently, so if the option were ignored every seed would come
    // out identical. Mist is deterministic; the heuristic scatters at random.
    $opening = static function (int $rebelOption, int $seed): array {
        $game = newSoloGame(Game::SIDES_FIRST_IS_EMPIRE, seed: $seed, rebelOption: $rebelOption);
        enterNextTurn($game);

        $placed = [];
        foreach ($game->board->towns() as $townId => $town) {
            $count = Rules::townCardCount($town);
            if ($count > 0) {
                $placed[$townId] = $count;
            }
        }
        return $placed;
    };

    $differs = false;
    for ($seed = 1; $seed <= 5; $seed++) {
        if ($opening(Game::REBEL_MIST, $seed) !== $opening(Game::REBEL_HEURISTIC, $seed)) {
            $differs = true;
        }
    }

    assertTrue($differs, 'option 102 made no difference — both sides played the same bot');
}

function test_the_bot_scores_without_a_player_row(): void
{
    // The bot has no row in `player`, so its points go to a global. If that
    // were wrong, scoring would either vanish or blow up on a missing row.
    $game = newSoloGame(Game::SIDES_FIRST_IS_INSURGENCY, seed: 4);
    playSoloGame($game);

    $captured = 0;
    $beaten = 0;
    foreach ($game->board->towns() as $town) {
        if ($town['winner'] === Rules::EMPIRE) {
            $captured += $town['resolvedCardPresence'];
        } else {
            $beaten += $town['resolvedTroopPresence'];
        }
    }

    // The bot is the Empire here, so its score is the presence it captured and
    // the human seat's is what it beat plus anything it starved.
    $total = $game->botScore() + $game->bga->playerScore->get(P_ONE);
    assertTrue($total >= $captured + $beaten, 'nothing scored goes unaccounted for');
    assertSame($captured, $game->botScore(), 'the Empire scores what it captured');
    // Somebody scored, so the global the bot's points live in was really used.
    // Asserting the *bot* scored would be asserting a game outcome, which moves
    // whenever the parameters do.
    assertTrue($total > 0, 'points were banked somewhere');
}

/** Drive a solo game to the end, playing the human side with the same bot. */
function playSoloGame(Game $game): void
{
    for ($guard = 0; $guard < 200; $guard++) {
        $next = enterNextTurn($game);
        if ($next === EndScore::class) {
            return;
        }
        // The human seat is played by the bot too, so the test needs no policy
        // of its own and exercises both bots.
        $game->playBotTurn($game->toMove());
    }
    throw new AssertionFailed('solo game failed to terminate');
}

// -- bots against each other ------------------------------------------------

function test_bots_play_whole_games_without_breaking_a_rule(): void
{
    for ($seed = 1; $seed <= 20; $seed++) {
        $game = newGame(Game::SIDES_FIRST_IS_EMPIRE, seed: $seed);

        for ($guard = 0; $guard < 200; $guard++) {
            $next = enterNextTurn($game);
            if ($next === EndScore::class) {
                break;
            }
            $game->playBotTurn($game->toMove());
        }

        $presence = 0;
        foreach ($game->board->towns() as $townId => $town) {
            assertTrue(
                $town['resolved'] || Rules::townIsUncontested($town),
                "seed {$seed}: {$townId} had something in it and was left unresolved",
            );
            $presence += $town['resolvedCardPresence'];
        }

        // A game can now end before the deck does: the board can run out, and
        // so can the Empire, which at these parameters it usually does. The
        // conservation check still has to hold either way.
        assertTrue(
            $presence <= $game->scenario()->totalCardPresence(),
            "seed {$seed}: more presence resolved than exists",
        );
        if ($game->board->deckCount() === 0) {
            assertSame(
                $game->scenario()->totalCardPresence(),
                $presence,
                "seed {$seed}: a game that ran the clock out places and counts every card",
            );
        }
    }
}
