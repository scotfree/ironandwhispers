<?php
/**
 * The game as the server actually runs it: setup, the two turn states, the
 * hidden-information boundary, and a full game end to end.
 *
 * These run against the real dbmodel.sql through SQLite, so a schema change
 * that breaks a query breaks a test here rather than on the Studio.
 */
declare(strict_types=1);

use Bga\GameFramework\GameResult\GameResult;

use Bga\GameFramework\UserException;
use Bga\Games\IronAndWhispers\Game;
use Bga\Games\IronAndWhispers\Rules;
use Bga\Games\IronAndWhispers\States\EmpireTurn;
use Bga\Games\IronAndWhispers\States\EndScore;
use Bga\Games\IronAndWhispers\States\InsurgencyTurn;
use Bga\Games\IronAndWhispers\States\NextTurn;
use Bga\Games\IronAndWhispers\States\Resolve;

/** What the scenario says Everlan starts with. Derived, not written down. */
function startingGarrison(Game $game, string $townId = 'everlan'): int
{
    return $game->scenario()->empireStart[$townId];
}

// -- setup ------------------------------------------------------------------

function test_setup_builds_the_map_the_deck_and_the_garrison(): void
{
    $game = newGame();
    $towns = $game->board->towns();

    assertSame(count($game->scenario()->towns), count($towns), 'a row for every location on the map');
    assertSame($game->scenario()->deckSize(), $game->board->deckCount(), 'the whole deck, which is the clock');
    assertSame(startingGarrison($game), $towns['everlan']['troops'], 'empire_start garrisons Everlan');
    assertSame(1, $towns['belmar']['troops'], 'and its neighbour, so it starts connected');
    assertSame(0, $towns['ashford']['troops']);
    assertSame(0, count($game->board->hand()), 'the hand is drawn in NextTurn, not at setup');
    assertSame(Rules::INSURGENCY, $game->toMove(), 'the scenario says the Insurgency opens');
}

function test_option_106_chooses_the_map(): void
{
    $game = newGame(map: Game::MAP_TWO_VALLEYS);
    assertSame('twovalleys', $game->scenario()->mapId);
    $towns = $game->board->towns();
    assertSame(array_keys($game->scenario()->towns), array_keys($towns), 'the board is built from it');
    foreach ($game->scenario()->empireStart as $townId => $troops) {
        assertSame($troops, $towns[$townId]['troops'], "{$townId} garrisoned from twovalleys.json");
    }

    $sent = datasFor($game, P_ONE)['scenario'];
    assertSame('twovalleys', $sent['id'], 'and the client is told which');
    assertSame(array_keys($game->scenario()->towns), array_keys($sent['towns']));
    assertSame($game->scenario()->edges, $sent['edges']);
}

function test_without_option_106_the_map_is_twelve_towns(): void
{
    // A table created before the option existed has no value for it at all.
    $game = new Game();
    assertSame(null, $game->bga->tableOptions->get(Game::OPT_MAP));
    assertSame('grid12', $game->scenario()->mapId);
}

function test_every_value_of_option_106_names_a_scenario_that_loads(): void
{
    $options = json_decode((string) preg_replace('#^\s*//.*$#m', '',
        (string) file_get_contents(dirname(__DIR__) . '/gameoptions.jsonc')), true);
    $values = array_map('intval', array_keys($options[(string) Game::OPT_MAP]['values']));
    assertSame($values, array_keys(Game::SCENARIO_FOR_MAP), 'gameoptions.jsonc and Game agree');
    foreach (Game::SCENARIO_FOR_MAP as $scenarioId) {
        \Bga\Games\IronAndWhispers\Scenario::load($scenarioId);
    }
}

function test_the_side_assignment_option_decides_who_is_who(): void
{
    $empireFirst = newGame(Game::SIDES_FIRST_IS_EMPIRE);
    assertSame(Rules::EMPIRE, $empireFirst->sideForPlayer(P_ONE));
    assertSame(Rules::INSURGENCY, $empireFirst->sideForPlayer(P_TWO));

    $insurgencyFirst = newGame(Game::SIDES_FIRST_IS_INSURGENCY);
    assertSame(Rules::INSURGENCY, $insurgencyFirst->sideForPlayer(P_ONE));
    assertSame(Rules::EMPIRE, $insurgencyFirst->sideForPlayer(P_TWO));
}

function test_the_opening_turn_draws_a_full_hand_for_the_insurgency(): void
{
    $game = newGame();
    $next = enterNextTurn($game);

    $handSize = $game->scenario()->handSize;

    assertSame(InsurgencyTurn::class, $next);
    assertSame($handSize, count($game->board->hand()), 'hand_size cards');
    assertSame(60 - $handSize, $game->board->deckCount());
    assertSame(
        $game->playerIdForSide(Rules::INSURGENCY),
        $game->gamestate->activePlayerId,
        'seat order does not decide who starts; the scenario does',
    );
}

/**
 * Place the whole hand into one town and hand the turn over, so the pile is
 * there at the *start* of a later turn — which is when resolution is judged.
 */
function seedTown(Game $game, string $townId): void
{
    enterNextTurn($game);
    insurgencyTurn($game)->actCommitTurn(
        [$townId => $game->board->handCardIds()],
        '0',
        $game->playerIdForSide(Rules::INSURGENCY),
    );
}

// -- the Insurgency turn ----------------------------------------------------

function test_the_insurgency_must_empty_its_hand(): void
{
    $game = newGame();
    enterNextTurn($game);
    $hand = $game->board->handCardIds();
    $insurgency = $game->playerIdForSide(Rules::INSURGENCY);

    assertThrows(
        UserException::class,
        fn() => insurgencyTurn($game)->actCommitTurn(
            ['ashford' => array_slice($hand, 0, count($hand) - 1)],
            '0',
            $insurgency,
        ),
        'Decision 6: the whole hand goes out every turn',
    );
}

function test_placed_cards_land_on_top_in_the_order_given(): void
{
    $game = newGame();
    enterNextTurn($game);
    $hand = $game->board->handCardIds();
    $insurgency = $game->playerIdForSide(Rules::INSURGENCY);

    insurgencyTurn($game)->actCommitTurn(
        ['ashford' => array_slice($hand, 0, 2), 'belmar' => array_slice($hand, 2)],
        '0',
        $insurgency,
    );

    $towns = $game->board->towns();
    assertSame(
        [$hand[1], $hand[0]],
        array_column($towns['ashford']['pile'], 'id'),
        'cards go on one at a time, so the last one given is on top',
    );
    assertSame(count($hand) - 2, count($towns['belmar']['pile']));
    assertSame(0, count($game->board->hand()), 'the hand is empty afterwards');
    assertSame(Rules::EMPIRE, $game->toMove());
}

function test_a_town_cannot_be_resolved_on_the_turn_it_was_seeded(): void
{
    // Decision 4: resolution happens first, against the board as the Empire
    // left it. Otherwise a turn is "place exactly enough, then cash out".
    // The phase order enforces this on its own now — the resolution is taken
    // and applied before the hand is offered — so what is left to check is that
    // an empty town cannot be resolved when that phase runs.
    $game = newGame();

    assertSame(
        InsurgencyTurn::class,
        enterNextTurn($game),
        'nothing is seeded yet, so there is no resolution phase to sit through',
    );

    assertThrows(
        UserException::class,
        fn() => resolvePhase($game)->actResolve('ashford'),
        'Decision 5: presence is required, and the cards are still in hand',
    );
}

