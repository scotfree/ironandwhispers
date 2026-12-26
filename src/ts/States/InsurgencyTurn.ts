/**
 *------
 * BGA framework: Gregory Isabelli & Emmanuel Colin & BoardGameArena
 * IronAndWhispers implementation : © Scot Free Kennedy
 *
 * This code has been produced on the BGA studio platform for use on http://boardgamearena.com.
 * See http://en.boardgamearena.com/#!doc/Studio for more information.
 * -----
 */
import { Game } from "../Game";
import { presenceHtml } from "../presence";
import { endOfferHtml, endOfferLabel } from "../EndOffer";

/**
 * The Insurgency stages its whole hand, then commits.
 *
 * Placing is one simultaneous decision — every card goes out every turn — so
 * the client stages the assignment locally and sends it in a single action,
 * which is also what makes the PHP a direct port of the simulator's
 * InsurgencyTurn.
 *
 * Any resolution happened in the Resolve state before this one, so `openTowns`
 * is already final: a town resolved this turn is simply not in it.
 */
export class InsurgencyTurn {
    /** card id => town it is staged for. */
    private assigned: Record<number, string> = {};
    private order: number[] = [];
    private selectedCard: number | null = null;
    /** Standing offer to end the game, sent with the turn. */
    private offerEnd = false;
    private args: InsurgencyTurnArgs;

    constructor(
        private game: Game,
        private bga: Bga<IronAndWhispersPlayer, IronAndWhispersGamedatas>,
    ) {
    }

    onEnteringState(args: InsurgencyTurnArgs, isCurrentPlayerActive: boolean) {
        this.args = {
            openTowns: args?.openTowns ?? [],
            offeredEnd: args?.offeredEnd ?? false,
            opponentOfferedEnd: args?.opponentOfferedEnd ?? false,
        };
        this.reset();

        this.bga.statusBar.setTitle(this.holds()
            ? (isCurrentPlayerActive
                ? _('${you} may place any of your hand')
                : _('${actplayer} is placing cards'))
            : (isCurrentPlayerActive
                ? _('${you} must place the entire hand')
                : _('${actplayer} must place the whole hand')));

        // Step 1 of the round, whoever is watching.
        this.game.setPhase(1);
        if (!isCurrentPlayerActive) {
            this.game.setStagingText(
                `<div class="iaw-hint">${_('The Rebels are placing cards. You are the Empire, so there is nothing to do until it is your turn.')}</div>`
            );
            return;
        }

        this.game.onHandClick(cardId => this.onCardClick(cardId));
        this.game.board.onTownClick(townId => this.onTownClick(townId));
        this.game.board.onTownDrop((townId, cardId) => this.onCardDropped(townId, cardId));
        this.refresh();
    }

    onLeavingState() {
        this.reset();
        this.game.board.clearInteraction();
        this.game.setStagingText('');
        this.game.clearZoom();
        this.game.setPhase(-1);
        this.game.renderHand();
        this.game.renderLastTurn();
    }

    private reset(): void {
        this.assigned = {};
        this.order = [];
        this.selectedCard = null;
        // An offer stands until it is withdrawn, so it starts where it was left.
        this.offerEnd = this.args.offeredEnd;
    }

    // -- staging ------------------------------------------------------------

    private onCardClick(cardId: number): void {
        this.selectedCard = this.selectedCard === cardId ? null : cardId;
        this.refresh();
    }

    /**
     * The zoom panel, which is also the only feedback that a card is selected.
     *
     * Selecting used to change nothing on screen — `selectedCard` was never
     * passed to the renderer — so players reported that click-then-click did
     * not work. It always did; it just said nothing.
     */
    private refreshZoom(): void {
        if (this.selectedCard === null) {
            this.game.clearZoom();
            return;
        }
        const card = this.game.cardById(this.selectedCard);
        if (card) {
            this.game.zoomCard(card, _('Click a town to place it.'), () => {
                this.selectedCard = null;
                this.refresh();
            });
        }
    }

    private onTownClick(townId: string): void {
        if (!this.args.openTowns.includes(townId)) {
            return;
        }

        // Clicking a town with no card picked places the next one waiting, which
        // makes dealing a hand out quickly a matter of clicking towns.
        const cardId = this.selectedCard ?? this.unassigned()[0]?.id;
        if (cardId === undefined) {
            return;
        }

        this.assign(cardId, townId);
    }

    private onCardDropped(townId: string, cardId: number): void {
        if (!this.args.openTowns.includes(townId)) {
            return;
        }
        this.assign(cardId, townId);
    }

    private assign(cardId: number, townId: string): void {
        this.assigned[cardId] = townId;
        this.order = this.order.filter(id => id !== cardId).concat(cardId);
        this.selectedCard = null;
        this.refresh();
    }

