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
 * Iron and Whisper — the bots.
 *
 * A port of the heuristics in sim/bots.py. Like Rules, this touches no
 * database and no framework: it takes the board and returns the same turn
 * structures a human's client would send, so a bot turn goes through exactly
 * the same validation and notifications as a person's.
 *
 * The Empire bot may only use information the Empire is entitled to. That is
 * not a courtesy — it is the whole reason the estimate is interesting — so it
 * reads `revealed` and pile *heights* and never looks inside a face-down pile.
 * `belief()` below is the only place hidden state could leak in, which makes it
 * the only place to check.
 */
declare(strict_types=1);

namespace Bga\Games\IronAndWhispers;

final class Bots
{
    /** Don't resolve for fewer points than this. */
    private const INSURGENCY_MIN_SCORE = 3;

    /** Overshoot the Empire's presence by this much when committing. */
    private const INSURGENCY_MARGIN = 1;

    /** How many towns to divide presence across each turn. */
    private const INSURGENCY_SPREAD = 1;

    /** Required ratio of troop presence to estimated card presence before resolving. */
    private const EMPIRE_CONFIDENCE = 1.15;

    /** Don't resolve for fewer estimated points than this. */
    private const EMPIRE_MIN_SCORE = 2.0;

    /**
     * How far behind a garrison may fall before GlobEmpire withdraws it.
     *
     * Large on purpose. `globWorstCase` assumes every face-down card is the
     * best in the deck, and at baseline the deck is 40% bluffs, so a pile that
     * *could* beat a garrison by two usually does not. A sweep over 500 games
     * per setting puts the Empire at 44% at a margin of 3, 64% at 5, 66% at 6
     * and back to 46% at 14 — a broad plateau rather than the cliffs these
     * sweeps usually find. Retreating too eagerly hands towns to bluffs; never
     * retreating feeds garrisons into piles that really were tall.
     */
    private const GLOB_RETREAT_MARGIN = 5;

    /**
     * Deficit that triggers rescue-or-withdraw for a Glob2 garrison outside
     * the Empire's main component. See Glob2Empire in sim/bots.py: a lone
     * outpost has nobody to send it help, so it reacts to the first real
     * threat rather than waiting to be sure, the way GLOB_RETREAT_MARGIN
     * lets a garrison inside the main army do.
     */
    private const GLOB2_ISOLATED_MARGIN = 1;

    // -- what the Empire is allowed to think -------------------------------

    /**
     * The rate at which an unseen card is worth presence.
     *
     * Every card is either face up beside its town or face down in a pile. The
     * deck's composition is public, so the expected value of anything still
     * face down is the ratio across everything unaccounted for.
     *
     * @param array<string, array> $towns
     * @return array{rate: float}
     */
    public static function belief(Scenario $scenario, array $towns): array
    {
        $knownPresence = 0;
        $knownCount = 0;
        foreach ($towns as $town) {
            foreach ($town['revealed'] as $card) {
                $knownPresence += (int) $card['presence'];
                $knownCount++;
            }
        }

        $unknownCount = $scenario->deckSize() - $knownCount;
        $unknownPresence = $scenario->totalCardPresence() - $knownPresence;

        return ['rate' => $unknownCount > 0 ? $unknownPresence / $unknownCount : 0.0];
    }

    /**
     * Best guess at what a town is really worth, from Empire-legal information.
     *
     * @param array{rate: float} $belief
     * @param array{pile: array, revealed: array} $town
     */
    public static function estimate(array $belief, array $town): float
    {
        $known = 0;
        foreach ($town['revealed'] as $card) {
            $known += (int) $card['presence'];
        }
        return $known + count($town['pile']) * $belief['rate'];
    }

    // -- the Insurgency ----------------------------------------------------

    /**
     * Concentrate presence where the Empire has committed; scatter dummies as
     * noise, preferring towns the Empire is standing in or beside so the bluff
     * invites over-commitment.
     *
     * @param array<string, array> $towns
     * @param array<int, array{id: int, presence: int}> $hand
     * @return array{placements: array<string, int[]>, resolve: ?string}
     */
    public static function insurgencyTurn(Scenario $scenario, array $towns, array $hand): array
    {
        $open = [];
        foreach ($towns as $townId => $town) {
            if (!$town['resolved']) {
                $open[$townId] = $town;
            }
        }
        if (!$open) {
            return ['placements' => [], 'resolve' => null];
        }

        // Resolution happens first in the turn (Decision 4), so it is decided
        // against the board as it stands, and a town resolved now cannot then
        // be placed in.
        $resolve = self::insurgencyResolution($scenario, $open);
        if ($resolve !== null) {
            unset($open[$resolve]);
        }
        if (!$open) {
            return ['placements' => [], 'resolve' => $resolve];
        }

        // Cards are graded, so commit by value rather than by count: spending
        // three ones where a three would do wastes two cards. Biggest first
        // reaches a threshold with the fewest cards, leaving more for elsewhere.
        $presence = [];
        $worthless = [];
        $valueOf = [];
        foreach ($hand as $card) {
            $valueOf[(int) $card['id']] = (int) $card['presence'];
            if ((int) $card['presence'] > 0) {
                $presence[] = (int) $card['id'];
            } else {
                $worthless[] = (int) $card['id'];
            }
        }
        usort($presence, static fn(int $a, int $b) => $valueOf[$b] <=> $valueOf[$a]);

        $troopPresenceOf = static fn(array $town): int
            => Rules::troopPresence((int) $town['troops'], $scenario->unitPresence());

        // Garrisoned towns we could plausibly flip, richest first.
        $targets = array_filter($open, static fn(array $town) => $town['troops'] > 0);
        uasort($targets, static fn(array $a, array $b) => $troopPresenceOf($b) <=> $troopPresenceOf($a));
        $targets = array_slice(array_keys($targets), 0, max(1, self::INSURGENCY_SPREAD));

        $placements = [];
        foreach ($targets as $townId) {
            if (!$presence) {
                break;
            }
            $needed = $troopPresenceOf($open[$townId])
                - Rules::cardPresence($open[$townId])
                + self::INSURGENCY_MARGIN;

            $chosen = [];
            $committed = 0;
            while ($presence && $committed < $needed) {
                $cardId = array_shift($presence);
                $chosen[] = $cardId;
                $committed += $valueOf[$cardId];
            }
            if ($chosen) {
                $placements[$townId] = $chosen;
            }
        }

        // Leftover presence goes where the Empire is likeliest to arrive.
        if ($presence) {
            $fallback = $targets[0] ?? array_rand($open);
            $placements[$fallback] = array_merge($placements[$fallback] ?? [], $presence);
        }

        // Worthless cards go next to troops, so the noise looks like something.
        $bait = [];
        foreach ($open as $townId => $town) {
            if ($town['troops'] > 0) {
                $bait[] = $townId;
                continue;
            }
            foreach ($town['neighbors'] as $neighbor) {
                if (!$towns[$neighbor]['resolved'] && $towns[$neighbor]['troops'] > 0) {
                    $bait[] = $townId;
                    break;
                }
            }
        }
        $bait = $bait ?: array_keys($open);

        foreach ($worthless as $cardId) {
            $townId = $bait[array_rand($bait)];
            $placements[$townId][] = $cardId;
        }

        return ['placements' => $placements, 'resolve' => $resolve];
    }

    /**
     * Cash a town we have already beaten, if the garrison is worth taking.
     *
     * @param array<string, array> $open
     */
    private static function insurgencyResolution(Scenario $scenario, array $open): ?string
    {
        $resolve = null;
        $best = self::INSURGENCY_MIN_SCORE - 1;

        foreach ($open as $townId => $town) {
            if (Rules::townCardCount($town) === 0) {
                continue;
            }
            $presence = Rules::cardPresence($town);
            $troopPresence = Rules::troopPresence((int) $town['troops'], $scenario->unitPresence());

            // Only worth cashing if we beat the garrison, and the garrison was
            // worth beating: the Insurgency scores the presence it overcomes.
            if ($presence > $troopPresence && $troopPresence > $best) {
                $best = $troopPresence;
                $resolve = $townId;
            }
        }

        return $resolve;
    }

    // -- the Insurgency that plays the map ---------------------------------

    /**
     * MistBot: read the board rather than the arithmetic.
     *
     * `insurgencyTurn` above picks the richest garrison it can see and piles
     * presence onto it. This one asks three questions in order, and every
     * answer is about *geography* — where the troops are, not how many points
     * are on the table:
     *
     * - Resolve anything already won, richest first. The rebels placed every
     *   card and troops are public, so a win is certain by inspection: there
     *   is no worst case here and nothing to gamble on. Ties inside a score go
     *   to the town touching the most occupied towns, because that is the one
     *   the Empire is likeliest to reinforce before it can be cashed again.
     * - Get ahead where the Empire is thin on support. Spend the fewest cards
     *   that clear the garrison by one, and prefer the town with the fewest
     *   troops *around* it: a lead only survives if the Empire cannot walk a
     *   relief column into it before the next turn.
     * - Spend the bluffs where a pile will be believed, one at a time,
     *   re-reading the board between each. An empty town beside a lot of
     *   troops first, and never an empty town with no troops near it, which
     *   nobody will ever walk into and which therefore says nothing.
     *
     * A direct port of MistBot in sim/bots.py. If the two disagree, this one
     * is wrong. It takes no randomness at all: every tie breaks on the board,
     * so a disagreement with the simulator is a real one rather than a seed.
     *
     * @param array<string, array> $towns
     * @param array<int, array{id: int, presence: int}> $hand
     * @return array{placements: array<string, int[]>, resolve: ?string}
     */
    public static function mistInsurgencyTurn(Scenario $scenario, array $towns, array $hand): array
    {
        // Planned against a copy with the resolution already applied, in the
        // engine's own order (Decision 4): a town resolved now is closed to
        // placement, and a garrison the rebels just took is off the board and
        // out of every adjacency count below.
        $board = $towns;

        $resolve = self::mistResolution($scenario, $board);
        if ($resolve !== null) {
            $board = self::mistApplyResolution($board, $resolve);
        }

        return [
            'placements' => self::mistPlacements($scenario, $board, $hand),
            'resolve' => $resolve,
        ];
    }

    /**
     * Cash every town already won, richest first; a 0-point win counts.
     *
     * Beating an empty garrison scores nothing, but it still takes the town
     * out of the game, and a town the Empire can never stand in is a town it
     * can never draw supply from. The mirror of globResolution taking an empty
     * town for the same reason.
     *
     * @param array<string, array> $towns
     */
    private static function mistResolution(Scenario $scenario, array $towns): ?string
    {
        $best = null;
        $bestKey = null;

        foreach ($towns as $townId => $town) {
            if ($town['resolved'] || Rules::townCardCount($town) === 0) {
                continue;
            }
            $troopPresence = Rules::troopPresence((int) $town['troops'], $scenario->unitPresence());
            if (Rules::cardPresence($town) <= $troopPresence) {
                continue; // the Empire wins ties, so a draw is not a win
            }
            $key = [$troopPresence, self::mistAdjacentOccupied($towns, $town), $townId];
            if ($bestKey === null || $key > $bestKey) {
                $best = $townId;
                $bestKey = $key;
            }
        }

        return $best;
    }

    /**
     * The board once the rebels have taken a town: it freezes, the pile turns
     * face up, and the garrison is captured (Decision 3).
     *
     * @param array<string, array> $towns
     * @return array<string, array>
     */
    private static function mistApplyResolution(array $towns, string $townId): array
    {
        $towns[$townId]['resolved'] = true;
        $towns[$townId]['winner'] = Rules::INSURGENCY;
        $towns[$townId]['revealed'] = array_merge(
            $towns[$townId]['revealed'],
            $towns[$townId]['pile'],
        );
        $towns[$townId]['pile'] = [];
        $towns[$townId]['troops'] = 0;
        return $towns;
    }

