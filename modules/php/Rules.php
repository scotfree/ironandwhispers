<?php
/**
 *------
 * BGA framework: Gregory Isabelli & Emmanuel Colin & BoardGameArena
 * IronAndWhispers implementation : © Scot Free Kennedy
 *
 * This code has been produced on the BGA studio platform for use on http://boardgamearena.com.
 * See http://en.boardgamearena.com/#!doc/Studio for more information.
 * -----
 */
/**
 * Iron and Whisper — the rules, as pure functions.
 *
 * This is a port of the pure logic in sim/engine.py. It touches no database, no
 * framework services and no notifications: it takes plain arrays describing the
 * board and returns either an answer or a *plan* of changes for the caller to
 * persist. That is what lets it be tested without BGA, and what keeps the
 * comparison against the simulator honest.
 *
 * Board representation — an array keyed by town id, each entry:
 *   [
 *     'neighbors' => string[],
 *     'troops'    => int,
 *     'resolved'  => bool,
 *     'pile'      => face-down cards, list of ['id', 'type', 'presence'],
 *     'revealed'  => face-up cards beside the pile, same shape,
 *   ]
 * Pile index 0 is the TOP. New cards are placed on top; a look flips the top
 * card into `revealed`, where it stays. Both count at resolution.
 */
declare(strict_types=1);

namespace Bga\Games\IronAndWhispers;

final class Rules
{
    public const EMPIRE = 'empire';
    public const INSURGENCY = 'insurgency';

    public static function otherSide(string $side): string
    {
        return $side === self::EMPIRE ? self::INSURGENCY : self::EMPIRE;
    }

    // -- reading the board --------------------------------------------------

    /**
     * Everything committed to a town, face down and face up alike. Turning a
     * card face up tells the Empire what it is; it does not take it out of the
     * fight.
     *
     * @param array{pile: array, revealed: array} $town
     */
    public static function cardPresence(array $town): int
    {
        $total = 0;
        foreach (array_merge($town['pile'], $town['revealed']) as $card) {
            $total += (int) $card['presence'];
        }
        return $total;
    }

    /** @param array{pile: array, revealed: array} $town */
    public static function townCardCount(array $town): int
    {
        return count($town['pile']) + count($town['revealed']);
    }

    public static function troopPresence(int $troops, int $unitPresence): int
    {
        return $troops * $unitPresence;
    }

    /** @param array<string, array> $towns */
    public static function unresolvedTownIds(array $towns): array
    {
        $ids = [];
        foreach ($towns as $townId => $town) {
            if (!$town['resolved']) {
                $ids[] = $townId;
            }
        }
        return $ids;
    }

    /**
     * The Empire's supply networks.
     *
     * A town is in a network if the Empire stands in it, and two occupied towns
     * are linked if the map links them. Resolution is irrelevant: a town the
     * Empire won and still garrisons carries supply like any other. Cutting a
     * network in two leaves two smaller ceilings, which is the whole reason the
     * Insurgency attacks a junction.
     *
     * @param array<string, array> $towns
     * @return array<int, string[]>
     */
    public static function components(array $towns): array
    {
        $occupied = [];
        foreach ($towns as $townId => $town) {
            if ($town['troops'] > 0) {
                $occupied[$townId] = true;
            }
        }

        $seen = [];
        $components = [];

        foreach (array_keys($occupied) as $townId) {
            if (isset($seen[$townId])) {
                continue;
            }

            $component = [];
            $frontier = [$townId];
            $seen[$townId] = true;

            while ($frontier) {
                $current = array_pop($frontier);
                $component[] = $current;
                foreach ($towns[$current]['neighbors'] as $neighbor) {
                    if (isset($occupied[$neighbor]) && !isset($seen[$neighbor])) {
                        $seen[$neighbor] = true;
                        $frontier[] = $neighbor;
                    }
                }
            }

            sort($component);
            $components[] = $component;
        }

        return $components;
    }

    /**
     * @param array<string, array> $towns
     * @return string[] the network containing this town, empty if it holds none
     */
    public static function componentOf(array $towns, string $townId): array
    {
        foreach (self::components($towns) as $component) {
            if (in_array($townId, $component, true)) {
                return $component;
            }
        }
        return [];
    }

