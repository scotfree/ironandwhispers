<?php
/**
 * The rules, tested without a database.
 *
 * Each test is named for the design decision it pins down, mirroring
 * sim/test_engine.py. If one of these disagrees with the simulator, the PHP is
 * wrong — the simulator is the specification.
 */
declare(strict_types=1);

use Bga\Games\IronAndWhispers\IllegalMove;
use Bga\Games\IronAndWhispers\Rules;

const STRENGTH = 3;

function rulesCard(int $id, string $type): array
{
    // Card type ids carry their value: influence0 through influence3.
    return ['id' => $id, 'type' => $type, 'presence' => (int) substr($type, -1)];
}

/** A pile written newest-first, the way it is actually stored. */
function rulesPile(array $types, int $firstId = 1): array
{
    $pile = [];
    foreach ($types as $offset => $type) {
        $pile[] = rulesCard($firstId + $offset, $type);
    }
    return $pile;
}

function rulesTown(array $overrides = []): array
{
    return array_merge(
        [
            'neighbors' => [], 'troops' => 0, 'resolved' => false, 'winner' => null,
            'pile' => [], 'revealed' => [],
            'supply' => 1, 'production' => 0,
        ],
        $overrides,
    );
}

/** A path graph a-b-c, the simplest thing with real adjacency. */
function rulesBoard(array $overrides = []): array
{
    $towns = [
        'a' => rulesTown(['neighbors' => ['b']]),
        'b' => rulesTown(['neighbors' => ['a', 'c']]),
        'c' => rulesTown(['neighbors' => ['b']]),
    ];
    foreach ($overrides as $townId => $override) {
        $towns[$townId] = array_merge($towns[$townId], $override);
    }
    return $towns;
}

// -- holding cards (option 104) --------------------------------------------

function test_with_holding_part_of_the_hand_or_none_may_be_placed(): void
{
    $towns = rulesBoard();
    Rules::validatePlacements($towns, [1, 2, 3], ['b' => [2]], mayHold: true);
    Rules::validatePlacements($towns, [1, 2, 3], [], mayHold: true);
    assertThrows(IllegalMove::class, fn() => Rules::validatePlacements($towns, [1, 2, 3], ['b' => [9]], mayHold: true));
    assertThrows(IllegalMove::class, fn() => Rules::validatePlacements($towns, [1, 2, 3], ['b' => [2], 'c' => [2]], mayHold: true));
}

function test_without_holding_a_partial_placement_is_still_illegal(): void
{
    assertThrows(IllegalMove::class, fn() => Rules::validatePlacements(rulesBoard(), [1, 2, 3], ['b' => [2]]));
}

// -- scoring ----------------------------------------------------------------

function test_location_value_is_off_unless_the_table_scores_it(): void
{
    $towns = rulesBoard(['a' => ['troops' => 2]]);
    $outcome = Rules::resolveTown($towns, 'a', STRENGTH, true);
    assertSame(0, $outcome['points'] + $outcome['locationPoints'], 'a walkover scores nothing by default');
}

function test_a_walkover_scores_the_location_when_locations_are_scored(): void
{
    $towns = rulesBoard(['a' => ['troops' => 2]]);
    $outcome = Rules::resolveTown($towns, 'a', STRENGTH, true, 1);
    assertSame(0, $outcome['points']);
    assertSame(1, $outcome['locationPoints'], 'issue #1: the town is worth its value even uncontested');
}

function test_location_value_is_symmetric_and_adds_to_presence(): void
{
    $towns = rulesBoard(['a' => ['troops' => 1, 'pile' => rulesPile(array_fill(0, 5, 'influence1'))]]);
    $outcome = Rules::resolveTown($towns, 'a', STRENGTH, true, 1);
    assertSame(Rules::INSURGENCY, $outcome['winner']);
    assertSame([3, 1], [$outcome['points'], $outcome['locationPoints']], 'the rebels bank both');

    $towns = rulesBoard(['a' => ['troops' => 2, 'pile' => rulesPile(['influence1', 'influence1'])]]);
    $outcome = Rules::resolveTown($towns, 'a', STRENGTH, true, 1);
    assertSame(Rules::EMPIRE, $outcome['winner']);
    assertSame([2, 1], [$outcome['points'], $outcome['locationPoints']], 'and so does the Empire');
}