function test_a_town_seeded_last_turn_may_be_resolved(): void
{
    $game = newGame();
    seedTown($game, 'ashford');

    // The Empire's turn passes, then the Insurgency cashes what was already there.
    enterNextTurn($game);
    empireTurn($game)->actCommitTurn([], [], [], '0', $game->playerIdForSide(Rules::EMPIRE));

    assertSame(Resolve::class, enterNextTurn($game), 'there is something to resolve');
    assertSame(InsurgencyTurn::class, resolvePhase($game)->actResolve('ashford'));
    insurgencyTurn($game)->actCommitTurn(
        ['belmar' => $game->board->handCardIds()],
        '0',
        $game->playerIdForSide(Rules::INSURGENCY),
    );

    $towns = $game->board->towns();
    assertTrue($towns['ashford']['resolved']);
    assertSame(Rules::INSURGENCY, $towns['ashford']['winner'], 'undefended, so any presence takes it');
}

function test_the_insurgency_cannot_resolve_a_town_it_is_not_in(): void
{
    $game = newGame();
    seedTown($game, 'ashford');
    enterNextTurn($game);
    empireTurn($game)->actCommitTurn([], [], [], '0', $game->playerIdForSide(Rules::EMPIRE));
    enterNextTurn($game);

    assertSame(
        ['ashford'],
        resolvePhase($game)->getArgs()['resolvable'],
        'only the town it actually stands in is offered',
    );
    assertThrows(
        UserException::class,
        fn() => resolvePhase($game)->actResolve('coldwater'),
        'Decision 5: presence is required to declare',
    );
}

// -- the resolution phase ---------------------------------------------------

function test_a_resolved_town_takes_no_more_cards_that_turn(): void
{
    // The phase used to be staged with the rest of the turn, so the client had
    // to forbid placing into the town being resolved and could not say why.
    // Now the town is simply closed by the time the hand is offered.
    $game = newGame();
    seedTown($game, 'ashford');
    enterNextTurn($game);
    empireTurn($game)->actCommitTurn([], [], [], '0', $game->playerIdForSide(Rules::EMPIRE));
    enterNextTurn($game);
    resolvePhase($game)->actResolve('ashford');

    $insurgency = $game->playerIdForSide(Rules::INSURGENCY);
    assertFalse(
        in_array('ashford', insurgencyTurn($game)->getArgs()['openTowns'], true),
        'a resolved town is not on offer',
    );
    assertThrows(
        UserException::class,
        fn() => insurgencyTurn($game)->actCommitTurn(
            ['ashford' => $game->board->handCardIds()],
            '0',
            $insurgency,
        ),
    );
}

function test_a_garrison_that_wins_its_town_may_still_march_out_of_it(): void
{
    // The staged version could not allow this: it did not know whether those
    // troops would survive the resolution, so it forbade the march. Resolving
    // first settles it, and a garrison that held its town is free to leave.
    $game = newGame();
    enterNextTurn($game);
    $hand = $game->board->handCardIds();
    $insurgency = $game->playerIdForSide(Rules::INSURGENCY);
    $empire = $game->playerIdForSide(Rules::EMPIRE);

    // One card into Everlan, where two troops stand: the Empire takes it.
    insurgencyTurn($game)->actCommitTurn(
        ['everlan' => array_slice($hand, 0, 1), 'joss' => array_slice($hand, 1)],
        '0',
        $insurgency,
    );
    enterNextTurn($game);
    resolvePhase($game)->actResolve('everlan');

    $towns = $game->board->towns();
    assertSame(Rules::EMPIRE, $towns['everlan']['winner']);
    assertSame(startingGarrison($game), $towns['everlan']['troops'], 'the winner keeps its garrison');

    empireTurn($game)->actCommitTurn(
        [],
        [['from' => 'everlan', 'to' => 'draymoor', 'count' => 1]],
        [],
        '0',
        $empire,
    );

    $towns = $game->board->towns();
    assertSame(startingGarrison($game) - 1, $towns['everlan']['troops']);
    assertSame(1, $towns['draymoor']['troops'], 'it marched out of the town it just won');
}

/** Every town but Everlan closed, Everlan seeded and garrisoned, the Empire to resolve. */
function lastTownGame(): Game
{
    $game = newGame();
    seedTown($game, 'everlan');
    foreach ($game->board->towns() as $townId => $town) {
        if ($townId !== 'everlan') {
            $game->resolveTown($townId, null);
        }
    }
    return $game;
}

function test_the_final_turn_plays_out_after_the_last_town_is_resolved(): void
{
    // Decision 1 still ends the game when the board runs out, but at the end
    // of the turn that closed it, not in the middle (2026-10-06).
    $game = lastTownGame();
    assertSame(Resolve::class, enterNextTurn($game));
    assertSame(EmpireTurn::class, resolvePhase($game)->actResolve('everlan'));
    empireTurn($game)->actCommitTurn([], [], [], '0', $game->playerIdForSide(Rules::EMPIRE));
    assertSame(EndScore::class, enterNextTurn($game), 'and then nothing is left to play for');
}

function test_troops_under_notice_still_starve_on_the_final_turn(): void
{
    // Tables 974986 and 976296: a garrison warned the turn before, the Empire
    // resolved the last town, and the game ended before attrition — the rebels
    // never scored troops the simulator starves.
    $game = lastTownGame();
    $empire = $game->playerIdForSide(Rules::EMPIRE);
    $game->board->adjustTroops(['everlan' => 3]);
    $shortfall = Rules::attritionPlan($game->board->towns(), $game->scenario()->supplyPerTroop, []);
    $over = array_sum($shortfall);
    assertTrue($over > 0, 'the army is over its ceiling');
    $game->board->setStarving($shortfall);
    $troopsBefore = array_sum(array_column($game->board->towns(), 'troops'));

    enterNextTurn($game);
    resolvePhase($game)->actResolve('everlan');
    // Seeded with the opening hand, which the bigger garrison beats.
    assertSame(Rules::EMPIRE, $game->board->towns()['everlan']['winner']);
    $rebelsBefore = $game->scoreForSide(Rules::INSURGENCY);

    empireTurn($game)->actCommitTurn([], [], $shortfall, '0', $empire);

    assertSame($troopsBefore - $over, array_sum(array_column($game->board->towns(), 'troops')),
        'the shortfall starved');
    assertSame($rebelsBefore + $over * $game->scenario()->unitPresence(),
        $game->scoreForSide(Rules::INSURGENCY), 'and the rebels scored it');
    assertSame(EndScore::class, enterNextTurn($game));
}

function test_resolving_the_last_open_town_ends_the_game(): void
{
    // Decision 1 in miniature: the board can run out before the deck does.
    // When the Empire closes it, its final turn plays out first (above).
    $game = newGame();
    seedTown($game, 'everlan');

    // Close everything but Everlan, which the Empire garrisons and is about to
    // take. It is the Empire to move.
    foreach ($game->board->towns() as $townId => $town) {
        if ($townId !== 'everlan') {
            $game->resolveTown($townId, null);
        }
    }

    assertSame(Resolve::class, enterNextTurn($game));
    assertSame(EmpireTurn::class, resolvePhase($game)->actResolve('everlan'));
    empireTurn($game)->actCommitTurn([], [], [], '0', $game->playerIdForSide(Rules::EMPIRE));
    assertSame(EndScore::class, enterNextTurn($game), 'nothing left to play for');
}

// -- the Empire turn --------------------------------------------------------