    /**
     * Where the whole hand goes, deciding one commitment at a time.
     *
     * `$board` is mutated as cards are committed, so every choice after the
     * first sees the pile the last one built. That is what makes the bluff
     * rule spread: a town stops being empty the moment it is seeded.
     *
     * @param array<string, array> $board
     * @param array<int, array{id: int, presence: int}> $hand
     * @return array<string, int[]>
     */
    private static function mistPlacements(Scenario $scenario, array $board, array $hand): array
    {
        $anyOpen = false;
        foreach ($board as $town) {
            if (!$town['resolved']) {
                $anyOpen = true;
                break;
            }
        }
        if (!$anyOpen) {
            return []; // the resolution closed the last town; nothing may be placed
        }

        $placements = [];
        $place = static function (string $townId, int $cardId, int $presence) use (&$placements, &$board): void {
            $placements[$townId][] = $cardId;
            array_unshift($board[$townId]['pile'], [
                'id' => $cardId,
                'type' => "presence{$presence}",
                'presence' => $presence,
                'seen' => false,
            ]);
        };

        // Biggest first: it reaches a threshold with the fewest cards, which
        // leaves the rest of the hand free to threaten somewhere else.
        $valueOf = [];
        $ordered = [];
        $bluffs = [];
        foreach (array_values($hand) as $position => $card) {
            $cardId = (int) $card['id'];
            $valueOf[$cardId] = (int) $card['presence'];
            if ($valueOf[$cardId] > 0) {
                $ordered[] = [$position, $cardId];
            } else {
                $bluffs[] = $cardId;
            }
        }
        usort(
            $ordered,
            static fn(array $a, array $b): int
                => [$valueOf[$b[1]], $a[0]] <=> [$valueOf[$a[1]], $b[0]],
        );
        $real = array_map(static fn(array $entry): int => $entry[1], $ordered);

        // 1. Take the lead in every town the hand can still afford to lead in.
        $bestTarget = null;
        while ($real) {
            $budget = 0;
            foreach ($real as $cardId) {
                $budget += $valueOf[$cardId];
            }
            $target = self::mistLeadTarget($scenario, $board, $budget);
            if ($target === null) {
                break;
            }
            if ($bestTarget === null) {
                $bestTarget = $target;
            }
            $needed = Rules::troopPresence((int) $board[$target]['troops'], $scenario->unitPresence())
                - Rules::cardPresence($board[$target]) + 1;
            while ($real && $needed > 0) {
                $cardId = array_shift($real);
                $needed -= $valueOf[$cardId];
                $place($target, $cardId, $valueOf[$cardId]);
            }
        }

        // 2. Nothing left to flip: seed where the Empire has enough troops
        //    next door to come and make a fight of it. One card each — a
        //    second card on the same town says nothing new.
        while ($real) {
            $target = self::mistArrivalTarget($board);
            if ($target === null) {
                break;
            }
            $cardId = array_shift($real);
            $place($target, $cardId, $valueOf[$cardId]);
        }

        // 3. Anything still in hand deepens the town we led in first.
        if ($bestTarget !== null) {
            while ($real) {
                $cardId = array_shift($real);
                $place($bestTarget, $cardId, $valueOf[$cardId]);
            }
        }

        // 4. Bluffs, and any real card with nowhere better, one at a time.
        foreach (array_merge($real, $bluffs) as $cardId) {
            $place(self::mistBluffTarget($scenario, $board), $cardId, $valueOf[$cardId]);
        }

        return $placements;
    }

    /**
     * The garrisoned town to take the lead in next, or null.
     *
     * Affordable means the presence still in hand covers the whole deficit:
     * half a lead is a donation, since the Empire scores every card in a town
     * it wins.
     *
     * @param array<string, array> $board
     */
    private static function mistLeadTarget(Scenario $scenario, array $board, int $budget): ?string
    {
        $best = null;
        $bestKey = null;

        foreach ($board as $townId => $town) {
            if ($town['resolved'] || $town['troops'] <= 0) {
                continue;
            }
            $troopPresence = Rules::troopPresence((int) $town['troops'], $scenario->unitPresence());
            $deficit = $troopPresence - Rules::cardPresence($town) + 1;
            if ($deficit <= 0 || $deficit > $budget) {
                continue;
            }
            // Fewest troops in reach first — a lead the Empire cannot answer
            // next turn. Then the richest garrison, since that is the score.
            $key = [self::mistAdjacentTroops($board, $town), -$troopPresence, $townId];
            if ($bestKey === null || $key < $bestKey) {
                $best = $townId;
                $bestKey = $key;
            }
        }

        return $best;
    }

    /**
     * An empty town next to a garrison big enough to spare a troop.
     *
     * One troop marching out of a town of one abandons it, so a lone troop is
     * not really a neighbour. Two is the smallest garrison that can visit.
     *
     * @param array<string, array> $board
     */
    private static function mistArrivalTarget(array $board): ?string
    {
        $best = null;
        $bestKey = null;

        foreach ($board as $townId => $town) {
            if ($town['resolved'] || $town['troops'] > 0 || Rules::townCardCount($town) > 0) {
                continue;
            }
            $canVisit = false;
            foreach ($town['neighbors'] as $neighbor) {
                if ($board[$neighbor]['troops'] > 1) {
                    $canVisit = true;
                    break;
                }
            }
            if (!$canVisit) {
                continue;
            }
            $key = [-self::mistAdjacentTroops($board, $town), $townId];
            if ($bestKey === null || $key < $bestKey) {
                $best = $townId;
                $bestKey = $key;
            }
        }

        return $best;
    }

    /**
     * MistForce's bluff: the biggest garrison one more card makes look beaten,
     * and where Mist would put it when there is none. The Empire counts cards,
     * not presence, so a decoy on a pile level with its garrison costs it a
     * rescue or the town.
     *
     * @param array<string, array> $board
     */
    private static function mistForceBluffTarget(Scenario $scenario, array $board): string
    {
        $best = null;
        $bestKey = null;
        foreach ($board as $townId => $town) {
            if ($town['resolved'] || (int) $town['troops'] <= 0
                || self::globWorstCase($scenario, $town)
                    !== Rules::troopPresence((int) $town['troops'], $scenario->unitPresence())) {
                continue;
            }
            $key = [(int) $town['troops'], (string) $townId];
            if ($bestKey === null || $key > $bestKey) {
                $best = (string) $townId;
                $bestKey = $key;
            }
        }
        return $best ?? self::mistBluffTarget($scenario, $board);
    }

    /**
     * Where the next single card goes, re-read from the board each time.
     *
     * Empty towns beside troops first, tallest concentration first; then the
     * closest thing to a tied town, where one more card in the pile changes
     * what the Empire believes it is looking at. An empty town with no troops
     * anywhere near it is never chosen — nobody will walk into it, so the
     * bluff is spent on an audience of nobody — unless it is all that is left,
     * in which case the nearest one to a troop takes it.
     *
     * @param array<string, array> $board
     */
    private static function mistBluffTarget(Scenario $scenario, array $board): string
    {
        $best = null;
        $bestKey = null;

        foreach ($board as $townId => $town) {
            if ($town['resolved'] || $town['troops'] > 0 || Rules::townCardCount($town) > 0) {
                continue;
            }
            $adjacent = self::mistAdjacentTroops($board, $town);
            if ($adjacent === 0) {
                continue;
            }
            $key = [-$adjacent, $townId];
            if ($bestKey === null || $key < $bestKey) {
                $best = $townId;
                $bestKey = $key;
            }
        }
        if ($best !== null) {
            return $best;
        }

        // Towns where the two sides are closest: a pile that already looks
        // like a fight is the one an extra card can tip in the Empire's
        // reading.
        foreach ($board as $townId => $town) {
            if ($town['resolved']) {
                continue;
            }
            $adjacent = self::mistAdjacentTroops($board, $town);
            if ($town['troops'] <= 0 && Rules::townCardCount($town) === 0 && $adjacent === 0) {
                continue;
            }
            $gap = abs(
                Rules::cardPresence($town)
                - Rules::troopPresence((int) $town['troops'], $scenario->unitPresence())
            );
            $key = [$gap, -$adjacent, $townId];
            if ($bestKey === null || $key < $bestKey) {
                $best = $townId;
                $bestKey = $key;
            }
        }
        if ($best !== null) {
            return $best;
        }

        // Every open town is empty and out of reach of any troop. Forced, so
        // take the one the Empire would reach first.
        $hops = self::mistHopsToTroops($board);
        foreach ($board as $townId => $town) {
            if ($town['resolved']) {
                continue;
            }
            $key = [$hops[$townId] ?? count($board), $townId];
            if ($bestKey === null || $key < $bestKey) {
                $best = $townId;
                $bestKey = $key;
            }
        }

        return (string) $best;
    }

    /**
     * Troops standing in the towns next door, added up.
     *
     * Resolved towns count: an Empire garrison survives a town it won
     * (Decision 3) and can march out of it like any other.
     *
     * @param array<string, array> $towns
     */
    private static function mistAdjacentTroops(array $towns, array $town): int
    {
        $total = 0;
        foreach ($town['neighbors'] as $neighbor) {
            $total += (int) $towns[$neighbor]['troops'];
        }
        return $total;
    }

    /**
     * How many towns next door hold any troops at all.
     *
     * Deliberately a count of towns where mistAdjacentTroops is a sum of
     * troops: one asks how many directions a threat can come from, the other
     * how heavy it would be.
     *
     * @param array<string, array> $towns
     */
    private static function mistAdjacentOccupied(array $towns, array $town): int
    {
        $count = 0;
        foreach ($town['neighbors'] as $neighbor) {
            if ($towns[$neighbor]['troops'] > 0) {
                $count++;
            }
        }
        return $count;
    }

    /**
     * Distance from every town to the nearest troops, by road.
     *
     * @param array<string, array> $towns
     * @return array<string, int>
     */
    private static function mistHopsToTroops(array $towns): array
    {
        $distance = [];
        $frontier = [];
        foreach ($towns as $townId => $town) {
            if ($town['troops'] > 0) {
                $distance[$townId] = 0;
                $frontier[] = $townId;
            }
        }
        while ($frontier) {
            $current = array_shift($frontier);
            foreach ($towns[$current]['neighbors'] as $neighbor) {
                if (!isset($distance[$neighbor])) {
                    $distance[$neighbor] = $distance[$current] + 1;
                    $frontier[] = $neighbor;
                }
            }
        }
        return $distance;
    }

    // -- Mist2: lead with the richest garrison, not the safest one (issue #18) --

    /**
     * Port of Mist2Insurgency in sim/bots.py. Identical to mistInsurgencyTurn
     * except placement goes through mist2Placements, which leads with
     * mist2LeadTarget instead of mistLeadTarget.
     *
     * @param array<string, array> $towns
     * @param array<int, array{id: int, presence: int}> $hand
     * @return array{placements: array<string, int[]>, resolve: ?string}
     */
    public static function mist2InsurgencyTurn(Scenario $scenario, array $towns, array $hand): array
    {
        $board = $towns;

        $resolve = self::mistResolution($scenario, $board);
        if ($resolve !== null) {
            $board = self::mistApplyResolution($board, $resolve);
        }

        return [
            'placements' => self::mist2Placements($scenario, $board, $hand),
            'resolve' => $resolve,
        ];
    }