function test_empire_wins_and_scores_the_presence_it_captured(): void
{
    $towns = rulesBoard(['a' => ['troops' => 2, 'pile' => rulesPile(['influence1', 'influence1'])]]);
    $outcome = Rules::resolveTown($towns, 'a', STRENGTH, true);

    assertSame(Rules::EMPIRE, $outcome['winner'], '6 strength beats 2 presence');
    assertSame(2, $outcome['points'], 'the Empire banks the presence it suppressed');
}

function test_insurgency_wins_and_scores_the_presence_it_overcame(): void
{
    $towns = rulesBoard(['a' => ['troops' => 1, 'pile' => rulesPile(array_fill(0, 5, 'influence1'))]]);
    $outcome = Rules::resolveTown($towns, 'a', STRENGTH, true);

    assertSame(Rules::INSURGENCY, $outcome['winner'], '5 presence beats 3 strength');
    assertSame(3, $outcome['points'], 'the Insurgency banks the strength it absorbed');
}

function test_dummies_are_worth_nothing_so_a_bluff_pays_the_empire_nothing(): void
{
    $towns = rulesBoard(['a' => ['troops' => 2, 'pile' => rulesPile(['influence0', 'influence0', 'influence0'])]]);
    $outcome = Rules::resolveTown($towns, 'a', STRENGTH, true);

    assertSame(Rules::EMPIRE, $outcome['winner']);
    assertSame(0, $outcome['points'], 'capture-only scoring: a phantom pile is worth zero');
}

function test_walkover_scores_nothing(): void
{
    $towns = rulesBoard(['a' => ['troops' => 0, 'pile' => []]]);
    $outcome = Rules::resolveTown($towns, 'a', STRENGTH, true);

    assertSame(Rules::EMPIRE, $outcome['winner'], 'the Empire wins the 0-0 tie');
    assertSame(0, $outcome['points']);
}

function test_empire_wins_ties(): void
{
    $towns = rulesBoard(['a' => ['troops' => 1, 'pile' => rulesPile(['influence1', 'influence1', 'influence1'])]]);
    $outcome = Rules::resolveTown($towns, 'a', STRENGTH, true);

    assertSame(Rules::EMPIRE, $outcome['winner'], 'Decision 7: 3 against 3 goes to the Empire');
    assertSame(3, $outcome['points']);
}

function test_tiebreaker_is_configurable(): void
{
    $towns = rulesBoard(['a' => ['troops' => 1, 'pile' => rulesPile(['influence1', 'influence1', 'influence1'])]]);
    $outcome = Rules::resolveTown($towns, 'a', STRENGTH, false);

    assertSame(Rules::INSURGENCY, $outcome['winner']);
    assertSame(3, $outcome['points']);
}

function test_resolved_towns_cannot_be_resolved_twice(): void
{
    $towns = rulesBoard(['a' => ['resolved' => true]]);

    assertThrows(IllegalMove::class, fn() => Rules::resolveTown($towns, 'a', STRENGTH, true));
}

// -- presence ---------------------------------------------------------------

function test_empire_cannot_resolve_a_town_it_has_no_troops_in(): void
{
    $towns = rulesBoard(['a' => ['troops' => 0, 'pile' => rulesPile(['influence1'])]]);

    assertFalse(Rules::canDeclare($towns, 'a', Rules::EMPIRE), 'Decision 5');
    assertTrue(Rules::canDeclare($towns, 'a', Rules::INSURGENCY));
}

function test_insurgency_cannot_resolve_a_town_with_no_cards(): void
{
    $towns = rulesBoard(['a' => ['troops' => 2]]);

    assertFalse(Rules::canDeclare($towns, 'a', Rules::INSURGENCY));
    assertTrue(Rules::canDeclare($towns, 'a', Rules::EMPIRE));
}

function test_insurgency_cannot_resolve_a_pile_of_nothing_but_decoys(): void
{
    // 2026-12-05: a claim needs presence, not just cards.
    $towns = rulesBoard(['a' => ['pile' => rulesPile(['influence0', 'influence0'])]]);

    assertFalse(Rules::canDeclare($towns, 'a', Rules::INSURGENCY));
    assertSame([], Rules::legalResolutions($towns, Rules::INSURGENCY));

    $towns['a']['pile'][] = rulesCard(9, 'influence1');
    assertTrue(Rules::canDeclare($towns, 'a', Rules::INSURGENCY), 'one real card is enough');
}