function test_the_empire_builds_moves_and_looks(): void
{
    $game = newGame();
    enterNextTurn($game);
    $hand = $game->board->handCardIds();
    $insurgency = $game->playerIdForSide(Rules::INSURGENCY);
    $empire = $game->playerIdForSide(Rules::EMPIRE);

    // Seed Everlan, where the Empire's three troops stand.
    insurgencyTurn($game)->actCommitTurn(['everlan' => $hand], '0', $insurgency);
    enterNextTurn($game);

    $before = array_column($game->board->towns()['everlan']['pile'], 'id');
    $game->bga->notify->clear();

    // Build one, then march out everything above two, so exactly two troops
    // stay put and read — leaving a pile for the Empire to still be ignorant of
    // whatever the starting garrison happens to be.
    $stationary = 2;
    $marched = startingGarrison($game) + 1 - $stationary;

    empireTurn($game)->actCommitTurn(
        ['everlan' => 1],
        [['from' => 'everlan', 'to' => 'draymoor', 'count' => $marched]],
        [],
        '0',
        $empire,
    );

    $towns = $game->board->towns();
    assertSame($stationary, $towns['everlan']['troops'], 'built one, marched the rest out');
    assertSame($marched, $towns['draymoor']['troops']);

    assertSame(
        array_slice($before, 0, $stationary),
        array_column($towns['everlan']['revealed'], 'id'),
        'the troops that stayed put read that many cards off the top',
    );
    assertSame(
        array_slice($before, $stationary),
        array_column($towns['everlan']['pile'], 'id'),
        'and the pile holds only what is still unknown',
    );
}

function test_turning_cards_face_up_is_public(): void
{
    $game = newGame();
    enterNextTurn($game);
    $hand = $game->board->handCardIds();
    $insurgency = $game->playerIdForSide(Rules::INSURGENCY);
    $empire = $game->playerIdForSide(Rules::EMPIRE);

    insurgencyTurn($game)->actCommitTurn(['everlan' => $hand], '0', $insurgency);
    enterNextTurn($game);
    $game->bga->notify->clear();

    empireTurn($game)->actCommitTurn([], [], [], '0', $empire);

    // The cards are face up on the table, so this goes to the room. The
    // Insurgency could compute it anyway: it knows what it placed and troop
    // positions are public.
    $sent = $game->bga->notify->of('cardsRevealed');
    assertSame(1, count($sent));
    assertSame('all', $sent[0]['scope'], 'face up means face up to everyone');
    assertSame(
        startingGarrison($game),
        count($sent[0]['args']['revealed']['everlan']),
        'every stationary troop reads a card',
    );

    foreach ($sent[0]['args']['revealed']['everlan'] as $card) {
        assertTrue($card['type'] !== null, 'and they carry their faces');
    }
}

function test_a_troop_that_marched_in_does_not_look(): void
{
    $game = newGame();
    enterNextTurn($game);
    $hand = $game->board->handCardIds();
    $insurgency = $game->playerIdForSide(Rules::INSURGENCY);
    $empire = $game->playerIdForSide(Rules::EMPIRE);

    insurgencyTurn($game)->actCommitTurn(['belmar' => $hand], '0', $insurgency);
    enterNextTurn($game);
    $game->bga->notify->clear();

    // All three troops march from Everlan into the seeded town.
    empireTurn($game)->actCommitTurn([], [['from' => 'everlan', 'to' => 'belmar', 'count' => 2]], [], '0', $empire);

    assertSame([], $game->bga->notify->of('peekResult'), 'they arrived, so they saw nothing');
}

function test_the_empire_cannot_build_where_it_has_no_presence(): void
{
    $game = newGame();
    enterNextTurn($game);
    $hand = $game->board->handCardIds();
    insurgencyTurn($game)->actCommitTurn(['ashford' => $hand], '0', $game->playerIdForSide(Rules::INSURGENCY));
    enterNextTurn($game);

    assertThrows(
        UserException::class,
        fn() => empireTurn($game)->actCommitTurn(['ashford' => 1], [], [], '0', $game->playerIdForSide(Rules::EMPIRE)),
    );
}

function test_the_winner_keeps_its_commitment_and_takes_the_losers(): void
{
    $game = newGame();
    enterNextTurn($game);
    $hand = $game->board->handCardIds();
    $insurgency = $game->playerIdForSide(Rules::INSURGENCY);
    $empire = $game->playerIdForSide(Rules::EMPIRE);

    insurgencyTurn($game)->actCommitTurn(['everlan' => array_slice($hand, 0, 2), 'belmar' => array_slice($hand, 2)], '0', $insurgency);
    enterNextTurn($game);
    resolvePhase($game)->actResolve('everlan');
    empireTurn($game)->actCommitTurn([], [], [], '0', $empire);

    $towns = $game->board->towns();
    assertTrue($towns['everlan']['resolved']);
    assertSame(Rules::EMPIRE, $towns['everlan']['winner']);
    assertSame(startingGarrison($game), $towns['everlan']['troops'], 'the winner keeps its garrison');
    assertSame(
        startingGarrison($game) * $game->scenario()->unitPresence(),
        $towns['everlan']['resolvedTroopPresence'],
        'the whole garrison, whatever a troop is worth',
    );
    assertSame(0, Rules::townCardCount($towns['everlan']), "the loser's cards are taken");
    assertSame(
        $towns['everlan']['resolvedCardPresence'],
        $game->bga->playerScore->get($empire),
        'the Empire banks the presence it suppressed, nothing more',
    );
}

function test_with_option_103_the_winner_also_banks_the_location(): void
{
    // Issue #1. Same resolution as above, with the table scoring locations:
    // the Empire banks the presence it suppressed and Everlan's value besides,
    // and the notification reports the two apart.
    $game = newGame(locationValue: Game::LOCATION_VALUE_ON);
    enterNextTurn($game);
    $hand = $game->board->handCardIds();
    $insurgency = $game->playerIdForSide(Rules::INSURGENCY);
    $empire = $game->playerIdForSide(Rules::EMPIRE);

    insurgencyTurn($game)->actCommitTurn(['everlan' => array_slice($hand, 0, 2), 'belmar' => array_slice($hand, 2)], '0', $insurgency);
    enterNextTurn($game);
    $game->bga->notify->clear();
    resolvePhase($game)->actResolve('everlan');

    $value = $game->scenario()->towns['everlan']['value'];
    $args = $game->bga->notify->of('townResolved')[0]['args'];
    assertSame($value, $args['locationPoints']);
    assertSame(
        $game->board->towns()['everlan']['resolvedCardPresence'] + $value,
        $game->bga->playerScore->get($empire),
        'presence and the location',
    );
    assertSame(true, datasFor($game, $empire)['locationValue'], 'the client is told');
}

function test_without_option_103_the_scenario_decides(): void
{
    $game = newGame();
    unset($game->bga->tableOptions->values[Game::OPT_LOCATION_VALUE]);
    assertSame($game->scenario()->locationValue, $game->scoresLocations(), 'a table from before the option existed');
}

// -- progression -----------------------------------------------------------------

function test_progression_follows_whichever_clock_is_further_along(): void
{
    // Logged games end on the board around turn 10 of 20; counting rounds alone
    // showed half way at the end.
    $game = newGame();
    assertSame(0, $game->getGameProgression(), 'nothing played');

    $towns = array_keys($game->board->towns());
    foreach (array_slice($towns, 0, intdiv(count($towns), 2)) as $townId) {
        $game->resolveTown($townId, null);
    }
    assertSame(50, $game->getGameProgression(), 'half the board resolved on round 1');
}

// -- holding cards (option 104) ------------------------------------------------

function test_with_holding_the_rebels_keep_what_they_do_not_place(): void
{
    $game = newGame(rebelsHold: Game::REBELS_HOLD_ON);
    $insurgency = $game->playerIdForSide(Rules::INSURGENCY);
    $empire = $game->playerIdForSide(Rules::EMPIRE);
    $handSize = $game->scenario()->handSize;

    enterNextTurn($game);
    $hand = $game->board->handCardIds();
    insurgencyTurn($game)->actCommitTurn(['ashford' => [$hand[0]]], '0', $insurgency);
    assertSame($handSize - 1, count($game->board->handCardIds()), 'the rest stays in hand');

    enterNextTurn($game);
    resolvePhaseIfAny($game);
    empireTurn($game)->actCommitTurn([], [], [], '0', $empire);
    enterNextTurn($game);
    assertSame(2 * $handSize - 1, count($game->board->handCardIds()), 'a constant draw on top of what was held');

    resolvePhaseIfAny($game);
    insurgencyTurn($game)->actCommitTurn([], '0', $insurgency);
    assertSame(2 * $handSize - 1, count($game->board->handCardIds()), 'and placing nothing is legal');
}