    /**
     * As mistPlacements, but the lead-taking pass calls mist2LeadTarget, or
     * mistForceLeadTarget with `$force`.
     *
     * @param array<string, array> $board
     * @param array<int, array{id: int, presence: int}> $hand
     * @return array<string, int[]>
     */
    private static function mist2Placements(Scenario $scenario, array $board, array $hand, bool $force = false): array
    {
        $anyOpen = false;
        foreach ($board as $town) {
            if (!$town['resolved']) {
                $anyOpen = true;
                break;
            }
        }
        if (!$anyOpen) {
            return [];
        }

        $placements = [];
        $place = static function (string $townId, int $cardId, int $presence) use (&$placements, &$board): void {
            $placements[$townId][] = $cardId;
            array_unshift($board[$townId]['pile'], [
                'id' => $cardId,
                'type' => "presence{$presence}",
                'presence' => $presence,
                'seen' => false,
            ]);
        };

        $valueOf = [];
        $ordered = [];
        $bluffs = [];
        foreach (array_values($hand) as $position => $card) {
            $cardId = (int) $card['id'];
            $valueOf[$cardId] = (int) $card['presence'];
            if ($valueOf[$cardId] > 0) {
                $ordered[] = [$position, $cardId];
            } else {
                $bluffs[] = $cardId;
            }
        }
        usort(
            $ordered,
            static fn(array $a, array $b): int
                => [$valueOf[$b[1]], $a[0]] <=> [$valueOf[$a[1]], $b[0]],
        );
        $real = array_map(static fn(array $entry): int => $entry[1], $ordered);

        $bestTarget = null;
        while ($real) {
            $budget = 0;
            foreach ($real as $cardId) {
                $budget += $valueOf[$cardId];
            }
            $target = $force
                ? self::mistForceLeadTarget($scenario, $board, $budget)
                : self::mist2LeadTarget($scenario, $board, $budget);
            if ($target === null) {
                break;
            }
            if ($bestTarget === null) {
                $bestTarget = $target;
            }
            $needed = $force
                ? self::mistForceLeadCost($scenario, $board[$target])
                : Rules::troopPresence((int) $board[$target]['troops'], $scenario->unitPresence())
                    - Rules::cardPresence($board[$target]) + 1;
            while ($real && $needed > 0) {
                $cardId = array_shift($real);
                $needed -= $valueOf[$cardId];
                $place($target, $cardId, $valueOf[$cardId]);
            }
        }

        while ($real) {
            $target = self::mistArrivalTarget($board);
            if ($target === null) {
                break;
            }
            $cardId = array_shift($real);
            $place($target, $cardId, $valueOf[$cardId]);
        }

        if ($bestTarget !== null) {
            while ($real) {
                $cardId = array_shift($real);
                $place($bestTarget, $cardId, $valueOf[$cardId]);
            }
        }

        foreach (array_merge($real, $bluffs) as $cardId) {
            $target = $force
                ? self::mistForceBluffTarget($scenario, $board)
                : self::mistBluffTarget($scenario, $board);
            $place($target, $cardId, $valueOf[$cardId]);
        }

        return $placements;
    }

    /**
     * The garrisoned town to take the lead in next, or null — richest first.
     *
     * MistBot's mistLeadTarget sorts by fewest troops in reach first, on the
     * theory that a lead only survives an Empire that can answer it. Against
     * an Empire that never breaks up its army, that rule always points away
     * from the only ground worth anything (issue #18): three human games saw
     * the rebels win six, four and one empty towns for zero while the actual
     * garrison went untouched. Game 3 showed the fix works instead: a bigger
     * garrison is a bigger prize, and clearing it by one costs no more than
     * clearing a small one by one. So richness decides first here, and
     * mistAdjacentTroops only breaks a tie between equally rich targets.
     *
     * @param array<string, array> $board
     */
    private static function mist2LeadTarget(Scenario $scenario, array $board, int $budget): ?string
    {
        $best = null;
        $bestKey = null;

        foreach ($board as $townId => $town) {
            if ($town['resolved'] || $town['troops'] <= 0) {
                continue;
            }
            $troopPresence = Rules::troopPresence((int) $town['troops'], $scenario->unitPresence());
            $deficit = $troopPresence - Rules::cardPresence($town) + 1;
            if ($deficit <= 0 || $deficit > $budget) {
                continue;
            }
            $key = [-$troopPresence, self::mistAdjacentTroops($board, $town), $townId];
            if ($bestKey === null || $key < $bestKey) {
                $best = $townId;
                $bestKey = $key;
            }
        }

        return $best;
    }

    // -- MistForce: Mist2 for Counterforce ----------------------------------

    /**
     * Port of MistForceInsurgency in sim/bots.py: attacks won towns and defends
     * its own. With the rule off it is Mist2, card for card. With it on, every
     * town the rebels do not hold is a target at the cost the defence bonus
     * sets, one they do hold is worth cards only while troops stand in it, and
     * the last open town is closed only when the final count is a win — which
     * is why this bot alone needs the scores. Parity: tests/test_counterforce.php.
     *
     * @param array<string, array> $towns
     * @param array<int, array{id: int, presence: int}> $hand
     * @param array{empire: int, insurgency: int} $scores
     * @return array{placements: array<string, int[]>, resolve: ?string}
     */
    public static function mistForceInsurgencyTurn(Scenario $scenario, array $towns, array $hand, array $scores): array
    {
        if (!$scenario->counterforce) {
            return self::mist2InsurgencyTurn($scenario, $towns, $hand);
        }
        $resolve = self::mistForceResolution($scenario, $towns, $scores);
        $board = $resolve === null ? $towns : self::mistApplyResolution($towns, $resolve);

        return [
            'placements' => self::mist2Placements($scenario, $board, $hand, true),
            'resolve' => $resolve,
        ];
    }

    /** MistForceInsurgency._lead_cost: presence still needed to win this town, or keep it. */
    private static function mistForceLeadCost(Scenario $scenario, array $town): int
    {
        $bonus = $town['resolved'] ? (int) $town['supply'] : 0;
        if ($town['winner'] === Rules::INSURGENCY) {
            $bonus = -$bonus;
        }
        return Rules::troopPresence((int) $town['troops'], $scenario->unitPresence())
            + $bonus - Rules::cardPresence($town) + 1;
    }

    /** MistForceInsurgency._prize: what winning here would score: the garrison, and the town if it is being taken. */
    private static function mistForcePrize(Scenario $scenario, array $town, string $townId): int
    {
        $taking = $town['winner'] !== Rules::INSURGENCY;
        return Rules::troopPresence((int) $town['troops'], $scenario->unitPresence())
            + ($scenario->locationValue && $taking ? (int) $scenario->towns[$townId]['value'] : 0);
    }

    /** MistForceInsurgency._resolution */
    private static function mistForceResolution(Scenario $scenario, array $board, array $scores): ?string
    {
        $closing = count(Rules::unresolvedTownIds($board)) === 1;
        $best = null;
        $bestKey = null;
        foreach (Rules::legalResolutions($board, Rules::INSURGENCY, true) as $townId) {
            $townId = (string) $townId;
            $town = $board[$townId];
            if (self::mistForceLeadCost($scenario, $town) > 0) {
                continue;
            }
            if ($closing && !$town['resolved']
                && !self::mistForceWinsByClosing($scenario, $board, $townId, $scores)) {
                continue;
            }
            $key = [
                self::mistForcePrize($scenario, $town, $townId),
                $town['winner'] !== Rules::INSURGENCY ? 1 : 0,
                self::mistAdjacentOccupied($board, $town),
                $townId,
            ];
            if ($bestKey === null || $key > $bestKey) {
                $best = $townId;
                $bestKey = $key;
            }
        }
        return $best;
    }

    /**
     * MistForceInsurgency._wins_by_closing: settle the board exactly as the
     * rules would and read the winner.
     */
    private static function mistForceWinsByClosing(
        Scenario $scenario, array $board, string $townId, array $scores,
    ): bool {
        $settle = static function (string $id) use ($scenario, &$board, &$scores): void {
            $outcome = Rules::resolveTown(
                $board, $id, $scenario->unitPresence(), $scenario->empireWinsTies,
                $scenario->locationValue ? (int) $scenario->towns[$id]['value'] : 0, true,
            );
            $scores[$outcome['winner']] += $outcome['points'] + $outcome['locationPoints'];
            $board = Rules::applyResolution($board, $id, $outcome['winner']);
        };
        $settle($townId);
        if ($scenario->finalSettling) {
            foreach (array_keys(array_filter($board, Rules::townIsChallenged(...))) as $id) {
                $settle((string) $id);
            }
        }
        $key = static fn(string $side): array =>
            [$scores[$side], ...Rules::tiebreak($board, $side, $scenario->unitPresence())];
        return $key(Rules::INSURGENCY) >= $key(Rules::EMPIRE);
    }

    /** MistForceInsurgency._lead_target */
    private static function mistForceLeadTarget(Scenario $scenario, array $board, int $budget): ?string
    {
        $best = null;
        $bestKey = null;
        foreach ($board as $townId => $town) {
            $townId = (string) $townId;
            if ($town['winner'] !== Rules::EMPIRE && (int) $town['troops'] === 0) {
                continue;   // ours and quiet, or open ground: mistArrivalTarget's question
            }
            $cost = self::mistForceLeadCost($scenario, $town);
            if ($cost <= 0 || $cost > $budget) {
                continue;
            }
            $key = [-self::mistForcePrize($scenario, $town, $townId), $cost,
                    self::mistAdjacentTroops($board, $town), $townId];
            if ($bestKey === null || $key < $bestKey) {
                $best = $townId;
                $bestKey = $key;
            }
        }
        return $best;
    }

    // -- the Empire --------------------------------------------------------

    /**
     * March toward tall piles, hold where we already look like we are winning,
     * and resolve when the estimate says we win by enough.
     *
     * @param array<string, array> $towns
     * @return array{generateAt: ?string, moves: array<int, array{from: string, to: string, count: int}>, resolve: ?string}
     */
    public static function empireTurn(Scenario $scenario, array $towns): array
    {
        $belief = self::belief($scenario, $towns);
        $estimateOf = [];
        foreach ($towns as $townId => $town) {
            $estimateOf[$townId] = self::estimate($belief, $town);
        }

        $open = [];
        foreach ($towns as $townId => $town) {
            if (!$town['resolved']) {
                $open[] = $townId;
            }
        }

        // Resolution happens first in the turn (Decision 4), so it is judged on
        // the troops standing now — there is no marching in and cashing out.
        $resolve = self::empireResolution($scenario, $towns, $open, $estimateOf);

        // A person resolves in a phase of its own and sees the result before
        // deciding anything else, so they may march a garrison out of a town
        // they just won. A bot submits its whole turn in one call and cannot
        // know how the fight went — and if it loses, those troops are gone
        // before the march, which makes the turn illegal. So it holds still
        // where it is fighting.
        $moves = array_values(array_filter(
            self::empireMoves($scenario, $towns, $estimateOf),
            static fn(array $move) => $move['from'] !== $resolve,
        ));

        return [
            'produce' => self::empireProduction($scenario, $towns),
            'moves' => $moves,
            'resolve' => $resolve,
        ];
    }

    /**
     * Build wherever there is capacity and supply for it.
     *
     * There is rarely a reason to leave capacity idle, so this takes what each
     * site offers until the network's ceiling runs out. Sites in the same
     * network share one ceiling, which is why the spare is tracked per network
     * rather than per town.
     *
     * @param array<string, array> $towns
     * @return array<string, int>
     */
    private static function empireProduction(Scenario $scenario, array $towns): array
    {
        $produce = [];
        $spare = [];

        foreach (Rules::productionSites($towns, $scenario->productionCost) as $site) {
            $component = Rules::componentOf($towns, $site);
            if (!$component) {
                // Nobody is standing here, so there is no network to overload —
                // and building is the only way back onto the board at all. The
                // troop brings the town's own supply with it.
                $produce[$site] = Rules::productionCapacity(
                    $towns,
                    $site,
                    $scenario->productionCost,
                );
                continue;
            }

            $key = implode(',', $component);
            if (!isset($spare[$key])) {
                // Building past the ceiling is legal; this bot declines to,
                // because nothing in it plans a march out to the supply that
                // would feed the overshoot. A policy, not a rule.
                $spare[$key] = Rules::headroom($towns, $site, $scenario->supplyPerTroop);
            }

            $want = min(
                Rules::productionCapacity($towns, $site, $scenario->productionCost),
                $spare[$key],
            );
            if ($want > 0) {
                $produce[$site] = $want;
                $spare[$key] -= $want;
            }
        }

        return $produce;
    }