    /**
     * How many troops a network can keep standing.
     *
     * @param array<string, array> $towns
     * @param string[] $component
     */
    public static function ceiling(array $towns, array $component, int $supplyPerTroop): int
    {
        if ($supplyPerTroop <= 0) {
            return 0;
        }
        $supply = 0;
        foreach ($component as $townId) {
            $supply += self::townSupply($towns[$townId]);
        }
        return intdiv($supply, $supplyPerTroop);
    }

    /**
     * What a town gives the Empire, which is nothing once the rebels have won it.
     *
     * An Insurgency victory denies the ground permanently. The Empire may march
     * back in — the town is resolved, so it can never be contested again — and
     * it will hold a line, but it will never feed one. That is what makes
     * taking a town worth something lasting to a side that cannot build a
     * network of its own: it does not capture supply, it destroys it.
     *
     * @param array{resolved: bool, winner: ?string, supply: int} $town
     */
    public static function townSupply(array $town): int
    {
        if ($town['resolved'] && $town['winner'] === self::INSURGENCY) {
            return 0;
        }
        return (int) $town['supply'];
    }

    /** As with supply: a town the rebels took never builds for the Empire again. */
    public static function townProduction(array $town): int
    {
        if ($town['resolved'] && $town['winner'] === self::INSURGENCY) {
            return 0;
        }
        return (int) $town['production'];
    }

    /**
     * @param array<string, array> $towns
     * @param string[] $component
     */
    public static function troopsIn(array $towns, array $component): int
    {
        $troops = 0;
        foreach ($component as $townId) {
            $troops += (int) $towns[$townId]['troops'];
        }
        return $troops;
    }

    /**
     * Towns the Empire holds that can build and can afford to.
     *
     * @param array<string, array> $towns
     * @return string[]
     */
    /**
     * Whether a town is the Empire's to build in — held, or taken.
     *
     * Standing in a town counts, and so does having *won* it: a town the Empire
     * took at a resolution is permanently its ground, so it goes on building
     * once the garrison has marched away or starved. A town that is merely
     * empty is nobody's, which is what stops the Empire drawing troops out of a
     * factory it has never been near.
     *
     * @param array<string, mixed> $town
     */
    public static function empireHolds(array $town): bool
    {
        if ($town['resolved']) {
            return $town['winner'] === self::EMPIRE;
        }
        return $town['troops'] > 0;
    }

    public static function productionSites(array $towns, int $productionCost): array
    {
        $sites = [];
        foreach ($towns as $townId => $town) {
            if (self::productionCapacity($towns, $townId, $productionCost) > 0) {
                $sites[] = $townId;
            }
        }
        return $sites;
    }

    /**
     * Whether the Empire can never act again: no troops on the board, and no
     * town left that will build it any. There is no move it could make for the
     * rest of the game, so there is no game left.
     *
     * @param array<string, array> $towns
     */
    public static function empireIsEliminated(array $towns, int $productionCost): bool
    {
        foreach ($towns as $town) {
            if ($town['troops'] > 0) {
                return false;
            }
        }

        return self::productionSites($towns, $productionCost) === [];
    }

    /**
     * How many troops a town could raise this turn, ignoring the ceiling.
     *
     * @param array<string, array> $towns
     */
    public static function productionCapacity(array $towns, string $townId, int $productionCost): int
    {
        if (!isset($towns[$townId]) || $productionCost <= 0) {
            return 0;
        }
        if (!self::empireHolds($towns[$townId])) {
            return 0;
        }
        return intdiv(self::townProduction($towns[$townId]), $productionCost);
    }

    /**
     * Spare ceiling in the network this town belongs to.
     *
     * @param array<string, array> $towns
     */
    public static function headroom(array $towns, string $townId, int $supplyPerTroop): int
    {
        $component = self::componentOf($towns, $townId);
        if (!$component) {
            return 0;
        }
        return max(
            0,
            self::ceiling($towns, $component, $supplyPerTroop) - self::troopsIn($towns, $component),
        );
    }