function test_the_resolve_phase_is_offered_on_a_decoy_pile_so_skipping_it_says_nothing(): void
{
    // Whether a pile is worth anything is hidden from the Empire, so whether
    // the rebels get a Resolve phase, and its public args, cannot depend on it.
    $towns = rulesBoard(['a' => ['pile' => rulesPile(['influence0'])]]);

    assertSame(['a'], Rules::offeredResolutions($towns, Rules::INSURGENCY));
    assertSame([], Rules::legalResolutions($towns, Rules::INSURGENCY));
    assertSame([], Rules::offeredResolutions($towns, Rules::EMPIRE));
}

function test_the_end_of_game_sweep_leaves_a_decoy_pile_with_no_garrison_open(): void
{
    $towns = rulesBoard([
        'a' => ['pile' => rulesPile(['influence0', 'influence0'])],
        'b' => ['troops' => 1, 'pile' => rulesPile(['influence0'])],
    ]);

    assertTrue(Rules::townIsUncontested($towns['a']));
    assertFalse(Rules::townIsUncontested($towns['b']), 'troops are presence');
}

function test_a_resolved_town_is_declarable_by_nobody(): void
{
    $towns = rulesBoard(['a' => ['troops' => 2, 'pile' => rulesPile(['influence1']), 'resolved' => true]]);

    assertFalse(Rules::canDeclare($towns, 'a', Rules::EMPIRE));
    assertFalse(Rules::canDeclare($towns, 'a', Rules::INSURGENCY));
    assertSame([], Rules::legalResolutions($towns, Rules::EMPIRE));
}

// -- placement --------------------------------------------------------------

function test_entire_hand_must_be_placed(): void
{
    $towns = rulesBoard();

    assertThrows(
        IllegalMove::class,
        fn() => Rules::validatePlacements($towns, [1, 2, 3], ['a' => [1, 2]]),
        'Decision 6: holding a card back is not allowed',
    );
    Rules::validatePlacements($towns, [1, 2, 3], ['a' => [1, 2], 'b' => [3]]);
}

function test_a_card_cannot_be_placed_twice(): void
{
    $towns = rulesBoard();

    assertThrows(
        IllegalMove::class,
        fn() => Rules::validatePlacements($towns, [1, 2], ['a' => [1, 1], 'b' => [2]]),
    );
}

function test_cards_cannot_be_placed_in_a_resolved_town(): void
{
    $towns = rulesBoard(['a' => ['resolved' => true]]);

    assertThrows(IllegalMove::class, fn() => Rules::validatePlacements($towns, [1], ['a' => [1]]));
}

// -- supply and production ---------------------------------------------------

function test_a_network_is_the_towns_the_empire_stands_in(): void
{
    $towns = rulesBoard(['a' => ['troops' => 1], 'b' => ['troops' => 1]]);
    assertSame([['a', 'b']], Rules::components($towns));

    // With b empty there is no road between a and c, so they are two networks.
    $split = rulesBoard(['a' => ['troops' => 1], 'c' => ['troops' => 1]]);
    assertSame([['a'], ['c']], Rules::components($split));
}

function test_the_ceiling_is_the_networks_summed_supply(): void
{
    $towns = rulesBoard([
        'a' => ['troops' => 1, 'supply' => 2],
        'b' => ['troops' => 1, 'supply' => 3],
    ]);

    assertSame(5, Rules::ceiling($towns, ['a', 'b'], 1));
    assertSame(2, Rules::troopsIn($towns, ['a', 'b']));
    assertSame(3, Rules::headroom($towns, 'a', 1), 'five supply, two troops standing');
}

function test_a_resolved_town_still_carries_supply(): void
{
    // The Empire won here and kept its garrison, so the town is still network.
    $towns = rulesBoard([
        'a' => ['troops' => 2, 'supply' => 2, 'resolved' => true],
        'b' => ['troops' => 1, 'supply' => 2],
    ]);

    assertSame([['a', 'b']], Rules::components($towns));
    assertSame(4, Rules::ceiling($towns, ['a', 'b'], 1));
}