    /**
     * @param array<string, array> $towns
     * @param array<string, float> $estimateOf
     * @return array<int, array{from: string, to: string, count: int}>
     */
    private static function empireMoves(Scenario $scenario, array $towns, array $estimateOf): array
    {
        $moves = [];

        foreach ($towns as $townId => $town) {
            if ($town['troops'] === 0 || !$town['neighbors']) {
                continue;
            }

            $best = $town['neighbors'][0];
            foreach ($town['neighbors'] as $neighbor) {
                if ($estimateOf[$neighbor] > $estimateOf[$best]) {
                    $best = $neighbor;
                }
            }

            // A resolved town has nothing left to win: march toward what does.
            if ($town['resolved']) {
                $moves[] = ['from' => $townId, 'to' => $best, 'count' => $town['troops']];
                continue;
            }

            $estimate = $estimateOf[$townId];
            $troopPresence = Rules::troopPresence((int) $town['troops'], $scenario->unitPresence());
            if ($estimate > 0 && $troopPresence >= $estimate * self::EMPIRE_CONFIDENCE) {
                continue; // hold: we think we already win here
            }
            if ($estimateOf[$best] > $estimate) {
                $moves[] = ['from' => $townId, 'to' => $best, 'count' => $town['troops']];
            }
        }

        return $moves;
    }

    /**
     * Cash a town we already hold and believe we win, before doing anything
     * else this turn (Decision 4).
     *
     * @param array<string, array> $towns
     * @param string[] $open
     * @param array<string, float> $estimateOf
     */
    private static function empireResolution(
        Scenario $scenario,
        array $towns,
        array $open,
        array $estimateOf,
    ): ?string {
        $resolve = null;
        $best = -1.0;

        foreach ($open as $townId) {
            if ($towns[$townId]['troops'] <= 0) {
                continue;
            }
            $estimate = $estimateOf[$townId];
            $troopPresence = Rules::troopPresence((int) $towns[$townId]['troops'], $scenario->unitPresence());
            if ($troopPresence < $estimate * self::EMPIRE_CONFIDENCE) {
                continue;
            }
            if ($estimate < self::EMPIRE_MIN_SCORE) {
                continue;
            }
            if ($estimate > $best) {
                $best = $estimate;
                $resolve = $townId;
            }
        }

        return $resolve;
    }

    // -- the Empire, playing for the network -------------------------------

    /**
     * Plays for the supply network, and only fights battles it has already won.
     *
     * `empireTurn` above marches at the tallest pile it can find and resolves
     * on a ratio it believes in. This one does neither. It plays the way the
     * game has actually been played well at a table: resolve only a *certain*
     * win, judged against the worst the face-down cards could possibly be; then
     * spread outward in a wave, because the ceiling is what keeps an army alive
     * and a three-card hand cannot contest three new towns at once; and
     * withdraw a garrison that has fallen behind rather than feed it in.
     *
     * The objective is *ceiling*, not points. Points arrive as a by-product of
     * resolving towns it was already safe in — which is why an expansion
     * prefers a seeded town it can beat over an empty one: the supply is the
     * same and the presence is free.
     *
     * A direct port of GlobEmpire in sim/bots.py. If the two disagree, this one
     * is wrong.
     *
     * @param array<string, array> $towns
     * @return array{produce: array<string, int>, moves: array<int, array{from: string, to: string, count: int}>, resolve: ?string, disband: array<string, int>}
     */
    public static function globEmpireTurn(Scenario $scenario, array $towns): array
    {
        // Everything is planned against a copy of the board with the resolution
        // already applied, in the engine's own order: resolve, build, march.
        // Planning the march *before* the build is what implements "overbuild
        // is fine if this turn's moves cover it" — by the time production is
        // chosen the new ceiling is a fact rather than a promise.
        $board = $towns;

        $resolve = self::globResolution($scenario, $board);
        if ($resolve !== null) {
            $board = self::globApplyResolution($board, $resolve);
        }

        // Production is legal against the board as it stands when the troops
        // are built — before the march — but it is *paid for* by the network
        // the march leaves behind.
        $standing = $board;
        $moves = self::globMoves($scenario, $board);
        $produce = self::globProduction($scenario, $standing, $board);
        foreach ($produce as $townId => $count) {
            $board[$townId]['troops'] += $count;
        }

        return [
            'produce' => $produce,
            'moves' => $moves,
            'resolve' => $resolve,
            'disband' => self::globDisband($scenario, $board),
        ];
    }

    /**
     * The most presence a pile could possibly be hiding.
     *
     * Face-up cards count exactly. A look moves a card out of the pile and on
     * to the table, so everything the bot has peeked at is already in
     * `revealed` and is used here without any extra bookkeeping. Whatever is
     * still face down is assumed to be the best card in the deck.
     *
     * This is an upper bound on real presence, which is what makes a
     * resolution against it *certain* rather than merely likely.
     *
     * On a board marked by `monoForceEmpireTurn` the defence bonus of a
     * resolved town is in the number too, on whichever side holds it.
     *
     * @param array{pile: array, revealed: array} $town
     */
    public static function globWorstCase(Scenario $scenario, array $town): int
    {
        if (!empty($town['force']) && $town['resolved']) {
            $town['force'] = false;
            $cards = self::globWorstCase($scenario, $town);
            $bonus = (int) $town['supply'];
            return $town['winner'] === Rules::EMPIRE ? max(0, $cards - $bonus) : $cards + $bonus;
        }

        $known = 0;
        foreach ($town['revealed'] as $card) {
            $known += (int) $card['presence'];
        }
        return $known + count($town['pile']) * $scenario->maxCardPresence();
    }

    /** Troops required to hold a town against anything it could be hiding. */
    private static function globGarrisonNeeded(Scenario $scenario, array $town): int
    {
        if ($town['resolved']) {
            return 0;
        }
        return (int) ceil(self::globWorstCase($scenario, $town) / $scenario->unitPresence());
    }

    /**
     * Take a certain win, richest first; never a gamble.
     *
     * An empty town is a certain win worth nothing, and worth taking anyway
     * when there is nothing better: it locks the town's supply and production
     * to the Empire for the rest of the game.
     *
     * A win here is certain, so the garrison is *not* spent (Decision 3) and
     * may march out in the same turn. That is why this bot does not use the
     * "hold still where you are fighting" filter `empireTurn` does — the filter
     * exists for a bot that cannot know how its fight went, and this one has
     * already checked.
     *
     * @param array<string, array> $towns
     */
    private static function globResolution(Scenario $scenario, array $towns): ?string
    {
        $best = null;
        $bestKey = null;

        foreach ($towns as $townId => $town) {
            if ($town['resolved'] || $town['troops'] <= 0) {
                continue;
            }
            $worst = self::globWorstCase($scenario, $town);
            if (Rules::troopPresence((int) $town['troops'], $scenario->unitPresence()) < $worst) {
                continue;
            }
            // Richest first for the points; then a production town, whose
            // ownership survives the garrison marching away; then stable.
            $key = [$worst, Rules::townProduction($town), $townId];
            if ($bestKey === null || $key > $bestKey) {
                $best = $townId;
                $bestKey = $key;
            }
        }

        return $best;
    }

    /**
     * The board as it stands once a resolution the Empire is certain to win has
     * been applied: the town freezes, the cards come off, the garrison stays.
     *
     * @param array<string, array> $towns
     * @return array<string, array>
     */
    private static function globApplyResolution(array $towns, string $townId): array
    {
        $towns[$townId]['resolved'] = true;
        $towns[$townId]['winner'] = Rules::EMPIRE;
        $towns[$townId]['pile'] = [];
        $towns[$townId]['revealed'] = [];
        return $towns;
    }

    /**
     * Reinforce or withdraw what is losing, then spread into what is free.
     *
     * `$board` is mutated as moves are committed, so each decision sees the
     * consequences of the last one. `$origin` and `$departed` track what may
     * still legally leave a town: the engine checks departures against the
     * garrison as it stood at the start of the turn, before any arrivals.
     *
     * @param array<string, array> $board
     * @return array<int, array{from: string, to: string, count: int}>
     */
    private static function globMoves(Scenario $scenario, array &$board): array
    {
        $origin = [];
        foreach ($board as $townId => $town) {
            $origin[$townId] = (int) $town['troops'];
        }
        $departed = [];
        $moves = [];
        $tolerated = self::globOverage($scenario, $board);

        // Bound by reference, not by value: an arrow function would capture
        // `$departed` as it was when the closure was made, which is empty.
        /** Troops in this town that have not already been ordered out. */
        $available = static function (string $townId) use ($origin, &$departed): int {
            return $origin[$townId] - ($departed[$townId] ?? 0);
        };

        /** What can leave without abandoning a town we are winning. */
        $spare = function (string $townId) use ($scenario, &$board, &$origin, &$departed): int {
            $keep = self::globGarrisonNeeded($scenario, $board[$townId]);
            $free = $origin[$townId] - ($departed[$townId] ?? 0);
            return max(0, min($free, (int) $board[$townId]['troops'] - $keep));
        };

        /** Apply a move if the networks it leaves behind can still eat. */
        $commit = function (string $from, string $to, int $count)
            use ($scenario, &$board, &$departed, &$moves, $tolerated): bool {
            if ($count <= 0) {
                return false;
            }
            $board[$from]['troops'] -= $count;
            $board[$to]['troops'] += $count;
            if (self::globOverage($scenario, $board) > $tolerated) {
                $board[$from]['troops'] += $count;
                $board[$to]['troops'] -= $count;
                return false;
            }
            $departed[$from] = ($departed[$from] ?? 0) + $count;
            $moves[] = ['from' => $from, 'to' => $to, 'count' => $count];
            return true;
        };

        self::globRescue($scenario, $board, $available, $spare, $commit);
        self::globExpand($scenario, $board, $spare, $commit);

        return $moves;
    }

    /**
     * Reinforce a garrison that can be saved; withdraw one that cannot.
     *
     * A town is in trouble when the worst its pile could be beats the troops
     * standing in it by RETREAT_MARGIN or more. Being behind by less is left
     * alone: the pile is an upper bound, not a reading, and a single card is as
     * likely to be a bluff as a threat.
     *
     * Reinforcement is all-or-nothing. Sending two troops into a town that
     * needs three loses three troops instead of one, which is the mistake the
     * margin exists to stop.
     *
     * @param array<string, array> $board
     */
    private static function globRescue(
        Scenario $scenario,
        array &$board,
        callable $available,
        callable $spare,
        callable $commit,
    ): void {
        $deficit = fn(array $town): int => self::globWorstCase($scenario, $town)
            - Rules::troopPresence((int) $town['troops'], $scenario->unitPresence());

        $troubled = [];
        foreach ($board as $townId => $town) {
            if (!$town['resolved'] && $town['troops'] > 0
                && $deficit($town) >= self::GLOB_RETREAT_MARGIN) {
                $troubled[$townId] = $deficit($town);
            }
        }
        arsort($troubled);

        foreach (array_keys($troubled) as $townId) {
            $wanted = self::globGarrisonNeeded($scenario, $board[$townId])
                - (int) $board[$townId]['troops'];

            $helpers = [];
            foreach ($board[$townId]['neighbors'] as $neighbor) {
                if ($spare($neighbor) > 0) {
                    $helpers[$neighbor] = $spare($neighbor);
                }
            }
            arsort($helpers);
            $helperIds = array_keys($helpers);

            if (array_sum($helpers) >= $wanted) {
                foreach ($helperIds as $helper) {
                    if ($wanted <= 0) {
                        break;
                    }
                    $sending = min($spare($helper), $wanted);
                    if ($commit($helper, $townId, $sending)) {
                        $wanted -= $sending;
                    }
                }
                if ($wanted <= 0) {
                    continue;
                }
                // The supply check refused part of the relief; fall through and
                // treat the town as unsavable rather than leave it half-fed.
            }

            $retreat = self::globRetreatTo($scenario, $board, $townId);
            if ($retreat !== null) {
                $commit($townId, $retreat, $available($townId));
                continue;
            }

            // Nowhere safe to go: mass here instead and come back at it later
            // as one stack rather than a trickle.
            foreach ($helperIds as $helper) {
                $commit($helper, $townId, $spare($helper));
            }
        }
    }