    /**
     * Where a network's excess would be taken from, if it were taken now.
     *
     * The Empire's own choices are honoured first, then the largest garrisons,
     * so a turn is always legal even when it names nowhere. Within a town there
     * is no choice to make: a town holds a count of troops, not troops.
     *
     * This is used twice each turn — once to decide what actually starves, and
     * once to forecast what will starve next turn if nothing changes.
     *
     * @param array<string, array> $towns
     * @param array<string, int> $disband  the Empire's preferences
     * @return array<string, int> town id => troops lost
     */
    public static function attritionPlan(array $towns, int $supplyPerTroop, array $disband = []): array
    {
        $losses = [];

        foreach (self::components($towns) as $component) {
            $over = self::troopsIn($towns, $component)
                - self::ceiling($towns, $component, $supplyPerTroop);
            if ($over <= 0) {
                continue;
            }

            $order = [];
            foreach ($component as $townId) {
                if (($disband[$townId] ?? 0) > 0) {
                    $order[] = $townId;
                }
            }
            $rest = $component;
            usort($rest, static fn(string $a, string $b) => $towns[$b]['troops'] <=> $towns[$a]['troops']);
            $order = array_merge($order, $rest);

            $taken = 0;
            foreach ($order as $townId) {
                if ($taken >= $over) {
                    break;
                }
                $already = $losses[$townId] ?? 0;
                $available = (int) $towns[$townId]['troops'] - $already;
                // A town named in $disband gives up that many and no more; one
                // that is not named gives up everything it has if it comes to
                // it.
                $cap = isset($disband[$townId]) ? $disband[$townId] - $already : $available;
                $take = min($available, $over - $taken, max(0, $cap));
                if ($take > 0) {
                    $losses[$townId] = $already + $take;
                    $taken += $take;
                }
            }
        }

        return $losses;
    }

    /**
     * The networks that lose troops at the end of this turn, and how many each.
     *
     * Judged on the board after building and marching: a network carrying a
     * starvation mark from last turn (any of its towns) that is *still* over
     * its ceiling. One that has only just gone short is marked, not starved,
     * and appears nowhere here.
     *
     * @param array<string, array> $towns the board after this turn's moves
     * @return array<int, array{towns: string[], over: int}>
     */
    public static function requiredLosses(array $towns, int $supplyPerTroop): array
    {
        $required = [];
        foreach (self::components($towns) as $component) {
            $warned = false;
            foreach ($component as $townId) {
                if (($towns[$townId]['starving'] ?? 0) > 0) {
                    $warned = true;
                    break;
                }
            }
            $over = self::troopsIn($towns, $component)
                - self::ceiling($towns, $component, $supplyPerTroop);
            if ($warned && $over > 0) {
                $required[] = ['towns' => $component, 'over' => $over];
            }
        }
        return $required;
    }

    /**
     * A person's choice of where starvation falls, checked to be the whole of it.
     *
     * The Empire chooses which troops a starving army loses, and has to choose
     * all of them: exactly the shortfall in every network that starves, from
     * troops standing in that network, and nowhere else. Bots are not held to
     * this — their `disband` is a preference, with the largest garrisons
     * making up any remainder — so it is checked by the state action rather
     * than by `attritionPlan`.
     *
     * @param array<string, array> $towns the board after this turn's moves
     * @param array<string, int> $disband town id => troops to lose there
     */
    public static function validateDisband(array $towns, int $supplyPerTroop, array $disband): void
    {
        $required = self::requiredLosses($towns, $supplyPerTroop);

        $networkOf = [];
        foreach ($required as $index => $network) {
            foreach ($network['towns'] as $townId) {
                $networkOf[$townId] = $index;
            }
        }

        $chosen = array_fill(0, count($required), 0);
        foreach ($disband as $townId => $count) {
            $count = (int) $count;
            if ($count <= 0) {
                throw new IllegalMove("a loss at {$townId} must be positive");
            }
            if (!isset($networkOf[$townId])) {
                throw new IllegalMove("{$townId} is not in an army that starves this turn");
            }
            if ($count > $towns[$townId]['troops']) {
                throw new IllegalMove("{$townId} has {$towns[$townId]['troops']} troops, cannot lose {$count}");
            }
            $chosen[$networkOf[$townId]] += $count;
        }

        foreach ($required as $index => $network) {
            if ($chosen[$index] !== $network['over']) {
                $where = implode(', ', $network['towns']);
                throw new IllegalMove(
                    "the army at {$where} must lose {$network['over']} troops, {$chosen[$index]} chosen"
                );
            }
        }
    }