function test_with_holding_the_game_ends_when_there_is_nothing_to_draw(): void
{
    // The deck is still the clock: holding never lengthens the game.
    $game = newGame(rebelsHold: Game::REBELS_HOLD_ON);
    $insurgency = $game->playerIdForSide(Rules::INSURGENCY);
    $empire = $game->playerIdForSide(Rules::EMPIRE);
    $turns = 0;
    for ($guard = 0; $guard < 200; $guard++) {
        $next = enterNextTurn($game);
        if ($next === EndScore::class) {
            break;
        }
        resolvePhaseIfAny($game);
        if ($game->toMove() === Rules::INSURGENCY) {
            insurgencyTurn($game)->actCommitTurn([], '0', $insurgency);
            $turns++;
        } else {
            empireTurn($game)->actCommitTurn([], [], [], '0', $empire);
        }
    }
    assertSame($game->scenario()->turns(), $turns);
    assertSame($game->scenario()->deckSize(), $game->bga->tableStats->values['cards_unplayed']);
}

// -- the result ----------------------------------------------------------------

/** A solo game with the person on the Empire, scores set by hand, ended. */
function endSoloGame(int $empire, int $rebels): array
{
    $game = newSoloGame(Game::SIDES_FIRST_IS_EMPIRE);
    $game->bga->playerScore->inc(P_ONE, $empire);
    $game->bga->globals->inc(Game::G_BOT_SCORE, $rebels);
    $result = (new EndScore($game))->onEnteringState();
    return [$game, $result];
}

function test_a_solo_game_the_bot_wins_is_reported_as_a_loss(): void
{
    // Table 974986: the Rebels bot won 14-12, and BGA, seeing one player row,
    // called it a win for the person.
    [$game, $result] = endSoloGame(12, 14);
    assertTrue($result instanceof GameResult, 'a solo game hands BGA its result explicitly');
    assertSame(false, $result->win);
    assertSame(12, $result->score, 'the person keeps their real score');
    assertSame(Rules::INSURGENCY, $game->bga->notify->of('finalScore')[0]['args']['winner']);
}

function test_a_solo_game_the_person_wins_is_reported_as_a_win(): void
{
    [, $result] = endSoloGame(14, 12);
    assertSame(true, $result->win);
}

function test_a_level_solo_game_goes_to_the_tie_breaker(): void
{
    // Level at 9, and at the start nobody has won a location: presence on the
    // board decides, the Empire's starting garrison against no agents at all.
    [$game, $result] = endSoloGame(9, 9);
    assertSame(true, $result->win, 'the person is the Empire, ahead on troop presence');
    assertSame(Rules::EMPIRE, $game->bga->notify->of('finalScore')[0]['args']['winner']);
}

function test_the_tie_breaker_counts_locations_then_presence_then_the_empire(): void
{
    $towns = ['a' => ['resolved' => true, 'winner' => Rules::INSURGENCY, 'troops' => 0,
                      'pile' => [], 'revealed' => [['presence' => 1], ['presence' => 0]]],
              'b' => ['resolved' => false, 'winner' => null, 'troops' => 2, 'pile' => [], 'revealed' => []]];
    assertSame([1, 1, 0], Rules::tiebreak($towns, Rules::INSURGENCY, 1));
    assertSame([0, 2, 1], Rules::tiebreak($towns, Rules::EMPIRE, 1));
    assertSame(10100, Rules::tiebreakAux([1, 1, 0]), 'split [10000, 100, 1]');
}

function test_a_two_player_game_records_the_tie_breaker_for_bga(): void
{
    $game = newGame();
    (new EndScore($game))->onEnteringState();
    $empire = $game->playerIdForSide(Rules::EMPIRE);
    assertSame(Rules::tiebreakAux($game->tiebreakFor(Rules::EMPIRE)), $game->bga->playerScoreAux->get($empire));
}

function test_a_two_player_game_still_ranks_itself(): void
{
    $game = newGame();
    $result = (new EndScore($game))->onEnteringState();
    assertSame(99, $result, 'player_score decides, as before');
    assertSame(1, count($game->bga->notify->of('finalScore')), 'and the log still says who won');
}

// -- agreeing to end ---------------------------------------------------------

function test_the_game_ends_when_both_sides_offer(): void
{
    // Not a pass in the turn-skipping sense — skipping would stop the deck
    // draining, and the deck is the clock. This is a standing offer, and two
    // standing offers end the game the way exhaustion does.
    $game = newGame();
    $insurgency = $game->playerIdForSide(Rules::INSURGENCY);
    $empire = $game->playerIdForSide(Rules::EMPIRE);

    enterNextTurn($game);
    insurgencyTurn($game)->actCommitTurn(
        ['ashford' => $game->board->handCardIds()],
        '1',
        $insurgency,
    );

    assertTrue($game->hasOfferedEnd(Rules::INSURGENCY));
    assertFalse($game->endAgreed(), 'one offer is not an agreement');
    assertSame(Resolve::class, enterNextTurn($game), 'so the game carries on');

    resolvePhase($game)->actSkipResolve();
    empireTurn($game)->actCommitTurn([], [], [], '1', $empire);

    assertTrue($game->endAgreed());
    assertSame(EndScore::class, enterNextTurn($game));
    foreach ($game->board->towns() as $townId => $town) {
        assertTrue(
            $town['resolved'] || Rules::townIsUncontested($town),
            "{$townId} had something in it and should have resolved with the rest",
        );
    }
}

function test_an_offer_to_end_stands_until_it_is_withdrawn(): void
{
    $game = newGame();
    $insurgency = $game->playerIdForSide(Rules::INSURGENCY);
    $empire = $game->playerIdForSide(Rules::EMPIRE);

    enterNextTurn($game);
    insurgencyTurn($game)->actCommitTurn(
        ['ashford' => $game->board->handCardIds()],
        '1',
        $insurgency,
    );

    enterNextTurn($game);
    resolvePhase($game)->actSkipResolve();
    empireTurn($game)->actCommitTurn([], [], [], '0', $empire);

    assertTrue($game->hasOfferedEnd(Rules::INSURGENCY), 'still standing a round later');

    enterNextTurn($game);
    resolvePhase($game)->actSkipResolve();
    insurgencyTurn($game)->actCommitTurn(
        ['belmar' => $game->board->handCardIds()],
        '0',
        $insurgency,
    );

    assertFalse($game->hasOfferedEnd(Rules::INSURGENCY), 'and taken down on request');
}

function test_a_solo_game_ends_on_the_persons_offer_alone(): void
{
    // The bot has no opinion to give, so asking it to agree would mean a person
    // could never end a game they had lost interest in.
    $game = newSoloGame(Game::SIDES_FIRST_IS_EMPIRE);
    $empire = $game->playerIdForSide(Rules::EMPIRE);

    $next = enterNextTurn($game);
    if ($next === Resolve::class) {
        resolvePhase($game)->actSkipResolve();
    }
    empireTurn($game)->actCommitTurn([], [], [], '1', $empire);

    assertTrue($game->endAgreed(), 'one person, one offer');
    assertSame(EndScore::class, enterNextTurn($game));
}

// -- attrition ---------------------------------------------------------------