function test_building_needs_the_empire_to_hold_the_town(): void
{
    // Presence or ownership, not merely a factory on the map. Without this the
    // Empire draws troops out of a production town it has never been near.
    $towns = rulesBoard([
        'a' => ['troops' => 1, 'supply' => 3, 'production' => 1],
        'b' => ['troops' => 0, 'supply' => 3, 'production' => 1],
        'c' => ['troops' => 1, 'supply' => 3, 'production' => 0],
    ]);

    assertSame(['a'], Rules::productionSites($towns, 1), 'b is empty, so it is nobody\'s');
    Rules::validateProduction($towns, ['a' => 1], 1);

    assertThrows(
        IllegalMove::class,
        fn() => Rules::validateProduction($towns, ['b' => 1], 1),
        'an empty town builds for nobody',
    );
    assertSame(0, Rules::productionCapacity($towns, 'c', 1), 'c is held but makes nothing');
    assertThrows(
        IllegalMove::class,
        fn() => Rules::validateProduction($towns, ['a' => 2], 1),
        'the town can only build one a turn',
    );
}

function test_a_town_the_empire_won_keeps_building_after_the_garrison_leaves(): void
{
    // Ownership outlasts the garrison. Requiring troops *on the spot* was a
    // chicken-and-egg: an Empire that lost the last troop in a factory it had
    // already taken could never raise another there.
    $towns = rulesBoard([
        'a' => ['troops' => 0, 'supply' => 3, 'production' => 1,
                'resolved' => true, 'winner' => Rules::EMPIRE],
    ]);

    assertTrue(Rules::empireHolds($towns['a']), 'the ground is still the Empire\'s');
    assertSame(['a'], Rules::productionSites($towns, 1));
    Rules::validateProduction($towns, ['a' => 1], 1);
}

function test_a_town_the_rebels_won_never_builds_again(): void
{
    // Denial is permanent (Decision 2), and is now the only way to stop a
    // factory — which is what makes a production town worth taking.
    $towns = rulesBoard([
        'a' => ['troops' => 0, 'supply' => 3, 'production' => 1,
                'resolved' => true, 'winner' => Rules::INSURGENCY],
    ]);

    assertSame([], Rules::productionSites($towns, 1));
    assertTrue(Rules::empireIsEliminated($towns, 1), 'no troops, and nothing that will build any');
}

function test_building_does_not_stop_at_the_ceiling(): void
{
    // The ceiling caps what a network can keep, not what it can raise. Treating
    // it as both made supply two rules under one name, and stopped the Empire
    // building troops and marching them out to supply in the same turn.
    $towns = rulesBoard(['a' => ['troops' => 1, 'supply' => 1, 'production' => 5]]);

    assertSame(0, Rules::headroom($towns, 'a', 1), 'one supply, already spent');
    Rules::validateProduction($towns, ['a' => 5], 1);
}

function test_what_a_network_overbuilds_is_what_attrition_forecasts(): void
{
    // Two sites, one ceiling: the overshoot is charged to the network rather
    // than to the town, which is why building is unconstrained and starving is
    // not.
    $towns = rulesBoard([
        'a' => ['troops' => 3, 'supply' => 2, 'production' => 5],
        'b' => ['troops' => 1, 'supply' => 2, 'production' => 5],
    ]);

    // Four supply, four troops standing across the two of them.
    assertSame([], Rules::attritionPlan($towns, 1), 'exactly fed');

    $towns['a']['troops'] = 5;
    assertSame(['a' => 2], Rules::attritionPlan($towns, 1), 'the largest garrison pays');
}

// -- attrition ---------------------------------------------------------------

function test_troops_a_network_cannot_supply_starve(): void
{
    $towns = rulesBoard(['a' => ['troops' => 3, 'supply' => 1]]);

    assertSame(['a' => 2], Rules::attritionPlan($towns, 1));
}

function test_a_supplied_network_starves_nobody(): void
{
    $towns = rulesBoard([
        'a' => ['troops' => 1, 'supply' => 2],
        'b' => ['troops' => 1, 'supply' => 2],
    ]);

    assertSame([], Rules::attritionPlan($towns, 1));
}

function test_the_empire_chooses_where_attrition_falls(): void
{
    $towns = rulesBoard([
        'a' => ['troops' => 2, 'supply' => 1],
        'b' => ['troops' => 2, 'supply' => 1],
    ]);

    // Four troops, two supply: two starve, and the Empire says which.
    assertSame(['b' => 2], Rules::attritionPlan($towns, 1, ['b' => 2]));
}

function test_equal_garrisons_starve_in_town_order(): void
{
    // Mirrors the simulator's tie-break: by town id, whatever order the
    // network was found in.
    $towns = rulesBoard([
        'a' => ['troops' => 2, 'supply' => 1],
        'b' => ['troops' => 2, 'supply' => 1],
    ]);

    assertSame(['a' => 2], Rules::attritionPlan($towns, 1));
}

