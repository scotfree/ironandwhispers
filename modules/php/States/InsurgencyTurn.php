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
 * The Insurgency's turn: seed the whole hand.
 *
 * Any resolution has already happened, in the Resolve state before this one, so
 * the board here is final — a town resolved this turn is simply closed, and
 * falls out of `openTowns` like any other.
 *
 * Ported from apply_insurgency_turn() in sim/engine.py.
 */
declare(strict_types=1);

namespace Bga\Games\IronAndWhispers\States;

use Bga\GameFramework\Actions\Types\JsonParam;
use Bga\GameFramework\StateType;
use Bga\GameFramework\States\GameState;
use Bga\GameFramework\States\PossibleAction;
use Bga\Games\IronAndWhispers\Game;
use Bga\Games\IronAndWhispers\Rules;

class InsurgencyTurn extends GameState
{
    public function __construct(
        protected Game $game,
    ) {
        parent::__construct(
            $game,
            id: 10,
            type: StateType::ACTIVE_PLAYER,
            description: clienttranslate('${actplayer} must place the whole hand'),
            descriptionMyTurn: clienttranslate('${you} must place your entire hand'),
        );
    }

    public function getArgs(): array
    {
        $towns = $this->game->board->towns();

        return [
            // Every card must be placed (Decision 6), so the only real choice
            // is how to split them across the towns that will take them: the
            // open ones, or any at all under Counterforce.
            'openTowns' => Rules::placeableTownIds($towns, $this->game->scenario()->counterforce),
            'offeredEnd' => $this->game->hasOfferedEnd(Rules::INSURGENCY),
            'opponentOfferedEnd' => $this->game->hasOfferedEnd(Rules::EMPIRE),
        ];
    }

    /**
     * Commit the placement in one action: every card goes out every turn
     * (Decision 6), so splitting the hand across the open towns is one
     * simultaneous decision.
     *
     * The work is in Game::applyInsurgencyTurn, so that a bot takes its turn
     * through the same code and the same validation as a person.
     *
     * @param array<string, int[]> $placements town id => card ids, in the order
     *                                         they go onto the pile (last on top)
     */
    #[PossibleAction]
    public function actCommitTurn(
        #[JsonParam] array $placements,
        string $offerEnd,
        int $activePlayerId,
    ) {
        // Carried with the turn rather than sent as an action of its own, so
        // the offer cannot be made or withdrawn out of turn. BGA action
        // parameters travel as strings, hence the comparison rather than a bool.
        $this->game->setOfferEnd(Rules::INSURGENCY, $offerEnd === '1', $activePlayerId);
        $this->game->applyInsurgencyTurn($placements, null, $activePlayerId);

        return NextTurn::class;
    }

    /**
     * A zombie Rebel plays Mist2's turn (Game::playZombieTurn), which places
     * the whole hand — the deck is the clock, and skipping would stop it. The
     * Resolve phase is already over, so the bot's own resolution is dropped.
     */
    public function zombie(int $playerId)
    {
        $towns = $this->game->board->towns();
        if (!Rules::unresolvedTownIds($towns) || !$this->game->board->handCardIds()) {
            $this->game->setToMove(Rules::EMPIRE);
            return NextTurn::class;
        }

        // A zombie never asks to end the game; BGA's guidance is to keep it going.
        $this->game->setOfferEnd(Rules::INSURGENCY, false, $playerId);
        $this->game->playZombieTurn(Rules::INSURGENCY, $playerId, false);

        return NextTurn::class;
    }
}