function test_a_starving_network_gets_a_turn_of_grace(): void
{
    // Massing is self-defeating without this: the troops you march in were fed
    // by the towns you marched them out of. The warning turn is what makes it a
    // decision rather than an ambush.
    $game = newGame();
    $empire = $game->playerIdForSide(Rules::EMPIRE);
    $insurgency = $game->playerIdForSide(Rules::INSURGENCY);

    enterNextTurn($game);
    insurgencyTurn($game)->actCommitTurn(['ashford' => $game->board->handCardIds()], '0', $insurgency);

    // Everything into Everlan, and Belmar abandoned — so Belmar's supply leaves
    // the network at the same moment the troops arrive.
    $game->board->adjustTroops(['everlan' => 5, 'belmar' => -1]);

    $massed = startingGarrison($game) + 5;
    // Everlan on its own supports this many; the rest are living on nothing.
    $ceiling = intdiv($game->scenario()->towns['everlan']['supply'], $game->scenario()->supplyPerTroop);
    $doomed = $massed - $ceiling;

    enterNextTurn($game);
    empireTurn($game)->actCommitTurn([], [], [], '0', $empire);

    $towns = $game->board->towns();
    assertSame($massed, $towns['everlan']['troops'], 'a turn of grace before anybody starves');
    assertSame($doomed, $towns['everlan']['starving'], 'but the board says what is coming');
    assertSame(0, $game->bga->playerScore->get($insurgency), 'and nothing is scored yet');

    // Round again, having done nothing about it.
    enterNextTurn($game);
    insurgencyTurn($game)->actCommitTurn(['ashford' => $game->board->handCardIds()], '0', $insurgency);
    enterNextTurn($game);
    // A person chooses where the loss falls, and has to choose all of it.
    empireTurn($game)->actCommitTurn([], [], ['everlan' => $doomed], '0', $empire);

    $towns = $game->board->towns();
    assertSame($ceiling, $towns['everlan']['troops'], 'starved down to what supply can hold');
    assertSame(0, $towns['everlan']['starving'], 'and the warning is spent');
    assertSame(
        $doomed * $game->scenario()->unitPresence(),
        $game->bga->playerScore->get($insurgency),
        'the Insurgency scores every troop that leaves the board',
    );
}

function test_repairing_the_line_during_the_grace_turn_cancels_the_starve(): void
{
    // The mark is a forecast, not a reservation.
    $game = newGame();
    $empire = $game->playerIdForSide(Rules::EMPIRE);
    $insurgency = $game->playerIdForSide(Rules::INSURGENCY);

    enterNextTurn($game);
    insurgencyTurn($game)->actCommitTurn(['ashford' => $game->board->handCardIds()], '0', $insurgency);
    $game->board->adjustTroops(['everlan' => 1, 'belmar' => -1]);

    $massed = startingGarrison($game) + 1;
    $ceiling = intdiv($game->scenario()->towns['everlan']['supply'], $game->scenario()->supplyPerTroop);

    enterNextTurn($game);
    empireTurn($game)->actCommitTurn([], [], [], '0', $empire);
    assertSame(
        $massed - $ceiling,
        $game->board->towns()['everlan']['starving'],
        'more troops than Everlan alone can feed',
    );

    // March two back into Belmar, which brings its supply into the network.
    enterNextTurn($game);
    insurgencyTurn($game)->actCommitTurn(['ashford' => $game->board->handCardIds()], '0', $insurgency);
    enterNextTurn($game);
    empireTurn($game)->actCommitTurn(
        [],
        [['from' => 'everlan', 'to' => 'belmar', 'count' => 2]],
        [],
        '0',
        $empire,
    );

    $towns = $game->board->towns();
    assertSame(
        $massed,
        $towns['everlan']['troops'] + $towns['belmar']['troops'],
        'nobody starved',
    );
    assertSame(0, $towns['everlan']['starving'], 'and the warning is gone');
    assertSame(0, $game->bga->playerScore->get($insurgency));
}

// -- what each side may see -------------------------------------------------

function test_the_empire_sees_pile_heights_but_not_faces(): void
{
    $game = newGame();
    enterNextTurn($game);
    $hand = $game->board->handCardIds();
    $insurgency = $game->playerIdForSide(Rules::INSURGENCY);
    $empire = $game->playerIdForSide(Rules::EMPIRE);

    insurgencyTurn($game)->actCommitTurn(['ashford' => $hand], '0', $insurgency);

    $empireView = datasFor($game, $empire);
    $insurgencyView = datasFor($game, $insurgency);

    assertSame(count($hand), $empireView['towns']['ashford']['pileSize'], 'heights are public');
    foreach ($empireView['towns']['ashford']['pile'] as $card) {
        assertSame(null, $card['type'], 'but no face-down card shows its face');
    }
    assertSame(null, $empireView['hand'], 'and the hand is not the Empire\'s business');

    foreach ($insurgencyView['towns']['ashford']['pile'] as $card) {
        assertTrue($card['type'] !== null, 'the Insurgency placed them, so it sees them all');
    }
}

function test_the_empire_keeps_what_it_has_peeked_at(): void
{
    $game = newGame();
    enterNextTurn($game);
    $hand = $game->board->handCardIds();
    $insurgency = $game->playerIdForSide(Rules::INSURGENCY);
    $empire = $game->playerIdForSide(Rules::EMPIRE);

    // Belmar, not Everlan: its single troop reads one card a turn, so the rest
    // of the pile stays face down and there is something left to be hidden.
    $garrison = startingGarrison($game, 'belmar');
    insurgencyTurn($game)->actCommitTurn(['belmar' => $hand], '0', $insurgency);
    enterNextTurn($game);
    empireTurn($game)->actCommitTurn([], [], [], '0', $empire);

    $view = datasFor($game, $empire);

    assertSame(
        $garrison,
        count($view['towns']['belmar']['revealed']),
        'every stationary troop reads a card',
    );
    assertSame(
        count($hand) - $garrison,
        $view['towns']['belmar']['pileSize'],
        'the rest are still face down',
    );
    assertSame(count($hand), $view['towns']['belmar']['cardCount']);
    foreach ($view['towns']['belmar']['pile'] as $card) {
        assertSame(null, $card['type'], 'and the Empire still cannot see those');
    }
}

function test_a_resolved_pile_is_face_up_to_both_players(): void
{
    $game = newGame();
    seedTown($game, 'ashford');
    enterNextTurn($game);
    empireTurn($game)->actCommitTurn([], [], [], '0', $game->playerIdForSide(Rules::EMPIRE));
    enterNextTurn($game);
    resolvePhase($game)->actResolve('ashford');
    insurgencyTurn($game)->actCommitTurn(
        ['belmar' => $game->board->handCardIds()],
        '0',
        $game->playerIdForSide(Rules::INSURGENCY),
    );

    $view = datasFor($game, $game->playerIdForSide(Rules::EMPIRE));
    assertSame(0, $view['towns']['ashford']['pileSize'], 'nothing left face down');
    foreach ($view['towns']['ashford']['revealed'] as $card) {
        assertTrue($card['type'] !== null, 'Decision 9: resolution makes the deck countable');
    }
}

// -- a whole game -----------------------------------------------------------

/**
 * Play a complete game with deliberately simple policies. The point is not good
 * play — it is that the rules never deadlock and the bookkeeping adds up.
 */
function playFullGame(Game $game): int
{
    $turns = 0;
    while (true) {
        if (++$turns > 500) {
            throw new AssertionFailed('game failed to terminate; check the clock rules');
        }

        $next = enterNextTurn($game);
        if ($next === EndScore::class) {
            return $turns;
        }

        // Both sides pass through the resolution phase before their turn
        // proper. This policy never resolves anything; the bots below do.
        if ($next === Resolve::class) {
            $next = resolvePhase($game)->actSkipResolve();
            if ($next === NextTurn::class) {
                continue;
            }
        }

        $towns = $game->board->towns();
        if ($next === InsurgencyTurn::class) {
            $open = Rules::unresolvedTownIds($towns);
            $placements = [];
            foreach (array_values($game->board->handCardIds()) as $index => $cardId) {
                $placements[$open[$index % count($open)]][] = $cardId;
            }
            insurgencyTurn($game)->actCommitTurn($placements, '0', $game->playerIdForSide(Rules::INSURGENCY));
            continue;
        }

        assertSame(EmpireTurn::class, $next);
        // The Empire side is played by the bot: building correctly now needs to
        // respect production and supply, which is not worth reimplementing here.
        $game->playBotTurn(Rules::EMPIRE);
    }
}