/** Four troops on two supply, under notice since last turn. */
function warnedLine(): array
{
    return rulesBoard([
        'a' => ['troops' => 2, 'supply' => 1, 'starving' => 2],
        'b' => ['troops' => 2, 'supply' => 1],
    ]);
}

function test_only_a_warned_network_is_required_to_lose_troops(): void
{
    assertSame([['towns' => ['a', 'b'], 'over' => 2]], Rules::requiredLosses(warnedLine(), 1));

    $fresh = warnedLine();
    $fresh['a']['starving'] = 0;
    assertSame([], Rules::requiredLosses($fresh, 1), 'just gone short: marked, not starved');
}

function test_a_disband_must_be_exactly_each_starving_armys_shortfall(): void
{
    foreach ([[], ['a' => 1], ['a' => 2, 'b' => 1], ['c' => 2], ['a' => 3], ['a' => 0, 'b' => 2]] as $disband) {
        assertThrows(IllegalMove::class,
            fn() => Rules::validateDisband(warnedLine(), 1, $disband),
            'refused: ' . json_encode($disband));
    }

    Rules::validateDisband(warnedLine(), 1, ['a' => 1, 'b' => 1]);
    Rules::validateDisband(warnedLine(), 1, ['b' => 2]);
}

function test_a_disband_is_refused_when_nothing_starves(): void
{
    $towns = rulesBoard(['a' => ['troops' => 1, 'supply' => 1]]);
    Rules::validateDisband($towns, 1, []);
    assertThrows(IllegalMove::class, fn() => Rules::validateDisband($towns, 1, ['a' => 1]));
}

function test_severing_a_line_leaves_two_smaller_ceilings(): void
{
    $held = ['troops' => 1, 'supply' => 1];
    $towns = rulesBoard(['a' => $held, 'b' => $held, 'c' => $held]);
    assertSame(3, Rules::ceiling($towns, Rules::componentOf($towns, 'a'), 1));

    // The Insurgency takes the middle town: one network becomes two.
    $cut = rulesBoard(['a' => $held, 'c' => $held]);
    assertSame(1, Rules::ceiling($cut, Rules::componentOf($cut, 'a'), 1));
    assertSame(1, Rules::ceiling($cut, Rules::componentOf($cut, 'c'), 1));
}

// -- movement ---------------------------------------------------------------

function test_movement_must_follow_an_edge(): void
{
    $towns = rulesBoard(['a' => ['troops' => 3]]);

    assertThrows(IllegalMove::class, fn() => Rules::planMoves($towns, [['a', 'c', 1]]));
    Rules::planMoves($towns, [['a', 'b', 1]]);
}

function test_cannot_move_more_troops_than_are_present(): void
{
    $towns = rulesBoard(['a' => ['troops' => 2]]);

    assertThrows(IllegalMove::class, fn() => Rules::planMoves($towns, [['a', 'b', 3]]));
    assertThrows(
        IllegalMove::class,
        fn() => Rules::planMoves($towns, [['a', 'b', 1], ['a', 'b', 2]]),
        'the limit applies across several moves out of the same town',
    );
}

function test_resolved_towns_are_passable_terrain(): void
{
    // Resolved towns are pacified, not walls: troops move in and out freely.
    $towns = rulesBoard([
        'a' => ['troops' => 2],
        'b' => ['resolved' => true],
    ]);

    $plan = Rules::planMoves($towns, [['a', 'b', 2]]);
    assertSame(['b' => 2], $plan['arrivals']);
}

function test_movement_is_simultaneous(): void
{
    // Two garrisons can swap places in one turn.
    $towns = rulesBoard(['a' => ['troops' => 2], 'b' => ['troops' => 3]]);

    $plan = Rules::planMoves($towns, [['a', 'b', 2], ['b', 'a', 3]]);
    assertSame(['a' => 2, 'b' => 3], $plan['departures']);
    assertSame(['b' => 2, 'a' => 3], $plan['arrivals']);
}

function test_a_troop_that_arrives_this_turn_cannot_march_on(): void
{
    // The other consequence of simultaneous movement: a garrison reinforced
    // from next door is still its old size for this turn's departures. The
    // client staged marches against the projected garrison instead and had
    // them refused on commit.
    $towns = rulesBoard(['a' => ['troops' => 1], 'b' => ['troops' => 1]]);

    assertThrows(
        IllegalMove::class,
        fn() => Rules::planMoves($towns, [['a', 'b', 1], ['b', 'c', 2]]),
        'a troop cannot arrive and march on in the same turn',
    );
}