    /**
     * The presence requirement (Decision 5): you may only resolve a town you
     * are actually in. Without it the Empire freezes empty towns from anywhere
     * for free.
     *
     * A resolved town is normally out of the game for good. Under Counterforce
     * it can be fought over again: the side that lost it may declare wherever
     * it has presence, and the holder only when there is a challenge to beat
     * off.
     *
     * @param array<string, array> $towns
     */
    public static function canDeclare(array $towns, string $townId, string $side, bool $counterforce = false): bool
    {
        if (!isset($towns[$townId])) {
            return false;
        }
        $town = $towns[$townId];
        if (!self::isDeclarable($town, $side, $counterforce)) {
            return false;
        }
        // Cards alone are not enough for the rebels: a pile of nothing but
        // decoys would tie an empty garrison 0-0 and hand the town to the
        // Empire (2026-12-05).
        return $side === self::EMPIRE
            ? $town['troops'] > 0
            : self::cardPresence($town) > 0;
    }

    /** Whether a town's history lets this side declare it, presence aside. */
    private static function isDeclarable(array $town, string $side, bool $counterforce): bool
    {
        if (!$town['resolved']) {
            return true;
        }
        return $counterforce && ($town['winner'] !== $side || self::townIsChallenged($town));
    }

    /**
     * Whether the side that lost this resolved town has pieces in it again.
     * Counted in pieces, decoys included, so it says nothing that is not public.
     */
    public static function townIsChallenged(array $town): bool
    {
        if (!$town['resolved']) {
            return false;
        }
        return $town['winner'] === self::EMPIRE
            ? self::townCardCount($town) > 0
            : $town['troops'] > 0;
    }

    /**
     * The towns the rebels may place into: every open one, or under
     * Counterforce every town on the map while any is still open.
     *
     * @param array<string, array> $towns
     * @return string[]
     */
    public static function placeableTownIds(array $towns, bool $counterforce = false): array
    {
        $open = self::unresolvedTownIds($towns);
        return $counterforce && $open ? array_map('strval', array_keys($towns)) : $open;
    }

    /**
     * The towns the Resolve phase is *offered* on, which is public.
     *
     * For the Empire that is exactly what it may resolve — troops are public.
     * For the rebels it is every seeded town, a superset: whether a pile is
     * worth more than nothing is hidden from the Empire, so neither entering
     * the phase nor its public args may depend on it. The rebels' own client
     * narrows the list from the faces only it is sent, and `canDeclare` holds
     * the line on the server.
     *
     * @param array<string, array> $towns
     * @return string[]
     */
    public static function offeredResolutions(array $towns, string $side, bool $counterforce = false): array
    {
        if ($side === self::EMPIRE) {
            return self::legalResolutions($towns, $side, $counterforce);
        }
        $ids = [];
        foreach ($towns as $townId => $town) {
            if (self::isDeclarable($town, $side, $counterforce) && self::townCardCount($town) > 0) {
                $ids[] = $townId;
            }
        }
        return $ids;
    }

    /**
     * @param array<string, array> $towns
     * @return string[]
     */
    /**
     * Whether nobody has committed any presence here — no troops, and no cards
     * worth anything. A pile of decoys alone is not a claim (2026-12-05).
     *
     * Presence is required to *declare* a resolution (Decision 5), and the same
     * rule applies to the sweep at the end of the game: a town neither side
     * ever set foot in is left open rather than handed to whoever wins ties. It
     * is worth nothing to either side by definition, and reading "the Empire
     * takes it for 0" about a town nobody was ever in is just noise.
     *
     * @param array<string, mixed> $town
     */
    public static function townIsUncontested(array $town): bool
    {
        return $town['troops'] === 0 && self::cardPresence($town) === 0;
    }

    public static function legalResolutions(array $towns, string $side, bool $counterforce = false): array
    {
        $ids = [];
        foreach (array_keys($towns) as $townId) {
            if (self::canDeclare($towns, $townId, $side, $counterforce)) {
                $ids[] = $townId;
            }
        }
        return $ids;
    }