    /**
     * The best neighbouring town to fall back into, or null to stand fast.
     *
     * Falling back is only worth it if the destination is somewhere the
     * garrison is safe and still fed: a town the rebels have already won
     * supplies nothing, and a town with a taller pile than this one is the same
     * mistake one step sideways.
     *
     * @param array<string, array> $board
     */
    private static function globRetreatTo(Scenario $scenario, array $board, string $townId): ?string
    {
        $arriving = (int) $board[$townId]['troops'];
        $best = null;
        $bestKey = null;

        foreach ($board[$townId]['neighbors'] as $neighborId) {
            $neighbor = $board[$neighborId];
            if ($neighbor['resolved'] && $neighbor['winner'] === Rules::INSURGENCY) {
                continue; // permanently barren ground
            }
            $garrison = Rules::troopPresence(
                (int) $neighbor['troops'] + $arriving,
                $scenario->unitPresence(),
            );
            if ($garrison < self::globWorstCase($scenario, $neighbor)) {
                continue; // losing there too
            }
            $key = [
                $neighbor['resolved'] ? 1 : 0,        // settled ground first
                $neighbor['troops'] > 0 ? 1 : 0,      // then somewhere we stand
                Rules::townSupply($neighbor),
                $neighborId,
            ];
            if ($bestKey === null || $key > $bestKey) {
                $best = $neighborId;
                $bestKey = $key;
            }
        }

        return $best;
    }

    /**
     * Spread into every free town this turn's troops can certainly hold.
     *
     * Taken one at a time, re-deriving the options after each, because every
     * move changes the network and therefore what the next one can afford. The
     * preference is for a *seeded* town over an empty one: the supply is
     * identical and the presence is points the Empire will collect when it
     * resolves the town next turn.
     *
     * @param array<string, array> $board
     */
    private static function globExpand(
        Scenario $scenario,
        array &$board,
        callable $spare,
        callable $commit,
    ): void {
        $toward = self::globProductionDistance($board);

        while (true) {
            $candidates = [];
            foreach ($board as $sourceId => $source) {
                if ($spare($sourceId) <= 0) {
                    continue;
                }
                foreach ($source['neighbors'] as $targetId) {
                    $target = $board[$targetId];
                    if ($target['resolved'] || $target['troops'] > 0) {
                        continue;
                    }
                    $worst = self::globWorstCase($scenario, $target);
                    $needed = max(1, (int) ceil($worst / $scenario->unitPresence()));
                    if ($needed > $spare($sourceId)) {
                        continue; // cannot be sure of it, so not worth the troops
                    }
                    $candidates[] = [
                        'key' => [
                            $worst,                                 // points, if any
                            Rules::townSupply($target),             // ceiling
                            Rules::townProduction($target),
                            -($toward[$targetId] ?? 99),            // toward a factory
                            $targetId,
                        ],
                        'move' => [$sourceId, $targetId, $needed],
                    ];
                }
            }

            usort($candidates, static fn(array $a, array $b) => $b['key'] <=> $a['key']);

            // The first move the supply check will accept. A refusal is not the
            // end of expansion: a cheaper town elsewhere may still fit.
            $committed = false;
            foreach ($candidates as $candidate) {
                [$from, $to, $count] = $candidate['move'];
                if ($commit($from, $to, $count)) {
                    $committed = true;
                    break;
                }
            }
            if (!$committed) {
                return;
            }
        }
    }

    /**
     * Build up to the ceiling the board will have once the marching is done.
     *
     * `$standing` is the board at the moment the troops are raised, which is
     * what decides where building is legal at all; `$board` is the board the
     * march leaves behind, which is what has to feed them. Because the march is
     * already planned, an overbuild the network is about to grow into is simply
     * a build that fits — which is the whole of "you may build past the ceiling
     * if you are sure you will reach the supply this turn".
     *
     * @param array<string, array> $standing
     * @param array<string, array> $board
     * @return array<string, int>
     */
    private static function globProduction(Scenario $scenario, array $standing, array $board): array
    {
        $produce = [];
        // A copy: PHP arrays are values, so the caller's board is untouched.
        $after = $board;

        foreach (Rules::productionSites($standing, $scenario->productionCost) as $site) {
            // Where the garrison has marched out, the new troop joins whatever
            // network stands next door, so it is that network's room that
            // counts. Taking the site as a network of its own had the bots
            // raise a troop a turn beside a starving army (2026-12-25).
            $garrison = (int) $after[$site]['troops'];
            $after[$site]['troops'] = max($garrison, 1);
            $component = Rules::componentOf($after, $site);
            $after[$site]['troops'] = $garrison;

            $room = max(
                0,
                Rules::ceiling($after, $component, $scenario->supplyPerTroop)
                    - Rules::troopsIn($after, $component),
            );
            $want = min(
                Rules::productionCapacity($standing, $site, $scenario->productionCost),
                $room,
            );
            if ($want > 0) {
                $produce[$site] = $want;
                $after[$site]['troops'] = $garrison + $want;
            }
        }

        return $produce;
    }

    /**
     * Name where attrition losses should fall so they do not cut the line.
     *
     * Left alone, attrition takes from the largest garrison, which is often a
     * junction. A town with more troops than the network is over can give some
     * up without emptying, and an emptied town that nothing else routes through
     * costs only its own supply. Anything not named here is still available to
     * the engine, so this is a preference, not a constraint.
     *
     * @param array<string, array> $board
     * @return array<string, int>
     */
    private static function globDisband(Scenario $scenario, array $board): array
    {
        $disband = [];

        foreach (Rules::components($board) as $component) {
            $over = Rules::troopsIn($board, $component)
                - Rules::ceiling($board, $component, $scenario->supplyPerTroop);
            if ($over <= 0) {
                continue;
            }

            $order = $component;
            usort(
                $order,
                static fn(string $a, string $b) => $board[$b]['troops'] <=> $board[$a]['troops'],
            );

            foreach ($order as $townId) {
                $troops = (int) $board[$townId]['troops'];
                if ($troops > $over || !self::globIsJunction($board, $component, $townId)) {
                    $disband[$townId] = $troops;
                }
            }
        }

        return $disband;
    }

    /**
     * Troops across the whole board that their networks cannot feed.
     *
     * @param array<string, array> $towns
     */
    private static function globOverage(Scenario $scenario, array $towns): int
    {
        $over = 0;
        foreach (Rules::components($towns) as $component) {
            $over += max(
                0,
                Rules::troopsIn($towns, $component)
                    - Rules::ceiling($towns, $component, $scenario->supplyPerTroop),
            );
        }
        return $over;
    }

    /**
     * Whether emptying this town would break its network in two.
     *
     * @param array<string, array> $towns
     * @param string[] $component
     */
    private static function globIsJunction(array $towns, array $component, string $townId): bool
    {
        $rest = array_values(array_diff($component, [$townId]));
        if (count($rest) <= 1) {
            return false;
        }

        $inRest = array_flip($rest);
        $seen = [$rest[0] => true];
        $frontier = [$rest[0]];
        while ($frontier) {
            $current = array_pop($frontier);
            foreach ($towns[$current]['neighbors'] as $neighbor) {
                if (isset($inRest[$neighbor]) && !isset($seen[$neighbor])) {
                    $seen[$neighbor] = true;
                    $frontier[] = $neighbor;
                }
            }
        }

        return count($seen) !== count($rest);
    }

    /**
     * Hops from each town to the nearest factory the Empire does not hold.
     *
     * Used only as a tie-break: when two expansions look equally good, take the
     * one that walks toward a second production town.
     *
     * @param array<string, array> $towns
     * @return array<string, int>
     */
    private static function globProductionDistance(array $towns): array
    {
        $distance = [];
        $frontier = [];
        foreach ($towns as $townId => $town) {
            if (Rules::townProduction($town) > 0 && !Rules::empireHolds($town)) {
                $distance[$townId] = 0;
                $frontier[] = $townId;
            }
        }

        while ($frontier) {
            $current = array_shift($frontier);
            foreach ($towns[$current]['neighbors'] as $neighbor) {
                if (!isset($distance[$neighbor])) {
                    $distance[$neighbor] = $distance[$current] + 1;
                    $frontier[] = $neighbor;
                }
            }
        }

        return $distance;
    }

    // -- Glob2: a much tighter leash on isolated garrisons (issue #18) ------

    /**
     * Port of Glob2Empire.choose in sim/bots.py. Identical to
     * globEmpireTurn except moves go through glob2Moves, which derives the
     * Empire's main component once and hands it to glob2Rescue.
     *
     * @param array<string, array> $towns
     * @return array{produce: array<string, int>, moves: array<int, array{from: string, to: string, count: int}>, resolve: ?string, disband: array<string, int>}
     */
    public static function glob2EmpireTurn(Scenario $scenario, array $towns): array
    {
        $board = $towns;

        $resolve = self::globResolution($scenario, $board);
        if ($resolve !== null) {
            $board = self::globApplyResolution($board, $resolve);
        }

        $standing = $board;
        $moves = self::glob2Moves($scenario, $board);
        $produce = self::globProduction($scenario, $standing, $board);
        foreach ($produce as $townId => $count) {
            $board[$townId]['troops'] += $count;
        }

        return [
            'produce' => $produce,
            'moves' => $moves,
            'resolve' => $resolve,
            'disband' => self::globDisband($scenario, $board),
        ];
    }

    /**
     * The Empire's main body: the network holding the most troops.
     *
     * Ties broken by town count and then by the joined town ids, purely so
     * the choice is deterministic — neither tie-break means anything on its
     * own, and real ties are rare enough not to matter.
     *
     * Rules::components already returns each network sorted, so the result
     * here compares equal (===) to whatever Rules::componentOf later returns
     * for a town still in the same network, with no extra sorting needed.
     *
     * @param array<string, array> $board
     * @return string[]
     */
    private static function glob2HomeComponent(array $board): array
    {
        $best = [];
        $bestKey = null;
        foreach (Rules::components($board) as $component) {
            $key = [Rules::troopsIn($board, $component), count($component), implode(',', $component)];
            if ($bestKey === null || $key > $bestKey) {
                $best = $component;
                $bestKey = $key;
            }
        }
        return $best;
    }

    /**
     * As globMoves, but derives the Empire's main component once up front and
     * hands it to glob2Rescue so trouble can be judged by a different
     * standard depending on whether help is reachable.
     *
     * @param array<string, array> $board
     * @return array<int, array{from: string, to: string, count: int}>
     */
    private static function glob2Moves(Scenario $scenario, array &$board): array
    {
        $origin = [];
        foreach ($board as $townId => $town) {
            $origin[$townId] = (int) $town['troops'];
        }
        $departed = [];
        $moves = [];
        $tolerated = self::globOverage($scenario, $board);
        $home = self::glob2HomeComponent($board);

        $available = static function (string $townId) use ($origin, &$departed): int {
            return $origin[$townId] - ($departed[$townId] ?? 0);
        };

        $spare = function (string $townId) use ($scenario, &$board, &$origin, &$departed): int {
            $keep = self::globGarrisonNeeded($scenario, $board[$townId]);
            $free = $origin[$townId] - ($departed[$townId] ?? 0);
            return max(0, min($free, (int) $board[$townId]['troops'] - $keep));
        };

        $commit = function (string $from, string $to, int $count)
            use ($scenario, &$board, &$departed, &$moves, $tolerated): bool {
            if ($count <= 0) {
                return false;
            }
            $board[$from]['troops'] -= $count;
            $board[$to]['troops'] += $count;
            if (self::globOverage($scenario, $board) > $tolerated) {
                $board[$from]['troops'] += $count;
                $board[$to]['troops'] -= $count;
                return false;
            }
            $departed[$from] = ($departed[$from] ?? 0) + $count;
            $moves[] = ['from' => $from, 'to' => $to, 'count' => $count];
            return true;
        };

        self::glob2Rescue($scenario, $board, $available, $spare, $commit, $home);
        self::globExpand($scenario, $board, $spare, $commit);

        return $moves;
    }