function test_a_full_game_terminates_and_resolves_every_town(): void
{
    $game = newGame(Game::SIDES_FIRST_IS_EMPIRE, seed: 7);
    playFullGame($game);

    $towns = $game->board->towns();
    foreach ($towns as $townId => $town) {
        assertTrue(
            $town['resolved'] || Rules::townIsUncontested($town),
            "{$townId} had something in it and was left unresolved",
        );
    }
    assertSame(
        $game->scenario()->turns() + 1,
        $game->round(),
        'the deck is an exact clock: deck_size / hand_size Insurgency turns',
    );
    assertSame(0, $game->board->deckCount());
    assertSame(0, count($game->board->hand()));
}

function test_a_full_game_on_two_valleys_plays_to_the_end(): void
{
    $game = newGame(Game::SIDES_FIRST_IS_EMPIRE, seed: 7, map: Game::MAP_TWO_VALLEYS);
    playFullGame($game);

    foreach ($game->board->towns() as $townId => $town) {
        assertTrue(
            $town['resolved'] || Rules::townIsUncontested($town),
            "{$townId} had something in it and was left unresolved",
        );
    }
    assertSame(0, $game->board->deckCount());
    $s = $game->bga->tableStats->values;
    assertSame(count($game->scenario()->towns), $s['empire_locations'] + $s['rebels_locations'] + $s['open_locations']);
}

function test_bots_play_a_whole_game_on_two_valleys(): void
{
    $game = newGame(Game::SIDES_FIRST_IS_EMPIRE, seed: 2, botOption: Game::BOT_MONOLOC,
        rebelOption: Game::REBEL_MIST2, locationValue: Game::LOCATION_VALUE_ON, map: Game::MAP_TWO_VALLEYS);
    for ($guard = 0; $guard < 200 && enterNextTurn($game) !== EndScore::class; $guard++) {
        $game->playBotTurn($game->toMove());
    }
    assertTrue($guard < 200, 'the game ended');
}

function test_every_card_is_placed_and_counted(): void
{
    $game = newGame(Game::SIDES_FIRST_IS_EMPIRE, seed: 11);
    playFullGame($game);

    $presence = 0;
    foreach ($game->board->towns() as $town) {
        $presence += $town['resolvedCardPresence'];
    }

    assertSame(0, $game->board->deckCount(), 'the deck is spent');
    assertSame(0, count($game->board->hand()), 'and the hand with it');
    assertSame(
        $game->scenario()->totalCardPresence(),
        $presence,
        'every card was placed somewhere and counted in some resolution',
    );
}

function test_scoring_conserves_what_was_actually_committed(): void
{
    // Total points must equal the sum of losing-side commitments, nothing more.
    $game = newGame(Game::SIDES_FIRST_IS_EMPIRE, seed: 3);
    playFullGame($game);

    $captured = 0;
    $beaten = 0;
    foreach ($game->board->towns() as $town) {
        if ($town['winner'] === Rules::EMPIRE) {
            $captured += $town['resolvedCardPresence'];
        } else {
            $beaten += $town['resolvedTroopPresence'];
        }
    }

    $empireScore = $game->bga->playerScore->get($game->playerIdForSide(Rules::EMPIRE));
    $insurgencyScore = $game->bga->playerScore->get($game->playerIdForSide(Rules::INSURGENCY));

    assertSame($captured, $empireScore, 'the Empire scores exactly the presence it beat');

    // The Insurgency scores every Empire troop that left the board: the ones it
    // beat at a resolution, plus any that starved when a line was cut.
    assertTrue($insurgencyScore >= $beaten);
    assertSame(
        0,
        ($insurgencyScore - $beaten) % $game->scenario()->unitPresence(),
        'the excess is whole troops, starved',
    );
}

function test_no_public_notification_ever_carries_a_hidden_card(): void
{
    $game = newGame(Game::SIDES_FIRST_IS_EMPIRE, seed: 5);
    playFullGame($game);

    foreach ($game->bga->notify->sent as $notification) {
        if ($notification['scope'] !== 'all') {
            continue;
        }
        foreach (['seen', 'hand'] as $key) {
            assertFalse(
                array_key_exists($key, $notification['args']),
                "public notification {$notification['name']} leaks '{$key}'",
            );
        }

        // Placements are announced publicly, but as card ids only: where a card
        // sits is derivable from pile heights, what it is is not.
        foreach ($notification['args']['cards'] ?? [] as $cardIds) {
            foreach ($cardIds as $cardId) {
                assertTrue(is_int($cardId), 'public placements must carry ids, never cards');
            }
        }
    }
}

// -- absent players ---------------------------------------------------------

function test_a_zombie_insurgency_still_empties_its_hand(): void
{
    // The deck is the clock. An Insurgency that stopped placing would stop the
    // game, so the zombie turn has to be a real turn.
    $game = newGame();
    enterNextTurn($game);

    insurgencyTurn($game)->zombie($game->playerIdForSide(Rules::INSURGENCY));

    assertSame(0, count($game->board->hand()));
    assertSame(Rules::EMPIRE, $game->toMove());
}

function test_a_zombie_empire_plays_monolocs_turn(): void
{
    // It used to stand still, which left the other player nothing to play
    // against. Now it is the bot a solo game uses (BGA zombie level 2).
    $game = newGame();
    enterNextTurn($game);
    insurgencyTurn($game)->actCommitTurn(
        ['everlan' => $game->board->handCardIds()],
        '0',
        $game->playerIdForSide(Rules::INSURGENCY),
    );
    enterNextTurn($game);

    empireTurn($game)->zombie($game->playerIdForSide(Rules::EMPIRE));

    $towns = $game->board->towns();
    assertTrue($towns['everlan']['troops'] !== startingGarrison($game), 'it built, marched or claimed');
    assertSame(2, $game->round(), 'and the turn passed and the clock advanced');
}

function test_a_zombie_in_the_resolve_phase_plays_the_whole_turn_resolution_included(): void
{
    // Nothing has happened yet this turn, so the bot's resolution stands:
    // three troops against three cards worth at most one each is certain.
    $game = newGame();
    enterNextTurn($game);
    insurgencyTurn($game)->actCommitTurn(
        ['everlan' => $game->board->handCardIds()],
        '0',
        $game->playerIdForSide(Rules::INSURGENCY),
    );
    assertSame(Resolve::class, enterNextTurn($game));

    $next = resolvePhase($game)->zombie($game->playerIdForSide(Rules::EMPIRE));

    assertSame(NextTurn::class, $next, 'the whole turn is played, not just the phase');
    assertSame(Rules::EMPIRE, $game->board->towns()['everlan']['winner']);
    assertSame(Rules::INSURGENCY, $game->toMove());
}

function test_a_game_of_two_zombies_plays_out_to_the_end(): void
{
    // Every zombie path, end to end, against the real validation: if a bot
    // planned something the rules refuse, applying it would throw here.
    $game = newGame();
    for ($guard = 0; $guard < 200; $guard++) {
        $state = enterNextTurn($game);
        if ($state === EndScore::class) {
            break;
        }
        $player = $game->playerIdForSide($game->toMove());
        match ($state) {
            Resolve::class => resolvePhase($game)->zombie($player),
            InsurgencyTurn::class => insurgencyTurn($game)->zombie($player),
            EmpireTurn::class => empireTurn($game)->zombie($player),
        };
    }
    assertSame(EndScore::class, $state, 'the game ended');
    foreach ($game->board->towns() as $townId => $town) {
        assertTrue($town['resolved'] || Rules::townIsUncontested($town), "{$townId} settled");
    }
}