    // -- resolution ---------------------------------------------------------

    /**
     * Who takes a town, and what the winner scores.
     *
     * You score what you take off the opponent: the Empire banks the presence
     * it suppressed, the Insurgency banks the presence it absorbed. When the
     * table scores locations, the winner also banks the town's value — either
     * side, the same value (issue #1). The Empire wins ties (Decision 7).
     *
     * `points` is the presence alone and `locationPoints` the value alone, so
     * the two can be reported and counted apart.
     *
     * `$holder` is who already holds the town, when it is being fought over
     * again (Counterforce). The holder adds `$defence`, the town's own supply,
     * to its side of the comparison. The pieces destroyed pay whoever destroyed
     * them, a holder beating off an attack included (2026-12-30); the town's
     * value is only for taking it.
     *
     * @return array{winner: string, cardPresence: int, troopPresence: int, points: int, locationPoints: int, holder: ?string, defence: int}
     */
    public static function resolutionOutcome(
        int $cardPresence,
        int $troopPresence,
        bool $empireWinsTies,
        int $locationValue = 0,
        ?string $holder = null,
        int $defence = 0,
    ): array {
        $defence = $holder === null ? 0 : $defence;
        $cards = $cardPresence + ($holder === self::INSURGENCY ? $defence : 0);
        $troops = $troopPresence + ($holder === self::EMPIRE ? $defence : 0);

        if ($troops > $cards) {
            $winner = self::EMPIRE;
        } elseif ($cards > $troops) {
            $winner = self::INSURGENCY;
        } else {
            $winner = $empireWinsTies ? self::EMPIRE : self::INSURGENCY;
        }

        return [
            'winner' => $winner,
            'cardPresence' => $cardPresence,
            'troopPresence' => $troopPresence,
            'points' => $winner === self::EMPIRE ? $cardPresence : $troopPresence,
            'locationPoints' => $winner === $holder ? 0 : $locationValue,
            'holder' => $holder,
            'defence' => $defence,
        ];
    }

    /**
     * Resolution outcome for one town on the given board.
     *
     * @param array<string, array> $towns
     * @param int $locationValue the town's value, or 0 when locations are not scored
     * @return array{winner: string, cardPresence: int, troopPresence: int, points: int, locationPoints: int, holder: ?string, defence: int}
     */
    public static function resolveTown(
        array $towns,
        string $townId,
        int $unitPresence,
        bool $empireWinsTies,
        int $locationValue = 0,
        bool $counterforce = false,
    ): array {
        if (!isset($towns[$townId])) {
            throw new IllegalMove("unknown town {$townId}");
        }
        if ($towns[$townId]['resolved'] && !$counterforce) {
            throw new IllegalMove("{$townId} is already resolved");
        }
        $holder = $towns[$townId]['resolved'] ? $towns[$townId]['winner'] : null;

        return self::resolutionOutcome(
            self::cardPresence($towns[$townId]),
            self::troopPresence((int) $towns[$townId]['troops'], $unitPresence),
            $empireWinsTies,
            $locationValue,
            $holder,
            // The town's own supply, not townSupply(): that reads 0 once the
            // rebels hold it, and the ground is as strong for them.
            $holder === null ? 0 : (int) $towns[$townId]['supply'],
        );
    }

    /**
     * The board after a resolution, for planning ahead. Board::markResolved is
     * the same change made to the database: the loser's pieces go, the
     * winner's stay, and everything left is face up.
     *
     * @param array<string, array> $towns
     * @return array<string, array>
     */
    public static function applyResolution(array $towns, string $townId, string $winner): array
    {
        $town = $towns[$townId];
        $empireWon = $winner === self::EMPIRE;
        $town['resolved'] = true;
        $town['winner'] = $winner;
        $town['revealed'] = $empireWon ? [] : array_merge($town['revealed'], $town['pile']);
        $town['pile'] = [];
        $town['troops'] = $empireWon ? $town['troops'] : 0;
        $towns[$townId] = $town;
        return $towns;
    }

    // -- the tie-breaker ----------------------------------------------------