    /**
     * As globRescue, but a garrison outside `$home` reacts at
     * GLOB2_ISOLATED_MARGIN instead of GLOB_RETREAT_MARGIN. Everything past
     * the threshold — all-or-nothing reinforcement, withdrawing rather than
     * standing half-fed — is unchanged; only the deficit that counts as
     * "trouble" differs by whether the rest of the army is in reach.
     *
     * @param array<string, array> $board
     * @param string[] $home
     */
    private static function glob2Rescue(
        Scenario $scenario,
        array &$board,
        callable $available,
        callable $spare,
        callable $commit,
        array $home,
    ): void {
        $deficit = fn(array $town): int => self::globWorstCase($scenario, $town)
            - Rules::troopPresence((int) $town['troops'], $scenario->unitPresence());

        $marginFor = function (string $townId) use ($board, $home): int {
            return Rules::componentOf($board, $townId) === $home
                ? self::GLOB_RETREAT_MARGIN
                : self::GLOB2_ISOLATED_MARGIN;
        };

        $troubled = [];
        foreach ($board as $townId => $town) {
            if (!$town['resolved'] && $town['troops'] > 0
                && $deficit($town) >= $marginFor($townId)) {
                $troubled[$townId] = $deficit($town);
            }
        }
        arsort($troubled);

        foreach (array_keys($troubled) as $townId) {
            $wanted = self::globGarrisonNeeded($scenario, $board[$townId])
                - (int) $board[$townId]['troops'];

            $helpers = [];
            foreach ($board[$townId]['neighbors'] as $neighbor) {
                if ($spare($neighbor) > 0) {
                    $helpers[$neighbor] = $spare($neighbor);
                }
            }
            arsort($helpers);
            $helperIds = array_keys($helpers);

            if (array_sum($helpers) >= $wanted) {
                foreach ($helperIds as $helper) {
                    if ($wanted <= 0) {
                        break;
                    }
                    $sending = min($spare($helper), $wanted);
                    if ($commit($helper, $townId, $sending)) {
                        $wanted -= $sending;
                    }
                }
                if ($wanted <= 0) {
                    continue;
                }
                // The supply check refused part of the relief; fall through and
                // treat the town as unsavable rather than leave it half-fed.
            }

            $retreat = self::globRetreatTo($scenario, $board, $townId);
            if ($retreat !== null) {
                $commit($townId, $retreat, $available($townId));
                continue;
            }

            foreach ($helperIds as $helper) {
                $commit($helper, $townId, $spare($helper));
            }
        }
    }

    // -- ImperialMonolithBot -------------------------------------------------
    //
    // Ported from ImperialMonolithBot in sim/bots.py, which is the
    // specification: one army, never beaten where it stands. The rules and the
    // reasoning are in that class's docstring; each function below names the
    // Python method it mirrors. Parity is pinned by tests/test_monolith.php
    // against tests/fixtures/monolith_parity.jsonl.

    /** GlobEmpire's retreat margin is 5; the Monolith never stands where it could lose. */
    private const MONOLITH_RETREAT_MARGIN = 0;

    /**
     * @param array<string, array> $towns
     * @return array{produce: array<string, int>, moves: array<int, array{from: string, to: string, count: int}>, resolve: ?string, disband: array<string, int>}
     */
    public static function monolithEmpireTurn(Scenario $scenario, array $towns): array
    {
        return self::monolithTurn($scenario, $towns, false);
    }

    /**
     * MonoLocEmpire: the Monolith playing for ground, for location scoring.
     *
     * The same turn with two differences, both carried by `$claims`: a claim
     * step before the army marches (monolocClaim), and rebel-won ground that
     * can be walked through (monolithPassable). Parity is pinned by
     * tests/test_monoloc.php against tests/fixtures/monoloc_parity.jsonl.
     *
     * @param array<string, array> $towns
     * @return array{produce: array<string, int>, moves: array<int, array{from: string, to: string, count: int}>, resolve: ?string, disband: array<string, int>}
     */
    public static function monolocEmpireTurn(Scenario $scenario, array $towns): array
    {
        return self::monolithTurn($scenario, $towns, true);
    }

    /**
     * The Empire GPT: MonoLoc with three choices handed to a trained model.
     *
     * Ported from ClaimingMonoLoc in gpt/empire_policy.py, the specification.
     * The model chooses which location to resolve — a gamble included, which
     * MonoLoc never takes — which open locations to claim and with how many
     * troops (up to GPT_MAX_CLAIMS picks, a repeat sends a second), and where
     * the army goes. MonoLoc does everything else: withdrawal, gathering,
     * pickets, building, losses. A gamble is not applied to the plan, since the
     * bot cannot know how the hidden cards fall: the garrison holds still and
     * nothing is built there. Parity is pinned by tests/test_gpt.php.
     *
     * @param array<string, array> $towns
     * @return array{produce: array<string, int>, moves: array<int, array{from: string, to: string, count: int}>, resolve: ?string, disband: array<string, int>}
     */
    public static function gptEmpireTurn(Scenario $scenario, array $towns, ?GptChooser $chooser = null): array
    {
        $chooser ??= new GptChooser();
        $chooser->begin($scenario, $towns);
        $board = $towns;

        $occupied = [];
        foreach ($board as $townId => $town) {
            if (!$town['resolved'] && (int) $town['troops'] > 0) {
                $occupied[] = (string) $townId;
            }
        }
        sort($occupied);
        $resolve = $chooser->pick(array_merge([null], $occupied));

        $gamble = null;
        if ($resolve !== null) {
            $certain = Rules::troopPresence((int) $board[$resolve]['troops'], $scenario->unitPresence())
                >= self::globWorstCase($scenario, $board[$resolve]);
            if ($certain) {
                $board = self::globApplyResolution($board, $resolve);
            } else {
                $gamble = $resolve;
            }
        }

        $standing = $board;
        $moves = self::monolithMoves($scenario, $board, true, $chooser, $gamble);
        $produce = self::monolithProduction($scenario, $standing, $board);
        if ($gamble !== null) {
            // _hold: nothing marches out of a fight whose outcome is unknown
            $moves = array_values(array_filter($moves, static fn(array $m) => $m['from'] !== $gamble));
            unset($produce[$gamble]);
        }
        foreach ($produce as $townId => $count) {
            $board[$townId]['troops'] += $count;
        }

        return [
            'produce' => $produce,
            'moves' => $moves,
            'resolve' => $resolve,
            'disband' => self::globDisband($scenario, $board),
        ];
    }

    /** ClaimingMonoLoc: how many claims the model may make in one turn. */
    private const GPT_MAX_CLAIMS = 4;

    /**
     * ClaimingMonoLoc._claim: the model's picks, one troop each, until it stops.
     */
    private static function gptClaims(
        Scenario $scenario, array &$board, callable $available, callable $commit,
        GptChooser $chooser, ?string $gamble,
    ): void {
        for ($n = 0; $n < self::GPT_MAX_CLAIMS; $n++) {
            $legal = self::gptLegalClaims($scenario, $board, $available, $gamble);
            if (!$legal) {
                return;
            }
            $targets = array_keys($legal);
            sort($targets);
            $target = $chooser->pick(array_merge([null], $targets));
            if ($target === null || !$commit($legal[$target], $target, 1)) {
                return;
            }
        }
    }

    /**
     * ClaimingMonoLoc.legal_claims: target => the source its troop would come from.
     *
     * MonoLoc's conditions on the source and none on the target beyond being
     * open and not the army's own town.
     *
     * @return array<string, string>
     */
    private static function gptLegalClaims(
        Scenario $scenario, array $board, callable $available, ?string $gamble,
    ): array {
        $army = self::monolithArmyTown($board);
        $out = [];
        foreach ($board as $targetId => $target) {
            $targetId = (string) $targetId;
            if ($target['resolved'] || $targetId === $army) {
                continue;
            }
            $best = null;
            $bestKey = null;
            foreach ($target['neighbors'] as $src) {
                $src = (string) $src;
                if ($src === $gamble) {
                    continue;
                }
                $source = $board[$src];
                $keep = $source['resolved'] ? 0 : 1;
                if ($available($src) - $keep < 1) {
                    continue;
                }
                if (!self::monolithSafeWith($scenario, $board, $src, (int) $source['troops'] - 1)) {
                    continue;
                }
                if (self::monolocStarves($scenario, $board, $src, $targetId)) {
                    continue;
                }
                $key = [$available($src), $src];        // the deepest source, as MonoLoc
                if ($bestKey === null || $key > $bestKey) {
                    $best = $src;
                    $bestKey = $key;
                }
            }
            if ($best !== null) {
                $out[$targetId] = $best;
            }
        }
        return $out;
    }

    /**
     * SteeredMonoLoc._march_the_army: stay or step to a neighbour, as the model chooses.
     *
     * Choosing what MonoLoc would have done is MonoLoc's move exactly,
     * retreats and all; anything else moves the whole army bar a troop left
     * on ground already won.
     */
    private static function gptMarchTheArmy(
        Scenario $scenario, array &$board, string $army, callable $available, callable $commit,
        GptChooser $chooser,
    ): string {
        $shadow = $board;
        $dryCommit = static function (string $src, string $dst, int $quantity)
            use (&$shadow, $available): bool {
            if ($quantity <= 0 || $quantity > $available($src)) {
                return false;
            }
            $shadow[$src]['troops'] -= $quantity;
            $shadow[$dst]['troops'] += $quantity;
            return true;
        };
        $default = self::monolithMarchTheArmy($scenario, $shadow, $army, $available, $dryCommit, true);

        $neighbors = array_map('strval', $board[$army]['neighbors']);
        sort($neighbors);
        $chosen = $chooser->pick(array_merge([$army], $neighbors));

        if ($chosen === $default) {
            return self::monolithMarchTheArmy($scenario, $board, $army, $available, $commit, true);
        }
        if ($chosen === $army) {
            return $army;
        }
        $here = $board[$army];
        $keep = ($here['resolved'] && $here['winner'] === Rules::EMPIRE) ? 1 : 0;
        $moving = $available($army) - $keep;
        if ($moving > 0 && $commit($army, $chosen, $moving)) {
            return $chosen;
        }
        return $army;
    }

    /**
     * @param array<string, array> $towns
     * @param bool $claims MonoLoc rather than the Monolith
     */
    private static function monolithTurn(Scenario $scenario, array $towns, bool $claims): array
    {
        // GlobEmpire.choose: resolve, plan the march, then build to what the
        // march leaves behind, then name losses.
        $board = $towns;

        $resolve = self::isForce($board)
            ? self::monoForceResolution($scenario, $board)
            : self::globResolution($scenario, $board);
        if ($resolve !== null) {
            $board = self::globApplyResolution($board, $resolve);
        }

        $standing = $board;
        // Builds MonoForce already spent on reinforcement, and put on $board.
        $raised = [];
        $moves = self::monolithMoves($scenario, $board, $claims, raised: $raised);
        $produce = array_diff_key(self::monolithProduction($scenario, $standing, $board), $raised);
        foreach ($produce as $townId => $count) {
            $board[$townId]['troops'] += $count;
        }
        $produce += $raised;

        return [
            'produce' => $produce,
            'moves' => $moves,
            'resolve' => $resolve,
            'disband' => self::globDisband($scenario, $board),
        ];
    }

    // -- MonoForce: MonoLoc for Counterforce -----------------------------------
    //
    // Ported from MonoForceEmpire in sim/bots.py, the specification: takes towns
    // back and defends its own. It is MonoLoc's turn with a different idea of
    // what is safe, and that idea is carried on the board: every town is marked
    // `force`, which puts the defence bonus into globWorstCase and stops
    // monolithSafeWith taking a resolved town for settled. Everything built on
    // those two follows. Parity: tests/test_counterforce.php.