function test_a_player_who_resolves_and_then_leaves_is_finished_off_by_the_zombie(): void
{
    // A person takes every other resolution phase (resolving or skipping) and
    // the zombie finishes the turn. Seed 1 with this pattern reaches the case
    // that broke: the rebel bot's dropped resolution would have closed the
    // last open location, so it planned to place nothing, and the rules
    // refused a turn that kept the hand back.
    $game = newGame(seed: 1);
    for ($guard = 0; $guard < 200; $guard++) {
        $state = enterNextTurn($game);
        if ($state === EndScore::class) {
            break;
        }
        $side = $game->toMove();
        $player = $game->playerIdForSide($side);
        if ($state === Resolve::class) {
            $legal = Rules::legalResolutions($game->board->towns(), $side);
            $state = $guard % 2 === 0
                ? resolvePhase($game)->actResolve($legal[0])
                : resolvePhase($game)->actSkipResolve();
        }
        match ($state) {
            InsurgencyTurn::class => insurgencyTurn($game)->zombie($player),
            EmpireTurn::class => empireTurn($game)->zombie($player),
            NextTurn::class => null,
        };
    }
    assertSame(EndScore::class, $state, 'the game ended');
}

function test_declining_to_resolve_is_an_action_of_its_own(): void
{
    // "Resolve nothing" used to be an empty string in the committed turn, which
    // had to be normalised before it looked like a request to resolve a town
    // called "". It is now a separate action, and there is no string to get
    // wrong.
    $game = newGame();
    enterNextTurn($game);
    insurgencyTurn($game)->actCommitTurn(
        ['everlan' => $game->board->handCardIds()],
        '0',
        $game->playerIdForSide(Rules::INSURGENCY),
    );

    assertSame(Resolve::class, enterNextTurn($game), 'the Empire stands over a seeded town');
    assertSame(EmpireTurn::class, resolvePhase($game)->actSkipResolve());
    empireTurn($game)->actCommitTurn([], [], [], '0', $game->playerIdForSide(Rules::EMPIRE));

    foreach ($game->board->towns() as $town) {
        assertFalse($town['resolved'], 'nothing should have resolved');
    }
    assertSame(
        startingGarrison($game),
        $game->board->towns()['everlan']['troops'],
        'and nothing should have been raised',
    );
}

function test_a_spectator_sees_only_what_has_been_resolved(): void
{
    $game = newGame();
    seedTown($game, 'ashford');
    enterNextTurn($game);
    empireTurn($game)->actCommitTurn([], [], [], '0', $game->playerIdForSide(Rules::EMPIRE));
    enterNextTurn($game);
    resolvePhase($game)->actResolve('ashford');
    insurgencyTurn($game)->actCommitTurn(
        ['belmar' => $game->board->handCardIds()],
        '0',
        $game->playerIdForSide(Rules::INSURGENCY),
    );

    // Somebody who is not at the table at all.
    $view = datasFor($game, 999999);

    assertSame(null, $view['hand'], 'a spectator is not dealt into anything');
    assertSame(0, $view['towns']['ashford']['pileSize'], 'a resolved town has nothing face down');
    foreach ($view['towns']['ashford']['revealed'] as $card) {
        assertTrue($card['type'] !== null, 'a resolved pile is face up to the room');
    }
    foreach ($view['towns']['belmar']['pile'] as $card) {
        assertSame(null, $card['type'], 'everything else stays face down');
    }
}

function test_the_payload_says_which_side_it_was_built_for(): void
{
    // The client must not work this out from a player id. It did, once, and an
    // Insurgency that failed the lookup was shown a spectator's view of its own
    // hand.
    $game = newGame(Game::SIDES_FIRST_IS_EMPIRE);

    assertSame(Rules::EMPIRE, datasFor($game, P_ONE)['you']);
    assertSame(Rules::INSURGENCY, datasFor($game, P_TWO)['you']);
    assertSame(null, datasFor($game, 999999)['you'], 'a spectator is nobody');
}

function test_the_resolution_notification_says_what_actually_left(): void
{
    // The client rebuilds a town from this, so getting it wrong makes pieces
    // vanish. Only the loser's commitment leaves.
    $game = newGame();
    enterNextTurn($game);
    $hand = $game->board->handCardIds();
    $insurgency = $game->playerIdForSide(Rules::INSURGENCY);
    $empire = $game->playerIdForSide(Rules::EMPIRE);

    // Everlan: two troops, one weak card. The Empire wins and keeps them.
    insurgencyTurn($game)->actCommitTurn(
        ['everlan' => array_slice($hand, 0, 1), 'joss' => array_slice($hand, 1)],
        '0',
        $insurgency,
    );
    enterNextTurn($game);
    $game->bga->notify->clear();
    resolvePhase($game)->actResolve('everlan');
    empireTurn($game)->actCommitTurn([], [], [], '0', $empire);

    $args = $game->bga->notify->of('townResolved')[0]['args'];
    assertSame(Rules::EMPIRE, $args['winner']);
    assertSame(0, $args['troopsLost'], 'the winner loses nothing');
    assertTrue($args['cardsTaken'] > 0, 'and takes the cards');
    assertSame(
        startingGarrison($game),
        $game->board->towns()['everlan']['troops'],
        'the garrison is still there',
    );
}

function test_a_town_the_insurgency_takes_reports_the_troops_lost(): void
{
    // The whole hand into Belmar, where one troop stands, then resolve it on
    // the following turn — resolution is judged before this turn's placements.
    $game = newGame();
    seedTown($game, 'belmar');
    enterNextTurn($game);
    empireTurn($game)->actCommitTurn([], [], [], '0', $game->playerIdForSide(Rules::EMPIRE));
    enterNextTurn($game);
    $game->bga->notify->clear();
    resolvePhase($game)->actResolve('belmar');
    insurgencyTurn($game)->actCommitTurn(
        ['joss' => $game->board->handCardIds()],
        '0',
        $game->playerIdForSide(Rules::INSURGENCY),
    );

    $args = $game->bga->notify->of('townResolved')[0]['args'];
    if ($args['winner'] === Rules::INSURGENCY) {
        assertSame(1, $args['troopsLost'], 'the garrison is what left');
        assertSame(0, $game->board->towns()['belmar']['troops']);
    } else {
        assertSame(0, $args['troopsLost'], 'the Empire held, so nothing of its left');
        assertSame(1, $game->board->towns()['belmar']['troops']);
    }
}

// -- what the client is told about troops -----------------------------------

/**
 * The rebels decide against the board the Empire left, so the board they are
 * shown has to be the board that exists.
 *
 * The specific worry, from a real game: the Empire evacuates a town on its turn
 * and the rebels resolve it on theirs, winning an empty place for nothing. That
 * is a legitimate and interesting outcome — but only if the rebels could *see*
 * it coming. If any notification carried a troop count from before the march,
 * they would be choosing against a garrison that had already gone.
 *
 * `troopsStarved` was exactly that failure and had no client handler at all,
 * which is why both notifications are checked here rather than just the one.
 */
function test_the_move_notification_carries_troops_as_they_stand_afterwards(): void
{
    $game = newGame();
    $empireId = $game->playerIdForSide(Rules::EMPIRE);

    // Empty Belmar, which starts with one troop, into Everlan beside it.
    $game->bga->notify->clear();
    empireTurn($game)->actCommitTurn(
        [],
        [['from' => 'belmar', 'to' => 'everlan', 'count' => 1]],
        [],
        '0',
        $empireId,
    );

    $sent = $game->bga->notify->of('empireMoved');
    assertSame(1, count($sent), 'one move notification per Empire turn');

    $told = $sent[0]['args']['troops'];
    $board = $game->board->towns();
    assertSame(0, $told['belmar'], 'the town the Empire marched out of reads empty');

    foreach ($board as $townId => $town) {
        assertSame(
            $town['troops'],
            $told[$townId],
            "empireMoved disagrees with the board about {$townId}",
        );
    }
}