    /**
     * What breaks a level score, in order (2026-10-09): locations resolved in
     * your favour, then presence still on the board — the Empire's standing
     * troops, the rebels' agents left in the locations they won or in an open
     * pile — and finally the Empire, as it wins ties everywhere else
     * (Decision 7). Mirrors `tiebreak` in sim/engine.py.
     *
     * @param array<string, array> $towns
     * @return array{0: int, 1: int, 2: int}
     */
    public static function tiebreak(array $towns, string $side, int $unitPresence): array
    {
        $locations = 0;
        $presence = 0;
        foreach ($towns as $town) {
            if ($town['resolved'] && $town['winner'] === $side) {
                $locations++;
            }
            $presence += $side === self::EMPIRE
                ? self::troopPresence((int) $town['troops'], $unitPresence)
                : self::cardPresence($town);
        }
        return [$locations, $presence, $side === self::EMPIRE ? 1 : 0];
    }

    /**
     * The tie-breaker as one number for the auxiliary score, which BGA splits
     * back into its parts with `tie_breaker_split` [10000, 100, 1] in
     * gameinfos.jsonc. Presence stays under 100: the whole deck is 36 and the
     * map feeds 24 troops.
     */
    public static function tiebreakAux(array $tiebreak): int
    {
        return $tiebreak[0] * 10000 + $tiebreak[1] * 100 + $tiebreak[2];
    }

    // -- the Insurgency turn ------------------------------------------------

    /**
     * Validate a hand assignment.
     *
     * The entire hand must be placed every turn (Decision 6). That is what
     * makes pile height uninformative and what makes the deck an exact clock,
     * so it is enforced here rather than left to the interface.
     *
     * @param array<string, array> $towns
     * With `$mayHold` (game option 104) any part of the hand may be placed,
     * or none of it: Decision 6 relaxed, the rest stays in hand.
     *
     * @param int[] $hand              card ids currently in hand
     * @param array<string, int[]> $placements  town id => card ids
     */
    public static function validatePlacements(
        array $towns,
        array $hand,
        array $placements,
        bool $mayHold = false,
        bool $counterforce = false,
    ): void {
        $placed = [];
        foreach ($placements as $townId => $cardIds) {
            if (!isset($towns[$townId])) {
                throw new IllegalMove("unknown town {$townId}");
            }
            if ($towns[$townId]['resolved'] && !$counterforce) {
                throw new IllegalMove("{$townId} is resolved; no cards may be placed there");
            }
            foreach ($cardIds as $cardId) {
                $placed[] = (int) $cardId;
            }
        }

        if ($mayHold) {
            $inHand = array_map('intval', $hand);
            if (count(array_unique($placed)) !== count($placed) || array_diff($placed, $inHand)) {
                throw new IllegalMove(sprintf(
                    'placements must name distinct cards from the hand: got [%s], hand is [%s]',
                    implode(',', $placed),
                    implode(',', $inHand),
                ));
            }
            return;
        }

        $sortedPlaced = $placed;
        $sortedHand = array_map('intval', $hand);
        sort($sortedPlaced);
        sort($sortedHand);

        if ($sortedPlaced !== $sortedHand) {
            throw new IllegalMove(sprintf(
                'the entire hand must be placed exactly once: got [%s], hand is [%s]',
                implode(',', $sortedPlaced),
                implode(',', $sortedHand),
            ));
        }
    }

    // -- the Empire turn ----------------------------------------------------

    /**
     * Check a set of builds: that the Empire holds the town, and the town's own
     * production rate.
     *
     * A *garrison* is not required, only presence or ownership — requiring
     * troops on the spot was a chicken-and-egg, since an Empire that lost the
     * last troop in a factory it had already won could never raise another
     * there. An empty town nobody has taken is nobody's.
     *
     * Supply is deliberately not checked. The ceiling caps how many troops a
     * network can *keep*, not how many it can raise — treating it as both made
     * it two rules wearing one name, and it stopped the Empire building troops
     * and marching them out to supply in the same turn. Overshoot is settled by
     * attrition, which now gives a turn of warning first, so it is a stated
     * risk rather than an ambush.
     *
     * @param array<string, array> $towns
     * @param array<string, int> $produce town id => troops to raise there
     */
    public static function validateProduction(
        array $towns,
        array $produce,
        int $productionCost,
    ): void {
        foreach ($produce as $townId => $count) {
            $count = (int) $count;
            if ($count <= 0) {
                throw new IllegalMove('build count must be positive');
            }
            if (!isset($towns[$townId])) {
                throw new IllegalMove("unknown town {$townId}");
            }
            if (!self::empireHolds($towns[$townId])) {
                throw new IllegalMove("cannot build at {$townId}: the Empire does not hold it");
            }
            $capacity = self::productionCapacity($towns, $townId, $productionCost);
            if ($count > $capacity) {
                throw new IllegalMove("{$townId} can build {$capacity}, asked for {$count}");
            }
        }
    }