    /**
     * @param array<string, array> $towns
     * @return array{produce: array<string, int>, moves: array<int, array{from: string, to: string, count: int}>, resolve: ?string, disband: array<string, int>}
     */
    public static function monoForceEmpireTurn(Scenario $scenario, array $towns): array
    {
        if ($scenario->counterforce) {
            foreach ($towns as $townId => $town) {
                $towns[$townId]['force'] = true;
            }
        }
        return self::monolithTurn($scenario, $towns, true);
    }

    /** Whether this is a board MonoForce is planning on. */
    private static function isForce(array $board): bool
    {
        return !empty($board[array_key_first($board)]['force']);
    }

    /** MonoForceEmpire._prize: expected points for winning here: the cards, and the town if it is being taken. */
    private static function monoForcePrize(Scenario $scenario, array $belief, array $board, string $townId): float
    {
        return self::estimate($belief, $board[$townId])
            + ($scenario->locationValue && $board[$townId]['winner'] !== Rules::EMPIRE
                ? (int) $scenario->towns[$townId]['value'] : 0);
    }

    /**
     * MonoForceEmpire._resolution: the richest certain win, beating off a
     * challenge included, unless it is one that could not fall next turn.
     */
    private static function monoForceResolution(Scenario $scenario, array $board): ?string
    {
        $belief = self::belief($scenario, $board);
        $reach = $scenario->handSize * $scenario->maxCardPresence();
        $best = null;
        $bestKey = null;
        foreach (Rules::legalResolutions($board, Rules::EMPIRE, true) as $townId) {
            $townId = (string) $townId;
            $town = $board[$townId];
            $strength = Rules::troopPresence((int) $town['troops'], $scenario->unitPresence());
            $worst = self::globWorstCase($scenario, $town);
            if ($strength < $worst) {
                continue;
            }
            $taking = $town['winner'] !== Rules::EMPIRE;
            if (!$taking && $strength >= $worst + $reach) {
                continue;   // still safe after another whole hand
            }
            $key = [self::monoForcePrize($scenario, $belief, $board, $townId), $taking ? 1 : 0,
                    Rules::townProduction($town), $townId];
            if ($bestKey === null || $key > $bestKey) {
                $best = $townId;
                $bestKey = $key;
            }
        }
        return $best;
    }

    /** How much shorter of supply a reinforcement may leave the networks: MonoForceEmpire.OVERSUPPLY. */
    private const MONOFORCE_OVERSUPPLY = 1;

    /**
     * MonoForceEmpire._reinforce: make certain every threatened garrison that
     * can be, cheapest first, before anything withdraws.
     */
    private static function monoForceReinforce(
        Scenario $scenario, array &$board, array &$origin, array &$held, array &$raised,
        callable $available, callable $commit,
    ): void {
        while (true) {
            $best = null;
            $bestKey = null;
            foreach ($board as $townId => $town) {
                $townId = (string) $townId;
                if ((int) $town['troops'] <= 0 || isset($held[$townId])
                    || self::monolithSafeWith($scenario, $board, $townId, (int) $town['troops'])) {
                    continue;
                }
                $plan = self::monoForceRelief($scenario, $board, $townId, $held, $raised, $available);
                if ($plan === null) {
                    continue;
                }
                $key = [array_sum(array_column($plan, 1)), -Rules::townProduction($town),
                        -self::globWorstCase($scenario, $town), $townId];
                if ($bestKey === null || $key < $bestKey) {
                    $best = [$townId, $plan];
                    $bestKey = $key;
                }
            }
            if ($best === null) {
                return;
            }
            [$target, $plan] = $best;
            foreach ($plan as [$source, $sent, $build]) {
                if ($build > 0) {
                    $raised[$source] = $build;
                    $board[$source]['troops'] += $build;
                    $origin[$source] += $build;
                }
                if ($source !== $target) {
                    $commit($source, $target, $sent);
                }
            }
            $held[$target] = true;
        }
    }

    /**
     * MonoForceEmpire._relief: standing troops first, then troops raised next
     * door, within what supply can stand.
     *
     * @return array<int, array{0: string, 1: int, 2: int}>|null source, troops sent, troops built there
     */
    private static function monoForceRelief(
        Scenario $scenario, array $board, string $townId, array $held, array $raised, callable $available,
    ): ?array {
        foreach ([false, true] as $raising) {
            $plan = self::monoForceGatherRelief($scenario, $board, $townId, $held, $raised, $available, $raising);
            if ($plan === null) {
                continue;
            }
            $after = $board;
            foreach ($plan as [$source, $sent, $build]) {
                $after[$source]['troops'] += $build - $sent;
                $after[$townId]['troops'] += $sent;
            }
            if (self::globOverage($scenario, $after)
                <= self::globOverage($scenario, $board) + self::MONOFORCE_OVERSUPPLY) {
                return $plan;
            }
        }
        return null;
    }

    /** MonoForceEmpire._gather_relief */
    private static function monoForceGatherRelief(
        Scenario $scenario, array $board, string $townId, array $held, array $raised,
        callable $available, bool $raising,
    ): ?array {
        $capacity = static fn(string $id): int => isset($raised[$id])
            ? 0 : Rules::productionCapacity($board, $id, $scenario->productionCost);
        $town = $board[$townId];
        $need = (int) ceil(self::globWorstCase($scenario, $town) / $scenario->unitPresence()) - (int) $town['troops'];
        $plan = [];
        $built = $capacity($townId);
        if ($built > 0) {
            $plan[] = [$townId, 0, $built];
            $need -= $built;
        }

        $sources = [];
        foreach ($town['neighbors'] as $sourceId) {
            if (isset($held[$sourceId])) {
                continue;
            }
            $source = $board[$sourceId];
            $keep = $source['resolved'] ? 0 : 1;
            $options = [];
            foreach (array_unique([0, $raising ? $capacity($sourceId) : 0]) as $build) {
                $spare = 0;
                while ($spare < $available($sourceId) + $build - $keep && self::monolithSafeWith(
                    $scenario, $board, $sourceId, (int) $source['troops'] + $build - $spare - 1)) {
                    $spare++;
                }
                if ($spare > 0) {
                    $options[] = [$spare, $build];
                }
            }
            if ($options) {
                $sources[] = [-max($options)[0], $sourceId, $options];
            }
        }
        sort($sources);

        foreach ($sources as [, $sourceId, $options]) {
            if ($need <= 0) {
                break;
            }
            $chosen = max($options);
            foreach ($options as $option) {
                if ($option[0] >= $need) {
                    $chosen = $option;
                    break;
                }
            }
            $sent = min($chosen[0], $need);
            $plan[] = [$sourceId, $sent, $chosen[1]];
            $need -= $sent;
        }
        return $need <= 0 ? $plan : null;
    }

    /** MonoForceEmpire._march_the_army: rebel-won ground is a target, not a refuge. */
    private static function monoForceMarchTheArmy(
        Scenario $scenario, array &$board, string $army, callable $available, callable $commit,
    ): string {
        $belief = self::belief($scenario, $board);
        $here = $board[$army];
        $cardsHere = Rules::townCardCount($here);
        $keep = $here['winner'] === Rules::EMPIRE && self::monolithSafeWith($scenario, $board, $army, 1) ? 1 : 0;
        $moving = $available($army) - $keep;
        if ($moving <= 0) {
            return $army;
        }

        $stayingSafe = self::monolithSafeWith($scenario, $board, $army, (int) $here['troops']);
        // Mid-siege: stay to collect on ground taken by this same rule.
        if ($here['winner'] !== Rules::EMPIRE && $cardsHere > 0 && $stayingSafe) {
            return $army;
        }

        $arrivingSafe = static fn(string $targetId): bool => self::monolithSafeWith(
            $scenario, $board, $targetId, (int) $board[$targetId]['troops'] + $moving,
        );

        $targets = [];
        foreach ($board as $townId => $town) {
            if ($town['winner'] !== Rules::EMPIRE && Rules::townCardCount($town) > 0) {
                $targets[(string) $townId] = self::monoForcePrize($scenario, $belief, $board, (string) $townId);
            }
        }

        $best = null;
        $bestKey = null;
        foreach ($here['neighbors'] as $townId) {
            if (($targets[$townId] ?? 0) <= 0 || !$arrivingSafe($townId)) {
                continue;
            }
            $key = [$targets[$townId], (int) $board[$townId]['production'], (int) $board[$townId]['supply'], $townId];
            if ($bestKey === null || $key > $bestKey) {
                $best = $townId;
                $bestKey = $key;
            }
        }

        if ($best === null) {
            unset($targets[$army]);
            $best = self::monolithStepToward($board, $army, array_map('strval', array_keys($targets)), true);
            if ($best === null || !$arrivingSafe($best)) {
                $open = [];
                foreach ($board as $townId => $town) {
                    if (!$town['resolved'] && (int) $town['troops'] === 0 && $townId !== $army) {
                        $open[] = (string) $townId;
                    }
                }
                $best = self::monolithStepToward($board, $army, $open, true);
            }
            if ($best === null || !$arrivingSafe($best)) {
                $best = null;
                if (!$stayingSafe) {
                    $best = self::monolithRetreatTo($scenario, $board, $army);
                    $moving = $available($army);
                }
            }
        }
        if ($best !== null && $commit($army, $best, $moving)) {
            return $best;
        }
        return $army;
    }

    /** _army_town: the largest garrison, ties by town id. */
    private static function monolithArmyTown(array $board): ?string
    {
        $best = null;
        foreach ($board as $townId => $town) {
            $troops = (int) $town['troops'];
            if ($troops <= 0) {
                continue;
            }
            $bestTroops = $best === null ? 0 : (int) $board[$best]['troops'];
            if ($best === null
                || $troops > $bestTroops
                || ($troops === $bestTroops && strcmp((string) $townId, $best) < 0)) {
                $best = (string) $townId;
            }
        }
        return $best;
    }

    /** _safe_with: whether this many troops standing here could not lose it. */
    private static function monolithSafeWith(Scenario $scenario, array $board, string $townId, int $troops): bool
    {
        $town = $board[$townId];
        if ($town['resolved'] && empty($town['force'])) {
            return true;
        }
        return Rules::troopPresence($troops, $scenario->unitPresence())
            >= self::globWorstCase($scenario, $town) - self::MONOLITH_RETREAT_MARGIN;
    }

    /** _passable: anything the rebels have not taken — or, for MonoLoc, anywhere. */
    private static function monolithPassable(array $board, string $townId, bool $claims): bool
    {
        if ($claims) {
            return true;
        }
        $town = $board[$townId];
        return !($town['resolved'] && $town['winner'] === Rules::INSURGENCY);
    }

    /**
     * _step_toward: the first road on a shortest walk to any of `$goals`.
     *
     * @param string[] $goals
     */
    private static function monolithStepToward(array $board, string $start, array $goals, bool $claims): ?string
    {
        if (!$goals || in_array($start, $goals, true)) {
            return null;
        }
        $first = [];
        $frontier = [$start];
        $seen = [$start => true];
        while ($frontier) {
            $current = array_shift($frontier);
            $neighbors = $board[$current]['neighbors'];
            sort($neighbors);
            foreach ($neighbors as $neighbor) {
                if (isset($seen[$neighbor]) || !self::monolithPassable($board, $neighbor, $claims)) {
                    continue;
                }
                $seen[$neighbor] = true;
                $first[$neighbor] = $first[$current] ?? $neighbor;
                if (in_array($neighbor, $goals, true)) {
                    return $first[$neighbor];
                }
                $frontier[] = $neighbor;
            }
        }
        return null;
    }

