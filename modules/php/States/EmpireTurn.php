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
 * The Empire's turn: raise a troop, move, look.
 *
 * Any resolution has already happened, in the Resolve state before this one, so
 * the board here is final. That is what lets a garrison that just *won* its
 * town march straight back out of it: while the resolution was staged with the
 * rest of the turn, the client could not know whether those troops would still
 * exist, and had to forbid the march.
 *
 * Ported from apply_empire_turn() in sim/engine.py.
 */
declare(strict_types=1);

namespace Bga\Games\IronAndWhispers\States;

use Bga\GameFramework\Actions\Types\JsonParam;
use Bga\GameFramework\StateType;
use Bga\GameFramework\States\GameState;
use Bga\GameFramework\States\PossibleAction;
use Bga\Games\IronAndWhispers\Game;
use Bga\Games\IronAndWhispers\Rules;

class EmpireTurn extends GameState
{
    public function __construct(
        protected Game $game,
    ) {
        parent::__construct(
            $game,
            id: 11,
            type: StateType::ACTIVE_PLAYER,
            description: clienttranslate('${actplayer} must move'),
            descriptionMyTurn: clienttranslate('${you} may raise a troop and move'),
        );
    }

    public function getArgs(): array
    {
        $towns = $this->game->board->towns();

        return [
            'production' => self::productionOffer($towns, $this->game->scenario()),
            'networks' => self::networkView($towns, $this->game->scenario()),
            'offeredEnd' => $this->game->hasOfferedEnd(Rules::EMPIRE),
            'opponentOfferedEnd' => $this->game->hasOfferedEnd(Rules::INSURGENCY),
        ];
    }

    /**
     * Commit the whole turn at once.
     *
     * The work is in Game::applyEmpireTurn, so that a bot takes its turn
     * through the same code and the same validation as a person.
     *
     * @param array<int, array{from: string, to: string, count: int}> $moves
     */
    #[PossibleAction]
    public function actCommitTurn(
        #[JsonParam] array $produce,
        #[JsonParam] array $moves,
        #[JsonParam] array $disband,
        string $offerEnd,
        int $activePlayerId,
    ) {
        // Carried with the turn rather than sent as an action of its own, so
        // the offer cannot be made or withdrawn out of turn. BGA action
        // parameters travel as strings, hence the comparison rather than a bool.
        $this->game->setOfferEnd(Rules::EMPIRE, $offerEnd === '1', $activePlayerId);
        $this->game->applyEmpireTurn($produce, $moves, null, $disband, $activePlayerId, chooseLosses: true);

        return NextTurn::class;
    }

    /**
     * How many troops each town could build this turn.
     *
     * Its own production rate, and nothing about supply: a network's ceiling
     * caps what it can keep, not what it can raise. Building past it is legal
     * and the client warns about it instead of forbidding it.
     *
     * @param array<string, array> $towns
     * @return array<string, int>
     */
    private static function productionOffer(array $towns, \Bga\Games\IronAndWhispers\Scenario $scenario): array
    {
        $offer = [];

        foreach (Rules::productionSites($towns, $scenario->productionCost) as $site) {
            $offer[$site] = Rules::productionCapacity($towns, $site, $scenario->productionCost);
        }

        return $offer;
    }

    /**
     * The Empire's networks, with the ceiling and load of each, so the client
     * can tint the network and show a town's supply against its network total.
     *
     * @param array<string, array> $towns
     * @return array<int, array{towns: string[], ceiling: int, troops: int}>
     */
    private static function networkView(array $towns, \Bga\Games\IronAndWhispers\Scenario $scenario): array
    {
        return array_map(
            fn(array $component) => [
                'towns' => $component,
                'ceiling' => Rules::ceiling($towns, $component, $scenario->supplyPerTroop),
                'troops' => Rules::troopsIn($towns, $component),
            ],
            Rules::components($towns),
        );
    }

    /**
     * A zombie Empire plays MonoLoc's turn (Game::playZombieTurn): build,
     * march, claim, and name where starvation falls. It used to stand still,
     * which left the other player nothing to play against. The Resolve phase
     * is already over, so the bot's own resolution is dropped.
     */
    public function zombie(int $playerId)
    {
        // A zombie never asks to end the game; BGA's guidance is to keep it going.
        $this->game->setOfferEnd(Rules::EMPIRE, false, $playerId);
        $this->game->playZombieTurn(Rules::EMPIRE, $playerId, false);

        return NextTurn::class;
    }
}