// -- looking ----------------------------------------------------------------

function test_a_stationary_troop_reads_one_card_per_turn(): void
{
    $towns = rulesBoard(['a' => ['troops' => 1, 'pile' => rulesPile(['influence1', 'influence0', 'influence0'])]]);

    assertSame(['a' => 1], Rules::peekPlan($towns, [], 1));
}

function test_peeks_stack_across_stationary_troops(): void
{
    $towns = rulesBoard(['a' => ['troops' => 3, 'pile' => rulesPile(['influence1', 'influence0', 'influence0'])]]);

    assertSame(['a' => 3], Rules::peekPlan($towns, [], 1));
}

function test_a_troop_that_moved_does_not_peek(): void
{
    // Two troops arrived, one was already standing here: only that one looks.
    $towns = rulesBoard(['a' => ['troops' => 3, 'pile' => rulesPile(['influence1', 'influence0'])]]);

    assertSame(['a' => 1], Rules::peekPlan($towns, ['a' => 2], 1));
}

function test_a_town_with_no_pile_is_not_peeked(): void
{
    $towns = rulesBoard(['a' => ['troops' => 2]]);

    assertSame([], Rules::peekPlan($towns, [], 1));
}

function test_the_empire_reads_the_newest_card_first(): void
{
    // Decision 8: new cards go on top, and a look turns the top card face up.
    $pile = rulesPile(['influence1', 'influence0', 'influence0']);

    assertSame([1], Rules::revealFromPile($pile, 1), 'the top card is the newest one placed');
    assertSame([1, 2], Rules::revealFromPile($pile, 2), 'two looks take the top two');
}

function test_a_look_cannot_take_more_than_the_pile_holds(): void
{
    // The pile only ever holds cards nobody has seen, so there is nothing to
    // re-read and nothing to cap beyond running out.
    assertSame([1, 2], Rules::revealFromPile(rulesPile(['influence1', 'influence0']), 5));
    assertSame([], Rules::revealFromPile([], 3), 'a town read to the bottom yields nothing');
}

function test_face_up_cards_still_count_towards_the_town(): void
{
    $town = rulesTown([
        'troops' => 1,
        'pile' => rulesPile(['influence1', 'influence0']),
        'revealed' => rulesPile(['influence1', 'influence1'], 10),
    ]);

    assertSame(3, Rules::cardPresence($town), 'face up is not out of play');
    assertSame(4, Rules::townCardCount($town));
}

function test_the_insurgency_holds_a_town_it_has_only_face_up_cards_in(): void
{
    // Everything read does not mean everything gone: presence is presence.
    $towns = rulesBoard(['a' => ['revealed' => rulesPile(['influence1'])]]);

    assertTrue(Rules::canDeclare($towns, 'a', Rules::INSURGENCY));
}

function test_a_town_the_rebels_take_never_supplies_the_empire_again(): void
{
    // The Insurgency cannot build a network of its own, so its victories
    // destroy one. The Empire may march back into a town it lost — the town is
    // resolved, so it can never be contested again — and it will hold a line,
    // but it will never feed one.
    $towns = rulesBoard([
        'a' => ['troops' => 1, 'supply' => 2, 'production' => 1],
        'b' => ['troops' => 1, 'supply' => 2, 'production' => 1],
    ]);
    assertSame(4, Rules::ceiling($towns, ['a', 'b'], 1));
    assertSame(1, Rules::productionCapacity($towns, 'b', 1));

    $towns['b']['resolved'] = true;
    $towns['b']['winner'] = Rules::INSURGENCY;

    assertSame([['a', 'b']], Rules::components($towns), 'still a road, still garrisoned');
    assertSame(2, Rules::ceiling($towns, ['a', 'b'], 1), 'but it feeds nothing');
    assertSame(0, Rules::productionCapacity($towns, 'b', 1), 'and builds nothing');
    assertSame(['a'], Rules::productionSites($towns, 1));
}

function test_a_town_the_empire_wins_keeps_supplying(): void
{
    $towns = rulesBoard([
        'a' => ['troops' => 1, 'supply' => 2],
        'b' => ['troops' => 1, 'supply' => 2, 'resolved' => true, 'winner' => Rules::EMPIRE],
    ]);

    assertSame(4, Rules::ceiling($towns, ['a', 'b'], 1), 'holding it is the reward');
}