    /** Game option 104: the rebels may keep cards rather than place them all. */
    private holds(): boolean {
        return this.bga.gameui.gamedatas.rebelsHold ?? false;
    }

    private unassigned(): CardView[] {
        return this.game.hand.filter(card => this.assigned[card.id] === undefined);
    }

    // -- display ------------------------------------------------------------

    private refresh(): void {
        const delta: Record<string, number> = {};
        Object.values(this.assigned).forEach(townId => {
            delta[townId] = (delta[townId] ?? 0) + 1;
        });

        // Your own staged cards, face up over the town they are going to. Safe
        // pre-commit — they are yours — and cleared on leaving, or they would
        // still be on screen once they are face down.
        const overlay: Record<string, OverlayCard[]> = {};
        this.order.forEach(cardId => {
            const townId = this.assigned[cardId];
            (overlay[townId] ??= []).push({
                presence: this.game.cardById(cardId)?.presence ?? null,
            });
        });
        this.game.board.setOverlay(overlay);
        this.game.board.setCardDelta(delta);
        this.game.renderHand(this.assigned, this.selectedCard);
        this.refreshZoom();
        this.game.board.setSelectable(this.args.openTowns);
        this.game.board.setSelected([]);

        const remaining = this.unassigned().length;
        if (this.holds()) {
            // Option 104: anything not placed is kept, so nothing is ever
            // "still to place" — the count is what you are holding back.
            this.game.setStagingText(
                `<div><b>${_('Cards held for later')}: ${remaining}</b></div>`
                + this.placementsHtml()
                + `<div class="iaw-hint">${_('Drag a card onto a town, or click a card then a town. Anything you do not place stays in your hand; placing nothing is allowed.')}</div>`
                + endOfferHtml(this.offerEnd, this.args.opponentOfferedEnd,
                    this.bga.gameui.gamedatas.finalSettling ?? true));
            this.buttons(0);
            return;
        }
        this.game.setStagingText((remaining > 0
            ? `<div><b>${_('Cards still to place')}: ${remaining}</b></div>`
            : `<div><b>${_('The whole hand is placed.')}</b></div>`)
            + this.placementsHtml()
            + (remaining > 0
                ? `<div class="iaw-hint">${_('Drag a card onto a town, or click a card then a town. Every card must go somewhere.')}</div>`
                : `<div class="iaw-hint">${_('Confirm when you are happy with it.')}</div>`)
            + endOfferHtml(this.offerEnd, this.args.opponentOfferedEnd,
                    this.bga.gameui.gamedatas.finalSettling ?? true));

        this.buttons(remaining);
    }

    /**
     * One line per staged card, in the order they were placed.
     *
     * The Empire's box lists its marches, and placement deserves the same: "+2"
     * on a town says how many but not which, and which is the whole decision.
     * The order is real information too — the last card onto a town is the top
     * of its pile, which is what a look reads first — so these are listed in
     * placement order rather than grouped by town.
     */
    private placementsHtml(): string {
        return this.order.map(cardId => {
            const card = this.game.cardById(cardId);
            const value = card?.presence ?? 0;
            // "Agent", not "Influence": influence is dead vocabulary, and the
            // value it carries is presence, so it is drawn as presence.
            return `<div>${_('Agent')} ${presenceHtml(value)} ${_('to')}
                    <b>${this.townLabel(this.assigned[cardId])}</b></div>`;
        }).join('');
    }

    private townLabel(townId: string): string {
        return this.bga.gameui.gamedatas.scenario.towns[townId].label;
    }

    private buttons(remaining: number): void {
        this.bga.statusBar.removeActionButtons();

        this.bga.statusBar.addActionButton(
            _('Confirm placement'),
            () => this.commit(),
            { disabled: remaining > 0 },
        );
        this.bga.statusBar.addActionButton(_('Reset'), () => {
            this.reset();
            this.refresh();
        }, { color: 'secondary' });

        this.bga.statusBar.addActionButton(endOfferLabel(this.offerEnd), () => {
            this.offerEnd = !this.offerEnd;
            this.refresh();
        }, { color: 'secondary' });
    }

    // -- sending ------------------------------------------------------------

    private commit(): void {
        const placements: Record<string, number[]> = {};
        // Order matters: cards go on one at a time, so the last one listed for a
        // town ends up on top of its pile.
        this.order.forEach(cardId => {
            const townId = this.assigned[cardId];
            (placements[townId] ??= []).push(cardId);
        });

        this.bga.actions.performAction('actCommitTurn', {
            placements: JSON.stringify(placements),
            offerEnd: this.offerEnd ? '1' : '0',
        });
    }
}