function test_the_starvation_notification_carries_troops_as_they_stand_afterwards(): void
{
    // Strand a garrison the network cannot feed, then let the grace turn run
    // out. What starves is announced with a full board, because the client has
    // no other way to learn about it.
    $game = newGame();
    $empireId = $game->playerIdForSide(Rules::EMPIRE);
    $towns = $game->board->towns();
    $ceiling = intdiv($towns['ashford']['supply'], $game->scenario()->supplyPerTroop);

    // Ashford touches nothing the Empire holds, so it is a network of one.
    $game->board->adjustTroops(['ashford' => $ceiling + 2]);

    // First Empire turn marks them; the second one takes them.
    empireTurn($game)->actCommitTurn([], [], [], '0', $empireId);
    $game->bga->notify->clear();
    empireTurn($game)->actCommitTurn([], [], ['ashford' => 2], '0', $empireId);

    $sent = $game->bga->notify->of('troopsStarved');
    assertSame(1, count($sent), 'the grace turn expired, so somebody starved');

    $told = $sent[0]['args']['troops'];
    foreach ($game->board->towns() as $townId => $town) {
        assertSame(
            $town['troops'],
            $told[$townId],
            "troopsStarved disagrees with the board about {$townId}",
        );
    }
}

function test_a_page_load_knows_which_town_was_resolved_last(): void
{
    // The board keeps the result line on the most recent resolution only, for
    // whoever missed the announcement — and missing it usually means arriving
    // by page load, so the server has to remember which one it was.
    $game = newGame();
    $playerId = array_key_first(datasFor($game, 0)['players']);

    assertSame('', datasFor($game, (int) $playerId)['lastResolved'], 'nothing resolved yet');

    $game->resolveTown('fenn', null);
    $game->resolveTown('gallow', null);
    assertSame('gallow', datasFor($game, (int) $playerId)['lastResolved']);
}

// -- choosing where starvation falls -------------------------------------------

/** A board where Everlan's garrison has been under notice for a turn. */
function starvingEverlan(): array
{
    $game = newGame();
    $empire = $game->playerIdForSide(Rules::EMPIRE);
    $insurgency = $game->playerIdForSide(Rules::INSURGENCY);

    enterNextTurn($game);
    insurgencyTurn($game)->actCommitTurn(['ashford' => $game->board->handCardIds()], '0', $insurgency);
    $game->board->adjustTroops(['everlan' => 5, 'belmar' => -1]);
    enterNextTurn($game);
    empireTurn($game)->actCommitTurn([], [], [], '0', $empire);   // marked, not yet starved

    enterNextTurn($game);
    insurgencyTurn($game)->actCommitTurn(['ashford' => $game->board->handCardIds()], '0', $insurgency);
    enterNextTurn($game);

    $towns = $game->board->towns();
    $ceiling = intdiv($game->scenario()->towns['everlan']['supply'], $game->scenario()->supplyPerTroop);
    return [$game, $empire, $towns['everlan']['troops'] - $ceiling];
}

function test_a_person_must_choose_every_troop_a_starving_army_loses(): void
{
    [$game, $empire, $doomed] = starvingEverlan();
    $before = $game->board->towns();

    assertThrows(UserException::class,
        fn() => empireTurn($game)->actCommitTurn([], [], [], '0', $empire),
        'choosing nothing is refused');
    assertThrows(UserException::class,
        fn() => empireTurn($game)->actCommitTurn([], [], ['everlan' => $doomed - 1], '0', $empire),
        'choosing too few is refused');
    assertThrows(UserException::class,
        fn() => empireTurn($game)->actCommitTurn([], [], ['everlan' => $doomed + 1], '0', $empire),
        'choosing too many is refused');
    assertThrows(UserException::class,
        fn() => empireTurn($game)->actCommitTurn([], [], ['everlan' => $doomed - 1, 'kirn' => 1], '0', $empire),
        'a loss outside the starving army is refused');

    assertSame($before, $game->board->towns(), 'a refused turn changes nothing');
}

function test_a_starving_armys_losses_fall_where_the_person_put_them(): void
{
    [$game, $empire, $doomed] = starvingEverlan();
    // March one out to Harrow first. Harrow's supply joins the army, which
    // shrinks the shortfall, and the loss can now be split between the two.
    $harrowFeeds = intdiv($game->scenario()->towns['harrow']['supply'], $game->scenario()->supplyPerTroop);
    $over = $doomed - $harrowFeeds;
    assertTrue($over > 1, 'the scenario still leaves this army short after the march');

    empireTurn($game)->actCommitTurn([], [['from' => 'everlan', 'to' => 'harrow', 'count' => 1]],
        ['harrow' => 1, 'everlan' => $over - 1], '0', $empire);

    $towns = $game->board->towns();
    assertSame(0, $towns['harrow']['troops'], 'the troop that marched was the one lost');
}

function test_the_next_warning_is_not_capped_by_the_loss_just_chosen(): void
{
    // $disband places this turn's loss and says nothing about next turn's.
    $game = newGame();
    $empire = $game->playerIdForSide(Rules::EMPIRE);
    seedTown($game, 'kirn');
    $game->resolveTown('kirn', null);         // rebel ground: it feeds nobody
    assertSame(Rules::INSURGENCY, $game->board->towns()['kirn']['winner']);

    // An army of Harrow and Kirn alone, fed by Harrow, one troop more than
    // Harrow's garrison over its ceiling.
    $fed = intdiv($game->scenario()->towns['harrow']['supply'], $game->scenario()->supplyPerTroop);
    assertTrue($fed > 1, 'the scenario leaves more at Kirn than the one it gives up');
    $game->board->adjustTroops(array_map(fn(array $town) => -$town['troops'], $game->board->towns()));
    $game->board->adjustTroops(['harrow' => 3, 'kirn' => $fed + 1]);
    empireTurn($game)->actCommitTurn([], [], [], '0', $empire);   // marked, not yet starved

    // Emptying Harrow takes its supply with it, so everyone left at Kirn is short.
    $game->bga->notify->clear();
    empireTurn($game)->actCommitTurn([], [], ['harrow' => 3, 'kirn' => 1], '0', $empire);

    $towns = $game->board->towns();
    assertSame([0, $fed], [$towns['harrow']['troops'], $towns['kirn']['troops']]);
    assertSame($fed, $towns['kirn']['starving'], 'all of them, not the one Kirn gave up this turn');
    assertSame(['kirn' => $fed], $game->bga->notify->of('starvationWarning')[0]['args']['starving']);
}

function test_a_bot_still_loses_troops_by_the_default_order(): void
{
    [$game, $empire, $doomed] = starvingEverlan();
    // The same turn with no choice, through the method a bot uses.
    $game->applyEmpireTurn([], [], null, [], Game::BOT_PLAYER_ID);
    $ceiling = intdiv($game->scenario()->towns['everlan']['supply'], $game->scenario()->supplyPerTroop);
    assertSame($ceiling, $game->board->towns()['everlan']['troops']);
}


function test_the_clock_is_topped_up_as_a_turn_starts_and_again_after_resolving(): void
{
    // Real-time tables run out of time on BGA's defaults unless each turn
    // gives some back. Resolving keeps the same player active for a second
    // decision, which is the case BGA's docs single out.
    $game = lastTownGame();
    $empire = $game->playerIdForSide(Rules::EMPIRE);
    $game->extraTimeGiven = [];

    assertSame(Resolve::class, enterNextTurn($game));
    assertSame([$empire], $game->extraTimeGiven, 'as the turn starts');

    resolvePhase($game)->actResolve('everlan');
    assertSame([$empire, $empire], $game->extraTimeGiven, 'and again after resolving');
}