    /**
     * Work out the net troop movement, checking adjacency and supply.
     *
     * Movement is simultaneous: everyone leaves, then everyone arrives. Resolved
     * towns are ordinary terrain — pacified, passable, simply no longer
     * contestable — so troops move freely in and out of them.
     *
     * @param array<string, array> $towns
     * @param array<int, array{0: string, 1: string, 2: int}> $moves  [from, to, count]
     * @return array{departures: array<string, int>, arrivals: array<string, int>}
     */
    public static function planMoves(array $towns, array $moves): array
    {
        $departures = [];
        $arrivals = [];

        foreach ($moves as [$from, $to, $count]) {
            $count = (int) $count;
            if ($count <= 0) {
                throw new IllegalMove('move count must be positive');
            }
            if (!isset($towns[$from]) || !isset($towns[$to])) {
                throw new IllegalMove("unknown town in move {$from} -> {$to}");
            }
            if (!in_array($to, $towns[$from]['neighbors'], true)) {
                throw new IllegalMove("{$to} is not adjacent to {$from}");
            }

            $departures[$from] = ($departures[$from] ?? 0) + $count;
            if ($departures[$from] > $towns[$from]['troops']) {
                throw new IllegalMove(sprintf(
                    '%s has %d troops, tried to move %d',
                    $from,
                    $towns[$from]['troops'],
                    $departures[$from],
                ));
            }
            $arrivals[$to] = ($arrivals[$to] ?? 0) + $count;
        }

        return ['departures' => $departures, 'arrivals' => $arrivals];
    }

    /**
     * How many cards each town's pile gets peeked at.
     *
     * Every troop that did not move looks; peeks stack per town. There is no
     * decision in it — looking is free, always available to a stationary troop,
     * and never disadvantageous — so it happens automatically at the end of the
     * move step rather than as a prompt.
     *
     * `$towns` must already reflect generation and movement. A troop raised
     * this turn counts as stationary: it did not move.
     *
     * A town whose pile is entirely face up has nothing left to read, so it is
     * skipped: the pile only ever holds cards nobody has seen. A resolved town
     * has a pile only under Counterforce, where a look there works as anywhere.
     *
     * @param array<string, array> $towns    board after generation and movement
     * @param array<string, int> $arrivals   from planMoves()
     * @return array<string, int>            town id => number of cards to look at
     */
    public static function peekPlan(array $towns, array $arrivals, int $peekPerTroop): array
    {
        $looks = [];
        foreach ($towns as $townId => $town) {
            if (count($town['pile']) === 0) {
                continue;
            }
            $stationary = (int) $town['troops'] - ($arrivals[$townId] ?? 0);
            if ($stationary <= 0) {
                continue;
            }
            $looks[$townId] = $stationary * $peekPerTroop;
        }
        return $looks;
    }

    /**
     * Flip the top cards of the face-down pile face up (Decision 8).
     *
     * There is no rotation and nothing to cap. The pile holds only cards nobody
     * has seen, so a look can never land on one that is already known, and when
     * the pile is empty the garrison has read the town.
     *
     * @param array<int, array{id: int}> $pile  face-down cards, index 0 = top
     * @return int[]                            ids of the cards turned face up
     */
    public static function revealFromPile(array $pile, int $lookCount): array
    {
        return array_map(
            static fn(array $card) => (int) $card['id'],
            array_slice(array_values($pile), 0, max(0, $lookCount)),
        );
    }
}
