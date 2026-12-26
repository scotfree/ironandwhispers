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
 * The resolution phase: the first thing either side does on its turn.
 *
 * Resolution is judged on the board as your opponent left it (Decision 4), so
 * it has to happen before anything else moves. Giving it a state of its own
 * means it happens *immediately* rather than being staged alongside the rest of
 * the turn: the cards turn over, the score moves, and the board the player then
 * plans against is the real one. Staged, the client had to guess — it could not
 * know whether a garrison would survive its own resolution, so it forbade
 * marching out of the town and placing into it, and both restrictions read as
 * arbitrary.
 *
 * Once per turn is structural here: there is one action, and it leaves.
 */
declare(strict_types=1);

namespace Bga\Games\IronAndWhispers\States;

use Bga\GameFramework\StateType;
use Bga\GameFramework\States\GameState;
use Bga\GameFramework\States\PossibleAction;
use Bga\Games\IronAndWhispers\Game;
use Bga\Games\IronAndWhispers\Rules;

class Resolve extends GameState
{
    public function __construct(
        protected Game $game,
    ) {
        parent::__construct(
            $game,
            id: 12,
            type: StateType::ACTIVE_PLAYER,
            description: clienttranslate('${actplayer} may resolve a town'),
            descriptionMyTurn: clienttranslate('${you} may resolve one town, before anything else happens'),
        );
    }

    public function getArgs(): array
    {
        return [
            // The client draws the same phase for both sides but says different
            // things about it, so it is told which side is standing here.
            'side' => $this->game->toMove(),
            // Public, so for the rebels a superset: see offeredResolutions.
            'resolvable' => Rules::offeredResolutions(
                $this->game->board->towns(),
                $this->game->toMove(),
                $this->game->scenario()->counterforce,
            ),
        ];
    }

    #[PossibleAction]
    public function actResolve(string $town)
    {
        $this->game->declareResolution($town, $this->game->toMove());

        return $this->rest();
    }

    #[PossibleAction]
    public function actSkipResolve()
    {
        return $this->rest();
    }

    /**
     * The rest of the mover's turn, even when that resolution closed the last
     * open town: the final turn plays out (2026-10-06). For the Empire that
     * means building, marching and attrition — troops already under notice
     * still starve, and the rebels score them. It used to hand straight to
     * NextTurn, which ended the game and let two games in a row (tables 974986
     * and 976296) skip a starvation the simulator applies. The simulator
     * always played the turn out, since it applies a turn in one call.
     *
     * The rebels have nothing left to place once no town is open, so their
     * turn is over and NextTurn ends the game — as in the simulator.
     */
    private function rest(): string
    {
        $noneOpen = !Rules::unresolvedTownIds($this->game->board->towns());
        if ($noneOpen && $this->game->toMove() === Rules::INSURGENCY) {
            $this->game->setToMove(Rules::EMPIRE);
            return NextTurn::class;
        }

        // The same player stays active for the turn proper, which is the case
        // BGA's docs single out for extra time: an action that does not end
        // the turn. NextTurn tops the clock up as the turn starts; this tops it
        // up again for the second decision. Real-time tables only.
        $this->game->giveExtraTime($this->game->playerIdForSide($this->game->toMove()));

        return $this->game->toMove() === Rules::INSURGENCY
            ? InsurgencyTurn::class
            : EmpireTurn::class;
    }

    /**
     * A zombie plays the bot's whole turn from here, resolution included —
     * the turn has not started, so the bot's choice of resolution stands
     * (Game::playZombieTurn). It used to decline and leave the rest to the
     * turn state's handler.
     */
    public function zombie(int $playerId)
    {
        $side = $this->game->toMove();
        $this->game->setOfferEnd($side, false, $playerId);
        $this->game->playZombieTurn($side, $playerId, true);

        return NextTurn::class;
    }
}
