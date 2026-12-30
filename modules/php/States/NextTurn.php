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
 * Between turns: upkeep, end-of-game detection, and handing the board to the
 * other side.
 *
 * Ported from prepare_turn() in sim/engine.py. Everything here happens before a
 * player is asked for anything, which is why the hand refill and the end of the
 * game both live in this state rather than at the end of a turn.
 */
declare(strict_types=1);

namespace Bga\Games\IronAndWhispers\States;

use Bga\GameFramework\StateType;
use Bga\GameFramework\States\GameState;
use Bga\Games\IronAndWhispers\Game;
use Bga\Games\IronAndWhispers\Rules;
use Bga\Games\IronAndWhispers\Stats;

class NextTurn extends GameState
{
    public function __construct(
        protected Game $game,
    ) {
        parent::__construct(
            $game,
            id: 90,
            type: StateType::GAME,
            updateGameProgression: true,
        );
    }

    public function onEnteringState()
    {
        $board = $this->game->board;

        // A bot's turn happens here, inside the between-turns state, and then
        // the loop runs upkeep again for whoever is next. Only a human's turn
        // needs a state of its own, because only a human has to be asked.
        for ($guard = 0; $guard < 100; $guard++) {
            // Both sides have offered to stop. Ending is not free — mass
            // resolution settles every outstanding fight at today's presence —
            // so an agreement to end is a real decision, not just a shortcut.
            if ($this->game->endAgreed()) {
                return $this->endGame(clienttranslate('both sides agreed to end'), Stats::END_AGREEMENT);
            }

            // The board can run out before the deck does.
            if (!Rules::unresolvedTownIds($board->towns())) {
                return $this->endGame(clienttranslate('every town has been resolved'), Stats::END_BOARD);
            }

            // So can the Empire. Once it has no troops and no town that will
            // build any, the rest of the game is the Insurgency placing cards
            // nobody will contest.
            if (Rules::empireIsEliminated($board->towns(), $this->game->scenario()->productionCost)) {
                return $this->endGame(clienttranslate('the Empire is eliminated'), Stats::END_ELIMINATION);
            }

            $side = $this->game->toMove();
            $playerId = $this->game->playerIdForSide($side);

            if ($side === Rules::INSURGENCY && !$this->refillHand($playerId)) {
                return $this->endGame(clienttranslate('the deck is exhausted'), Stats::END_DECK);
            }

            if (!$this->game->isBot($playerId)) {
                $this->game->giveExtraTime($playerId);
                $this->gamestate->changeActivePlayer($playerId);

                // The resolution phase comes first when there is anything to
                // resolve, and is skipped entirely when there is not — a state
                // whose only legal answer is "no" is a click for nothing. For
                // the rebels "anything" means any seeded town, decoys included:
                // skipping on presence would tell the Empire every pile is a
                // bluff. See Rules::offeredResolutions.
                if (Rules::offeredResolutions($board->towns(), $side, $this->game->scenario()->counterforce)) {
                    return Resolve::class;
                }

                return $side === Rules::INSURGENCY ? InsurgencyTurn::class : EmpireTurn::class;
            }

            $this->game->playBotTurn($side);
        }

        throw new \RuntimeException('bot turns never handed back to a player');
    }

    /**
     * Draw the Insurgency back up to a full hand.
     *
     * Returns false when there is nothing left to draw and nothing in hand:
     * deck exhaustion ends the game and resolves every remaining town at once
     * (Decision 1). Unresolved towns are deferred, never safe.
     */
    private function refillHand(int $insurgencyId): bool
    {
        $board = $this->game->board;

        if ($this->game->rebelsHoldCards()) {
            // A constant draw, whatever was held, so the deck stays an exact
            // clock. Nothing left to draw ends the game; whatever is still in
            // hand then is never played.
            if ($board->deckCount() === 0) {
                return false;
            }
            $board->drawToHand($this->game->scenario()->handSize);
            $hand = $board->hand();
        } else {
            $hand = $board->hand();
            $missing = $this->game->scenario()->handSize - count($hand);
            if ($missing > 0) {
                $hand = $board->drawToHand($missing);
            }
            if (!$hand) {
                return false;
            }
        }

        // The round goes with the counts. It advances at the end of the
        // Empire's turn and nothing used to say so, which left the turn counter
        // frozen at whatever it read when the page was loaded.
        $this->notify->all('deckCount', '', [
            'deckCount' => $board->deckCount(),
            'handCount' => count($hand),
            'round' => $this->game->round(),
        ]);

        // Nobody to tell if the Insurgency is the bot, and nowhere to send it.
        if (!$this->game->isBot($insurgencyId)) {
            $this->notify->player($insurgencyId, 'handDrawn', '', ['hand' => $hand]);
        }

        return true;
    }

    /**
     * Resolve everything still standing, all at once, and stop.
     */
    private function endGame(string $reason, string $code)
    {
        $this->notify->all('gameEnding', clienttranslate('T${turn}: The game ends: ${reason}'), [
            'turn' => $this->game->round(),
            'reason' => $reason,
            // Not shown: which rules the table played, for replaying its log.
            'counterforce' => $this->game->scenario()->counterforce,
            'deck' => $this->game->scenario()->deck,
            // Beating off an attack scores (2026-12-30); absent in older logs.
            'defenceScores' => true,
            'i18n' => ['reason'],
        ]);

        // Everything anybody committed to resolves at once. A town neither side
        // ever set foot in is left open: presence is required to resolve
        // (Decision 5), and that holds for the sweep as much as for a declared
        // resolution.
        //
        // Under Counterforce as the table option plays it, none of that
        // happens: what nobody resolved during play pays nobody, and the piles
        // are only turned over. The rest is the simulator's `final_settling`,
        // where a challenge still standing is settled too.
        if (!$this->game->scenario()->finalSettling) {
            $this->game->revealWhatIsLeft();
            $this->game->recordGameEnd($code);

            return EndScore::class;
        }

        $towns = $this->game->board->towns();
        $challenged = $this->game->scenario()->counterforce
            ? array_keys(array_filter($towns, Rules::townIsChallenged(...)))
            : [];
        foreach (Rules::unresolvedTownIds($towns) as $townId) {
            if (Rules::townIsUncontested($towns[$townId])) {
                continue;
            }
            $this->game->resolveTown($townId, null);
        }
        foreach ($challenged as $townId) {
            $this->game->resolveTown((string) $townId, null);
        }

        $this->game->recordGameEnd($code);

        return EndScore::class;
    }
}