    /** _retreat_to: GlobEmpire's retreat, with rebel-won ground as a last resort. */
    private static function monolithRetreatTo(Scenario $scenario, array $board, string $townId): ?string
    {
        $retreat = self::globRetreatTo($scenario, $board, $townId);
        if ($retreat !== null) {
            return $retreat;
        }
        $refuges = [];
        foreach ($board[$townId]['neighbors'] as $neighbor) {
            if ($board[$neighbor]['resolved'] && $board[$neighbor]['winner'] === Rules::INSURGENCY) {
                $refuges[] = $neighbor;
            }
        }
        sort($refuges);
        return $refuges[0] ?? null;
    }

    /** _production: GlobEmpire's build, never onto a pile the new troops could lose to. */
    private static function monolithProduction(Scenario $scenario, array $standing, array $board): array
    {
        $produce = self::globProduction($scenario, $standing, $board);
        foreach ($produce as $site => $count) {
            if (!self::monolithSafeWith($scenario, $board, $site, (int) $board[$site]['troops'] + $count)) {
                unset($produce[$site]);
            }
        }
        return $produce;
    }

    /**
     * _moves: withdraw the exposed, march the army, gather, picket.
     *
     * @param array<string, array> $board mutated as moves are committed
     * @return array<int, array{from: string, to: string, count: int}>
     */
    private static function monolithMoves(
        Scenario $scenario, array &$board, bool $claims,
        ?GptChooser $chooser = null, ?string $gamble = null, array &$raised = [],
    ): array {
        $origin = [];
        foreach ($board as $townId => $town) {
            $origin[$townId] = (int) $town['troops'];
        }
        $departed = [];
        $moves = [];
        $held = [];     // MonoForce: reinforced, so nobody leaves it this turn

        $available = static function (string $townId) use (&$origin, &$departed, &$held): int {
            if (isset($held[$townId])) {
                return 0;
            }
            return $origin[$townId] - ($departed[$townId] ?? 0);
        };
        $commit = static function (string $src, string $dst, int $quantity)
            use (&$board, &$departed, &$moves, $available): bool {
            if ($quantity <= 0 || $quantity > $available($src)) {
                return false;
            }
            $board[$src]['troops'] -= $quantity;
            $board[$dst]['troops'] += $quantity;
            $departed[$src] = ($departed[$src] ?? 0) + $quantity;
            $moves[] = ['from' => $src, 'to' => $dst, 'count' => $quantity];
            return true;
        };

        $army = self::monolithArmyTown($board);
        if ($army === null) {
            return $moves;
        }

        if (self::isForce($board)) {
            self::monoForceReinforce($scenario, $board, $origin, $held, $raised, $available, $commit);
            $army = self::monolithArmyTown($board) ?? $army;
        }
        self::monolithWithdrawTheExposed($scenario, $board, $army, $available, $commit);
        if ($claims) {
            if ($chooser !== null) {
                self::gptClaims($scenario, $board, $available, $commit, $chooser, $gamble);
            } else {
                self::monolocClaim($scenario, $board, $available, $commit);
            }
            $army = self::monolithArmyTown($board) ?? $army;
        }
        $army = $chooser !== null
            ? self::gptMarchTheArmy($scenario, $board, $army, $available, $commit, $chooser)
            : self::monolithMarchTheArmy($scenario, $board, $army, $available, $commit, $claims);
        self::monolithGather($scenario, $board, $army, $available, $commit, $claims);
        self::monolithPicket($scenario, $board, $army, $available, $commit, $claims);
        return $moves;
    }

    /** _withdraw_the_exposed */
    private static function monolithWithdrawTheExposed(
        Scenario $scenario, array &$board, string $army, callable $available, callable $commit,
    ): void {
        $ids = array_keys($board);
        sort($ids);
        foreach ($ids as $townId) {
            $town = $board[$townId];
            if ($town['resolved'] || $townId === $army || $town['troops'] <= 0) {
                continue;
            }
            if (self::monolithSafeWith($scenario, $board, $townId, (int) $town['troops'])) {
                continue;
            }
            $retreat = self::monolithRetreatTo($scenario, $board, $townId);
            if ($retreat !== null) {
                $commit($townId, $retreat, $available($townId));
            }
        }

        // MonoForce: a garrison in a won town can be beaten too.
        if (!self::isForce($board)) {
            return;
        }
        foreach ($ids as $townId) {
            if (!$board[$townId]['resolved'] || $townId === $army || $available($townId) <= 0
                || self::monolithSafeWith($scenario, $board, $townId, (int) $board[$townId]['troops'])) {
                continue;
            }
            $retreat = self::monolithRetreatTo($scenario, $board, $townId);
            if ($retreat !== null) {
                $commit($townId, $retreat, $available($townId));
            }
        }
    }

    /** _march_the_army: returns where the army ends the turn. */
    private static function monolithMarchTheArmy(
        Scenario $scenario, array &$board, string $army, callable $available, callable $commit, bool $claims,
    ): string {
        if (self::isForce($board)) {
            return self::monoForceMarchTheArmy($scenario, $board, $army, $available, $commit);
        }
        $belief = self::belief($scenario, $board);
        $here = $board[$army];

        $keep = ($here['resolved'] && $here['winner'] === Rules::EMPIRE) ? 1 : 0;
        $moving = $available($army) - $keep;

        $arrivingSafe = static fn(string $targetId): bool => self::monolithSafeWith(
            $scenario, $board, $targetId, (int) $board[$targetId]['troops'] + $moving,
        );

        $best = null;
        $bestKey = null;
        foreach ($here['neighbors'] as $targetId) {
            $target = $board[$targetId];
            if ($target['resolved'] || !$arrivingSafe($targetId)) {
                continue;
            }
            $value = self::estimate($belief, $target);
            if ($value <= 0) {
                continue;
            }
            $key = [$value, Rules::townProduction($target), Rules::townSupply($target), $targetId];
            if ($bestKey === null || $key > $bestKey) {
                $best = $targetId;
                $bestKey = $key;
            }
        }

        $stayingSafe = self::monolithSafeWith($scenario, $board, $army, (int) $here['troops']);
        if ($best === null) {
            $seeded = [];
            foreach ($board as $townId => $town) {
                if (!$town['resolved'] && (count($town['pile']) + count($town['revealed'])) > 0
                    && $townId !== $army) {
                    $seeded[] = (string) $townId;
                }
            }
            if (!$seeded && $claims) {
                // MonoLoc's: empty open ground out of a claim's reach still has
                // to be walked to, or the last open town is never closed. The
                // Monolith has no use for it.
                foreach ($board as $townId => $town) {
                    if (!$town['resolved'] && (int) $town['troops'] === 0 && $townId !== $army) {
                        $seeded[] = (string) $townId;
                    }
                }
            }
            $step = self::monolithStepToward($board, $army, $seeded, $claims);
            if ($step !== null && $arrivingSafe($step) && $moving > 0) {
                $best = $step;
            } elseif (!$stayingSafe) {
                $retreat = self::monolithRetreatTo($scenario, $board, $army);
                if ($retreat !== null && $commit($army, $retreat, $available($army))) {
                    return $retreat;
                }
                return $army;
            } else {
                return $army;
            }
        }

        if ($moving > 0 && $commit($army, $best, $moving)) {
            return $best;
        }
        return $army;
    }

    /** _gather: everything that is not a picket walks toward the army. */
    private static function monolithGather(
        Scenario $scenario, array &$board, string $army, callable $available, callable $commit, bool $claims,
    ): void {
        $ids = array_keys($board);
        sort($ids);
        foreach ($ids as $townId) {
            if ($townId === $army || $available($townId) <= 0) {
                continue;
            }
            $keep = self::monolithSafeWith($scenario, $board, $townId, 1) ? 1 : 0;
            $surplus = $available($townId) - $keep;
            if ($surplus <= 0) {
                continue;
            }
            $step = self::monolithStepToward($board, $townId, [$army], $claims);
            if ($step === null) {
                continue;
            }
            if (self::monolithSafeWith($scenario, $board, $step, (int) $board[$step]['troops'] + $surplus)) {
                $commit($townId, $step, $surplus);
            }
        }
    }

    /** _picket: single troops onto quiet ground while the army's network is short. */
    private static function monolithPicket(
        Scenario $scenario, array &$board, string $army, callable $available, callable $commit, bool $claims,
    ): void {
        $capacity = 0;
        foreach (Rules::productionSites($board, $scenario->productionCost) as $site) {
            $capacity += Rules::productionCapacity($board, $site, $scenario->productionCost);
        }

        while (true) {
            $component = Rules::componentOf($board, $army);
            if (!$component) {
                return;
            }
            $room = Rules::ceiling($board, $component, $scenario->supplyPerTroop)
                - Rules::troopsIn($board, $component);
            if ($room >= $capacity) {
                return;
            }

            $quiet = [];
            foreach ($component as $townId) {
                foreach ($board[$townId]['neighbors'] as $neighbor) {
                    $town = $board[$neighbor];
                    if (!in_array($neighbor, $component, true) && (int) $town['troops'] === 0
                        && count($town['pile']) + count($town['revealed']) === 0
                        && self::monolithPassable($board, $neighbor, $claims)) {
                        $quiet[$neighbor] = true;
                    }
                }
            }
            $quiet = array_keys($quiet);
            usort($quiet, static fn(string $a, string $b) =>
                [-Rules::townSupply($board[$a]), $a] <=> [-Rules::townSupply($board[$b]), $b]);

            $placed = false;
            foreach ($quiet as $target) {
                $sources = [];
                foreach ($component as $townId) {
                    if (in_array($target, $board[$townId]['neighbors'], true) && $available($townId) > 1) {
                        $sources[] = $townId;
                    }
                }
                usort($sources, static fn(string $a, string $b) =>
                    [-$available($a), $a] <=> [-$available($b), $b]);
                foreach ($sources as $source) {
                    if (!self::monolithSafeWith($scenario, $board, $source, (int) $board[$source]['troops'] - 1)) {
                        continue;
                    }
                    if ($commit($source, $target, 1)) {
                        $placed = true;
                        break;
                    }
                }
                if ($placed) {
                    break;
                }
            }
            if (!$placed) {
                return;
            }
        }
    }

    /**
     * MonoLocEmpire._claim: one troop onto every open location it can
     * certainly hold, richest first. A source keeps one troop if it is itself
     * an open location, and gives up its last otherwise.
     */
    private static function monolocClaim(
        Scenario $scenario, array &$board, callable $available, callable $commit,
    ): void {
        while (true) {
            $best = null;
            $bestKey = null;
            foreach ($board as $targetId => $target) {
                $targetId = (string) $targetId;
                if ($target['resolved'] || (int) $target['troops'] > 0
                    || !self::monolithSafeWith($scenario, $board, $targetId, 1)) {
                    continue;
                }
                foreach ($target['neighbors'] as $src) {
                    $source = $board[$src];
                    $keep = $source['resolved'] ? 0 : 1;
                    if ($available($src) - $keep < 1) {
                        continue;
                    }
                    if (!self::monolithSafeWith($scenario, $board, $src, (int) $source['troops'] - 1)) {
                        continue;
                    }
                    if (self::monolocStarves($scenario, $board, $src, $targetId)) {
                        continue;
                    }
                    $key = [
                        self::globWorstCase($scenario, $target),
                        Rules::townSupply($target),
                        Rules::townProduction($target),
                        $available($src),
                        $targetId,
                        (string) $src,
                    ];
                    if ($bestKey === null || $key > $bestKey) {
                        $best = [(string) $src, $targetId];
                        $bestKey = $key;
                    }
                }
            }
            if ($best === null || !$commit($best[0], $best[1], 1)) {
                return;
            }
        }
    }

    /** MonoLocEmpire._starves: whether moving one troop leaves the networks shorter than they are. */
    private static function monolocStarves(Scenario $scenario, array $board, string $src, string $dst): bool
    {
        $after = $board;
        $after[$src]['troops'] -= 1;
        $after[$dst]['troops'] += 1;
        return self::globOverage($scenario, $after) > self::globOverage($scenario, $board);
    }
}
